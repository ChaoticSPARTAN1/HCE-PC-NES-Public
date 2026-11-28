; Game types (BANK01): CTF, Oddball, King of the Hill objectives, score and
; time limits, winner. Called once per tick after the actors have moved.
.include "../core/defs.inc"
.include "../core/engine.inc"
.include "game.inc"
.include "ids.inc"

.import flag_pos, ball_x, ball_y, hill_x, hill_y, cell_value, objective_contact
.export mode_init, mode_tick
.export flag_st, flag_x, flag_y, flag_car, ball_st, ball_px, ball_py, ball_car

.segment "BSS2"
flag_st:  .res 2       ; 0 home, 1 carried, 2 dropped
flag_x:   .res 2
flag_y:   .res 2
flag_car: .res 2
flag_tmr: .res 2       ; seconds until a dropped flag returns
ball_st:  .res 1       ; 0 lying, 1 carried
ball_px:  .res 1
ball_py:  .res 1
ball_car: .res 1

.segment "ZEROPAGE"
ma:     .res 1         ; actor loop index
mteam:  .res 1
menemy: .res 1
mocc:   .res 1

.segment "BANK01"
mode_init:
        ldy #1
@f:     jsr flag_home
        dey
        bpl @f
        lda #0
        sta ball_st
        lda ball_x
        sta ball_px
        lda ball_y
        sta ball_py
        rts

mode_tick:
        ; carriers that died this tick drop what they held
        ldx #MAX_ACT-1
@dr:    lda a_carry,x
        bpl @nd
        and #$7F
        jsr drop_obj
        lda #0
        sta a_carry,x
@nd:    dex
        bpl @dr
        lda gm_type
        cmp #GT_CTF
        bne @nctf
        jsr ctf_tick
        jmp check_win
@nctf:  cmp #GT_ODDBALL
        bne @nob
        jsr ball_tick
        jmp check_win
@nob:   cmp #GT_KOTH
        bne @nk
        jsr koth_tick
@nk:    jmp check_win

; A = carried object (1 red flag, 2 blue flag, 3 ball), X = carrier
drop_obj:
        cmp #3
        beq @ball
        tay
        dey
        lda #2
        sta flag_st,y
        lda a_xh,x
        sta flag_x,y
        lda a_yh,x
        sta flag_y,y
        lda #15
        sta flag_tmr,y
        rts
@ball:  lda #0
        sta ball_st
        lda a_xh,x
        sta ball_px
        lda a_yh,x
        sta ball_py
        rts

; Actor X within one cell of cell (A = x, Y = y)? C clear when near.
near_cell:
        sec
        sbc a_xh,x
        clc
        adc #1
        cmp #3
        bcs @no
        tya
        sec
        sbc a_yh,x
        clc
        adc #1
        cmp #3
@no:    rts

; Keep the existing adaptation's contact envelope (not an exact Halo pickup
; radius), then require geometry contact. Stack holds the point across the
; cheap range gate; X remains the actor. Oddball/KOTH contracts are unchanged.
ctf_contact:
        pha
        tya
        pha
        tsx
        lda $0102,x
        ldx ma
        jsr near_cell
        pla
        tay
        pla
        bcs @no
        jmp objective_contact
@no:    rts

; Flag Y back to its stand.
flag_home:
        lda #0
        sta flag_st,y
        tya
        asl a
        tax
        lda flag_pos,x
        sta flag_x,y
        lda flag_pos+1,x
        sta flag_y,y
        rts

; ---------------------------------------------------------------------------
ctf_tick:
        ; carried flags follow their carrier; dropped flags return after 15 s
        ldy #1
@fl:    lda flag_st,y
        cmp #1
        bne @nc
        ldx flag_car,y
        lda a_xh,x
        sta flag_x,y
        lda a_yh,x
        sta flag_y,y
@nc:    lda flag_st,y        ; A may hold the carrier's row, not flag state
        cmp #2
        bne @nt
        lda gm_sec
        bne @nt
        lda flag_tmr,y
        sec
        sbc #1
        sta flag_tmr,y
        bne @nt
        jsr flag_home
@nt:    dey
        bpl @fl
        lda #0
        sta ma
@a:     ldx ma
        lda a_flags,x
        bmi @alive
        jmp @next
@alive: lda a_team,x
        and #1
        sta mteam
        eor #1
        sta menemy
        ; grab the enemy flag (home or dropped)
        ldy menemy
        lda flag_st,y
        cmp #1
        beq @own
        lda flag_x,y
        pha
        lda flag_y,y
        tay
        pla
        jsr ctf_contact
        bcs @own
        ldy menemy
        lda #1
        sta flag_st,y
        txa
        sta flag_car,y
        iny
        tya
        sta a_carry,x        ; 1 red flag, 2 blue flag
        lda mteam
        clc
        adc #DMC_RED_HAS_FLAG
        sta announce
        ; touching your own dropped flag returns it
@own:   ldx ma
        ldy mteam
        lda flag_st,y
        cmp #2
        bne @cap
        lda flag_x,y
        pha
        lda flag_y,y
        tay
        pla
        jsr ctf_contact
        bcs @cap
        ldy mteam
        jsr flag_home
        ; carrying the enemy flag to your own stand (flag at home) scores
@cap:   ldx ma
        lda a_carry,x
        beq @next
        cmp #3
        beq @next
        ldy mteam
        lda flag_st,y
        bne @next
        tya
        asl a
        tay
        lda flag_pos+1,y
        pha
        lda flag_pos,y
        sta tmp0
        pla
        tay
        lda tmp0
        jsr ctf_contact
        bcs @next
        ldy mteam
        lda team_score,y
        clc
        adc #1
        sta team_score,y
        lda a_score,x
        clc
        adc #1
        sta a_score,x
        ldy menemy
        jsr flag_home
        ldx ma
        lda #0
        sta a_carry,x
        lda mteam
        clc
        adc #DMC_RED_SCORE
        sta announce
@next:  inc ma
        lda ma
        cmp #MAX_ACT
        beq @r
        jmp @a
@r:     rts

; ---------------------------------------------------------------------------
ball_tick:
        lda ball_px
        cmp #$FF
        beq @r
        lda ball_st
        beq @free
        ldx ball_car
        lda a_xh,x
        sta ball_px
        lda a_yh,x
        sta ball_py
        ; the carrier scores once a second
        lda gm_sec
        bne @r
        inc a_score,x
        lda gm_teams
        beq @r
        lda a_team,x
        and #1
        tay
        lda team_score,y
        clc
        adc #1
        sta team_score,y
@r:     rts
@free:  ldx #0
@a:     lda a_flags,x
        bpl @n
        lda ball_px
        ldy ball_py
        jsr near_cell
        bcs @n
        lda #1
        sta ball_st
        stx ball_car
        lda #3
        sta a_carry,x
        rts
@n:     inx
        cpx #MAX_ACT
        bne @a
        rts

; ---------------------------------------------------------------------------
; One point per second to the only team / player standing in the hill.
koth_tick:
        lda gm_sec
        bne @r
        lda hill_x
        cmp #$FF
        beq @r
        lda #$FF
        sta mocc
        lda #0
        sta ma
@a:     ldx ma
        lda a_flags,x
        bpl @n
        lda a_xh,x
        ldy a_yh,x
        jsr cell_value
        and #$E0
        cmp #$80             ; hill zone cells are $80-$9F
        bne @n
        ldx ma
        lda gm_teams
        beq @ffa
        lda a_team,x
        and #1
        jmp @occ
@ffa:   txa
@occ:   ldy mocc
        cpy #$FF
        beq @set
        cmp mocc
        beq @n
        lda #$FE             ; contested
@set:   sta mocc
@n:     inc ma
        lda ma
        cmp #MAX_ACT
        bne @a
        lda mocc
        cmp #$FE
        bcs @r
        ldx gm_teams
        beq @pl
        tay
        lda team_score,y
        clc
        adc #1
        sta team_score,y
        rts
@pl:    tax
        inc a_score,x
@r:     rts

; ---------------------------------------------------------------------------
; Score limit (team or individual) or time-out -> gm_over, gm_winner.
check_win:
        lda gm_over
        bne @decide
        lda gm_limit
        beq @r
        lda gm_teams
        beq @ind
        lda team_score
        cmp gm_limit
        bcs @over
        lda team_score+1
        cmp gm_limit
        bcs @over
        rts
@ind:   ldx #MAX_ACT-1
@l:     lda a_score,x
        cmp gm_limit
        bcs @over
        dex
        bpl @l
@r:     rts
@over:  lda #1
        sta gm_over
@decide:
        lda gm_teams
        beq @best
        lda team_score+1
        cmp team_score
        lda #2               ; tied: 2 (the Carnage Report shows a tie)
        beq @tw
        lda #0
        bcc @tw
        lda #1
@tw:    sta gm_winner
        rts
@best:  lda #0               ; highest score among the players in the match;
        sta tmp5             ; a shared top score is a tie ($FE)
        lda #$FE
        sta gm_winner
        ldx #0
@b:     lda a_flags,x
        and #AF_INGAME
        beq @bn
        lda a_score,x
        cmp tmp5
        bcc @bn
        beq @eq
        sta tmp5
        stx gm_winner
        jmp @bn
@eq:    lda gm_winner        ; equal to the best so far: tie (unless nobody yet)
        cmp #$FE
        beq @first
        lda #$FE
        sta gm_winner
        bne @bn
@first: lda tmp5             ; first player seen, score 0
        bne @bn
        cpx #0
        bne @tie0
        stx gm_winner
        jmp @bn
@tie0:  lda #$FE
        sta gm_winner
@bn:    inx
        cpx #MAX_ACT
        bne @b
        rts
