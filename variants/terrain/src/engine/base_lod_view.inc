; Isolated-game integration. Both staging buffers must be FREE before entry.
; Exterior views include conservative wall occlusion and permanent team flags.
; Close-range fallback and gameplay performance still need qualification.
.importzp cam_x,cam_y,cam_ang,cam_frac,cam_zoom,v_stage_hi,v_half,v_row0,v_view,mode
.import attr_dirty
.export base_lod_view,base_lod_patch_attrs,base_lod_view_done
.export base_lod_time_world,base_lod_time_project,base_lod_time_load,base_lod_time_blit,base_lod_time_marker
base_lod_view:
        jsr base_lod_game_workspace
        lda #$A8
        sta b_ptr
        lda v_stage_hi
        eor #4
        clc
        adc #3
        sta b_ptr+1
        lda #$FF
        ldy #5
@clear_markers:
        sta (b_ptr),y
        dey
        bpl @clear_markers
        ldy #0
        lda v_stage_hi
        sta (b_work),y
        iny
        lda v_half
        sta (b_work),y
        iny
        lda v_row0
        sta (b_work),y
        iny
        lda cam_ang
        sta (b_work),y
        ldy #11
        lda cam_frac
        sta (b_work),y
        iny
        lda cam_x
        sta (b_work),y
        iny
        lda cam_x+1
        sta (b_work),y
        iny
        lda cam_y
        sta (b_work),y
        iny
        lda cam_y+1
        sta (b_work),y
        iny
        lda #0
        sta (b_work),y
        iny
        lda v_stage_hi
        eor #4
        sta (b_work),y
        sta b_screen_x+1
        lda #$50
        sta b_screen_x
        inc b_screen_x+1       ; mask starts otherstage+$150
        lda v_view
        bne @keep_upper
        ldy #0
        lda #0
@clear_mask:
        sta (b_screen_x),y
        iny
        cpy #168
        bne @clear_mask
@keep_upper:
        lda v_row0
        cmp #12
        bne @mask
        lda #$A4
        sta b_screen_x
@mask:  ldy #60
        lda b_screen_x
        sta (b_work),y
        iny
        lda b_screen_x+1
        sta (b_work),y
        iny
        lda v_view
        sta (b_work),y
        iny
        lda #1
        sta (b_work),y
        lda #<640
        sta b_focal
        lda #>640
        sta b_focal+1
        ldx cam_zoom
        beq @focal
@zoom:  asl b_focal
        rol b_focal+1
        dex
        bne @zoom
@focal: ldy #8
        lda b_focal
        sta (b_work),y
        iny
        lda b_focal+1
        sta (b_work),y
        iny
        lda #0
        sta (b_work),y
base_lod_time_world:
        jsr base_lod_world_pose
        bcs base_lod_next
base_lod_time_project:
        jsr base_lod_project
        bcs base_lod_next
        ldy #64
@x:     lda (b_work),y
        cmp #48
        bcc @some_x
        iny
        cpy #120
        bne @x
        beq base_lod_next
@some_x:
        ldy #120
@y:     lda (b_work),y
        cmp #24
        bcc @some_y
        iny
        cpy #160
        bne @y
        beq base_lod_next
@some_y:
base_lod_time_load:
        jsr base_lod_load_frame
        bcs base_lod_next
base_lod_time_blit:
        jsr base_lod_occlusion
        jsr base_lod_blit
base_lod_time_marker:
        jsr base_lod_marker
base_lod_next:  ldy #10
        lda (b_work),y
        clc
        adc #1
        sta (b_work),y
        cmp #2
        bne base_lod_time_world
base_lod_view_done:
        rts

; Cache two roof flag anchors at otherstage+936, before the frame cache is
; reused. X follows the nearest sample to the source view plane centre. Roof Y
; is the first visible source geometry row, so the emblem stays above the roof.
; No marker when the source centre is clipped away or the roof is above view.
base_lod_marker:
        lda #$FF
        ldy #160
        sta (b_work),y          ; nearest centre error
        ldx #0
@x:     txa
        clc
        adc #64
        tay
        lda (b_work),y
        cmp #48
        bcs @nx
        sec
        sbc #24
        bcs :+
        eor #$FF
        clc
        adc #1
:       ldy #160
        cmp (b_work),y
        bcs @nx
        sta (b_work),y
        iny
        txa
        sta (b_work),y          ; selected destination column
@nx:    inx
        cpx #56
        bne @x
        ldy #160
        lda (b_work),y
        cmp #3
        bcc :+
        rts
:       lda #0
        sta b_ptr
        ldy #17
        lda (b_work),y
        sta b_ptr+1
        ldx #0
@row:   ldy #0
@scan:  lda (b_ptr),y
        cmp #$55
        bne @roof
        iny
        cpy #12
        bne @scan
        clc
        lda b_ptr
        adc #12
        sta b_ptr
        bcc :+
        inc b_ptr+1
:       inx
        cpx #24
        bne @row
        rts
@roof:  stx b_a
        ldy #120
        lda (b_work),y
        cmp #24
        bcs @find_y
        cmp b_a
        bcc @find_y
        beq @find_y
        ldx #0                 ; clipped roof: pin its marker to the view top
        beq @anchor
@find_y:
        ldx #0
@y:     txa
        clc
        adc #120
        tay
        lda (b_work),y
        cmp #24
        bcs @ny
        cmp b_a
        bcs @anchor
@ny:    inx
        ldy #1
        txa
        lsr a
        cmp (b_work),y
        bcc @y
@no_marker:
        rts
@anchor:
        stx b_a+1
        ldy #161
        lda (b_work),y
        tay
        lda (b_lateral),y
        sta b_b
        ldy #1
        lda (b_work),y
        sec
        sbc b_a+1
        bcs :+
        lda b_a+1
        ldy #1
        sec
        sbc (b_work),y
        clc
        adc #1
:       cmp b_b
        bcc @no_marker
        beq @no_marker
        ldx b_a+1
        txa
        asl a
        asl a
        clc
        adc #2
        sta b_a
        lda v_half
        cmp #20
        beq @solo
        lda v_view
        beq @upper
        lda #128
        bne @top
@upper: lda #16
        bne @top
@solo:  lda #32
@top:   clc
        adc b_a
        sta b_a
        lda v_half
        cmp #20
        beq @min_solo
        lda v_view
        beq @min_upper
        lda #144
        bne @minimum
@min_upper:
        lda #32
        bne @minimum
@min_solo:
        lda #48
@minimum:
        cmp b_a
        bcc :+
        sta b_a
:
        ldy #10
        lda (b_work),y
        sta b_b
        asl a
        clc
        adc b_b
        clc
        adc #$A8
        sta b_ptr
        lda v_stage_hi
        eor #4
        clc
        adc #3
        sta b_ptr+1
        ldy #161
        lda (b_work),y
        asl a
        asl a
        clc
        adc #18
        ldy #0
        sta (b_ptr),y
        iny
        lda b_a
        sta (b_ptr),y
        iny
        lda b_b
        eor #1
        ora #2                 ; blue=3, red=2
        sta (b_ptr),y
        rts

        .include "base_lod_occlusion.inc"

base_lod_game_workspace:
        lda #0
        sta b_work
        lda v_stage_hi
        eor #4
        clc
        adc #2
        sta b_work+1
        rts

; After the normal attribute builder, set only hueB for marked quadrants.
; Sky/ground bit0 and untouched canyon quadrants retain their original palettes.
base_lod_patch_attrs:
        jsr base_lod_game_workspace
        lda #0
        sta b_ptr
        lda v_stage_hi
        sta b_ptr+1
        lda #$50
        sta b_screen_x
        lda v_stage_hi
        eor #4
        clc
        adc #1
        sta b_screen_x+1
        ldy #18
        lda #0
        sta (b_work),y          ; source mask row
        ldy #23
        sta (b_work),y          ; changed flag
@row:   ldy #18
        lda (b_work),y
        ldx mode
        cpx #2
        bne @solo
        cmp #6
        bcc @upper
        clc
        adc #2
        bne @qy
@upper: clc
        adc #1
        bne @qy
@solo:  clc
        adc #2
@qy:    pha
        and #1
        asl a
        ldy #22
        sta (b_work),y          ; vertical bit-pair offset0/2
        pla
        lsr a
        asl a
        asl a
        asl a
        ldy #19
        sta (b_work),y          ; attribute row address
        ldy #20
        lda #1
        sta (b_work),y          ; screen quadrantX1..14
@column:
        ldy #0
        lda (b_screen_x),y
        beq @advance
        ldy #20
        lda (b_work),y
        and #1
        ldy #22
        clc
        adc (b_work),y
        tax
        lda base_lod_attr_bit,x
        sta b_a
        ldy #20
        lda (b_work),y
        lsr a
        ldy #19
        clc
        adc (b_work),y
        tay
        lda (b_ptr),y
        ora b_a
        sta (b_ptr),y
        ldy #23
        lda #1
        sta (b_work),y
@advance:
        inc b_screen_x
        bne :+
        inc b_screen_x+1
:       ldy #20
        lda (b_work),y
        clc
        adc #1
        sta (b_work),y
        cmp #15
        bne @column
        ldy #18
        lda (b_work),y
        clc
        adc #1
        sta (b_work),y
        ldx mode
        cpx #2
        beq @split_rows
        cmp #10
        jne @row
        beq @done
@split_rows:
        cmp #12
        jne @row
@done:  ldy #23
        lda (b_work),y
        beq :+
        lda v_stage_hi
        and #4
        lsr a
        lsr a
        tax
        lda #1
        sta attr_dirty,x
:       rts
base_lod_attr_bit: .byte 2,8,32,128
