; Live world pose for one source base. Inputs:Work3camera yaw,10baseID0blue/1red,
; 11camera fractional byte(top2bits),12/14camera XY unsignedClassic-gridQ8.8.
; Outputs4/6camera-space depth/lateral,52/54sourcebasegridXY,56direction0..31,
; 57distance tier0/1,58frameindex. Scratch18..41,224..247. Inputs survive.
; C set requests fallback for invalid world coordinates/ID or distance<8source
; units. This is exterior LOD selection, not implemented interior geometry.
.import atan2
.importzp r_dx, r_dy
.export base_lod_world_pose
base_lod_world_pose:
        ldy #10
        lda (b_work),y
        cmp #2
        jcs @bad
        asl a
        asl a
        tax
        ldy #13
        lda (b_work),y
        cmp #64
        jcs @bad
        ldy #15
        lda (b_work),y
        cmp #64
        jcs @bad
        ldy #52
        .repeat 4
        lda base_lod_centres,x
        sta (b_work),y
        inx
        iny
        .endrepeat
        ; Preserve exact signed world deltas outside the transform's24B block.
        ldx #0
@delta:
        txa
        clc
        adc #52
        tay
        lda (b_work),y
        sta b_a
        iny
        lda (b_work),y
        sta b_a+1
        txa
        clc
        adc #12
        tay
        lda (b_work),y
        sta b_b
        iny
        lda (b_work),y
        sta b_b+1
        sec
        lda b_a
        sbc b_b
        sta b_a
        lda b_a+1
        sbc b_b+1
        sta b_a+1
        txa
        clc
        adc #240
        tay
        lda b_a
        sta (b_work),y
        iny
        lda b_a+1
        sta (b_work),y
        lda b_a
        sta b_b
        lda b_a+1
        sta b_b+1
        txa
        pha
        jsr base_smul16
        pla
        tax
        cpx #0
        bne @add_square
        ldy #18
        .repeat 4,I
        lda b_product+I
        sta (b_work),y
        iny
        .endrepeat
        ldx #2
        jmp @delta
@add_square:
        ldy #18
        clc
        .repeat 4,I
        lda b_product+I
        adc (b_work),y
        sta b_product+I
        iny
        .endrepeat
        ; Exact squared radius, with no lossy distance approximation.
        sec
        .repeat 4,I
        lda b_product+I
        sbc #((BASE_LOD_MIN_DISTANCE*BASE_LOD_MIN_DISTANCE)>>(8*I))&255
        .endrepeat
        jcc @bad
        sec
        .repeat 4,I
        lda b_product+I
        sbc #((BASE_LOD_SWITCH_DISTANCE*BASE_LOD_SWITCH_DISTANCE)>>(8*I))&255
        .endrepeat
        lda #0
        adc #0
        ldy #57
        sta (b_work),y
        ; Source camera azimuth flips gridY. atan2 vector is(-dx,dy).
        ldy #240
        sec
        lda #0
        sbc (b_work),y
        sta r_dx
        iny
        lda #0
        sbc (b_work),y
        sta r_dx+1
        iny
        lda (b_work),y
        sta r_dy
        iny
        lda (b_work),y
        sta r_dy+1
@normalize:
        lda r_dx+1
        beq @dy
        cmp #$FF
        bne @shift
        lda r_dx
        beq @shift
@dy:    lda r_dy+1
        beq @angle
        cmp #$FF
        bne @shift
        lda r_dy
        bne @angle
@shift: lda r_dx+1
        cmp #$80
        ror r_dx+1
        ror r_dx
        lda r_dy+1
        cmp #$80
        ror r_dy+1
        ror r_dy
        jmp @normalize
@angle: jsr atan2
        clc
        adc #4
        lsr a
        lsr a
        lsr a
        ldy #56
        sta (b_work),y
        ldy #57
        lda (b_work),y
        .repeat 5
        asl a
        .endrepeat
        ldy #56
        ora (b_work),y
        sta b_a
        ldy #10
        lda (b_work),y
        .repeat 6
        asl a
        .endrepeat
        ora b_a
        ldy #58
        sta (b_work),y
        ; Scratch224 contains a normal base_transform input without aliasing
        ; the live stage/config fields atWork0..17.
        ldx #0
@point: txa
        clc
        adc #52
        tay
        lda (b_work),y
        pha
        txa
        clc
        adc #224
        tay
        pla
        sta (b_work),y
        txa
        clc
        adc #12
        tay
        lda (b_work),y
        pha
        txa
        clc
        adc #230
        tay
        pla
        sta (b_work),y
        inx
        cpx #4
        bne @point
        lda #0
        ldy #228
        sta (b_work),y
        iny
        sta (b_work),y
        ldy #234
        sta (b_work),y
        iny
        sta (b_work),y
        ldy #3
        lda (b_work),y
        sta b_a
        lda #0
        sta b_a+1
        asl b_a
        rol b_a+1
        asl b_a
        rol b_a+1
        ldy #11
        lda (b_work),y
        .repeat 6
        lsr a
        .endrepeat
        ora b_a
        ldy #18
        sta (b_work),y
        iny
        lda b_a+1
        sta (b_work),y
        jsr base_lod_pose_cos_index
        lda b_work
        clc
        adc #236
        sta b_screen_x
        lda b_work+1
        adc #0
        sta b_screen_x+1
        jsr base_lod_read_cos
        jcs @bad
        jsr base_lod_pose_cos_index
        lda b_a+1
        sec
        sbc #1
        and #3
        sta b_a+1
        lda b_work
        clc
        adc #238
        sta b_screen_x
        lda b_work+1
        adc #0
        sta b_screen_x+1
        jsr base_lod_read_cos
        jcs @bad
        lda b_work
        clc
        adc #224
        sta b_work
        bcc :+
        inc b_work+1
:       jsr base_transform
        php
        lda b_work
        sec
        sbc #224
        sta b_work
        lda b_work+1
        sbc #0
        sta b_work+1
        plp
        bcs @bad
        ldy #4
        lda b_depth
        sta (b_work),y
        iny
        lda b_depth+1
        sta (b_work),y
        iny
        lda b_lateral
        sta (b_work),y
        iny
        lda b_lateral+1
        sta (b_work),y
        clc
        rts
@bad:   sec
        rts
base_lod_pose_cos_index:
        ldy #18
        lda (b_work),y
        sta b_a
        iny
        lda (b_work),y
        sta b_a+1
        rts
base_lod_read_cos:
        asl b_a
        rol b_a+1
        clc
        lda b_a
        adc #<BASE_LOD_COS_OFFSET
        sta b_a
        lda b_a+1
        adc #>BASE_LOD_COS_OFFSET
        sta b_a+1
        jsr base_seek
        ldx #2
        jmp base_copy_record
base_lod_centres:
        .word BASE_LOD_0_X,BASE_LOD_0_Y,BASE_LOD_1_X,BASE_LOD_1_Y
