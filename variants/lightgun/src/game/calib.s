; Battle Creek Light Gun Calibration Mode, Battery-Backed WRAM Persistence & Telemetry Logger
; All heavy code & tables live in dedicated 8 KB PRG bank BANK_CODE2 = 88 ($8000-$9FFF),
; entered exclusively via small GAMECODE trampolines that restore BANK_META0 on exit.
; IMPORTANT: Code inside SEGMENT "CODE2" MUST NEVER write MMC5_PRG_8000!

.include "../engine/mmc5.inc"
.include "../game/game.inc"

CAL_WRAM_END = $7400

.segment "RAM_BSS"
cal_phase:       .res 1     ; 0 = 4-point optical calibrate, 1 = live Battle Creek test range
cal_pt_idx:      .res 1     ; 0..3 current target index
cal_tx:          .res 1     ; current target X
cal_ty:          .res 1     ; current target Y
cal_sum_x_lo:    .res 1
cal_sum_x_hi:    .res 1
cal_sum_y_lo:    .res 1
cal_sum_y_hi:    .res 1
cal_prev_x:      .res 1
cal_prev_y:      .res 1
cal_shots_sess:  .res 1
cal_hits_sess:   .res 1
cal_bot_dir:     .res 1     ; 0 = right, 1 = left
cal_bot_div:     .res 1
cal_lod_idx:     .res 1     ; 0..2 -> LOD {5, 4, 3}
cal_need_stamp:  .res 1     ; set to 1 when transitioning Pass 1 -> Pass 2
cal_retry_f:     .res 1     ; multi-frame retry counter on Pass 1 trigger pull
cal_avg_span:    .res 1     ; mean vertical optical cone width (bands 0..7)
cal_dx_span:     .res 1     ; signed horizontal linearity (pt2_ux - pt1_ux)
cal_pt_ux:       .res 4
cal_pt_uy:       .res 4
cal_pt_span:     .res 4
cal_tmp0:        .res 1
cal_tmp1:        .res 1
cal_tmp2:        .res 1
opt_flash_state: .res 1     ; 0=idle, 1=black baseline frame, 2=white target box frame
opt_bot_idx:     .res 1
opt_hit_bot:     .res 1
opt_dark_ok:     .res 1
opt_burst_lock:  .res 1
opt_watchdog:    .res 1
opt_pending_fire:.res 1
zap_aim_aid:     .res 1     ; 0=FAST, 1=BEACON, 2=AUTO-BN, 3=CLASSIC
opt_last_res:    .res 1     ; 0=none/off, 1=opt_miss, 2=opt_hit, 3=glare_abort
cal_crt_thresh:  .res 1     ; 0=$07(20 IRE), 1=$17(45 IRE), 2=$10(65 IRE), 3=$20+(dim CRT)
cal_probe_st:    .res 1     ; 0=idle
cal_p1_bg_col:   .res 1     ; $20 pure peak white (matches NESLightGunDemo)

; ============================================================================
; GAMECODE Trampolines ($A000-$BFFF, always mapped)
; ============================================================================
.segment "GAMECODE"

.proc cal_wram_init
    lda #($80 | BANK_CODE2)
    sta MMC5_PRG_8000
    jsr cal_wram_init_impl
    lda #($80 | BANK_META0)
    sta MMC5_PRG_8000
    rts
.endproc

.proc zap_should_opt_flash
    lda #($80 | BANK_CODE2)
    sta MMC5_PRG_8000
    jsr zap_should_opt_flash_impl
    pha
    lda #($80 | BANK_META0)
    sta MMC5_PRG_8000
    pla
    rts
.endproc

.proc opt_draw_bot_whitebox
    lda #($80 | BANK_CODE2)
    sta MMC5_PRG_8000
    jsr opt_draw_bot_whitebox_impl
    lda #($80 | BANK_META0)
    sta MMC5_PRG_8000
    rts
.endproc

.proc opt_find_next_bot
    pha
    lda #($80 | BANK_CODE2)
    sta MMC5_PRG_8000
    pla
    jsr opt_find_next_bot_impl
    pha
    lda #($80 | BANK_META0)
    sta MMC5_PRG_8000
    pla
    rts
.endproc

.proc weapon_init
    lda #($80 | BANK_CODE2)
    sta MMC5_PRG_8000
    jsr weapon_init_impl
    lda #($80 | BANK_META0)
    sta MMC5_PRG_8000
    rts
.endproc

; Entry: A = shot kind (0..4), X = hit_flag (0/1)
.proc cal_log_shot
    pha
    lda #($80 | BANK_CODE2)
    sta MMC5_PRG_8000
    pla
    jsr cal_log_shot_impl
    lda #($80 | BANK_META0)
    sta MMC5_PRG_8000
    rts
.endproc

.proc calib_enter
    lda #($80 | BANK_CODE2)
    sta MMC5_PRG_8000
    jsr calib_enter_impl
    lda #($80 | BANK_META0)
    sta MMC5_PRG_8000
    rts
.endproc

; Exit: A = 1 to exit to Settings Menu, 0 to continue; sets cal_need_stamp=1 on Pass 1 -> Pass 2
.proc calib_tick
    lda #($80 | BANK_CODE2)
    sta MMC5_PRG_8000
    jsr calib_tick_impl
    pha
    lda #($80 | BANK_META0)
    sta MMC5_PRG_8000
    pla
    rts
.endproc

.proc calib_draw_hud
    lda #($80 | BANK_CODE2)
    sta MMC5_PRG_8000
    jsr calib_draw_hud_impl
    lda #($80 | BANK_META0)
    sta MMC5_PRG_8000
    rts
.endproc

.proc objective_tick
    lda #($80 | BANK_CODE2)
    sta MMC5_PRG_8000
    jsr objective_tick_impl
    lda #($80 | BANK_META0)
    sta MMC5_PRG_8000
    rts
.endproc

.proc menu_tick
    lda #($80 | BANK_CODE2)
    sta MMC5_PRG_8000
    jsr menu_tick_impl
    pha
    lda #($80 | BANK_META0)
    sta MMC5_PRG_8000
    pla
    rts
.endproc

.proc combat_init
    lda #($80 | BANK_CODE2)
    sta MMC5_PRG_8000
    jsr combat_init_impl
    lda #($80 | BANK_META0)
    sta MMC5_PRG_8000
    rts
.endproc

.proc combat_bot_shoot_player
    lda #($80 | BANK_CODE2)
    sta MMC5_PRG_8000
    jsr combat_bot_shoot_player_impl
    lda #($80 | BANK_META0)
    sta MMC5_PRG_8000
    rts
.endproc

.proc combat_throw_grenade
    pha
    lda #($80 | BANK_CODE2)
    sta MMC5_PRG_8000
    pla
    jsr combat_throw_grenade_impl
    php
    lda #($80 | BANK_META0)
    sta MMC5_PRG_8000
    plp
    rts
.endproc

.proc tick_drops_and_sticky
    lda #($80 | BANK_CODE2)
    sta MMC5_PRG_8000
    jsr tick_drops_and_sticky_impl
    tax
    lda #($80 | BANK_META0)
    sta MMC5_PRG_8000
    txa
    rts
.endproc

.proc spawn_bot_drop
    lda #($80 | BANK_CODE2)
    sta MMC5_PRG_8000
    jsr spawn_bot_drop_impl
    lda #($80 | BANK_META0)
    sta MMC5_PRG_8000
    rts
.endproc

.proc check_world_drops
    lda #($80 | BANK_CODE2)
    sta MMC5_PRG_8000
    jsr check_world_drops_impl
    tax
    lda #($80 | BANK_META0)
    sta MMC5_PRG_8000
    txa
    rts
.endproc

.proc pp_charge_tick
    lda #($80 | BANK_CODE2)
    sta MMC5_PRG_8000
    jsr pp_charge_tick_impl
    tax
    lda #($80 | BANK_META0)
    sta MMC5_PRG_8000
    txa
    rts
.endproc

.proc weapon_draw_pp_fx
    lda #($80 | BANK_CODE2)
    sta MMC5_PRG_8000
    jsr weapon_draw_pp_fx_impl
    lda #($80 | BANK_META0)
    sta MMC5_PRG_8000
    rts
.endproc

.proc weapon_draw_flash
    lda #($80 | BANK_CODE2)
    sta MMC5_PRG_8000
    jsr weapon_draw_flash_impl
    lda #($80 | BANK_META0)
    sta MMC5_PRG_8000
    rts
.endproc

.proc combat_fire_pp_overcharge
    lda #($80 | BANK_CODE2)
    sta MMC5_PRG_8000
    jsr combat_fire_pp_overcharge_impl
    lda #($80 | BANK_META0)
    sta MMC5_PRG_8000
    rts
.endproc

.proc hud_draw_dmg_edge
    lda #($80 | BANK_CODE2)
    sta MMC5_PRG_8000
    jsr hud_draw_dmg_edge_impl
    lda #($80 | BANK_META0)
    sta MMC5_PRG_8000
    rts
.endproc

; Return displayed 1P ID in A (WPN_FLAG / WPN_BALL when carrying objective, else wpn_id).
; Must not touch MMC5_PRG_8000 because weapon_sync_palettes calls it with BANK_META2 mapped.
.proc weapon_get_disp_id
    lda game_mode
    cmp #MODE_CTF
    bne @chk_ball
    lda ctf_flag_carrier
    cmp #1
    bne @use_wpn
    lda #WPN_FLAG
    rts
@chk_ball:
    cmp #MODE_ODDBALL
    bne @use_wpn
    lda ball_carrier
    cmp #1
    bne @use_wpn
    lda #WPN_BALL
    rts
@use_wpn:
    lda wpn_id
    rts
.endproc

.proc weapon_select_carrier_pose
    lda #($80 | BANK_CODE2)
    sta MMC5_PRG_8000
    jsr weapon_select_carrier_pose_impl
    php
    lda #($80 | BANK_META0)
    sta MMC5_PRG_8000
    plp
    rts
.endproc

; ============================================================================
; CODE2 Implementation ($8000-$9FFF in PRG Bank 88 — NEVER touch MMC5_PRG_8000!)
; ============================================================================
.segment "CODE2"

; Wide CRT calibration targets (spread across uniform-bright Pass 1 field)
cal_pts_x:     .byte 128,  72, 184, 128
cal_pts_y:     .byte 112,  80,  80, 164
cal_lod_seq:   .byte 5, 4, 3
cal_lod_sy:    .byte 152, 144, 136
opt_lod_cols:  .byte 5, 5, 5, 6, 6, 6, 6, 6
opt_lod_rows:  .byte 2, 2, 2, 3, 3, 3, 4, 4
opt_lod_halfw: .byte 13, 13, 13, 15, 15, 15, 15, 15

cal_digit_tiles:
    .byte $20, $22, $24, $26, $28, $2A, $2C, $2E, $30, $32
cal_badge_tiles:
    .byte $34, $36, $38, $3A, $3C, $3E, $40
cal_ret_l_tiles:
    .byte $00, $04, $00, $00, $04, $08, $0C
cal_ret_r_tiles:
    .byte $02, $06, $02, $02, $06, $0A, $0E

; Ring buffer byte offsets for slots 0..59 (CAL_WRAM_LOG + slot * 8)
cal_log_addr_lo:
    .repeat CAL_LOG_CAP, I
        .byte <(CAL_WRAM_LOG + I * 8)
    .endrepeat
cal_log_addr_hi:
    .repeat CAL_LOG_CAP, I
        .byte >(CAL_WRAM_LOG + I * 8)
    .endrepeat

; Compute XOR checksum over $7200..$721E XOR $A5 -> returns A
.proc cal_compute_chk
    lda #$A5
    ldx #30
@lp:
    eor CAL_WRAM_HDR,x
    dex
    bpl @lp
    rts
.endproc

.proc cal_write_chk
    jsr cal_compute_chk
    sta CAL_WRAM_HDR + $1F
    rts
.endproc

; Clamp signed A to [-96, +96] ($A0..$FF, $00..$60)
.proc cal_clamp_x
    bmi @neg
    cmp #97
    bcc @ok
    lda #96
    rts
@neg:
    cmp #$A0                ; -96
    bcs @ok
    lda #$A0
@ok:
    rts
.endproc

; Clamp signed A to [-64, +64] ($C0..$FF, $00..$40)
.proc cal_clamp_y
    bmi @neg
    cmp #65
    bcc @ok
    lda #64
    rts
@neg:
    cmp #$C0                ; -64
    bcs @ok
    lda #$C0
@ok:
    rts
.endproc

.proc cal_clear_ring_buf
    lda #$00
    tax
:   sta CAL_WRAM_LOG,x
    sta CAL_WRAM_LOG + $F0,x
    inx
    cpx #$F0
    bne :-
    rts
.endproc

.proc cal_wram_reset_impl
    lda #$00
    sta zap_cal_x
    sta zap_cal_y
    sta zap_hw_mode
    sta zap_crt_detected
    sta zap_opt_mode
    sta zap_aim_aid
    sta opt_last_res
    sta cal_crt_thresh
    sta cal_probe_st
    sta cal_avg_span
    sta cal_dx_span
    lda #$20
    sta cal_p1_bg_col
    jsr zap_restart_filter
    lda #$00
    ldx #31
:   sta CAL_WRAM_HDR,x
    dex
    bpl :-
    lda #$42                ; 'B'
    sta CAL_WRAM_HDR + 0
    lda #$43                ; 'C'
    sta CAL_WRAM_HDR + 1
    lda #$41                ; 'A'
    sta CAL_WRAM_HDR + 2
    lda #$4C                ; 'L'
    sta CAL_WRAM_HDR + 3
    lda #$02                ; Version 2
    sta CAL_WRAM_HDR + 4
    lda #$01
    sta zap_burst_en
    sta zap_opt_mode
    sta CAL_WRAM_HDR + 7
    sta CAL_WRAM_HDR + $14
    lda #12
    sta zap_window
    lda #$FF
    sta applied_pal_set
    sta CAL_WRAM_HDR + $0D  ; trig_min_f = $FF
    jsr cal_clear_ring_buf
    jmp cal_write_chk
.endproc

.proc cal_wram_init_impl
    lda CAL_WRAM_HDR + 0
    cmp #$42
    bne @go_bad
    lda CAL_WRAM_HDR + 1
    cmp #$43
    bne @go_bad
    lda CAL_WRAM_HDR + 2
    cmp #$41
    bne @go_bad
    lda CAL_WRAM_HDR + 3
    cmp #$4C
    bne @go_bad
    lda CAL_WRAM_HDR + 4
    cmp #$02
    bne @go_bad
    jsr cal_compute_chk
    cmp CAL_WRAM_HDR + $1F
    beq :+
@go_bad:
    jmp @bad
:

    ; Valid battery-backed save! Load persisted Zapper offsets, auto-detect flags & options.
    lda CAL_WRAM_HDR + 5
    jsr cal_clamp_x
    sta zap_cal_x
    lda CAL_WRAM_HDR + 6
    jsr cal_clamp_y
    sta zap_cal_y
    lda CAL_WRAM_HDR + 7
    and #$01
    sta zap_burst_en

    lda #$00
    sta zap_hw_mode
    sta zap_crt_detected
    lda CAL_WRAM_HDR + $13
    and #$08
    beq :+
    inc zap_hw_mode
:   lda CAL_WRAM_HDR + $13
    and #$10
    beq :+
    inc zap_crt_detected
:   lda CAL_WRAM_HDR + $14
    cmp #$03
    bcc :+
    lda #$00
:   sta zap_opt_mode
    lda #$00
    sta opt_last_res
    lda CAL_WRAM_HDR + $17
    cmp #$04
    bcc :+
    lda #$00
:   sta zap_aim_aid
    cmp #$03
    beq @init_w18
    lda #12
    .byte $2C
@init_w18:
    lda #18
    sta zap_window
    lda #$00
    sta cal_probe_st
    lda #$20
    sta cal_p1_bg_col
    lda CAL_WRAM_HDR + $19
    and #$03
    sta cal_crt_thresh
    lda CAL_WRAM_HDR + $15
    sta cal_avg_span
    lda CAL_WRAM_HDR + $16
    sta cal_dx_span

    ; Ensure log_head / log_count sanity if ever externally modified
    lda CAL_WRAM_HDR + $10
    cmp #CAL_LOG_CAP
    bcc :+
    lda #0
    sta CAL_WRAM_HDR + $10
:   lda CAL_WRAM_HDR + $11
    cmp #(CAL_LOG_CAP + 1)
    bcc @done
    lda #CAL_LOG_CAP
    sta CAL_WRAM_HDR + $11
@done:
    rts
@bad:
    jmp cal_wram_reset_impl
.endproc

.proc cal_sync_hdr_flags
    lda CAL_WRAM_HDR + $13
    and #$E4                ; keep ever_cal (bit 2) & high bits, update live hw bits 0,1,3,4
    ldx zap_present
    beq :+
    ora #$01
:   ldx zap_trig_invert
    beq :+
    ora #$02
:   ldx zap_hw_mode
    beq :+
    ora #$08
:   ldx zap_crt_detected
    beq :+
    ora #$10
:   sta CAL_WRAM_HDR + $13
    lda zap_opt_mode
    sta CAL_WRAM_HDR + $14
    lda cal_avg_span
    sta CAL_WRAM_HDR + $15
    lda cal_dx_span
    sta CAL_WRAM_HDR + $16
    lda zap_aim_aid
    sta CAL_WRAM_HDR + $17
    lda opt_last_res
    sta CAL_WRAM_HDR + $18
    lda cal_crt_thresh
    sta CAL_WRAM_HDR + $19
    rts
.endproc

.proc cal_wram_save_impl
    lda zap_cal_x
    jsr cal_clamp_x
    sta zap_cal_x
    sta CAL_WRAM_HDR + 5
    lda zap_cal_y
    jsr cal_clamp_y
    sta zap_cal_y
    sta CAL_WRAM_HDR + 6
    lda zap_burst_en
    and #$01
    sta zap_burst_en
    sta CAL_WRAM_HDR + 7
    jsr cal_sync_hdr_flags
    jmp cal_write_chk
.endproc

; Entry: A = trigger hold frames (1..255)
.proc cal_record_trig_pulse_impl
    sta cal_tmp0
    beq @done
    sta CAL_WRAM_HDR + $0F  ; last_hold_f
    cmp CAL_WRAM_HDR + $0D  ; < trig_min_f?
    bcs :+
    sta CAL_WRAM_HDR + $0D
:   cmp CAL_WRAM_HDR + $0E  ; > trig_max_f?
    bcc @chk
    sta CAL_WRAM_HDR + $0E
@chk:
    jmp cal_write_chk
@done:
    rts
.endproc

; Entry: A = kind (0=CAL_PT, 1=CAL_RANGE, 2=MATCH_SHOT, 3=PP_OVER, 4=BURST_CLICK), X = hit (0/1)
.proc cal_log_shot_impl
    sta cal_tmp0            ; kind
    stx cal_tmp1            ; hit_flag (0/1)

    ; Update session & lifetime counters
    cmp #2
    bcs @cnt_match
    lda CAL_WRAM_HDR + 9
    cmp #$FF
    beq :+
    inc CAL_WRAM_HDR + 9
:   lda cal_tmp1
    beq @pack_rec
    lda CAL_WRAM_HDR + $0A
    cmp #$FF
    beq :+
    inc CAL_WRAM_HDR + $0A
:   jmp @pack_rec
@cnt_match:
    lda CAL_WRAM_HDR + $0B
    cmp #$FF
    beq :+
    inc CAL_WRAM_HDR + $0B
:   lda cal_tmp1
    beq @pack_rec
    lda CAL_WRAM_HDR + $0C
    cmp #$FF
    beq :+
    inc CAL_WRAM_HDR + $0C
:

@pack_rec:
    ldx CAL_WRAM_HDR + $10  ; log_head
    cpx #CAL_LOG_CAP
    bcc :+
    ldx #0
    stx CAL_WRAM_HDR + $10
:   lda cal_log_addr_lo,x
    sta ptr2
    lda cal_log_addr_hi,x
    sta ptr2 + 1

    ; Byte 0: (kind << 5) | ((wpn_id & 7) << 2) | ((zap_valid & 1) << 1) | (hit_flag & 1)
    lda cal_tmp0
    asl a
    asl a
    asl a
    asl a
    asl a
    sta cal_tmp2
    lda wpn_id
    and #$07
    asl a
    asl a
    ora cal_tmp2
    ldy zap_valid
    beq :+
    ora #$02
:   ora cal_tmp1
    ldy #0
    sta (ptr2),y

    ; Byte 1 & 2: ref_x, ref_y (target if kind==0, else visible bot center, else $FF)
    lda cal_tmp0
    bne @ref_bot
    lda cal_tx
    ldy #1
    sta (ptr2),y
    lda cal_ty
    iny
    sta (ptr2),y
    jmp @uncal_xy
@ref_bot:
    lda bot_vis
    beq @ref_none
    lda bot_sx
    ldy #1
    sta (ptr2),y
    lda bot_sy
    sec
    sbc #18
    bcs :+
    lda #0
:   iny
    sta (ptr2),y
    jmp @uncal_xy
@ref_none:
    lda #$FF
    ldy #1
    sta (ptr2),y
    iny
    sta (ptr2),y

@uncal_xy:
    ; Byte 3 & 4: direct uncalibrated scan coordinates (zap_uncal_x/y)
    lda zap_valid
    beq @no_raw
    lda zap_uncal_x
    ldy #3
    sta (ptr2),y
    lda zap_uncal_y
    iny
    sta (ptr2),y
    jmp @log_aim

@no_raw:
    lda #$FF
    ldy #3
    sta (ptr2),y
    iny
    sta (ptr2),y

@log_aim:
    lda aim_x
    ldy #5
    sta (ptr2),y
    lda aim_y
    iny
    sta (ptr2),y

    ; Byte 7: ((lod_or_pt & $0F) << 4) | min(15, zap_trig_hold)
    lda cal_tmp0
    bne :+
    lda cal_pt_idx
    jmp :++
:   lda bot_lod
:   and #$0F
    asl a
    asl a
    asl a
    asl a
    sta cal_tmp2
    lda zap_trig_hold
    cmp #15
    bcc :+
    lda #15
:   ora cal_tmp2
    ldy #7
    sta (ptr2),y

    ; Advance head, count, seq, update checksum
    inc CAL_WRAM_HDR + $10
    lda CAL_WRAM_HDR + $10
    cmp #CAL_LOG_CAP
    bcc :+
    lda #0
    sta CAL_WRAM_HDR + $10
:   lda CAL_WRAM_HDR + $11
    cmp #CAL_LOG_CAP
    bcs :+
    inc CAL_WRAM_HDR + $11
:   inc CAL_WRAM_HDR + $12
    jsr cal_sync_hdr_flags
    jmp cal_write_chk
.endproc

; ============================================================================
; Battle Creek Interactive Calibration Mode (STATE_CALIB = 3)
; ============================================================================

.proc calib_setup_range_bot
    lda #0
    sta active_bot_idx      ; slot 0
    sta cal_bot_dir
    sta cal_bot_div
    sta cal_lod_idx
    lda #5
    sta bot_lod
    lda #128
    sta bot_sx
    lda #152
    sta bot_sy
    lda #0
    sta bot_dir
    sta bot_angle
    sta hit_flash_bot
    sta bot_respawn_timer
    sta bot_sh_delay
    sta bot_rech_wipe
    sta bot_needles
    lda #BPOSE_WALK0
    sta bot_pose
    lda #BOT_PATROL
    sta bot_ai_state
    lda #MAX_SHIELD
    sta bot_shield
    lda #MAX_HP
    sta bot_hp
    lda #1
    sta bot_vis
    sta bots_vis + 0
    sta bots_top_ok + 0
    lda #0
    sta bots_vis + 1
    sta bots_vis + 2
    lda #BOT_DEAD
    sta bots_ai_state + 1
    sta bots_ai_state + 2
    lda #4
    sta sp_depth_q2
    sta bots_depth_q2 + 0
    lda bot_sx
    sta bots_sx + 0
    lda bot_sy
    sta bots_sy + 0
    lda bot_lod
    sta bots_lod + 0
    lda bot_pose
    sta bots_pose + 0
    lda bot_shield
    sta bots_shield + 0
    lda bot_hp
    sta bots_hp + 0
    lda bot_ai_state
    sta bots_ai_state + 0
    rts
.endproc

.proc cal_set_p1_solid_bg
    ldx #15
:   sta pal_buf_a,x
    sta pal_buf_b,x
    dex
    bpl :-
    ldx #12
:   sta spr_pal_a,x
    sta spr_pal_b,x
    dex
    dex
    dex
    dex
    bpl :-
    lda #1
    sta pal_dirty
    rts
.endproc

.proc cal_apply_p1_pals_impl
    ldx #15
:   lda cal_p1_spr_pal,x
    sta spr_pal_a,x
    sta spr_pal_b,x
    dex
    bpl :-
    lda cal_p1_bg_col
    jmp cal_set_p1_solid_bg
.endproc

.proc cal_restore_hw_bits
    lda #$00
    sta zap_hw_mode
    sta zap_crt_detected
    lda CAL_WRAM_HDR + $13
    and #$08
    beq :+
    inc zap_hw_mode
:   lda CAL_WRAM_HDR + $13
    and #$10
    beq :+
    inc zap_crt_detected
:   rts
.endproc

cal_p1_spr_pal:
    .byte $20, $0F, $16, $30    ; SP0
    .byte $20, $0F, $00, $10    ; SP1 (dim grey NO SIGNAL)
    .byte $20, $0F, $2C, $30    ; SP2 (HUD + reticle + bright cyan/white SIGNAL LOCK)
    .byte $20, $0F, $16, $30    ; SP3 (high-contrast corner brackets + $30 pure-white interior)

.proc calib_enter_impl
    lda zap_cal_x
    sta cal_prev_x
    lda zap_cal_y
    sta cal_prev_y
    lda #0
    sta cal_phase
    sta cal_pt_idx
    sta cal_sum_x_lo
    sta cal_sum_x_hi
    sta cal_sum_y_lo
    sta cal_sum_y_hi
    sta cal_shots_sess
    sta cal_hits_sess
    sta cal_need_stamp
    sta cal_retry_f
    sta cal_probe_st
    sta zap_cal_x
    sta zap_cal_y
    sta zap_hw_mode
    sta zap_crt_detected
    lda #$20                    ; Pure peak white $20 across all 4 Pass 1 points (NESLightGunDemo)
    sta cal_p1_bg_col
    lda cal_pts_x + 0
    sta cal_tx
    lda cal_pts_y + 0
    sta cal_ty
    jsr zap_restart_filter
    jsr calib_setup_range_bot
    jmp cal_apply_p1_pals_impl
.endproc

; Divide signed 16-bit (cal_tmp0=lo, cal_tmp1=hi) by 4 with symmetric rounding -> A (signed s8)
.proc cal_div4_s16
    lda cal_tmp1
    bmi @neg
    lda cal_tmp0
    clc
    adc #2
    sta cal_tmp0
    bcc :+
    inc cal_tmp1
:   lsr cal_tmp1
    ror cal_tmp0
    lsr cal_tmp1
    ror cal_tmp0
    lda cal_tmp0
    rts
@neg:
    ; Negate 16-bit, add 2, shift right 2, negate back
    lda cal_tmp0
    eor #$FF
    clc
    adc #1
    sta cal_tmp0
    lda cal_tmp1
    eor #$FF
    adc #0
    sta cal_tmp1
    lda cal_tmp0
    clc
    adc #2
    sta cal_tmp0
    bcc :+
    inc cal_tmp1
:   lsr cal_tmp1
    ror cal_tmp0
    lsr cal_tmp1
    ror cal_tmp0
    lda cal_tmp0
    eor #$FF
    clc
    adc #1
    rts
.endproc

.proc calib_tick_impl
    lda #0
    sta cal_need_stamp
    lda cal_phase
    beq @pass1_4pt
    jmp @pass2_range

@pass1_4pt:
    ; Track reticle on Pass 1 when photodiode is active
    lda zap_valid
    beq :+
    lda zap_x
    sta aim_x
    lda zap_y
    sta aim_y
:
    ; B or START exits back to Settings Menu restoring previous cal_x/cal_y
    lda pad1_new
    and #(BTN_B | BTN_START)
    beq @chk_skip_p2
    lda cal_prev_x
    sta zap_cal_x
    lda cal_prev_y
    sta zap_cal_y
    jsr cal_restore_hw_bits
    lda #1
    rts

@chk_skip_p2:
    ; If Zapper present and A pressed, skip straight to Pass 2 keeping saved calibration
    lda zap_present
    beq @chk_p1_shot
    lda pad1_new
    and #BTN_A
    beq @chk_p1_shot
    lda cal_prev_x
    sta zap_cal_x
    lda cal_prev_y
    sta zap_cal_y
    jsr cal_restore_hw_bits
    jmp @enter_pass2

@chk_p1_shot:
    lda cal_retry_f
    beq @chk_trig_p1
    dec cal_retry_f
    lda zap_valid
    beq @chk_retry_exp
    lda zap_lost
    cmp #4
    bcs @chk_retry_exp
    lda #0
    sta cal_retry_f
    jmp @p1_hit
@chk_retry_exp:
    lda cal_retry_f
    bne @p1_idle
    jmp @p1_miss
@chk_trig_p1:
    lda zap_trig_new
    bne @do_p1_shot
    lda zap_present
    bne @p1_idle
    lda pad1_new
    and #BTN_A
    bne @do_p1_shot
@p1_idle:
    lda #0
    rts

@do_p1_shot:
    lda zap_valid
    beq @arm_retry
    lda zap_lost
    cmp #4
    bcc @p1_hit
@arm_retry:
    lda #3                      ; Retry optical lock up to 3 frames on uniform-bright field before logging miss
    sta cal_retry_f
    lda #0
    rts
@p1_miss:
    ; Photodiode missed target: if still on $10 mid-grey, auto-bump to $20 white for dim CRTs
    lda cal_p1_bg_col
    cmp #$10
    bne @log_p1_miss
    lda #$20
    sta cal_p1_bg_col
    jsr cal_apply_p1_pals_impl
@log_p1_miss:
    lda #0                  ; CAL_PT
    ldx #0
    jsr cal_log_shot_impl
    lda #SFX_UI_BACK
    jsr apu_play_sfx
    lda #0
    rts

@p1_hit:
    ; Sample pre-trigger steady filtered coordinates (falls back to live zap_x/zap_y)
    ldx cal_pt_idx
    lda zap_pre_valid
    beq @use_live_xy
    lda zap_pre_x
    sta cal_pt_ux,x
    lda zap_pre_y
    jmp @have_sample
@use_live_xy:
    lda zap_x
    sta cal_pt_ux,x
    lda zap_y
@have_sample:
    sta cal_pt_uy,x
    lda zap_light_span
    sta cal_pt_span,x

    lda #0                  ; CAL_PT
    ldx #1
    jsr cal_log_shot_impl

    ; cal_sum_x += (cal_tx - sample_x) signed 16-bit
    ldx cal_pt_idx
    lda cal_tx
    sec
    sbc cal_pt_ux,x
    pha
    lda #0
    sbc #0
    sta cal_tmp1
    pla
    clc
    adc cal_sum_x_lo
    sta cal_sum_x_lo
    lda cal_sum_x_hi
    adc cal_tmp1
    sta cal_sum_x_hi

    ; cal_sum_y += (cal_ty - sample_y) signed 16-bit
    ldx cal_pt_idx
    lda cal_ty
    sec
    sbc cal_pt_uy,x
    pha
    lda #0
    sbc #0
    sta cal_tmp1
    pla
    clc
    adc cal_sum_y_lo
    sta cal_sum_y_lo
    lda cal_sum_y_hi
    adc cal_tmp1
    sta cal_sum_y_hi

    inc cal_pt_idx
    lda cal_pt_idx
    cmp #4
    bcs :+
    jmp @next_pt
:

    ; Finished all 4 points! Compute average offset, linearity span, cone width & persist!
    lda cal_sum_x_lo
    sta cal_tmp0
    lda cal_sum_x_hi
    sta cal_tmp1
    jsr cal_div4_s16
    jsr cal_clamp_x
    sta zap_cal_x

    lda cal_sum_y_lo
    sta cal_tmp0
    lda cal_sum_y_hi
    sta cal_tmp1
    jsr cal_div4_s16
    jsr cal_clamp_y
    sta zap_cal_y

    ; Horizontal linearity: dx_span = pt_ux[2] - pt_ux[1] (true = 112px; < 44px -> CRT optical box mode!)
    lda cal_pt_ux + 2
    sec
    sbc cal_pt_ux + 1
    sta cal_dx_span
    bmi @hw_sat_on
    cmp #44
    bcc @hw_sat_on
    lda #0
    .byte $2C
@hw_sat_on:
    lda #1
    sta zap_hw_mode

    ; Average optical cone width in scanline bands across the 4 points
    lda cal_pt_span + 0
    clc
    adc cal_pt_span + 1
    adc cal_pt_span + 2
    adc cal_pt_span + 3
    adc #2
    lsr a
    lsr a
    sta cal_avg_span
    cmp #$03
    bcc :+
    lda #1
    sta zap_crt_detected
:   jsr zap_restart_filter

    lda CAL_WRAM_HDR + $13
    ora #$04                ; calibrated bit
    sta CAL_WRAM_HDR + $13
    lda CAL_WRAM_HDR + 8
    cmp #$FF
    beq :+
    inc CAL_WRAM_HDR + 8
:   jsr cal_wram_save_impl
    lda #SFX_SLAYER
    jsr apu_play_sfx

@enter_pass2:
    lda #1
    sta cal_phase
    sta cal_need_stamp
    lda #0
    sta cal_retry_f
    sta cal_shots_sess
    sta cal_hits_sess
    sta zap_trig
    sta zap_trig_new
    sta zap_trig_hold
    sta wpn_burst_rem
    lda #16                 ; cooldown guard so 4th point trigger release never leaks a shot into Pass 2
    sta wpn_fire_timer
    jsr calib_setup_range_bot
    lda #0
    rts

@next_pt:
    tax
    lda cal_pts_x,x
    sta cal_tx
    lda cal_pts_y,x
    sta cal_ty
    lda #0
    sta cal_retry_f
    jsr zap_restart_filter
    lda #SFX_UI_FORWARD
    jsr apu_play_sfx
    lda #0
    rts

; ---- Pass 2: Live Battle Creek Test Range ----
@pass2_range:
    ; START saves WRAM & exits cleanly to Settings Menu
    lda pad1_new
    and #BTN_START
    beq @chk_p2_recal
    jsr cal_wram_save_impl
    lda #1
    rts

@chk_p2_recal:
    ; D-pad fine-tune (+/-1px X/Y), or UP/DOWN Y, or wait: in Pass 2 only A restarts Pass 1?
    ; Wait: when Zapper present, player_weapon A = Jump; let UP+A or wait — user asked D-pad fine-tune!
    ; Left/Right fine-tunes zap_cal_x by -/+1px, Up/Down fine-tunes zap_cal_y by -/+1px!
    lda pad1_new
    and #BTN_LEFT
    beq @chk_ft_right
    dec zap_cal_x
    jsr cal_wram_save_impl
    lda #SFX_UI_CURSOR
    jsr apu_play_sfx
@chk_ft_right:
    lda pad1_new
    and #BTN_RIGHT
    beq @chk_ft_up
    inc zap_cal_x
    jsr cal_wram_save_impl
    lda #SFX_UI_CURSOR
    jsr apu_play_sfx
@chk_ft_up:
    lda pad1_new
    and #BTN_UP
    beq @chk_ft_down
    dec zap_cal_y
    jsr cal_wram_save_impl
    lda #SFX_UI_CURSOR
    jsr apu_play_sfx
@chk_ft_down:
    lda pad1_new
    and #BTN_DOWN
    beq @update_target_bot
    inc zap_cal_y
    jsr cal_wram_save_impl
    lda #SFX_UI_CURSOR
    jsr apu_play_sfx

@update_target_bot:
    lda #MAX_HP
    sta player_hp
    lda #MAX_SHIELD
    sta player_shield
    lda #0
    sta active_bot_idx
    sta bots_vis + 1
    sta bots_vis + 2
    lda #1
    sta bot_vis
    sta bots_vis + 0
    sta bots_top_ok + 0

    lda hit_flash_bot
    beq :+
    dec hit_flash_bot
:
    lda bot_ai_state
    cmp #BOT_DEAD
    bne @move_target_bot
    lda #BPOSE_DEATH
    sta bot_pose
    lda bot_respawn_timer
    beq @respawn_target_bot
    cmp #16
    bcc :+
    lda #15
    sta bot_respawn_timer
:   dec bot_respawn_timer
    jmp @sync_target_bot

@respawn_target_bot:
    inc cal_lod_idx
    lda cal_lod_idx
    cmp #3
    bcc :+
    lda #0
    sta cal_lod_idx
:   tax
    lda cal_lod_seq,x
    sta bot_lod
    lda cal_lod_sy,x
    sta bot_sy
    lda #128
    sta bot_sx
    lda #BOT_PATROL
    sta bot_ai_state
    lda #BPOSE_WALK0
    sta bot_pose
    lda #MAX_SHIELD
    sta bot_shield
    lda #MAX_HP
    sta bot_hp
    lda #0
    sta bot_needles
    sta hit_flash_bot
    sta bot_sh_delay
    lda #SFX_RESPAWN
    jsr apu_play_sfx
    jmp @sync_target_bot

@move_target_bot:
    inc cal_bot_div
    lda cal_bot_div
    and #$01
    bne @anim_target_bot
    lda cal_bot_dir
    bne @go_left
    inc bot_sx
    lda bot_sx
    cmp #172
    bcc @anim_target_bot
    lda #1
    sta cal_bot_dir
    jmp @anim_target_bot
@go_left:
    dec bot_sx
    lda bot_sx
    cmp #84
    bcs @anim_target_bot
    lda #0
    sta cal_bot_dir
@anim_target_bot:
    lda frame_lo
    and #$08
    beq :+
    lda #BPOSE_WALK0
    .byte $2C
:   lda #BPOSE_WALK1
    sta bot_pose

@sync_target_bot:
    lda bot_sx
    sta bots_sx + 0
    lda bot_sy
    sta bots_sy + 0
    lda bot_lod
    sta bots_lod + 0
    lda bot_pose
    sta bots_pose + 0
    lda bot_shield
    sta bots_shield + 0
    lda bot_hp
    sta bots_hp + 0
    lda bot_ai_state
    sta bots_ai_state + 0
    lda #4
    sta sp_depth_q2
    sta bots_depth_q2 + 0
    lda #0
    rts
.endproc

; Helper: draw signed 8-bit A as ['-'] + 2 digits at (X=base_x, cal_tmp2=y) using Pal 2
.proc cal_draw_s8_xy
    sta cal_tmp0
    stx cal_tmp1
    lda cal_tmp0            ; refresh N flag after stx
    bpl @pos
    eor #$FF
    clc
    adc #1
    sta cal_tmp0
    lda #SPR_TILE_DASH
    ldx cal_tmp1
    ldy cal_tmp2
    jsr oam_push
    jmp @digits
@pos:
    ; Positive offset: keep column aligned cleanly without sign
@digits:
    lda cal_tmp0
    ldy #0
@tens:
    cmp #10
    bcc @got_t
    sbc #10
    iny
    jmp @tens
@got_t:
    pha
    lda cal_digit_tiles,y
    pha
    lda cal_tmp1
    clc
    adc #8
    tax
    pla
    ldy cal_tmp2
    jsr oam_push
    pla
    tay
    lda cal_digit_tiles,y
    pha
    lda cal_tmp1
    clc
    adc #16
    tax
    pla
    ldy cal_tmp2
    jmp oam_push
.endproc

; Helper: draw unsigned 2-digit A (clamped 0..99) at (X=base_x, cal_tmp2=y) using Pal 2
.proc cal_draw_u8_xy
    cmp #100
    bcc :+
    lda #99
:   stx cal_tmp1
    ldy #0
@tens:
    cmp #10
    bcc @got_t
    sbc #10
    iny
    jmp @tens
@got_t:
    pha
    lda cal_digit_tiles,y
    ldx cal_tmp1
    ldy cal_tmp2
    jsr oam_push
    pla
    tay
    lda cal_digit_tiles,y
    pha
    lda cal_tmp1
    clc
    adc #8
    tax
    pla
    ldy cal_tmp2
    jmp oam_push
.endproc

.proc calib_draw_hud_impl
    lda #2
    sta tmp0
    lda cal_phase
    beq :+
    jmp @draw_p2_hud
:

    ; ---- Pass 1: Bright Optical Bullseye at (cal_tx, cal_ty) + Step 1..4 / 4 + Aim Reticle ----
    lda cal_pt_idx
    clc
    adc #1
    cmp #5
    bcc :+
    lda #4
:   tay
    lda cal_digit_tiles,y
    ldx #12
    ldy #16
    jsr oam_push
    lda #SPR_TILE_DASH
    ldx #21
    ldy #16
    jsr oam_push
    ldy #4
    lda cal_digit_tiles,y
    ldx #30
    ldy #16
    jsr oam_push

    ; Signal Lock indicator square at (42, 16): Cyan Pal 2 when locked, Dim Grey Pal 1 when dark/lost
    lda #1
    ldy zap_valid
    beq :+
    ldy zap_lost
    cpy #3
    bcs :+
    lda #2
:   sta tmp0
    ldx #42
    ldy #16
    lda #SPR_TILE_SHIELD
    jsr oam_push

    ; Open-center high-contrast framing target (leaves ~24x20 px pure peak-white $20 unobstructed at cal_tx, cal_ty)
    lda #3
    sta tmp0
    lda cal_tx
    sec
    sbc #20
    tax
    lda cal_ty
    sec
    sbc #14
    tay
    lda #SPR_TILE_SHIELD
    jsr oam_push_guarded
    lda cal_tx
    sec
    sbc #20
    tax
    lda cal_ty
    clc
    adc #6
    tay
    lda #SPR_TILE_SHIELD
    jsr oam_push_guarded
    lda cal_tx
    clc
    adc #12
    tax
    lda cal_ty
    sec
    sbc #14
    tay
    lda #SPR_TILE_SHIELD
    jsr oam_push_guarded
    lda cal_tx
    clc
    adc #12
    tax
    lda cal_ty
    clc
    adc #6
    tay
    lda #SPR_TILE_SHIELD
    jsr oam_push_guarded

    lda cal_tx
    sec
    sbc #4
    tax
    lda cal_ty
    sec
    sbc #24
    tay
    lda #SPR_TILE_SCOPE_T
    jsr oam_push_guarded
    lda cal_tx
    sec
    sbc #4
    tax
    lda cal_ty
    clc
    adc #10
    tay
    lda #$82
    sta tmp0
    lda #SPR_TILE_SCOPE_T
    jsr oam_push_guarded
    lda #2
    sta tmp0

    ; Player Aim Reticle at (aim_x, aim_y)
    lda aim_x
    sec
    sbc #8
    bcs :+
    lda #2
:   tax
    lda aim_y
    sec
    sbc #8
    bcs :+
    lda #8
:   tay
    lda #SPR_TILE_RET_P_L
    jsr oam_push_guarded
    ldx aim_x
    lda aim_y
    sec
    sbc #8
    bcs :+
    lda #8
:   tay
    lda #SPR_TILE_RET_P_R
    jmp oam_push_guarded

    ; ---- Pass 2 HUD: Reticle + Weapon Badge/Ammo + Cal Offsets (X, Y) + Hits-Shots ----
@draw_p2_hud:
    ldx wpn_id
    cpx #WPN_COUNT
    bcc :+
    ldx #0
:   lda cal_ret_l_tiles,x
    pha
    lda aim_x
    sec
    sbc #8
    tax
    lda aim_y
    sec
    sbc #8
    tay
    pla
    jsr oam_push
    ldx wpn_id
    cpx #WPN_COUNT
    bcc :+
    ldx #0
:   lda cal_ret_r_tiles,x
    pha
    ldx aim_x
    lda aim_y
    sec
    sbc #8
    tay
    pla
    jsr oam_push

    ; Sniper scope brackets in Pass 2 when zoomed
    lda wpn_id
    cmp #WPN_SNIPER
    bne @p2_badge
    lda sniper_zoom
    beq @p2_badge
    lda aim_x
    sec
    sbc #24
    bcs :+
    lda #2
:   tax
    lda aim_y
    sec
    sbc #8
    bcs :+
    lda #8
:   tay
    lda #SPR_TILE_SCOPE_L
    jsr oam_push_guarded
    lda aim_x
    clc
    adc #16
    bcc :+
    lda #246
:   tax
    lda aim_y
    sec
    sbc #8
    bcs :+
    lda #8
:   tay
    lda #SPR_TILE_SCOPE_R
    jsr oam_push_guarded

@p2_badge:

    ; Weapon badge + ammo at (12..36, 16)
    ldx wpn_id
    cpx #WPN_COUNT
    bcc :+
    ldx #0
:   lda wpn_mag,x
    pha
    lda cal_badge_tiles,x
    ldx #12
    ldy #16
    jsr oam_push
    lda #16
    sta cal_tmp2
    pla
    ldx #21
    jsr cal_draw_u8_xy

    ; Live Hits-Shots counter top-right (202..242, 16)
    lda #16
    sta cal_tmp2
    lda cal_hits_sess
    ldx #202
    jsr cal_draw_u8_xy
    lda #SPR_TILE_DASH
    ldx #219
    ldy #16
    jsr oam_push
    lda cal_shots_sess
    ldx #228
    jsr cal_draw_u8_xy

    ; Live Calibration Offsets cal_x & cal_y at row Y=34
    lda #34
    sta cal_tmp2
    lda zap_cal_x
    ldx #12
    jsr cal_draw_s8_xy
    lda zap_cal_y
    ldx #46
    jsr cal_draw_s8_xy

    ; Live Option 1 Optical Status LED (Y=52: Cyan=OPT HIT, Red=OPT MISS, Grey=OFF/GLARE) + zap_k_band
    ldx opt_last_res
    cpx #2
    bne @chk_miss_led
    lda #2                  ; Cyan (OPT HIT!)
    jmp @push_led
@chk_miss_led:
    cpx #1
    bne @grey_led
    lda #0                  ; Red/Yellow (OPT MISS)
    jmp @push_led
@grey_led:
    lda #1                  ; Grey (OFF / pending / glare)
@push_led:
    sta tmp0
    ldx #12
    ldy #52
    lda #SPR_TILE_SHIELD
    jsr oam_push
    lda #2
    sta tmp0
    lda #52
    sta cal_tmp2
    lda zap_k_band
    bpl :+
    lda #99                 ; 99 = dark (no beam seen this frame)
:   ldx #22
    jmp cal_draw_u8_xy
.endproc

; ============================================================================
; Relocated Objective Modes (CTF & Oddball) from PRG_FIXED to CODE2
; ============================================================================
.proc objective_tick_impl
    lda game_mode
    cmp #MODE_CTF
    beq @tick_ctf
    cmp #MODE_ODDBALL
    bne :+
    jmp @tick_ball
:   rts

@tick_ctf:
    lda player_hp
    bne @pl_alive_ctf
    lda ctf_flag_carrier
    cmp #1
    beq :+
    jmp @chk_bots_ctf
:   lda #2
    sta ctf_flag_carrier
    lda cur_node
    sta ctf_flag_node
    jmp @chk_bots_ctf
@pl_alive_ctf:
    lda ctf_bot_carrier
    cmp #$FF
    bne @chk_blue_grab
    lda cur_node
    cmp ctf_red_node
    bne @chk_blue_grab
    ; Player touched dropped Red Flag -> FLAG RETURNED!
    lda #0
    sta ctf_bot_carrier
    sta ctf_red_node
    lda #48
    sta ctf_banner_timer
    lda #1
    sta ctf_banner_type
    lda #SFX_HALO_CHORD
    jsr apu_play_sfx
@chk_blue_grab:
    lda ctf_flag_carrier
    bne @chk_dropped_flag
    lda cur_node
    cmp #24
    beq @grab_enemy_flag
    jmp @chk_bots_ctf
@chk_dropped_flag:
    cmp #2
    bne @chk_pl_cap
    lda cur_node
    cmp ctf_flag_node
    bne @chk_bots_ctf
@grab_enemy_flag:
    lda #1
    sta ctf_flag_carrier
    lda #SFX_PICKUP
    jsr apu_play_sfx
    jmp @chk_bots_ctf
@chk_pl_cap:
    lda cur_node
    bne @chk_bots_ctf
    lda ctf_bot_carrier
    bne @chk_bots_ctf
    lda #0
    sta ctf_flag_carrier
    lda #24
    sta ctf_flag_node
    inc score_p
    lda #60
    sta ctf_banner_timer
    lda #2
    sta ctf_banner_type
    lda #SFX_HALO_CHORD
    jsr apu_play_sfx
    lda score_p
    cmp #CTF_WIN_SCORE
    bcc @chk_bots_ctf
    jmp @obj_gameover

@chk_bots_ctf:
    ldx #0
@bot_ctf_lp:
    lda bots_ai_state,x
    cmp #BOT_DEAD
    beq @next_b_ctf
    lda ctf_bot_carrier
    beq @chk_b_steal
    cmp #$FF
    beq @chk_b_regrab
    jmp @chk_b_cap
@chk_b_steal:
    lda bots_node,x
    bne @next_b_ctf
    inx
    stx ctf_bot_carrier
    dex
    lda #SFX_SHIELD_WARN
    jsr apu_play_sfx
    jmp @next_b_ctf
@chk_b_regrab:
    lda bots_node,x
    cmp ctf_red_node
    bne @next_b_ctf
    inx
    stx ctf_bot_carrier
    dex
    lda #SFX_SHIELD_WARN
    jsr apu_play_sfx
    jmp @next_b_ctf
@chk_b_cap:
    stx gtmp0
    inc gtmp0
    cmp gtmp0
    bne @next_b_ctf
    lda bots_node,x
    cmp #24
    bne @next_b_ctf
    lda #0
    sta ctf_bot_carrier
    inc score_e
    lda #SFX_SHIELD_POP
    jsr apu_play_sfx
    lda score_e
    cmp #CTF_WIN_SCORE
    bcc @next_b_ctf
    jmp @obj_gameover
@next_b_ctf:
    inx
    cpx #BOT_COUNT
    bne @bot_ctf_lp
    rts

@tick_ball:
    lda player_hp
    bne @pl_alive_ball
    lda ball_carrier
    cmp #1
    bne @chk_bots_ball
    lda #0
    sta ball_carrier
    lda cur_node
    sta ball_node
    jmp @chk_bots_ball
@pl_alive_ball:
    lda ball_carrier
    bne @chk_pl_hold_ball
    lda cur_node
    cmp ball_node
    bne @chk_bots_ball
    lda #1
    sta ball_carrier
    lda #60
    sta ball_sec_timer
    lda #SFX_PICKUP
    jsr apu_play_sfx
    rts
@chk_pl_hold_ball:
    cmp #1
    bne @chk_bots_ball
    dec ball_sec_timer
    bne @ball_ret
    lda #60
    sta ball_sec_timer
    inc score_p
    lda #SFX_UI_CURSOR
    jsr apu_play_sfx
    lda score_p
    cmp #BALL_WIN_SCORE
    bcs @obj_gameover
@ball_ret:
    rts

@chk_bots_ball:
    lda ball_carrier
    bne @bot_hold_ball
    ldx #0
@b_grab_lp:
    lda bots_ai_state,x
    cmp #BOT_DEAD
    beq @next_b_grab
    lda bots_node,x
    cmp ball_node
    bne @next_b_grab
    inx
    inx
    stx ball_carrier
    dex
    dex
    lda #90
    sta ball_sec_timer
    lda #SFX_SHIELD_WARN
    jsr apu_play_sfx
    rts
@next_b_grab:
    inx
    cpx #BOT_COUNT
    bne @b_grab_lp
    rts
@bot_hold_ball:
    cmp #2
    bcc @ball_ret
    dec ball_sec_timer
    bne @ball_ret
    lda #90
    sta ball_sec_timer
    inc score_e
    lda score_e
    cmp #BALL_WIN_SCORE
    bcc @ball_ret
@obj_gameover:
    lda #STATE_GAMEOVER
    sta game_state
    lda #120
    sta end_timer
    lda #SFX_GAME_OVER
    jsr apu_play_sfx
    rts
.endproc

.proc menu_tick_impl
    lda menu_deny_timer
    beq :+
    dec menu_deny_timer
:
    lda menu_screen
    bne @in_submenu
    lda pad1_new
    and #(BTN_START | BTN_A)
    bne @enter_main
    lda zap_trig_new
    bne @enter_main
    lda #0
    rts
@enter_main:
    lda #MENU_MAIN
    sta menu_screen
    lda #1
    sta menu_cursor
    lda #1
    sta menu_dirty
    lda #SFX_UI_FORWARD
    jsr apu_play_sfx
    lda #0
    rts

@in_submenu:
    ldx menu_screen
    cpx #MENU_GAMEOVER
    bne @norm_submenu
    lda pad1_new
    and #(BTN_UP | BTN_DOWN)
    beq @chk_confirm
    lda menu_cursor
    eor #$01
    ora #$02                ; toggles strictly between cursor 2 (REMATCH) & 3 (MAIN MENU)
    sta menu_cursor
    lda #1
    sta menu_dirty
    lda #SFX_UI_CURSOR
    jsr apu_play_sfx
    jmp @chk_confirm

@norm_submenu:
    lda scr_count_tbl,x
    sta gtmp0

    lda pad1_new
    and #BTN_UP
    beq @chk_down
    lda menu_cursor
    bne :+
    lda gtmp0
:   sec
    sbc #1
    sta menu_cursor
    lda #1
    sta menu_dirty
    lda #SFX_UI_CURSOR
    jsr apu_play_sfx
    jmp @chk_confirm

@chk_down:
    lda pad1_new
    and #BTN_DOWN
    beq @chk_confirm
    inc menu_cursor
    lda menu_cursor
    cmp gtmp0
    bcc :+
    lda #0
    sta menu_cursor
:   lda #1
    sta menu_dirty
    lda #SFX_UI_CURSOR
    jsr apu_play_sfx

@chk_confirm:
    lda pad1_new
    and #(BTN_START | BTN_A)
    bne @do_confirm
    lda zap_trig_new
    bne @do_confirm
    jmp @chk_back
@do_confirm:
    ldx menu_screen
    lda scr_base_tbl,x
    clc
    adc menu_cursor
    tax
    lda item_en_tbl,x
    bne @enabled_ok
    lda #36
    sta menu_deny_timer
    lda #1
    sta menu_dirty
    lda #SFX_UI_BACK
    jsr apu_play_sfx
    lda #0
    rts

@enabled_ok:
    lda menu_screen
    cmp #MENU_MAIN
    bne @chk_settings_act
    lda menu_cursor
    cmp #2                  ; SETTINGS
    beq @open_settings
@chk_settings_act:
    lda menu_screen
    cmp #MENU_SETTINGS
    beq @in_settings
    cmp #MENU_GAMETYPE
    beq @go_launch
    cmp #MENU_GAMEOVER
    beq @in_gameover
    inc menu_screen
    lda #0
    sta menu_cursor
    sta menu_deny_timer
    lda #1
    sta menu_dirty
    lda #SFX_UI_FORWARD
    jsr apu_play_sfx
    lda #0
    rts
@go_launch:
    jmp @launch_slayer
@in_gameover:
    lda menu_cursor
    cmp #2
    bne @go_to_main
    lda #SFX_UI_FORWARD
    jsr apu_play_sfx
    lda #1
    rts
@go_to_main:
    lda #MENU_MAIN
    sta menu_screen
    lda #1
    sta menu_cursor
    lda #1
    sta menu_dirty
    lda #SFX_UI_BACK
    jsr apu_play_sfx
    lda #0
    rts

@open_settings:
    lda #MENU_SETTINGS
    sta menu_screen
    lda #0
    sta menu_cursor
    sta menu_deny_timer
    lda #1
    sta menu_dirty
    lda #SFX_UI_FORWARD
    jsr apu_play_sfx
    lda #0
    rts

@in_settings:
    lda menu_cursor
    bne @set_chk_burst
    lda #SFX_UI_FORWARD
    jsr apu_play_sfx
    lda #2                  ; Enter Battle Creek Zapper Calibration Mode
    rts
@set_chk_burst:
    cmp #1
    bne @set_chk_opt
    lda zap_burst_en
    eor #$01
    sta zap_burst_en
    jsr cal_wram_save_impl
    lda #1
    sta menu_dirty
    lda #SFX_UI_CURSOR
    jsr apu_play_sfx
    lda #0
    rts
@set_chk_opt:
    cmp #2
    bne @set_chk_aid
    inc zap_opt_mode
    lda zap_opt_mode
    cmp #3
    bcc :+
    lda #0
    sta zap_opt_mode
:   jsr cal_wram_save_impl
    lda #1
    sta menu_dirty
    lda #SFX_UI_CURSOR
    jsr apu_play_sfx
    lda #0
    rts
@set_chk_aid:
    cmp #3
    bne @set_chk_reset
    inc zap_aim_aid
    lda zap_aim_aid
    cmp #4
    bcc :+
    lda #0
    sta zap_aim_aid
:   cmp #3
    beq @aid_w18
    lda #12
    .byte $2C
@aid_w18:
    lda #18
    sta zap_window
    jsr cal_wram_save_impl
    lda #1
    sta menu_dirty
    lda #SFX_UI_CURSOR
    jsr apu_play_sfx
    lda #0
    rts
@set_chk_reset:
    cmp #4
    bne @settings_to_main_btn
    jsr cal_wram_reset_impl
    lda #1
    sta menu_dirty
    lda #SFX_UI_FORWARD
    jsr apu_play_sfx
    lda #0
    rts
@settings_to_main_btn:
    lda #MENU_MAIN
    sta menu_screen
    lda #2
    sta menu_cursor
    lda #1
    sta menu_dirty
    lda #SFX_UI_BACK
    jsr apu_play_sfx
    lda #0
    rts

@launch_slayer:
    lda menu_cursor
    sta game_mode
    lda #SFX_UI_FORWARD
    jsr apu_play_sfx
    lda #1
    rts

@chk_back:
    lda pad1_new
    and #BTN_B
    beq @no_start
    lda menu_screen
    cmp #MENU_MAIN
    bcc @no_start
    beq @back_to_title
    cmp #MENU_SETTINGS
    beq @settings_to_main_btn
    cmp #MENU_GAMEOVER
    bne :+
    jmp @go_to_main
:   dec menu_screen
    lda menu_screen
    cmp #MENU_MAIN
    bne :+
    lda #1
    jmp :++
:   lda #0
:   sta menu_cursor
    lda #1
    sta menu_dirty
    lda #SFX_UI_BACK
    jsr apu_play_sfx
    lda #0
    rts
@back_to_title:
    lda #MENU_PRESS_START
    sta menu_screen
    lda #0
    sta menu_cursor
    lda #1
    sta menu_dirty
    lda #SFX_UI_BACK
    jsr apu_play_sfx
@no_start:
    lda #0
    rts
.endproc

.proc combat_init_impl
    lda #MAX_SHIELD
    sta player_shield
    sta bot_shield
    lda #MAX_HP
    sta player_hp
    sta bot_hp
    lda #0
    sta score_p
    sta score_e
    sta player_sh_delay
    sta bot_sh_delay
    sta bot_rech_wipe
    sta bot_needles
    sta dmg_dir_timer
    sta tracer_timer
    sta tracer_kind
    sta spark_timer
    sta proj_active
    sta gren_active
    sta gren_type
    sta gren_stuck
    sta dmg_dir_side
    sta drop_timer
    sta drop_timer+1
    sta blast_timer
    sta blast_depth_q2
    sta player_respawn
    sta hit_flash_pl
    sta end_timer
    sta ctf_flag_carrier
    sta ctf_bot_carrier
    sta ctf_red_node
    sta ctf_banner_timer
    sta ctf_banner_type
    sta ball_carrier
    lda #2
    sta gren_frag_cnt
    sta gren_plasma_cnt
    lda #24
    sta ctf_flag_node
    lda #13
    sta ball_node
    lda #60
    sta ball_sec_timer
    rts
.endproc

.proc combat_bot_shoot_player_impl
    lda bot_vis
    bne :+
    rts
:   lda player_hp
    bne :+
    rts
:   jsr rng_next
    ldx bot_lod
    cmp bot_acc_thresh,x
    bcc :+
    rts
:   lda #150
    sta player_sh_delay
    lda #2
    sta scroll_shake
    lda #10
    sta hit_flash_pl
    lda #14
    sta dmg_dir_timer
    ; Classify directional damage sector: 0=Top/Front, 1=Right, 2=Bottom/Behind, 3=Left
    lda #2
    ldy bot_vis
    beq @dir_set
    lda bot_sx
    cmp #92
    bcs :+
    lda #3
    jmp @dir_set
:   cmp #164
    bcc :+
    lda #1
    jmp @dir_set
:   lda #0
@dir_set:
    sta dmg_dir_side

    lda player_shield
    beq @hurt_pl_hp
    sec
    sbc #7
    bcs @pl_sh_ok
    lda #0
    sta player_shield
    lda #SFX_SHIELD_POP
    jsr apu_play_sfx
    rts
@pl_sh_ok:
    sta player_shield
    lda #SFX_SHIELD_HIT
    jsr apu_play_sfx
    rts

@hurt_pl_hp:
    lda player_hp
    sec
    sbc #8
    bcs @pl_hp_ok
    lda #0
    sta player_hp
    lda #75
    sta player_respawn
    lda #SFX_DEATH_GRUNT
    jsr apu_play_sfx
    lda game_mode
    bne :+
    inc score_e
    lda score_e
    cmp #WIN_SCORE
    bcc :+
    lda #STATE_GAMEOVER
    sta game_state
    lda #120
    sta end_timer
    lda #SFX_GAME_OVER
    jsr apu_play_sfx
:   rts
@pl_hp_ok:
    sta player_hp
    lda #SFX_FLESH_HIT
    jsr apu_play_sfx
    rts
.endproc

; A = requested grenade type (0=Frag, 1=Sticky Plasma). Returns C=1 if thrown, C=0 if none.
.proc combat_throw_grenade_impl
    beq @want_frag
    lda gren_plasma_cnt
    bne @use_plasma
    lda gren_frag_cnt
    beq @no_gren
@use_frag:
    dec gren_frag_cnt
    lda #0
    beq @do_throw
@want_frag:
    lda gren_frag_cnt
    bne @use_frag
    lda gren_plasma_cnt
    beq @no_gren
@use_plasma:
    dec gren_plasma_cnt
    lda #1
@do_throw:
    sta gren_type
    lda #0
    sta gren_stuck
    lda #1
    sta gren_active
    lda #128
    sta gren_x
    lda #186
    sta gren_y
    lda aim_x
    sta gren_tx
    lda aim_y
    sta gren_ty
    lda target_locked
    beq @keep_aim_ty
    lda bot_vis
    beq @keep_aim_ty
    lda bot_sx
    sta gren_tx
    lda bot_sy
    sec
    sbc #20
    bcs :+
    lda #16
:   sta gren_ty
@keep_aim_ty:
    lda #16
    sta gren_timer
    lda #SFX_GREN_THROW
    jsr apu_play_sfx
    sec
    rts
@no_gren:
    clc
    rts
.endproc

; Advance active drop timers & Frag / Sticky Plasma grenade physics.
; Returns A=0 (none), A=1 (Frag detonate), A=2 (Plasma detonate).
.proc tick_drops_and_sticky_impl
    lda frame_lo
    and #$01
    bne @chk_gren
    lda drop_timer
    beq :+
    dec drop_timer
:   lda drop_timer+1
    beq @chk_gren
    dec drop_timer+1
@chk_gren:
    lda gren_active
    bne :+
    lda #0
    rts
:   lda gren_stuck
    beq @in_flight
    lda bot_vis
    beq @stick_tick
    lda bot_ai_state
    cmp #BOT_DEAD
    beq @stick_tick
    lda bot_sx
    sta gren_x
    sta gren_tx
    lda bot_sy
    sec
    sbc #20
    bcs :+
    lda #16
:   sta gren_y
    sta gren_ty
@stick_tick:
    lda gren_timer
    bne :+
    jmp @det_now
:   dec gren_timer
    lda #0
    rts
@in_flight:
    lda gren_timer
    beq @det_now
    dec gren_timer
    lda gren_x
    clc
    adc gren_tx
    ror a
    sta gren_x
    lda gren_y
    clc
    adc gren_ty
    ror a
    ldx gren_timer
    cpx #8
    bcc :+
    sec
    sbc #4
:   sta gren_y
    lda gren_type
    beq @ret_none
    lda gren_timer
    cmp #10
    bcs @ret_none
    lda bot_vis
    beq @ret_none
    lda bot_ai_state
    cmp #BOT_DEAD
    beq @ret_none
    lda target_locked
    bne @do_stick
    lda gren_tx
    sec
    sbc bot_sx
    bpl :+
    eor #$FF
    clc
    adc #1
:   cmp #32
    bcs @ret_none
@do_stick:
    lda #1
    sta gren_stuck
    lda #18
    sta gren_timer
    lda #6
    sta hit_flash_bot
    lda #SFX_PLASMA_STICK
    jsr apu_play_sfx
    lda bot_sx
    sta gren_x
    sta gren_tx
    lda bot_sy
    sec
    sbc #20
    bcs :+
    lda #16
:   sta gren_y
    sta gren_ty
@ret_none:
    lda #0
    rts
@det_now:
    lda #0
    sta gren_active
    lda gren_type
    beq :+
    lda #2
    rts
:   lda #1
    rts
.endproc

; Drop a weapon (type 0..4) + grenade (type 8..9) at slain opponent's node.
.proc spawn_bot_drop_impl
    lda bot_node
    sta drop_node
    sta drop_node+1
    lda #240
    sta drop_timer
    sta drop_timer+1
    jsr rng_next
    and #$07
    cmp #5
    bcc :+
    sec
    sbc #5
:   sta drop_type
    lda frame_lo
    and #$01
    clc
    adc #8
    sta drop_type+1
    rts
.endproc

; Collect world grenades (node 9=Frag, 12=Plasma) & dropped opponent items.
; Returns A = weapon ID (2..6) if picked up, or $FF if none.
.proc check_world_drops_impl
    lda #$FF
    sta tmp0
    lda cur_node
    cmp #9
    bne @chk_n12
    lda gren_frag_cnt
    cmp #4
    bcs @chk_d0
    inc gren_frag_cnt
    lda #SFX_PICKUP
    jsr apu_play_sfx
    jmp @chk_d0
@chk_n12:
    cmp #12
    bne @chk_d0
    lda gren_plasma_cnt
    cmp #4
    bcs @chk_d0
    inc gren_plasma_cnt
    lda #SFX_PICKUP
    jsr apu_play_sfx
@chk_d0:
    ldx #0
@drop_lp:
    lda drop_timer,x
    beq @next_d
    lda drop_node,x
    cmp cur_node
    bne @next_d
    lda #0
    sta drop_timer,x
    lda drop_type,x
    cmp #5
    bcs @pick_gr
    clc
    adc #2
    sta tmp0
    jmp @next_d
@pick_gr:
    cmp #8
    bne @pick_pl
    lda gren_frag_cnt
    cmp #4
    bcs @next_d
    inc gren_frag_cnt
    jmp @snd_pk
@pick_pl:
    lda gren_plasma_cnt
    cmp #4
    bcs @next_d
    inc gren_plasma_cnt
@snd_pk:
    lda #SFX_PICKUP
    jsr apu_play_sfx
@next_d:
    inx
    cpx #2
    bne @drop_lp
    lda tmp0
    rts
.endproc

.proc combat_fire_pp_overcharge_impl
    lda game_state
    cmp #STATE_CALIB
    bne :+
    inc cal_shots_sess
    lda target_locked
    beq :+
    inc cal_hits_sess
:   lda #3                  ; PP_OVERCHARGE
    ldx target_locked
    jsr cal_log_shot_impl
    lda #1
    sta proj_active
    lda #5                  ; Overcharged green Plasma Bolt
    sta proj_type
    lda muzzle_x
    sta proj_x
    lda muzzle_y
    sta proj_y
    lda aim_x
    sta proj_tx
    lda aim_y
    sta proj_ty
    lda #14
    sta proj_timer
    rts
.endproc

.proc pp_charge_tick_impl
    lda wpn_id
    cmp #WPN_PLASMA_PISTOL
    beq :+
    lda #0
    sta pp_charge
    rts
:   lda pp_overheat
    ora wpn_reload_timer
    beq :+
    lda #1
    rts
:   lda pp_charge
    bne @charging
    lda gtmp0
    ora gtmp1
    and #$80
    beq @norm_pass
    lda wpn_mag + WPN_PLASMA_PISTOL
    beq @norm_pass
    lda wpn_fire_timer
    bne @hold_skip
    lda #1
    sta pp_charge
@norm_pass:
    lda #0
    rts
@charging:
    lda gtmp0
    and #$80
    beq @released
    inc pp_charge
    lda pp_charge
    cmp #40
    bcs @fire_overcharge
@hold_skip:
    lda #1
    rts
@released:
    lda pp_charge
    cmp #10
    bcs @fire_overcharge
    lda #0
    sta pp_charge
    lda #1
    rts
@fire_overcharge:
    lda #0
    sta pp_charge
    sta flash_timer         ; Overcharge Bolt uses SPR_BANK_VFX2 (130), avoid Bank 129 flash conflict
    lda #44
    sta pp_overheat
    sta wpn_reload_timer
    lda #8
    sta wpn_fire_anim_timer
    lda #12
    sta wpn_fire_timer
    lda wpn_mag + WPN_PLASMA_PISTOL
    sec
    sbc #6
    bcs :+
    lda #0
:   sta wpn_mag + WPN_PLASMA_PISTOL
    lda #SFX_PP_FIRE
    jsr apu_play_sfx
    lda #SFX_PP_OVERHEAT
    jsr apu_play_sfx
    jsr combat_fire_pp_overcharge_impl
    lda #1
    rts
.endproc

.proc weapon_draw_pp_fx_impl
    lda blast_timer
    beq :+
    rts
:   lda wpn_id_shown
    cmp #WPN_PLASMA_PISTOL
    beq :+
    jmp @chk_plasma_rifle_vent
:   lda flash_timer
    beq :+
    jmp @chk_vent
:   lda pp_charge
    cmp #6
    bcs :+
    jmp @chk_vent
:
    lda #SPR_BANK_VFX2
    sta spr_bank3
    lda #0
    sta spr_bank3_hi
    lda #1
    sta vfx_bank_busy
    lda #3
    ldx pp_charge
    cpx #14
    bcc :+
    ldx frame_lo
    txa
    and #$02
    beq @set_chg_pal
    lda #$43
    .byte $2C
@set_chg_pal:
    lda #3
:   sta tmp0

    lda muzzle_y
    sec
    sbc #24
    bcc @c_yclamp
    cmp #4
    bcs :+
@c_yclamp:
    lda #4
:   and #$F8
    sta gtmp1
    lda muzzle_x
    sec
    sbc #16
    bcs :+
    lda #4
:   sta sp_idx
    lda #VFX2_TILE_PP_BIG
    sta gtmp0
    lda #2
    sta sp_cnt
@pp_row_lp:
    ldx sp_idx
    lda #4
    sta wpn_tmp_c
@pp_col_lp:
    cpx #249
    bcs @pp_skip_c
    ldy gtmp1
    cpy #224
    bcs @pp_skip_c
    lda gtmp0
    jsr oam_push_guarded
@pp_skip_c:
    inc gtmp0
    inc gtmp0
    txa
    clc
    adc #8
    tax
    dec wpn_tmp_c
    bne @pp_col_lp
    lda gtmp1
    clc
    adc #16
    sta gtmp1
    dec sp_cnt
    bne @pp_row_lp
    rts

@chk_plasma_rifle_vent:
    cmp #WPN_PLASMA
    bne @done_fx
    lda wpn_reload_timer
    bne @draw_vent
@done_fx:
    rts

@chk_vent:
    lda proj_active
    beq :+
    lda proj_type
    cmp #5
    beq @done_fx
:   lda pp_overheat
    ora wpn_reload_timer
    beq @done_fx
@draw_vent:
    lda #SPR_BANK_VFX
    sta spr_bank3
    lda #0
    sta spr_bank3_hi
    lda #1
    sta vfx_bank_busy
    lda frame_lo
    and #$02
    beq :+
    lda #3
    .byte $2C
:   lda #0
    sta tmp0
    lda #46
    sec
    sbc wpn_reload_timer
    bcs :+
    lda #0
:   lsr a
    cmp #20
    bcc :+
    lda #20
:   clc
    adc #20
    sta sp_cnt
    lda muzzle_y
    sec
    sbc sp_cnt
    bcc @v_yclamp
    cmp #4
    bcs :+
@v_yclamp:
    lda #4
:   and #$F8
    sta gtmp1
    lda muzzle_x
    sec
    sbc #8
    bcs :+
    lda #4
:   sta sp_idx
    ldx sp_idx
    ldy gtmp1
    lda #VFX_TILE_PP_VENT
    jsr oam_push_guarded
    lda sp_idx
    clc
    adc #8
    tax
    cpx #249
    bcs :+
    ldy gtmp1
    lda #(VFX_TILE_PP_VENT + 2)
    jsr oam_push_guarded
:   rts
.endproc

.proc hud_draw_dmg_edge_impl
    lda dmg_dir_timer
    bne :+
    jmp @chk_ctf_banner
:   lda dmg_dir_side
    cmp #3
    beq @dmg_left
    cmp #1
    beq @dmg_right
    cmp #2
    beq @dmg_bot
    lda #40                 ; Side 0 (Top/Front): stay cleanly below Y=23 HUD band!
    sta gtmp1
    lda #3
    jmp @dmg_both_loop
@dmg_bot:
    lda #148
    sta gtmp1
    lda #3
@dmg_both_loop:
    sta sp_cnt
@both_lp:
    lda #0
    sta tmp0
    ldx #2
    ldy gtmp1
    lda #SPR_TILE_DMG_EDGE
    jsr oam_push_guarded
    lda #$40
    sta tmp0
    ldx #246
    ldy gtmp1
    lda #SPR_TILE_DMG_EDGE
    jsr oam_push_guarded
    lda gtmp1
    clc
    adc #16
    sta gtmp1
    dec sp_cnt
    bne @both_lp
    jmp @chk_ctf_banner
@dmg_left:
    lda #0
    sta tmp0
    lda #2
    jmp @dmg_one_side
@dmg_right:
    lda #$40
    sta tmp0
    lda #246
@dmg_one_side:
    sta sp_idx
    lda #44
    sta gtmp1
    lda #6
    sta sp_cnt
@side_lp:
    ldx sp_idx
    ldy gtmp1
    lda #SPR_TILE_DMG_EDGE
    jsr oam_push_guarded
    lda gtmp1
    clc
    adc #16
    sta gtmp1
    dec sp_cnt
    bne @side_lp
@chk_ctf_banner:
    lda ctf_banner_timer
    beq @hud_ext_done
    lda frame_lo
    and #$04
    beq @hud_ext_done
    lda #2
    ldy ctf_banner_type
    cpy #1
    bne @cb_pal_ok
    lda frame_lo
    and #$08
    bne @cb_pal_ok
    lda #0
@cb_pal_ok:
    sta tmp0
    ldx #72
    ldy #40
    lda #SPR_TILE_PK_FLAG_L
    jsr oam_push_guarded
    ldx #80
    ldy #40
    lda #SPR_TILE_PK_FLAG_R
    jsr oam_push_guarded
    lda ctf_banner_type
    cmp #2
    bne @hud_ext_done
    ldx #88
    ldy #40
    lda #SPR_TILE_SPARK
    jsr oam_push_guarded
@hud_ext_done:
    rts
.endproc

; Per-weapon peak muzzle flash tables (7 weapons) in CODE2
wfl_peak_tile: .byte VFX_TILE_FL_AR0, VFX_TILE_FL_UNSC, VFX_TILE_FL_COV0, VFX_TILE_FL_COV0, VFX_TILE_FL_COV0, VFX_TILE_FL_UNSC, VFX_TILE_FL_RKT0
wfl_peak_cols: .byte 5, 4, 4, 4, 4, 4, 5
wfl_peak_rows: .byte 3, 2, 3, 3, 3, 2, 3
wfl_peak_xoff: .byte 20, 16, 16, 16, 16, 16, 20
wfl_peak_yoff: .byte 24, 16, 24, 24, 24, 16, 24

; Draw centered Open CE muzzle flash AFTER weapon OAM so it strictly sorts BEHIND barrel
.proc weapon_draw_flash_impl
    lda blast_timer
    beq :+
    rts
:   lda flash_timer
    bne :+
    rts
:   lda #SPR_BANK_VFX
    sta spr_bank3
    lda #0
    sta spr_bank3_hi
    lda #1
    sta vfx_bank_busy

    ldx wpn_id_shown
    cpx #WPN_COUNT
    bcc :+
    ldx wpn_id
:   lda #0
    cpx #WPN_PLASMA
    beq @cov_pal
    cpx #WPN_PLASMA_PISTOL
    beq @cov_pal
    cpx #WPN_NEEDLER
    bne :+
@cov_pal:
    lda #3
:   sta tmp0

    lda flash_timer
    cmp #3
    bcs @peak
    ; Decay frame (3x1 = 24x16) centered on (muzzle_x, muzzle_y)
    lda #VFX_TILE_FL_AR1
    cpx #WPN_PLASMA
    beq @dec_cov
    cpx #WPN_PLASMA_PISTOL
    beq @dec_cov
    cpx #WPN_NEEDLER
    bne @dec_tile_ok
@dec_cov:
    lda #VFX_TILE_FL_COV1
@dec_tile_ok:
    sta gtmp0
    lda #3
    sta cal_tmp0            ; cols
    lda #1
    sta sp_cnt              ; rows
    lda #12
    sta cal_tmp1            ; x_off
    lda #8
    jmp @draw_grid

@peak:
    lda wfl_peak_tile,x
    sta gtmp0
    lda wfl_peak_cols,x
    sta cal_tmp0
    lda wfl_peak_rows,x
    sta sp_cnt
    lda wfl_peak_xoff,x
    sta cal_tmp1
    lda wfl_peak_yoff,x

@draw_grid:
    sta cal_tmp2            ; y_off
    lda muzzle_y
    sec
    sbc cal_tmp2
    bcs :+
    lda #4
:   cmp #4
    bcs :+
    lda #4
:   cmp #200
    bcc :+
    lda #200
:   clc
    adc #4
    and #$F8                ; nearest 8px scanline band for clean guard-rail overlap
    sta gtmp1

@row_lp:
    lda muzzle_x
    sec
    sbc cal_tmp1
    bcs :+
    lda #4
:   cmp #4
    bcs :+
    lda #4
:   tax
    lda cal_tmp0
    sta sp_idx
@col_lp:
    cpx #249
    bcs @skip_col
    lda gtmp0
    ldy gtmp1
    jsr oam_push_guarded
@skip_col:
    inc gtmp0
    inc gtmp0
    txa
    clc
    adc #8
    tax
    dec sp_idx
    bne @col_lp
    lda gtmp1
    clc
    adc #16
    sta gtmp1
    dec sp_cnt
    bne @row_lp
@done:
    rts
.endproc

; Select 1P carrier pose (Flag PID 235..237 or Oddball PID 238..240) -> C=1 if handled
.proc weapon_select_carrier_pose_impl
    lda game_mode
    cmp #MODE_CTF
    bne @chk_ball
    lda ctf_flag_carrier
    cmp #1
    bne @none
    lda #PID_FLAG_IDLE
    ldy wpn_melee_timer
    beq @use_pid
    lda #PID_FLAG_MELEE0
    cpy #13
    bcs @use_pid
    lda #PID_FLAG_MELEE1
    jmp @use_pid
@chk_ball:
    cmp #MODE_ODDBALL
    bne @none
    lda ball_carrier
    cmp #1
    bne @none
    lda #PID_BALL_IDLE
    ldy wpn_melee_timer
    beq @use_pid
    lda #PID_BALL_MELEE0
    cpy #13
    bcs @use_pid
    lda #PID_BALL_MELEE1
@use_pid:
    sta wpn_pose_id
    lda #128
    sta muzzle_x
    lda #120
    sta muzzle_y
    sec
    rts
@none:
    clc
    rts
.endproc

; Find next visible alive bot starting at index A (0..2); returns A = idx or $FF if none
.proc opt_find_next_bot_impl
    tax
    lda game_state
    cmp #STATE_CALIB
    bne @play_lp
    cpx #0
    bne @none
    lda bots_vis + 0
    beq @none
    lda bots_ai_state + 0
    cmp #BOT_DEAD
    beq @none
    lda #0
    rts
@play_lp:
    cpx #BOT_COUNT
    bcs @none
    lda bots_vis,x
    beq @nxt
    lda bots_ai_state,x
    cmp #BOT_DEAD
    beq @nxt
    txa
    rts
@nxt:
    inx
    bne @play_lp
@none:
    lda #$FF
    rts
.endproc

; Return A=1 iff trigger should execute 2-frame CRT Black -> White-Box optical target interrogation
.proc zap_should_opt_flash_impl
    lda zap_present
    beq @no
    lda zap_opt_mode
    cmp #2                  ; OFF?
    beq @no
    cmp #1                  ; ON?
    beq @chk_bots
    lda zap_hw_mode
    ora zap_crt_detected
    bne @chk_bots
    lda zap_valid
    bne @no
@chk_bots:
    lda #0
    jsr opt_find_next_bot_impl
    cmp #$FF
    beq @no
    lda #1
    rts
@no:
    lda #0
    rts
.endproc

; Draw gap-free pure-white ($30) SPR_TILE_DMG_EDGE target box over bots_*[opt_bot_idx]
.proc opt_draw_bot_whitebox_impl
    jsr oam_clear_fast
    ldx opt_bot_idx
    cpx #BOT_COUNT
    bcc :+
    rts
:   ldy bots_lod,x
    cpy #8
    bcc :+
    ldy #7
:   lda opt_lod_cols,y
    sta sp_idx              ; cols
    lda opt_lod_rows,y
    sta sp_cnt              ; rows

    ; start_x = clamp(bots_sx - opt_lod_halfw, 2, 218)
    lda opt_lod_halfw,y
    sta cal_tmp0
    lda bots_sx,x
    sec
    sbc cal_tmp0
    bcs :+
    lda #2
:   cmp #218
    bcc :+
    lda #218
:   sta cal_tmp0            ; x0

    ; start_y = clamp(bots_sy - rows * 16, 4, min(207, 220 - rows * 16))
    lda sp_cnt
    asl a
    asl a
    asl a
    asl a
    sta cal_tmp1
    lda #220
    sec
    sbc cal_tmp1
    cmp #207
    bcc :+
    lda #207
:   sta cal_tmp2
    lda bots_sy,x
    sec
    sbc cal_tmp1
    bcs :+
    lda #4
:   cmp #4
    bcs :+
    lda #4
:   cmp cal_tmp2
    bcc :+
    lda cal_tmp2
:   sta gtmp1               ; y0
    lda #2
    sta tmp0                ; Pal 2 = pure white $30 during optical frame 2
@row_lp:
    lda sp_idx
    sta cal_tmp2
    ldx cal_tmp0
@col_lp:
    ldy gtmp1
    lda #SPR_TILE_DMG_EDGE
    jsr oam_push
    txa
    clc
    adc #5
    tax
    dec cal_tmp2
    bne @col_lp
    lda gtmp1
    clc
    adc #16
    sta gtmp1
    dec sp_cnt
    bne @row_lp
    rts
.endproc

.proc weapon_init_impl
    lda #WPN_AR
    sta wpn_id
    lda #4
    sta wpn_gx
    lda #2
    sta wpn_gy
    lda #22
    sta wpn_pose_id
    lda #$FF
    sta wpn_pose_shown
    sta wpn_pose_pending
    sta wpn_pose_stamped
    lda #0
    sta wpn_id_shown
    sta wpn_id_pending
    sta wpn_id_stamped
    sta wpn_fire_timer
    sta wpn_fire_anim_timer
    sta wpn_reload_timer
    sta wpn_melee_timer
    sta wpn_gren_timer
    sta wpn_jump_timer
    sta flash_timer
    sta sniper_zoom
    sta wpn_burst_rem
    sta pp_charge
    sta pp_overheat
    lda #$1E
    sta ppu_mask_val
    ldx #(WPN_COUNT - 1)
:   lda wpn_max_mag_tbl,x
    sta wpn_mag,x
    dex
    bpl :-
    lda #128
    sta aim_x
    lda #112
    sta aim_y
    rts
.endproc

; Draw steady/adaptive CRT Aim Beacon behind crosshair (modes 1 & 2 only)
.proc draw_aim_beacon_impl
    lda opt_flash_state
    beq :+
    rts
:   lda game_state
    cmp #STATE_CALIB
    bne @chk_beacon
    lda cal_phase
    bne @chk_beacon
    rts
@chk_beacon:
    lda sniper_zoom
    bne @skip
    lda zap_aim_aid
    cmp #1                  ; BEACON (always 3 sprites)?
    beq @beacon_3
    cmp #2                  ; AUTO-BN (0 when locked, 3 at lost>=2, 5 at lost>=5)?
    bne @skip
    lda zap_lost
    cmp #2
    bcc @skip
    cmp #5
    bcc @beacon_3
    lda #5                  ; expanded 5-sprite (~24x16) halo over dark canyon shadows
    sta cal_tmp2
    lda #13
    jmp @draw_halo
@beacon_3:
    lda #3
    sta cal_tmp2
    lda #8
@draw_halo:
    sta cal_tmp0            ; half-width (8 or 13)
    lda #2
    sta tmp0
    lda aim_y
    sec
    sbc #8
    cmp #8
    bcs :+
    lda #8
:   cmp #206
    bcc :+
    lda #206
:   sta cal_tmp1            ; y
    lda aim_x
    sec
    sbc cal_tmp0
    bcs :+
    lda #4
:   cmp #4
    bcs :+
    lda #4
:   cmp #216
    bcc :+
    lda #216
:   sta cal_tmp0            ; x
@lp_halo:
    ldx cal_tmp0
    ldy cal_tmp1
    lda #SPR_TILE_DMG_EDGE
    jsr oam_push_guarded
    lda cal_tmp0
    clc
    adc #5
    sta cal_tmp0
    dec cal_tmp2
    bne @lp_halo
@skip:
    rts
.endproc

.segment "CODE"

.proc draw_aim_beacon
    lda #($80 | BANK_CODE2)
    sta MMC5_PRG_8000
    jsr draw_aim_beacon_impl
    lda #($80 | BANK_META0)
    sta MMC5_PRG_8000
    rts
.endproc
