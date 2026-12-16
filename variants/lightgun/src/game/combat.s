; Combat Hitscan, Needler Homing/Supercombine, Plasma/Rocket Projectiles, Grenades, Objectives & Assassination
.include "../engine/mmc5.inc"
.include "../game/game.inc"

.segment "ZEROPAGE"
game_mode:       .res 1         ; 0=Slayer, 1=CTF, 2=Oddball

.segment "RAM_BSS"
match_timer:     .res 1
end_timer:       .res 1
player_sh_delay: .res 1
bot_sh_delay:    .res 1
bot_rech_wipe:   .res 1         ; 0..64 upward sweep while bot shield recharging
bot_needles:     .res 1         ; embedded Needler crystals -> Supercombine at 5!
dmg_dir_timer:   .res 1
tracer_timer:    .res 1
tracer_x:        .res 1
tracer_y:        .res 1
tracer_x0:       .res 1
tracer_y0:       .res 1
tracer_x1:       .res 1
tracer_y1:       .res 1
tracer_kind:     .res 1
spark_timer:     .res 1
spark_x:         .res 1
spark_y:         .res 1
spark_pal:       .res 1
player_respawn:  .res 1

; Projectile & Grenade visual + impact simulation
proj_active:     .res 1
proj_type:       .res 1         ; 0=none, 1=plasma bolt, 2=needler crystal, 3=rocket
proj_x:          .res 1
proj_y:          .res 1
proj_tx:         .res 1
proj_ty:         .res 1
proj_timer:      .res 1

gren_active:     .res 1
gren_x:          .res 1
gren_y:          .res 1
gren_tx:         .res 1
gren_ty:         .res 1
gren_timer:      .res 1
gren_type:       .res 1         ; 0=Frag, 1=Sticky Plasma
gren_stuck:      .res 1         ; 1 if plasma grenade stuck to enemy Spartan
gren_frag_cnt:   .res 1
gren_plasma_cnt: .res 1
dmg_dir_side:    .res 1         ; 0=Top/Front, 1=Right, 2=Bottom/Behind, 3=Left
drop_node:       .res 2
drop_type:       .res 2
drop_timer:      .res 2

blast_timer:     .res 1
blast_x:         .res 1
blast_y:         .res 1
blast_pal:       .res 1
blast_depth_q2:  .res 1
ctf_flag_carrier:.res 1         ; 0=East Base(24), 1=Player carries, 2=Dropped at ctf_flag_node
ctf_flag_node:   .res 1
ctf_bot_carrier: .res 1         ; 0=West Base(0), 1..3=Bot (X+1) carrying, $FF=Dropped at ctf_red_node
ctf_red_node:    .res 1
ctf_banner_timer:.res 1
ctf_banner_type: .res 1         ; 1=Flag Returned, 2=Flag Captured
ball_carrier:    .res 1         ; 0=Loose at ball_node, 1=Player carries, 2..4=Bot (X+2) carries
ball_node:       .res 1
ball_sec_timer:  .res 1

.segment "GAMECODE"

; combat_init lives in src/game/calib.s (BANK_CODE2) to keep GAMECODE lean.

; Advance active projectile toward target/homing Spartan & grenade arc
.proc tick_projectiles
    lda blast_timer
    beq :+
    dec blast_timer
:
    ; Projectile flight (Needler homes onto live Spartan; Plasma/Rocket fly to aim/bot)
    lda proj_active
    bne :+
    jmp @tick_gren
:   lda proj_timer
    beq @proj_impact
    dec proj_timer

    ; If Needler (2) or Overcharged Plasma Bolt (5) & bot alive & visible, home onto Spartan chest!
    lda proj_type
    cmp #2
    beq @do_home_proj
    cmp #5
    bne @step_proj
@do_home_proj:
    lda bot_vis
    beq @step_proj
    lda bot_ai_state
    cmp #BOT_DEAD
    beq @step_proj
    lda bot_sx
    sta proj_tx
    lda bot_sy
    sec
    sbc #18
    bcs :+
    lda #8
:   sta proj_ty

@step_proj:
    ; Move proj_x, proj_y halfway toward (proj_tx, proj_ty) each tick for snappy visible travel
    lda proj_x
    clc
    adc proj_tx
    ror a
    sta proj_x
    lda proj_y
    clc
    adc proj_ty
    ror a
    sta proj_y
    jmp @tick_gren

@proj_impact:
    lda #0
    sta proj_active
    lda proj_type
    cmp #3
    bne :+
    jmp @rocket_splash
:   cmp #2
    bne :+
    jmp @needler_stick
:
    ; Plasma Rifle (1) / Plasma Pistol (4/5) bolt impact spark + direct hit check
    pha
    lda proj_tx
    sta spark_x
    lda proj_ty
    sta spark_y
    lda #5
    sta spark_timer
    lda #2
    sta spark_pal
    lda proj_type
    cmp #4
    bcc :+
    lda #3                  ; Neon emerald impact spark for Plasma Pistol!
    sta spark_pal
:   lda bot_vis
    beq @plasma_miss
    lda bot_ai_state
    cmp #BOT_DEAD
    beq @plasma_miss
    lda target_locked
    bne @plasma_hit
    lda proj_tx
    sec
    sbc bot_sx
    bpl :+
    eor #$FF
    clc
    adc #1
:   ldy proj_type
    cpy #5
    bne @pp_chk_std
    cmp #28                 ; Generous tracking orb hitbox for Overcharge Bolt
    bcs @plasma_miss
    jmp @plasma_hit
@pp_chk_std:
    cmp #22
    bcs @plasma_miss
@plasma_hit:
    pla
    cmp #5
    beq @pp_over_hit
    cmp #4
    beq @pp_hit_dmg
    lda #10
    jsr apply_bot_damage_a
    jmp @tick_gren
@pp_hit_dmg:
    lda #14
    jsr apply_bot_damage_a
    jmp @tick_gren
@pp_over_hit:
    ; Halo CE Plasma Pistol Overcharge: strips enemy shields completely + 12 overflow dmg!
    lda bot_shield
    beq @ov_sh_gone
    lda #0
    sta bot_shield
    lda #150
    sta bot_sh_delay
    lda #10
    sta hit_flash_bot
    lda #SFX_SHIELD_POP
    jsr apu_play_sfx
@ov_sh_gone:
    lda #12
    jsr apply_bot_damage_a
    jmp @tick_gren
@plasma_miss:
    pla
    jmp @tick_gren

@needler_stick:
    ; Stick crystal if target_locked (or Needler homed onto visible Spartan)
    lda bot_vis
    bne :+
    jmp @tick_gren
:   lda bot_ai_state
    cmp #BOT_DEAD
    bne :+
    jmp @tick_gren
:   inc bot_needles
    lda #12
    jsr apply_bot_damage_a
    lda bot_needles
    cmp #5
    bcc @tick_gren
    ; SUPERCOMBINE DETONATION!!
    lda #0
    sta bot_needles
    lda bot_sx
    sta blast_x
    lda bot_sy
    sec
    sbc #20
    bcs :+
    lda #16
:   sta blast_y
    lda #0                  ; Pink/Red bright supercombine explosion
    sta blast_pal
    lda #18
    sta blast_timer
    lda sp_depth_q2
    sta blast_depth_q2
    lda #3
    sta scroll_shake
    lda #SFX_SUPERCOMBINE
    jsr apu_play_sfx
    lda #32
    jsr apply_bot_damage_a
    jmp @tick_gren

@rocket_splash:
    lda proj_tx
    sta blast_x
    lda proj_ty
    sta blast_y
    lda #3                  ; Fireball Pal 3
    sta blast_pal
    lda #18
    sta blast_timer
    jsr calc_blast_depth
    lda #4
    sta scroll_shake
    ; Generous splash check on visible Spartan (within 40px) BEFORE explosion SFX so death grunt doesn't silence boom
    jsr check_splash_hit
    bcc @play_rk_sfx
    lda sp_depth_q2
    cmp blast_depth_q2
    bcs :+
    sta blast_depth_q2
:   lda #45
    jsr apply_bot_damage_a
@play_rk_sfx:
    lda #SFX_ROCKET_BLAST
    jsr apu_play_sfx

@tick_gren:
    jsr tick_drops_and_sticky
    beq @done_pr
    pha
    lda gren_tx
    sta blast_x
    lda gren_ty
    sta blast_y
    lda #18
    sta blast_timer
    lda #5
    sta scroll_shake
    jsr calc_blast_depth
    pla
    cmp #2
    beq @plasma_det
    lda #3
    sta blast_pal
    jsr check_splash_hit
    bcc @play_frag_sfx
    lda sp_depth_q2
    cmp blast_depth_q2
    bcs :+
    sta blast_depth_q2
:   lda #38
    jsr apply_bot_damage_a
@play_frag_sfx:
    lda #SFX_FRAG_BLAST
    jsr apu_play_sfx
    rts
@plasma_det:
    lda #2
    sta blast_pal
    jsr check_splash_hit
    bcc @play_plasma_sfx
    lda sp_depth_q2
    cmp blast_depth_q2
    bcs :+
    sta blast_depth_q2
:   lda gren_stuck
    beq :+
    lda #80
    .byte $2C
:   lda #44
    jsr apply_bot_damage_a
@play_plasma_sfx:
    lda #SFX_PLASMA_BLAST
    jsr apu_play_sfx
@done_pr:
    rts
.endproc

; Sample coarse 32-byte world geometry depth at blast_x (min of top & bot strips, clamped >= 1)
.proc calc_blast_depth
    lda blast_x
    lsr a
    lsr a
    lsr a
    lsr a
    tax
    lda frame_depth_top,x
    cmp frame_depth_bot,x
    bcc :+
    lda frame_depth_bot,x
:   sec
    sbc #4
    bcs :+
    lda #1
:   bne :+
    lda #1
:   sta blast_depth_q2
    rts
.endproc

; Returns C=1 if Spartan is visible, alive, and within ~44px of blast_x/y
.proc check_splash_hit
    lda bot_vis
    beq @miss
    lda bot_ai_state
    cmp #BOT_DEAD
    beq @miss
    lda blast_x
    sec
    sbc bot_sx
    bpl :+
    eor #$FF
    clc
    adc #1
:   cmp #46
    bcs @miss
    lda blast_y
    sec
    sbc bot_sy
    bpl :+
    eor #$FF
    clc
    adc #1
:   cmp #56
    bcs @miss
    sec
    rts
@miss:
    clc
    rts
.endproc

.proc combat_tick
    lda scroll_shake
    beq :+
    dec scroll_shake
:   lda hit_flash_pl
    beq :+
    dec hit_flash_pl
:   lda tracer_timer
    beq :+
    dec tracer_timer
:   lda spark_timer
    beq :+
    dec spark_timer
:   lda dmg_dir_timer
    beq :+
    dec dmg_dir_timer
:   lda ctf_banner_timer
    beq :+
    dec ctf_banner_timer
:
    jsr tick_projectiles
    jsr objective_tick

    ; Player death -> respawn
    lda player_hp
    bne @alive_pl
    lda player_respawn
    beq @respawn_pl
    dec player_respawn
    jmp @chk_target_lock
@respawn_pl:
    lda #MAX_SHIELD
    sta player_shield
    lda #MAX_HP
    sta player_hp
    jsr world_nav_reset
    lda #SFX_RESPAWN
    jsr apu_play_sfx
    jmp @chk_target_lock

@alive_pl:
    lda player_sh_delay
    beq @rech_pl
    dec player_sh_delay
    jmp @chk_bot_sh
@rech_pl:
    lda player_shield
    cmp #MAX_SHIELD
    bcs @chk_bot_sh
    lda frame_lo
    and #$01
    bne @chk_bot_sh
    lda player_shield
    bne :+
    lda #SFX_SHIELD_RECHG
    jsr apu_play_sfx
:   inc player_shield

@chk_bot_sh:
    lda bot_ai_state
    cmp #BOT_DEAD
    beq @chk_target_lock
    lda bot_sh_delay
    beq @rech_bot
    dec bot_sh_delay
    lda #0
    sta bot_rech_wipe
    jmp @chk_target_lock
@rech_bot:
    lda bot_shield
    cmp #MAX_SHIELD
    bcs @chk_target_lock
    ; Sweep bottom-to-top 32X Fresnel recharge band along Spartan body (0..72px)
    lda bot_rech_wipe
    clc
    adc #4
    cmp #76
    bcc :+
    lda #0
:   sta bot_rech_wipe
    lda frame_lo
    and #$01
    bne @chk_target_lock
    inc bot_shield

@chk_target_lock:
    lda #0
    sta target_locked
    lda bot_vis
    beq @done
    lda bot_ai_state
    cmp #BOT_DEAD
    beq @done

    lda #($80 | BANK_META2)
    sta MMC5_PRG_8000
    ldx bot_lod
    lda #12
    cpx #4
    bcc @far_w_pad
    lda wpn_id
    cmp #WPN_SNIPER
    bne @got_w_pad
    lda sniper_zoom
    beq @got_w_pad
@far_w_pad:
    lda #14                 ; generous lock width for distant LOD 0..3 or zoomed Sniper
    .byte $2C
@got_w_pad:
    lda #12
    clc
    adc spartan_lod_half_w,x
    sta gtmp0
    lda spartan_lod_h,x
    clc
    adc #10
    sta gtmp1
    lda #($80 | BANK_META0)
    sta MMC5_PRG_8000

    lda aim_x
    sec
    sbc bot_sx
    bcs :+
    eor #$FF
    clc
    adc #1
:   cmp gtmp0
    bcs @done

    lda bot_sy
    clc
    adc #6
    bcc :+
    lda #223
:   cmp #224
    bcc :+
    lda #223
:   cmp aim_y
    bcc @done
    lda bot_sy
    sec
    sbc gtmp1
    bcs :+
    lda #0
:   cmp aim_y
    bcs @done

    lda #1
    sta target_locked
@done:
    rts
.endproc

; Throw Frag Grenade along parabolic OAM arc toward reticle/Spartan
; combat_throw_grenade lives in src/game/calib.s (BANK_CODE2) to keep GAMECODE lean.

; Close-quarters Weapon Melee Strike + Back-Melee Overshield Assassination Insta-Kill
.proc combat_melee_player
    lda #SFX_MELEE
    jsr apu_play_sfx
    lda bot_vis
    bne :+
    jmp @miss_m
:   lda bot_ai_state
    cmp #BOT_DEAD
    bne :+
    jmp @miss_m
:
    lda game_mode
    cmp #MODE_CTF
    bne @chk_ball_rng
    lda ctf_flag_carrier
    cmp #1
    beq @obj_rng
@chk_ball_rng:
    cmp #MODE_ODDBALL
    bne @norm_rng
    lda ball_carrier
    cmp #1
    beq @obj_rng
@norm_rng:
    lda bot_lod
    cmp #5                  ; Standard melee hits at close range (LOD 5..7)
    jmp @cmp_rng
@obj_rng:
    lda bot_lod
    cmp #4                  ; Objective Flag/Oddball melee reaches LOD 4..7
@cmp_rng:
    bcc @miss_m
    lda bot_sx
    sta spark_x
    lda bot_sy
    sec
    sbc #24
    sta spark_y
    lda #5
    sta spark_timer
    lda #3
    sta spark_pal
    ; Back-Melee Assassination: bot_angle in {3, 4, 5} (rear 135 deg) = instant kill even with full Overshield!
    lda bot_angle
    cmp #3
    bcc @front_melee
    cmp #6
    bcs @front_melee
    lda #0
    sta bot_shield
    sta spark_pal
    lda #4
    sta scroll_shake
    jmp kill_active_bot_instant
@front_melee:
    lda game_mode
    cmp #MODE_CTF
    bne @chk_ball_melee
    lda ctf_flag_carrier
    cmp #1
    beq @obj_melee_kill
@chk_ball_melee:
    cmp #MODE_ODDBALL
    bne @norm_melee
    lda ball_carrier
    cmp #1
    bne @norm_melee
@obj_melee_kill:
    lda #0
    sta bot_shield
    lda #3
    sta scroll_shake
    lda #72                 ; Halo CE Flag / Oddball 1-hit carrier melee kill!
    jmp apply_bot_damage_a
@norm_melee:
    lda #28
    jmp apply_bot_damage_a
@miss_m:
    rts
.endproc

; objective_tick lives in src/game/calib.s (BANK_CODE2) to keep PRG_FIXED lean.

; Instant lethal elimination of active target bot + objective drop + Slayer score check
.proc kill_active_bot_instant
    lda #0
    sta bot_hp
    sta bot_needles
    lda #BOT_DEAD
    sta bot_ai_state
    ldx active_bot_idx
    sta bots_ai_state,x     ; Sync BOT_DEAD immediately so objective_tick never lets the corpse re-grab dropped Flag/Ball
    lda #BPOSE_DEATH
    sta bot_pose
    lda #85
    sta bot_respawn_timer
    lda #SFX_DEATH_GRUNT
    jsr apu_play_sfx
    jsr spawn_bot_drop
    lda game_mode
    cmp #MODE_CTF
    beq @drop_ctf
    cmp #MODE_ODDBALL
    beq @drop_ball
    inc score_p
    lda score_p
    cmp #WIN_SCORE
    bcc :+
    lda #STATE_GAMEOVER
    sta game_state
    lda #120
    sta end_timer
    lda #SFX_GAME_OVER
    jsr apu_play_sfx
:   rts
@drop_ctf:
    lda active_bot_idx
    clc
    adc #1
    cmp ctf_bot_carrier
    bne :+
    lda #$FF                ; Dropped Red Flag on ground for player to return!
    sta ctf_bot_carrier
    lda bot_node
    sta ctf_red_node
    lda #SFX_PICKUP
    jsr apu_play_sfx
:   rts
@drop_ball:
    lda active_bot_idx
    clc
    adc #2
    cmp ball_carrier
    bne :+
    lda #0
    sta ball_carrier
    lda bot_node
    sta ball_node
    lda #SFX_PICKUP
    jsr apu_play_sfx
:   rts
.endproc

; Apply damage in A to Red Spartan (with 32X shield Fresnel hit trigger + HP kill/respawn)
.proc apply_bot_damage_a
    sta gtmp1
    jsr apu_play_hit_tick
    lda #150
    sta bot_sh_delay
    lda #7
    sta hit_flash_bot

    lda bot_shield
    beq @hurt_bot_hp
    lda bot_shield
    sec
    sbc gtmp1
    bcs @sh_left
    eor #$FF
    clc
    adc #1
    sta gtmp1
    lda #0
    sta bot_shield
    lda #SFX_SHIELD_POP
    jsr apu_play_sfx
    jmp @hurt_bot_hp
@sh_left:
    sta bot_shield
    lda #SFX_ENEMY_SHIELD
    jsr apu_play_sfx
    rts

@hurt_bot_hp:
    lda #0
    sta spark_pal
    lda bot_hp
    sec
    sbc gtmp1
    bcc @bot_die
    beq @bot_die
    jmp @hp_left
@bot_die:
    jmp kill_active_bot_instant
@hp_left:
    sta bot_hp
    lda #SFX_FLESH_HIT
    jsr apu_play_sfx
    rts
.endproc

; Player fired weapon at (aim_x, aim_y)
.proc combat_fire_player
    ; Log shot telemetry + session counters into Battery WRAM
    lda game_state
    cmp #STATE_CALIB
    bne @log_match_shot
    inc cal_shots_sess
    lda target_locked
    beq :+
    inc cal_hits_sess
:   lda #1                  ; CAL_RANGE
    jmp @do_log_shot
@log_match_shot:
    lda wpn_burst_rem
    beq :+
    lda #4                  ; BURST_CLICK
    .byte $2C
:   lda #2                  ; MATCH_SHOT
@do_log_shot:
    ldx target_locked
    jsr cal_log_shot

    ldx wpn_id
    lda wpn_proj_type_tbl,x
    beq :+
    jmp @spawn_proj
:

    ; Hitscan weapons (AR, Pistol, Sniper): record full muzzle-to-target tracer + immediate hit check
    lda muzzle_x
    sta tracer_x0
    clc
    adc aim_x
    ror a
    sta tracer_x
    lda muzzle_y
    sta tracer_y0
    clc
    adc aim_y
    ror a
    sta tracer_y
    lda aim_x
    sta tracer_x1
    lda aim_y
    sta tracer_y1
    cpx #WPN_SNIPER
    beq @sniper_tr
    lda #0
    sta tracer_kind
    lda #3
    sta tracer_timer
    jmp @chk_hitscan
@sniper_tr:
    lda #1
    sta tracer_kind
    lda #12
    sta tracer_timer
@chk_hitscan:

    lda target_locked
    bne :+
    rts
:   lda aim_x
    sta spark_x
    lda aim_y
    sta spark_y
    lda #5
    sta spark_timer
    lda bot_shield
    beq :+
    lda #2
    jmp :++
:   lda #0
:   sta spark_pal

    ; Headshot zone = top 25% of Spartan sprite
    lda #($80 | BANK_META2)
    sta MMC5_PRG_8000
    ldx bot_lod
    lda spartan_lod_h,x
    lsr a
    lsr a
    sta gtmp0
    lda spartan_lod_h,x
    sec
    sbc gtmp0
    sta gtmp0
    lda #($80 | BANK_META0)
    sta MMC5_PRG_8000

    ldx wpn_id
    cpx #WPN_SNIPER
    bne @norm_sniper_chk
    lda sniper_zoom
    beq @norm_sniper_chk
    cmp #2
    beq @zoom_lethality
    lda bot_sy
    sec
    sbc gtmp0
    cmp aim_y
    bcs @zoom_lethality
    lda #56                 ; 2X Sniper body shot heavy damage
    jmp @do_dmg
@zoom_lethality:
    lda #72                 ; 10X hit / 2X headshot = guaranteed instant lethal kill!
    jmp @do_dmg
@norm_sniper_chk:
    lda bot_sy
    sec
    sbc gtmp0
    cmp aim_y
    bcc @body_hit
    lda wpn_dmg_head_tbl,x
    jmp @do_dmg
@body_hit:
    lda wpn_dmg_body_tbl,x
@do_dmg:
    jmp apply_bot_damage_a

@spawn_proj:
    lda #1
    sta proj_active
    lda wpn_proj_type_tbl,x
    sta proj_type
    lda muzzle_x
    sta proj_x
    lda muzzle_y
    sta proj_y
    lda aim_x
    sta proj_tx
    lda aim_y
    sta proj_ty
    lda wpn_proj_ticks_tbl,x
    sta proj_timer
    rts
.endproc

; combat_bot_shoot_player lives in src/game/calib.s (BANK_CODE2).

.segment "RODATA"
bot_acc_thresh:    .byte 45, 65, 85, 110, 135, 160, 185, 205
wpn_dmg_body_tbl:  .byte  6, 18,  8,  12, 10, 34, 45
wpn_dmg_head_tbl:  .byte  9, 40, 12,  16, 12, 72, 45
wpn_proj_type_tbl: .byte  0,  0,  1,   4,  2,  0,  3
wpn_proj_ticks_tbl:.byte  0,  0,  4,   4,  6,  0,  7

; combat_fire_pp_overcharge moved to calib.s (BANK_CODE2) to keep PRG_FIXED lean.
