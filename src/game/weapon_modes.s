; Full ROM map arsenal, independent of the physical pickup cache/backend.
; Entry/return BANK01; X actor and tmp4 arsenal base preserved. No new RAM.
; Mark IDs in aw_tot while the map is mapped; BANK01 converts markers to ammo.
.include "../core/defs.inc"
.include "../core/engine.inc"
.importzp item_ptr, item_count
.import map_bank_cur, aw_tot
.export aw_map_mark
.segment "RODATA"      ; executable resident tail; do not shift aligned MATHTAB
aw_map_mark:
        BANK_A000 map_bank_cur
        lda item_ptr
        sta ptr0
        lda item_ptr+1
        sta ptr0+1
        lda item_count
        sta tmp5
        beq @done
@item:  ldy #2               ; packed x,y,id,respawn records
        lda (ptr0),y
        cmp #10
        bcs @next
        clc
        adc tmp4
        tay
        lda #1
        sta aw_tot,y
@next:  lda ptr0
        clc
        adc #4
        sta ptr0
        bcc :+
        inc ptr0+1
:       dec tmp5
        bne @item
@done:  BANK_A000 #1
        rts
