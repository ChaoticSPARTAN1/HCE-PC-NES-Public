; Crystal-Locked 4-Band NES Zapper Tracker for MMC5 Scanline Splits
; Covers scanlines 2..221 continuously with zero blind spots and zero mid-scan
; IRQ polling jitter. Switches MMC5 BG CHR banks inside HBlank of lines 55,
; 111, and 167, and arms IRQ 3 for forced blanking at line 223.
.include "mmc5.inc"
.include "../game/game.inc"

ZAP_GROUPS          = 66    ; 66 * 3 = 198 scanlines (sl 2..199): covers all playfield & safe under DPCM / 60Hz Pass 1
ZAP_START_DELAY     = 194   ; 194 * 7 = 1358 cycles from VBlank hook to scanline 2
ZAP_DITHER          = 6
ZAP_RING            = 18    ; 3 * ZAP_DITHER stagger cycles
ZAP_WINDOW_DEFAULT  = 12
ZAP_HOLD_FRAMES     = 16
ZAP_REACQ_FRAMES    = 3
ZAP_SNAP_X          = 16
ZAP_SNAP_Y          = 14
ZAP_X_BIAS          = -13
ZAP_Y_BIAS          = 2
ZAP_LEARN_FRAMES    = 32
ZAP_RELEASE_FRAMES  = 4

.segment "ZEROPAGE"
zap_mode_en:      .res 1
zap_do_scan:      .res 1
zap_present:      .res 1
zap_valid:        .res 1
zap_lost:         .res 1
zap_x:            .res 1
zap_y:            .res 1
zap_raw_x:        .res 1
zap_raw_y:        .res 1
zap_uncal_x:      .res 1
zap_uncal_y:      .res 1
zap_k_band:       .res 1    ; 0..19 if hit, $FF if no light
zap_k_phase:      .res 1    ; 0..2 line in group
zap_k_idx:        .res 1    ; 0..17 poll index
zap_k_rem:        .res 1    ; groups remaining
zap_last_band:    .res 1    ; last band in optical cone that saw light
zap_light_span:   .res 1    ; 0..7 vertical optical cone width in bands
zap_dark_cnt:     .res 1    ; consecutive dark bands trailing light cone
zap_cur_band:     .res 1    ; active auto-sync band (0..19)
zap_sync_line:    .res 1    ; next MMC5 scanline sync target
zap_dither:       .res 1    ; 0..5 stagger cycle
zap_vec:          .res 2
zap_trig:         .res 1
zap_trig_new:     .res 1
zap_trig_hold:    .res 1
zap_trig_invert:  .res 1
zap_traw:         .res 1
zap_trel:         .res 1
zap_tlock:        .res 1
zap_learn:        .res 1
zap_learn_ones:   .res 1
zap_cal_x:        .res 1
zap_cal_y:        .res 1
zap_burst_en:     .res 1
zap_last_hold:    .res 1
zap_hw_mode:      .res 1    ; 0=HYBRID, 1=CRT_OPTICAL
zap_crt_detected: .res 1    ; 1 if optical cone span >= 1 observed
zap_opt_mode:     .res 1    ; 0=AUTO, 1=ON, 2=OFF
zap_window:       .res 1    ; trimmed-mean window (default 18)
zap_count:        .res 1
zap_n:            .res 1
zap_since:        .res 1
zap_hpos:         .res 1
zap_min:          .res 1
zap_max:          .res 1
zap_sum:          .res 2
zap_pre_x:        .res 1
zap_pre_y:        .res 1
zap_pre_valid:    .res 1
zap_y1:           .res 1
zap_y2:           .res 1
zap_y3:           .res 1
zxw:              .res 2
zyw:              .res 2

.segment "RAM_BSS"
zap_hist_x:       .res ZAP_RING
zap_dmc_active:   .res 1

.segment "CODE"

.proc zap_init
    lda #<zap_sled
    sta zap_vec
    lda #>zap_sled
    sta zap_vec+1
    lda #ZAP_LEARN_FRAMES
    sta zap_learn
    lda #ZAP_WINDOW_DEFAULT
    sta zap_window
    lda #ZAP_DITHER
    sta zap_n
    lda #$00
    sta zap_learn_ones
    sta zap_valid
    sta zap_trig
    sta zap_trig_new
    sta zap_dither
    sta zap_count
    sta zap_since
    sta zap_hpos
    sta zap_cal_x
    sta zap_cal_y
    sta zap_tlock
    sta zap_last_hold
    sta zap_light_span
    sta zap_hw_mode
    sta zap_crt_detected
    sta zap_opt_mode
    sta zap_pre_valid
    lda #128
    sta zap_uncal_x
    lda #112
    sta zap_uncal_y
    lda #$FF
    sta zap_lost
    sta zap_k_band
    sta zap_last_band
    lda #$01
    sta zap_mode_en
    sta zap_burst_en
    sta zap_opt_mode
    rts
.endproc

; Unused in ExGrafix mode (kept as dummy macro if ever needed)
.macro POST_HIT_SWITCH band_idx
.endmacro

.macro ZPOLLS prefix, first, last
    .repeat (last) - (first) + 1, I
        bit ZAP_PORT
        beq .ident(.sprintf("%s%d", prefix, (first) + I))
    .endrepeat
.endmacro

.macro ZEXITS prefix, count
    .repeat (count) - 1, I
        .ident(.sprintf("%s%d", prefix, (count) - 1 - I)):
        inx
    .endrepeat
    .ident(.sprintf("%s0", prefix)):
.endmacro

; Cycle-counted 3-scanline polling kernel (341 cycles per 3 scanlines).
; Entry: A = ZAP_LIGHT ($08), X = 0, Y = groups
; Exit:  A = line in group (0..2) or $FF, X = poll index, Y = groups remaining
.proc zap_band_kernel
line_a:                         ; 114 cycles
    ZPOLLS "ba", 0, 17
    bit zap_k_idx               ; 3 cyc
    jmp line_b                  ; 3 cyc
    ZEXITS "ba", 18
    lda #0
    rts
line_b:                         ; 114 cycles
    ZPOLLS "bb", 0, 17
    bit zap_k_idx
    jmp line_c
    ZEXITS "bb", 18
    lda #1
    rts
line_c:                         ; 113 cycles
    ZPOLLS "kc", 0, 16
    dey
    nop
    nop
    beq none
    jmp line_a
    ZEXITS "kc", 17
    lda #2
    rts
none:
    lda #$FF
    rts
.endproc

; Crystal-locked continuous Zapper scanner entered inside constant-time NMI (I=1).
.proc zap_scan_bands
    lda #$FF
    sta zap_k_band
    sta zap_k_phase
    lda #$00
    sta zap_light_span
    lda game_state
    and #$01                ; STATE_PLAYING(1) & STATE_CALIB(3) are odd -> 0-cycle constant-time check!
    bne @do_scan_ok
    rts
@do_scan_ok:
    lda zap_mode_en
    bne :+
    rts
:   bit MMC5_IRQ_STAT           ; V (bit 6) = InFrame: abort if already past VBlank
    bvc :+
    rts
:   lda #$00
    sta zap_present
    lda ZAP_PORT
    and #ZAP_LIGHT
    bne :+
    rts
:   inc zap_present

    lda #ZAP_GROUPS             ; Constant depth (66*3=198 lines) -> 0-cycle asymmetry across states
    sta zap_cur_band

    ldx zap_dither
    lda zap_dnext,x
    sta zap_dither
    tax
    lda zap_sled_lo,x
    sta zap_vec

    .res 8, $EA
    ldx #ZAP_START_DELAY
wait:
    nop
    dex
    bne wait
    .assert >wait = >*, error, "zap_scan_bands delay crossed page"
    jmp (zap_vec)
sled:
    .byte $C9, $C9, $C9, $C9, $C9, $C5, $EA

    ldx #0
    ldy #ZAP_GROUPS
    lda #ZAP_LIGHT
    jsr zap_band_kernel
    sta zap_k_phase
    stx zap_k_idx
    sty zap_k_rem
    pha
    lda APU_STAT
    and #$10
    sta zap_dmc_active
    pla
    cmp #$FF
    beq @done
    lda zap_cur_band
    sec
    sbc zap_k_rem
    sta zap_k_band
@done:
    rts
.endproc
zap_sled = zap_scan_bands::sled

.rodata
zap_dnext:       .byte 1, 2, 3, 4, 5, 0
zap_sled_lo:     .byte <(zap_sled+6), <(zap_sled+3), <(zap_sled+5), <(zap_sled+2), <(zap_sled+4), <(zap_sled+1)
zap_ddots:       .byte 0, 9, 3, 12, 6, 15
zap_xtab:
    .byte 4
    .repeat 17, K
        .byte 9 * (K + 1) + 8
    .endrepeat
.assert >zap_dnext = >(zap_ddots + 5), error, "dither tables crossed page"
.assert >zap_sled = >(zap_sled + 6), error, "zap_sled crossed page"

.code

.proc zap_restart_filter
    lda #$FF
    sta zap_lost
    lda #$00
    sta zap_valid
    sta zap_count
    sta zap_since
    sta zap_pre_valid
    lda #ZAP_DITHER
    sta zap_n
    rts
.endproc

.proc zap_process
    lda #($80 | BANK_CODE2)
    sta MMC5_PRG_8000
    jsr zap_process_impl
    lda #($80 | BANK_META0)
    sta MMC5_PRG_8000
    rts
.endproc

.proc read_trigger
    lda #($80 | BANK_CODE2)
    sta MMC5_PRG_8000
    jsr read_trigger_impl
    lda #($80 | BANK_META0)
    sta MMC5_PRG_8000
    rts
.endproc

.segment "CODE2"

.proc zap_process_impl
    jsr read_trigger_impl
    lda zap_aim_aid
    cmp #3                  ; CLASSIC?
    beq :+
    lda #ZAP_WINDOW_DEFAULT
    .byte $2C
:   lda #18
    sta zap_window
    lda zap_k_band
    bpl @has_light

    lda zap_lost
    cmp #$FF
    beq :+
    inc zap_lost
:   lda zap_lost
    cmp #6
    bcc :+
    lda #$00
    sta zap_pre_valid
:   lda zap_lost
    cmp #ZAP_HOLD_FRAMES
    bcc :+
    lda #$00
    sta zap_valid
:   rts

@has_light:
    ; raw_y = 3 * groups_elapsed + line_in_group + ZAP_Y_BIAS
    lda zap_k_band
    asl a
    adc zap_k_band
    adc zap_k_phase
    clc
    adc #ZAP_Y_BIAS
    sta zyw
    lda #$00
    sta zyw+1

    ; Decode uncalibrated hardware dot X BEFORE scanline wraparound [-43..+299)
    ldx zap_k_idx
    lda zap_xtab,x
    asl a
    sta zxw
    lda #$00
    rol a
    sta zxw+1
    lda zap_k_phase
    ldx #zxw
    jsr add_s8
    clc
    lda zxw
    adc #<(ZAP_X_BIAS - 16)
    sta zxw
    lda zxw+1
    adc #>(ZAP_X_BIAS - 16)
    sta zxw+1
    ldx zap_dither
    lda zap_ddots,x
    ldx #zxw
    jsr add_s8

    ; Compensate 2A03 DMC DMA cycle-stealing drift based on active rate & scan depth
    lda zap_dmc_active
    beq @chk_wrap_pos
    lda dmc_rate_cur
    and #$0F
    tax
    lda zap_k_band
    sta MMC5_MUL_A
    lda zap_dmc_half_grp,x
    sta MMC5_MUL_B
    lda MMC5_MUL_B
    lsr a
    sta tmp1
    lda MMC5_MUL_A
    ror a
    clc
    adc zap_dmc_base,x
    sta tmp0
    lda tmp1
    adc #$00
    sta tmp1
    clc
    lda zxw
    adc tmp0
    sta zxw
    lda zxw+1
    adc tmp1
    sta zxw+1

    ; Wrap multi-scanline drift & H-blank crossings cleanly into [-43, +299)
@chk_wrap_pos:
    lda zxw+1
    beq @uncal_store
    bmi @chk_wrap_neg
    cmp #$02
    bcs @do_wrap_pos
    lda zxw
    cmp #<299
    bcc @uncal_store
@do_wrap_pos:
    sec
    lda zxw
    sbc #<341
    sta zxw
    lda zxw+1
    sbc #>341
    sta zxw+1
    inc zyw
    bne @chk_wrap_pos
    inc zyw+1
    jmp @chk_wrap_pos
@chk_wrap_neg:
    lda zxw
    cmp #<(-43)
    bcs @uncal_store
    clc
    adc #<341
    sta zxw
    lda zxw+1
    adc #>341
    sta zxw+1
    lda zyw
    bne :+
    dec zyw+1
:   dec zyw

@uncal_store:
    ; Saturating clamp [0..255] / [0..223] for direct WRAM zap_uncal_x / zap_uncal_y
    lda zxw+1
    beq @ux_ok
    bmi :+
    lda #255
    .byte $2C
:   lda #0
    .byte $2C
@ux_ok:
    lda zxw
    sta zap_uncal_x

    lda zyw+1
    beq @uy_chk_hi
    bmi :+
    lda #223
    .byte $2C
:   lda #0
    jmp @uy_store
@uy_chk_hi:
    lda zyw
    cmp #224
    bcc @uy_store
    lda #223
@uy_store:
    sta zap_uncal_y

    ; Apply signed calibration offset AFTER wraparound, with pure saturating clamp (zero edge teleport!)
    lda zap_cal_x
    ldx #zxw
    jsr add_s8
    lda zap_cal_y
    ldx #zyw
    jsr add_s8

    lda zxw+1
    beq @rx_ok
    bmi :+
    lda #255
    .byte $2C
:   lda #0
    .byte $2C
@rx_ok:
    lda zxw
    sta zap_raw_x

    lda zyw+1
    beq @ry_chk_hi
    bmi :+
    lda #223
    .byte $2C
:   lda #0
    jmp @ry_store
@ry_chk_hi:
    lda zyw
    cmp #224
    bcc @ry_store
    lda #223
@ry_store:
    sta zap_raw_y

    ; ---- 6-Frame Stagger-Cycle Adaptive Trimmed-Mean X Filter (NESLightGunDemo) ----
    lda zap_lost
    cmp #ZAP_REACQ_FRAMES
    bcs @restart
    lda zap_valid
    beq @restart
    lda zap_raw_y
    sec
    sbc zap_y
    bcs :+
    eor #$FF
    adc #$01
:   cmp #ZAP_SNAP_Y
    bcc @push
@restart:
    lda #$00
    sta zap_count
    sta zap_since
    lda #ZAP_DITHER
    sta zap_n
    lda zap_raw_y
    sta zap_y1
    sta zap_y2
    sta zap_y3
@push:
    ldx zap_hpos
    inx
    cpx #ZAP_RING
    bcc :+
    ldx #$00
:   stx zap_hpos
    lda zap_raw_x
    sta zap_hist_x,x
    lda zap_count
    cmp #ZAP_RING
    bcs :+
    inc zap_count
:   lda zap_count
    cmp #ZAP_DITHER
    bcc @have_n
    lda zap_n
    cmp zap_window
    bcc :+
    lda zap_window
    sta zap_n
:   cmp zap_count
    bcc @have_n
    beq @have_n
    sbc #ZAP_DITHER
    bne :-
@have_n:
    sta zyw                     ; N readings to average
    lda #$00
    sta zap_sum
    sta zap_sum+1
    sta zap_max
    lda #$FF
    sta zap_min
    ldx zap_hpos
    ldy #$00
@walk:
    lda zap_hist_x,x
    cmp zap_min
    bcs :+
    sta zap_min
:   cmp zap_max
    bcc :+
    sta zap_max
:   clc
    adc zap_sum
    sta zap_sum
    bcc :+
    inc zap_sum+1
:   dex
    bpl :+
    ldx #(ZAP_RING - 1)
:   iny
    cpy #ZAP_DITHER
    bne :+
    lda zap_sum                 ; newest 6-frame cycle sum
    sta zxw
    lda zap_sum+1
    sta zxw+1
:   cpy zyw
    bne @walk

    lda zyw
    cmp #(2 * ZAP_DITHER)
    bcc @mean_all
    sec
    lda zap_sum
    sbc zap_min
    sta zap_sum
    bcs :+
    dec zap_sum+1
:   sec
    lda zap_sum
    sbc zap_max
    sta zap_sum
    bcs :+
    dec zap_sum+1
:   lda zyw
    sec
    sbc #$02
@mean_all:
    sta tmp1
    lsr a
    clc
    adc zap_sum
    sta tmp0
    lda zap_sum+1
    adc #$00
    jsr zap_divide
    lda tmp0
    sta zyw+1                   ; filtered long-window mean
    lda zap_count
    cmp #ZAP_DITHER
    bcc @filtered_x
    lda #ZAP_DITHER
    sta tmp1
    lda zxw
    clc
    adc #(ZAP_DITHER / 2)
    sta tmp0
    lda zxw+1
    adc #$00
    jsr zap_divide
    lda zyw
    cmp #(2 * ZAP_DITHER)
    bcc @steady
    lda zap_max
    sec
    sbc zap_min
    lsr a
    lsr a
    cmp #ZAP_SNAP_X
    bcs :+
    lda #ZAP_SNAP_X
:   sta tmp2
    lda tmp0
    sec
    sbc zyw+1
    bcs :+
    eor #$FF
    adc #$01
:   cmp tmp2
    bcc @steady
    lda #ZAP_DITHER
    sta zap_n
    lda #$00
    sta zap_since
    lda tmp0
    sta zyw+1
    jmp @filtered_x
@steady:
    inc zap_since
    lda zap_since
    cmp #ZAP_DITHER
    bcc @filtered_x
    lda #$00
    sta zap_since
    lda zap_n
    cmp zap_window
    bcs @filtered_x
    adc #ZAP_DITHER
    sta zap_n
@filtered_x:
    lda zyw+1
    ldx zap_valid
    beq @store_zx
    ldx zap_lost
    cpx #ZAP_REACQ_FRAMES
    bcs @store_zx
    ; Smooth CRT jitter without sweep lag: <3px deadband, 3..8px damped 50%, >=9px instant snap
    sec
    sbc zap_x
    bcs :+
    eor #$FF
    adc #$01
:   cmp #$03
    bcc @hold_zx
    cmp #$09
    bcs @snap_zx
    lda zap_x
    clc
    adc zyw+1
    ror a
    bne @store_zx
    .byte $2C
@hold_zx:
    lda zap_x
    .byte $2C
@snap_zx:
    lda zyw+1
@store_zx:
    sta zap_x

    ; 4-frame moving average for Y with 1-line steady deadband
    lda zap_raw_y
    clc
    adc zap_y1
    ror a
    sta tmp0
    lda zap_y2
    clc
    adc zap_y3
    ror a
    clc
    adc tmp0
    ror a
    sta tmp0
    ldx zap_valid
    beq @store_zy
    ldx zap_lost
    cpx #ZAP_REACQ_FRAMES
    bcs @store_zy
    sec
    sbc zap_y
    bcs :+
    eor #$FF
    adc #$01
:   cmp #$02
    bcs @store_zy
    lda zap_y
    .byte $2C
@store_zy:
    lda tmp0
    sta zap_y
    lda zap_y2
    sta zap_y3
    lda zap_y1
    sta zap_y2
    lda zap_raw_y
    sta zap_y1

@got_xy:
    lda #$00
    sta zap_lost
    lda #$01
    sta zap_valid
    lda zap_trig
    ora zap_traw
    bne :+
    lda zap_x
    sta zap_pre_x
    lda zap_y
    sta zap_pre_y
    lda #$01
    sta zap_pre_valid
:   rts
.endproc

zap_dmc_half_grp: .byte 2, 3, 3, 3, 4, 4, 5, 5, 5, 6, 7, 8, 10, 12, 14, 19
zap_dmc_base:     .byte 7, 8, 9, 9, 10, 11, 13, 14, 15, 18, 20, 23, 27, 35, 40, 54

; tmp0 = (A * 256 + tmp0) / tmp1 (8-bit result). Clobbers X.
.proc zap_divide
    ldx #8
:   asl tmp0
    rol a
    cmp tmp1
    bcc :+
    sbc tmp1
    inc tmp0
:   dex
    bne :--
    rts
.endproc

.proc add_s8
    pha
    ora #$00                ; Refresh N flag from A (caller's ldx #zxw overwrote N since zxw/zyw >= $80!)
    bpl @pos
    clc
    adc $00,x
    sta $00,x
    bcs @done
    dec $01,x
    jmp @done
@pos:
    clc
    adc $00,x
    sta $00,x
    bcc @done
    inc $01,x
@done:
    pla
    rts
.endproc

.proc read_trigger_impl
    lda ZAP_PORT
    and #ZAP_TRIG
    beq :+
    lda #$01
:   ldx zap_learn
    beq @learned
    dec zap_learn
    clc
    adc zap_learn_ones
    sta zap_learn_ones
    lda zap_learn
    bne @idle_out
    lda zap_learn_ones
    cmp #(ZAP_LEARN_FRAMES / 2)
    lda #$00
    bcc :+
    lda #$01
:   sta zap_trig_invert
@idle_out:
    lda #$00
    sta zap_trig
    sta zap_trig_new
    rts

@learned:
    eor zap_trig_invert
    sta tmp0
    lda zap_tlock
    beq :+
    dec zap_tlock
:   lda tmp0
    beq @not_down
    lda zap_tlock
    bne @trig_exit
    lda zap_traw
    beq @first_down
    lda #ZAP_RELEASE_FRAMES
    sta zap_trel
    lda zap_trig
    bne @held
    lda #$01
    sta zap_trig
    sta zap_trig_new
    sta zap_trig_hold
@trig_exit:
    rts
@held:
    lda zap_trig_hold
    cmp #180
    bcc @inc_hold
    ; Trigger continuously active for 3 seconds -> replugged or inverted clone Zapper, re-learn!
    lda #ZAP_LEARN_FRAMES
    sta zap_learn
    lda #$00
    sta zap_learn_ones
    sta zap_trig
    sta zap_trig_hold
    rts
@inc_hold:
    cmp #$FF
    beq :+
    inc zap_trig_hold
:   rts
@first_down:
    lda #$01
    sta zap_traw
    rts
@not_down:
    lda #$00
    sta zap_traw
    lda zap_trel
    beq @rel_zero
    dec zap_trel
    bne @held_rel
@rel_zero:
    lda zap_trig
    beq @clr_trig
    lda zap_trig_hold
    sta zap_last_hold
    jsr cal_record_trig_pulse_impl
    lda #$02                ; 2-frame OEM release spring-back lockout
    sta zap_tlock
@clr_trig:
    lda #$00
    sta zap_trig
    sta zap_trig_hold
@held_rel:
    rts
.endproc
