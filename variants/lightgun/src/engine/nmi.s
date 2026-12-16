; NMI and MMC5 Scanline IRQs (4-State Forced-Blank Stream + Menu Sl:63 2KB CHR Split)
; Menu uses Standard MMC5 2KB CHR ($5104=$02, $5130=$01, 64B attrs) -> 100% EverDrive N8 Pro safe!
; Gameplay uses ExGrafix ($5104=$01, $5130=$00, atomic 256B+640B ExRAM flip).
.include "mmc5.inc"
.include "../game/game.inc"
.include "../../build/data/menu_tile_ids.inc"

.segment "ZEROPAGE"
nmi_tmp: .res 1

.segment "CODE"

.proc nmi
    pha
    txa
    pha
    tya
    pha

    lda nmi_enable
    bne :+
    jmp @exit_early
:
    ; Disable rendering cleanly during VBlank uploads
    lda #$00
    sta PPUMASK

    ; OAM DMA ($0200)
    sta OAMADDR
    lda #>oam_buf
    sta OAMDMA

    ; Upload 60 Hz alternating BG + Sprite palettes every VBlank (compact 4x unrolled loop)
    jsr upload_palette

    ; Execute VBlank half of WRAM PPU stream / ExRAM commit if IRQ 223 ran its half
    lda stream_half_done
    bne :+
    jmp @no_stream
:   lda #$00
    sta stream_half_done
    sta zap_do_scan

    lda stream_state
    cmp #$01
    bne @chk_state2

    ; State 1 VBlank: upload slots 200..299 to NT_back + $00C8 (100 tiles = ~600 cyc)
    bit PPUSTATUS
    lda nt_back_hi
    sta PPUADDR
    lda #$C8
    sta PPUADDR
    lda #$60                ; temporary RTS at slot 300
    sta SLED_S1B
    jsr SLED_S1A
    lda #$A9
    sta SLED_S1B
    lda #$02
    sta stream_state
    jmp @no_stream

@chk_state2:
    cmp #$02
    bne @chk_state3

    ; State 2 VBlank: upload slots 500..599 to NT_back + $01F4 (100 tiles = ~600 cyc)
    bit PPUSTATUS
    lda nt_back_hi
    clc
    adc #$01
    sta PPUADDR
    lda #$F4
    sta PPUADDR
    lda #$60                ; temporary RTS at slot 600
    sta SLED_S2B
    jsr SLED_S2A
    lda #$A9
    sta SLED_S2B
    lda #$03
    sta stream_state
    jmp @no_stream

@chk_state3:
    cmp #$03
    bne @state4_vblank

    ; State 3 VBlank: upload slots 800..895 to NT_back + $0320 (96 tiles = ~576 cyc)
    bit PPUSTATUS
    lda nt_back_hi
    clc
    adc #$03
    sta PPUADDR
    lda #$20
    sta PPUADDR
    jsr SLED_S3A            ; ends at permanent RTS SLED_END (slot 896)
    lda #$04
    sta stream_state
    jmp @no_stream

@state4_vblank:
    lda game_state
    cmp #STATE_TITLE
    beq @state4_vb_menu

    ; Gameplay State 4 VBlank: copy $5C80-$5CBF (64B unrolled 4x16 = ~576 cyc) + schedule $5CC0-$5F7F tail
    lda #$02
    sta MMC5_EXRAM_MOD
    ldx #$0F
@ex_vb_loop:
    lda COMP_EXRAM+$80,x
    sta MMC5_EXRAM+$80,x
    lda COMP_EXRAM+$90,x
    sta MMC5_EXRAM+$90,x
    lda COMP_EXRAM+$A0,x
    sta MMC5_EXRAM+$A0,x
    lda COMP_EXRAM+$B0,x
    sta MMC5_EXRAM+$B0,x
    dex
    bpl @ex_vb_loop

    lda #$01
    sta MMC5_EXRAM_MOD
    sta exram_tail_pending

@state4_vb_menu:
    lda #$00
    sta stream_state
    lda stream_commit
    beq @no_stream
    jsr flip_display_frame

@no_stream:
    ; Set scroll + PPUCTRL (selected nametable)
    lda scroll_shake
    clc
    adc scroll_x
    sta nmi_tmp
    lda nt_show_bit
    and #$01
    ora ppu_ctrl_val
    sta PPUCTRL
    bit PPUSTATUS
    lda nmi_tmp
    sta PPUSCROLL
    lda #$00
    sta PPUSCROLL

    ; Latch 9-bit sprite 2KB banks ($1000-$1FFF) individually
    lda #$00
    sta MMC5_CHR_UPPER
    lda spr_bank0
    sta MMC5_SPR_BANK0
    lda spr_bank1_hi
    sta MMC5_CHR_UPPER
    lda spr_bank1
    sta MMC5_SPR_BANK1
    lda spr_bank2_hi
    sta MMC5_CHR_UPPER
    lda spr_bank2
    sta MMC5_SPR_BANK2
    lda spr_bank3_hi
    sta MMC5_CHR_UPPER
    lda spr_bank3
    sta MMC5_SPR_BANK3

    ; Configure BG CHR + ExRAM Mode + Scanline IRQ cleanly for Menu vs Battle Creek
    lda game_state
    cmp #STATE_TITLE
    beq @setup_menu_ppu

    lda bg_chr_quad
    sta MMC5_CHR_UPPER
    lda #$01
    sta MMC5_EXRAM_MOD
    sta irq_stage
    lda #$DF                ; Gameplay: single IRQ at scanline 223 ($DF)
    sta MMC5_IRQ_LINE
    lda #$80
    sta MMC5_IRQ_STAT
    jmp @enable_render

@setup_menu_ppu:
    lda #$01
    sta MMC5_CHR_UPPER      ; Upper 512KB of 1MB CHR -> Banks 384..511
    lda #MENU_TOP_UI_LO     ; $80 -> Bank 384 ($0000-$07FF)
    sta MMC5_BG_BANK0
    lda #MENU_TOP_RING_LO   ; $82 + menu_ring_shown -> Banks 386..409 ($0800-$0FFF)
    clc
    adc menu_ring_shown
    sta MMC5_BG_BANK1
    lda #$02
    sta MMC5_EXRAM_MOD      ; Standard nametable + 64B attribute table mode (NO ExGrafix!)
    lda #$00
    sta irq_stage
    lda #$3F                ; Menu mid-screen CHR split at scanline 63 ($3F) before row 8
    sta MMC5_IRQ_LINE
    lda #$80
    sta MMC5_IRQ_STAT
    lda ZAP_PORT
    and #ZAP_LIGHT
    beq @enable_render
    lda #$01
    sta zap_present

@enable_render:
    lda ppu_mask_val
    sta PPUMASK

    inc frame_lo
    bne :+
    inc frame_hi
:
    lda nmi_flag
    beq @skip_scan
    lda zap_do_scan
    beq @skip_scan
    lda #$00
    sta zap_do_scan
    jsr zap_scan_bands
@skip_scan:
    jsr read_pad1
    jsr apu_tick

    lda #$00
    sta nmi_flag

@exit_early:
    pla
    tay
    pla
    tax
    pla
    rti
.endproc

.proc flip_display_frame
    lda #$00
    sta stream_commit
    sta stream_ready
    lda nt_show_bit
    eor #$01
    sta nt_show_bit
    lda nt_back_hi
    eor #$04
    sta nt_back_hi
    lda wpn_id_pending
    sta wpn_id_shown
    lda wpn_pose_pending
    sta wpn_pose_shown
    lda menu_ring_pending
    sta menu_ring_shown
    rts
.endproc

; Compact 4x-unrolled 32-byte palette upload every VBlank (~310 cycles)
.proc upload_palette
    bit PPUSTATUS
    lda #$3F
    sta PPUADDR
    lda #$00
    sta PPUADDR
    tax
    lda frame_lo
    and #$01
    bne @pal_b
@pal_a_lp:
    lda pal_buf_a,x
    sta PPUDATA
    lda pal_buf_a+1,x
    sta PPUDATA
    lda pal_buf_a+2,x
    sta PPUDATA
    lda pal_buf_a+3,x
    sta PPUDATA
    inx
    inx
    inx
    inx
    cpx #16
    bne @pal_a_lp
    ldx #$00
@spr_a_lp:
    lda spr_pal_a,x
    sta PPUDATA
    lda spr_pal_a+1,x
    sta PPUDATA
    lda spr_pal_a+2,x
    sta PPUDATA
    lda spr_pal_a+3,x
    sta PPUDATA
    inx
    inx
    inx
    inx
    cpx #16
    bne @spr_a_lp
    lda #$00
    sta pal_dirty
    rts

@pal_b:
@pal_b_lp:
    lda pal_buf_b,x
    sta PPUDATA
    lda pal_buf_b+1,x
    sta PPUDATA
    lda pal_buf_b+2,x
    sta PPUDATA
    lda pal_buf_b+3,x
    sta PPUDATA
    inx
    inx
    inx
    inx
    cpx #16
    bne @pal_b_lp
    ldx #$00
@spr_b_lp:
    lda spr_pal_b,x
    sta PPUDATA
    lda spr_pal_b+1,x
    sta PPUDATA
    lda spr_pal_b+2,x
    sta PPUDATA
    lda spr_pal_b+3,x
    sta PPUDATA
    inx
    inx
    inx
    inx
    cpx #16
    bne @spr_b_lp
    lda #$00
    sta pal_dirty
    rts
.endproc

.proc read_pad1
    lda pad1
    sta pad1_prev
    jsr @sample
    lda nmi_tmp
@retry:
    sta pad1
    jsr @sample
    lda nmi_tmp
    cmp pad1
    bne @retry
    lda pad1_prev
    eor #$FF
    and pad1
    ora pad1_new
    sta pad1_new
    rts
@sample:
    lda #$01
    sta JOY1
    lda #$00
    sta JOY1
    ldx #$08
:   lda JOY1
    and #$03
    cmp #$01
    rol nmi_tmp
    dex
    bne :-
    rts
.endproc

; MMC5 Scanline IRQ Handler:
;   Stage 0 (Menu scanline 63): switches BG CHR banks to bottom UI + bottom Ring inside HBlank, arms $DF.
;   Stage 1 (Scanline 223): forced-blank upload of <=200 tiles (5+ lines safety margin before NMI!).
.proc irq
    pha
    txa
    pha
    tya
    pha

    lda MMC5_IRQ_STAT       ; acknowledge IRQ
    lda irq_stage
    bne @blank_223

    ; Stage 0 (Menu sl:63): wait into HBlank (~dot 265), switch to bottom 2KB banks & arm sl:223
    ldx #8
:   dex
    bne :-
    lda #$01
    sta MMC5_CHR_UPPER
    lda #MENU_BOT_UI_LO     ; $81 -> Bank 385 ($0000-$07FF)
    sta MMC5_BG_BANK0
    lda #MENU_BOT_RING_LO   ; $9A + menu_ring_shown -> Banks 410..433 ($0800-$0FFF)
    clc
    adc menu_ring_shown
    sta MMC5_BG_BANK1
    lda #$01
    sta irq_stage
    lda #$DF
    sta MMC5_IRQ_LINE
    lda #$80
    sta MMC5_IRQ_STAT
    jmp @irq_done

@blank_223:
    ; Wait into HBlank of scanline 223, disable rendering for safe forced-blank VRAM bandwidth
    ldx #13
:   dex
    bne :-
    lda #$00
    sta PPUMASK

    lda stream_state
    bne :+
    jmp @irq_done
:   cmp #$01
    bne @chk_state2_irq

    ; State 1 IRQ: upload slots 0..199 to NT_back + $0000 (~1,320 cyc -> finishes ~5.3 lines before NMI)
    lda stream_ready
    bne :+
    jmp @irq_done
:   bit PPUSTATUS
    lda nt_back_hi
    sta PPUADDR
    lda #$00
    sta PPUADDR
    lda #$60                ; temporary RTS at slot 200
    sta SLED_S1A
    jsr SLED_START
    lda #$A9
    sta SLED_S1A
    inc stream_half_done
    jmp @irq_done

@chk_state2_irq:
    cmp #$02
    bne @chk_state3_irq

    ; State 2 IRQ: upload slots 300..499 to NT_back + $012C (~1,320 cyc)
    lda stream_ready
    bne :+
    jmp @irq_done
:   bit PPUSTATUS
    lda nt_back_hi
    clc
    adc #$01
    sta PPUADDR
    lda #$2C
    sta PPUADDR
    lda #$60                ; temporary RTS at slot 500
    sta SLED_S2A
    jsr SLED_S1B
    lda #$A9
    sta SLED_S2A
    inc stream_half_done
    jmp @irq_done

@chk_state3_irq:
    cmp #$03
    bne @state4_irq

    ; State 3 IRQ: upload slots 600..799 to NT_back + $0258 (~1,320 cyc)
    lda stream_ready
    bne :+
    jmp @irq_done
:   bit PPUSTATUS
    lda nt_back_hi
    clc
    adc #$02
    sta PPUADDR
    lda #$58
    sta PPUADDR
    lda #$60                ; temporary RTS at slot 800
    sta SLED_S3A
    jsr SLED_S2B
    lda #$A9
    sta SLED_S3A
    inc stream_half_done
    jmp @irq_done

@state4_irq:
    lda game_state
    cmp #STATE_TITLE
    beq @menu_attr_irq

    ; Gameplay State 4 IRQ: copy ExRAM $5C00-$5C7F (128B 4x32 = ~1,152 cyc) if not Zapper-scanning
    lda zap_do_scan
    bne @irq_done
    lda #$02
    sta MMC5_EXRAM_MOD
    ldx #$1F
@ex_irq_loop:
    lda COMP_EXRAM+$00,x
    sta MMC5_EXRAM+$00,x
    lda COMP_EXRAM+$20,x
    sta MMC5_EXRAM+$20,x
    lda COMP_EXRAM+$40,x
    sta MMC5_EXRAM+$40,x
    lda COMP_EXRAM+$60,x
    sta MMC5_EXRAM+$60,x
    dex
    bpl @ex_irq_loop
    lda #$01
    sta MMC5_EXRAM_MOD
    inc stream_half_done
    jmp @irq_done

@menu_attr_irq:
    ; Menu State 4 IRQ: upload 64B standard NES attribute table to NT_back + $03C0 (~920 cyc)
    bit PPUSTATUS
    lda nt_back_hi
    clc
    adc #$03
    sta PPUADDR
    lda #$C0
    sta PPUADDR
    ldx #$00
@attr_lp:
    lda COMP_EXRAM,x
    sta PPUDATA
    inx
    cpx #$40
    bne @attr_lp
    inc stream_half_done

@irq_done:
    pla
    tay
    pla
    tax
    pla
    rti
.endproc
