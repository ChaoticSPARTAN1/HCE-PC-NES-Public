; First-person weapon / melee / grenade-throw frame of one view, drawn before
; everything else (lowest OAM slots draw in front). The frame data is too big for
; the sprite bank, so this file is assembled twice with its tables: fp_single.s
; (BANK15, 224x160 view) and fp_split.s (BANK32, 224x96 views). Call with the
; frame bank mapped at $A000, after oam_begin, with ov_cam/ov_top/ov_bot set.
.include "../core/defs.inc"
.include "../core/engine.inc"
.include "game.inc"
.include "sprites.inc"

.importzp oam_ptr, oam_i, ov_cam, ov_top, ov_bot, ov_zoom, ax, ay, mpal, pk_lim
.import fp_pg, fp_r3, fp_r3y, gsin8, rad_on, oam_lim, flk_b
.importzp flip_count

.segment "BSS2"
fp_fa:  .res 1         ; this frame's flicker group sizes
fp_fb:  .res 1
fp_n:   .res 1

.if FP_SPLIT
.segment "BANK32"
TAB_W  = weapon_frame_table_split
TAB_M  = melee_frame_table_split
TAB_G  = grenade_frame_table_split
TAB_O  = objective_frame_table_split
PTAB_W = weapon_frame_pages_split
PTAB_M = melee_frame_pages_split
PTAB_G = grenade_frame_pages_split
PTAB_O = objective_frame_pages_split
RTAB_W = 0
RTAB_M = 0
RTAB_G = 0
RTAB_O = 0
FTAB_W = weapon_flick_split
FTAB_M = melee_flick_split
FTAB_G = grenade_flick_split
FTAB_O = objective_flick_split
.export fp_draw_d
fp_draw_d:
.else
.segment "BANK15"
TAB_W  = weapon_frame_table
TAB_M  = melee_frame_table
TAB_G  = grenade_frame_table
TAB_O  = objective_frame_table
PTAB_W = weapon_frame_pages
PTAB_M = melee_frame_pages
PTAB_G = grenade_frame_pages
PTAB_O = objective_frame_pages
RTAB_W = weapon_r3_top
RTAB_M = melee_r3_top
RTAB_G = grenade_r3_top
RTAB_O = objective_r3_top
FTAB_W = weapon_flick
FTAB_M = melee_flick
FTAB_G = grenade_flick
FTAB_O = objective_flick
.export fp_draw_s
fp_draw_s:
.endif
        lda #$FF
        sta fp_r3y
        lda ov_bot
        sta pk_lim
        ldx ov_cam
        lda a_flags,x
        bpl @no
        lda ov_zoom          ; scoped: no first-person gun (CE)
        bne @no
        cpx #2
        bcs @go
        lda rad_on,x         ; radial quick menu open: the ring replaces the gun
        beq @go
@no:    cpx #2
        bcs @hidden_done
        lda #0               ; no delayed flash after scope/radial/death hides a gun
        sta fp_fire_pending,x
@hidden_done:
        rts
@go:    jsr fp_select        ; ptr1 = metasprite, fp_pg, fp_r3
        ; bob: walking sways the gun
        ldx ov_cam
        lda a_flags,x
        and #AF_MOVING
        beq @still
        lda a_walk,x
        asl a
        asl a
        asl a
        tay
        lda gsin8,y
        cmp #$80
        ror a
        cmp #$80
        ror a
        cmp #$80
        ror a
        cmp #$80
        ror a                ; +-8
        jmp @bob
@still: lda #0
@bob:   sta tmp6
        clc
        adc #128
        sta ax
        lda #0
        sta ax+1
        lda tmp6
        bpl @by
        eor #$FF
        clc
        adc #1
@by:    lsr a
        eor #$FF
        sec
        sbc #1               ; -2 - abs(bob)/2: keep the final pixel above blanking
        clc
        adc ov_bot           ; downward bob clipped the entire bottom sprite row
        sta ay
        lda #0
        sta ay+1
        ; single view frames over 32 cells: R3 switches from the pickup page to
        ; the frame's second page above its lowest sprites (IRQ, see system.s)
        lda fp_r3
        cmp #$7F
        beq @nr3
        clc
        adc ay
        sta fp_r3y
        sec
        sbc #2
        sta pk_lim
@nr3:   lda #$FF
        sta mpal
        ldx ov_cam           ; a carried blue flag: its cloth in the blue palette
        lda a_carry,x
        cmp #2
        bne :+
        lda #$FE
        sta mpal
:       ; [solid][group A][group B]: solid and A here, B in the page tail where
        ; the odd-frame OAM rotation gives it priority (flicker, see oam_end)
        ldy #0
        lda (ptr1),y
        sec
        sbc fp_fa
        sec
        sbc fp_fb
        sta fp_n             ; solid entries
.if FP_SPLIT
        ; Each half has its own OAM allocation. Select one overflow group per
        ; displayed frame rather than placing P1's B group in P2's page tail.
        sta tmp4
        beq @sgroup
        ldy #1
        jsr emit_n
@sgroup:
        lda flip_count
        eor ov_cam
        and #1
        beq @sa
        lda fp_n
        clc
        adc fp_fa
        asl a
        asl a
        clc
        adc #1
        tay
        lda fp_fb
        jmp @semit
@sa:    lda fp_n
        asl a
        asl a
        clc
        adc #1
        tay
        lda fp_fa
@semit: sta tmp4
        beq @sr
        jsr emit_n
@sr:    rts
.else
        ora fp_fa
        beq @nb              ; (nothing before B)
        lda fp_n
        clc
        adc fp_fa
        sta tmp4
        ldy #1
        jsr emit_n
@nb:    lda fp_fb
        beq @r
        asl a
        asl a
        sta tmp7
        lda oam_lim          ; B region = [lim - 4B, lim)
        sec
        sbc tmp7
        bcc @r
        cmp oam_i
        bcc @r               ; page too full: no flicker group
        sta tmp6
        tay                  ; clear it first (clipped entries leave holes)
        lda #$FF
@cl:    sta (oam_ptr),y
        iny
        sta (oam_ptr),y
        iny
        iny
        iny
        cpy oam_lim
        bcc @cl
        lda oam_i
        pha
        lda tmp6
        sta oam_i
        lda fp_n             ; Y = 1 + 4 * (solid + A)
        clc
        adc fp_fa
        asl a
        asl a
        clc
        adc #1
        tay
        lda fp_fb
        sta tmp4
        jsr emit_n
        pla
        sta oam_i
        lda tmp6
        sta oam_lim
        lda flk_b
        clc
        adc fp_fb
        sta flk_b
@r:     rts
.endif

;First-person frame for camera actor X (this frame bank mapped): ptr1 = metasprite,
; fp_pg = absolute CHR page, fp_r3 = dy of its highest R3 sprite ($7F none).
; Melee and grenade throws (a_wpose bits 4-7 count down 6..1; bit 2 throw,
; bit 3 plasma grenade) use their own frames; firing alternates fire / fire2.
fp_select:
        lda #$7F
        sta fp_r3
        cpx #2
        bcs @pending_ok
        lda a_carry,x
        bne @discard_pending
        lda a_wpose,x
        cmp #$10
        bcc @pending_ok
@discard_pending:
        lda #0
        sta fp_fire_pending,x
@pending_ok:
        lda a_carry,x        ; carrying a flag (1 red, 2 blue) or the ball (3)
        beq @nc
        ldy #OBJ_FLAG
        cmp #3
        bne :+
        ldy #OBJ_SKULL
:       tya
        asl a                ; x OBJECTIVE_FRAMES (2)
        sta tmp0
        lda a_wpose,x        ; melee swing: the "fire" frame
        cmp #$10
        bcc :+
        and #$04
        bne :+
        inc tmp0
:       ldy #6
        bne @look
@nc:    lda a_wpose,x
        cmp #$10
        bcc @wpn
        lsr a
        lsr a
        lsr a
        lsr a
        tay
        lda pose_frm,y
        sta tmp1
        lda a_wpose,x
        and #$04
        bne @gren
        jsr fp_wid           ; melee: one frame per weapon
        sta tmp0
        ldy #2
        bne @look
@gren:  lda a_wpose,x
        and #$08
        beq :+
        lda #GRENADE_FRAMES
:       clc
        adc tmp1
        sta tmp0
        ldy #4
        bne @look
@wpn:   jsr fp_frame         ; 0 idle, 1 fire, 2 alt
        cmp #1
        bne @f
        cpx #2
        bcs :+
        lda #0
        sta fp_fire_pending,x ; consume only when choosing a firing picture
:
        lda a_flash,x        ; 3, 2, 1 after a shot: fire, fire2, fire
        and #1
        bne @f1
        lda #WFRAME_FIRE2
        bne @f
@f1:    lda #WFRAME_FIRE
@f:     sta tmp1
@wf:    jsr fp_wid
        asl a
        asl a
        ora tmp1
        sta tmp0
        ldy #0
@look:  sty tmp2             ; table slot: kind * 2
        lda fp_ftabs,y       ; flicker group sizes (A, B)
        sta ptr2
        lda fp_ftabs+1,y
        sta ptr2+1
        lda tmp0
        asl a
        tay
        lda (ptr2),y
        sta fp_fa
        iny
        lda (ptr2),y
        sta fp_fb
        ldy tmp2

        lda fp_ptabs,y
        sta ptr2
        lda fp_ptabs+1,y
        sta ptr2+1
        ldy tmp0
        lda (ptr2),y
        clc
        adc #SPRITE_CHR_BASE
        sta fp_pg
        ldy tmp2
        lda fp_rtabs,y
        sta ptr2
        lda fp_rtabs+1,y
        sta ptr2+1
        ora ptr2
        beq @nr
        ldy tmp0
        lda (ptr2),y
        sta fp_r3
        ldy tmp2
@nr:    lda fp_tabs,y
        sta ptr2
        lda fp_tabs+1,y
        sta ptr2+1
        lda tmp0
        asl a
        tay
        lda (ptr2),y
        sta ptr1
        iny
        lda (ptr2),y
        sta ptr1+1
        ora ptr1
        bne @r
        lda tmp2             ; a weapon without fire2: use fire
        bne @r
        lda #WFRAME_FIRE
        sta tmp1
        bne @wf
@r:     rts

fp_wid: lda a_w0,x
        cmp #10
        bcc :+
        lda #0
:       rts

; pose countdown 0..6 -> frame: wind-up, wind-up, throw, throw, follow-through
pose_frm: .byte 2, 2, 2, 1, 1, 0, 0
fp_tabs:  .word TAB_W, TAB_M, TAB_G, TAB_O
fp_ptabs: .word PTAB_W, PTAB_M, PTAB_G, PTAB_O
fp_rtabs: .word RTAB_W, RTAB_M, RTAB_G, RTAB_O
fp_ftabs: .word FTAB_W, FTAB_M, FTAB_G, FTAB_O

; Weapon frame for the camera actor X: 1 fire, 2 alt (reload/overheat/charge)
fp_frame:
        lda a_wpose,x        ; melee / grenade throw pose
        cmp #$10
        bcs @alt
        cpx #2
        bcs @timed
        lda fp_fire_pending,x
        beq @timed
        lda a_w0,x
        clc
        adc #1
        cmp fp_fire_pending,x
        bne @stale
        lda #1
        rts
@stale: lda #0
        sta fp_fire_pending,x ; a switched weapon cannot inherit another flash
@timed: lda a_flash,x
        beq @nf
        lda #1
        rts
@nf:    lda a_reload,x
        bne @alt
        lda a_wpose,x
        and #WPOSE_VENT
        bne @alt
        lda a_cool,x
        cmp #30
        bcs @alt             ; plasma rifle venting
        lda a_charge,x
        cmp #20
        bcs @chg
        lda #0
        rts
@chg:   lda a_w0,x
        cmp #W_PPISTOL
        bne @z
@alt:   lda #2
        rts
@z:     lda #0
        rts

EMIT_XMAX = 240
.include "emit.inc"
