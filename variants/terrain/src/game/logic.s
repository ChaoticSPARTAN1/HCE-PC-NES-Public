; HaloCE-NES gameplay tick (BANK01): controls, movement, weapons, melee,
; grenades, pickups, shields, respawn, teleporters. 30 ticks per second.
.include "../core/defs.inc"
.include "../core/engine.inc"
.include "game.inc"
.include "items.inc"
.include "ids.inc"
.include "weapon_stats.inc"
.include "zapper.inc"

.import mul8, rotate_rel, atan2, dist16, gcos8, gsin8
.importzp r_dx, r_dy, r_ang, r_depth, r_lat
.import solid_at, trace_dir, actor_rel, move_actor, rand8
.importzp t_x, t_y, mv_dx, mv_dy, t_half
.import damage, kill_actor, spawn_proj, cell_value, proj_set_vel
.importzp dmg_amt, dmg_src, dmg_flags
.import sfx_play, dmc_play
.import a_inp, a_turn, a_strafe, a_needles, a_btimer, a_stimer, a_multi, a_mkc, a_spree, a_zoom, a_shbleed
.export zoom_shift
.import map_wallf, map_speed_tab, map_rad_tab, map_cpu16_tab
.import tele_x, tele_y, b_tdist, snes_pad, rumble_kick
.importzp map_id
.ifdef TERRAIN_GAME
.import terrain_actor_spawn,terrain_actor_teleport
.import los_actors
.endif
.import mode_init, mode_tick
.import cfg_shields, cfg_weapons, cfg_infgren, cfg_invisible, cfg_health, cfg_lives
.import cfg_controls, cfg_p2_controls, cfg_sens, cfg_p2_sens
.export hp_max
.export game_init, game_tick, give_loadout
.export wp_mag, wp_resmax, wp_energy
.export weapon_auto
.ifdef TERRAIN_GAME
.export weapon_auto_p1
.endif
.exportzp tick_pad, tick_edge, init_humans, init_bots, init_skill

INP_FIRE   = $80
INP_MELEE  = $40
INP_GREN   = $20
INP_SWITCH = $10
INP_RELOAD = $08
INP_PICKUP = $04
INP_FWD    = $02
INP_BACK   = $01

DF_PLASMA = $80
DF_DRAIN  = $40
DF_ASSASS = $20

.segment "BSS2"
hp_max:      .res 1
ret_red:     .res 2    ; per human: an enemy in the reticle within auto-aim range
body_gun:    .res MAX_ACT ; per actor: drop slot of the gun lying with its body ($FF none)
fire_tint:   .res 2    ; per human: frames of orange screen after a flame hit
.export ret_red, body_gun, fire_tint

.segment "WBSS"
; A corpse shares its drop slot's cell coordinates. Packed owner: actor 0..7,
; x quarter-cell in bits3..4, y quarter-cell in bits5..6 (bin centres32/96/160/224).
; Gun pickup leaves this record and position intact until expiry or slot reuse.
corpse_owner: .res ITEM_DROPS
corpse_age:   .res ITEM_DROPS
.ifdef TERRAIN_GAME
.segment "WBSS"       ; native queued CHR occupies the classic save-page gap
.else
.segment "WBSS4"
.endif
; A human shot must survive until a first-person firing picture is composed.
fp_fire_pending: .res 2    ; equipped weapon id + 1; zero means no pending shot
.export fp_fire_pending
.ifndef TERRAIN_GAME
.assert fp_fire_pending >= $7FB8 .and fp_fire_pending+1 < $7FC0, lderror, "pending flash overlaps saved settings"
.endif
.ifdef TERRAIN_GAME
.import a_floor
.export corpse_floor
corpse_floor: .res ITEM_DROPS
.endif

.segment "WBSS3"
; "ALL WEAPONS" (game option, default on): each human carries every weapon the
; map spawns; Select cycles them, weapon spawns top up ammo. aw_tot holds the
; rounds (magazine + reserve, or battery %) of each weapon not in hand.
aw_on:       .res 1
aw_tot:      .res 20   ; [human * 10 + weapon]
aw_step:     .res 1    ; 1 next weapon, 9 previous
aw_all:      .res 1    ; radial ALL GUNS (testing): every weapon, not just the map's
; Radial quick menu (hold SELECT, point with the D-pad, release to run):
rad_on:      .res 2    ; per human: ring open
rad_dir:     .res 2    ; pointed wedge + 1 (0 none); N, NE, E, SE, S, SW, W, NW
rad_pk:      .res 2    ; pick-up request ticks (do_pickups visits one actor a tick)
rad_pause:   .res 1    ; the PAUSE wedge asks the main loop to pause
tick_ext:    .res 2    ; SNES pads: A X L R held this tick (bits 7-4)
tick_xedge:  .res 2    ; ... newly pressed
snx_act:     .res 1    ; SNES extra buttons' actions this tick
sx_tim:      .res 2    ; SNES X hold ticks
.export tick_ext, tick_xedge
.export aw_on, rad_on, rad_dir, rad_pause

.segment "ZEROPAGE"
tick_pad:    .res 2    ; pads held this tick (humans)
tick_edge:   .res 2    ; new presses this tick
init_humans: .res 1
init_bots:   .res 1
init_skill:  .res 1
cur:         .res 1    ; actor being updated
best:        .res 1
bestd:       .res 1
tol:         .res 1
fj:          .res 1

.segment "BANK01"

; ---------------------------------------------------------------------------
; Weapon table (contract ids 0-9). Ticks are 1/30 s.
;                    AR  PST SNP RKT SHG PPS PRF NDL FLM FRG  (src/gen/weapon_stats.inc: CE tag values)
wp_mag:     .byte WS_MAG
wp_resmax:  .byte WS_RESMAX
wp_delay:   .byte WS_DELAY
.export wp_auto
wp_auto:    .byte WS_AUTO
wp_kind:    .byte     0,  0,  0,  1,  2,  1,  1,  1,  1,  1   ; 0 hitscan 1 proj 2 pellets
wp_proj:    .byte     0,  0,  0,P_ROCKET,0,P_PBOLT,P_PBOLT,P_NEEDLE,P_FLAME,P_FUELROD
wp_dmg:     .byte WS_DMG
wp_cone:    .byte WS_CONE
wp_aimr:    .byte WS_AIMRANGE
wp_reload:  .byte WS_RELOAD
wp_energy:  .byte WS_ENERGY
wp_drain:   .byte WS_DRAIN
wp_spd:     .byte WS_SPD
wp_life:    .byte WS_LIFE
wp_heat:    .byte WS_HEAT
wp_cool16:  .byte WS_COOL16
wp_vent:    .byte WS_VENT
wp_melee:   .byte WS_MELEE
wp_melee_s: .byte WS_MELEE_STAND
wp_mcool:   .byte WS_MELEE_COOL
wp_head:    .byte WS_HEADSHOT
wp_pickres: .byte WS_PICKRES
wp_prio:    .byte     3,  4,  8,  9,  6,  2,  4,  5,  7,  9   ; bot preference
zoom_max:   .byte WS_ZOOM

.segment "RODATA"
zoom_shift: .byte 0, 1, 3                                       ; none, 2x, 8x

.segment "BANK01"

; ---------------------------------------------------------------------------
game_init:
        lda #0
        ldx #ITEM_DROPS-1
@bodies:sta corpse_age,x
        dex
        bpl @bodies
        lda #0               ; radial menu / SNES pad state starts closed
        ldx #1
@rz:    sta rad_on,x
        sta rad_dir,x
        sta rad_pk,x
        sta sx_tim,x
        sta tick_ext,x
        sta tick_xedge,x
        dex
        bpl @rz
        sta rad_pause
        sta snx_act
        sta aw_all           ; ALL GUNS lasts one match
        lda #$FF             ; no bodies yet
        ldx #MAX_ACT-1
:       sta body_gun,x
        dex
        bpl :-
        lda #1
        sta aw_step
        ldx map_id
        lda map_wallf,x
        sta map_scale_k
        lda map_speed_tab,x
        sta map_speed
        lda map_rad_tab,x
        sta map_rad
        lda map_cpu16_tab,x
        sta map_cpu16
        lda init_humans
        clc
        adc init_bots
        sta num_actors
        lda #HEALTH_MAX
        sta hp_max
        ldy #0
@hp:    lda hp_for,y
        cmp cfg_health
        bne @hn
        lda hp_for+1,y
        sta hp_max
@hn:    iny
        iny
        cpy #12
        bne @hp
        ldx #MAX_ACT-1
@a:     lda #0
        sta a_flags,x
        sta a_kills,x
        sta a_deaths,x
        sta a_score,x
        sta a_carry,x
        sta a_multi,x
        sta a_mkc,x
        sta a_spree,x
        sta a_btimer,x
        sta a_stimer,x
        sta a_inp,x
        sta a_turn,x
        sta a_strafe,x
        sta a_ai,x
        lda #1
        sta a_resp,x         ; spawn on the first tick
        lda #W_NONE          ; nothing to drop until the first spawn
        sta a_w0,x
        ; humans in slots 0..h-1, bots from slot 2 (2..2+bots-1)
        cpx init_humans
        bcc @hum
        cpx #2
        bcc @n
        txa
        sec
        sbc #2
        cmp init_bots
        bcs @n
        lda #AF_INGAME
        bne @bot
@hum:   lda #AF_INGAME|AF_HUMAN
@bot:   sta a_flags,x
        ; teams: FFA gets alternating colours; team games alternate too,
        ; humans may be overridden by the menu afterwards
        txa
        and #1
        sta a_team,x
@n:     dex
        bpl @a
        ldx #MAX_PROJ-1
        lda #$FF
@p:     sta p_type,x
        dex
        bpl @p
        ; items: map spawns present, unused and drop slots empty
        ldx #MAX_ITEMS-1
@i:     lda #0
        sta it_tmr,x
        cpx item_n
        bcc @ik
        lda #ITEM_EMPTY
        sta it_id,x
@ik:    dex
        bpl @i
        lda #$FF
        sta pickup_hint
        sta pickup_hint+1
        lda #0
        sta team_score
        sta team_score+1
        sta gm_over
        sta gm_sec
        sta kill_msg_tmr
        lda #$FF
        sta announce
        sta gm_winner
        jmp mode_init

; Default CE multiplayer loadout: assault rifle + pistol, 2 frags.
give_loadout:
        cpx #2
        bcs :+
        lda #0
        sta fp_fire_pending,x
:
        ; CE weapon set (Normal = assault rifle + pistol)
        ldy cfg_weapons
        cpy #10
        bcc @ws
        ldy #0
@ws:    lda set_w0,y
        sta a_w0,x
        lda set_w1,y
        sta a_w1,x
        ldy a_w0,x
        lda wp_startmag,y
        sta a_mag0,x
        lda wp_startres,y
        sta a_res0,x
        ldy a_w1,x
        lda wp_startmag,y
        sta a_mag1,x
        lda wp_startres,y
        sta a_res1,x
        ; CE: 4 frags with up to 4 players, 2 with 5-8
        lda num_actors
        cmp #5
        lda #FRAG_START
        bcc @fr
        lda #FRAG_START_5
@fr:    sta a_frag,x
        lda #PGREN_START
        sta a_plas,x
        lda #0
        sta a_gsel,x
.ifdef TERRAIN_GAME
        sta a_tmr,x          ; controller yaw initializes from this spawn pose
        sta a_angf,x
.endif
        sta a_stimer,x       ; Select / B timers start fresh after a respawn
        sta a_btimer,x
        sta a_cool,x
        sta a_reload,x
        sta a_charge,x
        sta a_needles,x
        sta a_pow,x
        sta a_wpose,x
        lda hp_max
        sta a_hp,x
        lda cfg_shields
        beq @nosh
        lda #SHIELD_MAX
@nosh:  sta a_sh,x
        lda cfg_invisible    ; "INVISIBLE PLAYERS"
        beq @vis
        lda a_flags,x
        ora #AF_CAMO
        sta a_flags,x
        lda #255
        sta a_pow,x
@vis:   jmp aw_fill

aw_nofill:
        rts
; All Weapons: fill a human's arsenal at spawn (X = actor).
aw_fill:
        cpx #2
        bcs aw_nofill
        lda #0               ; radial menu shut at spawn
        sta rad_on,x
        sta rad_dir,x
        sta rad_pk,x
        lda aw_all
        and aw_keep,x        ; respawn clears only this human's hidden high bits
        sta aw_all
        lda aw_on
        beq aw_nofill
        lda a_flags,x
        and #AF_HUMAN
        beq aw_nofill
        jsr aw_base          ; tmp4 = X * 10
        ldy #9
        lda #0
@z:     sty tmp5
        pha
        tya
        clc
        adc tmp4
        tay
        pla
        sta aw_tot,y
        ldy tmp5
        dey
        bpl @z
        lda aw_all           ; only bit0 is the explicit override
        and #1
        bne @all
        lda aw_on
        cmp #2
        bne @map
@all:   jsr aw_every
        jsr aw_debug_hand
        jmp @nw1
@map:   jsr aw_map_mark       ; full ROM list, NOT the 42 physical cache slots
        ldy #9
@i:     sty tmp5
        jsr aw_index
        lda aw_tot,y
        beq @ni
        ldy tmp5
        jsr aw_round
        jsr aw_index         ; explicitly preserves addition carry
        jsr aw_store
@ni:    ldy tmp5
        dey
        bpl @i
        ; the loadout's second weapon joins the arsenal with its exact rounds
        ldy a_w1,x
        cpy #10
        bcs @nw1
        lda a_mag1,x
        clc
        adc a_res1,x
        jsr aw_index
        jsr aw_store
@nw1:   lda #W_NONE
        sta a_w1,x
        ldy a_w0,x           ; the weapon in hand is not in the arsenal
        lda #0
        clc
        jsr aw_index
        jsr aw_store
@r:     rts

; ALL GUNS: grant/refill hidden guns, never decrease legitimate owned ammo.
; tmp4 = X*10; clobbers tmp2,5,6,7 only.
aw_every:
        lda a_w0,x
        sta tmp6
        ldy #9
@a:     cpy tmp6
        beq @n
        sty tmp5
        jsr aw_round
        jsr aw_index
        jsr aw_grant
        ldy tmp5
@n:     dey
        bpl @a
        rts

aw_base:
        txa
        asl a
        sta tmp4
        asl a
        asl a
        clc
        adc tmp4
        sta tmp4
        rts

.include "inventory_ammo.inc"

; All Weapons: Select cycles to the next weapon with rounds (X = human).
aw_cycle:
        jsr aw_base
        ldy a_w0,x
        cpy #10
        bcs @find
        lda a_mag0,x         ; the weapon in hand goes back with its rounds
        clc
        adc a_res0,x
        jsr aw_index
        jsr aw_store
@find:  lda a_w0,x
        sta tmp5
        lda #10
        sta tmp6
@n:     lda tmp5
        clc
        adc aw_step          ; +1 next, +9 = -1 mod 10 previous
        cmp #10
        bcc :+
        sbc #10
:       sta tmp5
        clc
        adc tmp4
        tay
        jsr aw_load
        bcs @got             ; exact256 is not empty
        bne @got
        dec tmp6
        bne @n
        rts
@got:   sta tmp7             ; C still describes the new total's ninth bit
        php
        lda tmp5
        cmp a_w0,x
        beq @same            ; only the one in hand has rounds
        lda #0
        clc
        jsr aw_store         ; high bit lives only in hidden storage
        lda tmp5
        sta a_w0,x
        tay
        plp
        bcs @full
        lda tmp7
        cmp wp_mag,y
        bcc :+
@full:  lda wp_mag,y
:       sta a_mag0,x
        lda tmp7
        sec
        sbc a_mag0,x         ; modulo256; reserve is representable by contract
        sta a_res0,x
        lda #0
        sta a_reload,x
        sta a_charge,x
        sta a_zoom,x
        sta a_wpose,x
        lda #12
        sta a_cool,x
        rts
@same:  plp
        lda #0               ; keep it in hand
        clc
        jmp aw_store

; firing rumble per weapon: right (heavy) << 4 | left (buzz), frames
;              AR   PST  SNP  RKT  SHG  PPS  PRF  NDL  FLM  FRD
rum_fire:   .byte $03, $24, $6A, $C8, $9A, $02, $02, $02, $14, $A8
rum_fire_t: .byte 2,   3,   6,   10,  6,   2,   2,   2,   3,   8

; CE weapon sets: Normal, Pistols, Rifles, Plasma, Sniper, No sniping,
; Rockets, Shotguns, Short range, Human
set_w0: .byte W_AR, W_PISTOL, W_AR, W_PRIFLE, W_SNIPER, W_AR, W_ROCKET, W_SHOTGUN, W_SHOTGUN, W_AR
set_w1: .byte W_PISTOL, W_PISTOL, W_SNIPER, W_PPISTOL, W_PISTOL, W_PISTOL, W_PISTOL, W_PISTOL, W_FLAME, W_PISTOL
; "MAXIMUM HEALTH" (% / 10) -> health points
hp_for: .byte 5, 37, 10, 75, 15, 112, 20, 150, 30, 225, 40, 255

; ---------------------------------------------------------------------------
game_tick:
        inc tick_count
        ldx #0
@act:   stx cur
        lda a_flags,x
        and #AF_INGAME
        bne :+
        jmp @next
:       lda a_flags,x
        bmi @alive
        lda a_w0,x           ; just died: CE drops the weapon in hand
        cmp #W_NONE
        beq @dropped
        jsr drop_dead
        ldx cur
@dropped:
        lda cfg_lives        ; "NUMBER OF LIVES": out of lives = spectate
        beq @life
        lda a_deaths,x
        cmp cfg_lives
        bcs @next
@life:  dec a_resp,x
        bne @beep
        cpx #2
        bcs :+
        lda #SFX_COUNTDOWN_END ; respawn tone (humans)
        jsr sfx_play
        ldx cur
:       jsr respawn
        jmp @next
@beep:  cpx #2               ; respawn countdown beep each whole second (humans)
        bcs @next
        lda a_resp,x
@bs:    sec
        sbc #30
        beq @bp
        bcs @bs
        jmp @next
@bp:    lda #SFX_COUNTDOWN
        jsr sfx_play
        ldx cur
        jmp @next
@alive: lda a_flags,x
        and #AF_HUMAN
        beq @nohuman
        jsr human_input
@nohuman:
        ldx cur
        jsr do_move
        ldx cur
        jsr do_weapons
        ldx cur
        cpx #2
        bcs :++
        lda fire_tint,x      ; the orange fire tint fades in 8 ticks (1/4 s)
        beq :+
        dec fire_tint,x
:       jsr ret_lock
:       ; pickups: one actor per tick (round robin keeps it cheap)
        lda tick_count
        and #7
        cmp cur
        bne @nopick
        ldx cur
        jsr do_pickups
@nopick:
        ldx cur
        jsr do_timers
@next:  ldx cur
        inx
        cpx #MAX_ACT
        beq :+
        jmp @act
:
        jsr mode_tick
        ; seconds: item respawn timers
        inc gm_sec
        lda gm_sec
        cmp #TICK_HZ
        bcc @r
        lda #0
        sta gm_sec
        ldx #MAX_ITEMS-1
@it:    lda it_tmr,x
        beq @iw
        dec it_tmr,x
        jmp @in
@iw:    cpx #ITEM_DROP0      ; dropped weapons vanish after DROP_LIFE s
        bcc @in
        lda it_id,x
        bmi @in
        dec it_resp,x
        bne @in
        lda #ITEM_EMPTY
        sta it_id,x
@in:    dex
        bpl @it
        ldx #ITEM_DROPS-1
@body:  lda corpse_age,x
        beq :+
        dec corpse_age,x
:       dex
        bpl @body
        lda gm_time
        ora gm_time+1
        beq @r
        lda gm_time
        bne @dl
        dec gm_time+1
@dl:    dec gm_time
        lda gm_time
        ora gm_time+1
        bne @r
        lda #1
        sta gm_over          ; time limit reached
@r:     rts

; ---------------------------------------------------------------------------
; Human pad -> actions. A fire, B tap melee / B+left/right strafe,
; Select tap switch weapon, Select hold pick up, Select+A grenade,
; Select+B reload, Select+Up/Down grenade type, D-pad move/turn.
human_input:
        lda #0
        sta zap_firing
        lda tick_edge,x
        sta tmp1
        ora tick_pad,x       ; a press latched by the NMI counts as held for this
        sta tmp0             ; tick (quick taps between two samples aren't lost)
        lda #0
        sta snx_act
        lda snes_pad,x       ; SNES pad: its own Halo layout (no southpaw swap)
        beq :+
        jsr snes_map
        jmp @std
:       txa                  ; P2's controls / sensitivity sit 2 bytes after P1's
        asl a
        tay
        lda cfg_controls,y
        and #1
        beq @std
        lda tmp0             ; southpaw: A and B swapped
        jsr swap_ab
        sta tmp0
        lda tmp1
        jsr swap_ab
        sta tmp1
@std:
        lda snx_act
        sta tmp2             ; actions (SNES pad: its extra buttons' actions)
        lda #0
        sta a_strafe,x
.ifndef TERRAIN_GAME
        sta a_turn,x
.endif
        lda rad_pk,x         ; a PICK UP from the ring: hold the request a few ticks
        beq @nopk
        dec rad_pk,x
        lda tmp2
        ora #INP_PICKUP
        sta tmp2
@nopk:  lda tmp0
        and #BTN_SELECT
        bne :+
        jmp @nosel
:       ; ---- SELECT held: radial quick menu (HaloSNES v25 design) ----
        lda a_stimer,x
        cmp #$7F
        bcs @sh
        inc a_stimer,x
@sh:    lda a_stimer,x
        bmi @held            ; used (wedge ran / swap): ring stays shut until release
        lda #1
        sta rad_on,x
        lda tmp0             ; D-pad points a wedge directly (8 ways); letting go
        and #$0F             ; keeps the last one
        tay
        lda dir_wedge,y
        beq @s1
        sta rad_dir,x
@s1:    lda tmp1             ; B runs the pointed wedge at once; with nothing
        and #BTN_B           ; pointed, Select+B is the quick reload as before
        beq @s2
        lda rad_dir,x
        bne :+
        lda #INP_RELOAD
        jsr @combo
        lda #0
        sta rad_on,x
        jmp @held
:       jsr rad_exec
        jmp @held
@s2:    lda tmp1             ; A: quick grenade (current type), as before
        and #BTN_A
        beq @s3
        lda #INP_GREN
        jsr @combo
        lda #0
        sta rad_on,x
        sta rad_dir,x
        jmp @held
@s3:    lda rad_dir,x        ; CE "hold to pick up": held with nothing pointed
        bne @held
        lda a_stimer,x
        cmp #15
        bcc @held
        lda tmp2
        ora #INP_PICKUP
        sta tmp2
@held:  jmp @done            ; pad neutral while SELECT is held (D-pad points)
@nosel: lda a_stimer,x
        beq @fire
        bmi @sclr            ; used: nothing more on release
        lda rad_dir,x
        beq @tap
        jsr rad_exec         ; release runs the pointed wedge
        jmp @sclr
@tap:   cmp #12              ; quick tap: next weapon
        bcs @sclr
        lda tmp2
        ora #INP_SWITCH
        sta tmp2
@sclr:  lda #0
        sta a_stimer,x
        sta rad_on,x
        sta rad_dir,x
@fire:  lda tmp0
        and #BTN_A
        beq @move
        lda tmp2
        ora #INP_FIRE
        sta tmp2
@move:  lda tmp0
        and #BTN_UP
        beq @nu
        lda tmp2
        ora #INP_FWD
        sta tmp2
@nu:    lda tmp0
        and #BTN_DOWN
        beq @nd
        lda a_stimer,x
        bne @nd
        lda tmp2
        ora #INP_BACK
        sta tmp2
@nd:    ; B: hold = strafe modifier, tap = melee
        lda tmp0
        and #BTN_B
        beq @nob
        lda a_stimer,x
        bne @turn
        lda a_btimer,x
        and #$7F
        cmp #$7F
        beq @bh
        inc a_btimer,x
@bh:    lda tmp0
        and #BTN_LEFT
        beq @bl
        lda #$FF
        sta a_strafe,x
        jsr @bused
@bl:    lda tmp0
        and #BTN_RIGHT
        beq @done
        lda #1
        sta a_strafe,x
        jsr @bused
        jmp @done
@nob:   lda a_btimer,x
        beq @turn
        bmi @bclr
        cmp #10
        bcs @bclr
        lda tmp2
        ora #INP_MELEE
        sta tmp2
@bclr:  lda #0
        sta a_btimer,x
@turn:
.ifndef TERRAIN_GAME
        ; turning accelerates while held (a_tmr = hold ticks)
        lda tmp0
        and #BTN_LEFT|BTN_RIGHT
        bne @t1
        lda #0
        sta a_tmr,x
        jmp @done
@t1:    lda a_tmr,x
        cmp #12
        bcs @tf
        inc a_tmr,x
@tf:    lsr a
        lsr a
        clc
        adc #2               ; 2..5 units per tick at CE sensitivity 3
        sta tmp3
        txa
        asl a
        tay
        lda cfg_sens,y       ; scale by look sensitivity / 3
        beq @sd
        cmp #3
        beq @sd
        bcc @slow
        lsr a
        clc
        adc tmp3
        sta tmp3
        jmp @sd
@slow:  lsr tmp3
        inc tmp3
@sd:
        lda tmp0
        and #BTN_LEFT
        beq @tr
        lda #0
        sec
        sbc tmp3
        sta a_turn,x
        jmp @done
@tr:    lda tmp3
        sta a_turn,x
.endif
@done:  cpx #0
        bne @store
        lda zap_active
        beq @store
        ; Pad firing remains available alongside optical trigger shots. The
        ; per-tick zap_firing flag chooses the shot's aim source downstream.
        lda zap_charge_hold
        beq :+
        lda a_w0,x
        cmp #W_PPISTOL
        bne :+
        lda tmp2             ; charge until main has optically tested the release
        ora #INP_FIRE
        sta tmp2
:
        lda zap_shot
        beq @store
        cmp #2
        beq @zaprelease
        lda #0
        sta zap_shot
        inc zap_firing
        lda tmp2
        ora #INP_FIRE
        sta tmp2
        jmp @store
@zaprelease:
        lda #0
        sta zap_shot
        inc zap_firing
        lda tmp2
        and #<~INP_FIRE       ; charged fire is a release, even if pad A is held
        sta tmp2
@store: lda tmp2
        sta a_inp,x
        rts
@combo: ora tmp2
        sta tmp2
        lda a_stimer,x
        ora #$80
        sta a_stimer,x
        rts
@bused: lda a_btimer,x
        ora #$80
        sta a_btimer,x
        rts

; SNES pad (X = human): R fires, L throws a grenade, Y reloads, X switches
; weapons (hold: pick up, as CE), A melees, B is the strafe button (hold +
; Left/Right). Rewrites tmp0/tmp1 as the NES layout the rest of human_input
; reads (A = fire, B = strafe/melee) and puts the extra actions in snx_act.
SX_A = $80
SX_X = $40
SX_L = $20
SX_R = $10
snes_map:
        lda tmp1             ; Y (NES B position): reload
        and #BTN_B
        beq :+
        lda snx_act
        ora #INP_RELOAD
        sta snx_act
:       lda tmp0
        jsr @virt
        lda tick_ext,x
        ora tick_xedge,x     ; (quick taps, as for the NES buttons)
        sta tmp3
        jsr @r
        sta tmp0
        lda tmp1
        jsr @virt
        ldy tick_xedge,x
        sty tmp3
        jsr @r
        sta tmp1
        lda tick_xedge,x
        and #SX_L
        beq :+
        lda snx_act
        ora #INP_GREN
        sta snx_act
:       lda tick_xedge,x
        and #SX_A
        beq :+
        lda snx_act
        ora #INP_MELEE
        sta snx_act
:       lda tick_ext,x       ; X: tap = next weapon, hold = pick up
        ora tick_xedge,x
        and #SX_X
        beq @xup
        lda sx_tim,x
        cmp #$7F
        bcs :+
        inc sx_tim,x
:       lda sx_tim,x
        cmp #15
        bcc @xr
        lda snx_act
        ora #INP_PICKUP
        sta snx_act
@xr:    rts
@xup:   lda sx_tim,x
        beq @xr
        cmp #15
        bcs :+
        lda snx_act
        ora #INP_SWITCH
        sta snx_act
:       lda #0
        sta sx_tim,x
        rts
@virt:  pha                  ; SNES B (NES A position) -> virtual B
        and #<~(BTN_A|BTN_B)
        sta tmp4
        pla
        and #BTN_A
        beq :+
        lda tmp4
        ora #BTN_B
        sta tmp4
:       rts
@r:     lda tmp3             ; SNES R -> virtual A (fire)
        and #SX_R
        beq :+
        lda tmp4
        ora #BTN_A
        rts
:       lda tmp4
        rts

; D-pad bits (U D L R = 8 4 2 1) -> wedge + 1: N1 NE2 E3 SE4 S5 SW6 W7 NW8
dir_wedge: .byte 0, 3, 7, 0, 5, 4, 6, 5, 1, 2, 8, 1, 0, 3, 7, 0

; Run the pointed wedge of human X's ring and shut it (tmp2 = this tick's
; actions). A wedge whose action isn't possible right now does nothing.
rad_exec:
        lda rad_dir,x
        beq :+
        cmp #9
        bcc :++
:       lda #0               ; (out of range: nothing)
        sta rad_dir,x
        rts
:       sec
        sbc #1
        asl a
        tay
        lda rad_jt+1,y
        pha
        lda rad_jt,y
        pha
        lda #0
        sta rad_on,x
        sta rad_dir,x
        lda a_stimer,x
        ora #$80
        sta a_stimer,x
        rts                  ; -> the wedge's routine
rad_jt: .word rw_zoom-1, rw_frag-1, rw_next-1, rw_plasma-1, rw_pick-1, rw_reload-1, rw_prev-1, rw_all-1
rw_zoom:
        ldy a_w0,x           ; scope zoom: pistol 2x, sniper 2x / 8x, rocket 2x
        lda zoom_max,y
        beq rw_none
        lda a_zoom,x
        cmp zoom_max,y
        bcc @zin
        lda #$FF
@zin:   clc
        adc #1
        sta a_zoom,x
        lda #SFX_NAV
        jsr sfx_play
        ldx cur
rw_none:
        rts
rw_frag:
        lda #0
        beq rw_gren
rw_plasma:
        lda #1
rw_gren:
        sta a_gsel,x
        lda tmp2
        ora #INP_GREN
        sta tmp2
        rts
rw_reload:
        lda tmp2
        ora #INP_RELOAD
        sta tmp2
        rts
rw_pick:
        lda #8
        sta rad_pk,x
        rts
rw_next:
        jmp switch_weapon    ; next weapon (All Weapons: the next in the map's set)
rw_prev:
        lda #9               ; All Weapons: previous one; otherwise the other gun
        sta aw_step
        jsr switch_dir
        ldx cur
        lda #1
        sta aw_step
        rts
rw_all:                      ; ALL GUNS (testing): all ten weapons, full, for
        lda aw_all           ; the rest of the match (respawns too); Select
        ora #1               ; preserve both humans' hidden high bits
        sta aw_all           ; cycles them. Again: refill.
        lda aw_on
        bne @on
        jsr aw_promote_humans ; global mode: preserve BOTH humans' owned ammo
        lda #1
        sta aw_on
        ldx cur
        jmp @snd
@on:    jsr aw_base
        jsr aw_every
@snd:   lda #SFX_COUNTDOWN_END
        jsr sfx_play
        ldx cur
        rts

swap_ab:
        sta tmp2
        and #<~(BTN_A|BTN_B)
        sta tmp4
        lda tmp2
        and #BTN_A
        lsr a
        ora tmp4
        sta tmp4
        lda tmp2
        and #BTN_B
        asl a
        ora tmp4
        rts

; ---------------------------------------------------------------------------
; Turn, then move along facing (+ strafe) at the map's run speed.
do_move:
.ifdef TERRAIN_GAME
        lda a_flags,x
        and #AF_HUMAN
        bne @tdone           ; human yaw is sampled independently of world ticks
.endif
        ldy a_zoom,x
        bne @zt
        lda a_ang,x
        clc
        adc a_turn,x
        sta a_ang,x
        jmp @tdone
@zt:    ; zoomed: turn/2^shift as an 8.8 angle (fine aim)
        lda zoom_shift,y
        tay
        lda a_turn,x
        sta tmp1             ; hi
        lda #0
        sta tmp0             ; lo
@zs:    lda tmp1
        cmp #$80
        ror tmp1
        ror tmp0
        dey
        bne @zs
        lda a_angf,x
        clc
        adc tmp0
        sta a_angf,x
        lda a_ang,x
        adc tmp1
        sta a_ang,x
@tdone:
        lda #0
        sta mv_dx
        sta mv_dx+1
        sta mv_dy
        sta mv_dy+1
        lda a_flags,x
        and #<~AF_MOVING
        sta a_flags,x
        lda a_inp,x
        and #INP_FWD|INP_BACK
        beq @strafe
        ldy a_ang,x
        and #INP_BACK
        beq @f
        tya
        eor #$80
        tay
@f:     lda map_speed
        jsr add_dir
@strafe:
        ldx cur
        lda a_strafe,x
        beq @go
        lda a_ang,x
        ldy a_strafe,x
        bmi @sl
        clc
        adc #64
        jmp @sa
@sl:    sec
        sbc #64
@sa:    tay
        lda map_speed
        jsr add_dir
@go:    ldx cur
        lda mv_dx
        ora mv_dx+1
        ora mv_dy
        ora mv_dy+1
        beq @r
        lda a_flags,x
        ora #AF_MOVING
        sta a_flags,x
        inc a_walk,x
        jsr move_actor
        ldx cur
        jsr teleport_check
@r:     rts

; mv += direction Y * speed A (1/256 cell): component = cos*speed >> 7
add_dir:
        sta tmp5
        sty tmp4
        lda gcos8,y
        jsr @comp
        clc
        adc mv_dx
        sta mv_dx
        txa
        adc mv_dx+1
        sta mv_dx+1
        ldy tmp4
        lda gsin8,y
        jsr @comp
        clc
        adc mv_dy
        sta mv_dy
        txa
        adc mv_dy+1
        sta mv_dy+1
        rts
@comp:  sta tmp6
        bpl @p
        eor #$FF
        clc
        adc #1
@p:     ldy tmp5
        jsr mul8
        lda m_lo
        asl a
        lda m_hi
        rol a                ; |c|*speed/128
        ldx #0
        cmp #0               ; rounded zero has no negative sign extension
        beq @r
        bit tmp6
        bpl @r
        eor #$FF
        clc
        adc #1
        ldx #$FF
@r:     rts

; Walking onto a teleporter entrance ($A0+c) moves to its exit ($C0+c). A
; teleport disarms the actor: entrances are plain floor until it steps on a
; cell that is neither an entrance nor an exit (exits often sit next to the
; return pad; the bot nav data assumes this rule, docs/NAV.md).
teleport_check:
.ifdef TERRAIN_GAME
.if TERRAIN_MAP_ID = 10
        lda map_id
        cmp #TERRAIN_MAP_ID
        bne :+
        jmp terrain_actor_teleport
:
.endif
.endif
        lda a_xh,x
        ldy a_yh,x
        jsr cell_value
        ldx cur
        cmp #$A0
        bcc @arm
        cmp #$E0
        bcs @arm
        cmp #$C0
        bcs @r               ; on an exit: stay as we are
        ldy a_tarm,x
        beq @r               ; disarmed: just floor
        and #$1F
        tay
        lda tele_x,y
        cmp #$FF
        beq @r
        ldx cur
        sta a_xh,x
        lda tele_y,y
        sta a_yh,x
        lda #$80
        sta a_xl,x
        sta a_yl,x
        lda #0
        sta a_tarm,x
.ifdef TERRAIN_GAME
        jsr terrain_actor_spawn
.endif
@r:     rts
@arm:   lda #1
        sta a_tarm,x
        rts

; ---------------------------------------------------------------------------
do_timers:
        lda a_wpose,x        ; action pose countdown (bits 4-7)
        cmp #$10
        bcc @wp
        sec
        sbc #$10
        sta a_wpose,x
@wp:    lda a_multi,x
        beq @m
        dec a_multi,x
@m:     lda a_hurt,x
        beq @h
        dec a_hurt,x
@h:     lda a_flash,x
        beq @f
        dec a_flash,x
@f:     ; attached needles expire after approximately their source fuse
        lda tick_count
        and #7
        bne @need_done
        lda a_needles,x
        beq @need_done
        sec
        sbc #8
        cmp #8
        bcs :+
        lda #0
:       sta a_needles,x
@need_done:
        ; shields: recharge after the delay; overshield bleeds slowly
        lda cfg_shields
        beq @pow
        lda a_shdelay,x
        beq @rg
        dec a_shdelay,x
        jmp @pow
@rg:    lda a_sh,x
        cmp #SHIELD_MAX
        bcs @over
        lda tick_count       ; CE: +5 every 8 ticks
        and #7
        bne @pow
        lda a_sh,x
        clc
        adc #5
        cmp #SHIELD_MAX
        bcc @s
        lda #SHIELD_MAX
@s:     sta a_sh,x
        cpx #2
        bcs @pow
        lda a_sh,x
        cmp #4
        bcs @pow
        lda #SFX_SHIELD_CHARGE
        jsr sfx_play
        ldx cur
        jmp @pow
@over:  beq @pow
        dec a_shbleed,x      ; overshield: -1 every 18 ticks
        bpl @pow
        lda #17
        sta a_shbleed,x
        dec a_sh,x
@pow:   ; active camo countdown (8-tick units)
        lda a_pow,x
        beq @r
        lda cfg_invisible
        bne @r
        lda tick_count
        and #7
        bne @r
        dec a_pow,x
        bne @r
        lda a_flags,x
        and #<~AF_CAMO
        sta a_flags,x
@r:     rts

; ---------------------------------------------------------------------------
do_weapons:
        lda a_cool,x
        beq @c0
        dec a_cool,x
        bne @c0
        jsr vent_ready
@c0:    ; weapon heat cools (plasma rifle, flamethrower, fuel rod)
        ldy a_w0,x
        lda wp_cool16,y
        beq @noheat
        cpy #W_PPISTOL
        beq @noheat          ; plasma pistol: a_charge is the overcharge hold
        lda a_charge,x
        beq @noheat
        lda tick_count       ; cool16 heat units per 16 ticks
        and #15
        cmp wp_cool16,y
        bcs @noheat
        dec a_charge,x
@noheat:
        lda a_reload,x
        beq @nrl
        dec a_reload,x
        bne @nrl
        jsr finish_reload
        ldx cur
@nrl:   lda a_inp,x
        and #INP_SWITCH
        beq @nsw
        jsr switch_weapon
        ldx cur
@nsw:   lda a_inp,x
        and #INP_RELOAD
        beq @nre
        jsr start_reload
        ldx cur
@nre:   lda a_cool,x
        bne @nofire
        lda a_inp,x
        and #INP_GREN
        beq @ngr
        jmp throw_grenade
@ngr:   lda a_inp,x
        and #INP_MELEE
        beq @nml
        jmp do_melee
@nml:   lda a_carry,x
        bne @nofire          ; flag carriers can only melee
        lda a_inp,x
        and #INP_FIRE
        bne @trig
        ; trigger released: plasma pistol overcharge release
        lda a_w0,x
        cmp #W_PPISTOL
        bne @rel
        lda a_charge,x
        cmp #PP_CHARGE_TICKS
        bcc @rel
        lda a_reload,x
        bne @rel
        jsr fire_charged
        ldx cur
@rel:   lda a_w0,x
        cmp #W_PPISTOL
        bne :+
        lda #0               ; releasing a charge cancels only the pistol charge
        sta a_charge,x
:
        lda a_wpose,x
        and #$FE
        sta a_wpose,x
        rts
@nofire:
        lda a_inp,x
        and #INP_FIRE
        bne @r
        lda a_wpose,x
        and #$FE
        sta a_wpose,x
@r:     rts
@trig:  lda a_reload,x
        bne @r
        ldy a_w0,x
        cpy #W_PPISTOL
        bne @np
        lda a_wpose,x        ; plasma pistol: holding builds a charge
        and #1
        beq @np
        lda a_charge,x
        cmp #40
        bcs @r
        inc a_charge,x
        cpx #2
        bcs @r
        lda a_charge,x
        cmp #1
        bne :+
        lda #DMC_CHARGE_START
        jmp dmc_play
:       cmp #PP_CHARGE_TICKS
        bcc @r
        and #7
        bne @r
        lda #SFX_CHARGE_HOLD
        jmp sfx_play
@np:    jsr weapon_auto
        bne @auto
        lda a_wpose,x
        and #1
        bne @r               ; semi-auto: one shot per press
@auto:  lda a_wpose,x
        ora #1
        sta a_wpose,x
        lda a_mag0,x
        bne @shoot
        lda wp_energy,y
        bne @empty
        lda a_res0,x
        beq @empty
        jmp start_reload
@empty: cpx #2
        bcs @autosw
        lda #SFX_EMPTY
        jsr sfx_play
        ldx cur
@autosw:
        lda a_w1,x
        cmp #W_NONE
        beq @r
        lda #12
        sta a_cool,x
        jmp switch_weapon
@shoot: ; heat (CE overheat): vents when it reaches 100
        lda wp_heat,y
        beq @fire
        cpy #W_PPISTOL
        beq @fire            ; plasma pistol heat comes from overcharges
        clc
        adc a_charge,x
        sta a_charge,x
        cmp #100
        bcc @fire
        lda #100
        sta a_charge,x
        jmp begin_vent
@fire:  lda a_mag0,x
        sec
        sbc wp_drain,y
        bcs @m
        lda #0
@m:     sta a_mag0,x
        lda wp_delay,y
        sta a_cool,x
        lda rum_fire,y       ; recoil rumble (player 1, SNES rumble pad)
        pha
        lda rum_fire_t,y
        tay
        pla
        jsr rumble_kick
        ldy a_w0,x
        lda #3
        sta a_flash,x
        cpx #2
        bcs :+
        lda a_w0,x
        clc
        adc #1
        sta fp_fire_pending,x
:
        lda a_flags,x
        ora #AF_FLASH
        sta a_flags,x
        lda a_flags,x
        and #<~AF_CAMO       ; firing breaks camo briefly
        sta a_flags,x
        cpx #2
        bcs @nosnd
        tya
        jsr dmc_play
        ldx cur
        ldy a_w0,x
@nosnd: lda wp_kind,y
        beq @hs
        cmp #2
        beq @hs
        jmp fire_projectile
@hs:    jmp fire_hitscan

; ---------------------------------------------------------------------------
; X actor, Y weapon -> A held-fire setting. Players use their profile's pistol
; option; other weapons and bots retain their weapon cadence. X/Y are kept.
.ifdef TERRAIN_GAME
weapon_auto_p1:
        ldx #0
        ldy a_w0
        jmp weapon_auto
.endif
weapon_auto:
        cpy #W_PISTOL
        bne @weapon
        cpx #2
        bcs @weapon
        lda a_flags,x
        and #AF_HUMAN
        beq @weapon
        stx tmp6
        txa
        asl a
        tax
        lda cfg_controls,x
        and #PISTOL_AUTO_BIT
        .repeat 4
        lsr a
        .endrepeat
        ldx tmp6
        ora #0               ; return flags describe the setting, not actor X
        rts
@weapon:
        lda wp_auto,y
        rts

; Low pose bit 1 stores vent state; bit 0 still tracks the held trigger.
begin_vent:
        lda wp_vent,y
        sta a_cool,x
        lda a_wpose,x
        ora #WPOSE_VENT
        sta a_wpose,x
        cpx #2
        bcs @r
        cpy #W_PRIFLE
        bne :+
        lda #DMC_RIFLE_VENT
        jmp dmc_play
:       lda #SFX_WEAPON_VENT
        jmp sfx_play
@r:     rts

vent_ready:
        lda a_wpose,x
        and #WPOSE_VENT
        beq @r
        lda a_wpose,x
        and #<~WPOSE_VENT
        sta a_wpose,x
        lda #0
        sta a_charge,x
        cpx #2
        bcs @r
        ldy a_w0,x
        cpy #W_PPISTOL
        bne :+
        lda #DMC_PISTOL_READY
        jmp dmc_play
:       lda #SFX_WEAPON_READY
        jmp sfx_play
@r:     rts

wp_reload_sound:
        .byte DMC_AR_RELOAD, DMC_PISTOL_RELOAD, DMC_SNIPER_RELOAD, DMC_ROCKET_RELOAD, DMC_SHOTGUN_RELOAD
        .byte DMC_PISTOL_VENT, DMC_RIFLE_VENT, DMC_NEEDLER_RELOAD, DMC_FLAME_RELOAD, DMC_RIFLE_VENT

switch_weapon:
        lda #1
        sta aw_step
switch_dir:
        lda aw_on
        beq @std
        cpx #2
        bcs @std
        lda a_flags,x
        and #AF_HUMAN
        beq @std
        jmp aw_cycle
@std:   lda #0
        sta a_zoom,x
        lda a_w1,x
        cmp #W_NONE
        beq @r
        ldy a_w0,x
        sta a_w0,x
        tya
        sta a_w1,x
        lda a_mag0,x
        ldy a_mag1,x
        sta a_mag1,x
        tya
        sta a_mag0,x
        lda a_res0,x
        ldy a_res1,x
        sta a_res1,x
        tya
        sta a_res0,x
        lda #0
        sta a_reload,x
        sta a_charge,x
        sta a_wpose,x
        lda #12
        sta a_cool,x
@r:     rts

start_reload:
        ldy a_w0,x
        lda wp_energy,y
        bne @r
        lda a_reload,x
        bne @r
        lda a_res0,x
        beq @r
        lda a_mag0,x
        cmp wp_mag,y
        bcs @r
        lda wp_reload,y
        sta a_reload,x
        lda #0
        sta a_zoom,x
        cpx #2
        bcs @r
        lda #SFX_RELOAD
        jsr sfx_play
        lda wp_reload_sound,y
        jmp dmc_play
@r:     rts

finish_reload:
        ldy a_w0,x
        lda wp_mag,y
        sec
        sbc a_mag0,x         ; rounds needed
        cmp a_res0,x
        bcc @ok
        lda a_res0,x
@ok:    sta tmp0
        clc
        adc a_mag0,x
        sta a_mag0,x
        lda a_res0,x
        sec
        sbc tmp0
        sta a_res0,x
        rts

; ---------------------------------------------------------------------------
; Hitscan / pellets: nearest enemy inside the weapon's aim cone, in front of
; the first wall along the actor's facing.
fire_hitscan:
        lda wp_cone,y
        sta tmp7
        lda a_flags,x        ; player assist: twice the source cone plus one
        and #AF_HUMAN        ; unit, with a narrower window than the old +2
        beq :+               ; targets
        lda tmp7
        asl a
        clc
        adc #1
        sta tmp7
:
        lda wp_dmg,y
        sta dmg_amt
        lda #0
        sta dmg_flags
        lda zap_active
        beq @normal
        lda zap_firing
        beq @normal
        cpx #0
        bne @normal
        ldy zap_target
        cpy #MAX_ACT
.ifdef TERRAIN_GAME
        bcc :+
        jmp @miss
:
.else
        bcs @miss
.endif
        lda a_flags,y
.ifdef TERRAIN_GAME
        bmi :+
        jmp @miss
:
.else
        bpl @miss
.endif
        sty best
.ifdef TERRAIN_GAME
        lda map_id
        cmp #TERRAIN_MAP_ID
        bne @optical_classic
        ldx cur
        ldy best
        jsr los_actors
        bcs @miss
        sta bestd
        jmp @optical_distance
@optical_classic:
.endif
        jsr actor_rel
        bcs @miss
        jsr dist16
        sta bestd
.ifdef TERRAIN_GAME
@optical_distance:
.endif
        ; The optical rectangle does not distinguish head from torso.
        lda #8
        sta r_lat
        jmp @target
@normal:
        jsr find_target
        bcs @miss
@target:
        jsr bot_hit_roll     ; bots miss more the farther away the target is
        bcs @miss
        ldx cur
        ldy a_w0,x
        cpy #W_SHOTGUN
        bne @crit
        ; shotgun falloff: beyond 4 / 8 cells
        lda bestd
        cmp #64
        bcc @hit
        lsr dmg_amt
        cmp #128
        bcc @hit
        lsr dmg_amt
        jmp @hit
@crit:  ; headshot (CE): pistol / sniper kill once the shot gets through the
        ; shield; plasma rifle does double to health
        lda wp_head,y
        beq @hit
        sta tmp5
        ldy best
        lda a_sh,y
        cmp dmg_amt
        bcs @hit
        lda r_lat
        bpl @lp
        eor #$FF
        clc
        adc #1
@lp:    cmp #2
        bcs @hit
        lda tmp5
        cmp #2
        beq @dbl
        lda #255
        sta dmg_amt
        jmp @hit
@dbl:   asl dmg_amt
        bcc @hit
        lda #255
        sta dmg_amt
@hit:   lda cur
        sta dmg_src
        ldx best
        jsr damage
@miss:  rts

; CE red reticle for human X (= cur): an enemy inside the aim-assist cone the
; shot uses, in front of the first wall, within the weapon's auto-aim range
; (WS_AIMRANGE world units x map_cpu16; past 16 cells: anything targetable).
ret_lock:
        lda #0
        sta ret_red,x
        ldy a_w0,x
        cpy #10
        bcs @r
        lda wp_cone,y        ; the human cone of fire_hitscan
        asl a
        clc
        adc #1               ; same tightened cone as the actual human hitscan
        sta tmp7
        lda wp_aimr,y
        pha
        jsr find_target
        pla
        bcs @r
        ldy map_cpu16
        jsr mul8
        ldx cur
        lda m_hi
        bne @red
        lda m_lo
        cmp bestd
        bcc @r
@red:   lda #1
        sta ret_red,x
@r:     rts

; Bot accuracy: C set = this shot misses. Humans always roll a hit. Chance to
; hit (of 256) = base[skill] - falloff[skill] * cells to the target, floor 24.
bot_hit_roll:
        ldx cur
        lda a_flags,x
        and #AF_HUMAN
        bne @hit
        lda bestd            ; 1/16 cell -> cells
        lsr a
        lsr a
        lsr a
        lsr a
        ldy init_skill
        tax
        lda acc_base,y
@f:     dex
        bmi @have
        sec
        sbc acc_fall,y
        bcc @floor
        cmp #24
        bcs @f
@floor: lda #24
@have:  sta tmp5
        jsr rand8
        cmp tmp5
        rts                  ; C set: roll >= chance -> miss
@hit:   clc
        rts
;            Easy Normal Heroic Legendary
acc_base: .byte 110, 150, 190, 220
acc_fall: .byte 28,  22,  16,  11

; Find the nearest live enemy of `cur` within cone tmp7 (lat <= radius +
; depth*cone/32) in front of the first wall. C clear -> best/bestd/r_lat.
find_target:
        lda #$FF
        sta bestd            ; nearest candidate depth so far (1/16 cell)
        sta best
        ldy #0
@j:     sty fj
        cpy cur
        bne :+
        jmp @nx
:
        lda a_flags,y
.ifdef TERRAIN_GAME
        bmi :+
        jmp @nx
:
.else
        bpl @nx
.endif
        lda gm_teams
        beq @ff
        ldx cur
        lda a_team,x
        cmp a_team,y
        beq @nx
@ff:    ldx cur
        jsr actor_rel
        bcs @nx
        ldx cur
        lda a_ang,x
        sta r_ang
        ; cheap reject: both dx*cos and dy*sin negative -> behind the shooter
        tay
        lda gcos8,y
        eor r_dx+1
        bpl @fr
        lda gsin8,y
        eor r_dy+1
        bmi @nx
@fr:    jsr rotate_rel
        lda r_depth+1
        bne @nx              ; behind or too far
        lda r_depth
        beq @nx
        cmp bestd
        bcs @nx
        ; tolerance = radius/16 + depth*cone/32
        ldy tmp7
        jsr mul8
        lda m_lo
        lsr m_hi
        ror a
        lsr m_hi
        ror a
        lsr m_hi
        ror a
        lsr m_hi
        ror a
        lsr m_hi
        ror a
        sta tol
        lda map_rad
        lsr a
        lsr a
        lsr a
        lsr a
        clc
        adc tol
        sta tol
        lda r_lat+1
        beq @lpos
        cmp #$FF
        bne @nx
        lda r_lat
        eor #$FF
        clc
        adc #1
        jmp @lc
@lpos:  lda r_lat
@lc:    cmp tol
        bcs @nx
.ifdef TERRAIN_GAME
        jsr native_candidate_sight
        bcs @nx
.endif
        lda r_depth
        sta bestd
        ldy fj
        sty best
@nx:    ldy fj
        iny
        cpy #MAX_ACT
        beq :+
        jmp @j
:
        lda best
        cmp #$FF
        beq @none
.ifdef TERRAIN_GAME
        lda map_id
        cmp #TERRAIN_MAP_ID
        bne @classic_trace
        ; The selected candidate already passed source sight. Restore its
        ; own lateral projection for headshot/reticle logic after the scan.
        ldx cur
        ldy best
        jsr actor_rel
        ldx cur
        lda a_ang,x
        sta r_ang
        jsr rotate_rel
        clc
        rts
@classic_trace:
.endif
        ; then one line-of-sight trace along the aim, up to that target
        ldx cur
        lda a_xl,x
        sta t_x
        lda a_xh,x
        sta t_x+1
        lda a_yl,x
        sta t_y
        lda a_yh,x
        sta t_y+1
        lda #1
        sta t_half
        lda bestd
        lsr a
        lsr a
        lsr a
        clc
        adc #1
        tax
        ldy cur
        lda a_ang,y
        jsr trace_dir
        ldx #0
        stx t_half
        cmp bestd
        bcc @none            ; a wall is nearer than the target
        clc
        rts
@none:  sec
        rts

.ifdef TERRAIN_GAME
; Test candidates before selecting the nearest one: an enemy hidden by a wall
; must not prevent selecting a farther visible enemy in the assist cone.
native_candidate_sight:
        lda map_id
        cmp #TERRAIN_MAP_ID
        beq @native
        clc
        rts
@native:
        lda tmp7
        pha
        lda r_depth
        pha
        ldx cur
        ldy fj
        jsr los_actors
        bcs @blocked
        pla
        sta r_depth
        pla
        sta tmp7
        clc
        rts
@blocked:
        pla
        pla
        sta tmp7
        sec
        rts
.endif

; ---------------------------------------------------------------------------
fire_projectile:
        lda zap_active
        beq @std
        lda zap_firing
        beq @std
        cpx #0
        bne @std
        lda zap_target
        cmp #MAX_ACT
        bcc @std
        rts
@std:
        lda wp_spd,y
        tay
        lda map_speed
        jsr mul8
        lda m_lo
        lsr m_hi
        ror a
        lsr m_hi
        ror a
        lsr m_hi
        ror a                ; speed*mult/8
        bpl @s
        lda #127
@s:     sta tmp7
        lda #0
        sta tmp6
        ldx cur              ; mul8 clobbers X
        ldy a_w0,x
        cpy #W_NEEDLER
        beq @spread
        cpy #W_FLAME
        bne @nos
        jsr rand8            ; flamethrower: a near-straight stream (Marathon 2
        and #3               ; fires it dead straight; a little waver)
        sec
        sbc #2
        sta tmp6
        jmp @sp2
@spread:
        jsr rand8
        and #7
        sec
        sbc #4
        sta tmp6
@sp2:
        ldx cur
        ldy a_w0,x
@nos:   lda a_flags,x        ; bots: aim scatter, doubled beyond 6 cells
        and #AF_HUMAN
        bne @hum
        jsr rand8
        ldx cur
        and #7
        sec
        sbc #4
        ldy b_tdist,x
        cpy #96
        bcc :+
        asl a
:       clc
        adc tmp6
        sta tmp6
        ldy a_w0,x
@hum:   lda wp_proj,y
        jsr spawn_proj
        bcs @r
        ldx cur
        lda a_w0,x
        tax
        lda wp_life,x
        sta p_life,y
        cpx #W_NEEDLER
        bne @r
        ; needles home on whatever is in the aim cone
        tya
        pha
        lda #6
        sta tmp7
        jsr find_target
        pla
        tay
        bcs @r
        lda best
        sta p_tgt,y
@r:     rts

fire_charged:
        lda a_mag0,x
        cmp #CHG_DRAIN
        bcs :+
        rts
:
        sbc #CHG_DRAIN
        sta a_mag0,x
        ldy #W_PPISTOL
        lda wp_vent,y        ; an overcharge vents the pistol
        sta a_cool,x
        lda a_wpose,x
        ora #WPOSE_VENT
        sta a_wpose,x
        cpx #2
        bcs :+
        lda #DMC_CHARGE_FIRE
        jsr dmc_play
:
        lda #3
        sta a_flash,x
        cpx #2
        bcs :+
        lda a_w0,x
        clc
        adc #1
        sta fp_fire_pending,x
:
        cpx #0
        bne @project
        lda zap_active
        beq @project
        lda zap_firing
        beq @project
        lda zap_target
        cmp #MAX_ACT
        bcc @project
        rts                  ; optical miss spends charge without a centre bolt
@project:
        lda map_speed
        ldy #CHG_SPD
        jsr mul8
        lda m_lo
        lsr m_hi
        ror a
        lsr m_hi
        ror a
        lsr m_hi
        ror a
        bpl @cs
        lda #127
@cs:    sta tmp7
        lda #0
        sta tmp6
        ldx cur              ; speed multiplication clobbers the actor index
        lda #P_CHARGED
        jsr spawn_proj
        bcs @r
        lda #CHG_LIFE
        sta p_life,y
        cpx #0
        bne @padtarget
        lda zap_active
        beq @padtarget
        lda zap_firing
        beq @padtarget
        lda zap_target
        sta p_tgt,y          ; track the enemy identified by the light sensor
        rts
@padtarget:
        tya
        pha
        lda #4
        sta tmp7
        jsr find_target
        pla
        tay
        bcs @r
        lda best
        sta p_tgt,y
@r:     rts

; ---------------------------------------------------------------------------
throw_grenade:
        lda a_gsel,x
        bne @pl
        lda a_frag,x
        beq @try_pl
        jsr gren_use_frag
        lda #P_FRAG
        bne @go
@try_pl:
        lda a_plas,x
        beq @r
        jsr gren_use_plas
        lda #P_PGREN
        bne @go
@pl:    lda a_plas,x
        beq @try_fr
        jsr gren_use_plas
        lda #P_PGREN
        bne @go
@try_fr:
        lda a_frag,x
        beq @r
        jsr gren_use_frag
        lda #P_FRAG
@go:    pha
        cmp #P_PGREN         ; C set: plasma grenade
        lda #18
        sta a_cool,x
        lda a_wpose,x        ; throw pose (bit 2), plasma (bit 3), 6 ticks
        and #$03
        ora #$64
        bcc @gf
        ora #$08
@gf:    sta a_wpose,x
        lda map_speed        ; CE throw: 10 wu/s
        ldy #GREN_SPD
        jsr mul8
        lda m_lo
        lsr m_hi
        ror a
        lsr m_hi
        ror a
        lsr m_hi
        ror a
        bpl @sp
        lda #127
@sp:    sta tmp7
        lda #0
        sta tmp6
        ldx cur              ; retain the thrower across speed multiplication
        pla
        jsr spawn_proj
        bcs @r
        lda #FRAG_LIFE
        sta p_life,y
@r:     rts

; "INFINITE GRENADES" keeps the count
gren_use_frag:
        lda cfg_infgren
        bne @r
        dec a_frag,x
@r:     rts
gren_use_plas:
        lda cfg_infgren
        bne @r
        dec a_plas,x
@r:     rts

; Melee: nearest enemy within ~0.7 units in front. From behind = kill.
do_melee:
        ldy a_w0,x
        lda wp_mcool,y
        sta a_cool,x
        lda a_wpose,x        ; melee pose, 6 ticks
        and #$03
        ora #$60
        sta a_wpose,x
        lda #8
        sta tmp7
        jsr find_target
        bcs @r
        lda map_cpu16        ; CE melee reach ~0.8 wu plus body radius
        cmp bestd
        bcc @r
        ldx cur
        ldy a_w0,x
        lda wp_melee_s,y     ; CE: standing / moving melee damage
        sta dmg_amt
        lda a_flags,x
        and #AF_MOVING
        beq @st
        lda wp_melee,y
        sta dmg_amt
@st:    lda #0
        sta dmg_flags
        ; assassination: victim facing roughly the same way
        ldx cur
        ldy best
        lda a_ang,y
        sec
        sbc a_ang,x
        clc
        adc #40
        cmp #80
        bcs @hit
        lda #DF_ASSASS
        sta dmg_flags
@hit:   lda cur
        sta dmg_src
        ldx best
        jsr damage
        ldx cur
        cpx #2
        bcs @r
        lda #DMC_MELEE
        jsr dmc_play
@r:     rts

; ---------------------------------------------------------------------------
; Pickups: items in actor X's cell (X = cur; one actor per tick).
; Walking over a weapon you carry takes its rounds; an empty second slot takes
; the weapon. With both slots full humans hold Select (INP_PICKUP) to swap
; (pickup_hint shows the weapon meanwhile) and bots swap for a better one
; (wp_prio); the swapped-out weapon is dropped with its rounds. Equipment:
; grenades (up to FRAG_MAX / PGREN_MAX), overshield, camo, health pack.
do_pickups:
        cpx #2
        bcs @scan
        lda #$FF
        sta pickup_hint,x
@scan:  ldy #MAX_ITEMS-1
@l:     lda it_x,y           ; (cheapest reject first: 15 cycles a slot)
        cmp a_xh,x
        beq @cx
@n:     dey
        bpl @l
        rts
@cx:    lda it_y,y
        cmp a_yh,x
        bne @n
        lda it_tmr,y
        bne @n
        lda it_id,y
        bmi @n               ; empty slot
        sty tmp5
        jsr take_item
        ldx cur
        ldy tmp5
        jmp @n

.assert a_res1 = a_res0 + MAX_ACT, lderror, "a_res1 must follow a_res0"

; Item tmp5 (= Y) under actor X.
take_item:
        lda it_id,y
        cmp #ITEM_FRAG
        bcc @weap
        jmp equip
@weap:  sta tmp3
        jsr offer            ; tmp6 / tmp7 = magazine / reserve the item holds
        lda tmp3
        cmp a_w0,x
        beq @ammo
        lda aw_on            ; All Weapons: rounds go to the arsenal
        beq @std
        cpx #2
        bcs @std
        lda a_flags,x
        and #AF_HUMAN
        beq @std
        jmp aw_take
@std:   lda tmp3
        cmp a_w1,x
        bne @new
        txa                  ; second slot: a_res1 = a_res0 + MAX_ACT
        clc
        adc #MAX_ACT
        tax
@ammo:  ; carried: its rounds go to that slot's reserve (batteries can't be shared)
        ldy tmp3
        lda wp_energy,y
        bne @no
        jsr aw_pickcap       ; arsenal must fit the same byte in hand/hidden
        lda a_res0,x
        cmp tmp2
        bcs @no              ; full: leave it on the ground
        lda tmp6
        clc
        adc tmp7
        bcc :+
        lda #255
:       beq @no              ; empty weapon
        clc
        adc a_res0,x
        bcs @cap
        cmp tmp2
        bcc @set
@cap:   lda tmp2
@set:   sta a_res0,x
        ldx cur
        jmp taken
@no:    ldx cur
        rts
@new:   lda a_w1,x
        cmp #W_NONE
        beq @slot1
        ; both slots full: humans hold Select, bots take better weapons
        lda a_flags,x
        and #AF_HUMAN
        beq @botpick
        lda a_inp,x
        and #INP_PICKUP
        bne @swap
        lda tmp3             ; "hold Select to pick up" prompt for the HUD
        sta pickup_hint,x
        rts
@botpick:
        ldy tmp3
        lda wp_prio,y
        ldy a_w0,x
        cmp wp_prio,y
        beq @r
        bcs @swap
@r:     rts
@swap:  jsr consume          ; map spawn starts its timer / drop slot frees
        lda a_mag0,x         ; the weapon in hand goes down with its rounds
        clc
        adc a_res0,x
        bcc :+
        lda #255
:       ldy a_w0,x
        jsr drop_weapon
        ldx cur
        lda tmp3
        sta a_w0,x
        lda tmp6
        sta a_mag0,x
        lda tmp7
        sta a_res0,x
        lda #0
        sta a_reload,x
        sta a_charge,x
        sta a_zoom,x
        lda #12
        sta a_cool,x
        lda #$80             ; humans: release Select before swapping again
        sta a_stimer,x
        lda #0               ; stop scanning: the dropped weapon lies here now
        sta tmp5
        jmp pk_sound
@slot1: lda tmp3
        sta a_w1,x
        lda tmp6
        sta a_mag1,x
        lda tmp7
        sta a_res1,x
        jsr switch_weapon    ; the new weapon comes up (CE)
        jmp taken

; All Weapons: a weapon item under human X adds its rounds to the arsenal
; (up to a full magazine + the CE max reserve; batteries up to full).
aw_take:
        jsr aw_base
        ldy tmp3
        jsr aw_index
        ; Offer may itself exceed255. Sum needs ten bits until clamped.
        lda tmp6
        clc
        adc tmp7
        sta tmp6
        lda #0
        adc #0
        sta tmp7
        jsr aw_load
        php
        clc
        adc tmp6
        sta tmp6
        pla                  ; saved old high bit; PLA/AND preserve low-sum C
        and #1
        adc tmp7
        sta tmp7
        tya
        pha
        ldy tmp3
        lda wp_mag,y
        clc
        adc wp_resmax,y
        sta tmp2
        lda #0
        adc #0
        sta tmp4             ; aw_base's offset no longer needed
        pla
        tay
        lda tmp7
        cmp tmp4
        bcc @sum
        bne @cap
        lda tmp6
        cmp tmp2
        bcc @sum
@cap:   lda tmp2
        sta tmp6
        lda tmp4
        sta tmp7
@sum:   jsr aw_load
        sta tmp2
        lda #0
        adc #0
        cmp tmp7
        bne @set
        lda tmp2
        cmp tmp6
        beq @no              ; full/empty offer: do not consume
@set:   lsr tmp7
        lda tmp6
        jsr aw_store
        jmp taken
@no:    rts

; Rounds held by item tmp5 (weapon tmp3) -> tmp6 magazine, tmp7 reserve.
; Map spawns: a full magazine + the CE pickup reserve; drops: what they carry.
offer:  ldy tmp3
        lda wp_mag,y
        sta tmp6
        lda wp_pickres,y
        sta tmp7
        ldy tmp5
        cpy #ITEM_DROP0
        bcc @r
        lda it_drop-ITEM_DROP0,y
        ldy tmp3
        cmp wp_mag,y
        bcs @full
        sta tmp6
        lda #0
        sta tmp7
@r:     rts
@full:  sbc wp_mag,y         ; C set
        sta tmp7
        rts

; Item tmp5 leaves the ground: map spawns respawn after it_resp seconds (CE
; spawn time), dropped weapons are gone.
consume:
        ldy tmp5
        cpy #ITEM_DROP0
        bcs @drop
        lda it_resp,y
        bne @t
        lda #30
@t:     sta it_tmr,y
        rts
@drop:  lda #ITEM_EMPTY
        sta it_id,y
        rts

equip:  cmp #ITEM_FRAG
        bne @pg
        lda a_frag,x
        cmp #FRAG_MAX
        bcs pk_rts
        adc #GREN_PICKUP
        sta a_frag,x
        jmp taken
@pg:    cmp #ITEM_PLASMA
        bne @os
        lda a_plas,x
        cmp #PGREN_MAX
        bcs pk_rts
        adc #GREN_PICKUP
        sta a_plas,x
        jmp taken
@os:    cmp #ITEM_OVERSHIELD
        bne @cm
        lda a_sh,x
        cmp #OVERSHIELD_MAX
        bcs pk_rts
        lda #OVERSHIELD_MAX
        sta a_sh,x
        jmp taken
@cm:    cmp #ITEM_CAMO
        bne @hp
        lda #169             ; CE camo: 1350 ticks (8-tick units)
        sta a_pow,x
        lda a_flags,x
        ora #AF_CAMO
        sta a_flags,x
        jmp taken
@hp:    cmp #ITEM_HEALTH
        bne pk_rts
        lda a_hp,x
        cmp hp_max
        bcs pk_rts
        lda hp_max
        sta a_hp,x
        ; fall through
taken:  jsr consume
pk_sound:
        cpx #2
        bcs pk_rts
        lda #SFX_PICKUP
        jmp sfx_play
pk_rts: rts

; Weapon Y with A rounds goes down in actor X's cell, in a free drop slot or
; else the one closest to vanishing. Keeps tmp3, tmp5-tmp7.
drop_weapon:
        sta tmp0
        sty tmp1
        txa
        pha                  ; allocation also checks the corpse in a drop slot
        lda #$FF
        sta tmp2
        ldy #MAX_ITEMS-1
@f:     tya
        sec
        sbc #ITEM_DROP0
        tax
        lda it_id,y
        bpl @weapon
        lda corpse_age,x
        beq @use             ; neither a weapon nor an unexpired corpse
        bne @age
@weapon:
        lda it_resp,y
@age:
        cmp tmp2
        bcs @nx
        sta tmp2
        sty tmp4
@nx:    dey
        cpy #ITEM_DROP0
        bcs @f
        ldy tmp4
@use:   tya
        sec
        sbc #ITEM_DROP0
        tax
        lda #0
        sta corpse_age,x
        tya
        ldx #MAX_ACT-1
:       cmp body_gun,x
        bne :+
        lda #$FF
        sta body_gun,x
        tya
:       dex
        bpl :--
        pla
        tax
        lda tmp1
        sta it_id,y
        lda a_xh,x
        sta it_x,y
        lda a_yh,x
        sta it_y,y
        lda #DROP_LIFE
        sta it_resp,y
        lda #0
        sta it_tmr,y
        lda tmp0
        sta it_drop-ITEM_DROP0,y
        rts

; Actor X just died: CE drops the weapon in hand with its rounds (once:
; a_w0 = W_NONE until the respawn loadout).
drop_dead:
        cpx #2
        bcs @b
        lda #$FF
        sta pickup_hint,x
@b:     lda a_mag0,x
        clc
        adc a_res0,x
        bcc :+
        lda #255
:       ldy a_w0,x
        cpy #10
        bcs @nw
        jsr drop_weapon
        ldx cur
        tya                  ; the body keeps its gun beside it (oam.s draws
        sta body_gun,x       ; them as one: no extra sprites on the line)
        sec
        sbc #ITEM_DROP0
        tay
        lda a_xl,x
        and #$C0
        lsr a
        lsr a
        lsr a
        sta tmp0
        lda a_yl,x
        and #$C0
        lsr a
        ora tmp0
        sta tmp0
        txa
        ora tmp0
        sta corpse_owner,y
.ifdef TERRAIN_GAME
        lda a_floor,x
        sta corpse_floor,y
.endif
        lda #BODY_LIFE
        sta corpse_age,y
@nw:    ldx cur
        lda #W_NONE
        sta a_w0,x
        rts

; ---------------------------------------------------------------------------
; Respawn actor X at the best of a few random spawn points (farthest from
; the nearest living enemy), team spawns preferred in team games.
respawn:
        ldx cur              ; the live actor detaches; the recent corpse record remains
        lda #$FF
        sta body_gun,x
        lda #0
        sta bestd
        lda #$FF
        sta best
        lda #6
        sta tmp7             ; candidates
@cand:  jsr rand8
        ldx spawn_n
        beq @none
@mod:   cmp spawn_n
        bcc @ok
        sbc spawn_n
        jmp @mod
@ok:    tay
        ldx cur
        lda gm_teams
        beq @any
        lda sp_team,y
        cmp #2
        beq @any
        cmp a_team,x
        bne @skip
@any:   sty tmp6
        jsr nearest_enemy_dist
        cmp bestd
        bcc @skip
        sta bestd
        lda tmp6
        sta best
@skip:  dec tmp7
        bne @cand
        ldy best
        cpy #$FF
        bne @place
        ldy #0
@place: ldx cur
        lda sp_x,y
        sta a_xh,x
        lda sp_y,y
        sta a_yh,x
        lda #$80
        sta a_xl,x
        sta a_yl,x
        lda sp_ang,y
        sta a_ang,x
@none:  ldx cur
        jsr give_loadout
.ifdef TERRAIN_GAME
        jsr terrain_actor_spawn
.endif
        lda a_flags,x
        ora #AF_ALIVE
        and #<~(AF_FLASH|AF_CAMO)
        sta a_flags,x
        lda #0
        sta a_carry,x
        sta a_ai,x
        rts

; Chebyshev distance (cells) from spawn tmp6 to the nearest living enemy of cur
nearest_enemy_dist:
        lda #255
        sta tmp4
        ldy tmp6
        lda sp_x,y
        sta tmp2
        lda sp_y,y
        sta tmp3
        ldx #0
@l:     cpx cur
        beq @n
        lda a_flags,x
        bpl @n
        lda gm_teams
        beq @e
        ldy cur
        lda a_team,x
        cmp a_team,y
        beq @n
@e:     lda a_xh,x
        sec
        sbc tmp2
        bcs @px
        eor #$FF
        adc #1
@px:    sta tmp5
        lda a_yh,x
        sec
        sbc tmp3
        bcs @py
        eor #$FF
        adc #1
@py:    cmp tmp5
        bcs @mx
        lda tmp5
@mx:    cmp tmp4
        bcs @n
        sta tmp4
@n:     inx
        cpx #MAX_ACT
        bne @l
        lda tmp4
        rts
