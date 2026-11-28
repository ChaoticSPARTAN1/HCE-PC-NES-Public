; Triangle scan converter for the existing 2x2-chunk combo tiles. No PPU writes.
; b_work is a caller-owned 144-byte block, disjoint from the destination stage.
; 0..11: three absolute screen XY pairs, signed Q4; 12: stage high byte;
; 13: half-height (20 solo, 12 split); 14: stage row0 (0 or 12); 15: colour0..3.
; 44/45: optional 280-byte coverage pointer;46:1 for front-to-back coverage,
; 0 for normal painter writes. Scratch16..43,47..50 and span arrays64..143.
; Coverage is56bits/row (7bytes), LSB first, and must be cleared for a new view.
; Any winding is accepted. Pixel centres are at (16*x+8,16*y+8); top/left edges
; are inclusive, bottom/right exclusive. Offscreen spans are clamped, never
; wrapped into a neighbouring view, HUD, attribute data or composer cache.
; Caller must wait for destination and scratch buffers to be free. Clobbers C0-DF.
.export base_triangle
br_x = $D0
br_rem = $D2
br_y = $D6
br_end = $D7
br_step = $D8
br_steprem = $DA
br_dy = $DC
br_dx = $DE

base_triangle:
        lda #56
        sta b_bank
        ldy #0
        jsr base_triangle_bounds
        bne :+
        rts
:       ldy #43
        sta (b_work),y
        dey
        lda br_step
        sta (b_work),y
        ldy #13
        lda (b_work),y
        asl a
        sta b_bank
        ldy #2
        jsr base_triangle_bounds
        bne :+
        rts
:       ldy #20
        sta (b_work),y
        sta br_end
        dey
        lda br_step
        sta (b_work),y
        ldy #46
        lda (b_work),y
        cmp #1
        bne @uncovered
        jsr base_covered_bounds
        bcc @uncovered
        rts
@uncovered:
        ldy #20
        lda (b_work),y
        sta br_end
        dey
        lda (b_work),y
        tax
@clear:
        txa
        clc
        adc #64
        tay
        lda #56
        sta (b_work),y
        tya
        clc
        adc #40
        tay
        lda #0
        sta (b_work),y
        inx
        cpx br_end
        bne @clear
        ldy #16
        lda #0
        sta (b_work),y
@edge:
        jsr base_triangle_edge
        ldy #16
        lda (b_work),y
        clc
        adc #4
        sta (b_work),y
        cmp #12
        bne @edge
        ldy #19
        lda (b_work),y
        sta br_y
@row:
        lda br_y
        clc
        adc #64
        tay
        lda (b_work),y
        ldy #40
        sta (b_work),y
        lda br_y
        clc
        adc #104
        tay
        lda (b_work),y
        ldy #41
        sta (b_work),y
        jsr base_triangle_span
        inc br_y
        ldy #20
        lda (b_work),y
        cmp br_y
        bne @row
        rts

; Conservative bounding interval with the same half-open centre convention.
; Y=0 for X,2 for Y; b_bank=clamp limit. Return first in br_step, end in A,
; Z set for an empty interval. Discard subpixel faces before any division.
base_triangle_bounds:
        lda (b_work),y
        sta br_x
        sta br_rem
        iny
        lda (b_work),y
        sta br_x+1
        sta br_rem+1
        tya
        clc
        adc #3
        sta br_y
        lda #2
        sta br_end
@vertex:
        ldy br_y
        lda (b_work),y
        sta br_dx
        iny
        lda (b_work),y
        sta br_dx+1
        eor #$80
        sta b_sign
        lda br_x+1
        eor #$80
        cmp b_sign
        bcc @maximum
        bne @minimum
        lda br_x
        cmp br_dx
        bcc @maximum
@minimum:
        lda br_dx
        sta br_x
        lda br_dx+1
        sta br_x+1
@maximum:
        lda br_rem+1
        eor #$80
        cmp b_sign
        bcc @set_max
        bne @next
        lda br_rem
        cmp br_dx
        bcs @next
@set_max:
        lda br_dx
        sta br_rem
        lda br_dx+1
        sta br_rem+1
@next:  lda br_y
        clc
        adc #4
        sta br_y
        dec br_end
        bne @vertex
        lda br_x
        sta b_a
        lda br_x+1
        sta b_a+1
        jsr base_triangle_bound
        sta br_step
        lda br_rem
        sta b_a
        lda br_rem+1
        sta b_a+1
        jsr base_triangle_bound
        cmp br_step
        rts

base_triangle_edge:
        ldy #16
        lda (b_work),y
        ldy #17
        sta (b_work),y          ; top vertex byte index (provisional)
        clc
        adc #4
        cmp #12
        bcc :+
        lda #0
:       ldy #18
        sta (b_work),y          ; bottom vertex byte index
        clc
        adc #3
        tay
        lda (b_work),y
        eor #$80
        sta b_a
        ldy #17
        lda (b_work),y
        clc
        adc #3
        tay
        lda (b_work),y
        eor #$80
        cmp b_a
        bcc @ordered
        bne @swap
        dey
        lda (b_work),y
        sta b_a
        ldy #18
        lda (b_work),y
        clc
        adc #2
        tay
        lda b_a
        cmp (b_work),y
        bcc @ordered
@swap:  ldy #17
        lda (b_work),y
        tax
        iny
        lda (b_work),y
        dey
        sta (b_work),y
        txa
        iny
        sta (b_work),y
@ordered:
        ldy #17
        lda (b_work),y
        tax
        ldy #22
        ; Copy top X/Y into22..25. Indexed input and output share one pointer.
@top:   txa
        pha
        tya
        pha
        txa
        tay
        lda (b_work),y
        tax
        pla
        tay
        txa
        sta (b_work),y
        pla
        tax
        inx
        iny
        cpy #26
        bne @top
        ldy #24
        lda (b_work),y
        sta b_a
        iny
        lda (b_work),y
        sta b_a+1
        jsr base_triangle_row
        sta br_y
        ldy #18
        lda (b_work),y
        clc
        adc #2
        tay
        lda (b_work),y
        sta b_a
        iny
        lda (b_work),y
        sta b_a+1
        ; dy is unsigned and may span the entire signed-word domain.
        ldy #24
        lda b_a
        sec
        sbc (b_work),y
        sta br_dy
        iny
        lda b_a+1
        sbc (b_work),y
        sta br_dy+1
        jsr base_triangle_row
        sta br_end
        cmp br_y
        bne :+
        rts                    ; horizontal or entirely offscreen
:
        ; dx = bottomX-topX. Compare signed high, then unsigned low.
        ldy #18
        lda (b_work),y
        tay
        lda (b_work),y
        sta b_a
        iny
        lda (b_work),y
        sta b_a+1
        eor #$80
        sta b_sign
        ldy #23
        lda (b_work),y
        eor #$80
        cmp b_sign
        bcc @positive
        bne @negative
        dey
        lda (b_work),y
        cmp b_a
        bcc @positive
        beq @positive
@negative:
        ldy #22
        lda (b_work),y
        sec
        sbc b_a
        sta br_dx
        iny
        lda (b_work),y
        sbc b_a+1
        sta br_dx+1
        lda #1
        bne @sign
@positive:
        ldy #22
        lda b_a
        sec
        sbc (b_work),y
        sta br_dx
        iny
        lda b_a+1
        sbc (b_work),y
        sta br_dx+1
        lda #0
@sign:  ldy #21
        sta (b_work),y
        ; Initial intersection at the first included row centre.
        lda br_y
        sta b_b
        lda #0
        sta b_b+1
        .repeat 4
        asl b_b
        rol b_b+1
        .endrepeat
        lda b_b
        clc
        adc #8
        ldy #24
        sec                    ; 16*row+8 >= topY for every included row
        sbc (b_work),y
        sta b_b
        iny
        lda b_b+1
        sbc (b_work),y
        sta b_b+1
        jsr base_triangle_ratio
        lda b_a
        sta br_rem
        lda b_a+1
        sta br_rem+1
        ldy #21
        lda (b_work),y
        bne @initial_negative
        ldy #22
        lda (b_work),y
        clc
        adc b_product
        sta br_x
        iny
        lda (b_work),y
        adc b_product+1
        sta br_x+1
        jmp @step
@initial_negative:
        ldy #22
        lda (b_work),y
        sec
        sbc b_product
        sta br_x
        iny
        lda (b_work),y
        sbc b_product+1
        sta br_x+1
@step:
        lda #16
        sta b_b
        lda #0
        sta b_b+1
        jsr base_triangle_ratio
        lda b_product
        sta br_step
        lda b_product+1
        sta br_step+1
        lda b_a
        sta br_steprem
        lda b_a+1
        sta br_steprem+1
@scan:
        ; ceil((intersectionQ4-8)/16), then clamp to the56-column view.
        lda br_x+1
        bmi @left
        bne @x_word
        lda br_x
        cmp #8
        bcc @left
@x_word:
        lda br_x
        sta b_a
        lda br_x+1
        sta b_a+1
        ldx #4
@x_shift:
        lsr b_a+1
        ror b_a
        dex
        bne @x_shift
        lda br_x
        and #15
        cmp #9
        bcs @x_up
        cmp #8
        bne @clamp_x
        ldy #21
        lda (b_work),y
        bne @clamp_x
        lda br_rem
        ora br_rem+1
        beq @clamp_x
@x_up:  inc b_a
        bne @clamp_x
        inc b_a+1
@clamp_x:
        lda b_a+1
        bne @right
        lda b_a
        cmp #56
        bcc @span_x
@right: lda #56
        bne @span_x
@left:  lda #0
@span_x:
        sta b_a
        lda br_y
        clc
        adc #64
        tay
        lda b_a
        cmp (b_work),y
        bcs :+
        sta (b_work),y
:       tya
        clc
        adc #40
        tay
        lda b_a
        cmp (b_work),y
        bcc :+
        sta (b_work),y
:       inc br_y
        lda br_y
        cmp br_end
        bne :+
        rts
:       ; Update the rational intersection without another multiply/divide.
        lda br_rem
        clc
        adc br_steprem
        sta br_rem
        lda br_rem+1
        adc br_steprem+1
        sta br_rem+1
        bcs @remainder_wrap
        cmp br_dy+1
        bcc @no_wrap
        bne @remainder_wrap
        lda br_rem
        cmp br_dy
        bcc @no_wrap
@remainder_wrap:
        lda br_rem
        sec
        sbc br_dy
        sta br_rem
        lda br_rem+1
        sbc br_dy+1
        sta br_rem+1
        lda #1
        bne @carry
@no_wrap:
        lda #0
@carry: sta b_a
        ldy #21
        lda (b_work),y
        bne @negative_step
        lda br_x
        clc
        adc br_step
        sta br_x
        lda br_x+1
        adc br_step+1
        sta br_x+1
        lda br_x
        clc
        adc b_a
        sta br_x
        bcc @next
        inc br_x+1
        jmp @next
@negative_step:
        lda br_x
        sec
        sbc br_step
        sta br_x
        lda br_x+1
        sbc br_step+1
        sta br_x+1
        lda br_x
        sec
        sbc b_a
        sta br_x
        bcs @next
        dec br_x+1
@next:  jmp @scan

; Signed Q4 Y in b_a -> first row whose centre is at/after Y, clamped to view.
base_triangle_row:
        ldy #13
        lda (b_work),y
        asl a
        sta b_bank
base_triangle_bound:
        lda b_a+1
        bmi @zero
        lda b_a
        and #15
        cmp #9
        php
        ldx #4
@shift: lsr b_a+1
        ror b_a
        dex
        bne @shift
        plp
        bcc :+
        inc b_a
        bne :+
        inc b_a+1
:       lda b_bank
        ldx b_a+1
        bne @done
        cmp b_a
        bcc @done
        lda b_a
@done:  rts
@zero:  lda #0
        rts

; br_dx * b_b / br_dy -> quotient b_product, remainder b_a.
base_triangle_ratio:
        lda br_dx
        sta b_a
        lda br_dx+1
        sta b_a+1
        jsr base_mul16
        lda br_dy
        sta b_b
        lda br_dy+1
        sta b_b+1
        jmp base_div32

; One clipped span, start/end in workspace40/41. Pair writes preserve the other
; chunk row in each combo tile; partial endpoint writes preserve its neighbour.
base_triangle_span:
        ldy #41
        lda (b_work),y
        dey
        sec
        sbc (b_work),y
        beq @none
        bcs @draw
@none:  rts
@draw:  sta b_bank
        lda br_y
        and #1
        tax
        lda base_span_mask_even,x
        sta b_b
        lda base_span_mask_odd,x
        sta b_b+1
        lda base_span_mask_pair,x
        sta b_shift
        txa
        asl a
        asl a
        ldy #15
        ora (b_work),y
        tax
        lda base_span_colour,x
        sta b_a
        asl a
        asl a
        sta b_shift+1
        lda base_span_pair,x
        sta b_a+1
        lda br_y
        lsr a
        sta b_ptr
        ldy #13
        lda br_y
        cmp (b_work),y
        bcc @top
        lda (b_work),y
        lsr a
        clc
        adc (b_work),y
        sec
        sbc #1
        sec
        sbc b_ptr
        sta b_ptr
@top:   ldy #14
        lda (b_work),y
        clc
        adc b_ptr
        sta b_ptr
        ldy #40
        lda (b_work),y
        and #1
        sta b_sign
        lda (b_work),y
        lsr a
        clc
        adc #2
        pha
        lsr a
        lsr a
        lsr a
        ldy #12
        clc
        adc (b_work),y
        sta b_ptr+1
        pla
        and #7
        .repeat 5
        asl a
        .endrepeat
        ora b_ptr
        sta b_ptr
        ldy #0
        ldy #46
        lda (b_work),y
        cmp #1
        bne :+
        jmp base_covered_span
:       ldy #0
        lda b_sign
        beq @pairs
        lda (b_ptr),y
        and b_b+1
        ora b_shift+1
        sta (b_ptr),y
        dec b_bank
        beq @empty
        jsr base_span_next
@pairs: lda b_bank
        lsr a
        tax
        lda #0
        rol a
        sta b_sign
        cpx #0
        beq @tail
@pair:  lda (b_ptr),y
        and b_shift
        ora b_a+1
        sta (b_ptr),y
        jsr base_span_next
        dex
        bne @pair
@tail:  lda b_sign
        beq @empty
        lda (b_ptr),y
        and b_b
        ora b_a
        sta (b_ptr),y
@empty: rts

base_span_next:
        lda b_ptr
        clc
        adc #32
        sta b_ptr
        bcc :+
        inc b_ptr+1
:       rts
base_span_mask_even: .byte $FC,$CF
base_span_mask_odd:  .byte $F3,$3F
base_span_mask_pair: .byte $F0,$0F
base_span_colour: .byte 0,1,2,3,0,16,32,48
base_span_pair:   .byte 0,5,10,15,0,80,160,240

; br_y -> row pointer in br_x. Keeps the destination pointer and span colours.
base_coverage_pointer:
        lda #0
        sta br_x+1
        lda br_y
        .repeat 3
        asl a
        rol br_x+1
        .endrepeat
        sec
        sbc br_y
        sta br_x
        lda br_x+1
        sbc #0
        sta br_x+1
        ldy #44
        lda br_x
        clc
        adc (b_work),y
        sta br_x
        iny
        lda br_x+1
        adc (b_work),y
        sta br_x+1
        rts

; Test the entire conservative bounding rectangle. Fully covered -> C set.
; A partially uncovered rectangle proceeds to exact triangle scan conversion.
base_covered_bounds:
        ldy #42
        lda (b_work),y
        and #7
        tax
        lda base_cover_first,x
        ldy #47
        sta (b_work),y
        ldy #42
        lda (b_work),y
        lsr a
        lsr a
        lsr a
        ldy #49
        sta (b_work),y
        ldy #43
        lda (b_work),y
        sec
        sbc #1
        pha
        and #7
        tax
        lda base_cover_last,x
        ldy #48
        sta (b_work),y
        pla
        lsr a
        lsr a
        lsr a
        ldy #50
        sta (b_work),y
        ldy #19
        lda (b_work),y
        sta br_y
        iny
        lda (b_work),y
        sta br_end
        jsr base_coverage_pointer
@row:   ldy #49
        lda (b_work),y
        sta b_b
        iny
        lda (b_work),y
        sta b_b+1
        ldy #47
        lda (b_work),y
        sta b_a
@byte:  lda b_b
        cmp b_b+1
        bne :+
        ldy #48
        lda (b_work),y
        and b_a
        sta b_a
:       ldy b_b
        lda (br_x),y
        and b_a
        cmp b_a
        bne @open
        lda b_b
        cmp b_b+1
        beq @next_row
        inc b_b
        lda #$FF
        sta b_a
        jmp @byte
@next_row:
        inc br_y
        lda br_y
        cmp br_end
        beq @closed
        lda br_x
        clc
        adc #7
        sta br_x
        bcc @row
        inc br_x+1
        jmp @row
@closed:
        sec
        rts
@open:  clc
        rts

; Only first coverage writes a pixel. Near-to-far partition traversal makes this
; equivalent to ordinary far-to-near painter output while avoiding hidden work.
; Span colours/masks and destination pointer have already been prepared.
base_covered_span:
        jsr base_coverage_pointer
        ldy #40
        lda (b_work),y
        pha
        and #7
        tax
        lda base_cover_bit,x
        sta br_rem
        pla
        lsr a
        lsr a
        lsr a
        sta br_rem+1
@pixel:
        ldy br_rem+1
        lda (br_x),y
        and br_rem
        bne @skip
        lda (br_x),y
        ora br_rem
        sta (br_x),y
        ldy #0
        lda b_sign
        bne @odd
        lda (b_ptr),y
        and b_b
        ora b_a
        jmp @put
@odd:   lda (b_ptr),y
        and b_b+1
        ora b_shift+1
@put:   sta (b_ptr),y
@skip:  lda b_sign
        eor #1
        sta b_sign
        bne :+
        jsr base_span_next
:       asl br_rem
        bne :+
        lda #1
        sta br_rem
        inc br_rem+1
:       dec b_bank
        bne @pixel
        rts

base_cover_bit:   .byte 1,2,4,8,16,32,64,128
base_cover_first: .byte $FF,$FE,$FC,$F8,$F0,$E0,$C0,$80
base_cover_last:  .byte $01,$03,$07,$0F,$1F,$3F,$7F,$FF
