; UI test harness (not part of the game build): boot -> ui_frontend -> fake
; match results -> ui_postgame -> ui_frontend ... Built by tools/build_ui_test.py.
; Defines placeholder versions of the engine's match result arrays.
.include "defs.inc"
.include "engine.inc"

.import ui_frontend, ui_postgame
.import cfg_humans, cfg_bots, cfg_teams, cfg_p1_team, cfg_p2_team
.export main_entry
.export a_kills, a_deaths, a_score, a_team, a_flags, team_score, gm_winner
.export gm_time                       ; (ui_pause, not exercised here)

.segment "BSS"
a_kills:    .res 8
a_deaths:   .res 8
a_score:    .res 8
a_team:     .res 8
a_flags:    .res 8
team_score: .res 2
gm_winner:  .res 1
gm_time:    .res 2
test_round: .res 1

.segment "CODE"
main_entry:
        lda #$80
        sta ppu_ctrl_shadow
        sta PPUCTRL
@loop:  BANK_A000 #4
        jsr ui_frontend
        jsr fake_match
        BANK_A000 #4
        jsr ui_postgame
        jmp @loop

; deterministic results: humans + bots take part, scores from a small table
fake_match:
        inc test_round
        lda #0
        sta team_score
        sta team_score+1
        ldx #7
@clr:   lda #0
        sta a_flags,x
        sta a_kills,x
        sta a_deaths,x
        sta a_score,x
        txa
        and #1
        sta a_team,x
        dex
        bpl @clr
        lda cfg_p1_team
        sta a_team
        lda cfg_p2_team
        sta a_team+1
        ; participants: humans 0..h-1, bots 2..2+b-1
        ldx #0
@h:     cpx cfg_humans
        bcs @bots
        lda #$48
        sta a_flags,x
        inx
        bne @h
@bots:  ldy cfg_bots
        ldx #2
@b:     cpy #0
        beq @scores
        lda #$08
        sta a_flags,x
        inx
        dey
        bne @b
@scores:
        ldx #7
@s:     lda a_flags,x
        beq @n
        txa
        clc
        adc test_round
        and #7
        tay
        lda fake_kills,y
        sta a_kills,x
        sta a_score,x
        lda fake_deaths,y
        sta a_deaths,x
        lda a_team,x
        tay
        lda a_score,x
        clc
        adc team_score,y
        sta team_score,y
@n:     dex
        bpl @s
        lda #$FF
        sta gm_winner
        rts

fake_kills:  .byte 15, 7, 11, 3, 9, 12, 5, 1
fake_deaths: .byte 4, 9, 6, 12, 8, 5, 10, 13
