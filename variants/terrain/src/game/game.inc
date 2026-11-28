; HaloCE-NES gameplay data layout (shared by logic, bots, OAM, HUD).
.ifndef GAME_INC
GAME_INC = 1

MAX_ACT   = 8          ; actors 0-1 humans, 2-7 bots
MAX_PROJ  = 12
MAX_ITEMS = 48
MAX_SPAWN = 32

TICK_HZ   = 30

; actor flags (a_flags)
AF_ALIVE  = $80
AF_HUMAN  = $40
AF_FLASH  = $20        ; muzzle flash this frame
AF_MOVING = $10
AF_INGAME = $08        ; participant exists
AF_CAMO   = $04
AF_ZOOM   = $02
.ifdef TERRAIN_GAME
AF_TERRAIN_OK = $01    ; current body footprint has passed source collision
.endif

; weapon ids (contract)
W_AR = 0
W_PISTOL = 1
W_SNIPER = 2
W_ROCKET = 3
W_SHOTGUN = 4
W_PPISTOL = 5
W_PRIFLE = 6
W_NEEDLER = 7
W_FLAME = 8
W_FUELROD = 9
W_NONE = $FF
ITEM_FRAG = 10
ITEM_PLASMA = 11
ITEM_OVERSHIELD = 12
ITEM_CAMO = 13
ITEM_HEALTH = 14
ITEM_BALL = 15
ITEM_FLAG = 16

; projectile types (match sprites.inc PROJ_*)
P_ROCKET = 0
P_PBOLT = 1
P_NEEDLE = 2
P_FRAG = 3
P_PGREN = 4
P_FUELROD = 5
P_FLAME = 6
P_EXPLODE = 7          ; explosion animation (not a moving projectile)
P_CHARGED = 8          ; overcharged plasma pistol bolt (tracks, drains shields)
WPOSE_VENT = $02       ; low pose bit: cooling after an overheat / charged shot

SHIELD_MAX = 75
HEALTH_MAX = 75

; game types
GT_SLAYER = 0
GT_CTF = 1
GT_ODDBALL = 2
GT_KOTH = 3
GT_RACE = 4

.globalzp tick_count
.global a_xl, a_xh, a_yl, a_yh, a_ang, a_angf, a_team, a_flags, a_hp, a_sh, a_shdelay
.global a_w0, a_w1, a_mag0, a_mag1, a_res0, a_res1, a_frag, a_plas, a_gsel
.global a_cool, a_reload, a_resp, a_kills, a_deaths, a_ai, a_tgt, a_tmr, a_walk
.global a_pow, a_carry, a_last, a_charge, a_score, a_flash, a_hurt, a_wpose, a_tarm
.global p_xl, p_xh, p_yl, p_yh, p_vx, p_vy, p_type, p_owner, p_life, p_tgt
.global it_x, it_y, it_id, it_resp, it_tmr, item_n
.global sp_x, sp_y, sp_ang, sp_team, spawn_n
.global gm_type, gm_teams, gm_limit, gm_time, gm_sec, team_score, gm_over, gm_winner, num_actors
.global map_scale_k, map_speed, map_rad, map_cpu16
.global kill_msg, kill_msg_tmr, announce

.endif

.global fp_fire_pending
