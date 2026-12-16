; 3-Bot Red Team Spartan AI, 3D Elevation Projection, 2D Depth-Grid Clipping & In-World Pickups
.include "../engine/mmc5.inc"
.include "../game/game.inc"

.segment "ZEROPAGE"
bot_node:       .res 1
bot_dir:        .res 1
bot_pose:       .res 1
bot_angle:      .res 1
bot_lod:        .res 1
bot_sx:         .res 1
bot_sy:         .res 1
bot_vis:        .res 1
hit_flash_bot:  .res 1
hit_flash_pl:   .res 1
player_shield:  .res 1
player_hp:      .res 1
bot_shield:     .res 1
bot_hp:         .res 1
score_p:        .res 1
score_e:        .res 1
target_locked:  .res 1

.segment "RAM_BSS"
bot_ai_state:      .res 1
bot_ai_timer:      .res 1
bot_anim_timer:    .res 1
bot_fire_cd:       .res 1
bot_respawn_timer: .res 1
sp_depth_half:     .res 1
sp_depth_q2:       .res 1
rel_dx_lo:         .res 1
rel_dx_hi:         .res 1
rel_dy_lo:         .res 1
rel_dy_hi:         .res 1
rel_dz_lo:         .res 1
rel_dz_hi:         .res 1
dz_sign:           .res 1
fwd_lo:            .res 1
fwd_hi:            .res 1
lat_lo:            .res 1
lat_hi:            .res 1
mul_a:             .res 2
mul_b:             .res 1       ; signed Q7

; Multi-bot parallel arrays (BOT_COUNT = 3)
bots_node:         .res BOT_COUNT
bots_next_node:    .res BOT_COUNT
bots_move_t:       .res BOT_COUNT
bots_move_div:     .res BOT_COUNT
bots_dir:          .res BOT_COUNT
bots_pose:         .res BOT_COUNT
bots_angle:        .res BOT_COUNT
bots_lod:          .res BOT_COUNT
bots_sx:           .res BOT_COUNT
bots_sy:           .res BOT_COUNT
bots_vis:          .res BOT_COUNT
bots_depth_q2:     .res BOT_COUNT
bots_ai_state:     .res BOT_COUNT
bots_ai_timer:     .res BOT_COUNT
bots_anim_timer:   .res BOT_COUNT
bots_fire_cd:      .res BOT_COUNT
bots_respawn_timer:.res BOT_COUNT
bots_hit_flash:    .res BOT_COUNT
bots_shield:       .res BOT_COUNT
bots_hp:           .res BOT_COUNT
bots_sh_delay:     .res BOT_COUNT
bots_rech_wipe:    .res BOT_COUNT
bots_needles:      .res BOT_COUNT
bots_top_ok:       .res BOT_COUNT

bot_next_node:     .res 1
bot_move_t:        .res 1
bot_move_div:      .res 1
proj_next_node:    .res 1
proj_t:            .res 1
active_bot_idx:    .res 1
cur_bot_idx:       .res 1
bot_vis_spr_cnt:   .res 1
ent_depth_eff:     .res 1
draw_order:        .res BOT_COUNT
proj_node_tmp:     .res 1
proj_sx_tmp:       .res 1
proj_sy_tmp:       .res 1
proj_depth_q2:     .res 1
proj_depth_half:   .res 1
proj_base_sy:      .res 1
best_bot_score:    .res 1
best_bot_idx:      .res 1
bot_draw_cur:      .res 1
sec_sx_tmp:        .res 1
sec_sy_tmp:        .res 1
sec_pal_tmp:       .res 1
pk_cur_idx:        .res 1
pk_node_tmp:       .res 1
pk_pass_mode:      .res 1
pk_pal_tmp:        .res 1
pk_tile_r_tmp:     .res 1
pk_c_vis:          .res PICKUP_OBJ_COUNT
pk_c_sx:           .res PICKUP_OBJ_COUNT
pk_c_sy:           .res PICKUP_OBJ_COUNT
pk_c_dq2:          .res PICKUP_OBJ_COUNT
wpn_bg_mask:       .res 112
wpn_bg_mask_pend:  .res 112
proj_pdown_tmp:    .res 1
proj_sy_hi_tmp:    .res 1
depth_row_tmp:     .res 1
wpn_bit_tmp:       .res 1
wpn_bcol_tmp:      .res 1

.segment "GAMECODE"

; Load slot X (0..2) into active ZP/RAM scalars used by combat, hud, and metasprite renderer
.proc bot_load_slot_x
    lda bots_node,x
    sta bot_node
    lda bots_next_node,x
    sta bot_next_node
    lda bots_move_t,x
    sta bot_move_t
    lda bots_move_div,x
    sta bot_move_div
    lda bots_dir,x
    sta bot_dir
    lda bots_pose,x
    sta bot_pose
    lda bots_angle,x
    sta bot_angle
    lda bots_lod,x
    sta bot_lod
    lda bots_sx,x
    sta bot_sx
    lda bots_sy,x
    sta bot_sy
    lda bots_vis,x
    sta bot_vis
    lda bots_depth_q2,x
    sta sp_depth_q2
    lda bots_ai_state,x
    sta bot_ai_state
    lda bots_ai_timer,x
    sta bot_ai_timer
    lda bots_anim_timer,x
    sta bot_anim_timer
    lda bots_fire_cd,x
    sta bot_fire_cd
    lda bots_respawn_timer,x
    sta bot_respawn_timer
    lda bots_hit_flash,x
    sta hit_flash_bot
    lda bots_shield,x
    sta bot_shield
    lda bots_hp,x
    sta bot_hp
    lda bots_sh_delay,x
    sta bot_sh_delay
    lda bots_rech_wipe,x
    sta bot_rech_wipe
    lda bots_needles,x
    sta bot_needles
    rts
.endproc

; Save scalar bot state back into slot X (0..2)
.proc bot_save_slot_x
    lda bot_node
    sta bots_node,x
    lda bot_next_node
    sta bots_next_node,x
    lda bot_move_t
    sta bots_move_t,x
    lda bot_move_div
    sta bots_move_div,x
    lda bot_dir
    sta bots_dir,x
    lda bot_pose
    sta bots_pose,x
    lda bot_angle
    sta bots_angle,x
    lda bot_lod
    sta bots_lod,x
    lda bot_sx
    sta bots_sx,x
    lda bot_sy
    sta bots_sy,x
    lda bot_vis
    sta bots_vis,x
    lda sp_depth_q2
    sta bots_depth_q2,x
    lda bot_ai_state
    sta bots_ai_state,x
    lda bot_ai_timer
    sta bots_ai_timer,x
    lda bot_anim_timer
    sta bots_anim_timer,x
    lda bot_fire_cd
    sta bots_fire_cd,x
    lda bot_respawn_timer
    sta bots_respawn_timer,x
    lda hit_flash_bot
    sta bots_hit_flash,x
    lda bot_shield
    sta bots_shield,x
    lda bot_hp
    sta bots_hp,x
    lda bot_sh_delay
    sta bots_sh_delay,x
    lda bot_rech_wipe
    sta bots_rech_wipe,x
    lda bot_needles
    sta bots_needles,x
    rts
.endproc

; Sync combat-mutated active target scalars back to bots_*[active_bot_idx]
.proc bot_sync_active_back
    ldx active_bot_idx
    cpx #BOT_COUNT
    bcc :+
    ldx #0
:   lda bot_shield
    sta bots_shield,x
    lda bot_hp
    sta bots_hp,x
    lda bot_sh_delay
    sta bots_sh_delay,x
    lda bot_rech_wipe
    sta bots_rech_wipe,x
    lda bot_needles
    sta bots_needles,x
    lda hit_flash_bot
    sta bots_hit_flash,x
    lda bot_ai_state
    sta bots_ai_state,x
    lda bot_pose
    sta bots_pose,x
    lda bot_respawn_timer
    sta bots_respawn_timer,x
    lda bot_vis
    sta bots_vis,x
    rts
.endproc

.proc bot_init
    ldx #0
@init_lp:
    lda bot_init_node_tbl,x
    sta bots_node,x
    sta bots_next_node,x
    lda bot_init_dir_tbl,x
    sta bots_dir,x
    lda bot_init_fcd_tbl,x
    sta bots_fire_cd,x
    lda bot_init_ait_tbl,x
    sta bots_ai_timer,x
    lda #BOT_PATROL
    sta bots_ai_state,x
    lda #BPOSE_IDLE
    sta bots_pose,x
    lda #MAX_SHIELD
    sta bots_shield,x
    lda #MAX_HP
    sta bots_hp,x
    lda #0
    sta bots_move_t,x
    sta bots_move_div,x
    sta bots_vis,x
    sta bots_sx,x
    sta bots_sy,x
    sta bots_lod,x
    sta bots_angle,x
    sta bots_depth_q2,x
    sta bots_anim_timer,x
    sta bots_respawn_timer,x
    sta bots_hit_flash,x
    sta bots_sh_delay,x
    sta bots_rech_wipe,x
    sta bots_needles,x
    sta bots_top_ok,x
    inx
    cpx #BOT_COUNT
    bne @init_lp

    lda #0
    sta active_bot_idx
    sta target_locked
    sta bot_vis_spr_cnt
    ldx #0
    jsr bot_load_slot_x
    jsr wpn_bg_mask_clear
    jsr wpn_bg_mask_commit
    rts
.endproc

; Check whether candidate node in A is unoccupied by Player and by any other bot.
; Returns Z=1 if BLOCKED, Z=0 if FREE. Preserves A.
.proc is_node_free_for_cur_bot
    cmp cur_node
    beq @blocked
    ldy #0
@chk_other:
    cpy cur_bot_idx
    beq @next_other
    cmp bots_node,y
    beq @blocked
    cmp bots_next_node,y
    beq @blocked
@next_other:
    iny
    cpy #BOT_COUNT
    bne @chk_other
    lda #1                  ; Z=0 -> FREE
    rts
@blocked:
    lda #0                  ; Z=1 -> BLOCKED
    rts
.endproc

; Advance current loaded bot (slot cur_bot_idx) & compute 3D->2D elevation-aware projection
.proc bot_update_current
    lda hit_flash_bot
    beq :+
    dec hit_flash_bot
:
    ; Handle dead/collapse -> respawn loop
    lda bot_ai_state
    cmp #BOT_DEAD
    bne @alive
    lda #BPOSE_DEATH
    sta bot_pose
    lda bot_respawn_timer
    beq @do_respawn
    dec bot_respawn_timer
    lda bot_respawn_timer
    cmp #45
    bcs :+
    jmp @hide_bot
:   jmp @project_spartan
@do_respawn:
    ldy cur_bot_idx
    lda cur_node
    cmp #14
    bcc @spawn_east
    lda bot_respawn_w_tbl,y
    sta bot_node
    sta bot_next_node
    lda #0
    jmp @finish_spawn
@spawn_east:
    lda bot_respawn_e_tbl,y
    sta bot_node
    sta bot_next_node
    lda #2
@finish_spawn:
    sta bot_dir
    lda #0
    sta bot_move_t
    sta bot_move_div
    lda #BOT_PATROL
    sta bot_ai_state
    lda #MAX_SHIELD
    sta bot_shield
    lda #MAX_HP
    sta bot_hp
    lda #36
    sta bot_fire_cd
    lda #SFX_RESPAWN
    jsr apu_play_sfx
    jmp @project_spartan

@alive:
    jsr check_cur_bot_los
    bne :+
    jmp @do_patrol
:
    lda bot_ai_state
    cmp #BOT_PATROL
    bne :+
    lda #BOT_ENGAGE
    sta bot_ai_state
    lda #20
    sta bot_ai_timer
:
    ; Keep bot_dir in true 3D travel/patrol orientation so all 8 raytraced angles appear naturally!
    ; Only turn toward player when stationary and firing.
    lda bot_fire_cd
    beq @bot_fires
    dec bot_fire_cd
    jmp @animate_move
@bot_fires:
    lda bot_next_node
    cmp bot_node
    bne @skip_snap_dir
    lda cur_dir
    clc
    adc #2
    and #3
    sta bot_dir
@skip_snap_dir:
    lda bot_lod
    cmp #5
    bcc @chk_bot_act
    jsr rng_next
    and #$03
    bne @chk_bot_act
    lda #BPOSE_MELEE
    sta bot_pose
    jmp @finish_bot_act
@chk_bot_act:
    jsr rng_next
    and #$07
    cmp #$07
    beq @bot_throw_g
    cmp #$06
    beq @bot_jump_p
    lda #BPOSE_FIRE
    sta bot_pose
    jmp @finish_bot_act
@bot_throw_g:
    lda #BPOSE_GRENADE
    sta bot_pose
    jmp @finish_bot_act
@bot_jump_p:
    lda #BPOSE_JUMP
    sta bot_pose
@finish_bot_act:
    jsr rng_next
    and #$1F
    clc
    adc #34
    sta bot_fire_cd
    jsr combat_bot_shoot_player
    jmp @animate_move

@do_patrol:
    lda #BOT_PATROL
    sta bot_ai_state

@animate_move:
    inc bot_anim_timer
    lda bot_anim_timer
    and #$0F
    bne @check_step
    lda bot_anim_timer
    and #$3F
    cmp #$30
    bne @alt_walk
    lda #BPOSE_JUMP
    sta bot_pose
    jmp @check_step
@alt_walk:
    lda bot_pose
    cmp #BPOSE_WALK0
    beq :+
    lda #BPOSE_WALK0
    sta bot_pose
    jmp @check_step
:   lda #BPOSE_WALK1
    sta bot_pose

@check_step:
    lda bot_next_node
    cmp bot_node
    beq @at_rest_node
    ; Smooth 3D Q8.8 interpolation along edge bot_node -> bot_next_node
    inc bot_move_div
    lda bot_move_div
    and #$01
    bne :+
    inc bot_move_t
    lda bot_move_t
    cmp #16
    bcc :+
    lda bot_next_node
    sta bot_node
    lda #0
    sta bot_move_t
    lda #10
    ldx bot_ai_state
    cpx #BOT_PATROL
    beq @done_step_t
    lda #18
@done_step_t:
    sta bot_ai_timer
:   jmp @project_spartan

@at_rest_node:
    lda bot_ai_timer
    beq @take_step
    dec bot_ai_timer
    jmp @project_spartan

@take_step:
    lda bot_ai_state
    cmp #BOT_PATROL
    beq @patrol_step
    lda #18
    sta bot_ai_timer
    jsr rng_next
    and #$03
    tax
    jmp @try_edge_x

@patrol_step:
    lda #10
    sta bot_ai_timer
    jsr @pick_best_patrol_dir

@try_edge_x:
    stx tmp2
    lda bot_node
    asl a
    asl a
    clc
    adc tmp2
    tay
    lda walk_target_tbl,y
    cmp #$FF
    beq @fallback_any
    pha
    jsr is_node_free_for_cur_bot
    beq @try_pop_fallback
    pla
    sta bot_next_node
    stx bot_dir
    lda #0
    sta bot_move_t
    sta bot_move_div
    jmp @project_spartan
@try_pop_fallback:
    pla

@fallback_any:
    jsr rng_next
    and #$03
    sta tmp2
    lda bot_node
    asl a
    asl a
    clc
    adc tmp2
    tay
    lda walk_target_tbl,y
    cmp #$FF
    beq @project_spartan
    pha
    jsr is_node_free_for_cur_bot
    beq @fb_pop_done
    pla
    sta bot_next_node
    lda tmp2
    sta bot_dir
    lda #0
    sta bot_move_t
    sta bot_move_div
    jmp @project_spartan
@fb_pop_done:
    pla

@project_spartan:
    jsr check_cur_bot_los
    beq @hide_bot
    lda bot_next_node
    sta proj_next_node
    lda bot_move_t
    sta proj_t
    lda bot_node
    jsr project_world_pos
    bcs @in_frustum
@hide_bot:
    lda #0
    sta bot_vis
    ldx cur_bot_idx
    sta bots_top_ok,x
    rts

@in_frustum:
    lda proj_sx_tmp
    sta bot_sx
    lda proj_sy_tmp
    sta bot_sy
    lda proj_depth_q2
    sta sp_depth_q2
    lda proj_depth_half
    sta sp_depth_half

    ; Record whether the upper column at bot_sx is unoccluded for active-target priority
    lda bot_sx
    clc
    adc #4
    bcc :+
    lda #$FF
:   lsr a
    lsr a
    lsr a
    lsr a
    tax
    lda frame_depth_top,x
    clc
    adc #3
    bcs @top_clear
    cmp sp_depth_q2
    bcs @top_clear
    lda #0
    jmp @store_top_ok
@top_clear:
    lda #1
@store_top_ok:
    ldx cur_bot_idx
    sta bots_top_ok,x

    ; Map sp_depth_q2 -> 8 continuous LODs 7..0 (32x64 down to 8x16)
    lda sp_depth_q2
    ldx #7
    cmp #20
    bcc @set_lod
    dex
    cmp #26
    bcc @set_lod
    dex
    cmp #34
    bcc @set_lod
    dex
    cmp #44
    bcc @set_lod
    dex
    cmp #56
    bcc @set_lod
    dex
    cmp #72
    bcc @set_lod
    dex
    cmp #96
    bcc @set_lod
    dex
@set_lod:
    ; Sniper 2X (+2 LOD) / 10X (+3 LOD) optical magnification up to LOD 7 (32x64)
    lda wpn_id
    cmp #WPN_SNIPER
    bne @lod_store
    lda sniper_zoom
    beq @lod_store
    cmp #1
    bne @zoom10
    inx
    inx
    jmp @clamp_lod
@zoom10:
    inx
    inx
    inx
@clamp_lod:
    cpx #8
    bcc @lod_store
    ldx #7
@lod_store:
    stx bot_lod

    ; Compute 8-way relative viewing angle 0..7
    lda tmp2                ; player yaw (0..63)
    asl a
    asl a                   ; BAM 0..255
    clc
    adc #144                ; +128 opposite facing + 16 half-sector rounding
    pha
    lda bot_dir
    asl a
    asl a
    asl a
    asl a
    asl a
    asl a                   ; bot_dir * 64
    sta gtmp0
    pla
    sec
    sbc gtmp0
    lsr a
    lsr a
    lsr a
    lsr a
    lsr a
    and #7
    sta bot_angle

    lda #1
    sta bot_vis
    rts

@pick_best_patrol_dir:
    ldy cur_node
    lda game_mode
    cmp #MODE_CTF
    beq @ctf_goal
    cmp #MODE_ODDBALL
    beq @ball_goal
    jmp @have_goal_y
@ctf_goal:
    lda ctf_bot_carrier
    beq @ctf_steal_flag
    cmp #$FF
    bne @ctf_bot_has
    ldy ctf_red_node        ; Chase dropped Red Flag
    jmp @have_goal_y
@ctf_bot_has:
    sec
    sbc #1
    cmp cur_bot_idx
    bne @have_goal_y
    ldy #24                 ; Carrier bot runs Player's Flag back to East Base (node 24)
    jmp @have_goal_y
@ctf_steal_flag:
    lda bot_node
    cmp #5
    beq @ctf_go_n0
    cmp #7
    beq @ctf_go_n0
    cmp #4
    beq @ctf_go_n0
    cmp #2
    bne @ctf_chk_13
    ldy #1                  ; Exit Red Base interior (Node 2 -> 1 -> 6 -> 5 -> 0)
    jmp @have_goal_y
@ctf_chk_13:
    cmp #1
    beq @ctf_go_n6
    cmp #3
    beq @ctf_go_n6
    ldy #5                  ; Route via red_north_flank (direct edge 5 -> 0!)
    jmp @have_goal_y
@ctf_go_n6:
    ldy #6
    jmp @have_goal_y
@ctf_go_n0:
    ldy #0                  ; Step straight onto West Flag Stand (node 0)
    jmp @have_goal_y
@ball_goal:
    lda ball_carrier
    bne @have_goal_y
    ldy ball_node           ; Race to loose Oddball Skull!
@have_goal_y:
    lda node_pos_x_hi,y
    sta gtmp0
    lda node_pos_y_hi,y
    sta gtmp1
    lda #$FF
    sta tmp3
    lda #0
    sta tmp2
    ldx #0
@dir_lp:
    lda bot_node
    asl a
    asl a
    stx mul_a
    clc
    adc mul_a
    tay
    lda walk_target_tbl,y
    cmp #$FF
    beq @next_pdir
    tay
    lda node_pos_x_hi,y
    sec
    sbc gtmp0
    bpl :+
    eor #$FF
    clc
    adc #1
:   sta mul_a+1
    lda node_pos_y_hi,y
    sec
    sbc gtmp1
    bpl :+
    eor #$FF
    clc
    adc #1
:   clc
    adc mul_a+1
    cmp tmp3
    bcs @next_pdir
    sta tmp3
    stx tmp2
@next_pdir:
    inx
    cpx #4
    bne @dir_lp
    ldx tmp2
    rts
.endproc

; Advance all 3 Red Team bots and select the active combat/render focus closest to reticle
.proc bot_update
    lda #0
    sta cur_bot_idx
@bot_loop:
    ldx cur_bot_idx
    jsr bot_load_slot_x
    jsr bot_update_current
    ldx cur_bot_idx
    jsr bot_save_slot_x
    inc cur_bot_idx
    lda cur_bot_idx
    cmp #BOT_COUNT
    bne @bot_loop

    ; Select active_bot_idx: unoccluded visible live bot closest in 2D to (aim_x, aim_y)
    lda #$FF
    sta best_bot_score
    sta best_bot_idx
    ldx #0
@sel_lp:
    lda bots_vis,x
    beq @sel_next
    lda bots_ai_state,x
    cmp #BOT_DEAD
    beq @sel_next
    lda bots_sx,x
    sec
    sbc aim_x
    bcs :+
    eor #$FF
    clc
    adc #1
:   lsr a                   ; 0..127 horizontal distance / 2
    sta tmp0
    lda bots_sy,x
    sec
    sbc #18
    bcs :+
    lda #0
:   sec
    sbc aim_y
    bcs :+
    eor #$FF
    clc
    adc #1
:   lsr a
    lsr a                   ; 0..55 vertical distance / 4
    clc
    adc tmp0
    cmp #128
    bcc :+
    lda #127
:   ldy bots_top_ok,x
    bne :+
    ora #$80                ; penalize center-occluded bots vs open-view bots
:   cmp best_bot_score
    bcs @sel_next
    sta best_bot_score
    stx best_bot_idx
@sel_next:
    inx
    cpx #BOT_COUNT
    bne @sel_lp

    lda best_bot_idx
    cmp #$FF
    bne @got_active
    ; Fallback: any visible bot (e.g. dying pose), else slot 0
    ldx #0
@fb_sel:
    lda bots_vis,x
    bne @got_active_x
    inx
    cpx #BOT_COUNT
    bne @fb_sel
    lda #0
    jmp @got_active
@got_active_x:
    txa
@got_active:
    sta active_bot_idx
    tax
    jsr bot_load_slot_x
    lda bot_vis
    bne :+
    sta target_locked
:   rts
.endproc

; Check smooth LOS along bot_node or bot_next_node (once move_t >= 4). Returns Z=0 if clear.
.proc check_cur_bot_los
    lda bot_node
    jsr check_los_node_a
    bne @los_yes
    lda bot_next_node
    cmp bot_node
    beq @los_no
    lda bot_move_t
    cmp #4
    bcc @los_no
    lda bot_next_node
    jmp check_los_node_a
@los_yes:
    lda #1
@los_no:
    rts
.endproc

; Check los_matrix[cur_node * 32 + A] (BANK_META0 active on return). Returns Z=0 if clear.
.proc check_los_node_a
    sta tmp1
    lda #($80 | BANK_META0)
    sta MMC5_PRG_8000
    lda cur_node
    sta ptr0
    lda #0
    sta ptr0+1
    asl ptr0
    rol ptr0+1
    asl ptr0
    rol ptr0+1
    asl ptr0
    rol ptr0+1
    asl ptr0
    rol ptr0+1
    asl ptr0
    rol ptr0+1
    clc
    lda ptr0
    adc #<los_matrix
    sta ptr0
    lda ptr0+1
    adc #>los_matrix
    sta ptr0+1
    ldy tmp1
    lda (ptr0),y
    rts
.endproc

; Draw all visible Red Team Spartans sorted front-to-back with per-8x16-sprite 2D depth clipping
.proc bot_draw
    lda #0
    sta bot_vis_spr_cnt
    sta draw_order
    lda #1
    sta draw_order+1
    lda #2
    sta draw_order+2

    ; 3-element ascending sort on draw_order by bots_depth_q2 (closer bot gets lower OAM priority!)
    ldx draw_order
    ldy draw_order+1
    lda bots_depth_q2,y
    cmp bots_depth_q2,x
    bcs :+
    stx draw_order+1
    sty draw_order
:   ldx draw_order+1
    ldy draw_order+2
    lda bots_depth_q2,y
    cmp bots_depth_q2,x
    bcs :+
    stx draw_order+2
    sty draw_order+1
:   ldx draw_order
    ldy draw_order+1
    lda bots_depth_q2,y
    cmp bots_depth_q2,x
    bcs :+
    stx draw_order+1
    sty draw_order
:
    lda #0
    sta cur_bot_idx
@draw_loop:
    ldy cur_bot_idx
    ldx draw_order,y
    lda bots_vis,x
    bne @vis_bot
@next_draw_bot:
    inc cur_bot_idx
    lda cur_bot_idx
    cmp #BOT_COUNT
    bne @draw_loop
    lda #($80 | BANK_META0)
    sta MMC5_PRG_8000
    rts

@vis_bot:
    stx bot_draw_cur
    ; Set per-entity geometry depth threshold = max(1, depth_q2 - 1) (0.25m tolerance)
    lda bots_depth_q2,x
    sec
    sbc #1
    bcs :+
    lda #1
:   bne :+
    lda #1
:   sta ent_depth_eff

    cpx active_bot_idx
    beq @draw_active_spartan
    jmp @draw_secondary_spartan

@draw_active_spartan:
    ; Index = ((bot_pose & 3) << 6) | (bot_angle << 3) | bot_lod (0..255 in _p0 or _p1)
    lda bot_pose
    and #$03
    asl a
    asl a
    asl a
    ora bot_angle
    asl a
    asl a
    asl a
    ora bot_lod
    tax

    lda #($80 | BANK_META2)
    sta MMC5_PRG_8000
    lda bot_pose
    and #$04
    bne @use_p1
    lda spartan_chr_bank_lo_p0,x
    sta spr_bank2
    lda spartan_chr_bank_hi_p0,x
    sta spr_bank2_hi
    lda vfx_bank_busy
    bne :+
    lda spartan_fres_bank_lo_p0,x
    sta spr_bank3
    lda spartan_fres_bank_hi_p0,x
    sta spr_bank3_hi
:   lda spartan_meta_ptr_lo_p0,x
    sta ptr0
    lda spartan_meta_ptr_hi_p0,x
    sta ptr0+1
    lda spartan_meta_bank_p0,x
    jmp @got_sp_meta
@use_p1:
    lda spartan_chr_bank_lo_p1,x
    sta spr_bank2
    lda spartan_chr_bank_hi_p1,x
    sta spr_bank2_hi
    lda vfx_bank_busy
    bne :+
    lda spartan_fres_bank_lo_p1,x
    sta spr_bank3
    lda spartan_fres_bank_hi_p1,x
    sta spr_bank3_hi
:   lda spartan_meta_ptr_lo_p1,x
    sta ptr0
    lda spartan_meta_ptr_hi_p1,x
    sta ptr0+1
    lda spartan_meta_bank_p1,x
@got_sp_meta:
    ora #$80
    sta MMC5_PRG_8000

    ; Determine 32X Shield FX mode for this frame
    lda #0
    sta gtmp1
    lda bot_ai_state
    cmp #BOT_DEAD
    beq @fx_decided
    lda hit_flash_bot
    beq @chk_rech_fx
    lda bot_shield
    beq @chk_rech_fx
    lda hit_flash_bot
    and #$03
    beq @fx_decided
    lda #1
    sta gtmp1
    jmp @fx_decided
@chk_rech_fx:
    lda bot_sh_delay
    bne @chk_depl_fx
    lda bot_shield
    cmp #MAX_SHIELD
    bcs @fx_decided
    lda #2
    sta gtmp1
    jmp @fx_decided
@chk_depl_fx:
    lda bot_shield
    bne @fx_decided
    lda frame_lo
    and #$07
    bne @fx_decided
    lda #3
    sta gtmp1

@fx_decided:
    ldy #0
    lda (ptr0),y
    bne :+
    jmp @done_active
:   sta sp_cnt
    lda #1
    sta sp_idx
@sp_lp:
    ldy sp_idx
    lda (ptr0),y            ; signed dx
    bpl @dx_p
    clc
    adc bot_sx
    bcc @next_sp
    jmp @got_x
@dx_p:
    clc
    adc bot_sx
    bcs @next_sp
@got_x:
    tax
    iny
    lda (ptr0),y            ; signed dy (negative above bot_sy feet)
    sta tmp3
    clc
    adc bot_sy
    cmp #224
    bcs @next_sp
    sta gtmp0
    iny
    lda (ptr0),y            ; odd tile $01..$7F -> Normal $5125

    ; Clip sprite 8x16 cell against 32-byte 2D Battle Creek geometry depth buffer!
    ldy gtmp0
    jsr check_spr_depth_xy
    bcc @next_sp
    inc bot_vis_spr_cnt

    ldy gtmp1
    beq @push_normal
    cpy #1
    beq @push_fres_cyan
    cpy #2
    beq @test_wipe_band
    ; Mode 3: Depleted Crackle on alternating cells
    pha
    lda sp_cnt
    and #$01
    bne @m3_norm
    pla
    ldy vfx_bank_busy
    bne @push_normal
    ora #$80
    ldy #3
    jmp @push_sp_attr_y
@m3_norm:
    pla
    jmp @push_normal

@test_wipe_band:
    pha                     ; preserve Spartan sprite tile across depth-band compare
    lda tmp3
    eor #$FF
    clc
    adc #1
    sec
    sbc bot_rech_wipe
    bpl :+
    eor #$FF
    clc
    adc #1
:   cmp #14
    pla                     ; restore tile in A (PLA leaves Carry intact!)
    bcs @push_normal
@push_fres_cyan:
    ldy vfx_bank_busy
    bne @push_normal
    ora #$80                ; Switch tile to $81..$FF ($5127 Fresnel Twin Bank)
    ldy #2
@push_sp_attr_y:
    sty tmp0
    ldy gtmp0
    jsr oam_push_guarded
    jmp @next_sp

@push_normal:
    ldy #0
    sty tmp0
    ldy gtmp0
    jsr oam_push_guarded
@next_sp:
    lda sp_idx
    clc
    adc #4
    sta sp_idx
    dec sp_cnt
    beq @done_active
    jmp @sp_lp

@done_active:
    lda bot_vis_spr_cnt
    bne :+
    sta target_locked
    jmp @next_draw_bot
:   lda bot_ai_state
    cmp #BOT_DEAD
    beq @next_active_done
    lda game_mode
    cmp #MODE_CTF
    beq @chk_bot_flag_ov
    cmp #MODE_ODDBALL
    beq @chk_bot_ball_ov
@next_active_done:
    jmp @next_draw_bot
@chk_bot_flag_ov:
    lda active_bot_idx
    clc
    adc #1
    cmp ctf_bot_carrier
    bne @next_active_done
    lda #SPR_TILE_PK_FLAG_L
    sta gtmp0
    lda #SPR_TILE_PK_FLAG_R
    sta pk_tile_r_tmp
    lda #0
    sta tmp0
    jmp @draw_carrier_icon
@chk_bot_ball_ov:
    lda active_bot_idx
    clc
    adc #2
    cmp ball_carrier
    bne @next_active_done
    lda #SPR_TILE_SKULL_L
    sta gtmp0
    lda #SPR_TILE_SKULL_R
    sta pk_tile_r_tmp
    lda #2
    sta tmp0
@draw_carrier_icon:
    lda #($80 | BANK_META2)
    sta MMC5_PRG_8000
    ldx bot_lod
    lda spartan_lod_h,x
    clc
    adc #18
    sta gtmp1
    lda bot_sy
    sec
    sbc gtmp1
    bcs :+
    lda #16
:   cmp #16
    bcs :+
    lda #16
:   tay
    lda bot_sx
    sec
    sbc #8
    bcs :+
    lda #4
:   tax
    lda gtmp0
    jsr check_spr_depth_xy
    bcc :+
    jsr oam_push_guarded
:   ldx bot_sx
    lda pk_tile_r_tmp
    jsr check_spr_depth_xy
    bcc :+
    jsr oam_push_guarded
:   jmp @next_draw_bot

@draw_secondary_spartan:
    lda oam_idx
    cmp #240
    bcc :+
    jmp @next_draw_bot
:   ldx bot_draw_cur
    lda bots_ai_state,x
    cmp #BOT_DEAD
    bne :+
    jmp @next_draw_bot
:   lda bots_sx,x
    sta sec_sx_tmp
    lda bots_sy,x
    sta sec_sy_tmp
    lda #0
    ldy bots_hit_flash,x
    beq :+
    lda #2
:   sta sec_pal_tmp
    lda bots_depth_q2,x
    cmp #72
    bcs @sec_tiny_s0
    cmp #40
    bcs @sec_med_s1
    jmp @sec_near_2x2

@sec_tiny_s0:
    lda sec_sy_tmp
    sec
    sbc #16
    bcc @sec_tiny_done
    cmp #224
    bcs @sec_tiny_done
    tay
    lda sec_sx_tmp
    sec
    sbc #4
    bcc @sec_tiny_done
    tax
    lda #SPR_TILE_BOT2_S0
    jsr check_spr_depth_xy
    bcc @sec_tiny_done
    lda sec_pal_tmp
    ldx bot_draw_cur
    ldy bots_angle,x
    cpy #5
    bcc :+
    ora #$40                ; H-flip silhouette to reflect left-facing travel angle
:   sta tmp0
    lda bot_sy
    pha
    lda sec_sy_tmp
    sec
    sbc #16
    tay
    pla
    sta tmp1
    lda sec_sx_tmp
    sec
    sbc #4
    tax
    lda #SPR_TILE_BOT2_S0
    jsr oam_push_guarded
@sec_tiny_done:
    jmp @sec_done

@sec_med_s1:
    lda sec_sy_tmp
    sec
    sbc #18
    bcc @sec_tiny_done
    cmp #224
    bcs @sec_tiny_done
    sta tmp1
    lda sec_sx_tmp
    sec
    sbc #8
    bcc @sec_m_r
    tax
    ldy tmp1
    lda #SPR_TILE_BOT2_S1_L
    jsr check_spr_depth_xy
    bcc @sec_m_r
    lda sec_pal_tmp
    sta tmp0
    lda #SPR_TILE_BOT2_S1_L
    jsr oam_push_guarded
@sec_m_r:
    ldx sec_sx_tmp
    ldy tmp1
    lda #SPR_TILE_BOT2_S1_R
    jsr check_spr_depth_xy
    bcc @sec_done
    lda sec_pal_tmp
    sta tmp0
    lda #SPR_TILE_BOT2_S1_R
    jsr oam_push_guarded
    jmp @sec_done

@sec_near_2x2:
    ldy #0                  ; 4-tile 16x32 secondary Red Spartan ($68..$6E, Bank 128)
@sec_lp:
    lda oam_idx
    cmp #252
    bcs @sec_done
    lda sec_sx_tmp
    ldx sec_dx_tbl,y
    beq @sec_x_ok
    sec
    sbc #8
    bcc @sec_next
@sec_x_ok:
    tax
    lda sec_sy_tmp
    sec
    sbc sec_neg_dy_tbl,y
    bcc @sec_next
    cmp #224
    bcs @sec_next
    sta tmp1
    lda sec_tile_tbl,y
    sty tmp3
    ldy tmp1
    jsr check_spr_depth_xy
    bcc @sec_skip_push
    ldy sec_pal_tmp
    sty tmp0
    ldy tmp1
    jsr oam_push_guarded
@sec_skip_push:
    ldy tmp3
@sec_next:
    iny
    cpy #4
    bne @sec_lp
@sec_done:
    jmp @next_draw_bot
.endproc

.segment "CODE"

; Unsigned 16/8 helper: A = val (0..255), Y = divisor (>= 1).
; Returns quotient (val * 160) / divisor in A (0..255). C=0 valid, C=1 overflow (>=256 -> $FF).
.proc div_u8_x160_by_u8
    sta mul_a
    lda #0
    sta mul_a+1
    ldx #5
@sh5:
    asl mul_a
    rol mul_a+1
    dex
    bne @sh5
    lda mul_a
    sta gtmp0
    lda mul_a+1
    sta gtmp1
    asl mul_a
    rol mul_a+1
    asl mul_a
    rol mul_a+1
    clc
    lda mul_a
    adc gtmp0
    sta gtmp0
    lda mul_a+1
    adc gtmp1
    sta gtmp1               ; gtmp1:gtmp0 = val * 160
    sty mul_a               ; mul_a = divisor

    lda gtmp1
    cmp mul_a
    bcc :+
    lda #$FF
    sec
    rts
:   ldx #8
@d16_lp:
    asl gtmp0
    rol a
    bcs @d16_sub
    cmp mul_a
    bcc @d16_skip
@d16_sub:
    sec
    sbc mul_a
    inc gtmp0
@d16_skip:
    dex
    bne @d16_lp
    lda gtmp0
    clc
    rts
.endproc

; Signed 16-bit Q8.8 (mul_a) * signed 8-bit Q7 (mul_b) -> Q8 result in mul_a
.proc mul_q8_q7
    lda mul_b
    bpl @b_pos
    eor #$FF
    clc
    adc #1
    sta mul_b
    lda #1
    jmp :+
@b_pos:
    lda #0
:   sta gtmp0

    lda mul_a+1
    bpl @a_pos
    lda gtmp0
    eor #1
    sta gtmp0
    lda #0
    sec
    sbc mul_a
    sta mul_a
    lda #0
    sbc mul_a+1
    sta mul_a+1
@a_pos:
    lda #0
    sta gtmp1
    sta tmp0
    sta tmp1
    ldx #8
@m_lp:
    lsr mul_b
    bcc @m_skip
    clc
    lda tmp0
    adc mul_a
    sta tmp0
    lda tmp1
    adc mul_a+1
    sta tmp1
@m_skip:
    ror tmp1
    ror tmp0
    ror gtmp1
    dex
    bne @m_lp
    asl gtmp1
    rol tmp0
    rol tmp1
    lda tmp0
    sta mul_a
    lda tmp1
    sta mul_a+1

    lda gtmp0
    beq @m_done
    lda #0
    sec
    sbc mul_a
    sta mul_a
    lda #0
    sbc mul_a+1
    sta mul_a+1
@m_done:
    rts
.endproc

; Zero 112-byte pending 1P weapon BG occlusion bitmask (preserves X).
.proc wpn_bg_mask_clear
    txa
    pha
    lda #0
    ldx #111
:   sta wpn_bg_mask_pend,x
    dex
    bpl :-
    pla
    tax
    rts
.endproc

; Mark stamped BG run: A=row (0..27), wpn_tmp_c=col, wpn_run_cnt=count.
; Preserves A and leaves Y=0 for setup_run_ptrs.
.proc wpn_bg_mask_mark_run
    pha
    cmp #28
    bcs @mr_done
    asl a
    asl a
    sta depth_row_tmp
    lda wpn_tmp_c
    sta tmp2
    lda wpn_run_cnt
    beq @mr_done
    sta tmp3
@mr_lp:
    lda tmp2
    cmp #32
    bcs @mr_nxt
    lsr a
    lsr a
    lsr a
    clc
    adc depth_row_tmp
    tax
    lda tmp2
    and #$07
    tay
    lda wpn_bg_mask_pend,x
    ora bit_mask_tbl,y
    sta wpn_bg_mask_pend,x
@mr_nxt:
    inc tmp2
    dec tmp3
    bne @mr_lp
@mr_done:
    ldy #$00
    pla
    rts
.endproc

; Copy pending 1P weapon BG mask -> active mask on PPU commit.
.proc wpn_bg_mask_commit
    ldx #111
:   lda wpn_bg_mask_pend,x
    sta wpn_bg_mask,x
    dex
    bpl :-
    rts
.endproc

; Compare sprite X=sx, Y=sy against frame_depth_top/bot, ent_depth_eff, and 1P weapon BG silhouette.
; Preserves A, X, Y and all ZP scratch temps. Returns C=1 if VISIBLE, C=0 if OCCLUDED.
.proc check_spr_depth_xy
    pha
    txa
    pha
    tya
    pha
    txa
    clc
    adc #4
    bcc :+
    lda #$FF
:   lsr a
    lsr a
    lsr a
    lsr a
    tax
    tya
    clc
    adc #8
    bcs @use_bot
    cmp #120
    bcs @use_bot
    lda frame_depth_top,x
    jmp @cmp_geo
@use_bot:
    lda frame_depth_bot,x
@cmp_geo:
    cmp ent_depth_eff
    bcs :+
    jmp @occluded
:   tsx
    lda $0102,x             ; saved X (spr_x)
    clc
    adc #4
    bcc :+
    lda #$FF
:   lsr a
    lsr a
    lsr a                   ; col 0..31
    tay
    lsr a
    lsr a
    lsr a
    sta wpn_bcol_tmp
    tya
    and #$07
    tay
    lda bit_mask_tbl,y
    sta wpn_bit_tmp

    ; Test upper half (sy + 2) against 1P weapon BG bitmask
    lda $0101,x             ; saved Y (spr_y)
    clc
    adc #2
    bcs @chk_bot_pt
    cmp #224
    bcs @chk_bot_pt
    and #$F8
    lsr a                   ; row * 4 (0..108)
    clc
    adc wpn_bcol_tmp
    tay
    lda wpn_bg_mask,y
    and wpn_bit_tmp
    beq :+
    jmp @occluded
:

@chk_bot_pt:
    ; Test lower half (sy + 13) across center (sx+4), left (sx+1), and right (sx+6) vs 1P weapon BG bitmask
    tsx
    lda $0101,x             ; saved Y (spr_y)
    clc
    adc #13
    bcs @visible
    cmp #224
    bcs @visible
    and #$F8
    lsr a
    sta depth_row_tmp
    clc
    adc wpn_bcol_tmp
    tay
    lda wpn_bg_mask,y
    and wpn_bit_tmp
    beq :+
    jmp @occluded
:

    tsx
    lda $0102,x             ; saved X (spr_x)
    clc
    adc #1
    bcs @chk_right_edge
    lsr a
    lsr a
    lsr a
    tay
    lsr a
    lsr a
    lsr a
    clc
    adc depth_row_tmp
    tax
    tya
    and #$07
    tay
    lda wpn_bg_mask,x
    and bit_mask_tbl,y
    bne @occluded

@chk_right_edge:
    tsx
    lda $0102,x             ; saved X (spr_x)
    clc
    adc #6
    bcs @visible
    lsr a
    lsr a
    lsr a
    tay
    lsr a
    lsr a
    lsr a
    clc
    adc depth_row_tmp
    tax
    tya
    and #$07
    tay
    lda wpn_bg_mask,x
    and bit_mask_tbl,y
    bne @occluded
@visible:
    sec
    .byte $24               ; BIT zp skips CLC
@occluded:
    clc
    pla
    tay
    pla
    tax
    pla
    rts
.endproc

; Project 3D world node (A = node id 0..29) to screen (proj_sx_tmp, proj_sy_tmp),
; setting proj_depth_q2, proj_depth_half, and tmp2 (cam_yaw>>2). Returns C=1 valid, C=0 clipped.
; Leaves BANK_META0 active on return.
.proc project_world_pos
    sta proj_node_tmp
    lda #($80 | BANK_META1)
    sta MMC5_PRG_8000

    clc
    lda #<frame_cam_x_lo
    adc cur_frame_lo
    sta ptr0
    lda #>frame_cam_x_lo
    adc cur_frame_hi
    sta ptr0+1
    ldy #0
    lda (ptr0),y
    sta rel_dx_lo

    clc
    lda #<frame_cam_x_hi
    adc cur_frame_lo
    sta ptr0
    lda #>frame_cam_x_hi
    adc cur_frame_hi
    sta ptr0+1
    lda (ptr0),y
    sta rel_dx_hi

    clc
    lda #<frame_cam_y_lo
    adc cur_frame_lo
    sta ptr0
    lda #>frame_cam_y_lo
    adc cur_frame_hi
    sta ptr0+1
    lda (ptr0),y
    sta rel_dy_lo

    clc
    lda #<frame_cam_y_hi
    adc cur_frame_lo
    sta ptr0
    lda #>frame_cam_y_hi
    adc cur_frame_hi
    sta ptr0+1
    lda (ptr0),y
    sta rel_dy_hi

    clc
    lda #<frame_cam_z_lo
    adc cur_frame_lo
    sta ptr0
    lda #>frame_cam_z_lo
    adc cur_frame_hi
    sta ptr0+1
    lda (ptr0),y
    sta rel_dz_lo

    clc
    lda #<frame_cam_z_hi
    adc cur_frame_lo
    sta ptr0
    lda #>frame_cam_z_hi
    adc cur_frame_hi
    sta ptr0+1
    lda (ptr0),y
    sta rel_dz_hi

    clc
    lda #<frame_cam_pdown
    adc cur_frame_lo
    sta ptr0
    lda #>frame_cam_pdown
    adc cur_frame_hi
    sta ptr0+1
    lda (ptr0),y
    sta proj_pdown_tmp

    lda #($80 | BANK_META0)
    sta MMC5_PRG_8000
    lda proj_t
    beq @world_uninterp
    lda proj_next_node
    cmp proj_node_tmp
    bne @world_interp

@world_uninterp:
    ldx proj_node_tmp
    sec
    lda node_pos_x_lo,x
    sbc rel_dx_lo
    sta rel_dx_lo
    lda node_pos_x_hi,x
    sbc rel_dx_hi
    sta rel_dx_hi

    sec
    lda node_pos_y_lo,x
    sbc rel_dy_lo
    sta rel_dy_lo
    lda node_pos_y_hi,x
    sbc rel_dy_hi
    sta rel_dy_hi

    sec
    lda node_pos_z_lo,x
    sbc rel_dz_lo
    sta rel_dz_lo
    lda node_pos_z_hi,x
    sbc rel_dz_hi
    sta rel_dz_hi
    jmp @done_world_pos

@world_interp:
    ; X axis interpolated: base + ((next - base) * (proj_t << 3)) >> 8 - cam
    ldx proj_node_tmp
    ldy proj_next_node
    sec
    lda node_pos_x_lo,y
    sbc node_pos_x_lo,x
    sta mul_a
    lda node_pos_x_hi,y
    sbc node_pos_x_hi,x
    sta mul_a+1
    lda proj_t
    asl a
    asl a
    asl a
    sta mul_b
    jsr mul_q8_q7
    ldx proj_node_tmp
    clc
    lda node_pos_x_lo,x
    adc mul_a
    pha
    lda node_pos_x_hi,x
    adc mul_a+1
    tay
    pla
    sec
    sbc rel_dx_lo
    sta rel_dx_lo
    tya
    sbc rel_dx_hi
    sta rel_dx_hi

    ; Y axis interpolated
    ldx proj_node_tmp
    ldy proj_next_node
    sec
    lda node_pos_y_lo,y
    sbc node_pos_y_lo,x
    sta mul_a
    lda node_pos_y_hi,y
    sbc node_pos_y_hi,x
    sta mul_a+1
    lda proj_t
    asl a
    asl a
    asl a
    sta mul_b
    jsr mul_q8_q7
    ldx proj_node_tmp
    clc
    lda node_pos_y_lo,x
    adc mul_a
    pha
    lda node_pos_y_hi,x
    adc mul_a+1
    tay
    pla
    sec
    sbc rel_dy_lo
    sta rel_dy_lo
    tya
    sbc rel_dy_hi
    sta rel_dy_hi

    ; Z axis interpolated
    ldx proj_node_tmp
    ldy proj_next_node
    sec
    lda node_pos_z_lo,y
    sbc node_pos_z_lo,x
    sta mul_a
    lda node_pos_z_hi,y
    sbc node_pos_z_hi,x
    sta mul_a+1
    lda proj_t
    asl a
    asl a
    asl a
    sta mul_b
    jsr mul_q8_q7
    ldx proj_node_tmp
    clc
    lda node_pos_z_lo,x
    adc mul_a
    pha
    lda node_pos_z_hi,x
    adc mul_a+1
    tay
    pla
    sec
    sbc rel_dz_lo
    sta rel_dz_lo
    tya
    sbc rel_dz_hi
    sta rel_dz_hi
@done_world_pos:

    clc
    lda #<frame_cam_yaw
    adc cur_frame_lo
    sta ptr0
    lda #>frame_cam_yaw
    adc cur_frame_hi
    sta ptr0+1
    ldy #0
    lda (ptr0),y
    lsr a
    lsr a
    sta tmp2

    ; fwd = rel_dx * cos + rel_dy * sin
    lda rel_dx_lo
    sta mul_a
    lda rel_dx_hi
    sta mul_a+1
    ldx tmp2
    lda cos64,x
    sta mul_b
    jsr mul_q8_q7
    lda mul_a
    sta fwd_lo
    lda mul_a+1
    sta fwd_hi

    lda rel_dy_lo
    sta mul_a
    lda rel_dy_hi
    sta mul_a+1
    ldx tmp2
    lda sin64,x
    sta mul_b
    jsr mul_q8_q7
    clc
    lda fwd_lo
    adc mul_a
    sta fwd_lo
    lda fwd_hi
    adc mul_a+1
    sta fwd_hi

    ; Must be strictly in front of camera (fwd >= 1.25 -> $0140? Original checked fwd_hi>=1 or fwd_lo>=$40, i.e. 0.25)
    lda fwd_hi
    bpl :+
@fail_early:
    clc
    rts
:   bne :+
    lda fwd_lo
    cmp #$40
    bcc @fail_early
:
    ; lat = rel_dx * sin - rel_dy * cos
    lda rel_dx_lo
    sta mul_a
    lda rel_dx_hi
    sta mul_a+1
    ldx tmp2
    lda sin64,x
    sta mul_b
    jsr mul_q8_q7
    lda mul_a
    sta lat_lo
    lda mul_a+1
    sta lat_hi

    lda rel_dy_lo
    sta mul_a
    lda rel_dy_hi
    sta mul_a+1
    ldx tmp2
    lda cos64,x
    sta mul_b
    jsr mul_q8_q7
    sec
    lda lat_lo
    sbc mul_a
    sta lat_lo
    lda lat_hi
    sbc mul_a+1
    sta lat_hi

    ; Compute proj_depth_q2 = clamp(fwd >> 6, 2, 250) WITHOUT mutating fwd_lo/fwd_hi
    lda fwd_hi
    cmp #62
    bcc @calc_dq2
    lda #250
    jmp @store_dq2
@calc_dq2:
    lda fwd_lo
    asl a
    pha
    lda fwd_hi
    rol a
    sta tmp0
    pla
    asl a
    lda tmp0
    rol a
    cmp #2
    bcs :+
    lda #2
:   cmp #250
    bcc @store_dq2
    lda #250
@store_dq2:
    sta proj_depth_q2
    lsr a
    cmp #2
    bcs :+
    lda #2
:   cmp #56
    bcc :+
    lda #56
:   sta proj_depth_half

    ; Check frustum |lat| < fwd -> sx = 128 + (lat * 160) / fwd
    lda lat_hi
    sta tmp3
    bpl :+
    lda #0
    sec
    sbc lat_lo
    sta lat_lo
    lda #0
    sbc lat_hi
    sta lat_hi
:
@norm_div:
    lda fwd_hi
    bne @do_shr
    lda fwd_lo
    bpl @div_ready
@do_shr:
    lsr fwd_hi
    ror fwd_lo
    lsr lat_hi
    ror lat_lo
    jmp @norm_div
@div_ready:
    lda lat_hi
    bne @fail
    lda lat_lo
    cmp fwd_lo
    bcc @in_frust
@fail:
    clc
    rts
@in_frust:
    ldy fwd_lo
    jsr div_u8_x160_by_u8
    bcs @fail
    cmp #116
    bcs @fail

    bit tmp3
    bmi @sx_left
    clc
    adc #128
    jmp @store_sx
@sx_left:
    sta gtmp0
    lda #128
    sec
    sbc gtmp0
@store_sx:
    sta proj_sx_tmp

    ; Compute 16-bit ground base_sy = 114 + 192 / proj_depth_half
    lda #192
    ldx #8
    sta gtmp0
    lda #0
@sy_div:
    asl gtmp0
    rol a
    cmp proj_depth_half
    bcc :+
    sbc proj_depth_half
    inc gtmp0
:   dex
    bne @sy_div
    lda gtmp0
    clc
    adc #114
    sta proj_base_sy
    lda #0
    adc #0
    sta proj_sy_hi_tmp

    ; Apply 3D vertical elevation offset in 16-bit: dy_px = (abs_dz_q2 * 160) / proj_depth_q2
    lda rel_dz_hi
    sta dz_sign
    bpl :+
    lda #0
    sec
    sbc rel_dz_lo
    sta rel_dz_lo
    lda #0
    sbc rel_dz_hi
    sta rel_dz_hi
:   lda rel_dz_hi
    cmp #16
    bcc @dz_shift
    lda #63
    jmp @got_dz_q2
@dz_shift:
    asl rel_dz_lo
    rol a
    asl rel_dz_lo
    rol a
    cmp #64
    bcc @got_dz_q2
    lda #63
@got_dz_q2:
    beq @apply_pdown
    ldy proj_depth_q2
    jsr div_u8_x160_by_u8
    bcs @fail_end
    sta gtmp0
    bit dz_sign
    bmi @dz_lower
    lda proj_base_sy
    sec
    sbc gtmp0
    sta proj_base_sy
    bcs @apply_pdown
    dec proj_sy_hi_tmp
    jmp @apply_pdown
@dz_lower:
    lda proj_base_sy
    clc
    adc gtmp0
    sta proj_base_sy
    bcc @apply_pdown
    inc proj_sy_hi_tmp
@apply_pdown:
    lda proj_base_sy
    sec
    sbc proj_pdown_tmp
    tay
    lda proj_sy_hi_tmp
    sbc #0
    bne @fail_end
    tya
    cmp #40
    bcc @fail_end
    cmp #221
    bcs @fail_end
    sta proj_sy_tmp
    sec
    rts
@fail_end:
    clc
    rts
.endproc

; Render visible weapon pickups & objective flags closer than active bot (or all if bot hidden)
.proc pickups_draw_near
    lda #0
    sta pk_pass_mode
    jmp pickups_draw_common
.endproc

; Render visible weapon pickups & objective flags farther than or equal to active bot
.proc pickups_draw_far
    lda bot_vis
    bne :+
    rts
:   lda #1
    sta pk_pass_mode
    jmp pickups_draw_common
.endproc

.proc pickups_draw_common
    lda #0
    sta pk_cur_idx
@pk_lp:
    lda oam_idx
    cmp #248
    bcc :+
    jmp @done_pk
:   ldy pk_cur_idx
    lda pk_pass_mode
    beq :+
    jmp @pk_use_cache
:   lda #0
    sta pk_c_vis,y
    lda #($80 | BANK_META0)
    sta MMC5_PRG_8000
    cpy #12
    bcs @chk_pk_drop
    lda pickup_obj_node,y
    cpy #8
    beq @chk_pk_slot8
    cpy #9
    beq @chk_pk_slot9
    jmp @pk_node_ok
@chk_pk_drop:
    tya
    sec
    sbc #12
    tax
    lda drop_timer,x
    bne :+
    jmp @pk_next
:   lda drop_node,x
    jmp @pk_node_ok
@chk_pk_slot8:
    ldx game_mode
    cpx #MODE_CTF
    beq @pk8_ctf
    cpx #MODE_ODDBALL
    beq @pk8_ball
    jmp @pk_node_ok
@pk8_ctf:
    ldx ctf_bot_carrier
    beq @pk_node_ok
    cpx #$FF
    bne @pk8_not_drop
    lda ctf_red_node
    jmp @pk_node_ok
@pk8_not_drop:
    jmp @pk_next
@pk8_ball:
    ldx ball_carrier
    beq :+
    jmp @pk_next
:   lda ball_node
    jmp @pk_node_ok
@chk_pk_slot9:
    ldx game_mode
    cpx #MODE_ODDBALL
    bne :+
    jmp @pk_next
:   cpx #MODE_CTF
    bne @pk_node_ok
    ldx ctf_flag_carrier
    cpx #1
    bne :+
    jmp @pk_next
:   cpx #2
    bne @pk_node_ok
    lda ctf_flag_node
@pk_node_ok:
    cmp cur_node
    bne :+
    jmp @pk_next
:   sta pk_node_tmp
    lda game_mode
    cmp #MODE_CTF
    bne @pk_do_los
    ldy pk_cur_idx
    cpy #8
    beq @pk_skip_los
    cpy #9
    beq @pk_skip_los
@pk_do_los:
    lda pk_node_tmp
    jsr check_los_node_a
    bne :+
    jmp @pk_next
:
@pk_skip_los:
    lda #0
    sta proj_t
    lda pk_node_tmp
    jsr project_world_pos
    bcs :+
    jmp @pk_next
:   ldy pk_cur_idx
    lda #1
    sta pk_c_vis,y
    lda proj_sx_tmp
    sta pk_c_sx,y
    lda proj_sy_tmp
    sta pk_c_sy,y
    lda proj_depth_q2
    sta pk_c_dq2,y
    jmp @pk_have_proj
@pk_use_cache:
    lda pk_c_vis,y
    bne :+
    jmp @pk_next
:   lda pk_c_sx,y
    sta proj_sx_tmp
    lda pk_c_sy,y
    sta proj_sy_tmp
    lda pk_c_dq2,y
    sta proj_depth_q2
@pk_have_proj:

    ; Split draw pass relative to active bot depth when active bot is visible
    lda bot_vis
    beq @pass_ok
    ldx active_bot_idx
    lda bots_depth_q2,x
    sta tmp0
    lda pk_pass_mode
    bne @chk_far
    lda proj_depth_q2
    cmp tmp0
    bcc @pass_ok
    jmp @pk_next
@chk_far:
    lda proj_depth_q2
    cmp tmp0
    bcs @pass_ok
    jmp @pk_next

@pass_ok:
    ; Set pickup floor bias ent_depth_eff = max(1, proj_depth_q2 - 4)
    lda proj_depth_q2
    sec
    sbc #4
    bcs :+
    lda #1
:   bne :+
    lda #1
:   sta ent_depth_eff

    ldy pk_cur_idx
    cpy #12
    bcs @pk_type_drop
    lda pickup_obj_type,y
    cpy #8
    bne :+
    ldx game_mode
    cpx #MODE_ODDBALL
    bne :+
    lda #7                  ; Oddball Skull pickup type
:   jmp @pk_type_ok
@pk_type_drop:
    tya
    sec
    sbc #12
    tax
    lda drop_type,x
@pk_type_ok:
    tax
    cpx #5
    beq @draw_tall_flag
    cpx #6
    beq @draw_tall_flag
    lda pk_pal_tbl,x
    sta pk_pal_tmp
    lda pk_tile_r_tbl,x
    sta pk_tile_r_tmp
    lda pk_tile_l_tbl,x
    sta gtmp0

    ; Test pickup center (sx, sy-10) so occluded pickups never leave half-clipped slivers
    ldx proj_sx_tmp
    lda proj_sy_tmp
    sec
    sbc #10
    tay
    lda gtmp0
    jsr check_spr_depth_xy
    bcs :+
    jmp @pk_next
:
    lda proj_sy_tmp
    sec
    sbc #18
    tay                     ; Y = pk_sy - 18 (>= 22)
    lda gtmp0
    ldx proj_sx_tmp
    cpx #8
    bcc @try_right
    dex
    dex
    dex
    dex
    dex
    dex
    dex
    dex                     ; X = proj_sx_tmp - 8
    jsr check_spr_depth_xy
    bcc @try_right
    pha
    lda pk_pal_tmp
    sta tmp0
    pla
    jsr oam_push_guarded

@try_right:
    lda pk_tile_r_tmp
    bne :+
    jmp @pk_next
:   ldx proj_sx_tmp
    lda proj_sy_tmp
    sec
    sbc #18
    tay
    lda pk_tile_r_tmp
    jsr check_spr_depth_xy
    bcs :+
    jmp @pk_next
:   pha
    lda pk_pal_tmp
    sta tmp0
    pla
    jsr oam_push_guarded
    jmp @pk_next

@draw_tall_flag:
    lda pk_pal_tbl,x
    sta pk_pal_tmp
    lda proj_sy_tmp
    sec
    sbc #32
    bcs :+
    lda #16
:   cmp #16
    bcs :+
    lda #16
:   sta tmp3                ; Y_top
    tay
    lda proj_sx_tmp
    sec
    sbc #8
    bcs :+
    lda #0
:   tax
    lda #SPR_TILE_PK_FLAG_L
    jsr check_spr_depth_xy
    bcc @flag_top_r
    pha
    lda pk_pal_tmp
    sta tmp0
    pla
    jsr oam_push_guarded
@flag_top_r:
    ldy tmp3
    ldx proj_sx_tmp
    lda #SPR_TILE_PK_FLAG_R
    jsr check_spr_depth_xy
    bcc @flag_pole_bot
    pha
    lda pk_pal_tmp
    sta tmp0
    pla
    jsr oam_push_guarded
@flag_pole_bot:
    lda proj_sy_tmp
    sec
    sbc #16
    bcs :+
    lda #16
:   cmp #16
    bcs :+
    lda #16
:   tay
    lda proj_sx_tmp
    sec
    sbc #8
    bcs :+
    lda #0
:   tax
    lda #SPR_TILE_PK_FLAG_POLE
    jsr check_spr_depth_xy
    bcc @pk_next
    pha
    lda pk_pal_tmp
    sta tmp0
    pla
    jsr oam_push_guarded

@pk_next:
    inc pk_cur_idx
    lda pk_cur_idx
    cmp #PICKUP_OBJ_COUNT
    beq @done_pk
    jmp @pk_lp
@done_pk:
    lda #($80 | BANK_META0)
    sta MMC5_PRG_8000
    rts
.endproc

.segment "RODATA"
bot_init_node_tbl:  .byte 16, 22, 26
bot_init_dir_tbl:   .byte 2, 2, 3
bot_init_fcd_tbl:   .byte 40, 55, 70
bot_init_ait_tbl:   .byte 18, 28, 38
bot_respawn_e_tbl:  .byte 19, 22, 20
bot_respawn_w_tbl:  .byte 5, 2, 7

sec_dx_tbl:         .byte 1, 0, 1, 0
sec_neg_dy_tbl:     .byte 32, 32, 16, 16
sec_tile_tbl:       .byte SPR_TILE_BOT2_TL, SPR_TILE_BOT2_TR, SPR_TILE_BOT2_BL, SPR_TILE_BOT2_BR

pk_tile_l_tbl:
    .byte SPR_TILE_PK_PLASMA_L, SPR_TILE_PK_PP_L, SPR_TILE_PK_NEEDLER_L, SPR_TILE_PK_SNIPER_L
    .byte SPR_TILE_PK_ROCKET_L, SPR_TILE_PK_FLAG_L, SPR_TILE_PK_FLAG_L, SPR_TILE_SKULL_L
    .byte SPR_TILE_GRENADE, SPR_TILE_PGREN
pk_tile_r_tbl:
    .byte SPR_TILE_PK_PLASMA_R, SPR_TILE_PK_PP_R, SPR_TILE_PK_NEEDLER_R, SPR_TILE_PK_SNIPER_R
    .byte SPR_TILE_PK_ROCKET_R, SPR_TILE_PK_FLAG_R, SPR_TILE_PK_FLAG_R, SPR_TILE_SKULL_R
    .byte $00, $00
pk_pal_tbl:
    .byte 2, 2, 0, 2, 2, 0, 2, 2, 1, 2
bit_mask_tbl:
    .byte $01, $02, $04, $08, $10, $20, $40, $80

; Q7 cosine & sine for 64 angles around circle (index 0..63 -> 0..354.375 deg)
cos64:
    .byte 127,126,125,122,118,113,106,99, 90,81,71,60,49,37,25,12
    .byte   0,$F4,$E7,$DB,$CF,$C4,$B9,$AF, $A6,$9D,$95,$8E,$88,$83,$81,$80
    .byte $81,$81,$83,$88,$8E,$95,$9D,$A6, $AF,$B9,$C4,$CF,$DB,$E7,$F4,0
    .byte  12,25,37,49,60,71,81,90, 99,106,113,118,122,125,126,127
sin64:
    .byte   0,12,25,37,49,60,71,81, 90,99,106,113,118,122,125,126
    .byte 127,126,125,122,118,113,106,99, 90,81,71,60,49,37,25,12
    .byte   0,$F4,$E7,$DB,$CF,$C4,$B9,$AF, $A6,$9D,$95,$8E,$88,$83,$81,$80
    .byte $81,$81,$83,$88,$8E,$95,$9D,$A6, $AF,$B9,$C4,$CF,$DB,$E7,$F4,$FF
