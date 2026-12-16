; MMC5 Initialization, Reset, Input, OAM, and PRNG
.include "mmc5.inc"

.segment "ZEROPAGE"
frame_lo:         .res 1
frame_hi:         .res 1
nmi_flag:         .res 1
nmi_enable:       .res 1
ppu_ctrl_val:     .res 1
ppu_mask_val:     .res 1
scroll_x:         .res 1
scroll_shake:     .res 1
nt_show_bit:      .res 1    ; 0 = NT $2000 displayed, 1 = NT $2400 displayed
nt_back_hi:       .res 1    ; $24 when showing $20, $20 when showing $24
irq_stage:        .res 1
stream_state:       .res 1  ; 0=idle, 1=NT0..447, 2=NT448..895, 3=ExRAM atomic flip
stream_half_done:   .res 1
stream_ready:       .res 1
stream_commit:      .res 1
exram_tail_pending: .res 1
pal_dirty:          .res 1
oam_row_cnt:        .res 32 ; 8px scanline-band OAM counts (bands 0..31) to prevent >8 spr/line

spr_bank0:          .res 1
spr_bank1:          .res 1
spr_bank2:          .res 1
spr_bank3:          .res 1
spr_bank1_hi:       .res 1
spr_bank2_hi:       .res 1
spr_bank3_hi:       .res 1
bg_chr_quad:        .res 1  ; $5130 BG CHR quadrant (0=Battle Creek, 3=3D Halo Ring Menu)
wpn_id_shown:       .res 1
wpn_pose_shown:     .res 1
wpn_id_pending:     .res 1
wpn_pose_pending:   .res 1
wpn_id_stamped:     .res 1
wpn_pose_stamped:   .res 1

pad1:             .res 1
pad1_prev:        .res 1
pad1_new:         .res 1
tmp0:             .res 1
tmp1:             .res 1
tmp2:             .res 1
tmp3:             .res 1
ptr0:             .res 2
ptr1:             .res 2
ptr2:             .res 2
dec_bank:         .res 1
dec_src_lo:       .res 1
dec_src_hi:       .res 1
oam_idx:          .res 1
rng_lo:           .res 1
rng_hi:           .res 1
dmc_bank_cur:     .res 1

.segment "OAM"
oam_buf:          .res 256

.segment "RAM_BSS"
pal_buf:          .res 32
pal_buf_a:        .res 16
pal_buf_b:        .res 16
spr_pal_a:        .res 16
spr_pal_b:        .res 16

.segment "CODE"

.proc reset
    sei
    cld
    ldx #$40
    stx $4017               ; disable APU frame IRQ
    ldx #$FF
    txs
    inx                     ; X = 0
    stx PPUCTRL
    stx PPUMASK
    stx DMC_FREQ
    stx APU_STAT            ; disable APU channels & DMC on warm reset
    stx $5015               ; disable MMC5 pulse/PCM audio
    stx $5200               ; disable MMC5 vertical split
    stx MMC5_IRQ_LINE
    stx MMC5_IRQ_STAT
    lda MMC5_IRQ_STAT       ; acknowledge any stale pending MMC5 scanline IRQ

    ; Clear all MMC5 CHR banks ($5120..$512B) cleanly on warm reset
    lda #$00
    ldx #$0B
:   sta $5120,x
    dex
    bpl :-

    ; Configure MMC5 before clearing RAM
    lda #$03
    sta MMC5_PRG_MODE       ; 4 x 8KB PRG banks
    lda #($80 | BANK_GAMECODE)
    sta MMC5_PRG_A000       ; $A000-$BFFF = GAMECODE (bank 126)
    lda #($80 | BANK_DMC_BASE)
    sta MMC5_PRG_C000       ; $C000-$DFFF = DMC audio banks 114..119
    lda #($80 | BANK_FIXED)
    sta MMC5_PRG_E000       ; $E000-$FFFF = Fixed kernel (bank 127)

    lda #$02
    sta MMC5_CHR_MODE       ; 2KB CHR mode
    lda #$02
    sta MMC5_RAM_PROT1
    lda #$01
    sta MMC5_RAM_PROT2      ; enable WRAM writes
    lda #$02
    sta MMC5_EXRAM_MOD      ; ExRAM as 1KB ordinary RAM ($5C00-$5FFF)
    lda #$44
    sta MMC5_NT_MAP         ; vertical mirroring ($2000/$2400)
    lda #$00
    sta MMC5_CHR_UPPER
    sta MMC5_PRG_6000
    lda #($80 | BANK_META0)
    sta MMC5_PRG_8000

    ; Wait 2 vblanks while clearing RAM (canonical bit PPUSTATUS read first)
    bit PPUSTATUS
:   bit PPUSTATUS
    bpl :-
    lda #$00
    tax
:   sta $00,x
    sta $0100,x
    sta $0200,x
    sta $0300,x
    sta $0400,x
    sta $0500,x
    sta $0600,x
    sta $0700,x
    inx
    bne :-
:   bit PPUSTATUS
    bpl :-

    jsr mmc5_init
    jsr sled_build
    jsr clear_nametables
    jsr oam_clear
    jsr zap_init
    jsr cal_wram_init
    jsr apu_init

    ; Clear ExRAM ($5C00-$5FFF) while MMC5_EXRAM_MOD == $02
    lda #$00
    tax
:   sta MMC5_EXRAM,x
    sta MMC5_EXRAM+$100,x
    sta MMC5_EXRAM+$200,x
    sta MMC5_EXRAM+$300,x
    inx
    bne :-
    lda #$FF
    sta wpn_pose_shown
    sta wpn_pose_pending
    sta wpn_pose_stamped

    lda #$A8                ; NMI on, 8x16 sprites, BG at $0000
    sta ppu_ctrl_val
    lda #$1E                ; Show BG + Sprites + left 8px
    sta ppu_mask_val
    lda #$24
    sta nt_back_hi
    lda #$00
    sta nt_show_bit
    lda #$E1
    sta rng_lo
    lda #$AC
    sta rng_hi
    lda #BANK_DMC_BASE
    sta dmc_bank_cur
    jmp game_main
.endproc

.proc mmc5_init
    lda #$00
    sta MMC5_CHR_UPPER
    sta MMC5_BG_BANK0
    lda #$01
    sta MMC5_BG_BANK1
    lda #128
    sta spr_bank0
    sta MMC5_SPR_BANK0
    lda #132
    sta spr_bank1
    sta MMC5_SPR_BANK1
    lda #180
    sta spr_bank2
    sta MMC5_SPR_BANK2
    lda #181
    sta spr_bank3
    sta MMC5_SPR_BANK3
    lda #0
    sta spr_bank1_hi
    sta spr_bank2_hi
    sta spr_bank3_hi
    rts
.endproc

; Copy remaining 704 ExRAM bytes (rows 6..27: $5CC0-$5F7F) in ascending order
; AFTER PPU enters active frame (MMC5 IRQ status bit 6 = in-frame) while $5104=$01.
; 4x16 ($5CC0-$5CFF) + 8x unrolled ($5D00-$5F7F) stays well ahead of beam rows 6 (sl:48) & 8 (sl:64).
.proc exram_copy_tail
@wait_inframe:
    bit MMC5_IRQ_STAT
    bvc @wait_inframe
    ldx #$00
@ex_p0:
    lda COMP_EXRAM+$C0,x
    sta MMC5_EXRAM+$C0,x
    lda COMP_EXRAM+$D0,x
    sta MMC5_EXRAM+$D0,x
    lda COMP_EXRAM+$E0,x
    sta MMC5_EXRAM+$E0,x
    lda COMP_EXRAM+$F0,x
    sta MMC5_EXRAM+$F0,x
    inx
    cpx #$10
    bne @ex_p0
    ldx #$00
@ex_p1:
    lda COMP_EXRAM+$100,x
    sta MMC5_EXRAM+$100,x
    lda COMP_EXRAM+$120,x
    sta MMC5_EXRAM+$120,x
    lda COMP_EXRAM+$140,x
    sta MMC5_EXRAM+$140,x
    lda COMP_EXRAM+$160,x
    sta MMC5_EXRAM+$160,x
    lda COMP_EXRAM+$180,x
    sta MMC5_EXRAM+$180,x
    lda COMP_EXRAM+$1A0,x
    sta MMC5_EXRAM+$1A0,x
    lda COMP_EXRAM+$1C0,x
    sta MMC5_EXRAM+$1C0,x
    lda COMP_EXRAM+$1E0,x
    sta MMC5_EXRAM+$1E0,x
    inx
    cpx #$20
    bne @ex_p1
    ldx #$00
@ex_p2:
    lda COMP_EXRAM+$200,x
    sta MMC5_EXRAM+$200,x
    lda COMP_EXRAM+$220,x
    sta MMC5_EXRAM+$220,x
    lda COMP_EXRAM+$240,x
    sta MMC5_EXRAM+$240,x
    lda COMP_EXRAM+$260,x
    sta MMC5_EXRAM+$260,x
    lda COMP_EXRAM+$280,x
    sta MMC5_EXRAM+$280,x
    lda COMP_EXRAM+$2A0,x
    sta MMC5_EXRAM+$2A0,x
    lda COMP_EXRAM+$2C0,x
    sta MMC5_EXRAM+$2C0,x
    lda COMP_EXRAM+$2E0,x
    sta MMC5_EXRAM+$2E0,x
    inx
    cpx #$20
    bne @ex_p2
    ldx #$00
@ex_p3:
    lda COMP_EXRAM+$300,x
    sta MMC5_EXRAM+$300,x
    lda COMP_EXRAM+$310,x
    sta MMC5_EXRAM+$310,x
    lda COMP_EXRAM+$320,x
    sta MMC5_EXRAM+$320,x
    lda COMP_EXRAM+$330,x
    sta MMC5_EXRAM+$330,x
    lda COMP_EXRAM+$340,x
    sta MMC5_EXRAM+$340,x
    lda COMP_EXRAM+$350,x
    sta MMC5_EXRAM+$350,x
    lda COMP_EXRAM+$360,x
    sta MMC5_EXRAM+$360,x
    lda COMP_EXRAM+$370,x
    sta MMC5_EXRAM+$370,x
    inx
    cpx #$10
    bne @ex_p3
    rts
.endproc

.proc clear_nametables
    bit PPUSTATUS
    lda #$20
    sta PPUADDR
    lda #$00
    sta PPUADDR
    ldy #$08
    ldx #$00
    lda #$00
:   sta PPUDATA
    inx
    bne :-
    dey
    bne :-
    rts
.endproc

.proc wait_nmi
    lda #1
    sta nmi_flag
    ; Wait for NMI to clear nmi_flag (idle in 2-cycle NOPs for deterministic raster timing)
:   nop
    nop
    nop
    nop
    lda nmi_flag
    bne :-
    rts
.endproc

.proc oam_clear
    jmp oam_clear_fast
    .res 21, $EA
.endproc

; Push one 8x16 sprite with hardware 8-sprite/scanline-band guard:
; Entry: A = tile, X = x, Y = y, tmp0 = attr. Exit: preserves X.
.proc oam_push
    cpy #224
    bcs @full
    pha                     ; stack: tile
    lda oam_idx
    beq @drop_a
    sty tmp1
    stx tmp2
    tya
    pha                     ; stack: y, tile
    lsr a
    lsr a
    lsr a
    tax                     ; X = band0 = y >> 3 (0..27)
    lda oam_row_cnt,x
    cmp #8
    bcs @drop_band
    lda oam_row_cnt+1,x
    cmp #8
    bcs @drop_band
    pla                     ; s_lo
    and #$07
    beq @ok_2bands
    lda oam_row_cnt+2,x
    cmp #8
    bcs @drop_a_x
    inc oam_row_cnt+2,x
@ok_2bands:
    inc oam_row_cnt,x
    inc oam_row_cnt+1,x

    ldy oam_idx
    lda tmp1
    sta oam_buf,y           ; Y
    iny
    pla                     ; tile
    sta oam_buf,y           ; Tile
    iny
    lda tmp0
    sta oam_buf,y           ; Attr
    iny
    lda tmp2
    sta oam_buf,y           ; X
    iny
    sty oam_idx
    ldx tmp2
    rts

@drop_band:
    pla                     ; pop s_lo
@drop_a_x:
    ldx tmp2
@drop_a:
    pla                     ; pop tile
@full:
    rts
.endproc

; Same contract as oam_push (A=tile, X=x, Y=y, tmp0=attr; preserves X, tmp0),
; delegating directly to O(1) oam_push.
.proc oam_push_guarded
    jmp oam_push
.endproc

.proc rng_next
    lda rng_lo
    asl a
    rol rng_hi
    bcc :+
    eor #$2D
:   sta rng_lo
    rts
.endproc

.segment "VECTORS"
    .word nmi
    .word reset
    .word irq
