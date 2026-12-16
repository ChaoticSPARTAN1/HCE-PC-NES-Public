; Battle Creek NES Slayer (1P vs 3 Bots) Main Game Loop & Match State Machine (Xbox Menu + 3D Ring + Dynamic Palettes)
.include "../engine/mmc5.inc"
.include "../game/game.inc"

MENU_RING_FIRST = 768
MENU_RING_COUNT = 24

.segment "RAM_BSS"
loop_phase:     .res 1          ; 0 = Zapper scan frame, 1 = Full-CPU game/stream/OAM frame
menu_anim_div:  .res 1
tail_did_copy:  .res 1
game_paused:    .res 1          ; 0 = running, 1 = in-game Pause overlay active
go_res_str:     .res 17         ; "VICTORY!        " or "DEFEAT!         " (0-terminated)
go_score_str:   .res 17         ; "SCORE:  X - Y   " (0-terminated)

.segment "CODE"

.proc load_battle_creek_palettes
    ; Copy 4 Battle Creek ExGrafix Dual Palettes (PAL_A & PAL_B) from BANK_META0
    lda #($80 | BANK_META0)
    sta MMC5_PRG_8000
    ldx #15
:   lda world_bg_pal_a,x
    sta pal_buf_a,x
    lda world_bg_pal_b,x
    sta pal_buf_b,x
    dex
    bpl :-
    ; Lock Pal 2 (Sky / Blue Steel / Covenant Plasma) to exact steady colors (zero 30Hz lavender strobe)
    .repeat 4, I
        lda pal_buf_a+8+I
        sta pal_buf_b+8+I
    .endrepeat

    lda #0
    sta bg_chr_quad             ; Quadrant 0 for Battle Creek & Hybrid Weapons
    jsr weapon_sync_palettes    ; Sync SP0..SP3 dual sprite palettes dynamically
    lda #1
    sta pal_dirty
    rts
.endproc

.proc check_exram_tail
    lda exram_tail_pending
    beq :+
    jsr exram_copy_tail
    lda #0
    sta exram_tail_pending
:   rts
.endproc

.proc start_slayer_match
    lda #STATE_PLAYING
    sta game_state
    lda #0
    sta opt_flash_state
    sta opt_pending_fire
    sta opt_burst_lock
    sta opt_dark_ok
    sta game_paused
    lda #$FF
    sta opt_hit_bot
    jsr weapon_init
    jsr bot_init
    jsr combat_init
    jsr load_battle_creek_palettes
    jsr world_nav_reset
    jsr world_load_frame_dir
    lda #$FF
    sta applied_pal_set
    jsr world_apply_frame_pal
    jsr load_frame_compressed
    jsr weapon_stamp_bg
    lda #1
    sta stream_ready
    sta stream_state
    sta stream_commit
    lda #0
    sta nav_dirty
    lda #SFX_SLAYER
    jsr apu_play_sfx
    rts
.endproc

.proc start_calib_mode
    lda #STATE_CALIB
    sta game_state
    lda #0
    sta pad1_new
    sta zap_trig_new
    sta nav_dirty
    sta opt_flash_state
    sta opt_pending_fire
    sta opt_burst_lock
    sta opt_dark_ok
    sta game_paused
    lda #$FF
    sta opt_hit_bot
    jsr weapon_init
    jsr bot_init
    jsr combat_init
    jsr load_battle_creek_palettes
    jsr world_nav_reset
    lda #9                  ; Bright central Battle Creek canyon view (Node 9 Dir 0)
    sta cur_node
    lda #0
    sta cur_dir
    lda #$FF
    sta wpn_pose_stamped
    sta wpn_pose_shown
    jsr world_load_frame_dir
    lda #$FF
    sta applied_pal_set
    jsr world_apply_frame_pal
    jsr load_frame_compressed
    jsr calib_enter
    lda #1
    sta stream_ready
    sta stream_state
    sta stream_commit
    lda #SFX_UI_FORWARD
    jsr apu_play_sfx
    rts
.endproc

; Return cleanly from gameplay/calibration into Menu screen A with cursor X
.proc return_to_menu_common
    sta menu_screen
    stx menu_cursor
    lda #STATE_TITLE
    sta game_state
    lda #0
    sta sniper_zoom
    sta wpn_burst_rem
    sta pad1_new
    sta zap_trig_new
    sta opt_flash_state
    sta opt_pending_fire
    sta opt_burst_lock
    sta opt_dark_ok
    sta stream_state
    sta stream_half_done
    sta stream_ready
    sta stream_commit
    sta exram_tail_pending
    sta zap_do_scan
    sta game_paused
    sta loop_phase
    sta menu_ring_idx
    sta menu_ring_pending
    sta menu_ring_shown
    lda #$FF
    sta opt_hit_bot
    sta wpn_pose_stamped
    sta wpn_pose_shown
    lda #$1E
    sta ppu_mask_val
    lda #1
    sta menu_dirty
    jsr menu_load_palettes
    jsr load_menu_ring_frame
    lda #SFX_UI_BACK
    jsr apu_play_sfx
    rts
.endproc

.proc return_to_settings_menu
    lda #MENU_SETTINGS
    ldx #0
    jmp return_to_menu_common
.endproc

.proc return_to_main_menu
    lda #MENU_MAIN
    ldx #1
    jmp return_to_menu_common
.endproc

; Helper: format A (0..99) into go_score_str at offset Y (ones) and Y-1 (tens if >=10)
.proc fmt_score_digits
    ldx #$00
@tens:
    cmp #10
    bcc @ones
    sbc #10
    inx
    bne @tens
@ones:
    clc
    adc #'0'
    sta go_score_str,y
    txa
    beq @done
    clc
    adc #'0'
    sta go_score_str-1,y
@done:
    rts
.endproc

; Populate VICTORY!/DEFEAT! + Score strings and enter Xbox Game Over Menu
.proc enter_gameover_menu
    ldx #16
    lda score_p
    cmp score_e
    bcc @is_defeat
@cp_win:
    lda str_go_win,x
    sta go_res_str,x
    dex
    bpl @cp_win
    bmi @cp_score
@is_defeat:
    lda str_go_lose,x
    sta go_res_str,x
    dex
    bpl @is_defeat
@cp_score:
    ldx #16
:   lda str_go_sc,x
    sta go_score_str,x
    dex
    bpl :-
    lda score_p
    ldy #8
    jsr fmt_score_digits
    lda score_e
    ldy #12
    jsr fmt_score_digits
    lda #MENU_GAMEOVER
    ldx #2
    jmp return_to_menu_common
.endproc

.proc load_menu_ring_frame
    lda #<MENU_RING_FIRST
    clc
    adc menu_ring_idx
    sta cur_frame_lo
    lda #>MENU_RING_FIRST
    adc #$00
    sta cur_frame_hi
    lda menu_ring_idx
    sta menu_ring_pending
    jsr world_load_frame_dir
    jsr load_frame_compressed
    jsr menu_stamp_bg
    lda #1
    sta stream_ready
    sta stream_state
    sta stream_commit
    rts
.endproc

.proc game_main
    lda #STATE_TITLE
    sta game_state
    jsr weapon_init
    jsr bot_init
    jsr combat_init
    jsr menu_init

    ; Load initial 3D Halo Ring Menu Frame and write directly to $2000 while PPU/NMI/IRQ are OFF
    jsr load_menu_ring_frame
    bit PPUSTATUS
    lda #$20
    sta PPUADDR
    lda #$00
    sta PPUADDR
    jsr SLED_START
    bit PPUSTATUS
    lda #$23
    sta PPUADDR
    lda #$C0
    sta PPUADDR
    ldx #$00
:   lda COMP_EXRAM,x
    sta PPUDATA
    inx
    cpx #$40
    bne :-

    lda #$00
    sta stream_state
    sta stream_ready
    sta stream_commit
    sta stream_half_done
    sta exram_tail_pending
    sta nt_show_bit
    sta menu_ring_shown
    sta loop_phase
    sta menu_anim_div
    sta game_paused
    lda #$24
    sta nt_back_hi

    bit PPUSTATUS
:   bit PPUSTATUS
    bpl :-
    lda MMC5_IRQ_STAT
    lda #1
    sta nmi_enable
    lda ppu_ctrl_val
    sta PPUCTRL
    cli
    jsr wait_nmi
    jsr check_exram_tail

main_loop_entry:
@main_loop:
    lda opt_flash_state
    beq @chk_game_loop
    jmp opt_state_tick
@chk_game_loop:
    lda game_state
    cmp #STATE_PLAYING
    beq @chk_p0_scan
    cmp #STATE_CALIB
    bne @skip_zapper_scan
@chk_p0_scan:
    lda loop_phase
    bne @phase1_full_cpu
    lda stream_state
    cmp #4
    beq @phase1_full_cpu
    lda exram_tail_pending
    bne @phase1_full_cpu

    lda #1
    sta zap_do_scan
    jsr wait_nmi
    jsr check_exram_tail
    jsr zap_process
    lda game_state
    cmp #STATE_CALIB
    bne @p0_normal_scan
    lda cal_phase
    bne @p0_normal_scan
    jmp @state_calib        ; 60 Hz Pass 1 Calibration (scan + logic + OAM every frame)
@p0_normal_scan:
    lda #1
    sta loop_phase
    jmp main_loop_entry

@skip_zapper_scan:
    jsr wait_nmi
    jsr check_exram_tail
    jsr zap_process
    lda #$00
    sta tail_did_copy
    jmp @phase1_logic

@phase1_full_cpu:
    jsr wait_nmi
    lda exram_tail_pending
    sta tail_did_copy
    jsr check_exram_tail
    jsr read_trigger        ; 60 Hz trigger polling across Phase 0 & Phase 1!

@phase1_logic:
    lda game_state
    cmp #STATE_TITLE
    beq @state_title
    cmp #STATE_PLAYING
    beq @state_playing
    cmp #STATE_CALIB
    bne :+
    jmp @state_calib
:   jmp @state_gameover

@state_title:
    lda zap_valid
    beq :+
    lda zap_x
    sta aim_x
    lda zap_y
    sta aim_y
:   jsr menu_tick
    pha
    lda #0
    sta pad1_new
    sta zap_trig_new
    pla
    beq @anim_menu_ring
    cmp #2
    beq @launch_calib
    jsr start_slayer_match
    jmp @draw_all
@launch_calib:
    jsr start_calib_mode
    jmp @draw_all

@anim_menu_ring:
    lda stream_state
    beq :+
    jmp @draw_all
:   lda menu_dirty
    bne @commit_ring_now
    inc menu_anim_div
    lda menu_anim_div
    cmp #4                  ; Advance 3D Halo Ring (~12-15 FPS smooth OG Xbox loop without blocking NMI)
    bcs @commit_ring_now
    jmp @draw_all
@commit_ring_now:
    lda #0
    sta menu_dirty
    sta menu_anim_div
    inc menu_ring_idx
    lda menu_ring_idx
    cmp #MENU_RING_COUNT
    bcc :+
    lda #0
    sta menu_ring_idx
:   jsr load_menu_ring_frame
    jmp @draw_all

@state_playing:
    lda game_paused
    beq @chk_pause_enter
    lda pad1_new
    and #BTN_START
    bne @do_unpause
    lda pad1_new
    and #(BTN_B | BTN_SELECT)
    bne @do_pause_quit
@pause_hold:
    lda #0
    sta pad1_new
    sta zap_trig_new
    jmp @draw_all
@do_unpause:
    lda #0
    sta game_paused
    sta pad1_new
    sta zap_trig_new
    lda #$1E
    ldx wpn_id
    cpx #WPN_SNIPER
    bne :+
    ldx sniper_zoom
    beq :+
    lda #$5E
:   sta ppu_mask_val
    lda #SFX_UI_FORWARD
    jsr apu_play_sfx
    jmp @draw_all
@do_pause_quit:
    lda #0
    sta pad1_new
    sta zap_trig_new
    jsr return_to_main_menu
    jmp @draw_all
@chk_pause_enter:
    lda pad1_new
    and #BTN_START
    beq @not_paused
    lda #1
    sta game_paused
    lda #$FE
    sta ppu_mask_val
    lda #0
    sta pad1_new
    sta zap_trig_new
    lda #SFX_UI_CURSOR
    jsr apu_play_sfx
    jmp @draw_all
@not_paused:
    jsr weapon_update
    lda #0
    sta pad1_new
    sta zap_trig_new
    jsr combat_tick
    jsr bot_sync_active_back

    lda stream_state
    ora tail_did_copy
    beq :+
    jmp @draw_all
:   jsr world_nav_tick
    lda nav_dirty
    beq @chk_wpn_bg
    lda #0
    sta nav_dirty
    jsr world_load_frame_dir
    lda #$FF
    sta applied_pal_set
    jsr world_apply_frame_pal
    jsr load_frame_compressed
    jsr weapon_stamp_bg
    lda #1
    sta stream_ready
    sta stream_state
    sta stream_commit
    jmp @keep_oam_phase1

@chk_wpn_bg:
    lda wpn_pose_id
    cmp wpn_pose_stamped
    bne @do_wpn_bg
    jsr bot_update
    jmp @draw_all
@do_wpn_bg:
    lda wpn_pose_stamped
    cmp #$FF
    beq @do_stamp_only
    jsr weapon_unstamp_bg   ; Frame T: restore clean map BG (~13k cyc), finish well before VBlank
    lda wpn_pose_id
    cmp #$FF
    bne @keep_oam_phase1
    ; Sniper zoomed in (pose=$FF): commit clean unstamped view to PPU right away!
    lda #$FF
    sta wpn_pose_pending
    lda wpn_id
    sta wpn_id_pending
    lda #1
    sta stream_ready
    sta stream_state
    sta stream_commit
    jmp @keep_oam_phase1
@do_stamp_only:
    jsr weapon_stamp_bg     ; Frame T+1: stamp new pose BG (~13k cyc), start 3-frame commit
    lda #1
    sta stream_ready
    sta stream_state
    sta stream_commit
@keep_oam_phase1:
    lda #1
    sta loop_phase
    jmp main_loop_entry

@state_calib:
    jsr calib_tick
    beq @calib_stay
    lda #0
    sta pad1_new
    sta zap_trig_new
    jsr return_to_settings_menu
    jmp @draw_all
@calib_stay:
    lda cal_need_stamp
    beq @chk_cal_ph
    lda #0
    sta cal_need_stamp
    jsr opt_restore_pals
@chk_cal_ph:
    lda cal_phase
    bne @calib_p2
    lda #0
    sta pad1_new
    sta zap_trig_new
    jmp @draw_all
@calib_p2:
    jsr weapon_update
    lda #0
    sta pad1_new
    sta zap_trig_new
    jsr combat_tick
    jsr bot_sync_active_back
    lda stream_state
    ora tail_did_copy
    bne @calib_draw_exit
    lda wpn_pose_id
    cmp wpn_pose_stamped
    beq @calib_draw_exit
    jmp @do_wpn_bg
@calib_draw_exit:
    jmp @draw_all

@state_gameover:
    lda zap_valid
    beq :+
    lda zap_x
    sta aim_x
    lda zap_y
    sta aim_y
:   lda end_timer
    beq @enter_go_ui
    dec end_timer
    lda end_timer
    cmp #90
    bcs @go_wait_clr
    lda pad1_new
    and #(BTN_START | BTN_A)
    bne @enter_go_ui
@go_wait_clr:
    lda #0
    sta pad1_new
    sta zap_trig_new
    jmp @draw_all
@enter_go_ui:
    lda #0
    sta pad1_new
    sta zap_trig_new
    jsr enter_gameover_menu
    jmp @draw_all

@draw_all:
main_draw_all:
    lda stream_state
    cmp #4
    bne :+
    lda stream_commit
    beq :+
    lda game_state
    beq @skip_world_pal
    cmp #STATE_CALIB
    bne @do_world_pal
    lda cal_phase
    beq @skip_world_pal
@do_world_pal:
    jsr world_apply_frame_pal
@skip_world_pal:
    lda wpn_pose_pending
    sta wpn_pose_shown
    lda wpn_id_pending
    sta wpn_id_shown
    jsr wpn_bg_mask_commit
    lda #1
    pha
    jmp @do_oam
:   lda #0
    pha
@do_oam:
    lda #0
    sta vfx_bank_busy
    jsr oam_clear
    lda game_state
    cmp #STATE_CALIB
    beq @draw_calib_oam
    jsr hud_draw
    lda game_state
    cmp #STATE_PLAYING
    bne @draw_done_oam
    jsr weapon_draw
    jsr draw_world_fx
    jsr pickups_draw_near
    jsr bot_draw
    jsr pickups_draw_far
    jsr draw_aim_beacon
    lda game_paused
    beq @draw_done_oam
    lda #2
    sta tmp0
    ldx #118
    ldy #104
    lda #SPR_TILE_SCOPE_L
    jsr oam_push_guarded
    ldx #130
    ldy #104
    lda #SPR_TILE_SCOPE_L
    jsr oam_push_guarded
    jmp @draw_done_oam
@draw_calib_oam:
    jsr calib_draw_hud
    lda cal_phase
    beq @draw_done_oam
    jsr weapon_draw
    jsr draw_world_fx
    jsr bot_draw
    jsr draw_aim_beacon
@draw_done_oam:   pla
    bne @lp_one
    lda stream_state
    cmp #4
    bne @lp_zero
    lda stream_commit
    bne @lp_one
@lp_zero:
    lda #0
    jmp @lp_store
@lp_one:
    lda #1
@lp_store:
    sta loop_phase
    jmp main_loop_entry
.endproc

.proc opt_restore_pals
    jsr load_battle_creek_palettes
    lda #$FF
    sta applied_pal_set
    jsr world_apply_frame_pal
    lda #$1E
    ldx wpn_id
    cpx #WPN_SNIPER
    bne :+
    ldx sniper_zoom
    beq :+
    lda #$5E
:   sta ppu_mask_val
    rts
.endproc

; 2-Frame CRT Duck-Hunt Optical White-Box Target Interrogation State Machine
.proc opt_state_tick
    dec opt_watchdog
    bne :+
    jmp @opt_abort_miss
:   lda stream_state
    ora exram_tail_pending
    beq @stream_clear
    jsr wait_nmi
    jsr check_exram_tail
    jsr read_trigger
    jmp game_main::main_loop_entry

@stream_clear:
    lda opt_flash_state
    cmp #1
    bne @setup_whitebox

    ; State 1: Pure-Black $0F Baseline Frame across BG + Sprites + Clear OAM
    ldx #15
    lda #$0F
:   sta pal_buf_a,x
    sta pal_buf_b,x
    sta spr_pal_a,x
    sta spr_pal_b,x
    dex
    bpl :-
    jsr oam_clear_fast
    jmp @run_opt_scan

@setup_whitebox:
    ; State 2: Hold palettes pure-black ($0F) while building all white-box OAM sprites
    ; so a mid-loop NMI never flashes a partial 1-sprite frame; then arm pure-white ($30).
    ldx #15
    lda #$0F
:   sta pal_buf_a,x
    sta pal_buf_b,x
    sta spr_pal_a,x
    sta spr_pal_b,x
    dex
    bpl :-
    jsr opt_draw_bot_whitebox
    ldx #15
:   txa
    and #$03
    beq @wb_keep_blk
    lda #$30
    sta spr_pal_a,x
    sta spr_pal_b,x
@wb_keep_blk:
    dex
    bpl :-

@run_opt_scan:
    lda #1
    sta pal_dirty
    sta zap_do_scan
    lda #$1E
    sta ppu_mask_val
    jsr wait_nmi
    jsr check_exram_tail
    jsr read_trigger

    lda opt_flash_state
    cmp #1
    bne @eval_whitebox

    ; Evaluate Black baseline: expect zap_k_band == $FF (1-frame phosphor-decay settle retry if lit once)
    lda zap_k_band
    cmp #$FF
    beq @black_clean
    lda opt_dark_ok
    bne @glare_abort
    lda #2
    sta opt_dark_ok
    jmp game_main::main_loop_entry
@glare_abort:
    lda #3
    sta opt_last_res
    jmp @opt_abort_miss
@black_clean:
    lda #1
    sta opt_dark_ok
    lda #0
    jsr opt_find_next_bot
    cmp #$FF
    beq @miss_jmp
    sta opt_bot_idx
    lda #2
    sta opt_flash_state
    jmp game_main::main_loop_entry

@miss_jmp:
    jmp @opt_abort_miss

@eval_whitebox:
    lda zap_k_band
    bpl @opt_hit
    lda game_state
    cmp #STATE_CALIB
    beq @miss_jmp
    lda opt_bot_idx
    clc
    adc #1
    jsr opt_find_next_bot
    cmp #$FF
    beq @miss_jmp
    sta opt_bot_idx
    lda #6
    sta opt_watchdog
    jmp game_main::main_loop_entry

@opt_hit:
    lda #2
    sta opt_last_res
    lda game_state
    cmp #STATE_CALIB
    bne :+
    lda #SFX_UI_CURSOR
    jsr apu_play_sfx
:   ldx opt_bot_idx
    stx opt_hit_bot
    stx active_bot_idx
    jsr bot_load_slot_x
    lda #1
    sta opt_burst_lock
    sta target_locked
    lda bot_sx
    cmp #16
    bcs :+
    lda #16
:   cmp #240
    bcc :+
    lda #240
:   sta aim_x
    ; Compute vertical hit scanline inside bot for optical Sniper headshots: group*3 + 3
    lda zap_k_band
    sta MMC5_MUL_A
    lda #3
    sta MMC5_MUL_B
    clc
    lda MMC5_MUL_A
    adc #3
    bcc :+
    lda #223
:   cmp #8
    bcs :+
    lda #8
:   cmp bot_sy
    bcc :+
    lda bot_sy
:   sta aim_y
    jsr opt_restore_pals
    jsr weapon_commit_opt_shot
    jsr bot_sync_active_back
    jsr oam_clear_fast
    lda #1
    sta loop_phase
    jmp game_main::main_loop_entry

@opt_abort_miss:
    lda opt_dark_ok
    cmp #1
    bne :+
    sta opt_last_res        ; 1 = OPT MISS (white box ran, photodiode stayed dark)
:   lda #0
    sta target_locked
    sta opt_burst_lock
    lda #$FF
    sta opt_hit_bot
    jsr opt_restore_pals
    jsr weapon_commit_opt_shot
    jsr bot_sync_active_back
    jsr oam_clear_fast
    lda #1
    sta loop_phase
    jmp game_main::main_loop_entry
.endproc

; 4x-unrolled Y-only OAM clear (496 cyc vs 2560 cyc, preserving mmc5.s size before zapper.s)
.proc oam_clear_fast
    lda #$00
    ldx #$1F
:   sta oam_row_cnt,x
    dex
    bpl :-
    lda #$F8
    ldx #$3C
:   sta oam_buf,x
    sta oam_buf+$40,x
    sta oam_buf+$80,x
    sta oam_buf+$C0,x
    dex
    dex
    dex
    dex
    bpl :-
    lda #$04
    sta oam_idx
    rts
.endproc

.segment "RODATA"
str_go_win:  .asciiz "VICTORY         "
str_go_lose: .asciiz "DEFEAT          "
str_go_sc:   .asciiz "SCORE:  0 - 0   "
