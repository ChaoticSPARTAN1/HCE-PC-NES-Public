; Temporary visual-only wall filtering. Both stages must be free. The original
; grid bytes and first-pass sprite ray heights are restored before game logic
; or OAM continue. Only metal-style walls in bounded source base rectangles can
; be filtered, and only while the camera is eligible for the exterior LOD.
.import ray_hh,map_styles
.export base_lod_hide_grid,base_lod_restore_grid,base_lod_grid_restored
base_lod_hide_grid:
        jsr base_lod_game_workspace
        lda v_stage_hi
        eor #4
        clc
        adc #3
        sta b_screen_x+1
        lda #0
        sta b_screen_x
        ldx #0
@hh:    txa
        tay
        lda ray_hh,x
        sta (b_screen_x),y
        inx
        cpx #56
        bne @hh
        ldy #3
        lda cam_ang
        sta (b_work),y
        ldy #11
        lda cam_frac
        sta (b_work),y
        iny
        lda cam_x
        sta (b_work),y
        iny
        lda cam_x+1
        sta (b_work),y
        iny
        lda cam_y
        sta (b_work),y
        iny
        lda cam_y+1
        sta (b_work),y
        ldy #10
        lda #0
        sta (b_work),y
@base:  jsr base_lod_world_pose
        lda #0
        adc #0
        eor #1                 ; eligible(Cclear)->1; fallback(Cset)->0
        ldy #51
        sta (b_work),y
        lda #1
        jsr base_lod_grid_rect
        ldy #10
        lda (b_work),y
        clc
        adc #1
        sta (b_work),y
        cmp #2
        bne @base
        rts

base_lod_restore_grid:
        jsr base_lod_game_workspace
        lda #$70
        sta b_screen_x
        lda v_stage_hi
        eor #4
        clc
        adc #3
        sta b_screen_x+1
        ldx #0
@visual_hh:
        txa
        tay
        lda ray_hh,x
        sta (b_screen_x),y      ; otherstage+880: filtered visual wall heights
        inx
        cpx #56
        bne @visual_hh
        ldy #10
        lda #0
        sta (b_work),y
@base:  lda #0
        jsr base_lod_grid_rect
        ldy #10
        lda (b_work),y
        clc
        adc #1
        sta (b_work),y
        cmp #2
        bne @base
        lda v_stage_hi
        eor #4
        clc
        adc #3
        sta b_screen_x+1
        lda #0
        sta b_screen_x
        ldx #0
@hh:    txa
        tay
        lda (b_screen_x),y
        sta ray_hh,x
        inx
        cpx #56
        bne @hh
base_lod_grid_restored:
        rts

; A=1 save/filter,0 restore. Work10baseID,51eligibility. Scratch18..25.
base_lod_grid_rect:
        ldy #24
        sta (b_work),y
        ldy #10
        lda (b_work),y
        .repeat 7
        asl a
        .endrepeat
        sta b_screen_x
        lda v_stage_hi
        eor #4
        sta b_screen_x+1        ; blue cache0..127,red128..255
        ldy #10
        lda (b_work),y
        asl a
        asl a
        tax
        ldy #18
        .repeat 4
        lda base_lod_rects,x
        sta (b_work),y
        inx
        iny
        .endrepeat
        ldy #19
        lda (b_work),y
        ldy #23
        sta (b_work),y
@row:   ldy #23
        lda (b_work),y
        lsr a
        lsr a
        clc
        adc #$68
        sta b_ptr+1
        lda (b_work),y
        and #3
        .repeat 6
        asl a
        .endrepeat
        ldy #18
        clc
        adc (b_work),y
        sta b_ptr
        ldy #22
        lda #0
        sta (b_work),y
@cell:  ldy #24
        lda (b_work),y
        beq @restore
        ldy #22
        lda (b_work),y
        tay
        lda (b_ptr),y
        sta (b_screen_x),y
        beq @advance
        cmp #16
        bcs @advance
        tax
        lda map_styles,x
        and #1
        beq @advance
        ldy #51
        lda (b_work),y
        beq @advance
        ldy #22
        lda (b_work),y
        tay
        lda #0
        sta (b_ptr),y
        beq @advance
@restore:
        ldy #22
        lda (b_work),y
        tay
        lda (b_screen_x),y
        sta (b_ptr),y
@advance:
        ldy #22
        lda (b_work),y
        clc
        adc #1
        sta (b_work),y
        ldy #20
        cmp (b_work),y
        bne @cell
        lda b_screen_x
        clc
        adc (b_work),y
        sta b_screen_x
        bcc :+
        inc b_screen_x+1
:       ldy #23
        lda (b_work),y
        clc
        adc #1
        sta (b_work),y
        ldy #19
        sec
        sbc (b_work),y
        ldy #21
        cmp (b_work),y
        jne @row
        rts
base_lod_rects:
        .byte BASE_LOD_0_RECT_X,BASE_LOD_0_RECT_Y,BASE_LOD_0_RECT_W,BASE_LOD_0_RECT_H
        .byte BASE_LOD_1_RECT_X,BASE_LOD_1_RECT_Y,BASE_LOD_1_RECT_W,BASE_LOD_1_RECT_H
