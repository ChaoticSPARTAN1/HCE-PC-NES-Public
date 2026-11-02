; World queries shared by gameplay, bots and sprite projection (fixed bank).
.include "../core/defs.inc"
.include "../core/engine.inc"
.include "game.inc"

.import gcos8, gsin8, rotate_rel, atan2, dist16
.importzp r_dx, r_dy, r_ang, r_depth, r_lat
.export solid_at, trace_dir, actor_rel, move_actor, rand8, los_actors
.export objective_contact
.exportzp t_x, t_y, mv_dx, mv_dy, rng, t_half

.segment "ZEROPAGE"
t_x:    .res 2         ; trace position 8.8
t_y:    .res 2
t_sx:   .res 1         ; signed step per trace step (1/256 cell)
t_sy:   .res 1
t_n:    .res 1
t_half: .res 1         ; 1 = half-cell steps (LOS checks)
t_inc:  .res 1
mv_dx:  .res 2         ; movement delta 8.8 signed
mv_dy:  .res 2
rng:    .res 2

.segment "CODE"

; A = cell x, Y = cell y -> A = cell value, Z set when walkable.
; Walls are 1-127; 0 and $80+ (hills, teleporters) are open.
solid_at:
        sta tmp0
        tya
        lsr a
        lsr a
        clc
        adc #>MAPGRID
        sta ptr0+1
        tya
        and #3
        lsr a
        ror a
        ror a
        ora tmp0
        sta ptr0
        ldy #0
        lda (ptr0),y
        beq @r
        bmi @open
        rts
@open:  lda #0
@r:     rts

; Bounded objective visibility: X actor to centre of cell (A,Y). Caller
; already checked +/-1 high-byte range. No actor slot or new RAM is used.
; The segment crosses at most one boundary on each axis. Because the endpoint
; is a cell centre, diagonal crossing order is exactly the order of distances
; to the first X/Y boundaries: b/(b+128) is monotonic. Ties test both sides
; (supercover), preventing contact through a closed corner. C clear = visible.
; Clobbers A,Y, tmp0..6, ptr0, t_sx/t_sy; preserves X.
.segment "BANK01"       ; only mode_tick calls this; avoid fixed-bank growth
objective_contact:
        sta tmp1
        sty tmp2
        lda a_xh,x
        sta tmp3
        lda a_yh,x
        sta tmp4
        lda tmp1
        jsr solid_at
        bne @no
        lda tmp1
        cmp tmp3
        beq @yes             ; same column: no intermediate cell
        lda tmp2
        cmp tmp4
        beq @yes             ; same row: no intermediate cell
        lda #0
        sta t_sx
        sta t_sy
        lda tmp1
        cmp tmp3
        bcc @xn
        lda a_xl,x
        eor #255
        clc
        adc #1
        sta tmp5
        lda #0
        adc #0
        sta t_sx             ; 256 - fractional X, including exactly 256
        jmp @yd
@xn:    lda a_xl,x
        sta tmp5
@yd:    lda tmp2
        cmp tmp4
        bcc @yn
        lda a_yl,x
        eor #255
        clc
        adc #1
        sta tmp6
        lda #0
        adc #0
        sta t_sy
        jmp @order
@yn:    lda a_yl,x
        sta tmp6
@order: lda t_sx
        cmp t_sy
        bcc @xfirst
        bne @yfirst
        lda tmp5
        cmp tmp6
        bcc @xfirst
        bne @yfirst
        jsr @side_x          ; exact corner touches both adjacent cells
        bne @no
@yfirst:
        lda tmp3
        ldy tmp2
        jsr solid_at
        bne @no
@yes:   clc
        rts
@xfirst:
        jsr @side_x
        bne @no
        clc
        rts
@no:    sec
        rts
@side_x:
        lda tmp1
        ldy tmp4
        jmp solid_at

.segment "CODE"
; Step from (t_x, t_y) along angle A in quarter-cell steps until a wall or A
; steps (max X). Returns A = distance travelled in 1/16 cells (4 per step).
trace_dir:
        stx t_n
        tax
        lda gcos8,x
        ldy t_half
        bne @hx
        cmp #$80
        ror a                ; /2: quarter cell = 64/256, cos8 is +-127
@hx:    sta t_sx
        lda gsin8,x
        ldy t_half
        bne @hy
        cmp #$80
        ror a
@hy:    sta t_sy
        lda t_half
        asl a
        asl a
        clc
        adc #4
        sta t_inc            ; 1/16 cells per step
        lda #0
        sta tmp3
@l:     lda t_sx
        bpl @xp
        clc
        adc t_x
        sta t_x
        bcs @xd
        dec t_x+1
        jmp @xd
@xp:    clc
        adc t_x
        sta t_x
        bcc @xd
        inc t_x+1
@xd:    lda t_sy
        bpl @yp
        clc
        adc t_y
        sta t_y
        bcs @yd
        dec t_y+1
        jmp @yd
@yp:    clc
        adc t_y
        sta t_y
        bcc @yd
        inc t_y+1
@yd:    lda tmp3
        clc
        adc t_inc
        sta tmp3
        bcs @end
        lda t_x+1
        ldy t_y+1
        jsr solid_at
        bne @end
        dec t_n
        bne @l
@end:   lda tmp3
        rts

; Vector from actor X to actor Y in 1/16 cells -> r_dx, r_dy.
; Carry set when farther than 15 cells on either axis.
actor_rel:
        lda a_xl,y
        sec
        sbc a_xl,x
        sta tmp0
        lda a_xh,y
        sbc a_xh,x
        sta tmp1
        jsr @to16
        bcs @far
        sta r_dx
        stx tmp6
        lda tmp2
        sta r_dx+1
        ldx tmp6
        lda a_yl,y
        sec
        sbc a_yl,x
        sta tmp0
        lda a_yh,y
        sbc a_yh,x
        sta tmp1
        jsr @to16
        bcs @far
        sta r_dy
        lda tmp2
        sta r_dy+1
        clc
        rts
@far:   sec
        rts
; tmp1:tmp0 (8.8 signed) -> A = low byte of value>>4, tmp2 = sign extension; C = out of range
@to16:  lda tmp1
        bmi @neg
        cmp #15
        bcs @oor
        lda #0
        sta tmp2
        jmp @shift
@neg:   cmp #$F1
        bcc @oor
        lda #$FF
        sta tmp2
@shift: lda tmp1
        asl a
        asl a
        asl a
        asl a
        sta tmp4
        lda tmp0
        lsr a
        lsr a
        lsr a
        lsr a
        ora tmp4
        clc
        rts
@oor:   sec
        rts

; Line of sight between actors X and Y. Returns C clear when visible,
; A = distance in 1/16 cells, r_ang = angle from X to Y.
los_actors:
        stx tmp5
        sty tmp6
        jsr actor_rel
        bcs @no
        jsr atan2
        sta r_ang
        jsr dist16
        sta tmp7
        ldx tmp5
        lda a_xl,x
        sta t_x
        lda a_xh,x
        sta t_x+1
        lda a_yl,x
        sta t_y
        lda a_yh,x
        sta t_y+1
        lda tmp7
        lsr a
        lsr a
        lsr a
        clc
        adc #1
        tax                  ; half-cell steps to cover the distance
        lda #1
        sta t_half
        lda r_ang
        jsr trace_dir
        ldx #0
        stx t_half
        cmp tmp7
        bcc @blk
        lda tmp7
        ldx tmp5
        ldy tmp6
        clc
        rts
@blk:
@no:    ldx tmp5
        ldy tmp6
        sec
        rts

; Move actor X by (mv_dx, mv_dy) with wall sliding; collision radius in
; map_rad (1/256 cell). Sets C if blocked on any axis.
move_actor:
        lda #0
        sta tmp7
        ; ---- x ----
        lda a_xl,x
        clc
        adc mv_dx
        sta ptr2
        lda a_xh,x
        adc mv_dx+1
        sta ptr2+1
        lda mv_dx+1
        bmi @xn
        lda ptr2
        clc
        adc map_rad
        lda ptr2+1
        adc #0
        jmp @xc
@xn:    lda ptr2
        sec
        sbc map_rad
        lda ptr2+1
        sbc #0
@xc:    stx tmp6
        ldy a_yh,x
        jsr solid_at
        cmp #0
        php
        ldx tmp6
        plp
        beq @xok
        inc tmp7
        jmp @y
@xok:   lda ptr2
        sta a_xl,x
        lda ptr2+1
        sta a_xh,x
@y:     lda a_yl,x
        clc
        adc mv_dy
        sta ptr2
        lda a_yh,x
        adc mv_dy+1
        sta ptr2+1
        lda mv_dy+1
        bmi @yn
        lda ptr2
        clc
        adc map_rad
        lda ptr2+1
        adc #0
        jmp @yc
@yn:    lda ptr2
        sec
        sbc map_rad
        lda ptr2+1
        sbc #0
@yc:    tay
        stx tmp6
        lda a_xh,x
        jsr solid_at
        cmp #0
        php
        ldx tmp6
        plp
        beq @yok
        inc tmp7
        jmp @done
@yok:   lda ptr2
        sta a_yl,x
        lda ptr2+1
        sta a_yh,x
@done:  lda tmp7
        cmp #1
        rts

; 16-bit Galois LFSR -> A
rand8:
        lda rng
        ora rng+1
        bne @g
        lda #$A5
        sta rng
@g:     ldy #8
        lda rng
@l:     asl a
        rol rng+1
        bcc @n
        eor #$2D
@n:     dey
        bne @l
        sta rng
        rts
