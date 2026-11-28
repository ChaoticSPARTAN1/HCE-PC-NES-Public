; Bounded directional-view colour drawing primitive. Game projection, frame
; selection, depth/occlusion and attribute selection are separate integration.
; b_work points to256bytes at other stage+512; frame336byte cache at other stage.
; Input0=destination stage high(60/64),1=half(12/20),2=row0(0/12),16/17=frameptr.
; Xmap64..119 contains source column0..47; Ymap120..159 contains row0..23.
; Other map values are transparent. Source codes:1transparent,0black,2/3shades.
; Optional63=1 marks opaque16pxquadrants via maskptr60/61, in otherstage336..503.
; Scratch40..51 and decoded row176..223. Inputs and cached frame are unchanged.
; C set rejects invalid buffer/layout before any drawing. Clobbers C0..DF.
.export base_lod_blit
.macro LOD_SAMPLE advance
        ldy b_product
.ifdef BASE_LOD_GAME
        lda (b_lateral),y
        cmp b_vertical
        bcs advance
.endif
        lda (b_shift),y
        cmp #48
        bcs advance
        tay
        lda (b_screen_y),y
.endmacro
base_lod_blit:
        ldy #0
        lda (b_work),y
        cmp #$60
        beq @stage
        cmp #$64
        beq @stage
        sec
        rts
@stage: eor #4
        sta b_bank
        lda b_work
        beq :+
        sec
        rts
:       lda b_bank
        clc
        adc #2
        cmp b_work+1
        beq :+
        sec
        rts
:       ldy #16
        lda (b_work),y
        beq :+
        sec
        rts
:       iny
        lda (b_work),y
        cmp b_bank
        beq :+
        sec
        rts
:       ldy #1
        lda (b_work),y
        cmp #20
        beq @solo
        cmp #12
        beq @split
        sec
        rts
@solo:  iny
        lda (b_work),y
        beq @valid
        sec
        rts
@split: iny
        lda (b_work),y
        beq @valid
        cmp #12
        beq @valid
        sec
        rts
@valid: ldy #63
        lda (b_work),y
        cmp #1
        bne @initialize
        ldy #2
        lda (b_work),y
        cmp #12
        beq @lower_mask
        lda #$50
        bne @mask_low
@lower_mask:
        lda #$A4
@mask_low:
        ldy #60
        cmp (b_work),y
        beq :+
        sec
        rts
:       sta b_depth
        lda b_bank
        clc
        adc #1
        iny
        cmp (b_work),y
        beq :+
        sec
        rts
:       sta b_depth+1
@initialize:
        lda #64
        sta b_shift
        lda b_work+1
        sta b_shift+1          ; X lookup pointer; no page crossing
        ldy #63
        lda (b_work),y
        cmp #1
        beq :+
        lda #0
        beq :++
:       lda #1
:
        sta b_product+3
        lda #0
        ldy #40
        sta (b_work),y
        lda #$FF
        iny
        sta (b_work),y          ; no decoded source row yet
        lda #56
        ldy #47
        sta (b_work),y          ; first mapped destination column
        lda #0
        iny
        sta (b_work),y          ; exclusive last mapped column
        ldx #0
@bounds:
        txa
        clc
        adc #64
        tay
        lda (b_work),y
        cmp #48
        bcs @next_bound
        ldy #47
        lda (b_work),y
        cmp #56
        bne @last_bound
        txa
        sta (b_work),y
@last_bound:
        txa
        clc
        adc #1
        ldy #48
        sta (b_work),y
@next_bound:
        inx
        cpx #56
        bne @bounds
        ldy #48
        lda (b_work),y
        bne :+
        clc
        rts
:       ldy #47
        lda (b_work),y
        lsr a
        clc
        adc #2
        pha
        .repeat 5
        asl a
        .endrepeat
        ldy #49
        sta (b_work),y
        pla
        .repeat 3
        lsr a
        .endrepeat
        iny
        sta (b_work),y
        lda b_work
        clc
        adc #176
        sta b_screen_y
        lda b_work+1
        adc #0
        sta b_screen_y+1
@row:   ldy #40
        lda (b_work),y
        clc
        adc #120
        tay
        lda (b_work),y
        cmp #24
        bcc :+
        jmp @next_row
:       ldy #41
        cmp (b_work),y
        beq @destination
        sta (b_work),y
        jsr base_lod_decode_row
@destination:
        ldy #46
        lda (b_work),y
        bne :+
        jmp @next_row
:
.ifdef BASE_LOD_GAME
        ldy #40
        lda (b_work),y
        ldy #1
        sec
        sbc (b_work),y
        bcs :+
        eor #$FF
        clc
        adc #1
        bne :++
:       clc
        adc #1
:       sta b_vertical         ; chunk distance from horizon, 1..half
.endif
        ldy #40
        lda (b_work),y
        lsr a
        lsr a
        asl a
        sta b_a
        .repeat 3
        asl a
        .endrepeat
        sec
        sbc b_a
        ldy #51
        sta (b_work),y
        sta b_b                ; current mask row base
        ldy #40
        lda (b_work),y
        and #1
        .repeat 4
        asl a
        .endrepeat
        ldy #45
        sta (b_work),y
        ldy #40
        lda (b_work),y
        lsr a
        sta b_ptr
        lda (b_work),y
        ldy #1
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
@top:   ldy #2
        lda (b_work),y
        clc
        adc b_ptr
        ldy #49
        adc (b_work),y
        sta b_ptr
        ldy #0
        lda (b_work),y
        ldy #50
        clc
        adc (b_work),y
        sta b_ptr+1
        ldy #47
        lda (b_work),y
        and #$FE              ; pairs start on the tile's left chunk
        sta b_product          ; current destination column
        lsr a
        lsr a
        clc
        adc b_b
        sta b_sign             ; current attribute mask column
        ldy #48
        lda (b_work),y
        sta b_product+1        ; exclusive final column
        ldy #45
        lda (b_work),y
        sta b_axis
@pair:  lda #1                 ; transparent source code for a clipped half
        sta b_product+2
        LOD_SAMPLE @left_done
        sta b_product+2
@left_done:
        inc b_product
        LOD_SAMPLE @right_empty
        asl a
        asl a
        jmp @combine
@right_empty:
        lda #4
@combine:
        ora b_product+2
        cmp #5                ; both chunks transparent: leave tile and mask
        beq @pair_done
        ora b_axis
        tax
        ldy #0
        lda (b_ptr),y
        and base_lod_pair_keep,x
        ora base_lod_pair_colour,x
        sta (b_ptr),y
        lda b_product+3
        beq @pair_done
        ldy b_sign
        lda #1
        sta (b_depth),y
@pair_done:
        inc b_product
        lda b_product
        cmp b_product+1
        bcs @next_row
        and #3
        bne :+
        inc b_sign
:       clc
        lda b_ptr
        adc #32
        sta b_ptr
        bcc @pair
        inc b_ptr+1
        jmp @pair
@next_row:
        ldy #40
        lda (b_work),y
        clc
        adc #1
        sta (b_work),y
        ldy #1
        lda (b_work),y
        asl a
        ldy #40
        cmp (b_work),y
        beq @done
        jmp @row
@done:  clc
        rts

; A=source row. Decode only when nearest-neighbour scaling changes source row.
base_lod_decode_row:
        asl a
        asl a
        sta b_a
        asl a
        clc
        adc b_a
        sta b_screen_x
        lda #0
        adc #0
        sta b_screen_x+1
        ldy #16
        lda (b_work),y
        clc
        adc b_screen_x
        sta b_screen_x
        iny
        lda (b_work),y
        adc b_screen_x+1
        sta b_screen_x+1
        ldy #0
@empty: lda (b_screen_x),y
        cmp #$55
        bne @opaque
        iny
        cpy #12
        bne @empty
        lda #0
        ldy #46
        sta (b_work),y
        rts
@opaque:
        lda #1
        ldy #46
        sta (b_work),y
        ldx #0
@packed:
        txa
        tay
        lda (b_screen_x),y
        sta b_bank
        txa
        asl a
        asl a
        tay
        .repeat 4,I
        lda b_bank
        and #3
        sta (b_screen_y),y
        .if I<3
        lsr b_bank
        lsr b_bank
        iny
        .endif
        .endrepeat
        inx
        cpx #12
        bne @packed
        rts
base_lod_mask: .byte $FC,$F3,$CF,$3F
; Low four index bits are the two source codes; bit4 selects the row nibble.
; Code1 preserves its destination bits. Opaque black0 still clears its bits.
base_lod_pair_keep:
        .repeat 32,I
        .byte $FF ^ (((((I&3)<>1)*3)+((((I>>2)&3)<>1)*12)) << ((I/16)*4))
        .endrepeat
base_lod_pair_colour:
        .repeat 32,I
        .byte (((I&3)*((I&3)<>1))+((I&12)*(((I>>2)&3)<>1))) << ((I/16)*4)
        .endrepeat
