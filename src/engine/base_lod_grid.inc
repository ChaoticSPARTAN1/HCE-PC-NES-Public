; Temporary visual-only wall filtering. Both stages must be free. The original
; wall IDs and first-pass sprite ray heights are restored before game logic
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
        jsr base_lod_save_pose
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

; The camera remains fixed through both ray passes and the exterior draw.
; Cache depth/lateral, frame and eligibility at otherstage+942 (two6B slots).
base_lod_pose_pointer:
        ldy #10
        lda (b_work),y
        asl a
        sta b_a
        asl a
        clc
        adc b_a
        clc
        adc #$AE
        sta b_screen_x
        lda v_stage_hi
        eor #4
        clc
        adc #3
        sta b_screen_x+1
        rts
base_lod_save_pose:
        jsr base_lod_pose_pointer
        ldx #0
@copy:  txa
        clc
        adc #4
        tay
        lda (b_work),y
        pha
        txa
        tay
        pla
        sta (b_screen_x),y
        inx
        cpx #4
        bne @copy
        ldy #58
        lda (b_work),y
        ldy #4
        sta (b_screen_x),y
        ldy #51
        lda (b_work),y
        ldy #5
        sta (b_screen_x),y
        rts
base_lod_cached_pose:
        jsr base_lod_pose_pointer
        ldy #5
        lda (b_screen_x),y
        bne :+
        sec
        rts
:       ldx #0
@copy:  txa
        tay
        lda (b_screen_x),y
        pha
        txa
        clc
        adc #4
        tay
        pla
        sta (b_work),y
        inx
        cpx #4
        bne @copy
        ldy #4
        lda (b_screen_x),y
        ldy #58
        sta (b_work),y
        clc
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

; A=1 filter,0 restore. The reserved E1..EF cells retain their wall IDs
; while the DDA skips them. Match simulation is stopped and both staging
; buffers are free for this whole interval; NMI input/audio never use the grid.
; This removes the 128-cell copy-cache limit on each source structure's layout.
; The producer rejects E0..EF; hill/teleporter cells remain untouched.
base_lod_grid_rect:
        pha
        jsr base_lod_pose_pointer
        ldy #5
        lda (b_screen_x),y
        bne :+
        pla
        rts                    ; an interior/near fallback never filtered cells
:       pla
        sta b_bank             ; filter/restore operation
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
; work18..21 = x,y,width,height. Rectangles are source-specific and bounded
; by the 64x64 grid, rather than by an assumed shared building footprint.
base_lod_filter_rect:
        ldy #20
        lda (b_work),y
        beq @invalid
        cmp #65
        bcs @invalid
        sta b_focal
        iny
        lda (b_work),y
        beq @invalid
        cmp #65
        bcs @invalid
        sta b_focal+1
        ldy #18
        lda (b_work),y
        cmp #64
        bcs @invalid
        clc
        adc b_focal
        cmp #65
        bcs @invalid
        iny
        lda (b_work),y
        cmp #64
        bcs @invalid
        clc
        adc b_focal+1
        cmp #65
        bcc @valid
@invalid:
        sec
        jmp base_lod_filter_rect_done
@valid: ldy #19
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
        lda b_bank
        beq @restore_row
@hide_row:
        ldy #0
@hide_cell:
        lda (b_ptr),y
        beq @hide_next
        cmp #16
        bcs @hide_next          ; preserve hills, teleporters and open cells
        tax
        lda map_styles,x
        and #1
        beq @hide_next
        txa
        ora #$E0
        sta (b_ptr),y
@hide_next:
        iny
        cpy b_focal
        bne @hide_cell
        clc
        lda b_ptr
        adc #64
        sta b_ptr
        bcc :+
        inc b_ptr+1
:       dec b_focal+1
        bne @hide_row
        clc
        jmp base_lod_filter_rect_done
@restore_row:
        ldy #0
@restore_cell:
        lda (b_ptr),y
        cmp #$E1
        bcc @restore_next
        cmp #$F0
        bcs @restore_next
        and #15
        sta (b_ptr),y
@restore_next:
        iny
        cpy b_focal
        bne @restore_cell
        clc
        lda b_ptr
        adc #64
        sta b_ptr
        bcc :+
        inc b_ptr+1
:       dec b_focal+1
        bne @restore_row
        clc
base_lod_filter_rect_done:
        rts
.export base_lod_filter_rect,base_lod_filter_rect_done
base_lod_rects:
        .byte BASE_LOD_0_RECT_X,BASE_LOD_0_RECT_Y,BASE_LOD_0_RECT_W,BASE_LOD_0_RECT_H
        .byte BASE_LOD_1_RECT_X,BASE_LOD_1_RECT_Y,BASE_LOD_1_RECT_W,BASE_LOD_1_RECT_H
