; First-Person 6-Weapon Perspective Controller & Z-Sorted Renderer (V3 Battle Creek)
; Supports: MA5B AR (0), M6D Pistol (1), Plasma Rifle (2), Needler (3), Sniper (4), Rocket (5)
; Actions : Aim (9x5 / 5x3), Fire (Recoil), Reload, Melee, Throw Grenade, Jump
; Z-Order : Gun OAM Perimeter FIRST -> Muzzle Flash SECOND (flash renders BEHIND gun barrel!)
.include "../engine/mmc5.inc"
.include "../game/game.inc"

.segment "ZEROPAGE"
wpn_id:              .res 1     ; 0=AR, 1=Pistol, 2=Plasma, 3=Needler, 4=Sniper, 5=Rocket
wpn_gx:              .res 1     ; 0..8
wpn_gy:              .res 1     ; 0..4
wpn_pose_id:         .res 1     ; 0..209 global pose index
wpn_fire_timer:      .res 1     ; fire rate cooldown
wpn_fire_anim_timer: .res 1     ; visual recoil animation timer
wpn_reload_timer:    .res 1
wpn_melee_timer:     .res 1
wpn_gren_timer:      .res 1
wpn_jump_timer:      .res 1
sniper_zoom:         .res 1     ; 0=off, 1=2X, 2=10X (WPN_SNIPER)
aim_x:               .res 1
aim_y:               .res 1
muzzle_x:            .res 1
muzzle_y:            .res 1
flash_timer:         .res 1
sp_cnt:              .res 1
sp_idx:              .res 1
gtmp0:               .res 1
gtmp1:               .res 1
wpn_clean_p:         .res 2
wpn_clean_ex:        .res 2
wpn_sled_rem:        .res 1
wpn_run_cnt:         .res 1
wpn_tmp_c:           .res 1
wpn_tmp_pal:         .res 1

.segment "RAM_BSS"
wpn_mag:             .res WPN_COUNT ; Active magazine / battery per weapon 0..6
wpn_burst_rem:       .res 1         ; Follow-up burst shots remaining on OEM full-click
pp_charge:           .res 1         ; Plasma Pistol charge level (0..40)
pp_overheat:         .res 1         ; Plasma Pistol overheat vent countdown

.segment "GAMECODE"

; weapon_init moved to calib.s (BANK_CODE2) to keep GAMECODE lean!

; Equip picked-up Battle Creek map weapon (A = 0..5) and refill its magazine
.proc weapon_select_pickup
    cmp #WPN_COUNT
    bcs @skip
    cmp wpn_id
    beq @refill_only
    sta wpn_id
    tax
    lda wpn_max_mag_tbl,x
    sta wpn_mag,x
    lda #0
    sta sniper_zoom
    sta wpn_burst_rem
    sta pp_charge
    sta pp_overheat
    sta wpn_reload_timer
    sta wpn_fire_anim_timer
    lda #$1E
    sta ppu_mask_val
    lda #4
    sta wpn_fire_timer
    jsr apu_play_pickup
    rts
@refill_only:
    tax
    lda wpn_max_mag_tbl,x
    sta wpn_mag,x
    rts
@skip:
    rts
.endproc

; Update aim, weapon cycle/pickup, jump/melee/grenade/reload/fire actions, & global pose ID
.proc weapon_update
    lda zap_valid
    beq @skip_zap_copy
@do_zap_copy:
    lda zap_x
    cmp #16
    bcs :+
    lda #16
:   cmp #240
    bcc :+
    lda #240
:   sta aim_x
    lda zap_y
    cmp #16
    bcs :+
    lda #16
:   cmp #210
    bcc :+
    lda #210
:   sta aim_y
@skip_zap_copy:

    ; Apply X hysteresis on wpn_gx
@chk_gx_left:
    ldx wpn_gx
    beq @chk_gx_right
    lda gx_div_lo,x
    sec
    sbc #AIM_STICK
    cmp aim_x
    bcc @chk_gx_right
    beq @chk_gx_right
    dec wpn_gx
    jmp @chk_gx_left
@chk_gx_right:
    ldx wpn_gx
    cpx #8
    bcs @chk_gy_up
    lda gx_div_lo+1,x
    clc
    adc #AIM_STICK
    cmp aim_x
    bcs @chk_gy_up
    inc wpn_gx
    jmp @chk_gx_right

@chk_gy_up:
    ldx wpn_gy
    beq @chk_gy_down
    lda gy_div_lo,x
    sec
    sbc #AIM_STICK
    cmp aim_y
    bcc @chk_gy_down
    beq @chk_gy_down
    dec wpn_gy
    jmp @chk_gy_up
@chk_gy_down:
    ldx wpn_gy
    cpx #4
    bcs @done_grid
    lda gy_div_lo+1,x
    clc
    adc #AIM_STICK
    cmp aim_y
    bcs @done_grid
    inc wpn_gy
    jmp @chk_gy_down
@done_grid:

    ; Select ($20): cycle across all 6 Battle Creek weapons
    lda pad1_new
    and #BTN_SELECT
    beq @chk_actions
    lda wpn_reload_timer
    bne @chk_actions
    inc wpn_id
    lda wpn_id
    cmp #WPN_COUNT
    bcc :+
    lda #0
    sta wpn_id
:   lda #0
    sta sniper_zoom
    sta wpn_burst_rem
    sta pp_charge
    sta pp_overheat
    lda #$1E
    sta ppu_mask_val
    lda #4
    sta wpn_fire_timer

@chk_actions:
    lda player_hp
    bne :+
    lda #0
    sta sniper_zoom
    sta wpn_burst_rem
    lda #$1E
    sta ppu_mask_val
    jmp @tick_timers
:
    ; Down+B = Reload; Up+B = Throw Frag Grenade; plain B = Sniper 2X/10X Zoom or Melee
    lda pad1_new
    and #BTN_B
    beq @chk_a_jump
    lda pad1
    and #BTN_DOWN
    beq @chk_up_frag
    jsr weapon_start_reload
    jmp @tick_timers
@chk_up_frag:
    lda pad1
    and #BTN_UP
    beq @chk_zoom_or_melee
    lda wpn_gren_timer
    bne @tick_timers
    lda #0                  ; Up + B -> Throw Frag Grenade
    jsr combat_throw_grenade
    bcc @tick_timers
@gren_thrown_ok:
    lda #0
    sta sniper_zoom
    sta wpn_reload_timer
    lda #$1E
    sta ppu_mask_val
    lda #26
    sta wpn_gren_timer
    jmp @tick_timers
@chk_zoom_or_melee:
    jsr weapon_get_disp_id
    cmp #WPN_COUNT
    bcs @do_melee
    cmp #WPN_SNIPER
    bne @do_melee
    inc sniper_zoom
    lda sniper_zoom
    cmp #3
    bcc :+
    lda #0
    sta sniper_zoom
:   cmp #0
    beq @zoom_off_mask
    lda #$5E                ; Green Emphasis emerald digital scope tint
    jmp :+
@zoom_off_mask:
    lda #$1E
:   sta ppu_mask_val
    lda #SFX_UI_CURSOR
    jsr apu_play_sfx
    jmp @tick_timers
@do_melee:
    lda wpn_melee_timer
    bne @tick_timers
    lda #24
    sta wpn_melee_timer
    lda #0
    sta wpn_reload_timer
    jsr combat_melee_player
    jmp @tick_timers

@chk_a_jump:
    ; Down+A = Throw Sticky Plasma Grenade; plain A (when Zapper present) = Jump
    lda pad1_new
    and #BTN_A
    beq @tick_timers
    lda pad1
    and #BTN_DOWN
    beq @chk_plain_a_jump
    lda wpn_gren_timer
    bne @tick_timers
    lda #1                  ; Down + A -> Throw Sticky Plasma Grenade
    jsr combat_throw_grenade
    bcs @gren_thrown_ok
    jmp @tick_timers
@chk_plain_a_jump:
    lda zap_present
    beq @tick_timers
    lda wpn_jump_timer
    bne @tick_timers
    lda #16
    sta wpn_jump_timer
    jsr apu_play_air_lift

@tick_timers:
    lda flash_timer
    beq :+
    dec flash_timer
:   lda pp_overheat
    beq :+
    dec pp_overheat
:   lda wpn_fire_timer
    beq :+
    dec wpn_fire_timer
:   lda wpn_fire_anim_timer
    beq :+
    dec wpn_fire_anim_timer
:   lda wpn_melee_timer
    beq :+
    dec wpn_melee_timer
:   lda wpn_gren_timer
    beq :+
    dec wpn_gren_timer
:   lda wpn_jump_timer
    beq :+
    dec wpn_jump_timer
:   lda wpn_reload_timer
    beq @check_fire
    dec wpn_reload_timer
    beq :+
    jmp @select_pose
:   ; Reload done -> refill current weapon mag
    ldx wpn_id
    lda wpn_max_mag_tbl,x
    sta wpn_mag,x
    jmp @select_pose

@check_fire:
    lda player_hp
    bne :+
    jmp @select_pose
:   lda wpn_melee_timer
    ora wpn_gren_timer
    beq :+
    jmp @select_pose
:
    lda zap_present
    bne @use_zap_trig
    lda pad1
    sta gtmp0
    lda pad1_new
    sta gtmp1
    jmp @eval_trig
@use_zap_trig:
    lda zap_trig
    beq @trig_zero
    lda #$80
    jmp :+
@trig_zero:
    lda #$00
:   sta gtmp0
    lda zap_trig_new
    beq :+
    lda #$80
:   sta gtmp1
@eval_trig:
    jsr weapon_get_disp_id
    cmp #WPN_COUNT
    bcc @not_carrier_trig
    lda gtmp1
    and #$80
    bne :+
    jmp @select_pose
:   lda #24
    sta wpn_melee_timer
    lda #0
    sta wpn_reload_timer
    jsr combat_melee_player
    jmp @select_pose
@not_carrier_trig:
    jsr pp_charge_tick
    beq :+
    jmp @select_pose
:   lda wpn_fire_timer
    beq :+
    jmp @select_pose
:
    ldx wpn_id
    lda wpn_is_auto_tbl,x
    bne @want_auto
    lda gtmp1               ; semi-auto / heavy weapon: strictly 1 shot per pull/click
    and #$80
    bne @do_fire
    jmp @select_pose
@want_auto:
    lda gtmp1               ; fresh OEM full-click or half-pull edge?
    and #$80
    beq @chk_auto_hold
    lda zap_burst_en
    beq @chk_auto_hold
    lda wpn_burst_tbl,x
    sta wpn_burst_rem
    jmp @do_fire
@chk_auto_hold:
    lda wpn_burst_rem       ; consume burst budget on both held & released ticks (exact N-round burst)
    beq @chk_cont_hold
    dec wpn_burst_rem
    jmp @do_fire
@chk_cont_hold:
    lda gtmp0               ; continuous half-pull hold = full auto stream!
    and #$80
    bne @do_fire
    jmp @select_pose

@do_fire:
    ldx wpn_id
    lda wpn_mag,x
    bne :+
    jsr weapon_start_reload
    jmp @select_pose
:   ; Intercept fresh trigger pull edge when CRT optical white-box interrogation is active
    lda opt_flash_state
    ora opt_pending_fire
    bne @wait_opt_pose
    lda gtmp1
    and #$80
    beq @chk_opt_burst_lock
    jsr zap_should_opt_flash
    beq @chk_opt_burst_lock
    lda #1
    sta opt_flash_state
    sta opt_pending_fire
    lda #0
    sta opt_bot_idx
    sta opt_dark_ok
    sta opt_burst_lock
    lda #$FF
    sta opt_hit_bot
    lda #16
    sta opt_watchdog
@wait_opt_pose:
    jmp @select_pose

@chk_opt_burst_lock:
    lda opt_burst_lock
    beq @fire_commit_now
    lda bot_vis
    beq @fire_commit_now
    lda bot_ai_state
    cmp #BOT_DEAD
    beq @fire_commit_now
    lda #1
    sta target_locked

@fire_commit_now:
    jsr weapon_commit_opt_shot
    jmp @select_pose

@select_pose:
    jsr weapon_select_carrier_pose
    bcc :+
    rts
:   ; Hide 1P Sniper chassis cleanly when zoomed into 2X/10X digital scope
    lda wpn_id
    cmp #WPN_SNIPER
    bne @sel_norm_pose
    lda sniper_zoom
    beq @sel_norm_pose
    lda wpn_gren_timer
    ora wpn_reload_timer
    ora wpn_melee_timer
    bne @sel_norm_pose
    lda #$FF
    sta wpn_pose_id
    lda #128
    sta muzzle_x
    lda #204
    sta muzzle_y
    rts
@sel_norm_pose:
    lda #($80 | BANK_META2)
    sta MMC5_PRG_8000
    ldx wpn_id
    lda wpn_action_base,x
    sta gtmp0               ; grid count (45 or 15)

    ; Action priority: Melee > Grenade > Reload > Jump > Fire > Aim Grid
    lda wpn_melee_timer
    beq @chk_gren_p
@chk_melee_phase:
    lda gtmp0
    clc
    adc #4
    ldy wpn_melee_timer
    cpy #13
    bcs :+
    adc #1                  ; melee1
:   jmp @have_local

@chk_gren_p:
    lda wpn_gren_timer
    beq @chk_rel_p
    lda gtmp0
    clc
    adc #6
    ldy wpn_gren_timer
    cpy #14
    bcs :+
    adc #1                  ; grenade1
:   jmp @have_local

@chk_rel_p:
    lda wpn_reload_timer
    beq @chk_jump_p
    lda gtmp0
    clc
    adc #2
    ldy wpn_reload_timer
    cpy #20
    bcs :+
    adc #1                  ; reload1
:   jmp @have_local

@chk_jump_p:
    lda wpn_jump_timer
    beq @chk_fire_p
    lda gtmp0
    clc
    adc #8
    ldy wpn_jump_timer
    cpy #9
    bcs :+
    adc #1                  ; jump1
:   jmp @have_local

@chk_fire_p:
    lda wpn_fire_anim_timer
    beq @aim_grid_pose
    ; Keep angled 9x5/5x3 barrel when aiming off-center; play fire0/fire1 near center or for Sniper/Rocket/Needler!
    lda wpn_id
    cmp #WPN_SNIPER
    bcs @use_fire_pose
    lda wpn_gx
    cmp #3
    bcc @aim_grid_pose
    cmp #6
    bcs @aim_grid_pose
@use_fire_pose:
    lda gtmp0               ; fire0
    ldy wpn_fire_anim_timer
    cpy #3
    bcs :+
    adc #1                  ; fire1
:   jmp @have_local

@aim_grid_pose:
    ldx wpn_id
    lda wpn_grid_mode,x
    bne @grid_5x3
    ; 9x5: gy * 9 + gx
    lda wpn_gy
    asl a
    asl a
    asl a
    clc
    adc wpn_gy
    adc wpn_gx
    jmp @have_local
@grid_5x3:
    ; 5x3: (gy >> 1) * 5 + (gx >> 1)
    lda wpn_gy
    lsr a
    sta gtmp1
    asl a
    asl a
    clc
    adc gtmp1
    sta gtmp1
    lda wpn_gx
    lsr a
    clc
    adc gtmp1

@have_local:
    ldx wpn_id
    clc
    adc wpn_base_pid,x
    sta wpn_pose_id

@lookup_muzzle:
    ldx wpn_pose_shown
    cpx #$FF
    bne :+
    ldx wpn_pose_id
:   lda wpn_muzzle_x,x
    sta muzzle_x
    lda wpn_muzzle_y,x
    sta muzzle_y

    ; Smooth sub-cell muzzle tracking when aiming in grid
    ldx wpn_gx
    lda aim_x
    sec
    sbc gx_center,x
    bpl @pos_dx
    eor #$FF
    clc
    adc #1
    lsr a
    lsr a
    eor #$FF
    clc
    adc #1
    jmp @add_mx
@pos_dx:
    lsr a
    lsr a
@add_mx:
    clc
    adc muzzle_x
    sta muzzle_x

    ldx wpn_gy
    lda aim_y
    sec
    sbc gy_center,x
    bpl @pos_dy
    eor #$FF
    clc
    adc #1
    lsr a
    lsr a
    eor #$FF
    clc
    adc #1
    jmp @add_my
@pos_dy:
    lsr a
    lsr a
@add_my:
    clc
    adc muzzle_y
    sta muzzle_y

    lda #($80 | BANK_META0)
    sta MMC5_PRG_8000
    rts
.endproc

.proc weapon_start_reload
    lda wpn_reload_timer
    bne @already
    ldx wpn_id
    lda wpn_mag,x
    cmp wpn_max_mag_tbl,x
    bcs @already
    lda #0
    sta sniper_zoom
    sta wpn_burst_rem
    lda #$1E
    sta ppu_mask_val
    lda wpn_rel_ticks_tbl,x
    sta wpn_reload_timer
    lda wpn_rel_sfx_tbl,x
    jsr apu_play_sfx
@already:
    rts
.endproc

.proc weapon_sync_palettes
    lda #($80 | BANK_META2)
    sta MMC5_PRG_8000

    ; SP0 = 3D Red Spartan (temporarily boosted orange-yellow-white during UNSC flashes!), SP2 = HUD / Reticle / Fresnel Cyan
    ldx #3
:   lda spartan_sp0_pal_a,x
    sta spr_pal_a,x
    lda spartan_sp0_pal_b,x
    sta spr_pal_b,x
    lda hud_sp2_pal_a,x
    sta spr_pal_a+8,x
    lda hud_sp2_pal_b,x
    sta spr_pal_b+8,x
    dex
    bpl :-

    lda flash_timer
    cmp #2
    bcc @sp0_done
    lda sniper_zoom
    bne @sp0_done
    ldx wpn_id_shown
    cpx #WPN_PLASMA
    beq @sp0_done
    cpx #WPN_PLASMA_PISTOL
    beq @sp0_done
    cpx #WPN_NEEDLER
    beq @sp0_done
    cpx #WPN_COUNT
    bcs @sp0_done
    ; Blazing UNSC Muzzle Flash on SP0 ($16/$27/$38 <-> $17/$27/$30) without touching SP3 LCD/Scope!
    lda #$16
    sta spr_pal_a+1
    lda #$17
    sta spr_pal_b+1
    lda #$27
    sta spr_pal_a+2
    sta spr_pal_b+2
    lda #$38
    sta spr_pal_a+3
    lda #$30
    sta spr_pal_b+3
@sp0_done:

    ; Keep SP2 crisp Halo CE Cyan ($1C/$2C) + Pure White ($30) across Shield Bar, badges, and reticle


    ; SP1 = Active Weapon Chassis (wpn_id_shown * 4)
    ldx wpn_id_shown
    cpx #WPN_PAL_COUNT
    bcc :+
    jsr weapon_get_disp_id
    tax
:   txa
    asl a
    asl a
    sta gtmp0               ; gtmp0 = wpn_id_shown * 4
    tay
    ldx #0
@cp_sp1:
    lda wpn_sp1_pal_a,y
    sta spr_pal_a+4,x
    lda wpn_sp1_pal_b,y
    sta spr_pal_b+4,x
    iny
    inx
    cpx #4
    bne @cp_sp1

    ; SP3 = Covenant Flash palette (if flash_timer>0 or Plasma Pistol charging), Needler Supercombine, or Weapon Accent
    lda flash_timer
    beq @chk_pp_chg_pal
    ldx wpn_id_shown
    cpx #WPN_PAL_COUNT
    bcc :+
    jsr weapon_get_disp_id
    tax
:   cpx #WPN_PLASMA
    beq @use_fl_sp3
    cpx #WPN_PLASMA_PISTOL
    beq @use_fl_sp3
    cpx #WPN_NEEDLER
    bne @chk_blast_pal
@use_fl_sp3:
    ldy gtmp0
@cp_fl_sp3:
    ldx #0
:   lda wpn_fl_pal_a,y
    sta spr_pal_a+12,x
    lda wpn_fl_pal_b,y
    sta spr_pal_b+12,x
    iny
    inx
    cpx #4
    bne :-
    jmp @pal_done

@chk_pp_chg_pal:
    ldx wpn_id_shown
    cpx #WPN_PLASMA_PISTOL
    bne @chk_blast_pal
    lda pp_charge
    cmp #6
    bcs @use_fl_sp3

@chk_blast_pal:
    lda blast_timer
    beq @sp3_norm
    lda blast_pal
    bne @sp3_norm
    ldy #(WPN_NEEDLER * 4)  ; Hot pink/magenta Needler Supercombine
    jmp @cp_fl_sp3

@sp3_norm:
    ldy gtmp0
    ldx #0
:   lda wpn_sp3_pal_a,y
    sta spr_pal_a+12,x
    lda wpn_sp3_pal_b,y
    sta spr_pal_b+12,x
    iny
    inx
    cpx #4
    bne :-

@pal_done:
    lda #1
    sta pal_dirty
    lda #($80 | BANK_META0)
    sta MMC5_PRG_8000
    rts
.endproc

; Draw active 1P weapon pose FIRST, then muzzle flash AFTER (so weapon barrel masks rear of flash!)
.proc weapon_draw
    jsr weapon_sync_palettes
    lda player_hp
    bne :+
    rts
:   ldx wpn_pose_shown
    cpx #$FF
    bne :+
    rts
:
    ; 1) Push ALL 1P Weapon OAM perimeter sprites FIRST (higher PPU priority = IN FRONT OF flash!)
    lda #($80 | BANK_META2)
    sta MMC5_PRG_8000
    lda wpn_chr_bank_lo,x
    sta spr_bank1
    lda wpn_chr_bank_hi,x
    sta spr_bank1_hi
    lda wpn_oam_ptr_lo,x
    sta ptr0
    lda wpn_oam_ptr_hi,x
    sta ptr0+1
    lda wpn_oam_bank,x
    ora #$80
    sta MMC5_PRG_8000

    ; Keep OAM weapon perimeter pixel-locked to 8px-aligned Y rows & BG interior tiles
    ; (Eliminates 2px BG/OAM seam tear & 3-band OAM drops on AR/Sniper/Rocket shrouds!)
    ldy #0
    lda (ptr0),y
    bne :+
    jmp @draw_flash
:   sta sp_cnt
    lda #1
    sta sp_idx
@loop_sp:
    ldy sp_idx
    lda (ptr0),y            ; x
    tax
    iny
    lda (ptr0),y            ; y
    cmp #224
    bcs @skip_sp
    sta gtmp0
    iny
    lda (ptr0),y            ; tile
    pha
    iny
    lda (ptr0),y            ; pal
    ; Yellow-orange chattering Fresnel shield-hit masking on Player's Blue Team arm sprites (pal == 2)
    cmp #2
    bne @pal_ok_sp
    ldy hit_flash_pl
    beq @pal_ok_sp
    ldy player_shield
    beq @pal_ok_sp
    pha
    lda frame_lo
    clc
    adc sp_idx
    and #$01
    beq @keep_blue_arm
    pla
    lda #0                  ; Swap to SP0 yellow-orange-red Fresnel chatter!
    jmp @pal_ok_sp
@keep_blue_arm:
    pla
@pal_ok_sp:
    sta tmp0
    ldy gtmp0
    pla
    jsr oam_push
@skip_sp:
    lda sp_idx
    clc
    adc #4
    sta sp_idx
    dec sp_cnt
    beq :+
    jmp @loop_sp
:
    ; Yellow-orange chattering shield-hit Fresnel spark noise strictly across 1P lower-arm gauntlet region
    lda hit_flash_pl
    beq @draw_flash
    lda player_shield
    beq @draw_flash
    lda sniper_zoom
    bne @draw_flash
    lda frame_lo
    ror a
    ror a
    ror a
    and #$C0                ; Rapid H/V flip chatter on SP0 yellow-orange
    sta tmp0
    lda frame_lo
    asl a
    asl a
    clc
    adc #$10
    and #$1F
    clc
    adc #184
    tax                     ; Right arm spark 1
    ldy #192
    lda #SPR_TILE_SPARK
    jsr oam_push_guarded
    lda frame_lo
    asl a
    and #$0F
    clc
    adc #206
    tax                     ; Right arm spark 2
    ldy #202
    lda #SPR_TILE_SPARK
    jsr oam_push_guarded
    lda frame_lo
    asl a
    asl a
    and #$1F
    clc
    adc #126
    tax                     ; Left hand/arm spark
    ldy #198
    lda #SPR_TILE_SPARK
    jsr oam_push_guarded

@draw_flash:
    ; 2) Push Centered Open CE Muzzle Flash AFTER gun perimeter (sorts strictly BEHIND barrel!)
    jsr weapon_draw_flash
    jsr weapon_draw_pp_fx
    lda #($80 | BANK_META0)
    sta MMC5_PRG_8000
    rts
.endproc

.macro WPN_NEXT_PTR
    inc ptr0
    bne :+
    inc ptr0+1
:
.endmacro

; Select row-run BG blob for global pose X -> ptr0 = address, switches $8000 to blob bank.
.proc select_bg_blob
    lda #($80 | BANK_META2)
    sta MMC5_PRG_8000
    lda wpn_bg_bank,x
    pha
    lda wpn_bg_ptr_lo,x
    sta ptr0
    lda wpn_bg_ptr_hi,x
    sta ptr0+1
    pla
    ora #$80
    sta MMC5_PRG_8000
    rts
.endproc

.proc setup_run_ptrs
    tax
    lda row_nt_lo,x
    clc
    adc wpn_tmp_c
    sta ptr2
    sta wpn_clean_p
    sta wpn_clean_ex
    lda row_nt_hi,x
    pha
    clc
    adc #>COMP_EXRAM
    sta ptr2+1
    pla
    pha
    clc
    adc #>CLEAN_NT
    sta wpn_clean_p+1
    pla
    clc
    adc #>CLEAN_EXRAM
    sta wpn_clean_ex+1

    lda wpn_tmp_c
    cmp row_sled_rem,x
    bcs @next_page
    lda row_sled_page,x
    sta ptr1+1
    ldy wpn_tmp_c
    lda row_sled_off,x
    clc
    adc times5_tbl,y
    sta ptr1
    lda row_sled_rem,x
    sec
    sbc wpn_tmp_c
    sta wpn_sled_rem
    rts
@next_page:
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
    tya
    eor #$FF
    sec
    adc #50
    sta wpn_sled_rem
    rts
.endproc

.proc weapon_unstamp_bg
    ldx wpn_pose_stamped
    cpx #$FF
    bne :+
    rts
:   jsr wpn_bg_mask_clear
    jsr select_bg_blob

@run_loop:
    ldy #$00
    lda (ptr0),y
    cmp #$FF
    beq @done_unstamp
    pha
    WPN_NEXT_PTR
    lda (ptr0),y
    sta wpn_tmp_c
    WPN_NEXT_PTR
    lda (ptr0),y
    sta wpn_run_cnt
    WPN_NEXT_PTR
    pla
    jsr wpn_bg_mask_mark_run
    jsr setup_run_ptrs

    ldx #$00
    ldy #$00
@cell_loop:
    lda (wpn_clean_p),y
    sta (ptr1,x)
    lda (wpn_clean_ex),y
    sta (ptr2),y
    dec wpn_sled_rem
    bne @us_same_pg
    lda #50
    sta wpn_sled_rem
    lda #$01
    sta ptr1
    inc ptr1+1
    jmp @us_nxt
@us_same_pg:
    lda ptr1
    clc
    adc #$05
    sta ptr1
@us_nxt:
    iny
    cpy wpn_run_cnt
    bne @cell_loop
    tya
    asl a
    clc
    adc ptr0
    sta ptr0
    bcc :+
    inc ptr0+1
:   jmp @run_loop

@done_unstamp:
    lda #$FF
    sta wpn_pose_stamped
    lda #($80 | BANK_META0)
    sta MMC5_PRG_8000
    rts
.endproc

.proc weapon_stamp_bg
    jsr weapon_get_disp_id
    sta wpn_id_stamped
    sta wpn_id_pending
    ldx wpn_pose_id
    stx wpn_pose_stamped
    stx wpn_pose_pending
    cpx #$FF
    bne :+
    rts
:   jsr wpn_bg_mask_clear
    jsr select_bg_blob

@run_loop:
    ldy #$00
    lda (ptr0),y
    cmp #$FF
    beq @done_stamp
    pha
    WPN_NEXT_PTR
    lda (ptr0),y
    sta wpn_tmp_c
    WPN_NEXT_PTR
    lda (ptr0),y
    sta wpn_run_cnt
    WPN_NEXT_PTR
    pla
    jsr wpn_bg_mask_mark_run
    jsr setup_run_ptrs

    ldx #$00
    ldy #$00
@cell_loop:
    lda (ptr0),y
    sta (ptr1,x)
    iny
    lda (ptr0),y
    sta (ptr2,x)
    iny
    inc ptr2
    dec wpn_sled_rem
    bne @st_same_pg
    lda #50
    sta wpn_sled_rem
    lda #$01
    sta ptr1
    inc ptr1+1
    jmp @st_nxt
@st_same_pg:
    lda ptr1
    clc
    adc #$05
    sta ptr1
@st_nxt:
    dec wpn_run_cnt
    bne @cell_loop
    tya
    clc
    adc ptr0
    sta ptr0
    bcc :+
    inc ptr0+1
:   jmp @run_loop

@done_stamp:
    lda #($80 | BANK_META0)
    sta MMC5_PRG_8000
    rts
.endproc

.segment "CODE"
.proc weapon_commit_opt_shot
    lda #0
    sta opt_flash_state
    sta opt_pending_fire
    sta zap_trig_new
    ldx wpn_id
    lda wpn_mag,x
    beq @no_ammo_left
    dec wpn_mag,x
    lda wpn_fire_rate_tbl,x
    sta wpn_fire_timer
    lda #5
    sta wpn_fire_anim_timer
    lda wpn_flash_len_tbl,x
    sta flash_timer
    lda wpn_fire_sfx_tbl,x
    jsr apu_play_sfx
    lda wpn_id
    jsr apu_play_gun_noise
    jsr combat_fire_player
@no_ammo_left:
    rts
.endproc

.segment "RODATA"
.global wpn_max_mag_tbl
; Per-weapon combat & animation tables: AR(0), Pistol(1), PlasmaR(2), PlasmaP(3), Needler(4), Sniper(5), Rocket(6)
wpn_max_mag_tbl:   .byte 60, 12, 50, 40, 20,  4,  2
wpn_is_auto_tbl:   .byte  1,  0,  1,  0,  1,  0,  0
wpn_burst_tbl:     .byte  2,  0,  1,  0,  2,  0,  0
wpn_fire_rate_tbl: .byte  3, 12,  4,  8,  4, 22, 32
wpn_flash_len_tbl: .byte  6,  5,  5,  5,  5,  6,  7
wpn_flash_pal_tbl: .byte  3,  3,  3,  3,  3,  3,  3
wpn_rel_ticks_tbl: .byte 40, 34, 45, 36, 38, 48, 52
wpn_fire_sfx_tbl:  .byte SFX_AR_FIRE, SFX_PISTOL_FIRE, SFX_PLASMA_FIRE, SFX_PP_FIRE, SFX_NEEDLER_FIRE, SFX_SNIPER_FIRE, SFX_ROCKET_FIRE
wpn_rel_sfx_tbl:   .byte SFX_AR_RELOAD, SFX_PISTOL_RELOAD, SFX_PLASMA_OVERHEAT, SFX_PP_OVERHEAT, SFX_NEEDLER_RELOAD, SFX_SNIPER_RELOAD, SFX_ROCKET_RELOAD

gx_center:  .byte 28, 53, 78, 103, 128, 153, 178, 203, 228
gx_div_lo:  .byte 0,  40, 65,  90, 115, 140, 165, 190, 215
gy_center:  .byte 28, 70, 112, 154, 196
gy_div_lo:  .byte 0,  49, 91, 133, 175

row_sled_page:
    .byte $60, $60, $61, $61, $62, $63, $63, $64, $65, $65, $66, $67, $67, $68
    .byte $68, $69, $6A, $6A, $6B, $6C, $6C, $6D, $6E, $6E, $6F, $70, $70, $71
row_sled_off:
    .byte $01, $A1, $47, $E7, $8D, $33, $D3, $79, $1F, $BF, $65, $0B, $AB, $51
    .byte $F1, $97, $3D, $DD, $83, $29, $C9, $6F, $15, $B5, $5B, $01, $A1, $47
row_sled_rem:
    .byte 50, 18, 36,  4, 22, 40,  8, 26, 44, 12, 30, 48, 16, 34
    .byte  2, 20, 38,  6, 24, 42, 10, 28, 46, 14, 32, 50, 18, 36
row_nt_lo:
    .byte $00, $20, $40, $60, $80, $A0, $C0, $E0, $00, $20, $40, $60, $80, $A0
    .byte $C0, $E0, $00, $20, $40, $60, $80, $A0, $C0, $E0, $00, $20, $40, $60
row_nt_hi:
    .byte $00, $00, $00, $00, $00, $00, $00, $00, $01, $01, $01, $01, $01, $01
    .byte $01, $01, $02, $02, $02, $02, $02, $02, $02, $02, $03, $03, $03, $03
times5_tbl:
    .byte 0, 5, 10, 15, 20, 25, 30, 35, 40, 45, 50, 55, 60, 65, 70, 75
    .byte 80, 85, 90, 95, 100, 105, 110, 115, 120, 125, 130, 135, 140, 145, 150, 155
; pp_charge_tick & weapon_draw_pp_fx moved to calib.s (BANK_CODE2) to keep PRG_FIXED lean!
.segment "GAMECODE"
