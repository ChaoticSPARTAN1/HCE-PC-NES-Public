; Bot AI (BANK03): produces a_inp / a_turn / a_strafe for actors 2-7 each tick.
.include "../core/defs.inc"
.include "../core/engine.inc"
.include "game.inc"
.include "items.inc"
.include "weapon_stats.inc"

.import los_actors, actor_rel, atan2, dist16, trace_dir, rand8, solid_at, mul8
.importzp r_dx, r_dy, r_ang, t_x, t_y
.ifdef TERRAIN_GAME
.import rotate_rel
.importzp r_depth
.endif
.import a_inp, a_turn, a_strafe
.import ball_x, ball_y, hill_x, hill_y, flag_pos, nav_target
.importzp nav_sx, nav_sy, nav_gx, nav_gy, nav_home
.importzp init_skill
.import hp_max
.export bots_think, bot_reset, b_tdist

INP_FIRE   = $80
INP_MELEE  = $40
INP_GREN   = $20
INP_SWITCH = $10
INP_RELOAD = $08
INP_PICKUP = $04
INP_FWD    = $02
INP_BACK   = $01

AI_SEE     = $80       ; target visible
AI_TRIG    = $40       ; trigger state for semi-autos

.segment "ZEROPAGE"
bi:     .res 1
navok:  .res 1         ; 0: the last cell_goal got a nav waypoint
want:   .res 1         ; desired facing
inp:    .res 1
lj:     .res 1
lbest:  .res 1

.segment "WBSS"
b_tang:  .res MAX_ACT  ; angle to target at last look
b_tdist: .res MAX_ACT  ; distance to target (1/16 cell)
b_err:   .res MAX_ACT  ; current aim error
b_strafe:.res MAX_ACT  ; strafe timer (bit 7 = direction)
b_dir:   .res MAX_ACT  ; detour offset while steering around walls
b_dtmr:  .res MAX_ACT
; Only actors 2..MAX_ACT-1 use these arrays; index with actor-2 to fit WRAM.
b_lx:    .res MAX_ACT-2 ; last cell for stuck detection (both axes, not a hash)
b_ly:    .res MAX_ACT-2
b_stuck: .res MAX_ACT
b_goal:  .res MAX_ACT  ; roaming goal: actor, or $80 | item slot
b_want:  .res MAX_ACT  ; last planned heading
b_home:  .res MAX_ACT  ; unstick timer: head for the own nav node first

.segment "BANK03"

; per skill: turn rate, aim error range, reaction (think period mask)
sk_turn:  .byte 3, 4, 5, 7
sk_err:   .byte 15, 9, 5, 2
sk_fire:  .byte 10, 8, 7, 5    ; fire when |aim diff| below this

bot_reset:
        ldx #MAX_ACT-1
        lda #0
@l:     sta b_dir,x
        sta b_home,x
        sta b_dtmr,x
        sta b_stuck,x
        sta b_strafe,x
        sta b_err,x
        dex
        bpl @l
        rts

bots_think:
        ldx #2
@b:     stx bi
        lda a_flags,x
        and #AF_INGAME|AF_HUMAN
        cmp #AF_INGAME
        bne @n
        lda a_flags,x
        bpl @dead
        jsr think
        jmp @n
@dead:  lda #0
        sta a_inp,x
@n:     ldx bi
        inx
        cpx #MAX_ACT
        bne @b
        rts

think:
        lda #0
        sta inp
        sta a_strafe,x
        ; Stagger perception; movement, tracking and weapons still run every
        ; world tick. Native source-solid queries have a 16-tick cadence.
        txa
        clc
        adc tick_count
.ifdef TERRAIN_GAME
        and #15
.else
        and #7
.endif
        bne @nolook
        jsr look
        ldx bi
@nolook:
        lda a_ai,x
        bmi @fight
        jmp roam
@fight: ; keep tracking the target: fresh angle while it lives
        ldy a_tgt,x
        lda a_flags,y
        bmi @alive
        lda #0
        sta a_ai,x
        jmp roam
@alive: txa                  ; refresh the aim every other tick
        eor tick_count
        and #1
        bne @lost
        jsr actor_rel
        bcs @lost
        jsr atan2
        ldx bi
        sta b_tang,x
        jsr dist16
        ldx bi
        sta b_tdist,x
@lost:  lda b_tang,x
        clc
        adc b_err,x
        sta want
        jsr turn_to          ; A = |diff| afterwards
        ldy init_skill
        cmp sk_fire,y
        bcs @nofire
        ; only inside the weapon's CE auto-aim range (where a player's
        ; reticle would turn red), not from across the map
        jsr in_range
        bcs @nofire
        ; fire (semi-autos: alternate the trigger)
        lda a_ai,x
        eor #AI_TRIG
        sta a_ai,x
        ldy a_w0,x
        cpy #W_AR
        beq @hold
        cpy #W_PRIFLE
        beq @hold
        cpy #W_NEEDLER
        beq @hold
        cpy #W_FLAME
        beq @hold
        and #AI_TRIG
        beq @nofire
@hold:  lda inp
        ora #INP_FIRE
        sta inp
@nofire:
        ; range keeping: close in when far, back off when close
        lda b_tdist,x
        cmp #96
        bcc @close
        lda inp
        ora #INP_FWD
        sta inp
        jmp @strafe
@close: cmp #24
        bcs @strafe
        ; point blank: melee
        cmp #14
        bcs @back
        lda inp
        ora #INP_MELEE
        sta inp
        jmp @strafe
@back:  lda inp
        ora #INP_BACK
        sta inp
@strafe:
        dec b_strafe,x
        lda b_strafe,x
        and #$3F
        bne @sd
        jsr rand8
        ldx bi
        and #$9F             ; random direction bit + 0-31 ticks
        ora #$10
        sta b_strafe,x
@sd:    lda b_strafe,x
        bmi @sl
        lda #1
        bne @ss
@sl:    lda #$FF
@ss:    sta a_strafe,x
        ; grenade now and then at mid range
        lda b_tdist,x
        cmp #48
        bcc @ng
        cmp #128
        bcs @ng
        lda a_frag,x
        ora a_plas,x
        beq @ng
        jsr rand8
        ldx bi
        cmp #6
        bcs @ng
        lda inp
        ora #INP_GREN
        sta inp
@ng:    jmp finish

; C clear when the target (b_tdist, 1/16 cell) is within a quarter of the held
; weapon's auto-aim range: WS_AIMRANGE / 4 world units x map_cpu16.
in_range:
        ldy a_w0,x
        cpy #10
        bcs @ok
        lda bt_aimr,y        ; a quarter of the CE auto-aim range: bots only
        lsr a                ; open fire at distances where you can see them
        lsr a
        ldy map_cpu16
        jsr mul8
        ldx bi
        lda m_hi
        bne @ok              ; beyond 16 cells: everything visible is in range
        lda m_lo
        cmp b_tdist,x
        bcc @far
@ok:    clc
        rts
@far:   sec
        rts

bt_aimr: .byte WS_AIMRANGE

; Pick the nearest visible enemy.
look:
        lda #$FF
        sta lbest             ; best distance
        lda #$FF
        sta a_tgt,x
.ifdef TERRAIN_GAME
        jsr native_look_candidates
.else
        ldy #0
@l:     sty lj
        cpy bi
        beq @n
        lda a_flags,y
        bpl @n
        and #AF_CAMO
        beq @vis
        jsr rand8            ; camo: usually unseen
        cmp #40
        bcs @n
@vis:   lda gm_teams
        beq @en
        ldx bi
        ldy lj
        lda a_team,x
        cmp a_team,y
        beq @n
@en:    ldx bi
        ldy lj
        ; cheap rejects first: within 12 cells and inside a 180 degree view
        lda a_xh,y
        sec
        sbc a_xh,x
        bcs @dx
        eor #$FF
        adc #1
@dx:    cmp #12
        bcs @n
        lda a_yh,y
        sec
        sbc a_yh,x
        bcs @dy
        eor #$FF
        adc #1
@dy:    cmp #12
        bcs @n
        jsr los_actors
        bcs @n
        cmp lbest
        bcs @n
        sta lbest
        ldx bi
        lda lj
        sta a_tgt,x
        lda r_ang
        sta b_tang,x
        lda lbest
        sta b_tdist,x
@n:     ldy lj
        iny
        cpy #MAX_ACT
        bne @l
.endif
        ldx bi
        lda a_tgt,x
        cmp #$FF
        beq @none
        lda a_ai,x
        bmi @keep
        ; new target: fresh aim error, -8..7 >> skill
        jsr rand8
        ldx bi
        and #$0F
        sec
        sbc #8
        ldy init_skill
        beq @e
@sh:    cmp #$80
        ror a
        dey
        bne @sh
@e:     sta b_err,x
        lda a_ai,x
        ora #AI_SEE
        sta a_ai,x
@keep:  rts
@none:  lda a_ai,x
        and #<~AI_SEE
        sta a_ai,x
        rts

.ifdef TERRAIN_GAME
; navok and want are idle until look returns. Sample camouflage once in the
; usual actor order, then trace eligible enemies in increasing distance order.
native_look_candidates:
        lda #0
        sta navok
        ldy #0
@eligible:
        sty lj
        cpy bi
        beq @next
        lda a_flags,y
        bpl @next
        and #AF_CAMO
        beq @team
        jsr rand8
        cmp #40
        bcs @next
@team:  lda gm_teams
        beq @distance
        ldx bi
        ldy lj
        lda a_team,x
        cmp a_team,y
        beq @next
@distance:
        ldx bi
        ldy lj
        lda a_xh,y
        sec
        sbc a_xh,x
        bcs :+
        eor #255
        adc #1
:       cmp #12
        bcs @next
        lda a_yh,y
        sec
        sbc a_yh,x
        bcs :+
        eor #255
        adc #1
:       cmp #12
        bcs @next
        ; The native perception cone is the forward half-plane. An enemy
        ; behind the observer should neither be detected nor traced.
        jsr actor_rel
        bcs @next
        ldx bi
        lda a_ang,x
        sta r_ang
        jsr rotate_rel
        lda r_depth+1
        bmi @next
        ora r_depth
        beq @next
        ldy lj
        lda native_actor_bits,y
        ora navok
        sta navok
@next:  ldy lj
        iny
        cpy #MAX_ACT
        bne @eligible
@search:
        lda #255
        sta lbest
        sta want
        ldy #0
@nearest:
        sty lj
        lda native_actor_bits,y
        and navok
        beq @advance
        ldx bi
        jsr actor_rel
        bcs @advance
        jsr dist16
        cmp lbest
        bcs @advance
        sta lbest
        lda lj
        sta want
@advance:
        ldy lj
        iny
        cpy #MAX_ACT
        bne @nearest
        ldy want
        cpy #255
        beq @done
        ldx bi
        jsr los_actors
        bcs @hidden
        ldx bi
        sta b_tdist,x
        lda want
        sta a_tgt,x
        lda r_ang
        sta b_tang,x
@done:  rts
@hidden:
        ldy want
        lda native_actor_bits,y
        eor #255
        and navok
        sta navok
        jmp @search
native_actor_bits:
        .byte 1,2,4,8,16,32,64,128
.endif

; Turn toward `want` at the skill's rate. Returns A = |remaining diff|.
turn_to:
        lda want
        sec
        sbc a_ang,x
        sta tmp0
        bmi @neg
        ldy init_skill
        cmp sk_turn,y
        bcc @set
        lda sk_turn,y
        jmp @set
@neg:   eor #$FF
        clc
        adc #1
        ldy init_skill
        cmp sk_turn,y
        bcc @n2
        lda sk_turn,y
@n2:    eor #$FF
        clc
        adc #1
@set:   sta a_turn,x
        lda tmp0
        bpl @r
        eor #$FF
        clc
        adc #1
@r:     rts

; ---------------------------------------------------------------------------
; No target in sight: head for the objective / an enemy, steering around walls.
roam:
        ; re-plan every 4th tick (staggered); in between keep the last heading
        txa
        eor tick_count
        and #3
        beq @plan
        lda b_want,x
        sta want
        jsr turn_to
        jsr move_ok
        bcs @rf
        lda inp
        ora #INP_FWD
        sta inp
@rf:    jmp finish
@plan:  lda #1
        sta navok
        jsr goal_angle       ; -> want (or C set = wander)
        bcc @have
        lda a_ang,x
        sta want
@have:  lda navok
        bne @local
        lda #0               ; nav waypoint: straight-line reachable, steer at it
        sta b_dir,x
        sta b_dtmr,x
        jmp @go
@local: ; steer: probe ahead along want+detour, try alternatives if blocked
        lda b_dtmr,x
        beq @nod
        dec b_dtmr,x
        jmp @probe
@nod:   lda #0
        sta b_dir,x
@probe: lda want
        clc
        adc b_dir,x
        jsr clear_ahead
        bcc @go
        ; blocked: try +-32, +-64, +-96
        ldy #0
@alt:   lda alt_dirs,y
        sta tmp4
        lda want
        clc
        adc tmp4
        sty tmp5
        jsr clear_ahead
        ldy tmp5
        bcc @found
        iny
        cpy #6
        bne @alt
        lda #128
        sta tmp4
@found: lda tmp4
        sta b_dir,x
        lda #20
        sta b_dtmr,x
@go:    lda want
        clc
        adc b_dir,x
        sta want
        sta b_want,x
        jsr turn_to
        jsr move_ok
        bcs @nomove
        lda inp
        ora #INP_FWD
        sta inp
@nomove:
        ; Same cell for 45 plans (~6 s). An XOR aliases diagonal motion
        ; and transposed cells, falsely restarting home recovery mid-route.
        lda a_xh,x
        cmp b_lx-2,x
        bne @moved
        lda a_yh,x
        cmp b_ly-2,x
        bne @moved
        inc b_stuck,x
        lda b_stuck,x
        cmp #45
        bcc @fin
        lda #12              ; 12 plans (1.5 s): back to the own nav node
        sta b_home,x
        jsr rand8            ; (no nav data: random detour)
        ldx bi
        and #$C0
        ora #$20
        sta b_dir,x
        lda #40
        sta b_dtmr,x
@moved: lda a_xh,x
        sta b_lx-2,x
        lda a_yh,x
        sta b_ly-2,x
        lda #0
        sta b_stuck,x
@fin:   jmp finish

alt_dirs: .byte 32, $E0, 64, $C0, 96, $A0

; A = |heading error| -> C clear when the bot may walk on: within 40, or 12
; while heading for a pickup (so it doesn't orbit a target cell).
move_ok:
        ldy b_goal,x
        bmi @it
        cmp #40
        rts
@it:    cmp #12
        rts

; C clear when ~1 cell ahead along angle A is open (actor bi).
clear_ahead:
        pha
        lda a_xl,x
        sta t_x
        lda a_xh,x
        sta t_x+1
        lda a_yl,x
        sta t_y
        lda a_yh,x
        sta t_y+1
        pla
        stx tmp6
        ldx #4
        jsr trace_dir
        ldx tmp6
        cmp #16              ; trace_dir returns 16 (4 quarter steps) when open
        bcs @open
        sec
        rts
@open:  clc
        rts

; Desired heading toward the game objective or an enemy. C set = none.
goal_angle:
        lda gm_type
        cmp #GT_ODDBALL
        bne @nob
        lda ball_x
        cmp #$FF
        beq @enemy
        ldy ball_y
        jmp cell_goal
@nob:   cmp #GT_KOTH
        bne @noh
        lda hill_x
        cmp #$FF
        beq @enemy
        ldy hill_y
        jmp cell_goal
@noh:   cmp #GT_CTF
        bne @enemy
        ; CTF: carry home, else go for the enemy flag
        lda a_team,x
        ldy a_carry,x
        beq @get
        asl a
        tay
        lda flag_pos,y
        pha
        lda flag_pos+1,y
        tay
        pla
        jmp cell_goal
@get:   eor #1
        asl a
        tay
        lda flag_pos,y
        pha
        lda flag_pos+1,y
        tay
        pla
        jmp cell_goal
@enemy: ; roam toward a pickup worth having nearby, else a chosen enemy;
        ; re-picked every 128 ticks (on one of this bot's plan ticks)
        txa
        asl a
        asl a
        sta tmp0
        lda tick_count
        lsr a
        lsr a
        and #$1F
        cmp tmp0
        bne @have
        lda b_goal,x         ; still after the same item after 128 ticks:
        bpl @pick            ; probably no way there, chase an enemy this round
        and #$7F
        tay
        lda it_tmr,y
        bne @pick
        lda it_id,y
        bpl @rnd
@pick:  jsr want_item        ; C clear: b_goal = $80 | item slot
        bcc @have
@rnd:   jsr rand8
        ldx bi
        and #7
        sta b_goal,x
@have:  ldy b_goal,x
        bmi @item
        cpy bi
        bne :+
        jmp @none
:
        cpy #MAX_ACT
        bcc :+
        jmp @none
:
        lda a_flags,y
        bmi :+
        jmp @none
:
        lda gm_teams
        beq @ok
        lda a_team,x
        cmp a_team,y
        bne :+
        jmp @none
:
@ok:    lda a_xh,y
        pha
        lda a_yh,y
        tay
        pla
        jmp cell_goal
@item:  tya                  ; walk to the item until it's taken / gone
        and #$7F
        tay
        lda it_tmr,y
        bne @gone
        lda it_id,y
        bmi @gone
        sty tmp4
        lda it_x,y           ; within 2 cells: straight at the cell centre
        sec
        sbc a_xh,x
        clc
        adc #2
        cmp #5
        bcs @far
        lda it_y,y
        sec
        sbc a_yh,x
        clc
        adc #2
        cmp #5
        bcs @far
        lda #$80
        sec
        sbc a_xl,x
        sta tmp0
        lda it_x,y
        sbc a_xh,x
        jsr sub16
        sta r_dx
        lda tmp2
        sta r_dx+1
        ldy tmp4
        lda #$80
        sec
        sbc a_yl,x
        sta tmp0
        lda it_y,y
        sbc a_yh,x
        jsr sub16
        sta r_dy
        lda tmp2
        sta r_dy+1
        jsr atan2
        ldx bi
        sta want
        clc
        rts
@far:   lda it_x,y           ; else route there like any other goal
        pha
        lda it_y,y
        tay
        pla
        jmp cell_goal
@gone:  lda #0
        sta b_goal,x
        jmp @pick
@none:  sec
        rts

; Nearest pickup within 8 cells that bot X would take (same rules as the
; pickup code: better weapon by bp_prio, missing grenades, powerups, health
; when hurt). C clear: b_goal = $80 | slot.
want_item:
        lda #9
        sta lbest            ; best distance
        lda #$FF
        sta tmp1             ; best slot
        ldy #MAX_ITEMS-1
@l:     lda it_tmr,y
        bne @n
        lda it_id,y
        bmi @n
        sta tmp2
        lda it_x,y
        sec
        sbc a_xh,x
        bcs @px
        eor #$FF
        adc #1
@px:    sta tmp0
        lda it_y,y
        sec
        sbc a_yh,x
        bcs @py
        eor #$FF
        adc #1
@py:    cmp tmp0
        bcs @mx
        lda tmp0
@mx:    cmp lbest
        bcs @n
        sta tmp3
        jsr item_wanted
        bcs @n
        lda tmp3
        sta lbest
        sty tmp1
@n:     dey
        bpl @l
        lda tmp1
        bmi @no
        ora #$80
        sta b_goal,x
        clc
        rts
@no:    sec
        rts

; C clear when bot X would pick up item id tmp2. Keeps X, Y.
item_wanted:
        lda tmp2
        cmp #ITEM_FRAG
        bcs @eq
        cmp a_w0,x
        beq @no
        cmp a_w1,x
        beq @no
        lda a_w1,x
        cmp #W_NONE
        beq @yes
        sty tmp4
        ldy tmp2
        lda bp_prio,y
        ldy a_w0,x
        cmp bp_prio,y
        ldy tmp4
        beq @no
        bcs @yes
@no:    sec
        rts
@yes:   clc
        rts
@eq:    bne @pg
        lda a_frag,x
        beq @yes
        bne @no
@pg:    cmp #ITEM_PLASMA
        bne @os
        lda a_plas,x
        beq @yes
        bne @no
@os:    cmp #ITEM_OVERSHIELD
        bne @cm
        lda a_sh,x
        cmp #SHIELD_MAX+1    ; not overshielded yet
        rts
@cm:    cmp #ITEM_CAMO
        bne @hp
        lda a_flags,x
        and #AF_CAMO
        cmp #1
        rts
@hp:    cmp #ITEM_HEALTH
        bne @no
        lda a_hp,x
        cmp hp_max
        rts

; A:tmp0 = signed 8.8 delta (|A| < 8) -> A = low byte in 1/16 cell, tmp2 = sign
sub16:  sta tmp1
        asl a
        asl a
        asl a
        asl a
        sta tmp3
        lda tmp0
        lsr a
        lsr a
        lsr a
        lsr a
        ora tmp3
        ldy #0
        bit tmp1
        bpl @p
        dey
@p:     sty tmp2
        rts

; bot weapon preference (copy of logic.s wp_prio, which lives in BANK01)
bp_prio: .byte 3, 4, 8, 9, 6, 2, 4, 5, 7, 9

; A = goal cell x, Y = goal cell y -> want = angle from actor bi; C clear.
cell_goal:
        ; route through the waypoint graph: next waypoint instead of the goal
        ; (while unsticking: the bot's own node first)
        sta nav_gx
        sty nav_gy
        lda a_xh,x
        sta nav_sx
        lda a_yh,x
        sta nav_sy
        lda b_home,x
        sta nav_home
        beq :+
        dec b_home,x
:       jsr nav_target
        lda #0
        rol a
        sta navok            ; 0 = waypoint from the nav data
        ldx bi
        lda nav_home
        beq @nh
        lda nav_gx           ; already on my node's cell: unstick done
        cmp a_xh,x
        bne @nh
        lda nav_gy
        cmp a_yh,x
        bne @nh
        lda #0
        sta b_home,x
@nh:
        lda nav_gx
        ldy nav_gy
        sty tmp5
        sec
        sbc a_xh,x
        jsr clamp16
        sta r_dx
        lda tmp2
        sta r_dx+1
        lda tmp5
        sec
        sbc a_yh,x
        jsr clamp16
        sta r_dy
        lda tmp2
        sta r_dy+1
        jsr atan2
        ldx bi
        sta want
        clc
        rts

; A = signed cell delta -> A = clamped delta*16 (1/16 cell, |v| <= 240), tmp2 sign
clamp16:
        bmi @n
        cmp #15
        bcc @p
        lda #15
@p:     asl a
        asl a
        asl a
        asl a
        ldy #0
        sty tmp2
        rts
@n:     cmp #$F1
        bcs @q
        lda #$F1
@q:     asl a
        asl a
        asl a
        asl a
        ldy #$FF
        sty tmp2
        rts

finish:
        ldx bi
        ; reload when dry, switch if the other gun has more to give
        lda a_mag0,x
        bne @ok
        lda inp
        ora #INP_RELOAD
        sta inp
        lda a_res0,x
        bne @ok
        lda inp
        ora #INP_SWITCH
        sta inp
@ok:    lda inp
        sta a_inp,x
        rts
