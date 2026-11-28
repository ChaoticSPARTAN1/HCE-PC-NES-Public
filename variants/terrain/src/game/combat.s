; Combat core shared by weapons, projectiles and bots (fixed bank).
.include "../core/defs.inc"
.include "../core/engine.inc"
.include "game.inc"
.include "ids.inc"
.include "zapper.inc"

.import rumble_kick, fire_tint
.import sfx_play, dmc_play, dist16, gcos8, gsin8, mul8, rand8
.importzp r_dx, r_dy
.import a_needles, a_multi, a_mkc, a_spree, a_zoom
.import p_ang, cfg_respawn
.export damage, kill_actor, splash_at, spawn_proj, cell_value, drop_carried
.exportzp dmg_amt, dmg_src, dmg_flags

DF_PLASMA = $80        ; x1.5 against shields
DF_DRAIN  = $40        ; overcharged plasma: strip shields
DF_ASSASS = $20        ; melee from behind: kill
DF_FLAME  = $10        ; fire: the victim's screen tints orange (Marathon 2 _fade_orange)

.segment "ZEROPAGE"
dmg_amt:   .res 1
dmg_src:   .res 1
dmg_flags: .res 1
sp_t:      .res 1      ; splash radius (1/16 cell)

.segment "FIXED"

; Raw grid value at cell (A = x, Y = y)
cell_value:
        sta tmp0
        tya
        lsr a
        lsr a
        clc
        adc #>MAPGRID
        sta ptr0+1
        tya
        and #3
        lsr a
        ror a
        ror a
        ora tmp0
        sta ptr0
        ldy #0
        lda (ptr0),y
        rts

; Damage actor X by dmg_amt from dmg_src with dmg_flags. Preserves X.
damage:
        lda a_flags,x
        bmi :+
        rts                  ; (dead: nothing)
:       lda #$88             ; hit rumble (player 1)
        ldy #8
        jsr rumble_kick
        lda dmg_src
        sta a_last,x
        lda #0
        sta a_zoom,x         ; taking damage knocks you out of zoom
        lda #180
        sta a_shdelay,x      ; CE: 6 s before shields recharge
        lda #6
        sta a_hurt,x
        cpx #2
        bcs :+
        lda dmg_flags
        and #DF_FLAME
        beq :+
        lda #8               ; ~1/4 s of orange
        sta fire_tint,x
:       lda dmg_flags
        and #DF_ASSASS
        bne @kill
        lda dmg_flags
        and #DF_DRAIN
        beq @nodrain
        lda #0
        sta a_sh,x
@nodrain:
        lda a_sh,x
        beq @health
        ; shields absorb first (plasma does 1.5x to shields)
        lda dmg_amt
        bit dmg_flags
        bpl @np
        lsr a
        clc
        adc dmg_amt
        bcc @np
        lda #255
@np:    sta tmp0
        lda a_sh,x
        sec
        sbc tmp0
        bcc @broke
        sta a_sh,x
        cpx #2
        bcs @r
        lda #SFX_SHIELD_HIT
        jmp sfx_play
@broke: eor #$FF              ; overflow past the shield hits health
        clc
        adc #1
        sta dmg_amt
        lda #0
        sta a_sh,x
        cpx #2
        bcs @health
        txa
        pha
        lda #SFX_SHIELD_DEPLETED
        jsr sfx_play
        pla
        tax
@health:
        lda a_hp,x
        sec
        sbc dmg_amt
        bcc @kill
        beq @kill
        sta a_hp,x
@r:     rts
@kill:  ldy dmg_src
        jmp kill_actor

; Actor X killed by actor Y.
kill_actor:
        stx tmp4
        sty tmp5
        lda a_flags,x
        and #<~(AF_ALIVE|AF_FLASH|AF_CAMO|AF_ZOOM)
        sta a_flags,x
        lda #0
        sta a_hp,x
        sta a_sh,x
        sta a_needles,x
        sta a_spree,x
        lda cfg_respawn      ; "RESPAWN TIME" seconds -> ticks (0 = 1 s)
        bne @rt
        lda #1
@rt:    asl a                ; *30 = *32 - *2
        sta tmp0
        asl a
        asl a
        asl a
        asl a
        sec
        sbc tmp0
        bcs @rs
        lda #255
@rs:    sta a_resp,x
        inc a_deaths,x
        jsr drop_carried
        ldx tmp4
        ldy tmp5
        stx kill_msg+1
        sty kill_msg
        lda #120
        sta kill_msg_tmr
        cpy tmp4
        bne @other
        jmp @suicide
@other: lda gm_teams
        beq @credit
        lda a_team,x
        cmp a_team,y
        bne @credit
        jmp @betray
@credit:
        lda a_kills,y
        cmp #255
        beq @ks
        clc
        adc #1
        sta a_kills,y
@ks:    lda gm_type
        bne @ms              ; only Slayer scores kills
        lda a_score,y
        clc
        adc #1
        sta a_score,y
        lda gm_teams
        beq @ms
        ldx a_team,y
        inc team_score,x
@ms:    ; multi-kill: within 4 s of the previous kill
        ldx tmp5
        lda a_multi,x
        beq @first
        inc a_mkc,x
        jmp @mk
@first: lda #1
        sta a_mkc,x
@mk:    lda #120
        sta a_multi,x
        inc a_spree,x
        cpx #2
        bcs @done            ; announcer only for human players
        lda a_mkc,x
        cmp #2
        bne @m3
        lda #DMC_DOUBLE_KILL
        sta announce
        jmp @done
@m3:    cmp #3
        bne @m4
        lda #DMC_TRIPLE_KILL
        sta announce
        jmp @done
@m4:    bcc @sp
        lda #DMC_KILLTACULAR
        sta announce
        jmp @done
@sp:    lda a_spree,x
        cmp #5
        bne @done
        lda #DMC_KILLING_SPREE
        sta announce
        jmp @done
@betray:
@suicide:
        lda gm_type
        bne @done
        lda a_score,y
        beq @done
        sec
        sbc #1
        sta a_score,y
@done:  ldx tmp4
        rts

; Drop whatever actor X carries (flag/ball): handled by the game-type code,
; which watches a_carry; here we just clear it and leave a marker.
drop_carried:
        lda a_carry,x
        beq @r
        ora #$80             ; bit 7: dropped this tick at the actor's position
        sta a_carry,x
@r:     rts

; Splash damage centred on (ptr1 = x 8.8, ptr2 = y 8.8). A = radius in 1/16
; cells, dmg_amt/dmg_src set. Full damage inside half radius, half beyond.
splash_at:
        sta sp_t
        ldx #0
@a:     lda a_flags,x
        bpl @n
        lda a_xl,x
        sec
        sbc ptr1
        sta tmp0
        lda a_xh,x
        sbc ptr1+1
        jsr @to16
        bcs @n
        sta r_dx
        lda tmp2
        sta r_dx+1
        lda a_yl,x
        sec
        sbc ptr2
        sta tmp0
        lda a_yh,x
        sbc ptr2+1
        jsr @to16
        bcs @n
        sta r_dy
        lda tmp2
        sta r_dy+1
        stx tmp3
        jsr dist16
        ldx tmp3
        cmp sp_t
        bcs @n
        sta tmp0
        lda dmg_amt
        pha
        lda sp_t
        lsr a
        cmp tmp0
        bcs @full
        lsr dmg_amt
@full:  lda #0
        sta dmg_flags
        jsr damage
        ldx tmp3
        pla
        sta dmg_amt
@n:     inx
        cpx #MAX_ACT
        bne @a
        rts
; A:tmp0 = 8.8 signed -> A = value/16 low byte, tmp2 = sign ext, C = out of range (> 15 cells)
@to16:  sta tmp1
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

; Spawn projectile type A for owner X heading a_ang,x (+ tmp6 spread),
; speed tmp7 (1/128 cell per tick). Returns Y = slot or C set if none.
spawn_proj:
        sta tmp0
        ldy #0
@f:     lda p_type,y
        cmp #$FF
        beq @got
        iny
        cpy #MAX_PROJ
        bne @f
        sec
        rts
@got:   lda tmp0
        sta p_type,y
        txa
        sta p_owner,y
        lda #$FF
        sta p_tgt,y
        lda a_xl,x
        sta p_xl,y
        lda a_xh,x
        sta p_xh,y
        lda a_yl,x
        sta p_yl,y
        lda a_yh,x
        sta p_yh,y
        lda a_ang,x
        cpx #0
        bne :+
        pha
        lda zap_active
        beq @padangle
        lda zap_firing
        beq @padangle
        lda tmp0
        cmp #P_FRAG
        beq @padangle
        cmp #P_PGREN
        beq @padangle
        lda zap_target
        cmp #MAX_ACT
        bcs @padangle
        pla
        lda zap_angle
        jmp :+
@padangle:
        pla
:       clc
        adc tmp6
        sta p_ang,y
        sty tmp1
        stx tmp2
        jsr proj_set_vel
        ldy tmp1
        ldx tmp2
        clc
        rts

; Velocity of projectile Y from p_ang and speed tmp7 (1/128 cell per tick).
.export proj_set_vel
proj_set_vel:
        sty tmp3
        ldx p_ang,y
        lda gcos8,x
        jsr @comp
        ldy tmp3
        sta p_vx,y
        ldx p_ang,y
        lda gsin8,x
        jsr @comp
        ldy tmp3
        sta p_vy,y
        rts
; A = signed cos/sin -> A = signed (|A| * speed) >> 7
@comp:  sta tmp4
        bpl @p
        eor #$FF
        clc
        adc #1
@p:     ldy tmp7
        jsr mul8
        lda m_lo
        asl a
        lda m_hi
        rol a
        bit tmp4
        bpl @r
        eor #$FF
        clc
        adc #1
@r:     rts
