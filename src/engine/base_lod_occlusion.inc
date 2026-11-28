; Build 56 per-column nearer-wall heights at otherstage+824. Filtered ray
; heights live at +880. Source nearest-column signed depths are in the last
; 48 bytes of each frame. No collision data is used or changed here.
.import hh_lo_tab,hh_hi_tab
base_lod_occlusion:
        lda #$38
        sta b_lateral
        lda v_stage_hi
        eor #4
        clc
        adc #3
        sta b_lateral+1
        lda #$70
        sta b_vertical
        sta b_screen_x
        lda b_lateral+1
        sta b_vertical+1
        ldy #17
        lda (b_work),y
        clc
        adc #1
        sta b_screen_x+1
        lda #$20
        sta b_screen_x          ; frame+288: signed depth offsets
        ldx #0
@column:
        stx b_sign
        txa
        clc
        adc #64
        tay
        lda (b_work),y
        cmp #48
        jcs @clear
        tay
        lda (b_screen_x),y
        cmp #$80
        jeq @clear
        ; signed source Q4 *80/11 -> Classic grid Q8.8. The 64-unit
        ; near bias conservatively covers directional-bin projection error.
        tay
        lda base_lod_depth_hi,y
        sta b_a+1
        lda base_lod_depth_lo,y
        ldy #4
        clc
        adc (b_work),y
        sta b_a
        iny
        lda b_a+1
        adc (b_work),y
        jmi @clear
        sta b_a+1
        sec
        lda b_a
        sbc #64
        sta b_a
        lda b_a+1
        sbc #0
        jcc @clear
        sta b_a+1
        ; Match Blood Gulch's $FF wall scaling before the common HH table.
        lda b_a+1
        sta b_b
        lda b_a
        beq :+
        inc b_b
:       sec
        lda b_a
        sbc b_b
        sta b_a
        lda b_a+1
        sbc #0
        sta b_a+1
        ldy cam_zoom
        beq @index
@zoom:  lsr b_a+1
        ror b_a
        dey
        bne @zoom
@index:
        lda b_a+1
        cmp #16
        bcs @tiny
        .repeat 3
        lsr b_a+1
        ror b_a
        .endrepeat
        ldy b_a
        lda b_a+1
        beq @low
        lda hh_hi_tab,y
        bne @height
@low:   lda hh_lo_tab,y
        bne @height
@tiny:  lda #1
@height:
        sta b_a
        ldy b_sign
        lda (b_vertical),y
        cmp b_a
        jcc @clear
        jeq @clear             ; equal quantized depths: preserve the base
        bne @store
@clear: lda #0
@store: ldy b_sign
        sta (b_lateral),y
        ldx b_sign
        inx
        cpx #56
        jne @column
        rts
base_lod_depth_lo:
        .repeat 256,I
        .if I<128
        .byte <((I*80)/11)
        .else
        .byte <(((I-256)*80-10)/11)
        .endif
        .endrepeat
base_lod_depth_hi:
        .repeat 256,I
        .if I<128
        .byte >((I*80)/11)
        .else
        .byte >(((I-256)*80-10)/11)
        .endif
        .endrepeat
