; Native prepared face -> clipped polygon -> staging-buffer triangles.
; b_work points to the live walk at raster+144. Walk15=destination stage high,
; 56=half-height,57=row0,62/63=cleared280-byte coverage pointer. Scratch stage
; must be entirely free; native cache occupies raster+512..1023. This layer
; currently checks geometry with colour2, not final source material/shading.
.export base_draw_prepared, base_face_drawn
base_draw_prepared:
        ldy #194
        lda (b_work),y
        iny
        ora (b_work),y
        iny
        ora (b_work),y
        sta b_bank
        ; Copy all camera triples before polygon scratch replaces face outputs.
        lda b_work
        clc
        adc #128
        sta b_ptr
        lda b_work+1
        adc #0
        sta b_ptr+1
        lda b_bank
        bne @camera_start
        ; Cached wide coordinates at walk176 are already polygon48. Do not
        ; repeat projection/near clipping when all three vertices are inside.
        ldy #147
        lda #3
        sta (b_ptr),y
        jmp @metadata
@camera_start:
        ldx #0
@camera:
        txa
        clc
        adc #136
        tay
        lda (b_work),y
        pha
        txa
        clc
        adc #48
        tay
        pla
        sta (b_ptr),y
        inx
        cpx #18
        bne @camera
@metadata:
        ldy #42
        lda (b_work),y
        ldy #144
        sta (b_ptr),y
        ldy #43
        lda (b_work),y
        ldy #145
        sta (b_ptr),y
        ldy #56
        lda (b_work),y
        ldy #146
        sta (b_ptr),y
        lda b_ptr
        sta b_work
        lda b_ptr+1
        sta b_work+1
        lda b_bank
        bne @near
        jsr base_clip_screen_polygon
        jmp @clipped
@near:  jsr base_clip_polygon
@clipped:
        bcc :+
        jmp @bad
:
        ldy #147
        lda (b_work),y
        cmp #3
        bcs :+
        jmp @done
:
        ldy #151
        lda #1
        sta (b_work),y
@fan:
        ; Raster scratch is polygon-272. Walk header is polygon-128.
        lda b_work
        sec
        sbc #16
        sta b_ptr
        lda b_work+1
        sbc #1
        sta b_ptr+1
        lda b_work
        sec
        sbc #128
        sta b_screen_x
        lda b_work+1
        sbc #0
        sta b_screen_x+1
        ldy #15
        lda (b_screen_x),y
        ldy #12
        sta (b_ptr),y
        ldy #56
        lda (b_screen_x),y
        ldy #13
        sta (b_ptr),y
        ldy #57
        lda (b_screen_x),y
        ldy #14
        sta (b_ptr),y
        ldy #15
        lda #2
        sta (b_ptr),y
        ldy #62
        lda (b_screen_x),y
        ldy #44
        sta (b_ptr),y
        ldy #63
        lda (b_screen_x),y
        ldy #45
        sta (b_ptr),y
        iny
        lda #1
        sta (b_ptr),y
        ldy #48
        ldx #0
        jsr base_draw_corner
        ldy #151
        lda (b_work),y
        asl a
        sta b_axis
        asl a
        clc
        adc b_axis
        adc #48
        ldy #157
        sta (b_work),y
        tay
        ldx #4
        jsr base_draw_corner
        ldy #157
        lda (b_work),y
        clc
        adc #6
        tay
        ldx #8
        jsr base_draw_corner
        lda b_ptr
        sta b_work
        lda b_ptr+1
        sta b_work+1
        jsr base_triangle
        ; Raster preserves b_work; all other temporary registers may change.
        lda b_work
        clc
        adc #16
        sta b_work
        lda b_work+1
        adc #1
        sta b_work+1
        ldy #151
        lda (b_work),y
        clc
        adc #1
        sta (b_work),y
        adc #1
        ldy #147
        cmp (b_work),y
        bcs @done
        jmp @fan
@done:  clc
        bcc base_draw_restore
@bad:   sec
base_draw_restore:
        php
        lda b_work
        sec
        sbc #128
        sta b_work
        lda b_work+1
        sbc #0
        sta b_work+1
        plp
base_face_drawn:
        rts

; Source vertex offsetY in polygon, raster XY destination offsetX.
base_draw_corner:
        lda (b_work),y
        sta b_a
        iny
        lda (b_work),y
        sta b_a+1
        iny
        iny
        lda (b_work),y
        sta b_b
        iny
        lda (b_work),y
        sta b_b+1
        ldy #146
        lda (b_work),y
        sta b_depth
        lda #0
        sta b_depth+1
        .repeat 4
        asl b_depth
        rol b_depth+1
        .endrepeat
        txa
        tay
        clc
        lda b_a
        adc #$C0
        sta (b_ptr),y
        iny
        lda b_a+1
        adc #1
        sta (b_ptr),y
        iny
        sec
        lda b_depth
        sbc b_b
        sta (b_ptr),y
        iny
        lda b_depth+1
        sbc b_b+1
        sta (b_ptr),y
        rts
