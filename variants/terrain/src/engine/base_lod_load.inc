; Load selected frame58 into the other free staging buffer's336-byte cache.
; Uses21 aligned16-byte fixed-bank copies. The audio C000 bank is never used.
; Inputs and b_work survive; scratch59 is the remaining-record count.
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
        jsr base_seek
        ldy #16
        lda (b_work),y
        sta b_screen_x
        iny
        lda (b_work),y
        sta b_screen_x+1
        ldy #59
        lda #21
        sta (b_work),y
@record:
        ldx #16
        jsr base_copy_record
        bcs @bad
        clc
        lda b_ptr
        adc #16
        sta b_ptr
        bcc @destination
        inc b_ptr+1
        lda b_ptr+1
        cmp #$C0
        bne @destination
        lda #$A0
        sta b_ptr+1
        inc b_bank
@destination:
        clc
        lda b_screen_x
        adc #16
        sta b_screen_x
        bcc :+
        inc b_screen_x+1
:       ldy #59
        lda (b_work),y
        sec
        sbc #1
        sta (b_work),y
        bne @record
        clc
        rts
@bad:   sec
        rts
