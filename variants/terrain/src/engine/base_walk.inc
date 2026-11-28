; Native near-to-far partition walk. b_work points to128 caller-owned bytes:
; camera local Q10 XYZ0..5, root6..7, logical node/face stream offsets8..11,
; face count50..51, node count52..53. Scratch12..49,54..55; stack64..126.
; Maximum depth20 (root depth0) uses21 three-byte frames. No CPU recursion.
; The node's Q14 normal is compared with its Q10 distance at full32-bit precision.
; Every geometry read uses the fixed ROM reader, never the DMC C000 window.
; C clear on completion; C set for bad indices, stream bounds, cycles or depth.
; Byte127=1 prepares faces,2 prepares/clips/draws; other values enumerate only.
; Preparation/drawing preserve this128-byte block and restore b_work. Clear the
; vertex cache and coverage before a drawn walk. Source shading is still pending.
.export base_walk, base_walk_emit, base_walk_prepared
.export base_walk_covered
base_walk:
        ldy #127
        lda (b_work),y
        cmp #2
        bne :+
        lda #0
        ldy #44
        sta (b_work),y
        iny
        sta (b_work),y          ; monotonic covered-byte scan cursor
:
        lda #0
        ldy #14
        sta (b_work),y
        ldx #0
@init:  txa
        clc
        adc #6
        tay
        lda (b_work),y
        pha
        txa
        clc
        adc #40
        tay
        pla
        sta (b_work),y
        txa
        clc
        adc #52
        tay
        lda (b_work),y
        iny
        iny
        sta (b_work),y          ; bounded visit budget
        inx
        cpx #2
        bne @init
@descend:
        ldy #40
        lda (b_work),y
        iny
        and (b_work),y
        cmp #$FF
        bne :+
        jmp @resume
:
        ldy #54
        lda (b_work),y
        iny
        ora (b_work),y
        bne :+
        jmp @bad
:       ldy #54
        lda (b_work),y
        bne :+
        iny
        lda (b_work),y
        sec
        sbc #1
        sta (b_work),y
        dey
:       lda (b_work),y
        sec
        sbc #1
        sta (b_work),y
        jsr base_walk_read
        bcc :+
        jmp @bad
:       jsr base_walk_plane
        ldy #37
        sta (b_work),y
        ldy #14
        lda (b_work),y
        cmp #63
        bcc :+
        jmp @bad
:       clc
        adc #64
        tay
        sty b_axis
        ldy #40
        lda (b_work),y
        ldy b_axis
        sta (b_work),y
        iny
        sty b_axis
        ldy #41
        lda (b_work),y
        ldy b_axis
        sta (b_work),y
        iny
        sty b_axis
        ldy #37
        lda (b_work),y
        ldy b_axis
        sta (b_work),y
        tya
        sec
        sbc #63                ; stack offset+3
        ldy #14
        sta (b_work),y
        ldy #37
        lda (b_work),y
        beq @near_back
        ldy #24
        bne @child
@near_back:
        ldy #26
@child: lda (b_work),y
        pha
        iny
        lda (b_work),y
        ldy #41
        sta (b_work),y
        dey
        pla
        sta (b_work),y
        jmp @descend
@resume:
        ldy #14
        lda (b_work),y
        bne :+
        clc
        rts
:       sec
        sbc #3
        sta (b_work),y
        clc
        adc #64
        tay
        lda (b_work),y
        pha
        iny
        lda (b_work),y
        pha
        iny
        lda (b_work),y
        ldy #37
        sta (b_work),y
        ldy #41
        pla
        sta (b_work),y
        dey
        pla
        sta (b_work),y
        jsr base_walk_read
        bcc :+
        jmp @bad
:
        ldx #0
@range: txa
        clc
        adc #28
        tay
        lda (b_work),y
        pha
        txa
        clc
        adc #46
        tay
        pla
        sta (b_work),y
        inx
        cpx #4
        bne @range
        ldy #46
        lda (b_work),y
        ldy #48
        clc
        adc (b_work),y
        sta b_a
        ldy #47
        lda (b_work),y
        ldy #49
        adc (b_work),y
        bcs @bad
        ldy #51
        cmp (b_work),y
        bcc @faces
        bne @bad
        dey
        lda b_a
        cmp (b_work),y
        bcc @faces
        bne @bad
@faces: ldy #48
        lda (b_work),y
        iny
        ora (b_work),y
        beq @far
        jsr base_walk_emit
        bcs @bad
        ldy #127
        lda (b_work),y
        cmp #2
        bne :+
        jsr base_walk_covered
        bcc :+
        clc
        rts                    ; every pixel has a nearer opaque surface
:
        ldy #46
        lda (b_work),y
        clc
        adc #1
        sta (b_work),y
        iny
        lda (b_work),y
        adc #0
        sta (b_work),y
        ldy #48
        lda (b_work),y
        bne :+
        iny
        lda (b_work),y
        sec
        sbc #1
        sta (b_work),y
        dey
:       lda (b_work),y
        sec
        sbc #1
        sta (b_work),y
        jmp @faces
@far:   ldy #37
        lda (b_work),y
        beq @far_front
        ldy #26
        jmp @child
@far_front:
        ldy #24
        jmp @child
@bad:   sec
        rts

base_walk_emit:
        ldy #127
        lda (b_work),y
        cmp #1
        beq @prepare
        cmp #2
        beq @prepare
        clc
        rts
@prepare:
        jsr base_prepare_face
base_walk_prepared:
        nop
        bcs @done
        ldy #127
        lda (b_work),y
        cmp #2
        beq @draw
        clc
@done:  rts
@draw:  jmp base_draw_prepared

; The front-to-back mask only gains bits. Bytes before cursor44/45 are already
; FF and never need rescanning within this walk. This makes full-view detection
; amortized O(mask bytes + faces), without changing partially visible views.
; C set iff all56*(2*half) chunk pixels are covered. Invalid mask bounds/height
; simply disable this optimization; the caller still owns the raster contract.
base_walk_covered:
        ldy #56
        lda (b_work),y
        cmp #12
        beq @split
        cmp #20
        bne @not_covered
        lda #24
        sta b_b
        lda #1
        bne @size
@split: lda #168
        sta b_b
        lda #0
@size:  sta b_b+1
        ldy #62
        lda (b_work),y
        sta b_ptr
        iny
        lda (b_work),y
        cmp #$60
        bcc @not_covered
        cmp #$80
        bcs @not_covered
        sta b_ptr+1
        clc
        lda b_ptr
        adc b_b
        sta b_a
        lda b_ptr+1
        adc b_b+1
        cmp #$80
        bcc @bounds
        bne @not_covered
        lda b_a
        bne @not_covered
@bounds:
        ldy #44
        lda (b_work),y
        sta b_a
        clc
        adc b_ptr
        sta b_ptr
        iny
        lda (b_work),y
        sta b_a+1
        adc b_ptr+1
        sta b_ptr+1
@byte:  lda b_a+1
        cmp b_b+1
        bcc @read
        bne @covered
        lda b_a
        cmp b_b
        bcs @covered
@read:  ldy #0
        lda (b_ptr),y
        cmp #$FF
        bne @save
        inc b_ptr
        bne :+
        inc b_ptr+1
:       inc b_a
        bne @byte
        inc b_a+1
        jmp @byte
@save:  ldy #44
        lda b_a
        sta (b_work),y
        iny
        lda b_a+1
        sta (b_work),y
@not_covered:
        clc
        rts
@covered:
        sec
        rts

; Current node index40/41 -> complete16-byte record at16..31.
base_walk_read:
        ldy #41
        lda (b_work),y
        sta b_a+1
        ldy #53
        cmp (b_work),y
        bcc @low
        bne @bad
        ldy #40
        lda (b_work),y
        ldy #52
        cmp (b_work),y
        bcs @bad
@low:   ldy #40
        lda (b_work),y
        sta b_a
        ldx #4
@shift: asl b_a
        rol b_a+1
        bcs @bad
        dex
        bne @shift
        ldy #8
        lda b_a
        clc
        adc (b_work),y
        sta b_a
        iny
        lda b_a+1
        adc (b_work),y
        bcs @bad
        sta b_a+1
        cmp #>(BASE_GEOMETRY_BYTES-15)
        bcc @read
        bne @bad
        lda b_a
        cmp #<(BASE_GEOMETRY_BYTES-15)
        bcs @bad
@read:  jsr base_seek
        lda b_work
        clc
        adc #16
        sta b_screen_x
        lda b_work+1
        adc #0
        sta b_screen_x+1
        ldx #16
        jmp base_copy_record
@bad:   sec
        rts

base_walk_plane:
        lda #0
        ldy #32
        .repeat 4
        sta (b_work),y
        iny
        .endrepeat
        ldy #36
        sta (b_work),y
@axis:  ldy #36
        lda (b_work),y
        tay
        lda (b_work),y
        sta b_a
        iny
        lda (b_work),y
        sta b_a+1
        tya
        clc
        adc #15
        tay
        lda (b_work),y
        sta b_b
        iny
        lda (b_work),y
        sta b_b+1
        jsr base_smul16
        ldy #32
        clc
        .repeat 4, I
        lda b_product+I
        adc (b_work),y
        sta (b_work),y
        iny
        .endrepeat
        ldy #36
        lda (b_work),y
        clc
        adc #2
        sta (b_work),y
        cmp #6
        bne @axis
        ; Signed distance<<14, formed without dropping significant sign bits.
        ldy #22
        lda (b_work),y
        sta b_a
        .repeat 6
        asl a
        .endrepeat
        sta b_product+1
        iny
        lda (b_work),y
        sta b_a+1
        .repeat 2
        lda b_a+1
        asl a
        ror b_a+1
        ror b_a
        .endrepeat
        lda b_a
        sta b_product+2
        lda b_a+1
        sta b_product+3
        lda #0
        sta b_product
        ldy #35
        lda (b_work),y
        eor #$80
        sta b_sign
        lda b_product+3
        eor #$80
        cmp b_sign
        bcc @front
        bne @back
        dey
        ldx #2
@compare:
        lda (b_work),y
        cmp b_product,x
        bcc @back
        bne @front
        dey
        dex
        bpl @compare
@front: lda #1
        rts
@back:  lda #0
        rts
