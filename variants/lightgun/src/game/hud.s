; Halo CE HUD, Per-Weapon Reticle/Badge, Projectiles, Grenades, & Explosions (V4)
; Uses Common Fixed Sprite Bank 128 ($00..$7E -> $5121)
.include "../engine/mmc5.inc"
.include "../game/game.inc"

.segment "RAM_BSS"
vfx_bank_busy: .res 1
fx_mid_x:      .res 1
fx_mid_y:      .res 1
fx_q1_x:       .res 1
fx_q1_y:       .res 1
fx_q3_x:       .res 1
fx_q3_y:       .res 1
fx_tmp_c:      .res 1
fx_tmp_r:      .res 1
fx_cols:       .res 1
fx_x1:         .res 1
fx_y1:         .res 1

.segment "GAMECODE"

.proc hud_draw
    lda game_state
    cmp #STATE_PLAYING
    beq @draw_playing_hud
    jmp @done_menu

@draw_playing_hud:
    lda #($80 | BANK_META2)
    sta MMC5_PRG_8000

    ; 1. Weapon-specific Halo Reticle centered on (aim_x, aim_y):
    ;    ALWAYS keep Pal 2 ($30 pure white core) for 100% Zapper optical tracking!
    ;    (SP2[2] trims outer ring to $16 crimson red dynamically when target_locked != 0!)
    lda #2
    sta tmp0
    ldx wpn_id
    cpx #WPN_COUNT
    bcc :+
    ldx #0
:   lda wpn_ret_l_tiles,x
    pha
    lda wpn_ret_r_tiles,x
    sta gtmp1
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
    lda aim_x
    tax
    lda aim_y
    sec
    sbc #8
    tay
    lda gtmp1
    jsr oam_push

    ; Digital Sniper Scope Overlay (4 lens brackets + 2X/10X zoom badge) when WPN_SNIPER & sniper_zoom != 0
    lda wpn_id
    cmp #WPN_SNIPER
    bne @skip_scope
    lda sniper_zoom
    bne @do_scope
@skip_scope:
    jmp @draw_top_hud
@do_scope:
    lda #2
    sta tmp0
    ; Left scope bracket (aim_x - 24, aim_y - 8)
    lda aim_x
    sec
    sbc #24
    bcs :+
    lda #2
:   cmp #2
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
    jsr oam_push
    ; Right scope bracket (aim_x + 16, aim_y - 8)
    lda aim_x
    clc
    adc #16
    bcc :+
    lda #246
:   cmp #246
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
    jsr oam_push
    ; Top scope arc (aim_x - 4, aim_y - 24)
    lda aim_x
    sec
    sbc #4
    bcs :+
    lda #2
:   tax
    lda aim_y
    sec
    sbc #24
    bcs :+
    lda #8
:   cmp #8
    bcs :+
    lda #8
:   tay
    lda #SPR_TILE_SCOPE_T
    jsr oam_push
    ; Bottom scope arc (aim_x - 4, aim_y + 8)
    lda aim_x
    sec
    sbc #4
    bcs :+
    lda #2
:   tax
    lda aim_y
    clc
    adc #8
    bcc :+
    lda #204
:   cmp #204
    bcc :+
    lda #204
:   tay
    lda #$82
    sta tmp0
    lda #SPR_TILE_SCOPE_T
    jsr oam_push
    lda #2
    sta tmp0
    ; Compact 2X or 10X magnification badge inline at X=42, Y=40
    lda #SPR_TILE_ZOOM_2X
    ldy sniper_zoom
    cpy #1
    beq :+
    lda #SPR_TILE_ZOOM_10X
:   ldx #42
    ldy #40
    jsr oam_push

@draw_top_hud:
    ; 2. Top-Left Horizontal Weapon Badge + 2-Digit Ammo (Y=23 -> scanlines 24..39, bands 3..4)
    lda #2
    sta tmp0
    ldx wpn_id
    cpx #WPN_COUNT
    bcc :+
    ldx #0
:   lda wpn_badge_tiles,x
    pha
    lda wpn_mag,x
    sta gtmp0
    pla
    ldx #12
    ldy #23
    jsr oam_push

    lda gtmp0
    ldy #0
@tens_lp:
    cmp #10
    bcc @got_tens
    sec
    sbc #10
    iny
    jmp @tens_lp
@got_tens:
    pha
    lda hud_digit_tiles,y
    ldx #21
    ldy #23
    jsr oam_push
    pla
    tay
    lda hud_digit_tiles,y
    ldx #29
    ldy #23
    jsr oam_push

    ; 3. Top-Left Row 1 Right (Y=23): Frag + Sticky Plasma Grenade HUD counts & Directional Red Hit Edges
    jsr hud_draw_gren_and_dmg

    ; 4. Top-Right 5-segment Sleek Halo Shield Bar (X=198..230, Y=10)
    lda #2
    ldx player_shield
    cpx #12
    bcs @draw_sh_segs
    lda frame_lo
    and #$08
    beq @sh_low_red
    lda #2
    jmp @draw_sh_segs
@sh_low_red:
    lda #0
@draw_sh_segs:
    sta tmp0
    lda #0
    sta sp_idx
    lda #198
    sta gtmp0
    lda player_shield
    sta gtmp1
@sh_lp:
    lda gtmp1
    beq @sh_done_loop
    cmp #8
    bcc @sh_half
    sec
    sbc #8
    sta gtmp1
    lda #SPR_TILE_SHIELD
    jmp @push_sh
@sh_half:
    lda #0
    sta gtmp1
    lda #SPR_TILE_SH_HALF
@push_sh:
    ldx gtmp0
    ldy #7
    jsr oam_push
    lda gtmp0
    clc
    adc #8
    sta gtmp0
    inc sp_idx
    lda sp_idx
    cmp #5
    bne @sh_lp
@sh_done_loop:

    ; 5. Top-Left Row 2 (Y=40): Slayer Score (scanlines 41..56, bands 5..6)
    lda #2
    sta tmp0
    ldy score_p
    cpy #10
    bcc :+
    ldy #9
:   lda hud_digit_tiles,y
    ldx #12
    ldy #40
    jsr oam_push

    lda #2
    sta tmp0
    ldx #21
    ldy #40
    lda #SPR_TILE_DASH
    jsr oam_push

    lda #0
    ldx wpn_id
    cpx #WPN_SNIPER
    bne :+
    ldx sniper_zoom
    beq :+
    lda #2                  ; Pure white $30 contrast under Sniper $5E emerald emphasis
:   sta tmp0
    ldy score_e
    cpy #10
    bcc :+
    ldy #9
:   lda hud_digit_tiles,y
    ldx #30
    ldy #40
    jsr oam_push

    ; 6. Objective Carrier Indicator (Red Flag / Glowing Oddball Skull in Player hands)
    lda game_mode
    cmp #MODE_CTF
    bne @chk_hud_ball
    lda ctf_flag_carrier
    cmp #1
    bne @done_hud
    lda #0
    ldx wpn_id
    cpx #WPN_SNIPER
    bne :+
    ldx sniper_zoom
    beq :+
    lda #2                  ; Pure white $30 contrast under Sniper $5E emerald emphasis
:   sta tmp0
    lda #SPR_TILE_PK_FLAG_L
    ldx #56
    ldy #40
    jsr oam_push
    jmp @done_hud
@chk_hud_ball:
    cmp #MODE_ODDBALL
    bne @done_hud
    lda ball_carrier
    cmp #1
    bne @done_hud
    lda #2
    sta tmp0
    lda #SPR_TILE_SKULL_L
    ldx #56
    ldy #40
    jsr oam_push

@done_hud:
    lda #($80 | BANK_META0)
    sta MMC5_PRG_8000
    jsr hud_draw_dmg_edge
@done_menu:
    rts
.endproc

.segment "CODE"

; Draw Top-Left Frag + Sticky Plasma counts and Directional Red Hit Edge indicators
.proc hud_draw_gren_and_dmg
    lda #2
    sta tmp0
    ldx #42
    ldy #23
    lda #SPR_TILE_GREN_HUD
    jsr oam_push
    ldy gren_frag_cnt
    cpy #10
    bcc :+
    ldy #9
:   lda hud_digit_tiles,y
    ldx #51
    ldy #23
    jsr oam_push

    ldx #62
    ldy #23
    lda #SPR_TILE_PGREN
    jsr oam_push
    ldy gren_plasma_cnt
    cpy #10
    bcc :+
    ldy #9
:   lda hud_digit_tiles,y
    ldx #71
    ldy #23
    jsr oam_push
    rts
.endproc

; Bank-safe trampoline for draw_world_fx (heavy body lives in BANK_CODE2)
.proc draw_world_fx
    lda #($80 | BANK_CODE2)
    sta MMC5_PRG_8000
    jsr draw_world_fx_impl
    lda #($80 | BANK_META0)
    sta MMC5_PRG_8000
    rts
.endproc

; Preserves Carry flag across check_spr_depth_xy (which switches $8000 to WORLD_DEPTH)
.proc check_spr_depth_xy_code2
    jsr check_spr_depth_xy
    php
    lda #($80 | BANK_CODE2)
    sta MMC5_PRG_8000
    plp
    rts
.endproc

.segment "CODE2"

; Push 1 segment of a tracer centered at (X, Y) using tile A with pal 2
.proc push_tracer_seg
    pha
    lda #2
    sta tmp0
    txa
    sec
    sbc #4
    bcs :+
    lda #2
:   tax
    tya
    sec
    sbc #8
    bcs :+
    lda #2
:   tay
    pla
    jmp oam_push_guarded
.endproc

; Draw Open CE dithered world VFX AFTER weapon_draw (so shots & blasts sort into world cleanly):
;   - 5-segment Sniper muzzle-to-target contrail (t = 1/4, 3/8, 1/2, 5/8, 3/4) & AR/Pistol tracers
;   - Plasma Rifle, Plasma Pistol, Needler, Rocket + exhaust plume, Frag Grenade
;   - 3-stage depth-clipped Fire Cloud explosions (exp0 24x32 -> exp1 32x32 -> exp2 32x32)
;   - Impact sparks
.proc draw_world_fx_impl
    lda tracer_timer
    bne :+
    jmp @fx_proj
:   lda #SPR_BANK_VFX
    sta spr_bank3
    lda #0
    sta spr_bank3_hi
    lda #1
    sta vfx_bank_busy

    ; Start near endpoint cleanly at visible barrel tip (muzzle_y - 14 >= 16);
    ; if Sniper aim target is close to muzzle, stretch far endpoint into upper canyon so all 5 contrail segments show.
    lda tracer_x0
    sta fx_tmp_c
    lda tracer_y0
    sec
    sbc #14
    bcc @tr_y0_c
    cmp #16
    bcs :+
@tr_y0_c:
    lda #16
:   sta fx_tmp_r
    lda tracer_x1
    sta fx_x1
    lda tracer_y1
    sta fx_y1
    lda tracer_kind
    beq @tr_comp_pts
    lda fx_tmp_c
    sec
    sbc fx_x1
    bpl :+
    eor #$FF
    clc
    adc #1
:   cmp #24
    bcs @tr_comp_pts
    lda fx_tmp_r
    sec
    sbc fx_y1
    bpl :+
    eor #$FF
    clc
    adc #1
:   cmp #24
    bcs @tr_comp_pts
    lda fx_x1
    sec
    sbc #28
    bcc @tr_x1_c
    cmp #16
    bcs :+
@tr_x1_c:
    lda #16
:   sta fx_x1
    lda fx_y1
    sec
    sbc #20
    bcc @tr_y1_c
    cmp #16
    bcs :+
@tr_y1_c:
    lda #16
:   sta fx_y1

@tr_comp_pts:
    ; Compute mid, q1 (1/4), q3 (3/4) between (fx_tmp_c,fx_tmp_r) and (fx_x1,fx_y1)
    lda fx_tmp_c
    clc
    adc fx_x1
    ror a
    sta fx_mid_x
    lda fx_tmp_r
    clc
    adc fx_y1
    ror a
    sta fx_mid_y

    lda fx_tmp_c
    clc
    adc fx_mid_x
    ror a
    sta fx_q1_x
    lda fx_tmp_r
    clc
    adc fx_mid_y
    ror a
    sta fx_q1_y

    lda fx_mid_x
    clc
    adc fx_x1
    ror a
    sta fx_q3_x
    lda fx_mid_y
    clc
    adc fx_y1
    ror a
    sta fx_q3_y

    lda tracer_kind
    bne @sniper_tr_draw
    ; Fast bullet tracer (mid + q3)
    ldx fx_mid_x
    ldy fx_mid_y
    lda #VFX_TILE_TR_MID
    jsr push_tracer_seg
    ldx fx_q3_x
    ldy fx_q3_y
    lda #VFX_TILE_TR_MID
    jsr push_tracer_seg
    jmp @fx_proj

@sniper_tr_draw:
    lda #VFX_TILE_TR_FAINT
    ldx tracer_timer
    cpx #9
    bcc :+
    lda #VFX_TILE_TR_CORE
    jmp @got_st
:   cpx #5
    bcc @got_st
    lda #VFX_TILE_TR_MID
@got_st:
    sta fx_tmp_c            ; tile ID

    ldx fx_q1_x
    ldy fx_q1_y
    jsr push_tracer_seg

    lda fx_q1_x
    clc
    adc fx_mid_x
    ror a
    tax
    lda fx_q1_y
    clc
    adc fx_mid_y
    ror a
    tay
    lda fx_tmp_c
    jsr push_tracer_seg

    ldx fx_mid_x
    ldy fx_mid_y
    lda fx_tmp_c
    jsr push_tracer_seg

    lda fx_mid_x
    clc
    adc fx_q3_x
    ror a
    tax
    lda fx_mid_y
    clc
    adc fx_q3_y
    ror a
    tay
    lda fx_tmp_c
    jsr push_tracer_seg

    ldx fx_q3_x
    ldy fx_q3_y
    lda fx_tmp_c
    jsr push_tracer_seg

@fx_proj:
    lda proj_active
    bne :+
    jmp @fx_gren
:   ldx proj_type
    cpx #1
    beq @fx_pr_plasma
    cpx #4
    beq @fx_pr_pp
    cpx #5
    beq @fx_pr_pp
    cpx #2
    bne :+
    jmp @fx_pr_needle
:
    ; Rocket + trailing Open CE exhaust puff
    lda #SPR_BANK_VFX
    sta spr_bank3
    lda #0
    sta spr_bank3_hi
    lda #1
    sta vfx_bank_busy
    lda muzzle_x
    clc
    adc proj_x
    ror a
    tax
    lda muzzle_y
    clc
    adc proj_y
    ror a
    tay
    lda #VFX_TILE_TR_EXH
    jsr push_tracer_seg
    lda #3
    sta tmp0
    lda #SPR_TILE_ROCKET
    jmp @fx_push_proj
@fx_pr_plasma:
    lda #2
    sta tmp0
    lda #SPR_TILE_PBOLT
    jmp @fx_push_proj
@fx_pr_pp:
    cpx #5
    beq @fx_pr_pp_over
    lda #3                  ; Neon emerald Plasma Pistol bolt
    sta tmp0
    lda #SPR_TILE_PPBOLT
    jmp @fx_push_proj
@fx_pr_pp_over:
    ; Huge 24x32 (3x2) Open CE Neon Emerald Overcharge Bolt from Bank 130
    lda blast_timer
    beq :+
    jmp @fx_gren
:   lda #SPR_BANK_VFX2
    sta spr_bank3
    lda #0
    sta spr_bank3_hi
    lda #1
    sta vfx_bank_busy
    lda #3
    sta tmp0
    lda proj_y
    sec
    sbc #16
    bcc @fx_pov_yc
    cmp #4
    bcs :+
@fx_pov_yc:
    lda #4
:   and #$F8
    sta fx_mid_y
    lda proj_x
    sec
    sbc #12
    bcs :+
    lda #4
:   sta fx_mid_x
    lda #VFX2_TILE_PP_ORB
    sta fx_q1_x
    lda #2
    sta fx_tmp_r
@pov_row_lp:
    ldx fx_mid_x
    lda #3
    sta fx_tmp_c
@pov_col_lp:
    cpx #249
    bcs @pov_skip_c
    ldy fx_mid_y
    cpy #224
    bcs @pov_skip_c
    lda fx_q1_x
    jsr oam_push_guarded
@pov_skip_c:
    inc fx_q1_x
    inc fx_q1_x
    txa
    clc
    adc #8
    tax
    dec fx_tmp_c
    bne @pov_col_lp
    lda fx_mid_y
    clc
    adc #16
    sta fx_mid_y
    dec fx_tmp_r
    bne @pov_row_lp
    jmp @fx_gren
@fx_pr_needle:
    lda #3                  ; Hot Pink SP3 crystal needle!
    ldx wpn_id
    cpx #WPN_SNIPER
    bne :+
    ldx sniper_zoom
    beq :+
    lda #2                  ; Pure white $30 contrast under Sniper $5E emerald emphasis
:   sta tmp0
    lda #SPR_TILE_NEEDLE
@fx_push_proj:
    ldx proj_x
    ldy proj_y
    jsr oam_push_guarded

@fx_gren:
    lda gren_active
    beq @fx_blast
    lda gren_type
    bne @fx_pgren
    lda #1                  ; Metallic brushed-steel Frag Grenade (never confusing red dot)
    sta tmp0
    ldx gren_x
    ldy gren_y
    lda #SPR_TILE_GRENADE
    jsr oam_push_guarded
    jmp @fx_blast
@fx_pgren:
    lda #2                  ; Glowing electric cyan Sticky Plasma orb
    sta tmp0
    ldx gren_x
    ldy gren_y
    lda #SPR_TILE_PGREN
    jsr oam_push_guarded
    lda gren_stuck
    beq @fx_blast
    lda frame_lo
    and #$02
    beq @fx_blast
    ldx gren_x
    ldy gren_y
    lda #SPR_TILE_SPARK
    jsr oam_push_guarded

@fx_blast:
    lda blast_timer
    bne :+
    jmp @fx_spark
:   lda #SPR_BANK_VFX2
    sta spr_bank3
    lda #0
    sta spr_bank3_hi
    lda #1
    sta vfx_bank_busy
    ldx #0                  ; Fireball SP0 (blast_pal == 3)
    lda blast_pal
    cmp #3
    beq @blast_pal_ok
    ldx #2                  ; Cyan Sticky Plasma SP2 (blast_pal == 2)
    cmp #2
    beq @blast_pal_ok
    ldx #3                  ; Hot Pink Supercombine SP3 (blast_pal == 0)
@blast_pal_ok:
    stx tmp0

    lda blast_depth_q2
    sec
    sbc #8
    bcs :+
    lda #1
:   bne :+
    lda #1
:   sta ent_depth_eff

    ; Single epicenter depth test so entire 4x3 / 5x3 (40x48) Open CE blast renders intact
    ldx blast_x
    ldy blast_y
    lda #VFX2_TILE_EXP0
    jsr check_spr_depth_xy_code2
    bcs :+
    jmp @fx_spark
:
    lda blast_timer
    cmp #12
    bcs @exp_s0
    cmp #6
    bcs @exp_s1
    lda #VFX2_TILE_EXP2
    ldx #5
    ldy #20
    jmp @exp_draw
@exp_s1:
    lda #VFX2_TILE_EXP1
    ldx #5
    ldy #20
    jmp @exp_draw
@exp_s0:
    lda #VFX2_TILE_EXP0
    ldx #4
    ldy #16
@exp_draw:
    sta fx_mid_x            ; tile ID
    stx fx_cols             ; cols (4 or 5)
    sty fx_q1_x             ; X center offset (16 or 20)
    lda blast_y
    sec
    sbc #28
    bcc @exp_yc
    cmp #4
    bcs :+
@exp_yc:
    lda #4
:   and #$F8                ; 8px-align explosion Y for crisp 40x48 Bank 130 rendering
    sta fx_mid_y            ; current row Y
    lda #3
    sta fx_tmp_r
@exp_row_lp:
    lda blast_x
    sec
    sbc fx_q1_x
    bcs :+
    lda #4
:   tax
    lda fx_cols
    sta fx_tmp_c
@exp_col_lp:
    cpx #249
    bcs @exp_skip_c
    ldy fx_mid_y
    cpy #224
    bcs @exp_skip_c
    lda fx_mid_x
    jsr oam_push_guarded
@exp_skip_c:
    inc fx_mid_x
    inc fx_mid_x
    txa
    clc
    adc #8
    tax
    dec fx_tmp_c
    bne @exp_col_lp
    lda fx_mid_y
    clc
    adc #16
    sta fx_mid_y
    dec fx_tmp_r
    bne @exp_row_lp

@fx_spark:
    lda spark_timer
    beq @fx_done
    lda spark_pal
    sta tmp0
    lda spark_x
    sec
    sbc #4
    bcs :+
    lda #2
:   tax
    lda spark_y
    sec
    sbc #8
    bcs :+
    lda #2
:   tay
    lda #SPR_TILE_SPARK
    jsr oam_push_guarded
@fx_done:
    rts
.endproc
