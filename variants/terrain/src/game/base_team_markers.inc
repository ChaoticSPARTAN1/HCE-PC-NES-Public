; Permanent exterior base emblems use existing flag art and team sprite ramps.
; First-person weapon and reticle have already reserved their OAM entries.
.importzp v_stage_hi
.export base_team_markers,base_team_markers_done
base_team_markers:
        lda map_id
        cmp #10
        bne base_team_markers_done
        ldx ov_cam
        lda rad_on,x            ; radial art owns the pickup CHR page
        bne base_team_markers_done
        lda #$A8
        sta ptr2
        lda v_stage_hi
        eor #4
        clc
        adc #3
        sta ptr2+1
        lda #0
        sta ci
@marker:
        ldy #0
        lda (ptr2),y
        cmp #$FF
        beq @next
        sta ax
        iny
        lda (ptr2),y
        cmp pk_lim              ; keep the icon above the pickup page switch
        bcs @next
        sta ay
        iny
        lda (ptr2),y
        sta mpal
        lda #0
        sta ax+1
        sta ay+1
        lda pickup_table+ITEM_FLAG*2
        sta ptr1
        lda pickup_table+ITEM_FLAG*2+1
        sta ptr1+1
        jsr emit
@next:  clc
        lda ptr2
        adc #3
        sta ptr2
        inc ci
        lda ci
        cmp #2
        bne @marker
        lda #$FF
        sta mpal
base_team_markers_done:
        rts
