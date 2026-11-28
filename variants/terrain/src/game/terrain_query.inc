; Resident read helpers use game/world scratch, never the live renderer arrays.
.include "terrain_game_collision_constants.inc"
.importzp t_sx,t_sy,t_n,t_inc
.import tc_oldfloor
.import tc_query_mode,tc_range_hi
.export terrain_query_column,terrain_query_floor
.export terrain_query_ground_sight

terrain_query_floor:
        ldy #0
        lda (ptr0),y
        sta t_sx
        rts

; Heightfield broad test: 0 clear for the entire ray height interval,
; 1 needs exact interpolation, 2 ground/void certainly blocks it.
terrain_query_ground_sight:
        ldy #0
        lda (ptr0),y
        sta t_sx
        cmp #255
        beq @blocked
        cmp tc_oldfloor
        bcc @clear
        beq @clear
        cmp tc_range_hi
        bcc @possible
        beq @possible
@blocked:
        lda #2
        rts
@possible:
        lda #1
        rts
@clear: lda #0
        rts

; ptr0 = row offset word in A800; tmp0 = column; tmp1 = payload offset.
terrain_query_column:
        ldy #0
        lda (ptr0),y
        clc
        adc tmp1
        sta ptr1
        iny
        lda (ptr0),y
        adc #$A8
        sta ptr1+1
        lda tmp0
        asl a
        tay
        lda (ptr1),y
        sta tmp2
        iny
        lda (ptr1),y
        sta tmp3
        lsr a
        lsr a
        lsr a
        lsr a
        lsr a
        sta t_n
        beq @empty
        ; Keep the existing span reader's two-byte header convention. Only
        ; the slab bytes are read; the synthetic header is never dereferenced.
        sec
        lda tmp2
        sbc #2
        sta ptr1
        lda tmp3
        and #31
        ora #$A0
        sbc #0
        sta ptr1+1
        lda tc_query_mode
        bne tq_column_solid
        ldy #3                  ; first solid's top
@span:  lda (ptr1),y
        cmp t_inc
        bcc @candidate
        beq @candidate
        bcs @next
@candidate:
        sta tmp2
        lda #255
        sta tmp3
        lda t_n
        cmp #1
        beq @headroom
        iny
        iny
        iny
        lda (ptr1),y             ; next solid's underside is this floor's ceiling
        sta tmp3
        dey
        dey
        dey
@headroom:
        sec
        lda tmp3
        sbc tmp2
        cmp #TC_BODY_HEIGHT
        bcc @next
        lda t_sx
        cmp #255
        beq @select
        lda tc_oldfloor
        cmp #255                 ; uninitialized actors select the lowest clear floor
        beq @next
        lda tmp2
        cmp t_sx
        bcc @next
@select:
        lda tmp2
        sta t_sx
        lda tmp3
        sta t_sy
@next:  iny
        iny
        iny
        iny
        dec t_n
        bne @span
        lda #1                   ; a source solid column owns this point
        rts
@empty: lda #0                   ; open terrain inside the rectangular base bounds
        rts

; Complete variable-span fallback for arbitrary point height, including gaps
; too narrow for a standing actor. Every source interval is [lo, hi).
tq_column_solid:
        lda #0
        sta t_sx
        ldy #2
@span:  lda (ptr1),y
        cmp tc_range_hi
        beq @inside
        bcs @skip
@inside:
        iny
        lda (ptr1),y
        dey
        cmp t_inc
        beq @skip
        bcc @skip
        inc t_sx
        lda #1
        rts
@skip:  iny
        iny
        iny
        iny
        dec t_n
        bne @span
        lda #1
        rts
