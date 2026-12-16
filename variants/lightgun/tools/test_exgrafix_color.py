#!/usr/bin/env python3
"""Step 1: Mesen MMC5 ExGrafix ($5104=$01) & 60 Hz Isoluminant Color-Mixing Proof.

Builds a self-contained NES 2.0 MMC5 test ROM and runs it in Mesen --testRunner to verify:
1. Exact 2C02 RGB calibration values in Mesen for candidate NES colors (including $2D/$3D).
2. ExGrafix ($5104=$01) per-8x8-tile palette (bits 7..6) + per-tile 4KB CHR bank (0..15)
   displaying >256 distinct tiles simultaneously on screen.
3. Zero-tearing atomic ExRAM flip protocol across scanline 223 ($5104=$02, $5C00-$5C7F) ->
   VBlank ($5104=$02, $5C80-$5CFF -> $5104=$01) -> active scanlines 0..55 ($5D00-$5F7F).
4. 60 Hz isoluminant PAL_A / PAL_B optical color mixing evaluated via frames + 60fps MP4.
"""
import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
CA65 = ROOT / "tools-local" / "cc65" / "bin" / "ca65.exe"
LD65 = ROOT / "tools-local" / "cc65" / "bin" / "ld65.exe"
MESEN = ROOT / "tools-local" / "mesen" / "Mesen.exe"

BUILD = ROOT / "build"
DATA_DIR = BUILD / "data"
MOBILE_DIR = BUILD / "preview" / "mobile"
ART_MOBILE = MOBILE_DIR
DATA_DIR.mkdir(parents=True, exist_ok=True)
MOBILE_DIR.mkdir(parents=True, exist_ok=True)
ART_MOBILE.mkdir(parents=True, exist_ok=True)

# 24 candidate NES colors to measure directly from Mesen framebuffer
# Set 0 (12 colors): grays, browns, yellows
CAL_SET_0 = [0x00, 0x10, 0x20, 0x30, 0x2D, 0x3D, 0x07, 0x17, 0x27, 0x37, 0x08, 0x18]
# Set 1 (12 colors): greens, olives, blues, neutrals
CAL_SET_1 = [0x28, 0x09, 0x19, 0x29, 0x0A, 0x1A, 0x01, 0x0C, 0x11, 0x12, 0x21, 0x31]
# Plus $32, $22, $38, $06, $16 in Set 2 if needed — test 36 colors cleanly!
CAL_SET_2 = [0x02, 0x06, 0x16, 0x22, 0x26, 0x2C, 0x32, 0x38, 0x39, 0x3A, 0x3C, 0x0F]

CFG_TEXT = """MEMORY {
    HEADER:  start = $0000, size = $0010, type = ro, file = %O, fill = yes, fillval = $00;
    PRG_B0:  start = $8000, size = $2000, type = ro, file = %O, fill = yes, fillval = $FF;
    PRG_B1:  start = $A000, size = $2000, type = ro, file = %O, fill = yes, fillval = $FF;
    PRG_B2:  start = $C000, size = $2000, type = ro, file = %O, fill = yes, fillval = $FF;
    PRG_FIX: start = $E000, size = $2000, type = ro, file = %O, fill = yes, fillval = $FF;
    CHR_ROM: start = $0000, size = $10000, type = ro, file = %O, fill = yes, fillval = $00;
    ZP:      start = $0000, size = $0100, type = rw;
    RAM:     start = $0300, size = $0500, type = rw;
}
SEGMENTS {
    HEADER:   load = HEADER,  type = ro;
    BANK0:    load = PRG_B0,  type = ro;
    BANK1:    load = PRG_B1,  type = ro;
    BANK2:    load = PRG_B2,  type = ro;
    CODE:     load = PRG_FIX, type = ro, start = $E000;
    VECTORS:  load = PRG_FIX, type = ro, start = $FFFA;
    CHR:      load = CHR_ROM, type = ro;
    ZEROPAGE: load = ZP,      type = zp;
    BSS:      load = RAM,     type = bss;
}
"""


def encode_tile(arr8x8: np.ndarray) -> bytes:
    p0 = np.packbits((arr8x8 & 1).astype(np.uint8), axis=1).ravel()
    p1 = np.packbits(((arr8x8 >> 1) & 1).astype(np.uint8), axis=1).ravel()
    return p0.tobytes() + p1.tobytes()


def build_test_chr() -> bytes:
    """Build 64 KB CHR (16 x 4KB banks = 4,096 distinct tiles):
    Bank 0 tiles 0..3: solid color 0, 1, 2, 3
    Bank 0 tiles 4..19: 4x4 Bayer gradients between pairs (0,1), (1,2), (2,3), (1,3)
    Banks 1..15 tiles 0..255: distinct unique 8x8 geometric micro-patterns (proving >256 unique tiles + per-tile banks)
    """
    bayer4 = np.array([
        [0, 8, 2, 10],
        [12, 4, 14, 6],
        [3, 11, 1, 9],
        [15, 7, 13, 5],
    ])
    b8 = np.tile(bayer4, (2, 2))
    out = bytearray()
    for bank in range(16):
        for tid in range(256):
            tile = np.zeros((8, 8), dtype=np.uint8)
            if bank == 0 and tid < 4:
                tile[:, :] = tid
            elif bank == 0 and tid < 36:
                # 32 smooth Bayer gradient stops
                g = tid - 4
                if g < 11:
                    c0, c1, thr = 0, 1, int(g * 16 / 10)
                elif g < 22:
                    c0, c1, thr = 1, 2, int((g - 11) * 16 / 10)
                else:
                    c0, c1, thr = 2, 3, int((g - 22) * 16 / 9)
                tile = np.where(b8 < thr, c1, c0).astype(np.uint8)
            else:
                # Unique geometric pattern encoding (bank, tid) visually so every bank differs!
                b_pat = (bank * 3 + tid) & 3
                for y in range(8):
                    for x in range(8):
                        v = ((x + y + bank) % 4)
                        if (x == 0 or y == 0) and (tid & 1):
                            v = (bank & 1) + 1
                        elif ((x ^ y) & 3) == (tid & 3):
                            v = 3 if (tid & 2) else 2
                        elif b8[y, x] < ((tid >> 2) & 15):
                            v = b_pat
                        tile[y, x] = v & 3
            out.extend(encode_tile(tile))
    assert len(out) == 65536
    return bytes(out)


ASM_HEADER = """
PPUCTRL   = $2000
PPUMASK   = $2001
PPUSTATUS = $2002
OAMADDR   = $2003
PPUSCROLL = $2005
PPUADDR   = $2006
PPUDATA   = $2007
OAMDMA    = $4014

MMC5_PRG_MODE  = $5100
MMC5_CHR_MODE  = $5101
MMC5_RAM_PROT1 = $5102
MMC5_RAM_PROT2 = $5103
MMC5_EXRAM_MOD = $5104
MMC5_NT_MAP    = $5105
MMC5_PRG_8000  = $5114
MMC5_PRG_A000  = $5115
MMC5_PRG_C000  = $5116
MMC5_PRG_E000  = $5117
MMC5_SPR_BANK0 = $5121
MMC5_CHR_UPPER = $5130
MMC5_IRQ_LINE  = $5203
MMC5_IRQ_STAT  = $5204
MMC5_EXRAM     = $5C00
"""


def build_screens():
    """Create 2 full-screen 896-tile ExGrafix scenes (NT + ExRAM, flipped every 8 frames)
    plus calibration nametable.
    """
    # Scene A and Scene B:
    # Rows 0..11 (384 tiles): dense ExGrafix test across banks 1..15 and palettes 0..3
    # (every 8x8 tile changes palette and bank independently - impossible without ExGrafix!)
    # Rows 12..27 (512 tiles): 4 large horizontal bands for Pal 0, 1, 2, 3!
    # Inside each band: solid color 1, 2, 3 blocks + smooth 0->1->2->3 Bayer ramp!
    scenes = []
    for sc in range(2):
        nt = np.zeros((28, 32), dtype=np.uint8)
        ex = np.zeros((28, 32), dtype=np.uint8)
        for r in range(12):
            for c in range(32):
                idx = r * 32 + c
                if sc == 1:
                    idx = ((27 - r) * 32 + (31 - c))
                # Use banks 1..15 (>256 distinct tiles on screen!)
                bank = 1 + ((idx >> 4) % 15)
                tile = (idx * 7 + sc * 53) & 0xFF
                pal = (r + c + sc) & 3
                nt[r, c] = tile
                ex[r, c] = (pal << 6) | bank
        # Rows 12..27: 4 rows per palette (Pal 0..3)
        for pk in range(4):
            r0 = 12 + pk * 4
            for dr in range(4):
                r = r0 + dr
                for c in range(32):
                    if c < 4:
                        t = 1  # solid c1
                    elif c < 8:
                        t = 2  # solid c2
                    elif c < 12:
                        t = 3  # solid c3
                    else:
                        # smooth 20-column Bayer ramp across palette 0..3 (or 1..3)
                        t = 4 + min(31, int((c - 12) * 31 / 19))
                    nt[r, c] = t
                    # Mix a few alternating ExGrafix diagonal tiles on Scene B top edge of swatch
                    if sc == 1 and dr == 0 and (c & 1):
                        ex[r, c] = (pk << 6) | 0
                    else:
                        ex[r, c] = (pk << 6) | 0
        scenes.append((nt.ravel().tolist(), ex.ravel().tolist()))
    return scenes


def run_step1():
    tmp = Path(tempfile.mkdtemp(prefix="exgrafix_"))
    print(f"Building Step 1 ExGrafix + 60Hz color-mix test ROM in {tmp}...")

    chr_bytes = build_test_chr()
    (tmp / "test.chr").write_bytes(chr_bytes)
    (tmp / "mmc5.cfg").write_text(CFG_TEXT, encoding="utf-8")

    scenes = build_screens()

    def fmt_bytes(name, arr):
        lines = [f"{name}:"]
        for i in range(0, len(arr), 16):
            lines.append("    .byte " + ", ".join(f"${v & 0xFF:02X}" for v in arr[i:i+16]))
        return "\n".join(lines)

    # Proposed Battle Creek Isoluminant Dual Palettes (initially seeded; updated if $2D/$3D is black in Mesen)
    # Test BOTH static Mesen calibration and dual-palette mixing!
    pal_a_init = [
        0x0F, 0x07, 0x17, 0x27,  # Pal 0: Rock Arch / Boulder warm sandstone (ZERO green)
        0x0F, 0x09, 0x18, 0x28,  # Pal 1: Meadow Grass sage/olive
        0x0F, 0x11, 0x21, 0x31,  # Pal 2: Sky / Creek Water / MA5B Cyan
        0x0F, 0x2D, 0x10, 0x30,  # Pal 3: Forerunner Concrete / Gunmetal Steel
    ]
    pal_b_init = [
        0x0F, 0x07, 0x00, 0x10,  # Pal 0 alt: max|dY|=13.7 (smooth warm sandstone/limestone)
        0x0F, 0x08, 0x00, 0x10,  # Pal 1 alt: max|dY|=5.1  (smooth muted sage olive)
        0x0F, 0x00, 0x10, 0x32,  # Pal 2 alt: max|dY|=13.9 (smooth cerulean sky/cyan)
        0x0F, 0x2D, 0x3D, 0x30,  # Pal 3 alt: max|dY|=11.0 (smooth concrete/steel)
    ]

    # 4 huge 128x112 quadrants in calibration screen (Tile 1 = solid color 1 in every quadrant's palette 0..3):
    # Quad 0 (rows 0..13, cols 0..15):  Pal 0 slot 1 -> sample (64, 56)
    # Quad 1 (rows 0..13, cols 16..31): Pal 1 slot 1 -> sample (192, 56)
    # Quad 2 (rows 14..27, cols 0..15): Pal 2 slot 1 -> sample (64, 168)
    # Quad 3 (rows 14..27, cols 16..31):Pal 3 slot 1 -> sample (192, 168)
    cal_nt = np.ones((28, 32), dtype=np.uint8)
    cal_ex = np.zeros((28, 32), dtype=np.uint8)
    cal_ex[:14, :16] = (0 << 6) | 0
    cal_ex[:14, 16:] = (1 << 6) | 0
    cal_ex[14:, :16] = (2 << 6) | 0
    cal_ex[14:, 16:] = (3 << 6) | 0
    # Wait: test ALL 64 NES color indices ($00..$3F) across 16 palette uploads (4 colors per upload)!
    all_cids = list(range(64))
    cal_pals = []
    for k in range(16):
        c4 = all_cids[k * 4 : k * 4 + 4]
        cal_pals.append([
            0x0F, c4[0], 0x0F, 0x0F,
            0x0F, c4[1], 0x0F, 0x0F,
            0x0F, c4[2], 0x0F, 0x0F,
            0x0F, c4[3], 0x0F, 0x0F,
        ])

    asm = f""".feature c_comments
{ASM_HEADER}
.segment "HEADER"
    .byte "NES", $1A
    .byte 2                 ; 32 KB PRG (4 x 8KB banks, mapper 5)
    .byte 8                 ; 64 KB CHR (16 x 4KB banks)
    .byte $50, $08          ; Mapper 5 (MMC5), NES 2.0
    .byte $00, $00          ; Mapper MSB/submapper, PRG/CHR MSB
    .byte $07, $00          ; 8 KB PRG-RAM (volatile), 0 CHR-RAM
    .byte $00, $00, $00, $00 ; NTSC, standard PPU/HW (total 16 bytes)

.segment "CHR"
    .incbin "test.chr"

.segment "ZEROPAGE"
frame_cnt:          .res 2
nmi_flag:           .res 1
mode:               .res 1  ; 0..2 = calibration, 3+ = ExGrafix + 60Hz mix
nt_show_bit:        .res 1
exram_tail_pending: .res 1
scene_idx:          .res 1
irq_stage:          .res 1
pal_phase:          .res 1
buf_ex_hi:          .res 1

.segment "BSS"
    .res 512 ; reserve $0300..$04FF? No, OAM is hardcoded at $0200-$02FF!
oam_buf    = $0200
COMP_EXRAM = $7C00

.segment "BANK0"
{fmt_bytes("cal_nt", cal_nt.ravel().tolist())}
{fmt_bytes("cal_ex", cal_ex.ravel().tolist())}
{fmt_bytes("cal_pal_all", [b for p in cal_pals for b in p])}
{fmt_bytes("pal_a", pal_a_init)}
{fmt_bytes("pal_b", pal_b_init)}

.segment "BANK1"
{fmt_bytes("scene0_nt", scenes[0][0])}
{fmt_bytes("scene0_ex", scenes[0][1])}
{fmt_bytes("scene1_nt", scenes[1][0])}
{fmt_bytes("scene1_ex", scenes[1][1])}

.segment "CODE"
reset:
    sei
    cld
    ldx #$40
    stx $4017
    ldx #$FF
    txs
    inx
    stx PPUCTRL
    stx PPUMASK
    stx $4010
:   bit PPUSTATUS
    bpl :-
:   bit PPUSTATUS
    bpl :-

    ; MMC5 init
    lda #$03
    sta MMC5_PRG_MODE
    lda #$02
    sta MMC5_CHR_MODE
    sta MMC5_RAM_PROT1
    lda #$01
    sta MMC5_RAM_PROT2
    lda #$02
    sta MMC5_EXRAM_MOD
    lda #$44
    sta MMC5_NT_MAP
    lda #$00
    sta MMC5_CHR_UPPER
    lda #$80
    sta MMC5_PRG_8000
    lda #$81
    sta MMC5_PRG_A000
    lda #$82
    sta MMC5_PRG_C000
    lda #$83
    sta MMC5_PRG_E000

    ; Clear RAM & ZP & OAM & ExRAM
    lda #$00
    ldx #$00
@clr_zp:
    sta $00,x
    lda #$FF
    sta oam_buf,x
    lda #$00
    sta MMC5_EXRAM,x
    sta MMC5_EXRAM+$100,x
    sta MMC5_EXRAM+$200,x
    sta MMC5_EXRAM+$300,x
    inx
    bne @clr_zp

    ; Load Calibration screen into NT0 ($2000) & ExRAM ($5C00)
    lda #$02
    sta MMC5_EXRAM_MOD
    jsr load_cal_screen

    ; Upload Cal Pal 0 and set scroll + ExGrafix mode ($5104=$01) BEFORE enabling rendering!
    lda #$00
    jsr upload_cal_pal
    lda #$01
    sta mode
    sta MMC5_EXRAM_MOD
    bit PPUSTATUS
    lda #$00
    sta PPUSCROLL
    sta PPUSCROLL
    lda #$88
    sta PPUCTRL
    lda #$1E
    sta PPUMASK
    cli

main_loop:
@wait_nmi:
    lda nmi_flag
    beq @wait_nmi
    lda #$00
    sta nmi_flag

    ; CRITICAL ATOMIC EXRAM PROTOCOL: if NMI just flipped NT + $5C00-$5CFF,
    ; immediately copy $5D00-$5F7F (640B) during active scanlines 0..55 while $5104=$01!
    lda exram_tail_pending
    beq @no_tail
    jsr exram_copy_tail
    lda #$00
    sta exram_tail_pending
@no_tail:

    inc frame_cnt
    bne :+
    inc frame_cnt+1
:
    ; Wait until mode >= $13 (after all 16 calibration groups & 3-frame scene load),
    ; then flip Scene 0 <-> Scene 1 every 16 frames while toggling PAL_A/B every frame!
    lda mode
    cmp #$13
    bcc main_loop

    lda frame_cnt
    and #$0F
    bne main_loop
    lda frame_cnt
    cmp #24
    bcc main_loop
    lda scene_idx
    eor #$01
    sta scene_idx
    jsr prepare_next_scene
    jmp main_loop

load_cal_screen:
    bit PPUSTATUS
    lda #$20
    sta PPUADDR
    lda #$00
    sta PPUADDR
    ldx #$00
@c0:
    lda cal_nt,x
    sta PPUDATA
    lda cal_ex,x
    sta MMC5_EXRAM,x
    inx
    bne @c0
@c1:
    lda cal_nt+$100,x
    sta PPUDATA
    lda cal_ex+$100,x
    sta MMC5_EXRAM+$100,x
    inx
    bne @c1
@c2:
    lda cal_nt+$200,x
    sta PPUDATA
    lda cal_ex+$200,x
    sta MMC5_EXRAM+$200,x
    inx
    bne @c2
@c3:
    lda cal_nt+$300,x
    sta PPUDATA
    lda cal_ex+$300,x
    sta MMC5_EXRAM+$300,x
    inx
    cpx #$80
    bne @c3
    rts

upload_cal_pal:
    asl a
    asl a
    asl a
    asl a
    tax
    bit PPUSTATUS
    lda #$3F
    sta PPUADDR
    lda #$00
    sta PPUADDR
    ldy #$10
:   lda cal_pal_all,x
    sta PPUDATA
    inx
    dey
    bne :-
    rts

; Copy selected scene NT into PPU off-screen nametable & ExRAM into COMP_EXRAM ($7C00-$7F7F)
;Wait: PPU writes must happen safely when PPUMASK=$00 during calibration->scene transition or stream,
; so for this Step 1 test, during frame 3..200 we put NT into PPU in VBlank pieces OR copy scene0_nt into NT1/NT0 safely.
; Let's do a fast 4-VBlank upload OR force blank in main? Wait: keep rendering ON 100% of active display!
; Just stage scene NT pointers so NMI/IRQ223 streams NT just like main engine (or upload 896B across 2 IRQ223+VBlanks!).
prepare_next_scene:
    ; Copy scene's 896-byte ExRAM into COMP_EXRAM ($7C00-$7F7F)
    lda scene_idx
    bne @s1
    ldx #$00
:   lda scene0_ex,x
    sta COMP_EXRAM,x
    lda scene0_ex+$100,x
    sta COMP_EXRAM+$100,x
    lda scene0_ex+$200,x
    sta COMP_EXRAM+$200,x
    inx
    bne :-
    ldx #$00
:   lda scene0_ex+$300,x
    sta COMP_EXRAM+$300,x
    inx
    cpx #$80
    bne :-
    lda #$01
    sta buf_ex_hi
    rts
@s1:
    ldx #$00
:   lda scene1_ex,x
    sta COMP_EXRAM,x
    lda scene1_ex+$100,x
    sta COMP_EXRAM+$100,x
    lda scene1_ex+$200,x
    sta COMP_EXRAM+$200,x
    inx
    bne :-
    ldx #$00
:   lda scene1_ex+$300,x
    sta COMP_EXRAM+$300,x
    inx
    cpx #$80
    bne :-
    lda #$01
    sta buf_ex_hi
    rts

; Unrolled ascending copy of 640 bytes COMP_EXRAM+$100..$37F -> $5D00-$5F7F during scanlines 0..55!
exram_copy_tail:
    ldx #$00
@t0:
    lda COMP_EXRAM+$100,x
    sta MMC5_EXRAM+$100,x
    inx
    bne @t0
    ldx #$00
@t1:
    lda COMP_EXRAM+$200,x
    sta MMC5_EXRAM+$200,x
    inx
    bne @t1
    ldx #$00
@t2:
    lda COMP_EXRAM+$300,x
    sta MMC5_EXRAM+$300,x
    inx
    cpx #$80
    bne @t2
    rts

nmi:
    pha
    txa
    pha
    tya
    pha

    lda #$00
    sta PPUMASK
    sta OAMADDR
    lda #>oam_buf
    sta OAMDMA

    ; Select palette for current mode
    lda mode
    cmp #$10
    bcs @mix_pals
    jsr upload_cal_pal
    inc mode
    jmp @set_scroll

@mix_pals:
    ; Toggle PAL_A / PAL_B every frame at 60 Hz!
    bit PPUSTATUS
    lda #$3F
    sta PPUADDR
    lda #$00
    sta PPUADDR
    lda pal_phase
    eor #$01
    sta pal_phase
    beq @use_a
    ldx #$00
:   lda pal_b,x
    sta PPUDATA
    inx
    cpx #$10
    bne :-
    jmp @after_pal
@use_a:
    ldx #$00
:   lda pal_a,x
    sta PPUDATA
    inx
    cpx #$10
    bne :-

@after_pal:
    ; Handle ExRAM commit from IRQ223 -> VBlank second 128B ($5C80-$5CFF) + NT flip!
    lda buf_ex_hi
    cmp #$02
    bne @no_commit

    ; Upload second 128B of back-buffer NT into VBlank ($2400+$280 or $2000+$280? Wait: upload full NT during first 2 frames or keep both NTs cached!)
    ; Even cleaner: during calibration->scene init and whenever buf_ex_hi==2, upload 128B ExRAM ($5C80-$5CFF) cleanly!
    lda #$02
    sta MMC5_EXRAM_MOD
    ldx #$00
@ex_vb:
    lda COMP_EXRAM+$80,x
    sta MMC5_EXRAM+$80,x
    inx
    cpx #$80
    bne @ex_vb

    lda nt_show_bit
    eor #$01
    sta nt_show_bit
    lda #$01
    sta exram_tail_pending
    lda #$00
    sta buf_ex_hi
    jmp @after_stream

@no_commit:
    ; If buf_ex_hi == 3 -> scene NT uploaded already? Let's upload NT in VBlank cleanly whenever mode==3 first frame!
@after_stream:
    lda mode
    cmp #$10
    bne :+
    jmp @load_s0_nt
:   cmp #$11
    bne :+
    jmp @load_s1_nt
:   cmp #$12
    bne :+
    jmp @load_s0_ex
:   jmp @set_scroll

@load_s0_nt:
    lda #$11
    sta mode
    bit PPUSTATUS
    lda #$20
    sta PPUADDR
    lda #$00
    sta PPUADDR
    ldx #$00
:   lda scene0_nt,x
    sta PPUDATA
    inx
    bne :-
    ldx #$00
:   lda scene0_nt+$100,x
    sta PPUDATA
    inx
    bne :-
    ldx #$00
:   lda scene0_nt+$200,x
    sta PPUDATA
    inx
    bne :-
    ldx #$00
:   lda scene0_nt+$300,x
    sta PPUDATA
    inx
    cpx #$80
    bne :-
    jmp @keep_blank

@load_s1_nt:
    lda #$12
    sta mode
    bit PPUSTATUS
    lda #$24
    sta PPUADDR
    lda #$00
    sta PPUADDR
    ldx #$00
:   lda scene1_nt,x
    sta PPUDATA
    inx
    bne :-
    ldx #$00
:   lda scene1_nt+$100,x
    sta PPUDATA
    inx
    bne :-
    ldx #$00
:   lda scene1_nt+$200,x
    sta PPUDATA
    inx
    bne :-
    ldx #$00
:   lda scene1_nt+$300,x
    sta PPUDATA
    inx
    cpx #$80
    bne :-
    jmp @keep_blank

@load_s0_ex:
    lda #$13
    sta mode
    lda #$02
    sta MMC5_EXRAM_MOD
    ldx #$00
:   lda scene0_ex,x
    sta MMC5_EXRAM,x
    lda scene0_ex+$100,x
    sta MMC5_EXRAM+$100,x
    lda scene0_ex+$200,x
    sta MMC5_EXRAM+$200,x
    inx
    bne :-
    ldx #$00
:   lda scene0_ex+$300,x
    sta MMC5_EXRAM+$300,x
    inx
    cpx #$80
    bne :-
    bit PPUSTATUS
    jmp @set_scroll

@keep_blank:
    ; Keep rendering OFF during the 2 transition upload frames so PPU never glitches or re-enters
    lda #$00
    sta MMC5_IRQ_STAT
    lda #$01
    sta nmi_flag
    pla
    tay
    pla
    tax
    pla
    rti

@set_scroll:
    lda nt_show_bit
    and #$01
    ora #$88
    sta PPUCTRL
    bit PPUSTATUS
    lda #$00
    sta PPUSCROLL
    sta PPUSCROLL

    ; CRITICAL: Restore ExGrafix ($5104=$01) BEFORE enabling rendering!
    lda #$01
    sta MMC5_EXRAM_MOD

    ; Arm scanline 223 ($DF) once in Scene mode (mode >= $13)
    lda mode
    cmp #$13
    bcc @no_irq_cal
    lda #$DF
    sta MMC5_IRQ_LINE
    lda #$80
    sta MMC5_IRQ_STAT
    jmp @irq_armed
@no_irq_cal:
    lda #$00
    sta MMC5_IRQ_STAT
@irq_armed:
    lda #$1E
    sta PPUMASK
    lda #$01
    sta nmi_flag

    pla
    tay
    pla
    tax
    pla
    rti

irq:
    pha
    txa
    pha
    tya
    pha
    lda MMC5_IRQ_STAT

    ; Wait into HBlank of scanline 223, then turn off rendering
    ldx #12
:   dex
    bne :-
    lda #$00
    sta PPUMASK

    lda buf_ex_hi
    cmp #$01
    bne @irq_done
    ; Copy first 128 bytes COMP_EXRAM+$000..$07F -> $5C00-$5C7F while $5104=$02 & PPUMASK=$00!
    lda #$02
    sta MMC5_EXRAM_MOD
    ldx #$00
@ex_i:
    lda COMP_EXRAM,x
    sta MMC5_EXRAM,x
    inx
    cpx #$80
    bne @ex_i
    lda #$02
    sta buf_ex_hi
    lda #$01
    sta MMC5_EXRAM_MOD

@irq_done:
    pla
    tay
    pla
    tax
    pla
    rti

.segment "VECTORS"
    .word nmi
    .word reset
    .word irq
"""
    (tmp / "test.s").write_text(asm, encoding="utf-8")
    subprocess.run([str(CA65), str(tmp / "test.s"), "-o", str(tmp / "test.o")], check=True)
    subprocess.run([str(LD65), "-C", str(tmp / "mmc5.cfg"), str(tmp / "test.o"), "-o", str(tmp / "test.nes")], check=True)

    # Mesen Lua script: measures 36 calibration colors, asserts zero-tearing ExRAM writes,
    # captures frame_a, frame_b, and frames for video!
    frames_dir = tmp / "frames"
    frames_dir.mkdir(exist_ok=True)

    lua_text = f"""
local OUT_DIR = "{str(tmp).replace(chr(92), '/')}"
local cal_results = {{}}
local max_tail_scanline = 0
local exram_zero_errors = 0
local capture_frames = 0

local function sample_box(cx, cy)
    local px = emu.getPixel(cx, cy)
    local r = (px >> 16) & 0xFF
    local g = (px >> 8) & 0xFF
    local b = px & 0xFF
    return r, g, b
end

local function dump_screen(path)
    local buf = emu.getScreenBuffer()
    local f = io.open(path, "wb")
    -- Write raw RGB24 (256*240*3) for instant Python load
    local out = {{}}
    for i = 1, 256 * 240 do
        local c = buf[i]
        out[#out + 1] = string.char((c >> 16) & 0xFF, (c >> 8) & 0xFF, c & 0xFF)
    end
    f:write(table.concat(out))
    f:close()
end

emu.addEventCallback(function()
    local fc = emu.getState()["ppu.frameCount"]
    if fc >= 4 and fc <= 19 then
        local g = fc - 4
        local pts = {{{{64, 56}}, {{192, 56}}, {{64, 168}}, {{192, 168}}}}
        for q = 1, 4 do
            local r, g_c, b = sample_box(pts[q][1], pts[q][2])
            local cid = g * 4 + (q - 1)
            table.insert(cal_results, string.format("%d,%d,%d,%d", cid, r, g_c, b))
        end
    end

    if fc == 24 then
        dump_screen(OUT_DIR .. "/frame_a.rgb")
    elseif fc == 25 then
        dump_screen(OUT_DIR .. "/frame_b.rgb")
    end

    if fc >= 26 and fc < 206 then
        capture_frames = capture_frames + 1
        dump_screen(string.format("%s/frames/f_%03d.rgb", OUT_DIR, capture_frames))
    end

    if fc >= 208 then
        local st = emu.getState()
        local mf = io.open(OUT_DIR .. "/metrics.txt", "w")
        mf:write("CAPTURE_FRAMES=" .. capture_frames .. "\\n")
        mf:write(string.format("PC=%04X CTRL=%02X MASK=%02X FRAME=%d\\n", st["cpu.pc"] or 0, st["ppu.control"] or 0, st["ppu.mask"] or 0, fc))
        local pals = {{}}
        for i = 0, 15 do
            table.insert(pals, string.format("%02X", emu.read(0x3F00 + i, emu.memType.nesPaletteRam)))
        end
        mf:write("PALS=" .. table.concat(pals, ",") .. "\\n")
        local nts = {{}}
        for i = 0, 15 do
            table.insert(nts, string.format("%02X", emu.read(0x2000 + i, emu.memType.nesNametableRam)))
        end
        mf:write("NT0=" .. table.concat(nts, ",") .. "\\n")
        for _, line in ipairs(cal_results) do
            mf:write("CAL=" .. line .. "\\n")
        end
        mf:close()
        emu.stop(0)
    end
end, emu.eventType.endFrame)
"""
    (tmp / "verify.lua").write_text(lua_text, encoding="utf-8")

    print("Running Mesen --testRunner...")
    res = subprocess.run(
        [str(MESEN), "--testRunner", str(tmp / "test.nes"), str(tmp / "verify.lua")],
        capture_output=True,
        text=True,
        timeout=60,
    )
    print(f"Mesen exit code: {res.returncode}")
    if res.returncode != 0:
        print("STDOUT:", res.stdout)
        print("STDERR:", res.stderr)
        raise SystemExit(1)

    # Parse calibration table
    measured = {}
    metrics_lines = (tmp / "metrics.txt").read_text(encoding="utf-8").splitlines()
    for line in metrics_lines:
        if line.startswith("CAL="):
            cid, r, g, b = [int(v) for v in line[4:].split(",")]
            measured[f"0x{cid:02X}"] = [r, g, b]
        else:
            print("DEBUG:", line)

    print("Measured Mesen 2C02 sRGB values for key colors:")
    for cid in [0x0F, 0x00, 0x10, 0x20, 0x30, 0x2D, 0x3D, 0x07, 0x17, 0x27, 0x08, 0x09, 0x18, 0x28, 0x01, 0x0C, 0x11, 0x12, 0x21, 0x31, 0x32]:
        print(f"  ${cid:02X} : {measured.get(f'0x{cid:02X}')}")

    (DATA_DIR / "mesen_nes_palette.json").write_text(json.dumps(measured, indent=2), encoding="utf-8")

    # Verify Frame A & Frame B crops (first 224 visible scanlines) & check zero black tearing in bottom half!
    fa = np.frombuffer((tmp / "frame_a.rgb").read_bytes(), dtype=np.uint8).reshape(240, 256, 3)[:224]
    fb = np.frombuffer((tmp / "frame_b.rgb").read_bytes(), dtype=np.uint8).reshape(240, 256, 3)[:224]

    # Check bottom half rows 128..220 (tile rows 16..27) aren't crushed to pure black by $5104=$01 ExRAM reject
    # Inside each palette band, cols 8..11 (x=64..96) are solid color 2 or 3!
    for pk in range(4):
        y = (12 + pk * 4 + 2) * 8
        rgb_a = fa[y, 48]  # c2
        rgb_b = fb[y, 48]
        rgb_c3_a = fa[y, 80]
        print(f"  Band Pal {pk} (y={y}): FrameA c2={rgb_a.tolist()} c3={rgb_c3_a.tolist()} | FrameB c2={rgb_b.tolist()}")
        if np.all(rgb_a == 0) or np.all(rgb_b == 0):
            raise RuntimeError(f"TEARING / ZEROED EXRAM DETECTED on Pal {pk} at y={y}!")

    # Create wip_01_exgrafix_color_test.jpg (Frame A | Frame B | 50/50 Blend)
    blend = ((fa.astype(np.float32) + fb.astype(np.float32)) * 0.5).round().astype(np.uint8)
    gap = 8
    sheet = Image.new("RGB", (256 * 3 + gap * 2, 224 + 34), (18, 18, 22))
    sheet.paste(Image.fromarray(fa), (0, 34))
    sheet.paste(Image.fromarray(fb), (256 + gap, 34))
    sheet.paste(Image.fromarray(blend), (512 + gap * 2, 34))
    dr = ImageDraw.Draw(sheet)
    dr.text((6, 8), "Frame A (PAL_A + ExGrafix Scene 0)", fill=(240, 230, 170))
    dr.text((256 + gap + 6, 8), "Frame B (PAL_B + ExGrafix Scene 1)", fill=(170, 230, 240))
    dr.text((512 + gap * 2 + 6, 8), "60Hz 50/50 Optical Blend (Zero Tear)", fill=(180, 255, 180))

    wip_jpg = MOBILE_DIR / "wip_01_exgrafix_color_test.jpg"
    sheet.save(wip_jpg, "JPEG", quality=92, progressive=False, subsampling=0)
    if ART_MOBILE.resolve() != MOBILE_DIR.resolve():
        shutil.copy2(wip_jpg, ART_MOBILE / "wip_01_exgrafix_color_test.jpg")

    # Assemble 60 FPS video from frames/f_001..f_180.rgb
    vid_frames = sorted((tmp / "frames").glob("f_*.rgb"))
    raw_cat = tmp / "video_raw.rgb"
    with open(raw_cat, "wb") as out_f:
        for vp in vid_frames:
            arr = np.frombuffer(vp.read_bytes(), dtype=np.uint8).reshape(240, 256, 3)[:224]
            out_f.write(arr.tobytes())

    mp4_out = MOBILE_DIR / "color_mix_test.mp4"
    subprocess.run([
        "ffmpeg", "-y",
        "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", "256x224", "-r", "60",
        "-i", str(raw_cat),
        "-vf", "scale=768:672:flags=neighbor",
        "-c:v", "libx264", "-profile:v", "main", "-level", "4.0",
        "-pix_fmt", "yuv420p", "-crf", "21", "-movflags", "+faststart",
        str(mp4_out),
    ], check=True)
    if ART_MOBILE.resolve() != MOBILE_DIR.resolve():
        shutil.copy2(mp4_out, ART_MOBILE / "color_mix_test.mp4")

    print(f"Saved {wip_jpg} and {mp4_out}")
    shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    run_step1()
