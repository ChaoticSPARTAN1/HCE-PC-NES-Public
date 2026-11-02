; HaloCE-NES hardware equates, system RAM and macros.
.ifndef DEFS_INC
DEFS_INC = 1

PPUCTRL   = $2000
PPUMASK   = $2001
PPUSTATUS = $2002
OAMADDR   = $2003
PPUSCROLL = $2005
PPUADDR   = $2006
PPUDATA   = $2007
OAMDMA    = $4014
APUSTATUS = $4015
JOY1      = $4016
JOY2      = $4017
DMC_FREQ  = $4010

MMC3_SELECT   = $8000
MMC3_DATA     = $8001
MMC3_MIRROR   = $A000
MMC3_WRAM     = $A001
MMC3_IRQLATCH = $C000
MMC3_IRQRELOAD= $C001
MMC3_IRQOFF   = $E000
MMC3_IRQON    = $E001

PRG_MODE  = $40          ; PRG mode 1: $C000 swappable (R6), $8000 fixed
R_BG0     = 0            ; 2 KB BG $0000
R_BG1     = 1            ; 2 KB BG $0800
R_SP0     = 2            ; 1 KB $1000
R_SP1     = 3            ; 1 KB $1400
R_SP2     = 4            ; 1 KB $1800
R_SP3     = 5            ; 1 KB $1C00
R_PRG_C000= 6            ; audio
R_PRG_A000= 7

; Buttons (bit order as read: A B Select Start Up Down Left Right -> bit7..bit0)
BTN_A      = $80
BTN_B      = $40
BTN_SELECT = $20
BTN_START  = $10
BTN_UP     = $08
BTN_DOWN   = $04
BTN_LEFT   = $02
BTN_RIGHT  = $01
PISTOL_AUTO_BIT = $10      ; profile PR_CONTROLS / cfg_controls: opt-in held fire

; System zero page ($F0-$FF)
bank_select_shadow = $F0
nmi_count          = $F1
pad_held           = $F2   ; 2 bytes (P1, P2)
pad_new            = $F4   ; 2 bytes
cur_bank_a000      = $F6
ppu_mode           = $F7   ; 0 menu, 1 single view, 2 split
ppu_ctrl_shadow    = $F8
ppu_mask_shadow    = $F9
irq_step           = $FA
nmi_tmp            = $FB   ; 3 bytes, NMI/IRQ only
vram_queue_len     = $FE   ; bytes used in vram_queue (main thread appends, NMI drains)
nmi_ready          = $FF   ; main sets 1 when vram_queue is complete for this frame

; Shared buffers
OAM_PAGE0  = $0200
OAM_PAGE1  = $0300
vram_queue = $0400          ; 128 bytes: [hi, lo, len, data...]*, hi=$FF terminates
VRAM_QUEUE_MAX = 120

; Mapping a bank at $A000 (A clobbered). bank may be immediate (#n) or memory.
.macro BANK_A000 bank
        lda #PRG_MODE | R_PRG_A000
        sta bank_select_shadow
        sta MMC3_SELECT
        lda bank
        sta cur_bank_a000
        sta MMC3_DATA
.endmacro

; Set an MMC3 register from handler context (does not touch the shadow).
.macro MMC3_W reg, value
        lda #PRG_MODE | reg
        sta MMC3_SELECT
        lda value
        sta MMC3_DATA
.endmacro

.endif
