; Fixed-bank math: quarter-square multiply, signed rotation, atan2, distance.
.include "defs.inc"
.include "engine.inc"

.import sqr_lo0, sqr_hi0, sqr_lo1, sqr_hi1, gcos8, gsin8, atan_tab, hh_lo_tab, hh_hi_tab
.export mul8, mul8x16, rotate_rel, atan2, dist16, hh_of_depth
.exportzp r_dx, r_dy, r_ang, r_depth, r_lat
.ifdef TERRAIN_GAME
.exportzp r_s,r_c,r_t,r_ax,r_ay
.endif

.segment "ZEROPAGE"
r_dx:    .res 2     ; signed, 1/16 cell
r_dy:    .res 2
r_ang:   .res 1
r_depth: .res 2     ; signed, 1/16 cell
r_lat:   .res 2
r_s:     .res 1
r_c:     .res 1
r_t:     .res 2
r_ax:    .res 1
r_ay:    .res 1

.segment "CODE"

; A * Y -> m_hi:m_lo (unsigned). Clobbers X.
mul8:
        sta m_a
        sty m_b
        clc
        adc m_b
        tax
        bcs @big
        lda sqr_lo0,x
        sta m_lo
        lda sqr_hi0,x
        sta m_hi
        jmp @diff
@big:   lda sqr_lo1,x
        sta m_lo
        lda sqr_hi1,x
        sta m_hi
@diff:  lda m_a
        sec
        sbc m_b
        bcs @pos
        eor #$FF
        adc #1
@pos:   tax
        lda m_lo
        sec
        sbc sqr_lo0,x
        sta m_lo
        lda m_hi
        sbc sqr_hi0,x
        sta m_hi
        rts

; (A * ptr1:16) >> 8 -> ptr2 (16-bit). Clobbers X, Y, tmp7.
mul8x16:
        sta tmp7
        ldy ptr1
        jsr mul8
        lda m_hi
        sta ptr2
        lda tmp7
        ldy ptr1+1
        jsr mul8
        lda m_lo
        clc
        adc ptr2
        sta ptr2
        lda m_hi
        adc #0
        sta ptr2+1
        rts

; r_t = sign * (Y * |A|) >> 7, A = signed coefficient (+-127), Y = magnitude,
; r_s bit 7 = sign of the magnitude's original value.
smul:
        sta r_c
        eor r_s
        sta tmp6             ; result sign in bit 7
        lda r_c
        bpl @p
        eor #$FF
        clc
        adc #1
@p:     jsr mul8
        lda m_lo
        asl a
        lda m_hi
        rol a
        ldx #0
        bit tmp6
        bpl @s
        eor #$FF
        clc
        adc #1
        beq @s
        ldx #$FF
@s:     sta r_t
        stx r_t+1
        rts

; Split a signed 16-bit value (|v| < 256) at (X) into magnitude A, sign r_s.
mag_of:
        lda 1,x
        sta r_s
        bpl @p
        lda 0,x
        eor #$FF
        clc
        adc #1
        rts
@p:     lda 0,x
        rts

; Rotate (r_dx, r_dy) into the frame of angle r_ang:
;   depth = dx*cos + dy*sin, lat = dy*cos - dx*sin   (all 1/16 cell, signed)
; Inputs must satisfy |dx|, |dy| < 256.
rotate_rel:
        ldx #r_dx
        jsr mag_of
        sta r_ax
        lda r_s
        pha
        ldx #r_dy
        jsr mag_of
        sta r_ay
        lda r_s
        pha
        ; depth = dx*cos
        pla
        sta tmp5             ; sign dy
        pla
        sta tmp4             ; sign dx
        sta r_s
        ldx r_ang
        lda gcos8,x
        ldy r_ax
        jsr smul
        lda r_t
        sta r_depth
        lda r_t+1
        sta r_depth+1
        ; + dy*sin
        lda tmp5
        sta r_s
        ldx r_ang
        lda gsin8,x
        ldy r_ay
        jsr smul
        lda r_depth
        clc
        adc r_t
        sta r_depth
        lda r_depth+1
        adc r_t+1
        sta r_depth+1
        ; lat = dy*cos
        lda tmp5
        sta r_s
        ldx r_ang
        lda gcos8,x
        ldy r_ay
        jsr smul
        lda r_t
        sta r_lat
        lda r_t+1
        sta r_lat+1
        ; - dx*sin
        lda tmp4
        sta r_s
        ldx r_ang
        lda gsin8,x
        ldy r_ax
        jsr smul
        lda r_lat
        sec
        sbc r_t
        sta r_lat
        lda r_lat+1
        sbc r_t+1
        sta r_lat+1
        rts

; Angle (0-255, 0 = +x, 64 = +y) of the vector (r_dx, r_dy); |components| < 256.
atan2:
        ldx #r_dx
        jsr mag_of
        sta r_ax
        lda r_s
        sta tmp4
        ldx #r_dy
        jsr mag_of
        sta r_ay
        lda r_s
        sta tmp5
        lda r_ax
        ora r_ay
        bne @nz
        rts                  ; A = 0
@nz:    lda r_ax
        cmp r_ay
        bcc @steep
        ; shallow: atan(ay/ax)
        lda r_ay
        ldx r_ax
        jsr ratio64
        tax
        lda atan_tab,x
        jmp @quad
@steep: lda r_ax
        ldx r_ay
        jsr ratio64
        tax
        lda #64
        sec
        sbc atan_tab,x
@quad:  bit tmp4
        bpl @xp
        eor #$FF             ; 128 - a
        clc
        adc #129
@xp:    bit tmp5
        bpl @r
        eor #$FF             ; -a
        clc
        adc #1
@r:     rts

; A*64 / X (A <= X, X > 0) -> A in 0..64
ratio64:
        stx r_c
        sta r_t+1
        lda #0
        sta r_t              ; numerator = A << 6 as 16-bit: hi = A>>2, lo = A<<6
        lsr r_t+1
        ror r_t
        lsr r_t+1
        ror r_t
        ldx #8
        lda #0
        sta tmp6
        ; restoring division of r_t+1:r_t by r_c, 8 quotient bits
        lda r_t+1
@l:     asl r_t
        rol a
        bcs @sub
        cmp r_c
        bcc @nb
@sub:   sbc r_c
        sec
        rol tmp6
        dex
        bne @l
        lda tmp6
        rts
@nb:    clc
        rol tmp6
        dex
        bne @l
        lda tmp6
        rts

; Approximate length of (r_dx, r_dy) in 1/16 cells: max + min*3/8 -> A (sat 255)
dist16:
        ldx #r_dx
        jsr mag_of
        sta r_ax
        ldx #r_dy
        jsr mag_of
        sta r_ay
        cmp r_ax
        bcc @a
        ldx r_ax
        sta r_ax
        stx r_ay
@a:     lda r_ay             ; min
        lsr a
        lsr a
        sta tmp6
        lsr a
        clc
        adc tmp6             ; min*3/8
        clc
        adc r_ax
        bcc @r
        lda #255
@r:     rts

; A = depth in 1/16 cell (> 0) -> A = half wall height (chunk rows) for that depth
hh_of_depth:
        asl a                ; 1/32 cell units, 9-bit index
        tax
        bcs @hi
        lda hh_lo_tab,x
        rts
@hi:    lda hh_hi_tab,x
        rts
