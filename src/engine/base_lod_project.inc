; Native perspective lookup generation for the16x8-source-unit view plane.
; Inputwork4/6=depth/lateral signedQ8.8 Classicgrid,8=focalQ4chunks(<=5120),
; halfheight1=12/20. Gridcell2.2 => plane width1862Q8.8,height931.
; OutputXmap64..119/Ymap120..159; invalid/offscreen samplesFF. Scratch18..41.
; C set means invalid inputs or plane width exceeds16-bit projection bounds.
; This is a bounded exterior-LOD projector, not an interior/occlusion fallback.
; Format3 reads this frame's span/vertical centre into scratch44..47. Format2
; retains the original16x8plane and emits exactly the legacy projection code.
.export base_lod_project
.macpack longbranch
base_lod_project:
        lda #$FF
        ldy #64
@clear: sta (b_work),y
        iny
        cpy #160
        bne @clear
        ldy #1
        lda (b_work),y
        cmp #12
        beq @depth
        cmp #20
        beq @depth
        sec
        rts
@depth: ldy #5
        lda (b_work),y
        bmi @bad
        bne @focal
        dey
        lda (b_work),y
        cmp #128
        bcc @bad
@focal: ldy #9
        lda (b_work),y
        cmp #20
        bcc @width
        bne @bad
        dey
        lda (b_work),y
        bne @bad
@width:
.if BASE_LOD_PLANE_OFFSET > 0
        jsr base_lod_projection_plane
        bcs @bad
        ldy #44
        lda (b_work),y
        sta b_a
        iny
        lda (b_work),y
        sta b_a+1
.else
        lda #<1862
        sta b_a
        lda #>1862
        sta b_a+1
.endif
        ldy #8
        lda (b_work),y
        sta b_b
        iny
        lda (b_work),y
        sta b_b+1
        jsr base_mul16
        ldy #4
        lda (b_work),y
        sta b_b
        iny
        lda (b_work),y
        sta b_b+1
        jsr base_div32
        lda b_product+2
        ora b_product+3
        bne @bad
        ldy #18
        lda b_product
        sta (b_work),y
        iny
        lda b_product+1
        sta (b_work),y
        lda b_product
        ora b_product+1
        bne @centre
        clc
        rts
@bad:   sec
        rts
@centre:
        ldy #4
        lda (b_work),y
        sta b_depth
        iny
        lda (b_work),y
        sta b_depth+1
        iny
        lda (b_work),y
        sta b_lateral
        iny
        lda (b_work),y
        sta b_lateral+1
        iny
        lda (b_work),y
        sta b_focal
        iny
        lda (b_work),y
        sta b_focal+1
.if BASE_LOD_PLANE_OFFSET > 0
        ldy #46
        lda (b_work),y
        sta b_vertical
        iny
        lda (b_work),y
        sta b_vertical+1
.else
        lda #0
        sta b_vertical
        sta b_vertical+1
.endif
        jsr base_project_wide
        bcc :+
        sec
        rts
:       ldy #19
        lda (b_work),y
        lsr a
        sta b_a+1
        dey
        lda (b_work),y
        ror a
        sta b_a
        ; leftX =448+projected centre-width/2, retaining signed24 bits.
        ldy #24
        lda (b_work),y
        clc
        adc #$C0
        sta b_product
        iny
        lda (b_work),y
        adc #1
        sta b_product+1
        iny
        lda (b_work),y
        adc #0
        sta b_product+2
        ldy #20
        sec
        lda b_product
        sbc b_a
        sta (b_work),y
        iny
        lda b_product+1
        sbc b_a+1
        sta (b_work),y
        iny
        lda b_product+2
        sbc #0
        sta (b_work),y
        ldy #30
        lda #56
        sta (b_work),y
        iny
        lda #64
        sta (b_work),y
        iny
        lda #48
        sta (b_work),y
        jsr base_lod_axis_map
        ; Height is exactly floor(width/2) for1862:931 world-plane ratio.
        ldy #19
        lda (b_work),y
        lsr a
        sta (b_work),y
        dey
        lda (b_work),y
        ror a
        sta (b_work),y
        ldy #18
        lda (b_work),y
        iny
        ora (b_work),y
        bne :+
        clc
        rts
:       lda (b_work),y
        lsr a
        sta b_a+1
        dey
        lda (b_work),y
        ror a
        sta b_a
        ldy #1
        lda (b_work),y
        sta b_product
        lda #0
        sta b_product+1
        .repeat 4
        asl b_product
        rol b_product+1
        .endrepeat
.if BASE_LOD_PLANE_OFFSET > 0
        lda #0
        sta b_product+2
        ldy #27             ; positive source height projects upward on screen
        sec
        lda b_product
        sbc (b_work),y
        sta b_product
        iny
        lda b_product+1
        sbc (b_work),y
        sta b_product+1
        iny
        lda b_product+2
        sbc (b_work),y
        sta b_product+2
.endif
        ldy #20
        sec
        lda b_product
        sbc b_a
        sta (b_work),y
        iny
        lda b_product+1
        sbc b_a+1
        sta (b_work),y
.if BASE_LOD_PLANE_OFFSET > 0
        lda b_product+2
.else
        lda #0
.endif
        sbc #0
        iny
        sta (b_work),y
        ldy #1
        lda (b_work),y
        asl a
        ldy #30
        sta (b_work),y
        iny
        lda #120
        sta (b_work),y
        iny
        lda #24
        sta (b_work),y
        jsr base_lod_axis_map
        clc
        rts

; width18/19,left signed24 at20..22, count30,outoffset31,textureextent32.
; Quotient33/34, remainder35/36, stepQ37/38, stepR39/40, destination index41.
base_lod_axis_map:
        lda #0
        ldy #41
        sta (b_work),y
        ldy #22
        lda (b_work),y
        bmi @numerator
        beq :+
        rts                    ; positive origin beyond any viewport sample
:       ldy #20
        lda (b_work),y
        sta b_a
        iny
        lda (b_work),y
        sta b_a+1
        ldy #30
        lda (b_work),y
        sta b_b
        lda #0
        sta b_b+1
        .repeat 4
        asl b_b
        rol b_b+1
        .endrepeat
        lda b_a+1
        cmp b_b+1
        bcc @first
        jne @empty
        lda b_a
        cmp b_b
        jcs @empty
@first: lda b_a+1
        bne @positive
        lda b_a
        cmp #9
        bcc @numerator
@positive:
        ; ceil((left-8)/16)=(left+7)>>4 for a positive origin.
        clc
        lda b_a
        adc #7
        sta b_a
        bcc :+
        inc b_a+1
:       .repeat 4
        lsr b_a+1
        ror b_a
        .endrepeat
        ldy #41
        lda b_a
        sta (b_work),y
@numerator:
        ldy #41
        lda (b_work),y
        sta b_product
        lda #0
        sta b_product+1
        .repeat 4
        asl b_product
        rol b_product+1
        .endrepeat
        clc
        lda b_product
        adc #8
        sta b_product
        bcc :+
        inc b_product+1
:       ldy #20
        sec
        lda b_product
        sbc (b_work),y
        sta b_product
        iny
        lda b_product+1
        sbc (b_work),y
        sta b_product+1
        iny
        lda #0
        sbc (b_work),y
        sta b_product+2
        lda #0
        sta b_product+3
        ; Numerator24 * textureextent(48/24), using multiply by3 then4/3 shifts.
        .repeat 4,I
        lda b_product+I
        sta b_shift+I
        .endrepeat
        asl b_product
        rol b_product+1
        rol b_product+2
        rol b_product+3
        clc
        .repeat 4,I
        lda b_product+I
        adc b_shift+I
        sta b_product+I
        .endrepeat
        ldy #32
        lda (b_work),y
        cmp #48
        beq @four_shifts
        ldx #3
        bne @scale
@four_shifts:
        ldx #4
@scale: asl b_product
        rol b_product+1
        rol b_product+2
        rol b_product+3
        dex
        bne @scale
        jsr base_lod_map_divisor
        jsr base_div32
        lda b_product+1
        ora b_product+2
        ora b_product+3
        jne @empty
        ldy #32
        lda b_product
        cmp (b_work),y
        jcs @empty
        ldy #33
        lda b_product
        sta (b_work),y
        iny
        lda #0
        sta (b_work),y
        iny
        lda b_a
        sta (b_work),y
        iny
        lda b_a+1
        sta (b_work),y
        ; Increment numerator16*extent, divided once for rational stepping.
        ldy #32
        lda (b_work),y
        sta b_product
        lda #0
        sta b_product+1
        sta b_product+2
        sta b_product+3
        .repeat 4
        asl b_product
        rol b_product+1
        .endrepeat
        jsr base_lod_map_divisor
        jsr base_div32
        ldy #37
        lda b_product
        sta (b_work),y
        iny
        lda b_product+1
        sta (b_work),y
        iny
        lda b_a
        sta (b_work),y
        iny
        lda b_a+1
        sta (b_work),y
@sample:
        ldy #34
        lda (b_work),y
        jne @empty
        dey
        lda (b_work),y
        ldy #32
        cmp (b_work),y
        jcs @empty
        pha
        ldy #41
        lda (b_work),y
        ldy #30
        cmp (b_work),y
        jcs @past
        ldy #31
        clc
        adc (b_work),y
        tay
        pla
        sta (b_work),y
        ldy #41
        lda (b_work),y
        clc
        adc #1
        sta (b_work),y
        ldy #30
        cmp (b_work),y
        jcs @empty
        ; quotient += stepQ; remainder += stepR, preserving17th carry bit.
        ldy #33
        lda (b_work),y
        ldy #37
        clc
        adc (b_work),y
        ldy #33
        sta (b_work),y
        iny
        lda (b_work),y
        ldy #38
        adc (b_work),y
        ldy #34
        sta (b_work),y
        ldy #35
        lda (b_work),y
        ldy #39
        clc
        adc (b_work),y
        ldy #35
        sta (b_work),y
        iny
        lda (b_work),y
        ldy #40
        adc (b_work),y
        ldy #36
        sta (b_work),y
        bcs @subtract
        ldy #19
        cmp (b_work),y
        jcc @sample
        bne @subtract
        ldy #35
        lda (b_work),y
        ldy #18
        cmp (b_work),y
        jcc @sample
@subtract:
        ldy #35
        lda (b_work),y
        ldy #18
        sec
        sbc (b_work),y
        ldy #35
        sta (b_work),y
        iny
        lda (b_work),y
        ldy #19
        sbc (b_work),y
        ldy #36
        sta (b_work),y
        ldy #33
        lda (b_work),y
        clc
        adc #1
        sta (b_work),y
        iny
        lda (b_work),y
        adc #0
        sta (b_work),y
        jmp @sample
@past:  pla
@empty: rts
base_lod_map_divisor:
        ldy #18
        lda (b_work),y
        sta b_b
        iny
        lda (b_work),y
        sta b_b+1
        rts

.if BASE_LOD_PLANE_OFFSET > 0
; Read one aligned four-byte plane record through the existing fixed reader.
; No new persistent storage or resident reader code; the kernel is restored.
base_lod_projection_plane:
        ldy #58
        lda (b_work),y
        cmp #BASE_LOD_FRAME_COUNT
        bcc :+
        sec
        rts
:       sta b_a
        lda #0
        sta b_a+1
        .repeat 2
        asl b_a
        rol b_a+1
        .endrepeat
        clc
        lda b_a
        adc #<BASE_LOD_PLANE_OFFSET
        sta b_a
        lda b_a+1
        adc #>BASE_LOD_PLANE_OFFSET
        sta b_a+1
        jsr base_seek
        lda b_work
        clc
        adc #44
        sta b_screen_x
        lda b_work+1
        adc #0
        sta b_screen_x+1
        ldx #4
        jmp base_copy_record
.endif
