; Shared Battle Creek Slayer (1P vs 3 Bots) Game Definitions, ZP/RAM Globals, and Module Exports
; Included alongside mmc5.inc by all game modules.

; Game States & Modes
STATE_TITLE     = 0
STATE_PLAYING   = 1
STATE_GAMEOVER  = 2
STATE_CALIB     = 3

MODE_SLAYER     = 0
MODE_CTF        = 1
MODE_ODDBALL    = 2
MENU_PRESS_START = 0
MENU_MAIN        = 1
MENU_MP_TYPE     = 2
MENU_MAP_SELECT  = 3
MENU_GAMETYPE    = 4
MENU_SETTINGS    = 5
MENU_GAMEOVER    = 6

; 7 Battle Creek Weapons
WPN_AR            = 0
WPN_PISTOL        = 1
WPN_PLASMA        = 2
WPN_PLASMA_PISTOL = 3
WPN_NEEDLER       = 4
WPN_SNIPER        = 5
WPN_ROCKET        = 6
WPN_COUNT         = 7
WPN_FLAG          = 7
WPN_BALL          = 8
WPN_PAL_COUNT     = 9
PID_FLAG_IDLE     = 235
PID_FLAG_MELEE0   = 236
PID_FLAG_MELEE1   = 237
PID_BALL_IDLE     = 238
PID_BALL_MELEE0   = 239
PID_BALL_MELEE1   = 240

MAX_SHIELD      = 40
MAX_OVERSHIELD  = 80
MAX_HP          = 32
WIN_SCORE       = 5
CTF_WIN_SCORE   = 3
BALL_WIN_SCORE  = 9

; 9x5 / 5x3 Zapper Aiming Hysteresis
AIM_STICK       = 5

; Red Spartan Bot AI states
BOT_PATROL      = 0
BOT_ENGAGE      = 1
BOT_STRAFE      = 2
BOT_DEAD        = 3

; Bot Pose indices (0=idle, 1=walk0, 2=walk1, 3=fire, 4=melee, 5=grenade, 6=jump, 7=death)
BPOSE_IDLE      = 0
BPOSE_WALK0     = 1
BPOSE_WALK1     = 2
BPOSE_FIRE      = 3
BPOSE_MELEE     = 4
BPOSE_GRENADE   = 5
BPOSE_JUMP      = 6
BPOSE_DEATH     = 7

; Common Fixed Sprite Bank ($5121 = 128) + Open CE VFX Bank ($5127 = 129)
; Must match build/data/sprites_fixed_ids.inc
SPR_BANK_COMMON   = 128
SPR_BANK_VFX      = 129
SPR_TILE_RET_AR_L = $00
SPR_TILE_RET_AR_R = $02
SPR_TILE_RET_P_L  = $04
SPR_TILE_RET_P_R  = $06
SPR_TILE_RET_SR_L = $08
SPR_TILE_RET_SR_R = $0A
SPR_TILE_RET_RL_L = $0C
SPR_TILE_RET_RL_R = $0E
SPR_TILE_PBOLT    = $10
SPR_TILE_PPBOLT   = $12
SPR_TILE_NEEDLE   = $14
SPR_TILE_ROCKET   = $16
SPR_TILE_GRENADE  = $18
SPR_TILE_SPARK    = $1A
SPR_TILE_SHIELD   = $1C
SPR_TILE_SH_HALF  = $1E
SPR_TILE_PGREN    = $42
SPR_TILE_DMG_EDGE = $44
SPR_TILE_DASH        = $46
SPR_TILE_GREN_HUD    = $48
SPR_TILE_PK_PLASMA_L = $4A
SPR_TILE_PK_PLASMA_R = $4C
SPR_TILE_PK_PP_L     = $4E
SPR_TILE_PK_PP_R     = $50
SPR_TILE_PK_NEEDLER_L = $52
SPR_TILE_PK_NEEDLER_R = $54
SPR_TILE_PK_SNIPER_L = $56
SPR_TILE_PK_SNIPER_R = $58
SPR_TILE_PK_ROCKET_L = $5A
SPR_TILE_PK_ROCKET_R = $5C
SPR_TILE_PK_FLAG_L   = $5E
SPR_TILE_PK_FLAG_R   = $60
SPR_TILE_BOT2_S0     = $62
SPR_TILE_BOT2_S1_L   = $64
SPR_TILE_BOT2_S1_R   = $66
SPR_TILE_BOT2_TL     = $68
SPR_TILE_BOT2_TR     = $6A
SPR_TILE_BOT2_BL     = $6C
SPR_TILE_BOT2_BR     = $6E
SPR_TILE_SCOPE_L     = $70
SPR_TILE_SCOPE_R     = $72
SPR_TILE_SCOPE_T     = $74
SPR_TILE_PK_FLAG_POLE = $76
SPR_TILE_ZOOM_2X     = $78
SPR_TILE_ZOOM_10X    = $7A
SPR_TILE_SKULL_L     = $7C
SPR_TILE_SKULL_R     = $7E

VFX_TILE_FL_AR0   = $81
VFX_TILE_FL_AR1   = $9F
VFX_TILE_FL_RKT0  = $A5
VFX_TILE_FL_UNSC  = $C3
VFX_TILE_FL_COV0  = $D3
VFX_TILE_FL_COV1  = $EB
VFX_TILE_TR_CORE  = $F1
VFX_TILE_TR_MID   = $F3
VFX_TILE_TR_FAINT = $F5
VFX_TILE_TR_EXH   = $F7
VFX_TILE_PP_VENT  = $F9
SPR_BANK_VFX2     = 130
VFX2_TILE_EXP0    = $81
VFX2_TILE_EXP1    = $99
VFX2_TILE_EXP2    = $B7
VFX2_TILE_PP_BIG  = $D5
VFX2_TILE_PP_ORB  = $E5

; Shared Audio SFX IDs (mirrors build/data/audio_tables.inc)
SFX_AR_FIRE       = 0
SFX_PISTOL_FIRE   = 1
SFX_AR_RELOAD     = 2
SFX_PISTOL_RELOAD = 3
SFX_SHIELD_HIT    = 4
SFX_SHIELD_POP    = 5
SFX_SHIELD_RECHG  = 6
SFX_FLESH_HIT     = 7
SFX_ENEMY_SHIELD  = 8
SFX_RESPAWN       = 9
SFX_DEATH_GRUNT   = 10
SFX_SLAYER        = 11
SFX_GAME_OVER     = 12
SFX_HALO_CHORD    = 13
SFX_PLASMA_FIRE   = 14
SFX_NEEDLER_FIRE  = 15
SFX_SNIPER_FIRE   = 16
SFX_ROCKET_FIRE   = 17
SFX_MELEE         = 18
SFX_GREN_THROW    = 19
SFX_FRAG_BLAST      = 20
SFX_SUPERCOMBINE    = 21
SFX_UI_CURSOR       = 22
SFX_UI_FORWARD      = 23
SFX_UI_BACK         = 24
SFX_SNIPER_RELOAD   = 25
SFX_ROCKET_RELOAD   = 26
SFX_NEEDLER_RELOAD  = 27
SFX_PLASMA_OVERHEAT = 28
SFX_ROCKET_BLAST    = 29
SFX_SHIELD_WARN     = 30
SFX_PICKUP          = 31
SFX_HALO_CHOIR2     = 32
SFX_HALO_CHOIR3     = 33
SFX_PP_FIRE         = 34
SFX_PP_OVERHEAT     = 35
SFX_PLASMA_BLAST    = 36
SFX_PLASMA_STICK    = 37

; ZP Exports (hot per-frame variables)
.globalzp game_state, game_mode, nav_dirty, cur_node, cur_dir, cur_frame_lo, cur_frame_hi
.globalzp nav_mode, nav_step, nav_target, nav_param
.globalzp bot_node, bot_dir, bot_pose, bot_angle, bot_lod, bot_sx, bot_sy, bot_vis
.globalzp wpn_id, wpn_gx, wpn_gy, wpn_pose_id, wpn_fire_timer, wpn_reload_timer, sniper_zoom
.globalzp wpn_melee_timer, wpn_gren_timer, wpn_jump_timer, wpn_fire_anim_timer
.globalzp aim_x, aim_y, muzzle_x, muzzle_y, flash_timer, hit_flash_bot, hit_flash_pl
.globalzp player_shield, player_hp, bot_shield, bot_hp, score_p, score_e
.globalzp target_locked, sp_cnt, sp_idx, gtmp0, gtmp1, wpn_tmp_c, wpn_run_cnt
.globalzp menu_screen, menu_cursor, menu_ring_idx, menu_dirty, menu_ring_pending, menu_ring_shown

; RAM_BSS Exports
.global wpn_mag, wpn_burst_rem, pp_charge, pp_overheat, match_timer, end_timer, vfx_bank_busy
.global menu_deny_timer, player_respawn
.global cal_phase, cal_pt_idx, cal_shots_sess, cal_hits_sess, cal_tx, cal_ty, cal_need_stamp
.global opt_flash_state, opt_bot_idx, opt_hit_bot, opt_dark_ok, opt_burst_lock, opt_watchdog, opt_pending_fire
.global player_sh_delay, bot_sh_delay, bot_rech_wipe, bot_needles
.global bot_ai_state, bot_ai_timer, bot_anim_timer, bot_fire_cd, bot_respawn_timer, dmg_dir_timer
.global tracer_timer, tracer_x, tracer_y, tracer_x0, tracer_y0, tracer_x1, tracer_y1, tracer_kind
.global spark_timer, spark_x, spark_y, spark_pal
.global proj_active, proj_type, proj_x, proj_y, proj_tx, proj_ty, proj_timer
.global gren_active, gren_x, gren_y, gren_tx, gren_ty, gren_timer
.global gren_type, gren_stuck, gren_frag_cnt, gren_plasma_cnt, dmg_dir_side, drop_node, drop_type, drop_timer
.global blast_timer, blast_x, blast_y, blast_pal, blast_depth_q2
.global ctf_flag_carrier, ctf_flag_node, ctf_bot_carrier, ctf_red_node, ctf_banner_timer, ctf_banner_type, ball_carrier, ball_node, ball_sec_timer
BOT_COUNT        = 3
PICKUP_OBJ_COUNT = 14
.global frame_depth_buf, frame_depth_top, frame_depth_bot
.global bots_node, bots_next_node, bots_move_t, bot_vis_spr_cnt, active_bot_idx, bots_depth_q2
.global bots_ai_state, bots_vis, bots_pose, bots_sx, bots_sy, bots_lod, bots_top_ok, bots_hp, bots_shield, item_en_tbl
.global scr_base_tbl, scr_count_tbl, bot_acc_thresh
.global pickup_obj_node, pickup_obj_type
.global bot_load_slot_x, bot_sync_active_back, pickups_draw_near, pickups_draw_far
.global check_spr_depth_xy, ent_depth_eff, sp_depth_q2
.global wpn_bg_mask, wpn_bg_mask_pend, wpn_bg_mask_clear, wpn_bg_mask_mark_run, wpn_bg_mask_commit

; Subroutine Exports
.global apu_play_sfx, apu_play_gun_noise, apu_play_hit_tick, apu_play_air_lift, apu_play_pickup
.global world_load_frame_dir, world_nav_reset, world_nav_tick
.global weapon_init, weapon_update, weapon_draw, weapon_select_pickup, weapon_sync_palettes, wpn_max_mag_tbl
.global weapon_get_disp_id, weapon_select_carrier_pose, weapon_commit_opt_shot
.global menu_init, menu_tick, menu_stamp_bg, menu_load_palettes
.global bot_init, bot_update, bot_draw
.global combat_init, combat_fire_player, combat_fire_pp_overcharge, combat_melee_player, combat_throw_grenade, combat_bot_shoot_player, combat_tick, objective_tick
.global spawn_bot_drop, check_world_drops, tick_drops_and_sticky
.global hud_draw, draw_world_fx, hud_draw_dmg_edge
.global pp_charge_tick, weapon_draw_pp_fx, weapon_draw_flash
.global world_apply_frame_pal, pending_pal_set, applied_pal_set
.global load_battle_creek_palettes, start_slayer_match, start_calib_mode, return_to_settings_menu
.global cal_wram_init, cal_log_shot, cal_record_trig_pulse_impl
.global calib_enter, calib_tick, calib_draw_hud
.global zap_should_opt_flash, opt_draw_bot_whitebox, opt_find_next_bot
.global zap_aim_aid, opt_last_res, draw_aim_beacon
.global cal_crt_thresh, game_paused, return_to_main_menu, go_res_str, go_score_str
.global row_sled_page, row_sled_off, row_sled_rem, row_nt_lo, row_nt_hi, times5_tbl

; External Data Bank Symbols (world_meta0, world_meta1, sprites_meta_bank2..17)
.global world_bg_palette, world_bg_pal_a, world_bg_pal_b, world_bg_pal_sets_a, world_bg_pal_sets_b, frame_pal_set
.global node_pos_x_lo, node_pos_x_hi, node_pos_y_lo, node_pos_y_hi, node_pos_z_lo, node_pos_z_hi
.global static_frame_lo, static_frame_hi, walk_target_tbl, walk_is_lift, node_pickup_wpn, node_is_airlift
.global walk_f0_lo, walk_f0_hi, walk_f1_lo, walk_f1_hi, walk_f2_lo, walk_f2_hi, walk_f3_lo, walk_f3_hi
.global turn_cw_f0_lo, turn_cw_f0_hi, turn_cw_f1_lo, turn_cw_f1_hi, turn_cw_f2_lo, turn_cw_f2_hi
.global turn_ccw_f0_lo, turn_ccw_f0_hi, turn_ccw_f1_lo, turn_ccw_f1_hi, turn_ccw_f2_lo, turn_ccw_f2_hi
.global los_matrix, frame_cam_yaw
.global frame_cam_x_lo, frame_cam_x_hi, frame_cam_y_lo, frame_cam_y_hi, frame_cam_z_lo, frame_cam_z_hi, frame_cam_pdown

.global hud_digit_tiles, wpn_badge_tiles, wpn_ret_l_tiles, wpn_ret_r_tiles
.global wpn_base_pid, wpn_grid_mode, wpn_action_base
.global spartan_sp0_pal_a, spartan_sp0_pal_b, hud_sp2_pal_a, hud_sp2_pal_b
.global wpn_sp1_pal_a, wpn_sp1_pal_b, wpn_sp3_pal_a, wpn_sp3_pal_b, wpn_fl_pal_a, wpn_fl_pal_b
.global wpn_chr_bank_lo, wpn_chr_bank_hi, wpn_muzzle_x, wpn_muzzle_y
.global wpn_oam_bank, wpn_oam_ptr_lo, wpn_oam_ptr_hi
.global wpn_bg_bank, wpn_bg_ptr_lo, wpn_bg_ptr_hi
.global spartan_chr_bank_lo_p0, spartan_chr_bank_lo_p1, spartan_chr_bank_hi_p0, spartan_chr_bank_hi_p1
.global spartan_fres_bank_lo_p0, spartan_fres_bank_lo_p1, spartan_fres_bank_hi_p0, spartan_fres_bank_hi_p1
.global spartan_meta_bank_p0, spartan_meta_bank_p1, spartan_meta_ptr_lo_p0, spartan_meta_ptr_lo_p1, spartan_meta_ptr_hi_p0, spartan_meta_ptr_hi_p1
.global spartan_lod_half_w, spartan_lod_h
.global menu_bg_pal_a, menu_bg_pal_b, menu_spr_pal_a, menu_spr_pal_b, menu_logo_tids, menu_nlg_tids, menu_ascii_tids
