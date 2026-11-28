; The dedicated bank46 kernel reads full A000-BFFF geometry banks through a small
; fixed8000 reader. Every reader restores the kernel before returning. The
; asynchronous DMC C000 window is never borrowed.
.include "defs.inc"
.include "base_geometry.inc"

; Gameplay-only aliases in the menu zero page. NMI/audio use E0-FF. The optical
; probe may use this range only after normal view rendering has finished.
b_ptr = $C0                   ; far pointer: CPU low/high, PRG bank
b_bank = $C2
b_a = $C3                     ; 16-bit multiplicand / division remainder
b_b = $C5                     ; 16-bit multiplier / divisor
b_product = $C7               ; 32-bit product / dividend / quotient
b_shift = $CB                 ; four-byte shifted multiplicand
b_sign = $CF
b_screen_x = $D0             ; signed Q4 chunk offsets from view centre
b_screen_y = $D2
b_work = $D4                 ; caller-owned 24-byte transformation scratch
b_axis = $D6                 ; clipping-only byte offset into scratch
b_depth = $D8                ; camera-space point, Q10 source units
b_lateral = $DA
b_vertical = $DC
b_focal = $DE                ; unsigned Q4 focal length (40 chunks = 640)
.exportzp b_ptr, b_bank, b_a, b_b, b_product
.exportzp b_screen_x, b_screen_y, b_depth, b_lateral, b_vertical, b_focal
.exportzp b_work

.segment "BASECODE"
.export base_draw, base_seek, base_get8, base_mul16, base_smul16, base_div32
.export base_project, base_transform, base_clip_edge
.export base_project_wide
.export base_copy_record, base_fixed_restored
base_draw:
        ; Native projection/rasterization follows the source geometry packer.
        rts

; Logical byte offset b_a -> far pointer. No mapping occurs until base_get8.
; Clobbers A, retains X/Y. The caller must keep the offset inside the payload.
base_seek:
        lda b_a
        sta b_ptr
        lda b_a+1
        and #$1F
        ora #$A0
        sta b_ptr+1
        lda b_a+1
        lsr a
        lsr a
        lsr a
        lsr a
        lsr a
        clc
        adc #BASE_FIRST_BANK
        sta b_bank
        rts

; Read and advance a far geometry pointer through the fixed reader.
; A = byte, C clear; invalid bank/window returns FF, C set, without switching.
; Preserves X, clobbers Y. Can cross an8KB boundary on any byte.
base_get8:
        jsr base_validate_pointer
        bcs base_invalid_pointer
        jsr base_fixed_get8
        inc b_ptr
        bne @ok
        inc b_ptr+1
        ldy b_ptr+1
        cpy #$C0
        bne @ok
        ldy #$A0
        sty b_ptr+1
        inc b_bank
@ok:    clc
        rts

; Copy X bytes from b_ptr/b_bank to b_screen_x, leaving both pointers unchanged.
; X must be1..16, and the source record must fit in one8KB geometry window.
; All packed vertices/faces/nodes obey that alignment. Invalid reads write nothing.
base_copy_record:
        jsr base_validate_pointer
        bcs base_invalid_pointer
        txa
        beq base_invalid_pointer
        cmp #17
        bcs base_invalid_pointer
        sec
        sbc #1
        clc
        adc b_ptr
        bcc @copy
        lda b_ptr+1
        cmp #$BF
        beq base_invalid_pointer
@copy:  jsr base_fixed_copy
        clc
        rts

base_validate_pointer:
        lda b_bank
        cmp #BASE_FIRST_BANK
        bcc base_invalid_pointer
        cmp #BASE_LAST_BANK+1
        bcs base_invalid_pointer
        lda b_ptr+1
        cmp #$A0
        bcc base_invalid_pointer
        cmp #$C0
        bcs base_invalid_pointer
        clc
        rts
base_invalid_pointer:
        lda #$FF
        sec
        rts

; This code remains visible while A000 is mapped to geometry. NMI/audio preserve
; X/Y and restore the mapper select latch; they never change the A000 bank.
.segment "CODE"
base_fixed_get8:
        lda cur_bank_a000
        pha
        BANK_A000 b_bank
        ldy #0
        lda (b_ptr),y
        tay
        jmp base_fixed_restore
base_fixed_copy:
        lda cur_bank_a000
        pha
        BANK_A000 b_bank
        ldy #0
@byte:  lda (b_ptr),y
        sta (b_screen_x),y
        iny
        dex
        bne @byte
base_fixed_restore:
        pla
        sta cur_bank_a000
        BANK_A000 cur_bank_a000
base_fixed_restored:
        tya
        rts

.ifdef BASE_LOD_RUNTIME
; The 336-byte LOD frame is 16-byte aligned. Stay in the data window while
; copying its 21 records, switching only at an 8 KB boundary. Restore the
; caller's kernel before returning; the C000 audio window stays untouched.
base_fixed_lod_frame:
        lda cur_bank_a000
        pha
        BANK_A000 b_bank
        lda #21
        sta b_sign
@record:
        ldy #0
@byte:  lda (b_ptr),y
        sta (b_screen_x),y
        iny
        cpy #16
        bne @byte
        clc
        lda b_screen_x
        adc #16
        sta b_screen_x
        bcc :+
        inc b_screen_x+1
:       clc
        lda b_ptr
        adc #16
        sta b_ptr
        bcc @next
        inc b_ptr+1
        lda b_ptr+1
        cmp #$C0
        bne @next
        lda #$A0
        sta b_ptr+1
        inc b_bank
        BANK_A000 b_bank
@next:  dec b_sign
        bne @record
        jmp base_fixed_restore
.endif

.segment "BASECODE"
; Unsigned b_a * b_b -> full 32-bit b_product. Clobbers b_b/b_shift.
; Stop at the multiplier's last set bit, rather than shifting zero bits.
base_mul16:
        lda b_a
        sta b_shift
        lda b_a+1
        sta b_shift+1
        lda #0
        sta b_shift+2
        sta b_shift+3
        sta b_product
        sta b_product+1
        sta b_product+2
        sta b_product+3
        lda b_b
        ora b_b+1
        beq @done
@bit:   lsr b_b+1
        ror b_b
        bcc @skip
        clc
        lda b_product
        adc b_shift
        sta b_product
        lda b_product+1
        adc b_shift+1
        sta b_product+1
        lda b_product+2
        adc b_shift+2
        sta b_product+2
        lda b_product+3
        adc b_shift+3
        sta b_product+3
@skip:  lda b_b
        ora b_b+1
        beq @done
        asl b_shift
        rol b_shift+1
        rol b_shift+2
        rol b_shift+3
        jmp @bit
@done:  rts

; Signed two's complement b_a * b_b -> signed 32-bit b_product.
; Handles -32768 without overflowing its unsigned magnitude. Clobbers inputs.
base_smul16:
        lda b_a+1
        eor b_b+1
        sta b_sign
        lda b_a+1
        bpl @b
        sec
        lda #0
        sbc b_a
        sta b_a
        lda #0
        sbc b_a+1
        sta b_a+1
@b:     lda b_b+1
        bpl @multiply
        sec
        lda #0
        sbc b_b
        sta b_b
        lda #0
        sbc b_b+1
        sta b_b+1
@multiply:
        jsr base_mul16
        lda b_sign
        bpl @done
        sec
        lda #0
        sbc b_product
        sta b_product
        lda #0
        sbc b_product+1
        sta b_product+1
        lda #0
        sbc b_product+2
        sta b_product+2
        lda #0
        sbc b_product+3
        sta b_product+3
@done:  rts

; Unsigned 32-bit b_product / 16-bit b_b -> quotient b_product, remainder b_a.
; C clear on success. Zero divisor returns FFFFFFFF, C set. Clobbers X.
base_div32:
        lda b_b
        ora b_b+1
        bne :+
        jmp @zero
:
        ; If the quotient fits in 16 bits, the high dividend word is already
        ; a valid remainder. Skip the first 16 restoring-division iterations.
        lda b_product+3
        cmp b_b+1
        bcc @short
        bne @long
        lda b_product+2
        cmp b_b
        bcc @short
@long:
        lda #0
        sta b_a
        sta b_a+1
        ldx #32
@bit:   asl b_product
        rol b_product+1
        rol b_product+2
        rol b_product+3
        rol b_a
        rol b_a+1
        bcs @subtract         ; 17th remainder bit must not be discarded
        lda b_a+1
        cmp b_b+1
        bcc @next
        bne @subtract
        lda b_a
        cmp b_b
        bcc @next
@subtract:
        sec
        lda b_a
        sbc b_b
        sta b_a
        lda b_a+1
        sbc b_b+1
        sta b_a+1
        inc b_product         ; shifted bit 0 was zero
@next:  dex
        bne @bit
        clc
        rts
@short:
        lda b_product+2
        sta b_a
        lda b_product+3
        sta b_a+1
        lda #0
        sta b_product+2
        sta b_product+3
        ldx #16
@short_bit:
        asl b_product
        rol b_product+1
        rol b_a
        rol b_a+1
        bcs @short_subtract
        lda b_a+1
        cmp b_b+1
        bcc @short_next
        bne @short_subtract
        lda b_a
        cmp b_b
        bcc @short_next
@short_subtract:
        sec
        lda b_a
        sbc b_b
        sta b_a
        lda b_a+1
        sbc b_b+1
        sta b_a+1
        inc b_product
@short_next:
        dex
        bne @short_bit
        clc
        rts
@zero:  lda #$FF
        sta b_product
        sta b_product+1
        sta b_product+2
        sta b_product+3
        sec
        rts

; Project a camera-space point to signed Q4 chunk offsets. Positive vertical is
; above the horizon; the rasterizer subtracts it from the view's centre row.
; Reject depth < 1/8 source unit (128 Q10), including all negative depths.
; X/Y saturate at +/-32767, preserving clipping direction without wrapping.
; C set = point needs near clipping; outputs unchanged. C clear = projected.
base_project:
        lda b_depth+1
        bmi @near
        bne @project
        lda b_depth
        cmp #128
        bcc @near
@project:
        lda b_lateral
        sta b_a
        lda b_lateral+1
        sta b_a+1
        jsr base_project_axis
        lda b_product
        sta b_screen_x
        lda b_product+1
        sta b_screen_x+1
        lda b_vertical
        sta b_a
        lda b_vertical+1
        sta b_a+1
        jsr base_project_axis
        lda b_product
        sta b_screen_y
        lda b_product+1
        sta b_screen_y+1
        clc
        rts
@near:  sec
        rts

base_project_axis:
        lda b_a+1
        sta b_sign
        bpl @positive
        sec
        lda #0
        sbc b_a
        sta b_a
        lda #0
        sbc b_a+1
        sta b_a+1
@positive:
        lda b_focal
        sta b_b
        lda b_focal+1
        sta b_b+1
        jsr base_mul16
        lda b_depth
        sta b_b
        lda b_depth+1
        sta b_b+1
        jsr base_div32
        lda b_product+2
        ora b_product+3
        bne @clamp
        lda b_product+1
        bpl @sign
@clamp: lda #$FF
        sta b_product
        lda #$7F
        sta b_product+1
@sign:  lda b_sign
        bpl @done
        sec
        lda #0
        sbc b_product
        sta b_product
        lda #0
        sbc b_product+1
        sta b_product+1
@done:  rts

; Unsaturated projection for polygon clipping: signed24-bit XY in work24..29.
; C set rejects depth<128 or focal>5120 and leaves all six output bytes unchanged.
; A clipped/zoomed vertex can exceed the old signed16 range; preserve its actual
; direction and magnitude until the polygon has been clipped to the viewport.
base_project_wide:
        lda b_depth+1
        bmi @reject
        bne @focal
        lda b_depth
        cmp #128
        bcc @reject
@focal: lda b_focal+1
        cmp #>5120
        bcc @project
        bne @reject
        lda b_focal
        bne @reject
@project:
        lda b_lateral
        sta b_a
        lda b_lateral+1
        sta b_a+1
        jsr base_project_raw
        ldy #24
        .repeat 3, I
        lda b_product+I
        sta (b_work),y
        iny
        .endrepeat
        lda b_vertical
        sta b_a
        lda b_vertical+1
        sta b_a+1
        jsr base_project_raw
        ldy #27
        .repeat 3, I
        lda b_product+I
        sta (b_work),y
        iny
        .endrepeat
        clc
        rts
@reject:
        sec
        rts

base_project_raw:
        lda b_a+1
        sta b_sign
        bpl @multiply
        sec
        lda #0
        sbc b_a
        sta b_a
        lda #0
        sbc b_a+1
        sta b_a+1
@multiply:
        lda b_focal
        sta b_b
        lda b_focal+1
        sta b_b+1
        jsr base_mul16
        lda b_depth
        sta b_b
        lda b_depth+1
        sta b_b+1
        jsr base_div32
        lda b_sign
        bpl @done
        sec
        .repeat 4, I
        lda #0
        sbc b_product+I
        sta b_product+I
        .endrepeat
@done:  rts

; Local source point -> camera coordinates, all Q10. b_work points at 24 writable
; bytes: XYZ at 0/2/4, camera XYZ at 6/8/10, cos/sin Q14 at 12/14; 16..23 scratch.
; The caller must own this memory (neither staging buffer may be uploading).
; b_focal and b_work survive. C set rejects an out-of-range relative point;
; successful outputs are depth/lateral/vertical for base_project/near clipping.
; Dot products round toward negative infinity, with no signed wraparound.
base_transform:
        ldy #0
        lda (b_work),y
        ldy #6
        sec
        sbc (b_work),y
        ldy #16
        sta (b_work),y
        ldy #1
        lda (b_work),y
        ldy #7
        sbc (b_work),y
        bvc :+
        jmp @invalid
:
        ldy #17
        sta (b_work),y
        ldy #2
        lda (b_work),y
        ldy #8
        sec
        sbc (b_work),y
        ldy #18
        sta (b_work),y
        ldy #3
        lda (b_work),y
        ldy #9
        sbc (b_work),y
        bvc :+
        jmp @invalid
:
        ldy #19
        sta (b_work),y
        ldy #4
        lda (b_work),y
        ldy #10
        sec
        sbc (b_work),y
        sta b_vertical
        ldy #5
        lda (b_work),y
        ldy #11
        sbc (b_work),y
        bvc :+
        jmp @invalid
:
        sta b_vertical+1
        ; depth = dx*cos + dy*sin
        ldx #16
        ldy #12
        jsr base_rotate_product
        jsr base_save_product
        ldx #18
        ldy #14
        jsr base_rotate_product
        ldy #20
        clc
        .repeat 4, I
        lda b_product+I
        adc (b_work),y
        sta b_product+I
        iny
        .endrepeat
        jsr base_shift14
        bcs @invalid
        lda b_product
        sta b_depth
        lda b_product+1
        sta b_depth+1
        ; lateral = dy*cos - dx*sin
        ldx #18
        ldy #12
        jsr base_rotate_product
        jsr base_save_product
        ldx #16
        ldy #14
        jsr base_rotate_product
        ldy #20
        sec
        .repeat 4, I
        lda (b_work),y
        sbc b_product+I
        sta b_product+I
        iny
        .endrepeat
        jsr base_shift14
        bcs @invalid
        lda b_product
        sta b_lateral
        lda b_product+1
        sta b_lateral+1
        clc
        rts
@invalid:
        sec
        rts

; X = workspace relative-coordinate offset, Y = rotation coefficient offset.
base_rotate_product:
        lda (b_work),y
        sta b_b
        iny
        lda (b_work),y
        sta b_b+1
        txa
        tay
        lda (b_work),y
        sta b_a
        iny
        lda (b_work),y
        sta b_a+1
        jmp base_smul16

base_save_product:
        ldx #0
        ldy #20
@byte:  lda b_product,x
        sta (b_work),y
        iny
        inx
        cpx #4
        bne @byte
        rts

; Signed 32 -> 16 bit Q14 rescale. Remove the low byte first, then six bits.
; On overflow return C set rather than inventing a valid clipped coordinate.
base_shift14:
        lda b_product+1
        sta b_product
        lda b_product+2
        sta b_product+1
        lda b_product+3
        sta b_product+2
        ldx #6
@bit:   lda b_product+2
        asl a                ; sign into carry
        ror b_product+2
        ror b_product+1
        ror b_product
        dex
        bne @bit
        lda b_product+1
        bmi @negative
        lda b_product+2
        bne @overflow
        clc
        rts
@negative:
        lda b_product+2
        cmp #$FF
        bne @overflow
        clc
        rts
@overflow:
        sec
        rts

; Intersect a crossing edge with depth=128. b_work contains camera-space point A
; at 0/2/4 (depth/lateral/vertical), point B at 6/8/10. A must be outside and B
; inside. Return clipped A in place, with C clear; otherwise C set and no writes.
; The polygon caller copies/reverses crossing edges as needed. Bytes12..17 are
; scratch; b_focal survives. Full unsigned endpoint differences handle edges
; spanning -32768..32767 without signed subtraction overflow. Division rounds
; toward A, with less than one Q10 unit of intersection error on each axis.
base_clip_edge:
        ldy #1
        lda (b_work),y
        bmi @outside_a
        bne @invalid
        dey
        lda (b_work),y
        cmp #128
        bcs @invalid
@outside_a:
        ldy #7
        lda (b_work),y
        bmi @invalid
        bne @inside_b
        dey
        lda (b_work),y
        cmp #128
        bcc @invalid
@inside_b:
        ldy #0
        lda #128
        sec
        sbc (b_work),y
        ldy #12
        sta (b_work),y
        ldy #1
        lda #0
        sbc (b_work),y
        ldy #13
        sta (b_work),y
        ldy #6
        lda (b_work),y
        ldy #0
        sec
        sbc (b_work),y
        ldy #14
        sta (b_work),y
        ldy #7
        lda (b_work),y
        ldy #1
        sbc (b_work),y
        ldy #15
        sta (b_work),y
        ldy #2
        jsr base_clip_axis
        ldy #4
        jsr base_clip_axis
        ldy #0
        lda #128
        sta (b_work),y
        iny
        lda #0
        sta (b_work),y
        clc
        rts
@invalid:
        sec
        rts

base_clip_axis:
        sty b_axis
        iny
        lda (b_work),y
        eor #$80
        sta b_sign
        tya
        clc
        adc #6
        tay
        lda (b_work),y
        eor #$80
        cmp b_sign
        bcc @negative
        bne @positive
        ldy b_axis
        lda (b_work),y
        sta b_sign
        tya
        clc
        adc #6
        tay
        lda (b_work),y
        cmp b_sign
        bcc @negative
@positive:
        ; B >= A: magnitude = B-A, positive interpolation from A.
        ldy b_axis
        lda (b_work),y
        sta b_a
        iny
        lda (b_work),y
        sta b_a+1
        tya
        clc
        adc #5
        tay
        lda (b_work),y
        sec
        sbc b_a
        sta b_a
        iny
        lda (b_work),y
        sbc b_a+1
        sta b_a+1
        lda #0
        jmp @magnitude
@negative:
        ; B < A: magnitude = A-B; positive unsigned word may exceed 32767.
        ldy b_axis
        lda (b_work),y
        sta b_a
        iny
        lda (b_work),y
        sta b_a+1
        tya
        clc
        adc #5
        tay
        lda b_a
        sec
        sbc (b_work),y
        sta b_a
        iny
        lda b_a+1
        sbc (b_work),y
        sta b_a+1
        lda #1
@magnitude:
        ldy #16
        sta (b_work),y
        ldy #12
        lda (b_work),y
        sta b_b
        iny
        lda (b_work),y
        sta b_b+1
        jsr base_mul16
        ldy #14
        lda (b_work),y
        sta b_b
        iny
        lda (b_work),y
        sta b_b+1
        jsr base_div32
        ldy #16
        lda (b_work),y
        bne @subtract
        ldy b_axis
        lda (b_work),y
        clc
        adc b_product
        sta (b_work),y
        iny
        lda (b_work),y
        adc b_product+1
        sta (b_work),y
        rts
@subtract:
        ldy b_axis
        lda (b_work),y
        sec
        sbc b_product
        sta (b_work),y
        iny
        lda (b_work),y
        sbc b_product+1
        sta (b_work),y
        rts

.ifndef BASE_LOD_RUNTIME
.include "engine/base_raster.inc"
.include "engine/base_walk.inc"
.include "engine/base_prepare.inc"
.include "engine/base_polygon.inc"
.include "engine/base_draw.inc"
.endif
.ifdef BASE_LOD_RUNTIME
.include "engine/base_lod_draw.inc"
.include "engine/base_lod_project.inc"
.include "engine/base_lod_load.inc"
.include "engine/base_lod_world.inc"
.include "engine/base_lod_view.inc"
.include "engine/base_lod_grid.inc"
.endif

.ifdef BASE_RUNTIME_TEST
.ifdef BASE_LOD_TEST
.include "engine/base_lod_test.inc"
.else
.ifdef BASE_POLYGON_TEST
.include "engine/base_polygon_test.inc"
.else
.include "engine/base_test.inc"
.endif
.endif
.endif
