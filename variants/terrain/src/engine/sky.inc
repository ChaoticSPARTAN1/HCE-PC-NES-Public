SKY_RENDER_BANK = 47
.export SKY_RENDER_BANK
; Distant world-aligned ring. Only wholly empty 16x16 sky quadrants may use
; its palette, so map walls, base shading and the ground keep their colours.
; No world/weapon OAM slots or additional CHR pages are consumed.
.importzp mode, map_id
.export sky_camera
.segment "WBSS"
sky_camera: .res 2
.segment "BANK47"
render_skies:
        lda #0
        sta tmp7             ; camera index
@view:  ldx tmp7
        lda sky_camera,x
        sta tmp0
        lda #0
        sta tmp2             ; staging row offset
        lda #4
        sta tmp3             ; top sky nametable row
        lda #10
        sta tmp4             ; sky tile rows
        lda mode
        cmp #2
        bne @single
        lda #6
        sta tmp4
        lda #2
        sta tmp3
        lda tmp7
        beq @single
        lda #12
        sta tmp2
        lda #16
        sta tmp3
@single:
        lda #0
        sta tmp1             ; 16px column within the view
@column:
        lda tmp1
        asl a
        clc
        adc tmp1
        adc tmp0
        sec
        sbc #19
        tax
        lda sky_ring_row,x
        cmp #$FF
        beq @next
        ldx mode
        cpx #2
        bne :+
        lsr a
:       sta tmp5
        and #$FE
        sta m_lo             ; first tile row of the quadrant
        clc
        adc tmp2
        sta m_b
        ; Each column in staging contains 32 rows. View begins at column 2.
        lda tmp1
        clc
        adc #1
        asl a
        pha
        lsr a
        lsr a
        lsr a
        clc
        adc v_stage_hi
        sta ptr0+1
        sta ptr1+1
        pla
        and #7
        .repeat 5
        asl a
        .endrepeat
        sta ptr0
        clc
        adc #32
        sta ptr1
        bcc :+
        inc ptr1+1
:       ldy m_b
        lda (ptr0),y
        and (ptr1),y
        cmp #$55
        bne @next            ; AND alone is insufficient: check each exact tile
        lda (ptr0),y
        cmp #$55
        bne @next
        lda (ptr1),y
        cmp #$55
        bne @next
        iny
        lda (ptr0),y
        cmp #$55
        bne @next
        lda (ptr1),y
        cmp #$55
        bne @next
        ; Ring: pale upper face, shaded lower face, faded into the map sky.
        lda tmp5
        clc
        adc tmp2
        tay
        lda #$FA
        sta (ptr0),y
        sta (ptr1),y
        jsr sky_ring_attr
@next:  inc tmp1
        lda tmp1
        cmp #14
        beq @done
        jmp @column
@done:  inc tmp7
        lda tmp7
        cmp mode
        bcs @return
        jmp @view
@return:rts

sky_ring_attr:
        lda tmp3
        clc
        adc m_lo
        sta m_a              ; nametable row
        and #2
        sta m_hi             ; quadrant row * 2
        lda tmp1
        clc
        adc #1               ; screen quadrant column (border is quadrant 0)
        pha
        and #1
        ora m_hi
        tax
        lda sky_attr_mask,x
        sta m_hi
        pla
        lsr a
        sta m_b
        lda m_a
        lsr a
        lsr a
        asl a
        asl a
        asl a
        clc
        adc m_b
        adc #$C0
        sta ptr2
        lda v_stage_hi
        adc #3
        sta ptr2+1
        ldy #0
        lda (ptr2),y
        and sky_attr_keep,x
        sta m_a
        ldx map_id
        lda sky_map_hue,x
        beq :+
        lda m_a
        ora m_hi
        sta m_a
:       lda m_a
        sta (ptr2),y
        lda v_stage_hi
        and #4
        lsr a
        lsr a
        tax
        lda #1
        sta attr_dirty,x
        rts

sky_attr_mask: .byte $02,$08,$20,$80
sky_attr_keep: .byte $FD,$F7,$DF,$7F
sky_map_hue: .byte 1,0,1,0,0,1,0,0,0,0,1,0,1,1,1,0,0,1,1
sky_ring_row:
        .repeat 256, I
        .if I < 32
        .byte 1+((I*I)>>7)
        .elseif I > 224
        .byte 1+(((256-I)*(256-I))>>7)
        .else
        .byte $FF
        .endif
        .endrepeat
