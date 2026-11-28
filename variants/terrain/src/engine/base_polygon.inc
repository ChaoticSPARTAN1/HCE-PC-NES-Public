; Polygon scratch is160bytes, separate from the live walk and vertex cache.
; Input: three camera-space depth/lateral/vertical Q10 triples at48..65.
; FocalQ4 at144/145. Output count147; camera vertices at48..71 after near
; clipping, or signed24bit projected XY pairs there after project_polygon.
; Arrays48..95 and96..143 are bounded eight-vertex buffers for later screen
; clipping. Scratch0..29,148..159. Neither focal nor bytes160+ are modified.
; This clips edges, never individual vertex coordinates, preserving openings.
.export base_clip_near_polygon, base_project_polygon, base_clip_polygon
.export base_clip_screen_polygon, base_polygon_intersection

base_clip_polygon:
        jsr base_project_polygon
        bcs @bad
        jmp base_clip_screen_polygon
@bad:   rts

base_project_polygon:
        ldy #145
        lda (b_work),y
        cmp #20
        bcc @clip
        bne @bad
        dey
        lda (b_work),y
        bne @bad
@clip:  jsr base_clip_near_polygon
        bcs @bad
        ldy #150
        lda #48
        sta (b_work),y
        iny
        lda #0
        sta (b_work),y
@next:  ldy #151
        lda (b_work),y
        ldy #147
        cmp (b_work),y
        bcs @done
        ldy #150
        lda (b_work),y
        tay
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
        sta b_vertical
        iny
        lda (b_work),y
        sta b_vertical+1
        ldy #144
        lda (b_work),y
        sta b_focal
        iny
        lda (b_work),y
        sta b_focal+1
        jsr base_project_wide
        bcs @bad
        ldy #150
        lda (b_work),y
        tax
        ldy #24
@copy:  lda (b_work),y
        pha
        tya
        pha
        txa
        tay
        pla
        sta b_axis
        pla
        sta (b_work),y
        inx
        ldy b_axis
        iny
        cpy #30
        bne @copy
        ldy #150
        txa
        sta (b_work),y
        iny
        lda (b_work),y
        clc
        adc #1
        sta (b_work),y
        jmp @next
@done: clc
        rts
@bad:   sec
        rts

base_clip_near_polygon:
        ldy #148              ; output count
        lda #0
        sta (b_work),y
        ldy #149              ; previous input vertex
        lda #60
        sta (b_work),y
        iny                   ; current input vertex
        lda #48
        sta (b_work),y
@edge:  ldy #149
        lda (b_work),y
        jsr base_polygon_inside_near
        ldy #158
        lda #0
        adc #0
        sta (b_work),y
        ldy #150
        lda (b_work),y
        jsr base_polygon_inside_near
        ldy #159
        lda #0
        adc #0
        sta (b_work),y
        dey
        eor (b_work),y
        beq @current
        ; Existing exact edge clip requires outside endpoint first.
        ldy #158
        lda (b_work),y
        beq @previous_outside
        ldy #150
        lda (b_work),y
        ldy #149
        ldx #0
        jsr base_polygon_edge_input
        jmp @intersection
@previous_outside:
        ldy #149
        lda (b_work),y
        ldy #150
        ldx #0
        jsr base_polygon_edge_input
@intersection:
        jsr base_clip_edge
        bcs @bad
        lda #0
        jsr base_polygon_append
        bcs @bad
@current:
        ldy #159
        lda (b_work),y
        beq @advance
        ldy #150
        lda (b_work),y
        jsr base_polygon_append
        bcs @bad
@advance:
        ldy #150
        lda (b_work),y
        dey
        sta (b_work),y
        clc
        adc #6
        iny
        sta (b_work),y
        cmp #66
        bne @edge
        ; Commit B to A only after all original input vertices were consumed.
        ldy #148
        lda (b_work),y
        dey
        sta (b_work),y
        asl a
        sta b_axis
        asl a
        clc
        adc b_axis            ; byte length=count*6
        tax
        beq @done
        ldy #96
@commit:
        lda (b_work),y
        pha
        tya
        sec
        sbc #48
        tay
        pla
        sta (b_work),y
        tya
        clc
        adc #49
        tay
        dex
        bne @commit
@done: clc
        rts
@bad:   sec
        rts

; A=input vertex offset; C=inside. Input triples are always48/54/60.
base_polygon_inside_near:
        tay
        iny
        lda (b_work),y
        bmi @outside
        bne @inside
        dey
        lda (b_work),y
        cmp #128
        rts
@inside:
        sec
        rts
@outside:
        clc
        rts

; A=outside offset, Y=control byte containing inside offset. Copy two triples
; into0..11 without changing the input arrays or the persistent edge controls.
base_polygon_edge_input:
        pha
        lda (b_work),y
        ldy #157
        sta (b_work),y
        pla
        jsr base_polygon_copy_six
        ldy #157
        lda (b_work),y
        jmp base_polygon_copy_six

; A=source offset, X=destination offset; returns X advanced by6.
base_polygon_copy_six:
        sta b_axis
        lda #6
        sta b_sign
@byte:  ldy b_axis
        lda (b_work),y
        pha
        txa
        tay
        pla
        sta (b_work),y
        inc b_axis
        inx
        dec b_sign
        bne @byte
        rts

; Append source offset A to B, rejecting any impossible count before a write.
base_polygon_append:
        pha
        ldy #148
        lda (b_work),y
        cmp #8
        bcs @bad
        asl a
        sta b_axis
        asl a
        clc
        adc b_axis
        adc #96
        tax
        pla
        jsr base_polygon_copy_six
        ldy #148
        lda (b_work),y
        clc
        adc #1
        sta (b_work),y
        clc
        rts
@bad:   pla
        sec
        rts

; Clip projected signed24-bit XY against the actual viewport. Half-height146
; must be12(split) or20(solo); horizontal half-width is28chunks. Coordinates
; remain relative to the centre. The output count147 is0..8, in array A.
base_clip_screen_polygon:
        ldy #146
        lda (b_work),y
        cmp #12
        beq @valid
        cmp #20
        beq @valid
        sec
        rts
@valid: ldy #147
        lda (b_work),y
        cmp #9
        bcc :+
        sec
        rts
:
        ldy #152
        lda #0
        sta (b_work),y
@plane: ldy #147
        lda (b_work),y
        bne :+
        clc
        rts
:
        sec
        sbc #1
        asl a
        sta b_axis
        asl a
        clc
        adc b_axis
        adc #48
        ldy #149
        sta (b_work),y
        iny
        lda #48
        sta (b_work),y
        ldy #148
        lda #0
        sta (b_work),y
        jsr base_polygon_bound
@edge:  ldy #149
        lda (b_work),y
        jsr base_polygon_inside_screen
        ldy #158
        lda #0
        adc #0
        sta (b_work),y
        ldy #150
        lda (b_work),y
        jsr base_polygon_inside_screen
        ldy #159
        lda #0
        adc #0
        sta (b_work),y
        dey
        eor (b_work),y
        beq @current
        ldy #158
        lda (b_work),y
        beq @previous_outside
        ldy #150
        lda (b_work),y
        ldy #149
        ldx #0
        jsr base_polygon_edge_input
        jmp @intersection
@previous_outside:
        ldy #149
        lda (b_work),y
        ldy #150
        ldx #0
        jsr base_polygon_edge_input
@intersection:
        jsr base_polygon_intersection
        bcs @bad
        lda #0
        jsr base_polygon_append
        bcs @bad
@current:
        ldy #159
        lda (b_work),y
        beq @advance
        ldy #150
        lda (b_work),y
        jsr base_polygon_append
        bcs @bad
@advance:
        ldy #150
        lda (b_work),y
        dey
        sta (b_work),y
        clc
        adc #6
        iny
        sta (b_work),y
        sec
        sbc #48
        sta b_axis
        ldy #147
        lda (b_work),y
        asl a
        sta b_sign
        asl a
        clc
        adc b_sign
        cmp b_axis
        bne @edge
        jsr base_polygon_commit
        ldy #152
        lda (b_work),y
        clc
        adc #1
        sta (b_work),y
        cmp #4
        beq @done
        jmp @plane
@done: clc
        rts
@bad:   sec
        rts

base_polygon_commit:
        ldy #148
        lda (b_work),y
        dey
        sta (b_work),y
        asl a
        sta b_axis
        asl a
        clc
        adc b_axis
        tax
        beq @done
        ldy #96
@byte: lda (b_work),y
        pha
        tya
        sec
        sbc #48
        tay
        pla
        sta (b_work),y
        tya
        clc
        adc #49
        tay
        dex
        bne @byte
@done: rts

; Plane0/1=left/right;2/3=lower/upper vertical. Equality is inside.
base_polygon_bound:
        ldy #152
        lda (b_work),y
        cmp #2
        bcs @vertical
        lda #0
        ldy #153
        sta (b_work),y
        lda #$C0
        iny
        sta (b_work),y
        lda #1
        iny
        sta (b_work),y
        jmp @sign
@vertical:
        lda #3
        ldy #153
        sta (b_work),y
        ldy #146
        lda (b_work),y
        .repeat 4
        asl a
        .endrepeat
        ldy #154
        sta (b_work),y
        ldy #146
        lda (b_work),y
        .repeat 4
        lsr a
        .endrepeat
        ldy #155
        sta (b_work),y
@sign: lda #0
        ldy #156
        sta (b_work),y
        ldy #152
        lda (b_work),y
        and #1
        bne @done
        sec
        .repeat 3,I
        lda #0
        ldy #154+I
        sbc (b_work),y
        sta (b_work),y
        .endrepeat
@done: rts

base_polygon_inside_screen:
        ldy #153
        clc
        adc (b_work),y
        tax
        ldy #154
        jsr base_polygon_difference
        lda b_product
        ora b_product+1
        ora b_product+2
        beq @equal
        ; difference computes bound-point; sign1 means point>bound.
        ldy #152
        lda (b_work),y
        and #1
        eor b_sign
        cmp #1
        rts
@equal: sec
        rts

; X/Y=signed24 offsets. Result abs(B-A) in product0..2; sign1 iff B<A.
; Unsigned24 magnitudes retain the full signed endpoint span.
base_polygon_difference:
        stx b_screen_x
        sty b_screen_x+1
        txa
        clc
        adc #2
        tay
        lda (b_work),y
        eor #$80
        sta b_sign
        lda b_screen_x+1
        clc
        adc #2
        tay
        lda (b_work),y
        eor #$80
        cmp b_sign
        bcc @negative
        bne @positive
        ldx #1
@compare:
        txa
        clc
        adc b_screen_x
        tay
        lda (b_work),y
        sta b_sign
        txa
        clc
        adc b_screen_x+1
        tay
        lda (b_work),y
        cmp b_sign
        bcc @negative
        bne @positive
        dex
        bpl @compare
@positive:
        lda #0
        sta b_sign
        jmp @subtract
@negative:
        lda #1
        sta b_sign
        lda b_screen_x
        pha
        lda b_screen_x+1
        sta b_screen_x
        pla
        sta b_screen_x+1
@subtract:
        ldx #0
        lda #3
        sta b_bank
        sec
@byte: ldy b_screen_x
        lda (b_work),y
        sta b_shift
        ldy b_screen_x+1
        lda (b_work),y
        sbc b_shift
        sta b_product,x
        inc b_screen_x
        inc b_screen_x+1
        inx
        dec b_bank
        bne @byte
        rts

; Crossing projected edge A0..5/B6..11, axis153 (0/3), bound154..156.
; Uses exact unsigned24*24 ->48 and48/24, then rounds toward A. Intersections
; remain within one Q4 unit of the rational edge, even at close/zoomed limits.
; Output replaces A; globals144..159 and B survive.
base_polygon_intersection:
        ldy #153
        lda (b_work),y
        tax
        ldy #154
        jsr base_polygon_difference
        ldy #12
        jsr base_polygon_save_difference
        ldy #153
        lda (b_work),y
        tax
        clc
        adc #6
        tay
        jsr base_polygon_difference
        lda b_product
        ora b_product+1
        ora b_product+2
        bne :+
        sec
        rts
:
        ldy #15
        jsr base_polygon_save_difference
        ldy #153
        lda (b_work),y
        eor #3
        tax
        clc
        adc #6
        tay
        jsr base_polygon_difference
        ldy #18
        jsr base_polygon_save_difference
        lda b_sign
        ldy #21
        sta (b_work),y
        ldy #14
        lda (b_work),y
        ldy #17
        ora (b_work),y
        ldy #20
        ora (b_work),y
        bne @wide
        ; Most ordinary viewport crossings fit the existing16-bit operands.
        ; Keep the exact48/24 path for near/zoomed edges with larger spans.
        ldy #12
        lda (b_work),y
        sta b_a
        iny
        lda (b_work),y
        sta b_a+1
        ldy #18
        lda (b_work),y
        sta b_b
        iny
        lda (b_work),y
        sta b_b+1
        jsr base_mul16
        ldy #15
        lda (b_work),y
        sta b_b
        iny
        lda (b_work),y
        sta b_b+1
        jsr base_div32
        ldy #22
        jsr base_polygon_save_difference
        jmp @quotient_start
@wide:
        jsr base_polygon_muldiv
@quotient_start:
        ; Quotient fits24 bits because the crossing ratio lies in[0,1].
        ldy #22
        ldx #0
@quotient:
        lda (b_work),y
        sta b_product,x
        iny
        inx
        cpx #3
        bne @quotient
        ldy #153
        lda (b_work),y
        eor #3
        tax
        ldy #21
        lda (b_work),y
        bne @negative
        clc
        .repeat 3,I
        txa
        tay
        lda (b_work),y
        adc b_product+I
        sta (b_work),y
        inx
        .endrepeat
        jmp @bound
@negative:
        sec
        .repeat 3,I
        txa
        tay
        lda (b_work),y
        sbc b_product+I
        sta (b_work),y
        inx
        .endrepeat
@bound: ldy #153
        lda (b_work),y
        tax
        .repeat 3,I
        ldy #154+I
        lda (b_work),y
        pha
        txa
        tay
        pla
        sta (b_work),y
        inx
        .endrepeat
        clc
        rts
@bad:   sec
        rts

base_polygon_save_difference:
        ldx #0
@byte: lda b_product,x
        sta (b_work),y
        iny
        inx
        cpx #3
        bne @byte
        rts

; Scratch product22..27, shifted28..33,multiplier34..36,remainder37..39.
base_polygon_muldiv:
        ldx #0
@init: txa
        clc
        adc #18
        tay
        lda (b_work),y
        pha
        txa
        clc
        adc #28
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
        adc #34
        tay
        pla
        sta (b_work),y
        inx
        cpx #3
        bne @init
        lda #0
        ldy #22
@zero: sta (b_work),y
        iny
        cpy #28
        bne @zero
        ldy #31
@upper:sta (b_work),y
        iny
        cpy #34
        bne @upper
        ldy #37
@rem:  sta (b_work),y
        iny
        cpy #40
        bne @rem
        ldx #24
@multiply:
        ldy #36
        lda (b_work),y
        lsr a
        sta (b_work),y
        dey
        lda (b_work),y
        ror a
        sta (b_work),y
        dey
        lda (b_work),y
        ror a
        sta (b_work),y
        bcc @shift
        clc
        .repeat 6,I
        ldy #22+I
        lda (b_work),y
        ldy #28+I
        adc (b_work),y
        ldy #22+I
        sta (b_work),y
        .endrepeat
@shift:clc
        .repeat 6,I
        ldy #28+I
        lda (b_work),y
        rol a
        sta (b_work),y
        .endrepeat
        dex
        beq @divide_start
        jmp @multiply
@divide_start:
        ldx #48
@divide:
        clc
        .repeat 6,I
        ldy #22+I
        lda (b_work),y
        rol a
        sta (b_work),y
        .endrepeat
        .repeat 3,I
        ldy #37+I
        lda (b_work),y
        rol a
        sta (b_work),y
        .endrepeat
        bcs @subtract
        .repeat 3,I
        ldy #39-I
        lda (b_work),y
        ldy #17-I
        cmp (b_work),y
        bcc @next
        bne @subtract
        .endrepeat
@subtract:
        sec
        .repeat 3,I
        ldy #37+I
        lda (b_work),y
        ldy #15+I
        sbc (b_work),y
        ldy #37+I
        sta (b_work),y
        .endrepeat
        ldy #22
        lda (b_work),y
        ora #1
        sta (b_work),y
@next: dex
        beq @done
        jmp @divide
@done: rts
