; Load selected frame58 into the other free staging buffer's336-byte cache.
; Uses one bounded fixed-bank copy of21 aligned16-byte records, crossing data
; banks as needed. Audio C000 is never used. Inputs and b_work survive.
.export base_lod_load_frame
base_lod_load_frame:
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
:       ldy #58
        lda (b_work),y
        cmp #BASE_LOD_FRAME_COUNT
        bcc :+
        sec
        rts
:       sta b_a
        lda #0
        sta b_a+1
        lda #<BASE_LOD_FRAME_STRIDE
        sta b_b
        lda #>BASE_LOD_FRAME_STRIDE
        sta b_b+1
        jsr base_mul16
        clc
        lda b_product
        adc #<BASE_LOD_DATA_OFFSET
        sta b_a
        lda b_product+1
        adc #>BASE_LOD_DATA_OFFSET
        sta b_a+1
        lda b_product+2
        adc #0
        sta b_sign             ; 17th offset bit: final frames exceed64KB
        jsr base_seek
        lda b_sign
        beq :+
        lda b_bank
        clc
        adc #8
        sta b_bank
:
        ldy #16
        lda (b_work),y
        sta b_screen_x
        iny
        lda (b_work),y
        sta b_screen_x+1
        jsr base_fixed_lod_frame
        clc
        rts
