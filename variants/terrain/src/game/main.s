; HaloCE-NES main program (fixed bank CODE): match setup and the frame loop.
.include "../core/defs.inc"
.include "../core/engine.inc"
.include "game.inc"
.include "ids.inc"
.include "sprites.inc"
.include "zapper.inc"
.include "weapon_stats.inc"
.import zap_apply, zap_probe
.import wp_auto
.import weapon_auto
.ifdef TERRAIN_GAME
.import weapon_auto_p1,uf_farcall
.import terrain_game_dispatch
.import look_apply,display_chr_setup
.exportzp last_nmi,tick_acc
.endif
.ifdef BASE_LOD_GAME
.import base_lod_view,base_lod_patch_attrs
.import base_lod_hide_grid,base_lod_restore_grid,render_occlusion
.endif
.ifdef BASE_RUNTIME_TEST
.import base_test
.export base_test_done
.endif

.import wait_nmi, ppu_off, clear_nametables, load_palette_32
.import game_display_begin, game_display_end, submit_frame, buffer_free, pick_oam_page
.import disp_chr, job_chr, disp_sp, job_sp, pal_buffer, wpal_job
.importzp flip_count, pal_dirty
.import load_map, copy_map_tables
.importzp map_id
.import render_view, build_attrs, render_set_scale, compose_reset
.importzp cam_x, cam_y, cam_ang, v_half, v_row0, v_stage_hi, v_view, cam_zoom, cam_frac
.import a_zoom, zoom_shift, fire_tint
.importzp ov_zoom
.import game_init, game_tick, bots_think, bot_reset, proj_update
.importzp tick_pad, tick_edge, init_humans, init_bots, init_skill
.import oam_begin, oam_view, oam_end, oam_next_view, oam_lim, fp_pg, fp_r3y, grenade_palettes, fp_draw_s, fp_draw_d
.importzp ov_cam, ov_top, ov_hor, ov_bot
.import map_wallf, sprite_palettes, weapon_palettes, split_pal
.import music_play, sfx_play, dmc_play
.import hud_init, hud_update
.import ui_frontend, ui_postgame
.import ui_loading, ui_pause        ; src/ui/screens_d.s (BANK47), screens_b.s (BANK05)
.import cfg_map, cfg_type, cfg_teams, cfg_score_limit, cfg_time_limit, cfg_humans, cfg_bots
.import cfg_bot_skill, cfg_p1_team, cfg_p2_team, cfg_shields, cfg_tracker, cfg_sens, cfg_p2_sens, cfg_health
.import cfg_allwpn
.import cfg_rumble, cfg_p2_rumble, rum_lvl, objective_palettes
.import solid_at, gcos8, gsin8
.import aw_on, tick_ext, tick_xedge, rad_pause, pad_ext, pad_xnew, rad_on
.include "radial.inc"
.ifdef LIVE_OVERVIEW
.include "overview.inc"
.import ui_overview
.import rad_dir,a_stimer
.export overview_tick,overview_match
.endif
.export main_entry
.exportzp mode

R3_MIN = 100             ; highest line the single-view R3 switch may sit at

.segment "WBSS3"
dcam_t: .res 2         ; death cam time per human (render frames)
dc_n:   .res 1
dc_x:   .res 2
dc_y:   .res 2
.segment "ZEROPAGE"
mode:       .res 1     ; 1 single view, 2 split screen
rbuf:       .res 1     ; staging buffer being rendered
last_nmi:   .res 1
tick_acc:   .res 1
nticks:     .res 1
oam_pg:     .res 1
paused:     .res 1

.segment "CODE"
main_entry:
        lda #$80
        sta ppu_ctrl_shadow
        sta PPUCTRL
        jsr ppu_off
.ifdef BASE_RUNTIME_TEST
        lda #SONG_MENU
        jsr music_play
        lda #DMC_SLAYER
        jsr dmc_play
        BANK_A000 #46          ; dedicated native base kernel (test build only)
        jsr base_test
base_test_done:
        nop
.endif
frontend:
.ifdef QUICKSTART
        ; test build (tools/build.py --quick): skip the menus. Defaults: Slayer,
        ; Battle Creek, 3 bots; player 2 holding Start at power-on = split screen
        jsr wait_nmi
        jsr wait_nmi
        ldx #30              ; cfg_map .. cfg_p2_rumble (rumble off)
        lda #0
@qc:    sta cfg_map,x
        dex
        bpl @qc
        lda #1
        sta cfg_humans
        sta cfg_shields
        sta cfg_tracker
        lda #3
        sta cfg_bots
        sta cfg_sens
        sta cfg_p2_sens
        lda #1
        sta cfg_bot_skill
        sta cfg_p2_team
        lda #10
        sta cfg_health
        lda #25
        sta cfg_score_limit
        lda pad_held+1
        and #BTN_START
        beq @q1
        lda #2
        sta cfg_humans
@q1:    lda #0
        sta pad_new
        sta pad_new+1
.else
        ; Halo CE front end: title, menus, lobby -> game_cfg
        BANK_A000 #4
        jsr ui_frontend
.endif
.ifdef TERRAIN_GAME
        BANK_A000 #0
.endif
        jsr apply_cfg

start_match:
        jsr ppu_off
        lda init_humans
        sta mode
        ; sprite palettes (fallback set) from the sprite data bank
        BANK_A000 #2
        ldx #15
@sp:    lda sprite_palettes,x
        sta pal_buffer+16,x
        dex
        bpl @sp
        lda map_id
        jsr load_map         ; BG palettes, grid; map bank stays mapped
        jsr copy_map_tables
        ; loading screen: overhead map + spawn markers (~3 s). Uses STAGE0/STAGE1
        ; scratch (compose_reset below), restores pal_buffer, returns rendering off.
        BANK_A000 #<.bank(ui_loading)
        jsr ui_loading
        BANK_A000 #0
        ldx map_id
        lda map_wallf,x
        jsr render_set_scale
        jsr compose_reset
        BANK_A000 #1
        jsr game_init
        jsr apply_teams
        BANK_A000 #3
        jsr bot_reset
        lda #SONG_AMBIENT
        jsr music_play
        jsr match_display
        jmp frame

; Pause (Start, either player): match scoreboard until Start is pressed again,
; then the gameplay display comes back exactly as at the start of the match.
.ifdef LIVE_OVERVIEW
; Called from the loading-map display's bank. World simulation stays live.
overview_tick:
.ifdef TERRAIN_GAME
        jsr look_apply
.endif
        lda nmi_count
        sec
        sbc OM_LAST
        clc
        adc OM_ACC
        sta OM_ACC
        lda nmi_count
        sta OM_LAST
        ldx #1
@input:
        lda pad_held,x
        and #<~(BTN_SELECT|BTN_START)
        sta tick_pad,x
        lda pad_new,x
        and #<~(BTN_SELECT|BTN_START)
        sta tick_edge,x
        lda pad_ext,x
        sta tick_ext,x
        lda pad_xnew,x
        sta tick_xedge,x
        lda #0
        sta pad_new,x
        sta pad_xnew,x
        dex
        bpl @input
        lda #0
        sta nticks
@tick:
        lda OM_ACC
        cmp #2
        bcc @done
        sec
        sbc #2
        sta OM_ACC
        inc nticks
        BANK_A000 #3
        jsr bots_think
        BANK_A000 #1
        jsr game_tick
        BANK_A000 #13
        jsr proj_update
        lda #0
        sta tick_edge
        sta tick_edge+1
        sta tick_xedge
        sta tick_xedge+1
        lda nticks
        cmp #4
        bcc @tick
        lda #0
        sta OM_ACC
@done:
        BANK_A000 #47
        rts

overview_match:
        txa
        pha
        jsr game_display_end
        jsr ppu_off
        pla
        sta OM_VIEWER
        ldx #1
        lda #0
@radial_clear:
        sta rad_on,x
        sta rad_dir,x
        sta a_stimer,x
        dex
        bpl @radial_clear
        BANK_A000 #47
        jsr ui_overview
        BANK_A000 #0
        jsr compose_reset
        jmp match_display
.endif

pause_match:
        lda #SFX_CONFIRM
        jsr sfx_play
        BANK_A000 #<.bank(ui_pause)
        jsr ui_pause         ; display off, scoreboard, display off again; pal_buffer kept
        BANK_A000 #0
        jsr compose_reset    ; the screen used staging scratch: redraw both buffers in full
        ; fall through

; Gameplay display (match start and after the pause): nametables, HUD, CHR
; banks, display on, inputs latched before now forgotten.
match_display:
        lda #1
        sta pal_dirty
        jsr clear_nametables
        jsr hud_init
.ifdef TERRAIN_GAME
        BANK_A000 #0
        jsr display_chr_setup
        lda #0
        sta a_tmr
        sta a_tmr+1
.else
        ; CHR: HUD font, combo tiles, sprite banks
        lda #CHR_HUD
        sta disp_chr+0
        sta job_chr+0
        lda #CHR_HUD+2
        sta disp_chr+1
        sta job_chr+1
        lda #CHR_COMBO
        sta disp_chr+2
        sta job_chr+2
        lda #CHR_COMBO+2
        sta disp_chr+3
        sta job_chr+3
        lda #ACTOR_PAGE
        sta disp_sp
        sta job_sp
        lda #FX_PAGE
        sta disp_sp+1
        sta job_sp+1
        lda #PICKUP_PAGE
        sta disp_chr+5
        sta job_chr+5
        sta disp_chr+7
        sta job_chr+7
        sta disp_chr+6
        sta job_chr+6
        lda mode
        cmp #2
        beq :+
        lda #186-35          ; single view: R3 switch IRQ latch (no switch: near the bottom)
        sta disp_chr+7
        sta job_chr+7
:
.endif
        lda mode
        jsr game_display_begin
        lda #0               ; forget presses from before now (menus/boot/pause screen)
        sta pad_new
        sta pad_new+1
        sta pad_xnew
        sta pad_xnew+1
        sta tick_edge
        sta tick_edge+1
        sta tick_xedge
        sta tick_xedge+1
        lda nmi_count
        sta last_nmi
        lda #2
        sta tick_acc
        rts

frame:
        jsr zap_frame
.ifdef TERRAIN_GAME
        jsr look_apply
.endif
        ; ---- simulation: 30 Hz ticks for the NMIs since last frame ----
        lda nmi_count
        sec
        sbc last_nmi
        clc
        adc tick_acc
        sta tick_acc
        lda nmi_count
        sta last_nmi
        lda #0
        sta nticks
        lda pad_new
        sta tick_edge
        lda pad_new+1
        sta tick_edge+1
        lda pad_xnew         ; SNES pads' extra buttons, the same way
        sta tick_xedge
        lda pad_xnew+1
        sta tick_xedge+1
        lda #0
        sta pad_new
        sta pad_new+1
        sta pad_xnew
        sta pad_xnew+1
        lda rad_pause        ; the radial menu's PAUSE wedge = Start
        beq :+
        lda #0
        sta rad_pause
        lda tick_edge
        ora #BTN_START
        sta tick_edge
:       ; Start pauses (either player): scoreboard screen until Start again
        lda tick_edge
        ora tick_edge+1
        and #BTN_START
        beq @np
.ifdef LIVE_OVERVIEW
        ldx #0
        lda pad_held
        and #BTN_SELECT
        bne @overview
        inx
        lda pad_held+1
        and #BTN_SELECT
        bne @overview
.endif
        jsr pause_match      ; returns with the display back and all edges cleared
.ifdef LIVE_OVERVIEW
        jmp @np
@overview:
        jsr overview_match
.endif
@np:    lda paused
        beq @tick
        lda #0
        sta tick_acc
        jmp @ticks_done
@tick:  lda tick_acc
        cmp #2
        bcc @ticks_done
        sbc #2
        sta tick_acc
        lda nticks
        cmp #4
        bcs @drop
        inc nticks
        lda pad_held
        sta tick_pad
        lda pad_held+1
        sta tick_pad+1
        lda pad_ext
        sta tick_ext
        lda pad_ext+1
        sta tick_ext+1
        BANK_A000 #3
        jsr bots_think
        BANK_A000 #1
        jsr game_tick
        BANK_A000 #13
        jsr proj_update
        lda #0
        sta tick_edge
        sta tick_edge+1
        sta tick_xedge
        sta tick_xedge+1
        jmp @tick
@drop:  lda #0               ; too far behind: drop time rather than spiral
        sta tick_acc
@ticks_done:
        jsr play_announcer
        lda gm_over
        beq @live
        jmp end_match
@live:
        ; ---- render ----
@wb:    ldx rbuf
        jsr buffer_free
        beq @wb
        jsr pick_oam_page
        sta oam_pg
        BANK_A000 #2
        lda oam_pg
        jsr oam_begin
        lda rbuf
        asl a
        asl a
        clc
        adc #>STAGE0
        sta v_stage_hi
        lda #0
        sta v_row0
        sta v_view
        lda mode
        cmp #2
        beq @split
        lda #20
        sta v_half
        ldx #0
        jsr view_one
        lda #32
        sta ov_top
        lda #112
        sta ov_hor
        lda #192
        sta ov_bot
        BANK_A000 #15
        jsr fp_draw_s           ; first-person frame first (front-most)
        BANK_A000 #2
        jsr oam_view
        lda fp_pg
        sta job_chr+4
        ; frames over 32 cells: R3 = their second page below line fp_r3y
        ; (job_chr+6 = that page, job_chr+7 = IRQ latch to the switch)
        lda fp_r3y
        cmp #R3_MIN+1
        bcs :+
        lda #R3_MIN          ; never above the pickups' useful area
:       cmp #$FF
        bne @r3
        lda #PICKUP_PAGE
        sta job_chr+6
        lda #186
        bne @r3l
@r3:    pha
        ldx fp_pg
        inx
        stx job_chr+6
        pla
@r3l:   sec
        sbc #35              ; switch IRQ 3 lines above (VIEW_START at 34: line = 31 + n)
        sta job_chr+7
        lda #PICKUP_PAGE
        sta job_chr+5
        lda rad_on           ; radial menu open: its art in R2 / R3 (no gun, no pickups)
        beq :+
        lda #RADIAL_LABELS_PAGE
        sta job_chr+4
        lda #RADIAL_PLATES_PAGE
        sta job_chr+5
        sta job_chr+6
:       jmp @attrs
@split: lda #$80
        sta oam_lim
        lda #12
        sta v_half
        ldx #0
        jsr view_one
        lda #16
        sta ov_top
        lda #64
        sta ov_hor
        lda #108             ; rendering is off from line 108 (split divider)
        sta ov_bot
        BANK_A000 #32
        jsr fp_draw_d           ; first-person frame first (front-most)
        BANK_A000 #2
        jsr oam_view
        lda fp_pg
        sta job_chr+4
        lda #PICKUP_PAGE
        sta job_chr+5
        lda rad_on
        beq :+
        lda #RADIAL_LABELS_PAGE
        sta job_chr+4
        lda #RADIAL_PLATES_PAGE
        sta job_chr+5
:       jsr oam_next_view
        lda #12
        sta v_row0
        lda #1
        sta v_view
        ldx #1
        jsr view_one
        lda #128
        sta ov_top
        lda #176
        sta ov_hor
        lda #224
        sta ov_bot
        BANK_A000 #32
        jsr fp_draw_d           ; first-person frame first (front-most)
        BANK_A000 #2
        jsr oam_view
        lda fp_pg
        sta job_chr+6
        lda #PICKUP_PAGE
        sta job_chr+7
        lda rad_on+1
        beq :+
        lda #RADIAL_LABELS_PAGE
        sta job_chr+6
        lda #RADIAL_PLATES_PAGE
        sta job_chr+7
:
@attrs: BANK_A000 #2
        jsr oam_end
        BANK_A000 #0
        lda mode
        jsr build_attrs
.ifdef BASE_LOD_GAME
        lda map_id
        cmp #10
        bne :+
        BANK_A000 #46
        jsr base_lod_patch_attrs
        BANK_A000 #0
:
.endif
        jsr hud_update
        jsr update_weapon_pals
        ldy oam_pg
        ldx rbuf
        jsr submit_frame
        lda rbuf
        eor #1
        sta rbuf
        jmp frame


; Match over: announcer, a moment on the final frame, then the Postgame
; Carnage Report and back to the lobby.
end_match:
        lda #DMC_GAME_OVER
        jsr dmc_play
        ldx #150             ; let the final frame sit for 2.5 s
@w:     txa
        pha
        jsr wait_nmi
        pla
        tax
        dex
        bne @w
        jsr game_display_end
        lda #0
        sta paused
        BANK_A000 #4
        jsr ui_postgame
        jmp frontend

; game_cfg (front end) -> engine settings
.ifdef TERRAIN_GAME
.segment "BANK00"                ; setup need not occupy the crowded fixed bank
.endif
apply_cfg:
        jsr zap_apply
        lda cfg_map
        cmp #19
        bcc @m
        lda #0
@m:     sta map_id
        lda cfg_type
        cmp #GT_RACE         ; Race plays as Slayer for now
        bne @t
        lda #GT_SLAYER
@t:     sta gm_type
        lda cfg_teams
        sta gm_teams
        lda cfg_allwpn       ; 0 normal, 1 full-ROM map cycle, 2 sandbox
        cmp #3
        bcc :+
        lda #0               ; invalid external configuration fails to normal
:       sta aw_on
        lda cfg_rumble       ; SNES rumble pads (experimental), per player profile
        and #3
        sta rum_lvl
        lda cfg_p2_rumble
        and #3
        sta rum_lvl+1
        ; score limit: kills / captures as is; oddball / KOTH minutes -> seconds
        lda cfg_score_limit
        ldx gm_type
        cpx #GT_ODDBALL
        beq @sec
        cpx #GT_KOTH
        bne @lim
@sec:   cmp #5
        bcc @s4
        lda #255             ; (score bytes cap at 255 s)
        bne @lim
@s4:    asl a                ; *60 = *64 - *4
        asl a
        sta tmp0
        asl a
        asl a
        asl a
        asl a
        sec
        sbc tmp0
@lim:   sta gm_limit
        ; time limit minutes -> seconds (16-bit)
        lda cfg_time_limit
        sta tmp0
        lda #0
        sta gm_time
        sta gm_time+1
        ldx #60
@tl:    lda tmp0
        beq @tld
        clc
        adc gm_time
        sta gm_time
        bcc @tn
        inc gm_time+1
@tn:    dex
        bne @tl
@tld:   lda cfg_humans
        beq @h1
        cmp #3
        bcc @h
@h1:    lda #1
@h:     sta init_humans
        lda cfg_bots
        sta init_bots
        clc
        adc init_humans
        cmp #MAX_ACT+1
        bcc @b
        lda #MAX_ACT
        sec
        sbc init_humans
        sta init_bots
@b:     lda cfg_bot_skill
        and #3
        sta init_skill
        rts

; Teams from the lobby: humans as chosen, bots balanced against them.
.ifdef TERRAIN_GAME
.segment "BANK01"               ; game_init leaves this bank mapped
.endif
apply_teams:
        lda gm_teams
        beq @r
        lda cfg_p1_team
        and #1
        sta a_team
        lda #0
        sta tmp0             ; reds
        sta tmp1             ; blues
        lda cfg_p1_team
        and #1
        tax
        inc tmp0,x
        lda init_humans
        cmp #2
        bcc @bots
        lda cfg_p2_team
        and #1
        sta a_team+1
        tax
        inc tmp0,x
@bots:  ldx #2               ; bots occupy slots 2..2+bots-1
@l:     txa
        sec
        sbc #2
        cmp init_bots
        bcs @r
        lda tmp0             ; to the smaller team
        cmp tmp0+1
        lda #0
        bcc @put
        beq @put
        lda #1
@put:   sta a_team,x
        tay
        lda tmp0,y
        clc
        adc #1
        sta tmp0,y
        inx
        bne @l
@r:     rts

; Render the view of actor X (renderer bank mapped here).
.ifdef TERRAIN_GAME
.segment "CODE"
.endif
view_one:
        stx ov_cam
        BANK_A000 #0
        ldx ov_cam
        lda a_xl,x
        sta cam_x
        lda a_xh,x
        sta cam_x+1
        lda a_yl,x
        sta cam_y
        lda a_yh,x
        sta cam_y+1
        lda a_ang,x
        sta cam_ang
        lda a_angf,x
        sta cam_frac
        cpx #2
        bcs @nd
        lda a_flags,x
        bpl @dead
        lda #0               ; alive: death cam reset
        sta dcam_t,x
        beq @nd
@dead:  jsr death_cam
        ldx ov_cam
@nd:    lda mode             ; burned: Marathon 2's orange fade, as PPU red
        cmp #1               ; emphasis over the whole screen (single view only,
        bne @nt              ; split shares one PPUMASK)
        cpx #2
        bcs @nt
        lda ppu_mask_shadow
        beq @nt              ; (display off)
        and #$1F
        ldy fire_tint,x
        beq :+
        ora #$20
:       sta ppu_mask_shadow
@nt:    ldy a_zoom,x
        lda a_flags,x
        bmi @z
        ldy #0               ; dead: no zoom
@z:     lda zoom_shift,y
        sta cam_zoom
        sta ov_zoom
.ifdef BASE_LOD_GAME
        lda map_id
        cmp #10
        bne @classic
        jsr render_occlusion
@free0: ldx #0
        jsr buffer_free
        beq @free0
@free1: ldx #1
        jsr buffer_free
        beq @free1
        jsr compose_reset
        BANK_A000 #46
        jsr base_lod_hide_grid
        BANK_A000 #0
        jsr render_view
        BANK_A000 #46
        jsr base_lod_restore_grid
        jsr base_lod_view
        BANK_A000 #0
        rts
@classic:
.endif
.ifdef TERRAIN_GAME
        jmp terrain_game_dispatch
.else
        jmp render_view
.endif

; CE death cam for dead human X: the camera backs away from the body in
; quarter-cell steps (up to 3 cells, stopping before a wall) while slowly
; circling it, so the player sees their own body (oam.s draws it).
death_cam:
        lda dcam_t,x
        cmp #64
        bcs :+
        inc dcam_t,x
:       lda a_ang,x          ; orbit
        clc
        adc dcam_t,x
        sta cam_ang
        lda #0
        sta cam_frac
        lda dcam_t,x         ; steps = t / 2, at most 12 (3 cells: the camera
        lsr a                ; can't pitch down, so it backs off until the
        cmp #13              ; body on the floor is in view)
        bcc :+
        lda #12
:       sta dc_n
        beq @r
@st:    ldy cam_ang          ; next = cam - (cos, sin) * 1/4 cell
        lda gcos8,y
        jsr @q
        lda cam_x
        sec
        sbc tmp4
        sta dc_x
        lda cam_x+1
        sbc tmp5
        sta dc_x+1
        ldy cam_ang
        lda gsin8,y
        jsr @q
        lda cam_y
        sec
        sbc tmp4
        sta dc_y
        lda cam_y+1
        sbc tmp5
        sta dc_y+1
        lda dc_x+1
        ldy dc_y+1
        jsr solid_at
        bne @r               ; a wall: stay in front of it
        lda dc_x
        sta cam_x
        lda dc_x+1
        sta cam_x+1
        lda dc_y
        sta cam_y
        lda dc_y+1
        sta cam_y+1
        dec dc_n
        bne @st
@r:     rts
@q:     sta tmp4             ; signed A (127 = 1.0) / 2 -> tmp5:tmp4 (8.8, 1/4 cell)
        cmp #$80
        ror tmp4
        lda #0
        bit tmp4
        bpl :+
        lda #$FF
:       sta tmp5
        rts

; First-person weapon palettes: player 1 -> SP0/SP1, player 2 -> split_pal
; (loaded mid-frame at the split).
update_weapon_pals:
        ; written per staging buffer and applied when that frame is flipped on
        ; screen (system.s), so the palette always matches the frame's sprites
        BANK_A000 #2
        lda rbuf
        beq :+
        lda #14
:       sta tmp6
        ldx #0
        jsr wpal_ptr
        ldx tmp6
        ldy #0
@c:     lda (ptr1),y
        sta wpal_job,x
        inx
        iny
        cpy #8
        bne @c
        lda mode
        cmp #2
        bne @r
        stx tmp6
        ldx #1
        jsr wpal_ptr
        ldx tmp6
        ldy #1
@p2:    lda (ptr1),y         ; player 2: SP0 colours 1-3, SP1 colours 1-3
        sta wpal_job,x
        inx
        iny
        cpy #4
        bne :+
        iny
:       cpy #8
        bne @p2
@r:     rts

wpal_ptr:
        cpx #2
        bcs @nr
        lda rad_on,x         ; radial menu: plate palettes (normal / pointed)
        beq @nr
        lda #<radial_pals
        sta ptr1
        lda #>radial_pals
        sta ptr1+1
        rts
@nr:    lda a_carry,x        ; carrying a flag / the ball: its hand + item palettes
        beq @nc
        cmp #3
        lda #0
        bcc :+
        lda #8
:       clc
        adc #<objective_palettes
        sta ptr1
        lda #>objective_palettes
        adc #0
        sta ptr1+1
        rts
@nc:    lda a_wpose,x        ; grenade throw: the hand + grenade palettes
        cmp #$10
        bcc @w
        and #$04
        beq @w
        lda a_wpose,x
        and #$08             ; plasma: second 8 bytes
        clc
        adc #<grenade_palettes
        sta ptr1
        lda #>grenade_palettes
        adc #0
        sta ptr1+1
        rts
@w:     lda a_w0,x
        cmp #10
        bcc @ok
        lda #0
@ok:    asl a
        asl a
        asl a
        clc
        adc #<weapon_palettes
        sta ptr1
        lda #>weapon_palettes
        adc #0
        sta ptr1+1
        rts

; Radial quick menu plates: SP0 normal (Halo-blue rim, navy plate, pale glyph),
; SP1 pointed (white rim, bright cyan plate, navy glyph)
radial_pals: .byte $0F, $21, $01, $3C, $0F, $30, $2C, $01

; One queued announcer line per frame (the DMC channel is shared).
play_announcer:
        lda announce
        cmp #$FF
        beq @r
        jsr dmc_play
        lda #$FF
        sta announce
@r:     rts

; Optical probing only runs in the one-player scheme. Wait until the last
; rendered target list is visible before freezing that view for the light test.

.ifdef TERRAIN_GAME
.macro OPTICAL_CALL bank,target
        lda #<target
        sta $C6               ; uf_dst (shared fixed-bank far-call scratch)
        lda #>target
        sta $C7
        lda #bank
        jsr uf_farcall
.endmacro
.segment "CODE"
zap_frame:
        OPTICAL_CALL 0,zap_frame_banked
        rts
.segment "BANK00"
zap_frame_banked:
.else
zap_frame:
.endif
        lda zap_active
        bne :+
        rts
:
        lda #0
        sta zap_repeat_request
        lda zap_charge_hold
        beq @normal
        lda a_flags
        bpl @dropcharge
        lda a_reload
        ora a_carry
        ora rad_on
        bne @dropcharge
        lda a_w0
        cmp #W_PPISTOL
        bne @dropcharge
        lda a_mag0
        cmp #CHG_DRAIN
        bcc @dropcharge
        lda zap_edge
        and #2
        bne @release
        lda zap_raw
        bne @hold
@release:
        lda a_charge
        cmp #PP_CHARGE_TICKS
        bcc @dropcharge
        lda #2               ; release probes again at the current target
        sta zap_repeat_request
        jmp @request
@hold:  rts
@dropcharge:
        lda #0
        sta zap_charge_hold
        lda a_w0
        cmp #W_PPISTOL
        bne @normal
        lda #0
        sta a_charge         ; blocked/short charges cannot fire on cancellation
        sta zap_edge
        rts
@normal:
        lda zap_edge
        and #1
        bne @request
        sta zap_edge         ; discard a release unrelated to an optical charge
        lda zap_raw
        bne :+
        rts
:
 .ifdef TERRAIN_GAME
        OPTICAL_CALL 1,weapon_auto_p1
 .else
        BANK_A000 #1
        ldx #0
        ldy a_w0
        jsr weapon_auto
 .endif
        bne :+
        rts                  ; semi-auto still needs a new trigger pull
:
        lda #1
        sta zap_repeat_request
@request:
        lda a_flags
        bmi :+
        jmp @cancel
:
        lda a_reload
        ora a_carry
        ora rad_on
        bne @cancel
        lda a_mag0
        beq @cancel          ; no stale queued shot after empty/reload/menu states
        lda a_cool
        bne @r               ; short weapon cadence can retain one pending pull
        lda zap_ready
        beq @r
        ; A press during cooldown stays queued until the weapon can fire.
        lda #0
        sta zap_edge
@wait:  ldx #0
        jsr buffer_free
        beq @wait
        ldx #1
        jsr buffer_free
        beq @wait
        lda zap_repeat_request
        cmp #1
        bne :+
        lda zap_raw
        beq @r               ; release during the upload wait cancels a repeat
:
        jsr game_display_end
 .ifdef TERRAIN_GAME
        OPTICAL_CALL 34,zap_probe
 .else
        BANK_A000 #34
        jsr zap_probe
        BANK_A000 #0
 .endif
        jsr compose_reset
        jsr match_display
        lda zap_repeat_request
        cmp #2
        beq @charged
        lda #1
        sta zap_shot
        lda a_w0
        cmp #W_PPISTOL
        bne @r
        lda zap_raw
        beq @r
        lda #1
        sta zap_charge_hold
@r:     rts
@charged:
        lda #0
        sta zap_charge_hold
        lda #2
        sta zap_shot
        rts
@cancel:
        lda #0
        sta zap_edge
        sta zap_charge_hold
        rts
