; HaloCE-NES menus, BANK05: pregame lobby (+ match start, game_cfg fill) and the
; Postgame Carnage Report. Called from the BANK04 loop through uf_farcall.
.include "uihdr.inc"
.include "zapper.inc"
.import disp_sp
.import a_kills, a_deaths, a_score, a_team, a_flags, team_score, gm_winner
.import game_cfg, cfg_map, cfg_type, cfg_teams, cfg_score_limit, cfg_time_limit
.import cfg_humans, cfg_bots, cfg_bot_skill, cfg_p1_team, cfg_p2_team, cfg_shields
.import cfg_tracker, cfg_weapons, cfg_controls, cfg_sens, cfg_p2_controls, cfg_p2_sens
.import cfg_lives, cfg_health, cfg_respawn, cfg_growth, cfg_invisible, cfg_infgren
.import cfg_equip, cfg_objectives, cfg_opt1, cfg_opt2, cfg_variant, cfg_allwpn, cfg_rumble, cfg_p2_rumble
.export init_pregame, upd_pregame, init_postgame, upd_postgame, ui_pause
.import game_display_end, gm_time

.segment "BANK05"
.include "core.inc"

; fill game_cfg from the selected gametype + lobby settings
cfg_build:
        lda st_variant
        sta cfg_variant
        jsr var_ptr
        jsr var_to_edit
        lda st_map
        sta cfg_map
        lda ui_edit+V_TYPE
        sta cfg_type
        tax
        lda ui_edit+V_TEAMS       ; CE YES/NO: 0 = team play
        eor #1
        cpx #1
        bne :+
        lda #1                    ; CTF is always a team game
:       sta cfg_teams
        lda score_vals_lo,x
        sta ui_ptr
        lda score_vals_hi,x
        sta ui_ptr+1
        ldy ui_edit+V_SCORE
        lda (ui_ptr),y
        sta cfg_score_limit
        ldy ui_edit+V_TIME
        lda time_vals,y
        sta cfg_time_limit
        lda st_humans
        sta cfg_humans
        lda st_bots
        sta cfg_bots
        lda st_skill
        and #3
        sta cfg_bot_skill
        jsr inventory_mode        ; legacy ON=map; OFF=normal; $40=sandbox
        sta cfg_allwpn
        lda st_team1
        sta cfg_p1_team
        lda st_team2
        sta cfg_p2_team
        lda ui_edit+V_SHIELDS
        eor #1
        sta cfg_shields
        lda ui_edit+V_RADAR
        eor #1
        sta cfg_tracker
        lda ui_edit+V_WEAPONS
        sta cfg_weapons
        ldx st_prof1
        jsr prof_ptr
        ldy #PR_CONTROLS          ; bit 0 button layout, bits 2-3 rumble (PR_RUMBLE_SHIFT)
        lda (ui_ptr2),y
        pha
        and #(1|PISTOL_AUTO_BIT)
        sta cfg_controls
        pla
        lsr a
        lsr a
        and #3
        sta cfg_rumble            ; port 1 = player 1's profile
        iny
        lda (ui_ptr2),y
        clc
        adc #1
        sta cfg_sens
        ldx st_prof2
        jsr prof_ptr
        ldy #PR_CONTROLS
        lda (ui_ptr2),y
        pha
        and #(1|PISTOL_AUTO_BIT)
        sta cfg_p2_controls
        pla
        lsr a
        lsr a
        and #3
        sta cfg_p2_rumble         ; port 2 = player 2's profile
        iny
        lda (ui_ptr2),y
        clc
        adc #1
        sta cfg_p2_sens
        ldx ui_edit+V_LIVES
        lda lives_vals,x
        sta cfg_lives
        ldx ui_edit+V_HEALTH
        lda health_vals,x
        sta cfg_health
        ldx ui_edit+V_RESPAWN
        lda secs_vals,x
        sta cfg_respawn
        ldx ui_edit+V_GROWTH
        lda secs_vals,x
        sta cfg_growth
        lda ui_edit+V_INVIS
        eor #1
        sta cfg_invisible
        lda ui_edit+V_INFGREN
        eor #1
        sta cfg_infgren
        lda ui_edit+V_EQUIP
        sta cfg_equip
        lda ui_edit+V_OBJIND
        sta cfg_objectives
        lda ui_edit+V_OPT1
        sta cfg_opt1
        lda ui_edit+V_OPT2
        sta cfg_opt2
        ldx cfg_type              ; YES/NO options -> 1/0 for slayer, ctf, koth
        beq @yn1
        cpx #1
        beq @yn12
        cpx #3
        bne @r
@yn1:   lda cfg_opt1
        eor #1
        sta cfg_opt1
        rts
@yn12:  lda cfg_opt1
        eor #1
        sta cfg_opt1
        lda cfg_opt2
        eor #1
        sta cfg_opt2
@r:     rts

score_vals_lo: .byte <score_vals_0, <score_vals_1, <score_vals_2, <score_vals_3, <score_vals_4
score_vals_hi: .byte >score_vals_0, >score_vals_1, >score_vals_2, >score_vals_3, >score_vals_4
lives_vals:  .byte 0, 1, 3, 5
health_vals: .byte 5, 10, 15, 20, 30, 40
secs_vals:   .byte 0, 5, 10, 15
; ================================================================ PREGAME lobby
; info panel (rows 4-11) + selectable rows: players' teams (team games),
; bots, bot skill, START GAME. Map preview at the right.
init_pregame:
        lda zap_device
        beq :+
        lda #1
        sta st_humans
        lda #0
        sta st_jst+1
:
        lda #1
        jsr bg_load
        lda #<s_hdr_split
        ldx #>s_hdr_split
        ldy st_humans
        cpy #2
        beq :+
        lda #<s_hdr_solo
        ldx #>s_hdr_solo
:       jsr header
        lda #1
        sta ui_col
        lda #4
        sta ui_row
        lda #30
        sta u1
        lda #8
        sta u2
        jsr draw_box
        lda #1
        sta ui_col
        lda #12
        sta ui_row
        lda #30
        sta u1
        lda #14
        sta u2
        jsr draw_box
        lda st_humans
        bne :+
        lda #1
        sta st_humans
:       jsr cfg_build
        jsr pre_info
        lda #<pre_get
        sta l_get
        lda #>pre_get
        sta l_get+1
        jsr pre_count
        sta l_cnt
        cmp #6
        bcc :+
        lda #5                    ; 2 humans in a team game: 6 rows, the list scrolls
:       sta l_vis
        lda #14
        sta l_row0
        lda #2
        sta l_col
        lda #22                   ; longest inventory label (including spaces)
        sta l_w
        lda #1
        sta l_bc0
        lda #9
        sta l_bc1
        lda st_sel+5
        cmp l_cnt
        bcc :+
        lda #0
:       sta ui_sel
        lda #0
        sta ui_top
        jsr list_fix_top
        jsr list_draw_all
        jsr pre_hint
        lda #192                  ; keep preview clear of the 22-column label
        sta u0
        lda #111
        sta u1
        lda st_map
        ldx #0
        jsr show_picture
        lda #<s_start_game
        sta ui_ptr
        lda #>s_start_game
        sta ui_ptr+1
        lda #<s_back
        sta ui_ptr2
        lda #>s_back
        sta ui_ptr2+1
        jsr legend
        jsr pre_controls
        jmp screen_show

; rows: [player rows if team game] BOTS, SKILL, ALL WEAPONS, START
pre_count:
        lda #4
        ldx cfg_teams
        beq :+
        clc
        adc st_humans
:       rts

; A = row -> logical item in X: 0 P1, 1 P2, 2 bots, 3 skill, 4 all weapons, 5 start
pre_kind:
        ldx cfg_teams
        bne @t
        clc
        adc #2
        tax
        rts
@t:     cmp st_humans
        bcs :+
        tax
        rts
:       sec
        sbc st_humans
        clc
        adc #2
        tax
        rts

pre_get:
        jsr pre_kind
        cpx #2
        bcs @misc
        stx w0
        lda st_prof1,x
        jsr get_profile_name      ; ui_buf = name
        ldx #0
@len:   lda ui_buf,x
        beq @pad
        inx
        bne @len
@pad:   lda #' '
@p2:    cpx #11
        bcs @team
        sta ui_buf,x
        inx
        bne @p2
@team:  ldy w0
        lda st_team1,y
        beq @red
        lda #<s_blue
        sta ui_ptr
        lda #>s_blue
        bne @cat
@red:   lda #<s_red
        sta ui_ptr
        lda #>s_red
@cat:   sta ui_ptr+1
        jsr str_cat
        jmp set_ptr_buf
@misc:  cpx #2
        bne @skill
        lda #<s_bots_colon
        sta ui_ptr
        lda #>s_bots_colon
        sta ui_ptr+1
        ldx #0
        jsr str_cat
        lda st_bots
        ora #'0'
        sta ui_buf,x
        lda #0
        sta ui_buf+1,x
        jmp set_ptr_buf
@skill: cpx #3
        bne @aw
        lda #<s_skill_colon
        sta ui_ptr
        lda #>s_skill_colon
        sta ui_ptr+1
        ldx #0
        jsr str_cat
        stx w0
        lda st_skill
        and #3
        asl a
        tay
        lda skill_names,y
        sta ui_ptr
        lda skill_names+1,y
        sta ui_ptr+1
        ldx w0
        jsr str_cat
        jmp set_ptr_buf
@aw:    cpx #4
        bne @start
        jsr inventory_mode
        asl a
        tax
        lda inventory_names,x
        sta ui_ptr
        lda inventory_names+1,x
        sta ui_ptr+1
        rts
@start: lda #<s_start_game
        sta ui_ptr
        lda #>s_start_game
        sta ui_ptr+1
        rts

; hint line under the list: ALL WEAPONS help when that row is selected, else
; the CE team / free-for-all note
pre_hint:
        lda ui_sel
        jsr pre_kind
        lda #<s_choose_teams
        ldy #>s_choose_teams
        cpx #4
        bne @t
        jsr inventory_mode
        asl a
        tax
        lda inventory_hints,x
        ldy inventory_hints+1,x
        jmp @p
@t:     ldx cfg_teams
        bne @p
        lda #<s_ffa_note
        ldy #>s_ffa_note
@p:     sta ui_ptr
        sty ui_ptr+1
        lda #24
        sta ui_row
        lda #3
        sta ui_col
        lda #26
        jmp text_small_pad

; info lines (small font) in the top panel
pre_info:
        lda #5
        sta ui_row
        lda #<s_i_map
        sta ui_ptr
        lda #>s_i_map
        sta ui_ptr+1
        ldx #0
        jsr str_cat
        stx w0
        lda st_map
        asl a
        tay
        lda map_name_tab,y
        sta ui_ptr
        lda map_name_tab+1,y
        sta ui_ptr+1
        ldx w0
        jsr str_cat
        jsr pre_line
        lda #<s_i_rules
        sta ui_ptr
        lda #>s_i_rules
        sta ui_ptr+1
        ldx #0
        jsr str_cat
        stx w0
        lda st_variant
        jsr var_ptr
        ldy #0
        ldx w0
@nm:    lda (ui_ptr2),y
        beq @nme
        sta ui_buf,x
        inx
        iny
        cpy #12
        bne @nm
@nme:   lda #0
        sta ui_buf,x
        jsr pre_line
        lda #<s_i_mode
        sta ui_ptr
        lda #>s_i_mode
        sta ui_ptr+1
        ldx #0
        jsr str_cat
        lda cfg_teams
        bne :+
        lda #<s_ffa
        sta ui_ptr
        lda #>s_ffa
        sta ui_ptr+1
        jmp @mc
:       lda #<s_team_game
        sta ui_ptr
        lda #>s_team_game
        sta ui_ptr+1
@mc:    jsr str_cat
        jsr pre_line
        jsr pre_players_line
        lda #<s_i_score
        sta ui_ptr
        lda #>s_i_score
        sta ui_ptr+1
        ldx #0
        jsr str_cat
        lda cfg_score_limit
        jsr num_str_at
        jsr pre_line
        lda #<s_i_time
        sta ui_ptr
        lda #>s_i_time
        sta ui_ptr+1
        ldx #0
        jsr str_cat
        lda cfg_time_limit
        bne @tm
        lda #<s_none
        sta ui_ptr
        lda #>s_none
        sta ui_ptr+1
        jsr str_cat
        jmp pre_line
@tm:    jsr num_str_at
        lda #<s_min
        sta ui_ptr
        lda #>s_min
        sta ui_ptr+1
        jsr str_cat
        jmp pre_line

pre_players_line:
        lda #<s_i_players
        sta ui_ptr
        lda #>s_i_players
        sta ui_ptr+1
        ldx #0
        jsr str_cat
        lda st_humans
        clc
        adc st_bots
        jsr num_str_at
        lda #8
        sta ui_row
pre_line:                         ; draw ui_buf as one small line (22 cols) at ui_row, advance
        lda #2
        sta ui_col
        jsr set_ptr_buf
        lda #28
        jsr text_small_pad
        inc ui_row
        rts

num_str_at:                       ; A value, X offset -> ui_buf, returns X at terminator
        ldy #0
        sty u1
@h:     cmp #100
        bcc @t
        sbc #100
        iny
        bne @h
@t:     sta u0
        tya
        beq :+
        ora #'0'
        sta ui_buf,x
        inx
        inc u1
:       lda u0
        ldy #0
@tl:    cmp #10
        bcc @o
        sbc #10
        iny
        bne @tl
@o:     sta u0
        tya
        bne :+
        ldy u1
        beq @ones
        lda #0
:       ora #'0'
        sta ui_buf,x
        inx
@ones:  lda u0
        ora #'0'
        sta ui_buf,x
        inx
        lda #0
        sta ui_buf,x
        rts

upd_pregame:
        lda zap_device
        cmp zap_menu_device
        beq :+
        jsr pre_controls
:
        lda st_humans
        cmp #1
        bne @pads
        lda ui_in
        and #BTN_SELECT
        beq @pads
        inc zap_choice
        lda zap_choice
        cmp #3
        bcc :+
        lda #0
        sta zap_choice
:       jsr pre_controls
@pads:
        ; player 2 may switch teams with its own d-pad any time
        lda cfg_teams
        beq @nop2
        lda st_humans
        cmp #2
        bne @nop2
        lda ui_in2
        and #BTN_LEFT | BTN_RIGHT
        beq @nop2
        lda st_team2
        eor #1
        sta st_team2
        lda #SFX_NAV
        jsr sfx_play
        lda #1
        jsr pre_redraw_row
@nop2:  jsr list_nav
        bcc :+
        jsr pre_hint
:       lda ui_in
        and #BTN_LEFT | BTN_RIGHT
        beq @okj
        lda ui_sel
        jsr pre_kind
        cpx #5
        bne :+
@okj:   jmp @ok
:       cpx #2
        bcs :+
        jmp @team
:       beq @bots
        cpx #4
        beq @aw
        ; skill
        lda ui_in
        and #BTN_RIGHT
        beq :+
        lda st_skill
        clc
        adc #1
        jmp @sk
:       lda st_skill
        sec
        sbc #1
@sk:    and #3
        sta u0
        lda st_skill
        and #ST_AW_MASK
        ora u0
        sta st_skill
        jmp @chg
@aw:    jsr inventory_mode
        sta u0
        lda ui_in
        and #BTN_RIGHT
        beq @aw_left
        inc u0
        lda u0
        cmp #3
        bcc @aw_set
        lda #0
        beq @aw_set
@aw_left:
        dec u0
        lda u0
        bpl @aw_set
        lda #2
@aw_set:
        tay
        lda st_skill
        and #3
        ora inventory_bits,y
        sta st_skill
        jsr pre_hint
        jmp @chg
@bots:  lda #8
        sec
        sbc st_humans
        sta u0                    ; max bots (humans + bots <= 8), capped at 6
        lda u0
        cmp #7
        bcc :+
        lda #6
        sta u0
:       lda ui_in
        and #BTN_RIGHT
        beq @bl
        lda st_bots
        cmp u0
        bcs @ok
        inc st_bots
        jmp @chg
@bl:    lda st_bots
        beq @ok
        dec st_bots
        jmp @chg
@team:  lda st_team1,x
        eor #1
        sta st_team1,x
@chg:   lda #SFX_NAV
        jsr sfx_play
        lda ui_sel
        jsr pre_redraw_row
        jsr pre_players_line
@ok:    lda ui_sel
        sta st_sel+5
        lda ui_in
        and #BTN_START
        bne @go
        lda ui_in
        and #BTN_A
        beq @b
        lda ui_sel
        jsr pre_kind
        cpx #5
        bne @b
@go:    jmp start_match
@b:     lda ui_in
        and #BTN_B
        beq @r
        lda #SFX_BACK
        jsr sfx_play
        lda #0
        sta st_magic
        lda #S_MAP
        sta ui_next
@r:     rts

pre_redraw_row:                   ; A = row
        sec
        sbc ui_top
        jmp list_draw_item

start_match:
        jsr cfg_build
        ; CE refuses a team game with both humans on one team and nobody else
        lda cfg_teams
        beq @ok
        lda st_humans
        cmp #2
        bne @ok
        lda st_bots
        bne @ok
        lda st_team1
        cmp st_team2
        bne @ok
        lda #SFX_BACK
        jsr sfx_play
        lda #6
        ldx #X_PREGAME
        ldy #$FF
        jmp alert
@ok:    lda #SFX_CONFIRM
        jsr sfx_play
        jsr save_commit
        lda #$A5
        sta st_magic
        lda #SONG_STOP
        jsr music_play
        ; announcer: the gametype's name (samples exist for these three)
        ldx cfg_type
        bne @ctf
        lda #DMC_SLAYER
        ldy cfg_teams
        beq @say
        lda #DMC_TEAM_SLAYER
        bne @say
@ctf:   cpx #1
        bne @quiet
        lda #DMC_CTF
@say:   jsr dmc_play
@quiet: lda #1
        sta ui_exit
        rts

; ================================================================ POSTGAME CARNAGE REPORT
; actors 0-1 humans (profile names), 2-7 bots (CE random player names).
; Rows sorted by team (team games) then score.
pg_order = ui_edit               ; 8 actor indices
pg_n     = ui_edit+8

init_postgame:
        lda #1
        jsr bg_load
        lda #<pal_post_bg
        sta ui_palsrc
        lda #>pal_post_bg
        sta ui_palsrc+1
        lda #<s_hdr_pcr
        ldx #>s_hdr_pcr
        jsr header
        jsr pg_sort
        jsr pg_winner
        lda #1
        sta ui_col
        lda #7
        sta ui_row
        lda #30
        sta u1
        lda #20
        sta u2
        jsr draw_box
        lda #8
        sta ui_row
        lda #2
        sta ui_col
        lda #<s_pcr_cols
        sta ui_ptr
        lda #>s_pcr_cols
        sta ui_ptr+1
        jsr text_small
        lda #0
@row:   cmp pg_n
        bcs @done
        pha
        jsr pg_draw_row
        pla
        clc
        adc #1
        bne @row
@done:  lda #<s_continue
        sta ui_ptr
        lda #>s_continue
        sta ui_ptr+1
        lda #0
        sta ui_ptr2+1
        jsr legend
        jmp screen_show

; build pg_order: participants, team games red first, each by score descending
pg_sort:
        lda #0
        sta pg_n
        ldx #0
@c:     lda a_flags,x
        and #AF_INGAME
        beq @n
        txa
        ldy pg_n
        sta pg_order,y
        inc pg_n
@n:     inx
        cpx #8
        bne @c
        ; bubble sort by key = (team game ? team*128 : 0) + (127 - score clipped)
        lda pg_n
        cmp #2
        bcc @r
@pass:  lda #0
        sta u2                    ; swapped
        ldy #0
@cmp:   iny
        cpy pg_n
        bcs @endp
        lda pg_order-1,y
        jsr pg_key
        sta u0
        lda pg_order,y
        jsr pg_key
        cmp u0
        bcs @cmp
        lda pg_order-1,y          ; swap
        tax
        lda pg_order,y
        sta pg_order-1,y
        txa
        sta pg_order,y
        lda #1
        sta u2
        bne @cmp
@endp:  lda u2
        bne @pass
@r:     rts

pg_key:                           ; A = actor -> sort key (smaller first), Y preserved
        tax
        lda a_score,x
        bpl :+
        lda #0
:       eor #$7F
        and #$7F
        sta u3
        lda cfg_teams
        beq @r
        lda a_team,x
        beq @r
        lda u3
        ora #$80
        rts
@r:     lda u3
        rts

pg_winner:
        lda cfg_teams
        beq @ffa
        ldx gm_winner
        cpx #2
        bcc @team
        ; tie or unknown: compare team scores
        lda team_score
        cmp team_score+1
        beq @tie
        ldx #0
        bcs @team
        ldx #1
@team:  lda team_win_lo,x
        sta ui_ptr
        lda team_win_hi,x
        sta ui_ptr+1
        jmp @draw
@ffa:   ldx gm_winner
        cpx #$FE
        beq @tie             ; shared top score
        cpx #8
        bcc @name
        lda pg_n
        beq @tie
        ldx pg_order
@name:  txa
        jsr actor_name            ; ui_buf = name
        ldx #0
@l:     lda ui_buf,x
        beq @w
        inx
        bne @l
@w:     lda #<s_wins
        sta ui_ptr
        lda #>s_wins
        sta ui_ptr+1
        jsr str_cat
        jsr set_ptr_buf
        jmp @draw
@tie:   lda #<s_tie
        sta ui_ptr
        lda #>s_tie
        sta ui_ptr+1
@draw:  lda #4
        sta ui_row
        lda #2
        sta ui_col
        lda #0
        jsr text_big
        ; team totals
        lda cfg_teams
        beq @r
        ldx #0
        lda #<s_red_team
        sta ui_ptr
        lda #>s_red_team
        sta ui_ptr+1
        jsr str_cat
        lda team_score
        jsr num_str_at
        lda #' '
        sta ui_buf,x
        inx
        lda #' '
        sta ui_buf,x
        inx
        lda #<s_blue_team
        sta ui_ptr
        lda #>s_blue_team
        sta ui_ptr+1
        jsr str_cat
        lda team_score+1
        jsr num_str_at
        jsr set_ptr_buf
        lda #6
        sta ui_row
        lda #2
        sta ui_col
        jmp text_small
@r:     rts
team_win_lo: .byte <s_red_wins, <s_blue_wins
team_win_hi: .byte >s_red_wins, >s_blue_wins

; A = actor -> ui_buf name, ui_ptr = ui_buf
actor_name:
        cmp #2
        bcs @bot
        tax
        ldy #3                    ; no valid save (quick test build): PLAYER 1 / 2
@sig:   lda SAVE_SIG,y
        cmp an_magic,y
        bne @def
        dey
        bpl @sig
        txa
        pha
        lda st_prof1,x
        jsr get_profile_name
        pla
        tax
        ; Generated profile names are placeholders, not the controller number.
        ; Sharing a default profile must still identify the two human ports.
        ldy #6
@default_name:
        lda ui_buf,y
        cmp s_an_p1,y
        bne @custom
        dey
        bpl @default_name
        lda ui_buf+7
        cmp #'1'
        bcc @custom
        cmp #'5'
        bcs @custom
        lda ui_buf+8
        beq @def
@custom:
        rts
@def:   txa
        asl a
        tax
        lda an_default,x
        sta ui_ptr
        lda an_default+1,x
        sta ui_ptr+1
        ldx #0
        jsr str_cat
        jmp set_ptr_buf
@bot:   sec
        sbc #2
        asl a
        tax
        lda bot_names,x
        sta ui_ptr
        lda bot_names+1,x
        sta ui_ptr+1
        ldx #0
        jsr str_cat
        jmp set_ptr_buf

; A = row index into pg_order
pg_draw_row:
        sta w2
        tax
        lda pg_order,x
        sta w3                    ; actor
        jsr actor_name
        lda w2
        asl a
        clc
        adc #10
        sta ui_row
        lda #2
        sta ui_col
        lda #10
        jsr text_big
        ldx w3
        lda a_kills,x
        jsr num_str
        lda w2
        asl a
        clc
        adc #10
        sta ui_row
        lda #16
        jsr text_big_right
        ldx w3
        lda a_deaths,x
        jsr num_str
        lda w2
        asl a
        clc
        adc #10
        sta ui_row
        lda #23
        jsr text_big_right
        ldx w3
        lda a_score,x
        jsr num_str
        lda w2
        asl a
        clc
        adc #10
        sta ui_row
        lda #29
        jsr text_big_right
        ; row palette: team colour (P0 blue, P1 red) or white (FFA)
        lda #1
        sta w0
        lda #14
        sta w1
        lda w2
        clc
        adc #5
        sta w2
        lda #2
        ldx cfg_teams
        beq @p
        ldx w3
        lda a_team,x
        eor #1                    ; red 0 -> P1, blue 1 -> P0
@p:     jmp attr_hrow

upd_postgame:
        jsr pressed_ok
        bcs @go
        lda ui_in
        and #BTN_B
        beq @r
@go:    lda #SFX_CONFIRM
        jsr sfx_play
        lda #1
        sta ui_exit
@r:     rts

; ================================================================ PAUSE: match scoreboard
; main.s pause_match: BANK_A000 #<.bank(ui_pause) / jsr ui_pause while a match runs.
; Stops the gameplay display, shows the current score in the Postgame Carnage
; Report layout (gametype + time left, who leads, team totals, every player's
; kills / deaths / score) and returns on Start (either player) with rendering
; off, the menu display state (ppu_mode 0, oam_page $02, OAM cleared), pad_new
; cleared and pal_buffer as it was. Scratch: ATTR_SHADOW (STAGE1+$3C0) and the
; palette copy at STAGE0+$3C0, so the caller runs compose_reset before rendering.
PS_PALSV = STAGE0+$3C0

ui_pause:
        jsr game_display_end      ; IRQ chain off, OAM page $02, mask shadow 0
        jsr ppu_off               ; (game_display_end leaves PPUMASK on: the NMI skips it)
        ldx #31
@sv:    lda pal_buffer,x
        sta PS_PALSV,x
        dex
        bpl @sv
        lda #0
        sta ui_live
        sta ui_exit
        sta vram_queue_len
        sta nmi_ready
        jsr clear_oam
        jsr init_pause            ; ends with screen_show: display on, fade in
        lda #0
        sta pad_new
        sta pad_new+1
@wait:  jsr wait_nmi
        lda pad_new
        ora pad_new+1
        ldx #0
        stx pad_new
        stx pad_new+1
        and #BTN_START
        beq @wait
        lda #SFX_CONFIRM
        jsr sfx_play
        jsr fade_out
        jsr ppu_off
        jsr clear_oam
        lda #0
        sta ui_live
        sta vram_queue_len
        sta nmi_ready
        sta pad_new
        sta pad_new+1
        ldx #31
@rs:    lda PS_PALSV,x
        sta pal_buffer,x
        dex
        bpl @rs
        lda #1
        sta pal_dirty
        rts

init_pause:
        lda #1
        jsr bg_load
        lda #<pal_post_bg
        sta ui_palsrc
        lda #>pal_post_bg
        sta ui_palsrc+1
        ; header: the gametype's name, time left at the right
        lda cfg_variant
        jsr get_variant_name
        lda #2
        sta ui_row
        sta ui_col
        lda #0
        jsr text_big
        jsr ps_time
        jsr pg_sort
        jsr ps_state
        lda #1
        sta ui_col
        lda #7
        sta ui_row
        lda #30
        sta u1
        lda #20
        sta u2
        jsr draw_box
        lda #8
        sta ui_row
        lda #2
        sta ui_col
        lda #<s_pcr_cols
        sta ui_ptr
        lda #>s_pcr_cols
        sta ui_ptr+1
        jsr text_small
        lda #0
@row:   cmp pg_n
        bcs @done
        pha
        jsr pg_draw_row
        pla
        clc
        adc #1
        bne @row
@done:  lda #<s_resume
        sta ui_ptr
        lda #>s_resume
        sta ui_ptr+1
        lda #0
        sta ui_ptr2+1
        jsr legend
        lda #SPR_START            ; the button is Start, not A
        sta OAM_PAGE0+1
        jmp screen_show

; time left (gm_time seconds, timed games only) as M:SS, big, ending at column 29
ps_time:
        lda cfg_time_limit
        beq @r
        lda gm_time
        sta u2
        lda gm_time+1
        sta u3
        ldx #0                    ; minutes
@m:     lda u2
        sec
        sbc #60
        tay
        lda u3
        sbc #0
        bcc @s
        sta u3
        sty u2
        inx
        bne @m
@s:     txa
        jsr num_str               ; ui_buf = minutes, X = last digit offset
        inx
        lda #':'
        sta ui_buf,x
        inx
        lda u2
        ldy #'0'
@t:     cmp #10
        bcc @o
        sbc #10
        iny
        bne @t
@o:     pha
        tya
        sta ui_buf,x
        inx
        pla
        ora #'0'
        sta ui_buf,x
        lda #0
        sta ui_buf+1,x
        jsr set_ptr_buf
        lda #2
        sta ui_row
        lda #29
        jmp text_big_right
@r:     rts

; big line at row 4: who leads; small line at row 6: team totals or the score limit
ps_state:
        lda cfg_teams
        beq @ffa
        lda team_score
        cmp team_score+1
        beq @tie
        ldx #0
        bcs :+
        ldx #1
:       lda ps_lead_lo,x
        sta ui_ptr
        lda ps_lead_hi,x
        sta ui_ptr+1
        jmp @draw
@ffa:   lda pg_n
        beq @tie
        ldx pg_order
        cmp #2
        bcc @name
        lda a_score,x
        ldy pg_order+1
        cmp a_score,y
        beq @tie
@name:  txa
        jsr actor_name
        ldx #0
@l:     lda ui_buf,x
        beq @w
        inx
        bne @l
@w:     lda #<s_leads
        sta ui_ptr
        lda #>s_leads
        sta ui_ptr+1
        jsr str_cat
        jsr set_ptr_buf
        jmp @draw
@tie:   lda #<s_tied
        sta ui_ptr
        lda #>s_tied
        sta ui_ptr+1
@draw:  lda #4
        sta ui_row
        lda #2
        sta ui_col
        lda #0
        jsr text_big
        ldx #0
        lda cfg_teams
        beq @lim
        lda #<s_red_team
        sta ui_ptr
        lda #>s_red_team
        sta ui_ptr+1
        jsr str_cat
        lda team_score
        jsr num_str_at
        lda #' '
        sta ui_buf,x
        inx
        sta ui_buf,x
        inx
        lda #<s_blue_team
        sta ui_ptr
        lda #>s_blue_team
        sta ui_ptr+1
        jsr str_cat
        lda team_score+1
        jsr num_str_at
        jmp @small
@lim:   lda #<s_i_score
        sta ui_ptr
        lda #>s_i_score
        sta ui_ptr+1
        jsr str_cat
        lda cfg_score_limit
        jsr num_str_at
        lda cfg_type              ; oddball / KOTH limits are minutes
        cmp #2
        beq :+
        cmp #3
        bne @small
:       lda #<s_min
        sta ui_ptr
        lda #>s_min
        sta ui_ptr+1
        jsr str_cat
@small: jsr set_ptr_buf
        lda #6
        sta ui_row
        lda #2
        sta ui_col
        jmp text_small
ps_lead_lo: .byte <s_red_leads, <s_blue_leads
ps_lead_hi: .byte >s_red_leads, >s_blue_leads

s_resume:       .byte "RESUME", 0
an_magic:       .byte "HCE1"
an_default:     .word s_an_p1, s_an_p2
s_an_p1:        .byte "PLAYER 1", 0
s_an_p2:        .byte "PLAYER 2", 0
s_red_leads:    .byte "RED TEAM LEADS", 0
s_blue_leads:   .byte "BLUE TEAM LEADS", 0
s_leads:        .byte " LEADS", 0
s_tied:         .byte "TIED GAME", 0

s_continue:     .byte "CONTINUE", 0
s_start_game:   .byte "START GAME", 0
s_hdr_pcr:      .byte "POSTGAME CARNAGE REPORT", 0
s_choose_teams: .byte "CHOOSE TEAMS USING D-PAD", 0
s_ffa_note:     .byte "FREE FOR ALL", 0
s_red:          .byte "RED", 0
s_blue:         .byte "BLUE", 0
s_bots_colon:   .byte "BOTS: ", 0
; Decode without touching skill/profile/save state. Invalid $C0 is normal.
inventory_mode:
        lda st_skill
        bmi @normal
        and #ST_AW_SANDBOX
        beq @map
        lda #2
        rts
@map:   lda #1
        rts
@normal:lda #0
        rts
inventory_bits: .byte ST_AW_OFF, 0, ST_AW_SANDBOX
inventory_names: .word s_aw_off, s_aw_on, s_aw_sandbox
inventory_hints: .word s_aw_hint_off, s_aw_hint_on, s_aw_hint_sandbox
s_aw_off:       .byte "INVENTORY: MAP DEFAULT", 0
s_aw_on:        .byte "INVENTORY: MAP CYCLE", 0
s_aw_sandbox:   .byte "INVENTORY: SANDBOX", 0
s_aw_hint_off:  .byte "TWO SLOTS / NORMAL PICKUPS", 0
s_aw_hint_on:   .byte "SELECT CYCLES MAP WEAPONS", 0
s_aw_hint_sandbox: .byte "ALL 10 / EXTRA START AMMO", 0
s_skill_colon:  .byte "SKILL: ", 0
skill_names:    .word s_easy, s_normal, s_heroic, s_legendary
s_easy:         .byte "EASY", 0
s_normal:       .byte "NORMAL", 0
s_heroic:       .byte "HEROIC", 0
s_legendary:    .byte "LEGENDARY", 0
s_i_map:        .byte "MAP: ", 0
s_i_rules:      .byte "GAME RULES: ", 0
s_i_mode:       .byte "MODE: ", 0
s_i_players:    .byte "NUMBER OF PLAYERS: ", 0
s_i_score:      .byte "SCORE LIMIT: ", 0
s_i_time:       .byte "TIME LIMIT: ", 0
s_team_game:    .byte "TEAM GAME", 0
s_ffa:          .byte "FREE FOR ALL", 0
s_none:         .byte "NONE", 0
s_min:          .byte " MINUTES", 0
s_pcr_cols:     .byte "PLAYER    KILLS DEATHS SCORE", 0
s_red_wins:     .byte "RED TEAM WINS", 0
s_blue_wins:    .byte "BLUE TEAM WINS", 0
s_tie:          .byte "TIE GAME", 0
s_wins:         .byte " WINS", 0
s_red_team:     .byte "RED TEAM ", 0
s_blue_team:    .byte "BLUE TEAM ", 0
; CE random player names (ui.map random_player_names) for the six bots
bot_names:      .word bn0, bn1, bn2, bn3, bn4, bn5
bn0:            .byte "BUTCHER", 0
bn1:            .byte "SNAKE", 0
bn2:            .byte "SHADOW", 0
bn3:            .byte "KILLER", 0
bn4:            .byte "PENGUIN", 0
bn5:            .byte "HOLLYWOOD", 0



; An optional one-player input scheme, independent of profiles and join count.
pre_controls:
        lda zap_device
        sta zap_menu_device
        ; Entries 40..47 follow the map preview (8..39) and precede no UI art.
        ldx #0
@hide:  lda #$FF
        sta OAM_PAGE0+160,x
        inx
        inx
        inx
        inx
        cpx #32
        bne @hide
        lda st_humans
        cmp #1
        bne @two
        lda zap_choice
        cmp #1
        beq @text
        lda zap_device
        bne @icon
        lda zap_choice
        cmp #2
        bne @text
@icon:  lda #249
        sta disp_sp+1
        ldx #0
@cell:  lda #55
        cpx #16
        bcc :+
        lda #71
:       sta OAM_PAGE0+160,x
        txa
        lsr a
        ora #$C1
        sta OAM_PAGE0+161,x
        lda #3
        sta OAM_PAGE0+162,x
        txa
        and #12
        asl a
        clc
        adc #208
        sta OAM_PAGE0+163,x
        inx
        inx
        inx
        inx
        cpx #32
        bne @cell
@text:  ldx zap_choice
        lda zap_ctl_lo,x
        sta ui_ptr
        lda zap_ctl_hi,x
        bne @draw
@two:   lda #<zap_two
        sta ui_ptr
        lda #>zap_two
@draw:  sta ui_ptr+1
        lda #3
        sta ui_col
        lda #22
        sta ui_row
        lda #26
        jmp text_small_pad
zap_ctl_lo: .byte <zap_auto, <zap_pad, <zap_gun
zap_ctl_hi: .byte >zap_auto, >zap_pad, >zap_gun
zap_auto: .byte "SELECT: INPUT AUTO", 0
zap_pad:  .byte "SELECT: CONTROLLER ONLY", 0
zap_gun:  .byte "SELECT: PAD + ZAPPER (CRT)", 0
zap_two:  .byte "2 PLAYERS / 2 CONTROLLERS", 0
