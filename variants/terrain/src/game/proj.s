; Projectiles and explosions (BANK13), one call per 30 Hz tick.
.include "../core/defs.inc"
.include "../core/engine.inc"
.include "game.inc"
.include "ids.inc"
.include "weapon_stats.inc"

.import solid_at, damage, splash_at, proj_set_vel, atan2, mul8, dmc_play
.importzp r_dx, r_dy, dmg_amt, dmg_src, dmg_flags
.import a_needles, p_ang
.export proj_update

DF_PLASMA = $80
DF_DRAIN  = $40
DF_FLAME  = $10        ; fire (the victim's screen tints orange)
FL_SPENT  = $FE        ; p_tgt of a flame that has hit something: burns in place, harmless

.segment "ZEROPAGE"
pi:     .res 1
nx:     .res 2
ny:     .res 2

.segment "BANK13"

;                 RKT  BOLT NDL FRAG PGRN FUEL FLAME EXPL CHG  (CE tag values)
pr_dmg:    .byte PS_DMG
pr_splash: .byte PS_SPLASH          ; splash damage
pr_rad:    .byte PS_RAD             ; radius, 1/8 world unit

proj_update:
        ldx #0
@l:     stx pi
        lda p_type,x
        cmp #$FF
        beq @n
        jsr update_one
@n:     ldx pi
        inx
        cpx #MAX_PROJ
        bne @l
        rts

update_one:
        lda p_type,x
        cmp #P_EXPLODE
        bne @live
        lda p_vy,x           ; bounded unseen-presentation grace; no new RAM
        beq @expire
        dec p_vy,x
        lda p_vx,x           ; visible OAM was emitted at least once
        bne @fade
        lda p_life,x
        cmp #7
        bcc @r               ; keep a readable middle cloud until first shown
@fade:  dec p_life,x
        bne @r
@expire:lda #$FF
        sta p_type,x
@r:     rts
@live:  ; stuck plasma grenade rides its victim
        cmp #P_PGREN
        bne @nostick
        ldy p_tgt,x
        cpy #$FF
        beq @nostick
        lda a_xl,y
        sta p_xl,x
        lda a_xh,y
        sta p_xh,x
        lda a_yl,y
        sta p_yl,x
        lda a_yh,y
        sta p_yh,x
        jmp @life
@nostick:
        ; homing: needles and overcharged bolts turn toward their target
        cmp #P_NEEDLE
        beq @home
        cmp #P_CHARGED
        bne @move
@home:  ldy p_tgt,x
        cpy #$FF
        beq @move
        lda a_flags,y
        bpl @move
        jsr steer
        ldx pi
@move:  ; new position = pos + 2*v (v in 1/128 cell)
        lda p_vx,x
        jsr vel16
        lda p_xl,x
        clc
        adc tmp0
        sta nx
        lda p_xh,x
        adc tmp1
        sta nx+1
        lda p_vy,x
        jsr vel16
        lda p_yl,x
        clc
        adc tmp0
        sta ny
        lda p_yh,x
        adc tmp1
        sta ny+1
        lda nx+1
        ldy ny+1
        jsr solid_at
        cmp #0
        php
        ldx pi
        plp
        beq @free
        jmp hit_wall
@free:  lda nx
        sta p_xl,x
        lda nx+1
        sta p_xh,x
        lda ny
        sta p_yl,x
        lda ny+1
        sta p_yh,x
        jsr hit_actors
        ldx pi
        lda p_type,x
        cmp #$FF
        beq @done
        cmp #P_EXPLODE
        beq @done
@life:  dec p_life,x
        bne @done
        ; out of life: grenades and fuel rods explode, the rest fizzle
        lda p_type,x
        cmp #P_FRAG
        beq @boom
        cmp #P_PGREN
        beq @boom
        cmp #P_ROCKET
        beq @boom
        lda #$FF
        sta p_type,x
@done:  rts
@boom:  jmp explode

; A = signed velocity (1/128 cell) -> tmp1:tmp0 = 2*v as 8.8 signed
vel16:
        ldy #0
        asl a
        bcc @p
        dey
@p:     sta tmp0
        sty tmp1
        rts

; Turn projectile X up to 6 angle units toward actor Y.
steer:
        lda a_xl,y
        sec
        sbc p_xl,x
        sta tmp0
        lda a_xh,y
        sbc p_xh,x
        jsr to16
        bcs @r
        sta r_dx
        lda tmp2
        sta r_dx+1
        lda a_yl,y
        sec
        sbc p_yl,x
        sta tmp0
        lda a_yh,y
        sbc p_yh,x
        jsr to16
        bcs @r
        sta r_dy
        lda tmp2
        sta r_dy+1
        jsr atan2
        ldx pi
        sec
        sbc p_ang,x
        bmi @left
        cmp #6
        bcc @set
        lda #6
        bne @set
@left:  cmp #$FA
        bcs @set
        lda #$FA
@set:   clc
        adc p_ang,x
        sta p_ang,x
        ; speed = |velocity| (approx: max(|vx|,|vy|) + min/2... keep magnitude)
        lda p_vx,x
        bpl @a
        eor #$FF
        clc
        adc #1
@a:     sta tmp3
        lda p_vy,x
        bpl @b
        eor #$FF
        clc
        adc #1
@b:     cmp tmp3
        bcs @c
        lda tmp3
@c:     sta tmp7
        txa
        tay
        jmp proj_set_vel
@r:     rts

; A:tmp0 = 8.8 signed delta -> A = delta/16 (low), tmp2 = sign; C = beyond 15 cells
to16:   sta tmp1
        bmi @neg
        cmp #15
        bcs @oor
        lda #0
        sta tmp2
        beq @sh
@neg:   cmp #$F1
        bcc @oor
        lda #$FF
        sta tmp2
@sh:    lda tmp1
        asl a
        asl a
        asl a
        asl a
        sta tmp1
        lda tmp0
        lsr a
        lsr a
        lsr a
        lsr a
        ora tmp1
        clc
        rts
@oor:   sec
        rts

; Projectile X ran into a wall at (nx, ny).
hit_wall:
        lda p_type,x
        cmp #P_FRAG
        bne @nf
        ; bounce: flip the component(s) that hit, lose some speed
        lda nx+1
        ldy p_yh,x
        jsr solid_at
        cmp #0
        php
        ldx pi
        plp
        beq @xok
        lda p_vx,x
        jsr negh
        sta p_vx,x
@xok:   lda p_xh,x
        ldy ny+1
        jsr solid_at
        cmp #0
        php
        ldx pi
        plp
        beq @yok
        lda p_vy,x
        jsr negh
        sta p_vy,x
@yok:   jmp @tick
@nf:    cmp #P_FLAME
        bne @npg
        lda #0               ; flames splash on walls and burn out there (CE,
        sta p_vx,x           ; Marathon 2's _persistent burst)
        sta p_vy,x
        lda #FL_SPENT
        sta p_tgt,x
        rts
@npg:   cmp #P_PGREN
        bne @nn
        lda #0               ; plasma grenades stick to walls
        sta p_vx,x
        sta p_vy,x
@tick:  dec p_life,x
        bne @r
        jmp explode
@nn:    cmp #P_ROCKET
        beq @ex
        cmp #P_FUELROD
        beq @ex
        lda #$FF             ; bolts, needles, flame: gone
        sta p_type,x
@r:     rts
@ex:    jmp explode

; A = signed -> -(A*3/4)
negh:   eor #$FF
        clc
        adc #1
        cmp #$80
        ror a
        sta tmp0
        cmp #$80
        ror a
        clc
        adc tmp0
        rts

; Contact with actors (not the owner during its first ticks).
hit_actors:
        lda p_tgt,x          ; a flame that already hit something is harmless
        cmp #FL_SPENT
        bne :+
        rts
:       ldy #0
@l:     lda a_flags,y
        bpl @n
        tya
        cmp p_owner,x
        beq @n               ; never hit by your own projectile directly
   ; |dx|, |dy| < 2 * radius (1/256 cell)
        lda a_xl,y
        sec
        sbc p_xl,x
        sta tmp0
        lda a_xh,y
        sbc p_xh,x
        jsr near
        bcs @n
        lda a_yl,y
        sec
        sbc p_yl,x
        sta tmp0
        lda a_yh,y
        sbc p_yh,x
        jsr near
        bcs @n
        jmp contact
@n:     iny
        cpy #MAX_ACT
        bne @l
        rts

; A:tmp0 signed 8.8 -> C clear when |value| < 2*map_rad
near:   bmi @neg
        bne @far
        lda tmp0
        jmp @c
@neg:   cmp #$FF
        bne @far
        lda tmp0
        eor #$FF
        clc
        adc #1
@c:     lsr a
        cmp map_rad
        rts
@far:   sec
        rts

; Projectile X touched actor Y.
contact:
        lda p_owner,x
        sta dmg_src
        lda #0
        sta dmg_flags
        lda p_type,x
        cmp #P_ROCKET
        bne :+
        jmp @ex
:
        cmp #P_FUELROD
        bne :+
        jmp @ex
:
        cmp #P_FRAG
        bne :+
        rts                  ; frags roll past
:       cmp #P_PGREN
        bne @nb
        tya
        sta p_tgt,x          ; stuck!
        lda #PGREN_STUCK_LIFE
        sta p_life,x
        rts
@nb:    cmp #P_NEEDLE
        bne @nn
        tya
        tax
        lda a_needles,x
        and #7
        clc
        adc #1
        sta a_needles,x
        cmp #NEEDLE_SUPER_COUNT
        bcc @nd
        ; supercombine
        lda #0
        sta a_needles,x
        ldx pi
        jmp explode
@nd:    lda #NEEDLE_DMG
        pha
        lda a_needles,x
        ora #(((NEEDLE_FUSE+7)/8)*8)
        sta a_needles,x
        pla
        sta dmg_amt
        jsr damage
        ldx pi
        jmp @gone
@nn:    cmp #P_CHARGED
        bne @bolt
        lda #DF_DRAIN|DF_PLASMA
        sta dmg_flags
@bolt:  ldx pi
        lda p_type,x
        tax
        lda pr_dmg,x
        sta dmg_amt
        lda dmg_flags
        ora #DF_PLASMA
        sta dmg_flags
        ldx pi
        lda p_type,x
        cmp #P_FLAME
        bne @nf
        lda #DF_FLAME
        sta dmg_flags
@nf:    tya
        tax
        jsr damage
        ldx pi
        lda p_type,x
        cmp #P_FLAME
        bne @gone
        lda #0               ; Marathon 2: a flame burst damages once, then stops
        sta p_vx,x           ; and burns out where it hit
        sta p_vy,x
        lda #FL_SPENT
        sta p_tgt,x
        rts
@gone:  lda #$FF
        sta p_type,x
@r:     rts
@ex:    jmp explode

; Turn projectile X into an explosion with splash damage.
explode:
        lda p_type,x
        sta p_tgt,x          ; explosion keeps its source kind for size / colour
        tay
        lda pr_splash,y
        sta dmg_amt
        lda pr_rad,y
        sta tmp7
        cpy #P_NEEDLE
        bne :+
        lda #NEEDLE_SUPER_DMG
        sta dmg_amt
        lda #NEEDLE_SUPER_R8
        sta tmp7
:
        lda p_owner,x
        sta dmg_src
        lda #P_EXPLODE
        sta p_type,x
        lda #12              ; visible across slow render frames, ~0.4 s
        sta p_life,x
        lda #0
        sta p_vx,x           ; explosion-only: whether a picture emitted the FX
        lda #60
        sta p_vy,x           ; maximum two seconds; unseen FX cannot occupy a slot forever
        lda p_xl,x
        sta ptr1
        lda p_xh,x
        sta ptr1+1
        lda p_yl,x
        sta ptr2
        lda p_yh,x
        sta ptr2+1
        ; radius (1/8 unit) * cells16 per unit / 8 -> 1/16 cell
        lda tmp7
        ldy map_cpu16
        jsr mul8
        lda m_lo
        lsr m_hi
        ror a
        lsr m_hi
        ror a
        lsr m_hi
        ror a
        ldx m_hi
        beq @rok
        lda #255
@rok:   cmp #8
        bcs @rmin
        lda #8
@rmin:  jsr splash_at
        ldx pi
        ldy p_tgt,x
        cpy #P_PGREN
        bne :+
        lda #DMC_PLASMA_EXPL
        jmp dmc_play
:       cpy #P_NEEDLE
        bne :+
        lda #DMC_NEEDLER_EXPL
        jmp dmc_play
:
        lda #DMC_FRAG_EXPL
        jmp dmc_play
