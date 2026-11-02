; BANK02 native actor integration. The renderer's ang_hi retains its exact
; source camera-eye snapshot until this view's OAM has been built. This never
; substitutes the simulation actor's newer position or floor for that camera.
.export terrain_actor_visible,terrain_actor_anchor,terrain_actor_anchor_done
.export terrain_corpse_visible,terrain_corpse_anchor

terrain_corpse_visible:
        lda r_depth
        pha
        lda cam_x
        sta TL_START_X
        lda cam_x+1
        sta TL_START_X+1
        lda cam_y
        sta TL_START_Y
        lda cam_y+1
        sta TL_START_Y+1
        lda ang_hi
        sta TL_START_Z
        ldx ci
        lda corpse_owner,x
        and #$18
        asl a
        asl a
        asl a
        ora #$20
        sta TL_END_X
        lda corpse_owner,x
        and #$60
        asl a
        ora #$20
        sta TL_END_Y
        lda it_x+ITEM_DROP0,x
        sta TL_END_X+1
        lda it_y+ITEM_DROP0,x
        sta TL_END_Y+1
        lda corpse_floor,x
        cmp #255
        beq @height
        clc
        adc #1
@height:
        sta TL_END_Z
        jsr terrain_los_points
        pla
        sta r_depth
        lda #0
        sta r_depth+1
        rts

terrain_actor_visible:
        lda map_id
        cmp #TERRAIN_MAP_ID
        beq @native
        clc
        rts
@native:
        lda r_depth
        pha
        lda cam_x
        sta TL_START_X
        lda cam_x+1
        sta TL_START_X+1
        lda cam_y
        sta TL_START_Y
        lda cam_y+1
        sta TL_START_Y+1
        lda ang_hi
        sta TL_START_Z
        ldx ci
        lda a_xl,x
        sta TL_END_X
        lda a_xh,x
        sta TL_END_X+1
        lda a_yl,x
        sta TL_END_Y
        lda a_yh,x
        sta TL_END_Y+1
        lda a_floor,x
        ldy a_flags,x
        bpl @corpse
        jsr terrain_sight_eye
        jmp @height
@corpse:
        cmp #255
        beq @height
        clc
        adc #1
        cmp #255
        bcc @height
        lda #254
@height:
        sta TL_END_Z
        jsr terrain_los_points
        pla
        sta r_depth
        lda #0
        sta r_depth+1
        rts

; Menu-only temporary bytes are idle throughout OAM construction. These are
; no longer sight inputs once collect has finished, and do not touch UI state.
TA_SLOT=$C0
TA_DEPTH=$C1
TA_NEG=$C2
TA_FLOOR=$C3
terrain_corpse_anchor:
        stx TA_SLOT
        ldy ent_i,x
        lda corpse_floor,y
        sta TA_FLOOR
        jmp terrain_anchor_common
terrain_actor_anchor:
        stx TA_SLOT
        ldy ent_i,x
        lda a_floor,y
        sta TA_FLOOR
terrain_anchor_common:
        lda ent_h,x
        sta TA_DEPTH
        ; Preserve the existing sprite-size tiers. ent_h stores native depth
        ; for actors, so reconstruct their old perspective half-height here.
        ldy map_scale_k
        jsr mul8
        lda m_hi
        bne :+
        lda #1
:       jsr hh_of_depth
        ldy ov_zoom
        beq @hh
@zoom:  asl a
        bcs @cap
        dey
        bne @zoom
        beq @hh
@cap:   lda #255
@hh:    sta e_hh
        ldx TA_SLOT
        ldy ent_i,x
        lda #0
        sta TA_NEG
        lda ang_hi
        sec
        sbc TA_FLOOR
        bcs @magnitude
        inc TA_NEG
        eor #255
        clc
        adc #1
@magnitude:
        ; Native geometry uses 4-pixel rows, 20 source-height projection
        ; units per quarter-field depth, and two depth units per r_depth.
        ; Thus feet are horizon + floor((eyeZ-floorZ)*160 / depth16).
        ldy #160
        jsr mul8
        lda m_lo
        sta ptr0
        lda m_hi
        sta ptr0+1
        lda #0
        sta tmp2
        ldx #16
@divide:
        asl ptr0
        rol ptr0+1
        rol tmp2
        bcs @subtract
        lda tmp2
        cmp TA_DEPTH
        bcc @next
@subtract:
        sec
        lda tmp2
        sbc TA_DEPTH
        sta tmp2
        inc ptr0
@next:  dex
        bne @divide
        lda TA_NEG
        beq @scale
        lda tmp2              ; floor a negative quotient, rather than truncate
        beq @scale
        inc ptr0
        bne @scale
        inc ptr0+1
@scale:
        ldx ov_zoom
        beq @scaled
@magnify:
        lda ptr0+1
        and #$E0              ; clamp far-offscreen anchors before 16-bit overflow
        bne @cap_anchor
        asl ptr0
        rol ptr0+1
        dex
        bne @magnify
        beq @scaled
@cap_anchor:
        lda #255
        sta ptr0
        lda #$3F
        sta ptr0+1
@scaled:
        lda TA_NEG
        beq @anchor
@negate:
        lda ptr0
        eor #255
        clc
        adc #1
        sta ptr0
        lda ptr0+1
        eor #255
        adc #0
        sta ptr0+1
@anchor:
        clc
        lda ptr0
        adc ov_hor
        sta ay
        lda ptr0+1
        adc #0
        sta ay+1
terrain_actor_anchor_done:
        ldx TA_SLOT
        rts
