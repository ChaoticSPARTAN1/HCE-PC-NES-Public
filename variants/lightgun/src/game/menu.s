; Classic Xbox Halo: Combat Evolved Main Menu State Machine & 3D Ring Overlay
; Mirrors Xbox Main Menu Flow (Start -> Main Menu -> Multiplayer -> Map -> Gametype -> Slayer)
; with unimplemented features visibly greyed out (Pal 3) & Bank 63 Quadrant 3 ExGrafix overlay.
.include "../engine/mmc5.inc"
.include "../game/game.inc"
.include "../../build/data/menu_tile_ids.inc"

MENU_RING_FIRST = 768
MENU_RING_COUNT = 24

.segment "ZEROPAGE"
menu_screen:       .res 1
menu_cursor:       .res 1
menu_ring_idx:     .res 1
menu_dirty:        .res 1
menu_ring_pending: .res 1
menu_ring_shown:   .res 1
menu_row_i:        .res 1
menu_col_i:        .res 1
menu_attr_cur:     .res 1
menu_sled_rem:     .res 1
box_r0:            .res 1
box_r1:            .res 1
box_c0:            .res 1
box_c1:            .res 1

.segment "RAM_BSS"
menu_deny_timer: .res 1

.segment "GAMECODE"

.proc menu_load_palettes
    lda #($80 | BANK_META1)
    sta MMC5_PRG_8000
    ldx #15
:   lda menu_bg_pal_a,x
    sta pal_buf_a,x
    lda menu_bg_pal_b,x
    sta pal_buf_b,x
    lda menu_spr_pal_a,x
    sta spr_pal_a,x
    lda menu_spr_pal_b,x
    sta spr_pal_b,x
    dex
    bpl :-
    lda #3
    sta bg_chr_quad
    lda #1
    sta pal_dirty
    lda #($80 | BANK_META0)
    sta MMC5_PRG_8000
    rts
.endproc

.proc menu_init
    lda #MENU_PRESS_START
    sta menu_screen
    lda #0
    sta menu_cursor
    sta menu_ring_idx
    sta menu_ring_pending
    sta menu_ring_shown
    sta menu_deny_timer
    lda #1
    sta menu_dirty
    jsr menu_load_palettes
    rts
.endproc

; Set ptr1 = WRAM SLED operand for (A=row, gtmp0=col)
.proc menu_set_cell_ptr
    tax
    lda gtmp0
    cmp row_sled_rem,x
    bcs @next_pg
    lda row_sled_page,x
    sta ptr1+1
    ldy gtmp0
    lda row_sled_off,x
    clc
    adc times5_tbl,y
    sta ptr1
    rts
@next_pg:
    sec
    sbc row_sled_rem,x
    tay
    lda row_sled_page,x
    clc
    adc #$01
    sta ptr1+1
    lda times5_tbl,y
    clc
    adc #$01
    sta ptr1
    rts
.endproc

; Update standard 16x16 NES attribute byte inside COMP_EXRAM[0..55] for (menu_row_i, menu_col_i, menu_attr_cur=0..3)
; Preserves all tmp* ZP slots (uses only A, X, Y + stack).
.proc menu_set_attr
    ldx menu_row_i
    lda attr_row_base,x
    ldy menu_col_i
    clc
    adc attr_col_div4,y
    pha                     ; stack: byte_idx
    lda attr_row_quad,x
    ora attr_col_quad,y
    tay                     ; Y = quad 0..3
    pla
    tax                     ; X = byte_idx 0..55
    lda COMP_EXRAM,x
    and attr_clr_mask,y
    pha                     ; stack: masked attr byte
    tya
    ldy menu_attr_cur
    ora attr_pal_sh2,y      ; A = pal*4 + quad
    tay
    pla
    ora attr_pal_bits,y
    sta COMP_EXRAM,x
    rts
.endproc

; Write 1 tile (A=tid, menu_attr_cur=pal 0..3) at (menu_row_i, menu_col_i)
.proc menu_put_tile
    pha
    lda menu_col_i
    sta gtmp0
    lda menu_row_i
    jsr menu_set_cell_ptr
    ldy #0
    pla
    sta (ptr1),y
    jmp menu_set_attr
.endproc

; Stamp 0-terminated uppercase ASCII string at (ptr0) starting at (A=row, X=col, Y=pal 0..3)
.proc menu_draw_text
    sta menu_row_i
    stx menu_col_i
    sty menu_attr_cur
@char_lp:
    ldy #0
    lda (ptr0),y
    beq @done_txt
    cmp #$3E                ; '>' cursor glyph
    bne @norm_ascii
    lda #MENU_TILE_CUR
    jmp @emit_ch
@norm_ascii:
    sec
    sbc #32
    tax
    lda menu_ascii_tids,x
@emit_ch:
    jsr menu_put_tile
    inc menu_col_i
    inc ptr0
    bne :+
    inc ptr0+1
:   jmp @char_lp
@done_txt:
    rts
.endproc

; Draw chamfered Xbox Blue Box over rows [box_r0..box_r1], cols [box_c0..box_c1] (Pal 1)
.proc menu_draw_box
    lda #1
    sta menu_attr_cur
    lda box_r0
    sta menu_row_i
@row_lp:
    lda box_c0
    sta menu_col_i
@col_lp:
    lda menu_row_i
    cmp box_r0
    bne @chk_bot_r
    lda menu_col_i
    cmp box_c0
    bne @top_mid
    lda #MENU_TILE_BOX_TL
    jmp @put
@top_mid:
    cmp box_c1
    bne @top_edge
    lda #MENU_TILE_BOX_TR
    jmp @put
@top_edge:
    lda #MENU_TILE_BOX_T
    jmp @put

@chk_bot_r:
    cmp box_r1
    bne @mid_r
    lda menu_col_i
    cmp box_c0
    bne @bot_mid
    lda #MENU_TILE_BOX_BL
    jmp @put
@bot_mid:
    cmp box_c1
    bne @bot_edge
    lda #MENU_TILE_BOX_BR
    jmp @put
@bot_edge:
    lda #MENU_TILE_BOX_B
    jmp @put

@mid_r:
    lda menu_col_i
    cmp box_c0
    bne @mid_right
    lda #MENU_TILE_BOX_L
    jmp @put
@mid_right:
    cmp box_c1
    bne @mid_fill
    lda #MENU_TILE_BOX_R
    jmp @put
@mid_fill:
    lda #MENU_TILE_PANEL

@put:
    jsr menu_put_tile
    lda menu_col_i
    cmp box_c1
    bcs @next_row
    inc menu_col_i
    jmp @col_lp
@next_row:
    lda menu_row_i
    cmp box_r1
    bcs @done_box
    inc menu_row_i
    jmp @row_lp
@done_box:
    rts
.endproc

; Stamp Classic 2001 Xbox HALO Logo + Chamfered Blue Box Menu into SLED_START & COMP_EXRAM
.proc menu_stamp_bg
    lda #($80 | BANK_META1)
    sta MMC5_PRG_8000

    ; 1. Official 2001 Bungie 24x3 HALO Logo at rows 0..2, cols 4..27 (Pal 2; tid=0 lets 3D Ring shine through!)
    ldx #0
    lda #0
    sta gtmp1               ; 0..2 row offset
@logo_r:
    lda gtmp1
    sta menu_row_i
    lda #4
    sta menu_col_i
@logo_c:
    lda menu_logo_tids,x
    stx tmp2
    beq @logo_skip          ; tid=0 lets 3D Halo Ring pass cleanly through transparent corners!
    pha
    lda #2
    sta menu_attr_cur
    pla
    jsr menu_put_tile
@logo_skip:
    ldx tmp2
    inx
    inc menu_col_i
    lda menu_col_i
    cmp #28
    bcc @logo_c
    inc gtmp1
    lda gtmp1
    cmp #3
    bcc @logo_r

    ; Subtitle pill "  COMBAT EVOLVED  " at row 3, col 7 (rows 0..3 Pal 2)
    lda #<str_subtitle
    sta ptr0
    lda #>str_subtitle
    sta ptr0+1
    lda #3
    ldx #7
    ldy #2
    jsr menu_draw_text

    ; 1.5 "- NES LIGHT GUN -" badge at row 4, col 7 (Pal 2, uses Bank 384 crisp font!)
    lda #<str_nlg
    sta ptr0
    lda #>str_nlg
    sta ptr0+1
    lda #4
    ldx #7
    ldy #2
    jsr menu_draw_text

    ; Screen 0 (PRESS START) vs Submenus 1..4
    lda menu_screen
    bne @chk_submenus

    ; ---- Screen 0: Chamfered PRESS START Blue Box (rows 20..22, cols 8..23, 16x16 aligned) ----
    lda #20
    sta box_r0
    lda #22
    sta box_r1
    lda #8
    sta box_c0
    lda #23
    sta box_c1
    jsr menu_draw_box

    lda #<str_press_start
    sta ptr0
    lda #>str_press_start
    sta ptr0+1
    lda frame_lo
    and #$20
    beq :+
    ldy #1
    jmp :++
:   ldy #2
:   lda #21
    ldx #9
    jsr menu_draw_text
    jmp @done_stamp

@chk_submenus:
    ; ---- Screens 1..5: Chamfered Xbox Blue Box (rows 8..21, cols 4..23, exact 16x16 aligned) ----
    lda #8
    sta box_r0
    lda #21
    sta box_r1
    lda #4
    sta box_c0
    lda #23
    sta box_c1
    jsr menu_draw_box

    ; Keep top-left & top-right corners Pal 2 matching row 8..9 highlight bar cleanly
    lda #2
    sta menu_attr_cur
    lda #8
    sta menu_row_i
    lda #4
    sta menu_col_i
    lda #MENU_TILE_BOX_TL
    jsr menu_put_tile
    lda #23
    sta menu_col_i
    lda #MENU_TILE_BOX_TR
    jsr menu_put_tile
    lda #9
    sta menu_row_i
    lda #4
    sta menu_col_i
    lda #MENU_TILE_BOX_L
    jsr menu_put_tile
    lda #23
    sta menu_col_i
    lda #MENU_TILE_BOX_R
    jsr menu_put_tile

    ; Header highlight bar at row 8, cols 5..22 (Pal 2 electric blue bar)
    ldx menu_screen
    lda scr_title_lo,x
    sta ptr0
    lda scr_title_hi,x
    sta ptr0+1
    lda #8
    ldx #5
    ldy #2
    jsr menu_draw_text

    ; Glowing horizontal divider at row 9, cols 5..22 (Pal 2 matches row 8 16x16 band cleanly!)
    lda #9
    sta menu_row_i
    lda #5
    sta menu_col_i
    lda #2
    sta menu_attr_cur
@hl_lp:
    lda #MENU_TILE_HLINE
    jsr menu_put_tile
    inc menu_col_i
    lda menu_col_i
    cmp #23
    bcc @hl_lp

    ; Stamp up to 5 menu rows (rows = 10, 12, 14, 16, 18 -> 16x16 isolated bands!) inside cols 5..22
    ldx menu_screen
    lda scr_count_tbl,x
    sta sp_cnt              ; item count
    lda scr_base_tbl,x
    sta sp_idx              ; index into flat item arrays
    lda #0
    sta tmp3                ; local row index 0..4

@item_lp:
    lda #10
    clc
    adc tmp3
    adc tmp3
    sta tmp2                ; screen row

    ldx sp_idx
    lda item_en_tbl,x
    beq @row_grey
    lda tmp3
    cmp menu_cursor
    beq @row_sel
    ldy #1                  ; Active unselected (white text on midnight blue Pal 1)
    jmp @got_row_pal
@row_sel:
    ldy #2                  ; Selected active (white text on electric Xbox highlight bar Pal 2)
    jmp @got_row_pal
@row_grey:
    ldy #0                  ; Greyed-out / dimmed cobalt feature (authentic Xbox Halo dimmed blue on midnight blue)
@got_row_pal:
    sty tmp1

    ; Stamp '>' cursor at col 5 if selected, else seamless Blue Box fill MENU_TILE_PANEL
    ; Keep col 5 Pal 1 on dimmed/greyed rows so left box border (cols 4..5) stays solid bright white!
    lda tmp2
    sta menu_row_i
    lda #5
    sta menu_col_i
    cpy #0
    bne @use_row_pal
    lda #1
    jmp @set_cur_attr
@use_row_pal:
    tya
@set_cur_attr:
    sta menu_attr_cur
    lda tmp3
    cmp menu_cursor
    bne :+
    lda #MENU_TILE_CUR
    jmp :++
:   lda #MENU_TILE_PANEL
:   jsr menu_put_tile

    ; Draw 16-char item label at cols 6..21 (preserving col 22..23 right border Pal 1!)
    ldx sp_idx
    cpx #20
    bne @chk_opt_str
    lda zap_burst_en
    beq @burst_off_str
    lda #<str_i_burst_on
    sta ptr0
    lda #>str_i_burst_on
    jmp @draw_item_str
@burst_off_str:
    lda #<str_i_burst_off
    sta ptr0
    lda #>str_i_burst_off
    jmp @draw_item_str
@chk_opt_str:
    cpx #21
    bne @chk_aid_str
    ldy zap_opt_mode
    lda opt_str_lo,y
    sta ptr0
    lda opt_str_hi,y
    jmp @draw_item_str
@chk_aid_str:
    cpx #22
    bne @norm_item_str
    ldy zap_aim_aid
    lda aid_str_lo,y
    sta ptr0
    lda aid_str_hi,y
    jmp @draw_item_str
@norm_item_str:
    lda item_str_lo,x
    sta ptr0
    lda item_str_hi,x
@draw_item_str:
    sta ptr0+1
    lda tmp2
    ldx #6
    ldy tmp1
    jsr menu_draw_text

    inc sp_idx
    inc tmp3
    dec sp_cnt
    beq :+
    jmp @item_lp
:

    ; Optional "MULTIPLAYER ONLY" notice at row 20, col 6 (inside bottom of box) or footer at row 23
    lda menu_deny_timer
    bne @show_unavail
    lda #<str_footer
    sta ptr0
    lda #>str_footer
    sta ptr0+1
    lda #23
    ldx #4
    ldy #1
    jsr menu_draw_text
    jmp @done_stamp
@show_unavail:
    lda #<str_unavail
    sta ptr0
    lda #>str_unavail
    sta ptr0+1
    lda #20
    ldx #6
    ldy #2
    jsr menu_draw_text

@done_stamp:
    lda #($80 | BANK_META0)
    sta MMC5_PRG_8000
    rts
.endproc

; menu_tick implementation lives in src/game/calib.s (CODE2) to keep GAMECODE well under limit.

.segment "META1"
attr_row_base:
    .repeat 28, R
        .byte (R / 4) * 8
    .endrepeat
attr_col_div4:
    .repeat 32, C
        .byte C / 4
    .endrepeat
attr_row_quad:
    .repeat 28, R
        .byte (R & 2)
    .endrepeat
attr_col_quad:
    .repeat 32, C
        .byte (C >> 1) & 1
    .endrepeat
attr_clr_mask:  .byte $FC, $F3, $CF, $3F
attr_pal_sh2:   .byte $00, $04, $08, $0C
attr_pal_bits:
    .byte $00, $00, $00, $00
    .byte $01, $04, $10, $40
    .byte $02, $08, $20, $80
    .byte $03, $0C, $30, $C0

str_subtitle:     .asciiz "  COMBAT EVOLVED  "
str_nlg:          .asciiz "- NES LIGHT GUN - "
str_press_start:  .asciiz "  PRESS START "
str_footer:       .asciiz " (A) SELECT (B) BACK"
str_unavail:      .asciiz "MULTIPLAYER ONLY"

str_t_main:       .asciiz "MAIN MENU         "
str_t_mp:         .asciiz "MULTIPLAYER       "
str_t_map:        .asciiz "SELECT LEVEL      "
str_t_game:       .asciiz "SELECT GAMETYPE   "
str_t_settings:   .asciiz "SETTINGS          "
str_t_gameover:   .asciiz "GAME OVER         "

scr_title_lo:     .byte 0, <str_t_main, <str_t_mp, <str_t_map, <str_t_game, <str_t_settings, <str_t_gameover
scr_title_hi:     .byte 0, >str_t_main, >str_t_mp, >str_t_map, >str_t_game, >str_t_settings, >str_t_gameover

str_i_camp:       .asciiz "CAMPAIGN        "
str_i_mp:         .asciiz "MULTIPLAYER     "
str_i_sett:       .asciiz "SETTINGS        "
str_i_prof:       .asciiz "PROFILES        "
str_i_cred:       .asciiz "CREDITS         "

str_i_3bots:      .asciiz "1P VS 3 BOTS    "
str_i_split:      .asciiz "SPLIT SCREEN    "
str_i_link:       .asciiz "SYSTEM LINK     "
str_i_edit:       .asciiz "EDIT GAMETYPES  "

str_i_bc:         .asciiz "BATTLE CREEK    "
str_i_bg:         .asciiz "BLOOD GULCH     "
str_i_he:         .asciiz "HANG EM HIGH    "
str_i_ch:         .asciiz "CHIRON TL-34    "
str_i_dm:         .asciiz "DAMNATION       "

str_i_slayer:     .asciiz "SLAYER          "
str_i_ctf:        .asciiz "CAPTURE THE FLAG"
str_i_odd:        .asciiz "ODDBALL         "
str_i_koth:       .asciiz "KING OF THE HILL"
str_i_race:       .asciiz "RACE            "

str_i_zcal:       .asciiz "ZAPPER CALIBRATE"
str_i_burst_on:   .asciiz "AUTO BURST: ON  "
str_i_burst_off:  .asciiz "AUTO BURST: OFF "
str_i_opt_auto:   .asciiz "OPTICAL HIT:AUTO"
str_i_opt_on:     .asciiz "OPTICAL HIT:ON  "
str_i_opt_off:    .asciiz "OPTICAL HIT:OFF "
str_i_aid_fast:   .asciiz "AIM AID: FAST   "
str_i_aid_beacon: .asciiz "AIM AID: BEACON "
str_i_aid_autobn: .asciiz "AIM AID: AUTO-BN"
str_i_aid_classic:.asciiz "AIM AID: CLASSIC"
str_i_cal_rst:    .asciiz "RESET CALIBRATE "
str_i_rematch:    .asciiz "REMATCH         "
str_i_mainmenu:   .asciiz "MAIN MENU       "

opt_str_lo:
    .byte <str_i_opt_auto, <str_i_opt_on, <str_i_opt_off
opt_str_hi:
    .byte >str_i_opt_auto, >str_i_opt_on, >str_i_opt_off
aid_str_lo:
    .byte <str_i_aid_fast, <str_i_aid_beacon, <str_i_aid_autobn, <str_i_aid_classic
aid_str_hi:
    .byte >str_i_aid_fast, >str_i_aid_beacon, >str_i_aid_autobn, >str_i_aid_classic

item_str_lo:
    .byte <str_i_camp, <str_i_mp, <str_i_sett, <str_i_prof, <str_i_cred
    .byte <str_i_3bots, <str_i_split, <str_i_link, <str_i_edit
    .byte <str_i_bc, <str_i_bg, <str_i_he, <str_i_ch, <str_i_dm
    .byte <str_i_slayer, <str_i_ctf, <str_i_odd, <str_i_koth, <str_i_race
    .byte <str_i_zcal, <str_i_burst_on, <str_i_opt_auto, <str_i_aid_fast, <str_i_cal_rst
    .byte <go_res_str, <go_score_str, <str_i_rematch, <str_i_mainmenu
item_str_hi:
    .byte >str_i_camp, >str_i_mp, >str_i_sett, >str_i_prof, >str_i_cred
    .byte >str_i_3bots, >str_i_split, >str_i_link, >str_i_edit
    .byte >str_i_bc, >str_i_bg, >str_i_he, >str_i_ch, >str_i_dm
    .byte >str_i_slayer, >str_i_ctf, >str_i_odd, >str_i_koth, >str_i_race
    .byte >str_i_zcal, >str_i_burst_on, >str_i_opt_auto, >str_i_aid_fast, >str_i_cal_rst
    .byte >go_res_str, >go_score_str, >str_i_rematch, >str_i_mainmenu

.segment "RODATA"
scr_base_tbl:     .byte 0, 0, 5, 9, 14, 19, 24
scr_count_tbl:    .byte 0, 5, 4, 5, 5, 5, 4
item_en_tbl:
    .byte 0, 1, 1, 0, 0
    .byte 1, 0, 0, 0
    .byte 1, 0, 0, 0, 0
    .byte 1, 1, 1, 0, 0
    .byte 1, 1, 1, 1, 1
    .byte 1, 1, 1, 1
