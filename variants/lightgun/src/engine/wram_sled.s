; Unrolled WRAM PPU streaming builder ($6000-$730A)
; Builds 20 pages of 50 (LDA #$00; STA $2007) instructions followed by JMP next_page,
; ending with RTS at $730A (slot 952: 896 nametable tiles + 56 attributes).
.include "mmc5.inc"

.segment "CODE"

.proc sled_build
    lda #$00
    sta ptr0
    lda #$60
    sta ptr0+1

@page_loop:
    ldy #$00
@slot_loop:
    lda #$A9                ; LDA #imm
    sta (ptr0),y
    iny
    lda #$00
    sta (ptr0),y
    iny
    lda #$8D                ; STA abs
    sta (ptr0),y
    iny
    lda #$07                ; $2007 lo
    sta (ptr0),y
    iny
    lda #$20                ; $2007 hi
    sta (ptr0),y
    iny
    cpy #$FA                ; 50 * 5 = 250 bytes
    bne @slot_loop

    lda #$4C                ; JMP next_page
    sta (ptr0),y
    iny
    lda #$00
    sta (ptr0),y
    iny
    ldx ptr0+1
    inx
    txa
    sta (ptr0),y
    stx ptr0+1
    cpx #$72                ; 18 pages: $60..$71
    bne @page_loop

    lda #$60                ; RTS after slot 895 at $71E6
    sta SLED_END
    rts
.endproc
