; HaloCE-NES front end: Halo CE (Xbox) style menus, pregame lobby and the
; Postgame Carnage Report. Runs with BANK04 mapped at $A000 (the engine does
; BANK_A000 #4 / jsr ui_frontend or ui_postgame). Long texts live in BANK06,
; background nametables / sprite pictures in BANK07 (read through UIFIXED).
.include "uihdr.inc"
.include "zapper.inc"
.import a_kills, a_deaths, a_score, a_team, a_flags, team_score, gm_winner
.import init_pregame, upd_pregame, init_postgame, upd_postgame
.import init_options, upd_options, init_keyboard, upd_keyboard, init_edittype, upd_edittype
.export ui_frontend, ui_postgame
.export game_cfg, cfg_map, cfg_type, cfg_teams, cfg_score_limit, cfg_time_limit
.export cfg_humans, cfg_bots, cfg_bot_skill, cfg_p1_team, cfg_p2_team, cfg_shields
.export cfg_tracker, cfg_weapons, cfg_controls, cfg_sens, cfg_p2_controls, cfg_p2_sens
.export cfg_lives, cfg_health, cfg_respawn, cfg_growth, cfg_invisible, cfg_infgren
.export cfg_equip, cfg_objectives, cfg_opt1, cfg_opt2, cfg_variant, cfg_allwpn, cfg_rumble, cfg_p2_rumble


; screens
; menus (st_menu)
; actions: $00-$3F screen, $40|m menu m, $80|k special k

; ---------------------------------------------------------------- game_cfg
.segment "BSS2"
game_cfg:
cfg_map:         .res 1   ; 0-18 (contract map ids)
cfg_type:        .res 1   ; 0 Slayer, 1 CTF, 2 Oddball, 3 KOTH, 4 Race
cfg_teams:       .res 1   ; 0 FFA, 1 teams
cfg_score_limit: .res 1   ; kills / captures / minutes / laps
cfg_time_limit:  .res 1   ; minutes, 0 = none
cfg_humans:      .res 1   ; 1 or 2 (split screen)
cfg_bots:        .res 1   ; 0-6
cfg_bot_skill:   .res 1   ; 0 Easy, 1 Normal, 2 Heroic, 3 Legendary
cfg_p1_team:     .res 1   ; 0 red, 1 blue
cfg_p2_team:     .res 1
cfg_shields:     .res 1   ; 1 on
cfg_tracker:     .res 1   ; 1 motion tracker shows other players
cfg_weapons:     .res 1   ; CE weapon set 0 Normal,1 Pistols,2 Rifles,3 Plasma,4 Sniper,5 No sniping,6 Rockets,7 Shotguns,8 Short range,9 Human
cfg_controls:    .res 1   ; P1 bit0 southpaw, bit4 optional pistol held fire
cfg_sens:        .res 1   ; P1 look sensitivity 1-10
cfg_p2_controls: .res 1
cfg_p2_sens:     .res 1
cfg_lives:       .res 1   ; 0 infinite, else lives
cfg_health:      .res 1   ; max health in % / 10 (5,10,15,20,30,40)
cfg_respawn:     .res 1   ; seconds (0,5,10,15)
cfg_growth:      .res 1   ; respawn growth seconds (0,5,10,15)
cfg_invisible:   .res 1   ; 1 all players invisible
cfg_infgren:     .res 1   ; 1 infinite grenades
cfg_equip:       .res 1   ; 0 custom (map) starting weapons, 1 generic
cfg_objectives:  .res 1   ; 0 motion tracker, 1 nav points, 2 none
cfg_opt1:        .res 1   ; type option: slayer kill-in-order, ctf assault, oddball ball type, koth moving hill, race type
cfg_opt2:        .res 1   ; ctf flag-at-home, oddball speed with ball
cfg_variant:     .res 1   ; gametype list index chosen
cfg_allwpn:      .res 1   ; 1 (default) all map weapons carried, Select cycles, spawns top up ammo; 0 = CE pickups
cfg_rumble:      .res 1   ; P1 profile: SNES rumble pad on port 1, 0 off (default), 1 low, 2 medium, 3 high
cfg_p2_rumble:   .res 1   ; P2 profile: the same for port 2

.segment "BANK04"
.include "core.inc"

; ================================================================ entry points
; Boot -> title -> menus -> pregame lobby. Returns when a match should start.
ui_frontend:
        jsr ui_common_init
        lda #SONG_MENU
        jsr music_play
        lda #S_TITLE
        ldx st_magic
        cpx #$A5
        bne :+
        lda #S_PREGAME            ; back from a match: CE returns to the lobby
:       sta ui_next
        jmp ui_loop

; Postgame Carnage Report for the match that just ended. Returns on A/Start.
ui_postgame:
        jsr ui_common_init
        lda #SONG_POSTGAME
        jsr music_play
        lda #$A5
        sta st_magic
        lda #S_POSTGAME
        sta ui_next
        ; fall through

ui_loop:
        lda ui_next
        bmi @run
        jsr screen_build
@run:   jsr read_input
        lda ui_scr
        ldx #upd_tab-init_tab
        jsr call_screen
        lda ui_action             ; deferred action from a BANK05/BANK12 screen
        cmp #$FF
        beq :+
        ldx #$FF
        stx ui_action
        jsr do_action
:       lda ui_exit
        bne @leave
        jsr frame_end
        jmp ui_loop
@leave:
.ifdef SOURCE_MENU_AUDIO
        .import source_menu_stop
        jsr source_menu_stop     ; release R6/DMC IRQ before gameplay/MMC3/Zapper
.endif
        jsr fade_out
        jsr ppu_off
        jsr clear_oam
        jsr wait_nmi
        rts

; A = screen, X = table offset (0 init, upd_tab-init_tab update): call it in its bank
call_screen:
        sta u0
        asl a
        stx u1
        clc
        adc u1
        tax
        lda init_tab,x
        sta uf_dst
        lda init_tab+1,x
        sta uf_dst+1
        ldx u0
        lda scr_bank,x
        cmp #UI_BANK
        beq @local
        jmp uf_farcall
@local: jmp (uf_dst)

ui_common_init:
        lda #0
        sta ui_exit
        sta ui_live
        sta vram_queue_len
        sta nmi_ready
        lda #$FF
        sta ui_next
        sta ui_action
        jsr save_load
        rts

; Build ui_next: fade out, rendering off, init, rendering on, fade in.
screen_build:
        jsr fade_out
        jsr ppu_off
        lda #0
        sta ui_live
        sta vram_queue_len
        sta nmi_ready
        lda ui_next
        sta ui_scr
        lda #$FF
        sta ui_next
        jsr clear_oam
        lda ui_scr
        ldx #0
        jmp call_screen           ; init routines end with `jmp screen_show`

init_tab:
        .word init_title, init_menu, init_join, init_gametype, init_map
        .word init_pregame, init_options, init_keyboard, init_edittype, init_alert
        .word init_postgame
upd_tab:
        .word upd_title, upd_menu, upd_join, upd_gametype, upd_map
        .word upd_pregame, upd_options, upd_keyboard, upd_edittype, upd_alert
        .word upd_postgame
scr_bank:
        .byte UI_BANK, UI_BANK, UI_BANK, UI_BANK, UI_BANK
        .byte <.bank(init_pregame), <.bank(init_options), <.bank(init_keyboard), <.bank(init_edittype), UI_BANK
        .byte <.bank(init_postgame)

; ================================================================ input / frame
read_input:
        lda pad_new
        ldx #0
        stx pad_new
        sta ui_in
        lda pad_new+1
        stx pad_new+1
        sta ui_in2
        lda pad_held              ; auto-repeat for the d-pad (player 1)
        and #$0F
        beq @none
        cmp ui_holdb
        bne @reset
        inc ui_holdc
        lda ui_holdc
        cmp #22
        bcc @r
        lda #17
        sta ui_holdc
        lda pad_held
        and #$0F
        ora ui_in
        sta ui_in
@r:     rts
@reset: sta ui_holdb
@none:  sta ui_holdb
        lda #0
        sta ui_holdc
        rts

frame_end:
        lda vram_queue_len
        beq :+
        lda #1
        sta nmi_ready
:       jmp wait_nmi

save_load:
        ldx #3
@sig:   lda SAVE_SIG,x
        cmp save_magic,x
        bne @init
        dex
        bpl @sig
        jsr save_sum
        lda u0
        cmp SAVE_SUM
        bne @init
        lda u1
        cmp SAVE_SUM+1
        bne @init
        lda st_magic
        cmp #$A5
        bne :+
        rts
:
        ldx #7
@last:  lda SAVE_LAST,x
        sta st_variant,x
        dex
        bpl @last
        jmp sanitize
@init:  ldx #0                    ; fresh save: default profiles, empty slots
        lda #0
@z:     sta SAVE_SIG,x
        inx
        cpx #<(SAVE_END-SAVE_SIG)
        bne @z
        ldx #3
@s2:    lda save_magic,x
        sta SAVE_SIG,x
        dex
        bpl @s2
        lda #1
        sta SAVE_VER
        ldx #0                    ; profiles "PLAYER 1".."PLAYER 4", sensitivity 3
        ldy #0
@p:     lda s_player1,y
        beq @pe
        sta SAVE_PROF,x
        inx
        iny
        bne @p
@pe:    ; patch the digit later; write remaining profiles by copy
        lda #2
        sta SAVE_PROF+PR_SENS
        lda #0
        sta SAVE_PROF+PR_CONTROLS
        ldx #PREC_SIZE
@cp:    lda SAVE_PROF-PREC_SIZE,x
        sta SAVE_PROF,x
        inx
        cpx #PREC_SIZE*4
        bne @cp
        lda #'2'
        sta SAVE_PROF+PREC_SIZE+7
        lda #'3'
        sta SAVE_PROF+PREC_SIZE*2+7
        lda #'4'
        sta SAVE_PROF+PREC_SIZE*3+7
        lda #0
        sta st_variant
        sta st_map
        lda #3
        sta st_bots
        lda #1 | ST_AW_OFF       ; fresh save: normal two-slot inventory
        sta st_skill
        lda #0
        sta st_team1
        sta st_prof1
        lda #1
        sta st_team2
        sta st_prof2
        jsr save_commit
@r:     rts

sanitize:
        lda st_map
        cmp #NUM_MAPS
        bcc :+
        lda #0
        sta st_map
:       lda st_bots
        cmp #7
        bcc :+
        lda #3
        sta st_bots
:       lda st_skill
        and #3 | ST_AW_MASK       ; preserve legacy ON/OFF and bot skill
        cmp #ST_AW_MASK
        bcc :+
        and #3                   ; invalid $C0 encoding -> normal
        ora #ST_AW_OFF
:       sta st_skill
        lda st_team1
        and #1
        sta st_team1
        lda st_team2
        and #1
        sta st_team2
        lda st_prof1
        and #3
        sta st_prof1
        lda st_prof2
        and #3
        sta st_prof2
        jsr var_count
        cmp st_variant
        beq :+
        bcs @r
:       lda #0
        sta st_variant
@r:     rts

save_magic: .byte "HCE1"

; ================================================================ TITLE
init_title:
        lda #0
        jsr bg_load
        lda #0
        sta st_blink
        jsr title_text
        jmp screen_show

title_text:
        lda #18
        sta ui_row
        lda #9
        sta ui_col
        lda #<s_press_start
        sta ui_ptr
        lda #>s_press_start
        sta ui_ptr+1
        lda st_blink
        and #$20
        beq :+
        lda #<s_empty
        sta ui_ptr
        lda #>s_empty
        sta ui_ptr+1
:       lda #11
        jmp text_big

upd_title:
        inc st_blink
        lda st_blink
        and #$1F
        bne :+
        jsr title_text
:       lda ui_in
        and #BTN_START | BTN_A
        beq @r
        lda #SFX_CONFIRM
        jsr sfx_play
        lda #M_MAIN
        jmp goto_menu
@r:     rts


menu_desc:                        ; ui_ptr2 = descriptor of st_menu
        lda st_menu
        asl a
        tax
        lda menu_tab,x
        sta ui_ptr2
        lda menu_tab+1,x
        sta ui_ptr2+1
        rts

init_menu:
        jsr menu_desc
        ldy #MD_BG
        lda (ui_ptr2),y
        jsr bg_load
        jsr menu_desc
        ; list parameters
        ldy #MD_GET
        lda (ui_ptr2),y
        sta l_get
        iny
        lda (ui_ptr2),y
        sta l_get+1
        iny
        lda (ui_ptr2),y
        sta l_tab
        iny
        lda (ui_ptr2),y
        sta l_tab+1
        iny
        lda (ui_ptr2),y
        sta l_cnt
        iny
        lda (ui_ptr2),y
        sta l_row0
        iny
        lda (ui_ptr2),y
        sta l_col
        iny
        lda (ui_ptr2),y
        sta l_w
        iny
        lda (ui_ptr2),y
        sta l_bc0
        iny
        lda (ui_ptr2),y
        sta l_bc1
        iny
        lda (ui_ptr2),y
        sta l_vis
        ldy #MD_SLOT
        lda (ui_ptr2),y
        tax
        lda st_sel,x
        cmp l_cnt
        bcc :+
        lda #0
:       sta ui_sel
        lda #0
        sta ui_top
        jsr list_fix_top
        ; header
        jsr menu_desc
        ldy #MD_HDR+1
        lda (ui_ptr2),y
        beq @nohdr
        tax
        dey
        lda (ui_ptr2),y
        jsr header
@nohdr: lda ui_bgkind
        beq @items                ; the main menu has no panels
        ; item panel
        lda #1
        sta ui_col
        lda #4
        sta ui_row
        lda #30
        sta u1
        lda l_vis
        asl a
        clc
        adc #3
        sta u2
        jsr draw_box
        ; description panel
        jsr menu_desc
        ldy #MD_DESC+1
        lda (ui_ptr2),y
        beq @items
        lda #1
        sta ui_col
        lda #19
        sta ui_row
        lda #30
        sta u1
        lda #7
        sta u2
        jsr draw_box
@items: jsr list_draw_all
        jsr menu_draw_desc
        jsr menu_legend
        jsr menu_extra
        jmp screen_show

menu_legend:
        lda ui_bgkind
        bne @std
        ; main menu: legend inside the dark area of the title screen
        lda #22
        sta ui_row
        lda #6
        sta ui_col
        lda #<s_select
        sta ui_ptr
        lda #>s_select
        sta ui_ptr+1
        lda #6
        jsr text_small_pad
        lda #22*8-1
        sta OAM_PAGE0
        lda #SPR_A
        sta OAM_PAGE0+1
        lda #3
        sta OAM_PAGE0+2
        lda #32
        sta OAM_PAGE0+3
        rts
@std:   jmp legend_std

; screen-specific decorations of some menus
menu_extra:
        lda st_menu
        cmp #M_EDITLIST
        bne @r
        lda #24
        sta ui_row
        lda #3
        sta ui_col
        lda #<s_select_delete
        sta ui_ptr
        lda #>s_select_delete
        sta ui_ptr+1
        jmp text_small
@r:     rts

menu_draw_desc:
        jsr menu_desc
        ldy #MD_DESC+1
        lda (ui_ptr2),y
        beq @r
        lda #20
        sta ui_row
        lda #2
        sta ui_col
        ldx #28
        ldy #5
        jsr clear_rect
        jsr menu_desc
        ldy #MD_DESC
        lda (ui_ptr2),y
        sta u0
        iny
        lda (ui_ptr2),y
        sta u1
        lda ui_sel
        asl a
        tay
        lda (u0),y
        sta ui_ptr
        iny
        lda (u0),y
        sta ui_ptr+1
        lda #20
        sta ui_row
        lda #2
        sta ui_col
        jmp text_far
@r:     rts

upd_menu:
        jsr list_nav
        bcc @keys
        jsr menu_desc
        ldy #MD_SLOT
        lda (ui_ptr2),y
        tax
        lda ui_sel
        sta st_sel,x
        jsr menu_draw_desc
@keys:  lda st_menu
        cmp #M_EDITLIST
        bne @nosel
        lda ui_in
        and #BTN_SELECT
        beq @nosel
        jmp editlist_delete
@nosel: jsr pressed_ok
        bcc @b
        lda #SFX_CONFIRM
        jsr sfx_play
        jsr menu_desc
        ldy #MD_ACT
        lda (ui_ptr2),y
        sta u0
        iny
        lda (ui_ptr2),y
        sta u1
        ldy ui_sel
        lda (u0),y
        jmp do_action
@b:     lda ui_in
        and #BTN_B
        beq @r
        lda #SFX_BACK
        jsr sfx_play
        jsr menu_desc
        ldy #MD_B
        lda (ui_ptr2),y
        jmp do_action
@r:     rts

; A = action
do_action:
        cmp #$FF
        beq @r
        tax
        bmi @special
        cmp #GO_MENU
        bcs @menu
        sta ui_next
@r:     rts
@menu:  and #$3F
        jmp goto_menu
@special:
        and #$7F
        asl a
        tax
        lda special_tab+1,x
        pha
        lda special_tab,x
        pha
        rts

special_tab:
        .word sp_alert_campaign-1, sp_alert_demos-1, sp_alert_coop-1, sp_alert_syslink-1
        .word sp_split-1, sp_edit_from_mp-1, sp_edit_from_set-1, sp_name_variant-1
        .word sp_opt_game-1, sp_opt_player-1, sp_opt_item-1, sp_opt_indicator-1
        .word sp_save_variant-1, sp_edit_profile-1, sp_name_profile-1, sp_opt_controller-1
        .word sp_opt_advanced-1, sp_save_profile-1, sp_editlist_pick-1, sp_editmenu_back-1
        .word sp_to_title-1, sp_editlist_back-1, sp_to_join-1, sp_to_pregame-1
        .word sp_delete_yes-1, sp_to_editmenu-1, sp_to_editlist-1, sp_to_profedit-1
sp_alert_campaign:
        lda #0
        ldx #GO_MENU|M_MAIN
        ldy #$FF
        jmp alert
sp_alert_demos:
        lda #1
        ldx #GO_MENU|M_MAIN
        ldy #$FF
        jmp alert
sp_alert_coop:
        lda #2
        ldx #GO_MENU|M_MP
        ldy #$FF
        jmp alert
sp_alert_syslink:
        lda #3
        ldx #GO_MENU|M_MP
        ldy #$FF
        jmp alert
sp_split:
        lda #0
        sta st_jst
        sta st_jst+1
        lda st_prof1
        sta st_jsel
        lda st_prof2
        sta st_jsel+1
sp_to_join:
        lda #S_JOIN
        sta ui_next
        rts
sp_to_title:
        lda #S_TITLE
        sta ui_next
        rts
sp_to_pregame:
        lda #S_PREGAME
        sta ui_next
        rts
sp_edit_from_mp:
        lda #GO_MENU|M_MP
        bne :+
sp_edit_from_set:
        lda #GO_MENU|M_SETTINGS
:       sta st_edret
sp_to_editlist:
        lda #M_EDITLIST
        jmp goto_menu
sp_editlist_back:
        lda st_edret
        jmp do_action
sp_to_editmenu:
        lda #M_EDITMENU
        jmp goto_menu
sp_to_profedit:
        lda #M_PROFEDIT
        jmp goto_menu

; gametype editor: pick a slot (used -> edit it, empty -> step 1)
sp_editlist_pick:
        lda ui_sel
        sta st_slot
        tax
        jsr slot_ptr
        ldy #0
        lda (ui_ptr2),y
        beq @new
        jsr var_to_edit
        lda #0
        sta st_sel+3              ; edit menu cursor
        jmp sp_to_editmenu
@new:   lda #S_EDITTYPE
        sta ui_next
        rts

editlist_delete:
        ldx ui_sel
        jsr slot_ptr
        ldy #0
        lda (ui_ptr2),y
        beq @r
        lda #SFX_CONFIRM
        jsr sfx_play
        lda ui_sel
        sta st_slot
        lda #5
        ldx #X_EDITLIST
        ldy #X_DEL_YES
        jmp alert
@r:     rts

sp_delete_yes:
        ldx st_slot
        jsr slot_ptr
        lda #0
        ldy #VREC_SIZE-1
@l:     sta (ui_ptr2),y
        dey
        bpl @l
        jsr var_count             ; keep the lobby's selection valid
        cmp st_variant
        beq :+
        bcs @ok
:       lda #0
        sta st_variant
@ok:    jsr save_commit
        jmp sp_to_editlist

sp_editmenu_back:
        lda #4
        ldx #X_EDITMENU
        ldy #X_EDITLIST
        jmp alert

sp_name_variant:
        lda #<ui_edit
        sta st_kptr
        lda #>ui_edit
        sta st_kptr+1
        lda #12
        sta st_kmax
        lda #X_EDITMENU
        sta st_kret
        lda #S_KEYBOARD
        sta ui_next
        rts

sp_opt_game:
        lda ui_edit+V_TYPE
        bpl opt_go
sp_opt_player:
        lda #OPG_PLAYER
        bne opt_go
sp_opt_item:
        lda #OPG_ITEM
        bne opt_go
sp_opt_indicator:
        lda #OPG_INDICATOR
opt_go: sta st_optpage
        lda #X_EDITMENU
opt_go2:
        sta st_optret
        lda #S_OPTIONS
        sta ui_next
        rts
sp_opt_controller:
        lda #OPG_CONTROLLER
        sta st_optpage
        lda #X_PROFEDIT
        bne opt_go2
sp_opt_advanced:
        lda #OPG_ADVANCED
        sta st_optpage
        lda #X_PROFEDIT
        bne opt_go2

sp_save_variant:
        ldx st_slot
        jsr slot_ptr
        ldy #VREC_SIZE-1
@l:     lda ui_edit,y
        sta (ui_ptr2),y
        dey
        bpl @l
        jsr save_commit
        jmp sp_to_editlist

sp_edit_profile:
        lda ui_sel
        sta st_prof
        lda #0
        sta st_sel+4
        jmp sp_to_profedit

sp_name_profile:
        ldx st_prof
        jsr prof_ptr
        lda ui_ptr2
        sta st_kptr
        lda ui_ptr2+1
        sta st_kptr+1
        lda #10
        sta st_kmax
        lda #X_PROFEDIT
        sta st_kret
        lda #S_KEYBOARD
        sta ui_next
        rts

sp_save_profile:
        jsr save_commit
        lda #M_PROFILES
        jmp goto_menu

; profile list getter
get_prof_item:
        jmp get_profile_name

; custom slot getter: name or "CREATE NEW"
get_slot_item:
        tax
        jsr slot_ptr
        ldy #0
        lda (ui_ptr2),y
        beq @new
        jmp name_to_buf
@new:   lda #<s_create_new
        sta ui_ptr
        lda #>s_create_new
        sta ui_ptr+1
        rts

; ---------------------------------------------------------------- menu descriptors
menu_tab:
        .word md_main, md_mp, md_settings, md_editmenu, md_profedit, md_profiles, md_editlist
;                hdr           getter            table         cnt row col w  bc0 bc1 vis desc            actions        B              slot bg
md_main:     .word 0,            get_static,      t_main
             .byte 4, 12, 4, 13, 2, 8, 4
             .word 0,            a_main
             .byte X_TITLE, 0, 0
md_mp:       .word s_hdr_mp,     get_static,      t_mp
             .byte 4, 6, 3, 25, 1, 14, 4
             .word mpdesc_tab,   a_mp
             .byte GO_MENU|M_MAIN, 1, 1
md_settings: .word s_hdr_settings, get_static,    t_settings
             .byte 2, 6, 3, 25, 1, 14, 2
             .word 0,            a_settings
             .byte GO_MENU|M_MAIN, 2, 1
md_editmenu: .word s_hdr_editgt, get_static,      t_editmenu
             .byte 6, 6, 3, 25, 1, 14, 6
             .word editdesc_tab, a_editmenu
             .byte X_EM_BACK, 3, 1
md_profedit: .word s_hdr_editprof, get_static,    t_profedit
             .byte 4, 6, 3, 25, 1, 14, 4
             .word profdesc_tab, a_profedit
             .byte X_SAVE_PROF, 4, 1
md_profiles: .word s_hdr_profiles, get_prof_item, 0
             .byte 4, 6, 3, 25, 1, 14, 4
             .word 0,            a_profiles
             .byte GO_MENU|M_SETTINGS, 5, 1
md_editlist: .word s_hdr_editlist, get_slot_item, 0
             .byte 4, 6, 3, 25, 1, 14, 4
             .word 0,            a_editlist
             .byte X_EL_BACK, 6, 1

t_main:     .word s_campaign, s_multiplayer, s_settings, s_demos
a_main:     .byte X_CAMPAIGN, GO_MENU|M_MP, GO_MENU|M_SETTINGS, X_DEMOS
t_mp:       .word s_coop, s_split, s_syslink, s_editgt
a_mp:       .byte X_COOP, X_SPLIT, X_SYSLINK, X_EDIT_MP
mpdesc_tab: .word txt_mpdesc0, txt_mpdesc1, txt_mpdesc2, txt_mpdesc3
t_settings: .word s_player_setup, s_mp_setup
a_settings: .byte GO_MENU|M_PROFILES, X_EDIT_SET
t_editmenu: .word s_change_name, s_game_options, s_player_options, s_item_options, s_indicator_options, s_save_changes
a_editmenu: .byte X_NAME_VAR, X_OPT_GAME, X_OPT_PLAYER, X_OPT_ITEM, X_OPT_IND, X_SAVE_VAR
editdesc_tab: .word txt_editdesc0, txt_editdesc1, txt_editdesc2, txt_editdesc3, txt_editdesc4, txt_editdesc5
t_profedit: .word s_change_name, s_controller_setup, s_advanced_setup, s_save_changes
a_profedit: .byte X_NAME_PROF, X_OPT_CTRL, X_OPT_ADV, X_SAVE_PROF
profdesc_tab: .word txt_profdesc0, txt_profdesc1, txt_profdesc2, txt_profdesc3
a_profiles: .byte X_EDIT_PROF, X_EDIT_PROF, X_EDIT_PROF, X_EDIT_PROF
a_editlist: .byte X_EL_PICK, X_EL_PICK, X_EL_PICK, X_EL_PICK

; ================================================================ ALERT
init_alert:
        lda #1
        jsr bg_load
        lda #3
        sta ui_col
        lda #8
        sta ui_row
        lda #26
        sta u1
        lda #13
        sta u2
        jsr draw_box
        lda st_alert
        asl a
        asl a
        tax
        lda alert_tab,x
        sta ui_ptr
        lda alert_tab+1,x
        sta ui_ptr+1
        lda alert_tab+2,x
        sta ui_ptr2
        lda alert_tab+3,x
        sta ui_ptr2+1
        lda #10
        sta ui_row
        lda #5
        sta ui_col
        lda #0
        jsr text_big
        lda ui_ptr2
        sta ui_ptr
        lda ui_ptr2+1
        sta ui_ptr+1
        lda #13
        sta ui_row
        lda #5
        sta ui_col
        jsr text_small
        ; legend: OK, or YES / NO
        lda st_ayes
        cmp #$FF
        bne @yn
        lda #<s_ok
        sta ui_ptr
        lda #>s_ok
        sta ui_ptr+1
        lda #0
        sta ui_ptr2+1
        jsr legend
        jmp screen_show
@yn:    lda #<s_yes
        sta ui_ptr
        lda #>s_yes
        sta ui_ptr+1
        lda #<s_no
        sta ui_ptr2
        lda #>s_no
        sta ui_ptr2+1
        jsr legend
        jmp screen_show

upd_alert:
        jsr pressed_ok
        bcc @b
        lda #SFX_CONFIRM
        jsr sfx_play
        lda st_ayes
        cmp #$FF
        bne :+
        lda st_aret
:       jmp do_action
@b:     lda ui_in
        and #BTN_B
        beq @r
        lda st_ayes
        cmp #$FF
        beq @r                    ; OK-only alerts: A dismisses
        lda #SFX_BACK
        jsr sfx_play
        lda st_aret
        jmp do_action
@r:     rts

alert_tab:
        .word s_attention, s_al_campaign
        .word s_attention, s_al_demos
        .word s_attention, s_al_coop
        .word s_attention, s_al_syslink
        .word s_sure, s_al_discard
        .word s_sure, s_al_delete
        .word s_oops, s_al_teams
        .word s_oops, s_al_noname

; ================================================================ JOIN (split screen)
; two panels; each controller joins and picks a player profile.
PANEL_COL: .byte 1, 17
PANEL_TXT: .byte 2, 18

init_join:
        lda #1
        jsr bg_load
        lda #<s_hdr_local
        ldx #>s_hdr_local
        jsr header
        lda #0
@p:     pha
        tax
        lda PANEL_COL,x
        sta ui_col
        lda #4
        sta ui_row
        lda #14
        sta u1
        lda #22
        sta u2
        jsr draw_box
        pla
        pha
        jsr join_panel
        pla
        clc
        adc #1
        cmp #2
        bne @p
        jsr legend_std
        jmp screen_show

; A = player: redraw that panel's contents
join_pl = st_kcur                 ; (the keyboard cursor is free on this screen)
join_panel:
        sta join_pl
        tax
        lda PANEL_TXT,x
        sta ui_col
        lda #5
        sta ui_row
        ldx #12
        ldy #20
        jsr clear_rect
        ldx join_pl
        lda PANEL_TXT,x
        sta ui_col
        lda #6
        sta ui_row
        lda s_player_n_lo,x
        sta ui_ptr
        lda s_player_n_hi,x
        sta ui_ptr+1
        lda #0
        jsr text_big
        ldx join_pl
        lda st_jst,x
        beq @out
        cmp #1
        beq @choose
        ; selected
        lda st_jsel,x
        jsr get_profile_name
        ldx join_pl
        lda PANEL_TXT,x
        sta ui_col
        lda #10
        sta ui_row
        lda #0
        jsr text_big
        lda #<s_prof_selected
        ldx #>s_prof_selected
        ldy #14
        jsr join_small
        jmp join_pal_all
@out:   lda join_pl
        beq @padout
        lda zap_device
        beq @padout
        lda #<s_join_zapper
        ldx #>s_join_zapper
        ldy #11
        jsr join_small
        lda #<s_join_aim
        ldx #>s_join_aim
        ldy #14
        jsr join_small
        lda #<s_join_lobby
        ldx #>s_join_lobby
        ldy #17
        jsr join_small
        jmp join_pal_all
@padout:
        lda #<s_press_a_join
        ldx #>s_press_a_join
        ldy #12
        jsr join_small
        jmp join_pal_all
@choose:
        lda #0
@pl:    pha                       ; the four profile names
        jsr get_profile_name
        ldx join_pl
        lda PANEL_TXT,x
        sta ui_col
        pla
        pha
        asl a
        clc
        adc #10
        sta ui_row
        lda #12
        jsr text_big
        pla
        clc
        adc #1
        cmp #4
        bne @pl
        lda #<s_choose_profile
        ldx #>s_choose_profile
        ldy #20
        jsr join_small
        jmp join_pal_all

join_small:                       ; small text A/X at row Y in player join_pl's panel
        sta ui_ptr
        stx ui_ptr+1
        sty ui_row
        ldx join_pl
        lda PANEL_TXT,x
        sta ui_col
        jmp text_small

; palettes of block rows 5..11 of player join_pl's panel (cursor row = P1)
join_pal_all:
        lda #0
@l:     pha
        jsr join_pal_row
        pla
        clc
        adc #1
        cmp #7
        bne @l
        rts
join_pal_row:                     ; A = row 0..6
        sta u0
        ldx join_pl
        lda join_bc0,x
        sta w0
        lda join_bc1,x
        sta w1
        lda u0
        clc
        adc #5
        sta w2
        ldy #0
        lda st_jst,x
        cmp #1
        bne :+
        lda u0
        cmp st_jsel,x
        bne :+
        ldy #1
:       tya
        jmp attr_hrow
join_bc0: .byte 1, 9
join_bc1: .byte 6, 14

upd_join:
        lda zap_device
        beq :+
        lda st_jst+1
        beq :+
        lda #0
        sta st_jst+1
        lda #1
        jsr join_panel
:       lda zap_device
        cmp zap_menu_device
        beq :+
        sta zap_menu_device
        lda #1
        jsr join_panel
:
        lda #0
        jsr join_input
        lda #1
        jmp join_input

; A = player
join_input:
        sta join_pl
        tax
        lda ui_in,x
        sta u5
        and #BTN_A | BTN_START
        beq @noa
        lda st_jst,x
        cmp #2
        bcs @start
        inc st_jst,x
        lda #SFX_CONFIRM
        jsr sfx_play
        jmp @redraw
@start: ; all joined players ready -> gametype select (P1 must be in)
        lda st_jst
        cmp #2
        bne @r
        lda st_jst+1
        cmp #1
        beq @r
        lda #SFX_CONFIRM
        jsr sfx_play
        lda #1
        ldx st_jst+1
        beq :+
        lda #2
:       sta st_humans
        lda st_jsel
        sta st_prof1
        lda st_jsel+1
        sta st_prof2
        lda #S_GAMETYPE
        sta ui_next
@r:     rts
@noa:   lda u5
        and #BTN_B
        beq @nob
        ldx join_pl
        lda st_jst,x
        bne @back
        txa
        bne @r
        lda st_jst+1
        bne @r
        lda #SFX_BACK
        jsr sfx_play
        lda #M_MP
        jmp goto_menu
@back:  dec st_jst,x
        lda #SFX_BACK
        jsr sfx_play
        jmp @redraw
@nob:   ldx join_pl
        lda st_jst,x
        cmp #1
        bne @r
        lda u5
        and #BTN_UP | BTN_DOWN
        beq @r
        and #BTN_UP
        beq @down
        lda st_jsel,x
        sec
        sbc #1
        and #3
        sta st_jsel,x
        jmp @mv
@down:  lda st_jsel,x
        clc
        adc #1
        and #3
        sta st_jsel,x
@mv:    lda #SFX_NAV
        jsr sfx_play
        jmp join_pal_all
@redraw:
        lda join_pl
        jmp join_panel

; ================================================================ GAMETYPE select
init_gametype:
        lda #1
        jsr bg_load
        lda #<s_hdr_gametype
        ldx #>s_hdr_gametype
        jsr header
        jsr two_panels_gt
        lda #<get_variant_name
        sta l_get
        lda #>get_variant_name
        sta l_get+1
        jsr var_count
        sta l_cnt
        lda #6
        sta l_row0
        lda #2
        sta l_col
        lda #12
        sta l_w
        lda #1
        sta l_bc0
        lda #6
        sta l_bc1
        lda #9
        sta l_vis
        lda st_variant
        cmp l_cnt
        bcc :+
        lda #0
:       sta ui_sel
        lda #0
        sta ui_top
        jsr list_fix_top
        jsr list_draw_all
        jsr gt_detail
        jsr legend_std
        jmp screen_show

; icon + description of the selected gametype
gt_detail:
        lda ui_sel
        jsr var_ptr
        ldy #V_TYPE
        lda (ui_ptr2),y
        pha
        lda #152
        sta u0
        lda #47
        sta u1
        pla
        ldx #1
        jsr show_picture
        lda #16
        sta ui_col
        lda #15
        sta ui_row
        ldx #14
        ldy #9
        jsr clear_rect
        lda ui_sel
        cmp #NUM_BUILTIN
        bcs @custom
        ldx #<vdesc_tab
        stx ui_ptr2
        ldx #>vdesc_tab
        stx ui_ptr2+1
        jsr far_word
        jmp @draw
@custom:                          ; custom gametype: CE type description
        jsr var_ptr
        ldy #V_TYPE
        lda (ui_ptr2),y
        asl a
        tax
        lda typedesc_tab,x
        sta ui_ptr
        lda typedesc_tab+1,x
        sta ui_ptr+1
@draw:  lda #16
        sta ui_col
        lda #15
        sta ui_row
        jmp text_far

upd_gametype:
        jsr list_nav
        bcc @k
        lda ui_sel
        sta st_variant
        jsr gt_detail
@k:     jsr pressed_ok
        bcc @b
        lda #SFX_CONFIRM
        jsr sfx_play
        lda ui_sel
        sta st_variant
        lda #S_MAP
        sta ui_next
        rts
@b:     lda ui_in
        and #BTN_B
        beq @r
        lda #SFX_BACK
        jsr sfx_play
        lda #S_JOIN
        sta ui_next
@r:     rts

; ================================================================ MAP select
init_map:
        lda #1
        jsr bg_load
        lda #<s_hdr_map
        ldx #>s_hdr_map
        jsr header
        lda #1
        sta ui_col
        lda #4
        sta ui_row
        lda #17
        sta u1
        lda #21
        sta u2
        jsr draw_box
        lda #18
        sta ui_col
        lda #4
        sta ui_row
        lda #13
        sta u1
        lda #21
        sta u2
        jsr draw_box
        lda #<get_static
        sta l_get
        lda #>get_static
        sta l_get+1
        lda #<map_name_tab
        sta l_tab
        lda #>map_name_tab
        sta l_tab+1
        lda #NUM_MAPS
        sta l_cnt
        lda #6
        sta l_row0
        lda #2
        sta l_col
        lda #15
        sta l_w
        lda #1
        sta l_bc0
        lda #8
        sta l_bc1
        lda #9
        sta l_vis
        lda st_map
        sta ui_sel
        lda #0
        sta ui_top
        jsr list_fix_top
        jsr list_draw_all
        jsr map_detail
        jsr legend_std
        jmp screen_show

map_detail:
        lda #164
        sta u0
        lda #47
        sta u1
        lda ui_sel
        ldx #0
        jsr show_picture
        lda #19
        sta ui_col
        lda #15
        sta ui_row
        ldx #11
        ldy #9
        jsr clear_rect
        lda #<mdesc_tab
        sta ui_ptr2
        lda #>mdesc_tab
        sta ui_ptr2+1
        lda ui_sel
        jsr far_word
        lda #19
        sta ui_col
        lda #15
        sta ui_row
        jmp text_far

upd_map:
        jsr list_nav
        bcc @k
        lda ui_sel
        sta st_map
        jsr map_detail
@k:     jsr pressed_ok
        bcc @b
        lda #SFX_CONFIRM
        jsr sfx_play
        lda ui_sel
        sta st_map
        lda #0
        sta st_sel+5
        lda #S_PREGAME
        sta ui_next
        rts
@b:     lda ui_in
        and #BTN_B
        beq @r
        lda #SFX_BACK
        jsr sfx_play
        lda #S_GAMETYPE
        sta ui_next
@r:     rts

s_press_start:  .byte "PRESS START", 0
s_ok:           .byte "OK", 0
s_yes:          .byte "YES", 0
s_no:           .byte "NO", 0
s_campaign:     .byte "CAMPAIGN", 0
s_multiplayer:  .byte "MULTIPLAYER", 0
s_settings:     .byte "SETTINGS", 0
s_demos:        .byte "GAME DEMOS", 0
s_coop:         .byte "COOPERATIVE PLAY", 0
s_split:        .byte "LOCAL PLAY", 0
s_syslink:      .byte "SYSTEM LINK PLAY", 0
s_editgt:       .byte "EDIT GAMETYPES", 0
s_player_setup: .byte "PLAYER SETUP", 0
s_mp_setup:     .byte "MULTIPLAYER SETUP", 0
s_change_name:  .byte "CHANGE NAME", 0
s_game_options: .byte "GAME OPTIONS", 0
s_player_options: .byte "PLAYER OPTIONS", 0
s_item_options: .byte "ITEM OPTIONS", 0
s_indicator_options: .byte "INDICATOR OPTIONS", 0
s_save_changes: .byte "SAVE CHANGES", 0
s_controller_setup: .byte "CONTROLLER SETUP", 0
s_advanced_setup: .byte "ADVANCED SETUP", 0
s_create_new:   .byte "CREATE NEW", 0
s_hdr_mp:       .byte "MULTIPLAYER", 0
s_hdr_settings: .byte "SETTINGS", 0
s_hdr_editgt:   .byte "EDIT MULTIPLAYER GAMETYPE", 0
s_hdr_editprof: .byte "EDIT PROFILE SETTINGS", 0
s_hdr_profiles: .byte "SELECT PROFILE TO EDIT", 0
s_hdr_editlist: .byte "SELECT GAMETYPE TO EDIT", 0
s_hdr_gametype: .byte "SELECT GAMETYPE", 0
s_hdr_map:      .byte "SELECT MAP", 0
s_select_delete: .byte "SELECT = DELETE GAMETYPE", 0
s_player1:      .byte "PLAYER 1", 0
s_player2:      .byte "PLAYER 2", 0
s_player_n_lo:  .byte <s_player1, <s_player2
s_player_n_hi:  .byte >s_player1, >s_player2
s_press_a_join: .byte "PRESS A", $0A, "TO JOIN", 0
s_choose_profile: .byte "CHOOSE A", $0A, "PROFILE", 0
s_prof_selected: .byte "PROFILE", $0A, "SELECTED", $0A, $0A, "PRESS A WHEN", $0A, "ALL PLAYERS", $0A, "HAVE", $0A, "SELECTED", $0A, "PROFILES", 0
s_attention:    .byte "ATTENTION", 0
s_sure:         .byte "ARE YOU SURE?", 0
s_oops:         .byte "OOPS!", 0
s_al_campaign:  .byte "THIS LEVEL UNAVAILABLE", $0A, $0A, "YOU CANNOT PLAY THIS", $0A, "LEVEL... YET!", 0
s_al_demos:     .byte "UNABLE TO COMPLETE", $0A, "THE LAST OPERATION.", 0
s_al_coop:      .byte "COOPERATIVE PLAY IS", $0A, "NOT AVAILABLE IN THIS", $0A, "VERSION OF HALO.", 0
s_al_syslink:   .byte "YOU CAN'T PLAY SYSTEM", $0A, "LINK GAMES WITHOUT", $0A, "FIRST CONNECTING TO AN", $0A, "ACTIVE NETWORK OR", $0A, "XBOX CONSOLE.", 0
s_al_discard:   .byte "DO YOU REALLY WANT TO", $0A, "BACK OUT WITHOUT", $0A, "SAVING YOUR CHANGES?", 0
s_al_delete:    .byte "ARE YOU SURE YOU WISH", $0A, "TO DELETE THIS", $0A, "GAMETYPE? ALL YOUR", $0A, "SETTINGS WILL BE LOST.", 0
s_al_teams:     .byte "YOU MUST FORM 2 TEAMS", 0
s_al_noname:    .byte "SORRY, YOU CAN'T", $0A, "CREATE A SAVED GAME", $0A, "FILE WITH AN EMPTY", $0A, "NAME.", 0

s_join_zapper: .byte "ZAPPER",0
s_join_aim: .byte "P1 AIMING",0
s_join_lobby: .byte "INPUT: LOBBY",0
