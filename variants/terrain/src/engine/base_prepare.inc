; Face preparation shares the walk block without modifying its first128bytes.
; Additional persistent input:cosQ14 at12,sinQ14 at38,focalQ4 at42,
; vertex stream offset58,vertex count60. Current face index46/count50.
; b_work = raster scratch+144. Caller owns the entire other1KB staging buffer.
; Output:face record128..135,camera XYZ triples136..153,wide XY pairs176..193,
; per-vertex near flags194..196. Scratch154..175. C set rejects malformed data
; or signed camera overflow. C clear may contain near vertices requiring clipping.
; Cache at raster+512:32direct-mapped16-byte entries, ID2/camera6/screen6/flag/pad.
; Call base_cache_clear for every new camera, focal, base or stream descriptor.
.export base_prepare_face, base_cache_clear, base_prepare_miss
base_cache_clear:
        lda b_work
        clc
        adc #$70
        sta b_ptr
        lda b_work+1
        adc #1
        sta b_ptr+1
        ldx #32
@entry: lda #$FF
        ldy #0
        sta (b_ptr),y
        iny
        sta (b_ptr),y
        lda b_ptr
        clc
        adc #16
        sta b_ptr
        bcc :+
        inc b_ptr+1
:       dex
        bne @entry
        rts

base_prepare_face:
        ldy #43
        lda (b_work),y
        cmp #20
        bcc @face
        bne @bad
        dey
        lda (b_work),y
        bne @bad
@face:  ldy #46
        lda (b_work),y
        sta b_a
        iny
        lda (b_work),y
        sta b_a+1
        ldy #50
        jsr base_prepare_id
        bcs @bad
        ldy #10
        lda (b_work),y
        sta b_b
        iny
        lda (b_work),y
        sta b_b+1
        jsr base_prepare_seek
        bcs @bad
        lda b_work
        clc
        adc #128
        sta b_screen_x
        lda b_work+1
        adc #0
        sta b_screen_x+1
        ldx #8
        jsr base_copy_record
        bcs @bad
        ldy #164
        lda #0
        sta (b_work),y
@vertex:
        ldy #164
        lda (b_work),y
        clc
        adc #128
        tay
        lda (b_work),y
        pha
        iny
        lda (b_work),y
        ldy #161
        sta (b_work),y
        dey
        pla
        sta (b_work),y
        jsr base_prepare_point
        bcs @bad
        ldy #164
        lda (b_work),y
        clc
        adc #2
        sta (b_work),y
        cmp #6
        bne @vertex
        clc
        rts
@bad:   sec
        rts

; b_a is an ID, Y points at the corresponding count; keep b_a on return.
base_prepare_id:
        iny
        lda b_a+1
        cmp (b_work),y
        bcc @ok
        bne @bad
        dey
        lda b_a
        cmp (b_work),y
        bcc @ok
@bad:   sec
        rts
@ok:    clc
        rts

; b_a ID,b_b logical stream offset,8-byte stride. Bounds the full record.
base_prepare_seek:
        ldx #3
@bit:   asl b_a
        rol b_a+1
        bcs @bad
        dex
        bne @bit
        lda b_a
        clc
        adc b_b
        sta b_a
        lda b_a+1
        adc b_b+1
        bcs @bad
        sta b_a+1
        cmp #>(BASE_GEOMETRY_BYTES-7)
        bcc @seek
        bne @bad
        lda b_a
        cmp #<(BASE_GEOMETRY_BYTES-7)
        bcs @bad
@seek:  jsr base_seek
        clc
        rts
@bad:   sec
        rts

base_prepare_point:
        ldy #160
        lda (b_work),y
        sta b_a
        iny
        lda (b_work),y
        sta b_a+1
        ldy #60
        jsr base_prepare_id
        bcc :+
        jmp base_prepare_bad
:       ; cache base=work+368; slot=(ID&31)*16.
        lda b_work
        clc
        adc #$70
        sta b_ptr
        lda b_work+1
        adc #1
        sta b_ptr+1
        ldy #160
        lda (b_work),y
        and #16
        .repeat 4
        lsr a
        .endrepeat
        sta b_b
        lda (b_work),y
        and #15
        .repeat 4
        asl a
        .endrepeat
        clc
        adc b_ptr
        sta b_ptr
        lda b_ptr+1
        adc b_b
        sta b_ptr+1
        ldy #166
        lda b_ptr
        sta (b_work),y
        iny
        lda b_ptr+1
        sta (b_work),y
        ldy #0
        lda (b_ptr),y
        ldy #160
        cmp (b_work),y
        bne base_prepare_miss
        ldy #1
        lda (b_ptr),y
        ldy #161
        cmp (b_work),y
        bne base_prepare_miss
        jmp base_publish_point
base_prepare_miss:
        ldy #160
        lda (b_work),y
        sta b_a
        iny
        lda (b_work),y
        sta b_a+1
        ldy #58
        lda (b_work),y
        sta b_b
        iny
        lda (b_work),y
        sta b_b+1
        jsr base_prepare_seek
        bcc :+
        jmp base_prepare_bad
:       lda b_work
        clc
        adc #154
        sta b_screen_x
        lda b_work+1
        adc #0
        sta b_screen_x+1
        ldx #6
        jsr base_copy_record
        bcc :+
        jmp base_prepare_bad
:       jsr base_prepare_input
        lda b_work
        pha
        lda b_work+1
        pha
        lda b_work
        sec
        sbc #144
        sta b_work
        lda b_work+1
        sbc #0
        sta b_work+1
        lda #0
        ldy #24
        .repeat 6
        sta (b_work),y
        iny
        .endrepeat
        jsr base_transform
        bcs @overflow
        jsr base_project_wide
        lda #0
        adc #0
        jmp @flags
@overflow:
        lda #2
@flags: sta b_axis
        pla
        sta b_work+1
        pla
        sta b_work
        lda b_axis
        cmp #2
        bne :+
        jmp base_prepare_bad
:       ldy #166
        lda (b_work),y
        sta b_ptr
        iny
        lda (b_work),y
        sta b_ptr+1
        ; Complete the cache payload before committing its matching ID.
        ldx #0
        ldy #2
@camera:
        lda b_depth,x
        sta (b_ptr),y
        inx
        iny
        cpx #6
        bne @camera
        ldy #14
        lda b_axis
        sta (b_ptr),y
        lda b_ptr
        clc
        adc #8
        sta b_ptr
        bcc :+
        inc b_ptr+1
:       lda b_work
        sec
        sbc #120               ; raster+24
        sta b_screen_x
        lda b_work+1
        sbc #0
        sta b_screen_x+1
        ldy #0
@screen:
        lda (b_screen_x),y
        sta (b_ptr),y
        iny
        cpy #6
        bne @screen
        ldy #166
        lda (b_work),y
        sta b_ptr
        iny
        lda (b_work),y
        sta b_ptr+1
        ldy #160
        lda (b_work),y
        ldy #0
        sta (b_ptr),y
        ldy #161
        lda (b_work),y
        ldy #1
        sta (b_ptr),y

base_publish_point:
        ldy #164
        lda (b_work),y
        sta b_a
        asl a
        clc
        adc b_a
        clc
        adc #136
        clc
        adc b_work
        sta b_screen_x
        lda b_work+1
        adc #0
        sta b_screen_x+1
        lda b_ptr
        clc
        adc #2
        sta b_ptr
        bcc :+
        inc b_ptr+1
:       ldy #0
@camera:
        lda (b_ptr),y
        sta (b_screen_x),y
        iny
        cpy #6
        bne @camera
        lda b_ptr
        clc
        adc #6
        sta b_ptr
        bcc :+
        inc b_ptr+1
:       lda b_screen_x
        clc
        adc #40
        sta b_screen_x
        bcc :+
        inc b_screen_x+1
:       ldy #0
@screen:
        lda (b_ptr),y
        sta (b_screen_x),y
        iny
        cpy #6
        bne @screen
        lda (b_ptr),y          ; cache+14
        pha
        ldy #164
        lda (b_work),y
        lsr a
        clc
        adc #194
        tay
        pla
        sta (b_work),y
        clc
        rts
base_prepare_bad:
        sec
        rts

; Copy source XYZ, camera and coefficients into raster scratch0..15.
base_prepare_input:
        lda b_work
        sec
        sbc #144
        sta b_screen_x
        lda b_work+1
        sbc #0
        sta b_screen_x+1
        lda b_work
        clc
        adc #154
        sta b_ptr
        lda b_work+1
        adc #0
        sta b_ptr+1
        jsr base_prepare_six
        lda b_screen_x
        clc
        adc #6
        sta b_screen_x
        bcc :+
        inc b_screen_x+1
:       lda b_work
        sta b_ptr
        lda b_work+1
        sta b_ptr+1
        jsr base_prepare_six
        lda b_screen_x
        clc
        adc #6
        sta b_screen_x
        bcc :+
        inc b_screen_x+1
:       ldy #12
        lda (b_work),y
        ldy #0
        sta (b_screen_x),y
        ldy #13
        lda (b_work),y
        ldy #1
        sta (b_screen_x),y
        ldy #38
        lda (b_work),y
        ldy #2
        sta (b_screen_x),y
        ldy #39
        lda (b_work),y
        ldy #3
        sta (b_screen_x),y
        ldy #42
        lda (b_work),y
        sta b_focal
        iny
        lda (b_work),y
        sta b_focal+1
        rts
base_prepare_six:
        ldy #0
@byte:  lda (b_ptr),y
        sta (b_screen_x),y
        iny
        cpy #6
        bne @byte
        rts
