; Emit metasprite at (ptr1) anchored at (ax, ay); clips to the view.
; Shared by oam.s (BANK02) and the first-person frame banks (fpdraw.inc).
; Sprites starting at x >= EMIT_XMAX are dropped (world sprites stay inside the
; view; the first-person gun may run up to 7 px into the right border, like a
; gun cut by the screen edge).
.ifndef EMIT_XMAX
EMIT_XMAX = 233
.endif
emit:
        ldy #0
        lda (ptr1),y
        bne :+
        rts
:
        sta tmp4
        iny
; entry point for part of a metasprite: Y = 1 + 4 * first entry, tmp4 = count (> 0)
emit_n:
@p:     lda oam_i
        cmp oam_lim          ; (the page tail may hold flicker group B)
        bcc :+
        jmp @r
:
        ; y = ay + dy
        lda (ptr1),y
        sta tmp0
        ldx #0
        cmp #$80
        bcc @yp
        dex
@yp:    clc
        adc ay
        sta tmp1
        txa
        adc ay+1
        bne @skip4
        lda tmp1
        cmp ov_top
        bcc @skip4
        clc
        adc #16
        bcs @skip4
        cmp ov_bot           ; must end above the view's last line: the line under
        bcs @skip4           ; it is drawn from stale sprite evaluation (rendering off)
        iny
        lda (ptr1),y
        sta tmp2             ; tile
        iny
        lda (ptr1),y
        sta tmp3             ; attr
        iny
        lda (ptr1),y         ; dx
        ldx #0
        cmp #$80
        bcc @xp
        dex
@xp:    clc
        adc ax
        sta tmp0
        txa
        adc ax+1
        bne @skip1
        lda tmp0
        cmp #16
        bcc @skip1
        cmp #EMIT_XMAX
        bcs @skip1
        ; write OAM entry
        sty tmp5
        ldy oam_i
        lda tmp1
        sec
        sbc #1
        sta (oam_ptr),y
        iny
        lda tmp2
        sta (oam_ptr),y
        iny
        lda mpal
        bmi @own
        lda tmp3
        and #$FC
        ora mpal
        jmp @at
@own:   lda tmp3
        ldx mpal             ; $FE: the cells in palette 2 (red team colour)
        cpx #$FE             ; take palette 3 (blue) -- a carried blue flag
        bne @at
        tax
        and #3
        cmp #2
        txa
        bcc @at
        ora #1
@at:    sta (oam_ptr),y
        iny
        lda tmp0
        sta (oam_ptr),y
        iny
        sty oam_i
        ldy tmp5
        iny
        jmp @n
@skip4: iny
        iny
        iny
@skip1: iny
@n:     dec tmp4
        beq :+
        jmp @p
:
@r:     rts
