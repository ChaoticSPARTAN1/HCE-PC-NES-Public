; Gameplay state storage.
.include "game.inc"
.include "items.inc"

.segment "ZEROPAGE"
tick_count: .res 1

.segment "WBSS"
.macro ACT name
name: .res MAX_ACT
.endmacro
ACT a_xl
ACT a_xh
ACT a_yl
ACT a_yh
ACT a_ang
ACT a_angf
ACT a_team
ACT a_flags
ACT a_hp
ACT a_sh
ACT a_shdelay
ACT a_w0
ACT a_w1
ACT a_mag0
ACT a_mag1
ACT a_res0
ACT a_res1
ACT a_frag
ACT a_plas
ACT a_gsel
ACT a_cool
ACT a_reload
ACT a_resp
ACT a_kills
ACT a_deaths
ACT a_ai
ACT a_tgt
ACT a_tmr
ACT a_walk
ACT a_pow
ACT a_carry
ACT a_last
ACT a_charge
ACT a_score
ACT a_flash
ACT a_hurt
ACT a_wpose
ACT a_tarm             ; teleporters armed (0 right after a teleport, see teleport_check)
ACT a_inp
ACT a_turn
ACT a_strafe
ACT a_needles
ACT a_btimer
ACT a_stimer
ACT a_multi
ACT a_mkc
ACT a_spree
ACT a_zoom
ACT a_shbleed
.export a_inp, a_turn, a_strafe, a_needles, a_btimer, a_stimer, a_multi, a_mkc, a_spree, a_zoom, a_shbleed

.segment "WBSS2"
it_x:    .res MAX_ITEMS
it_y:    .res MAX_ITEMS
it_id:   .res MAX_ITEMS
it_resp: .res MAX_ITEMS
it_tmr:  .res MAX_ITEMS
; Item slots 0..item_n-1 are map spawns (it_tmr = seconds until respawn, 0 =
; present); the last ITEM_DROPS slots hold dropped weapons (it_resp = seconds
; left, it_drop = rounds); it_id = $FF marks an empty slot.
it_drop: .res ITEM_DROPS
pickup_hint: .res 2       ; per human: item id under them that needs Select held to swap, $FF none
sp_x:    .res MAX_SPAWN
sp_y:    .res MAX_SPAWN
sp_ang:  .res MAX_SPAWN
sp_team: .res MAX_SPAWN

.segment "BSS"
p_xl:    .res MAX_PROJ
p_xh:    .res MAX_PROJ
p_yl:    .res MAX_PROJ
p_yh:    .res MAX_PROJ
p_vx:    .res MAX_PROJ
p_vy:    .res MAX_PROJ
p_type:  .res MAX_PROJ    ; $FF = free
p_owner: .res MAX_PROJ
p_life:  .res MAX_PROJ
p_tgt:   .res MAX_PROJ    ; stuck/homing target actor, $FF none
p_ang:   .res MAX_PROJ
.export p_ang

.segment "BSS2"
item_n:     .res 1
spawn_n:    .res 1
gm_type:    .res 1
gm_teams:   .res 1
gm_limit:   .res 1
gm_time:    .res 2        ; seconds remaining (0 = no limit)
gm_sec:     .res 1        ; tick counter for seconds
team_score: .res 2
gm_over:    .res 1
gm_winner:  .res 1
num_actors: .res 1
map_scale_k: .res 1
map_speed:  .res 1
map_rad:    .res 1
map_cpu16:  .res 1
kill_msg:   .res 2        ; killer, victim (for the HUD feed)
kill_msg_tmr: .res 1
announce:   .res 1        ; pending announcer DMC id, $FF none
