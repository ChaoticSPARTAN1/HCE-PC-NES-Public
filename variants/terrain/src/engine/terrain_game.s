; Streaming native heightfield renderer. Copied identically to PRG35..46.
; Four columns of colour samples replace Classic's temporary ray arrays.
; Persistent actors, collision, flow fields, staging buffers and saves stay put.
.ifdef TERRAIN_GAME
.include "../core/defs.inc"
.include "../core/engine.inc"
.importzp cam_x,cam_y,cam_ang,cam_frac,cam_zoom,v_half,v_row0,v_stage_hi,v_view
.importzp ang_hi,ray_i,ang,ddx,ddy,sdx,sdy,dcx,dcy,rowp,dist,colptr,colptr2
.importzp v_hr,sub_d,ytop,ybot,tkl,tkr,fl,fr,wwl,wwr,cl
.import ray_w,ray_f,attr_dirty,uf_farcall,terrain_game_yield
.import mul8
.import terrain_camera_query
.export terrain_game_view,terrain_game_kernel_end,terrain_game_done,terrain_game_group_done
.export terrain_quality
.export terrain_depth
.segment "BSS"
terrain_quality: .res 1
.segment "BANK35"
tr_eye_x=sdx
tr_eye_y=sdy
tr_eye_h=ang_hi
tr_ray_x=dcx
tr_ray_y=dcy
tr_dx=ddx
tr_dy=ddy
tr_ptr=rowp
tr_project=dist
tr_pixel=colptr
tr_stage=colptr2
tr_height=ybot
tr_limit=ytop
tr_step=sub_d
tr_group=cl
tr_lane=tkl
tr_row=fr
tr_pal=fl
tr_quality=wwl
tr_stride=wwr
tr_rays=ray_w
tr_pixels=ray_f
terrain_depth=ray_w
tr_depth=colptr2
tr_block=ray_w+208                ; four vectors, components in four-byte planes
tr_center=ray_w+200               ; scoped fan centre, signed X/Y words
tr_weight=ray_w+204
tr_first=tkr
tr_component=ray_i
ts_record=ray_w+160              ; span count, then up to three four-byte intervals
ts_col=ray_w+173
ts_row=ray_w+174
ts_payload=ray_w+175
ts_coarse_dx=ray_w+176
ts_coarse_dy=ray_w+178
ts_end_x=ray_w+180
ts_end_y=ray_w+182
ts_distance=ray_w+184
ts_span=ray_w+185
ts_top=ray_w+186
ts_bottom=ray_w+187
ts_colour=ray_w+188
ts_coarse=ray_w+189
ts_micro=ray_w+190
ts_base=ray_w+191
ts_clip=ray_w+192
ts_surface=ray_w+205
UF_DST=$C6

terrain_game_view:
        lda terrain_quality
        sta tr_quality
        tax
        lda tr_strides,x
        sta tr_stride
        lda v_half
        asl a
        sta tr_height
        lda cam_x
        asl a
        sta tr_eye_x
        lda cam_x+1
        rol a
        sta tr_eye_x+1
        lda cam_y
        asl a
        sta tr_eye_y
        lda cam_y+1
        rol a
        sta tr_eye_y+1
        lda #<terrain_camera_query
        sta UF_DST
        lda #>terrain_camera_query
        sta UF_DST+1
        lda #0
        jsr uf_farcall
        clc
        adc #TR_EYE_HEIGHT         ; source multiplayer biped camera, quantized locally
        sta tr_eye_h
        jsr tr_setup_rays
        lda v_view
        bne @attributes_ready
        lda #0
        sta ptr0
        lda v_stage_hi
        sta ptr0+1
        ldy #63
        lda #0
@clear_attributes:
        sta (ptr0),y
        dey
        bpl @clear_attributes
@attributes_ready:
        lda #0
        sta tr_group
terrain_game_group:
        lda tr_group
        asl a
        asl a
        jsr tr_load_rays
        jsr tr_zoom_rays
        lda #0
        sta tr_lane
@lane:
        lda tr_lane
        asl a
        asl a
        asl a
        sta tr_pixel
        asl a
        asl a
        clc
        adc tr_pixel
        sta tmp7
        clc
        adc #<tr_pixels
        sta tr_pixel
        lda #>tr_pixels
        adc #0
        sta tr_pixel+1
        lda tmp7
        clc
        adc #<terrain_depth
        sta tr_depth
        lda #>terrain_depth
        adc #0
        sta tr_depth+1
        lda #0
        ldy tr_height
        dey
@sky:
        sta (tr_pixel),y
        lda #255
        sta (tr_depth),y
        lda #0
        dey
        bpl @sky
        lda tr_lane
        tax
        lda tr_block,x
        sta tr_dx
        lda tr_block+4,x
        sta tr_dx+1
        lda tr_block+8,x
        sta tr_dy
        lda tr_block+12,x
        sta tr_dy+1
        lda tr_eye_x
        sta tr_ray_x
        lda tr_eye_x+1
        sta tr_ray_x+1
        lda tr_eye_y
        sta tr_ray_y
        lda tr_eye_y+1
        sta tr_ray_y+1
        lda tr_height
        sta tr_limit
        lda #0
        sta tr_step
@sample:
        clc
        lda tr_ray_x
        adc tr_dx
        sta tr_ray_x
        lda tr_ray_x+1
        adc tr_dx+1
        sta tr_ray_x+1
        clc
        lda tr_ray_y
        adc tr_dy
        sta tr_ray_y
        lda tr_ray_y+1
        adc tr_dy+1
        sta tr_ray_y+1
        ora tr_ray_x+1
        bpl :+
        jmp @column_done
:
        lda tr_ray_y+1
        lsr a
        lsr a
        lsr a
        lsr a
        lsr a
        clc
        adc #36
        jsr tr_bank
        lda tr_ray_y+1
        and #31
        lsr a
        clc
        adc #$A8
        sta tr_ptr+1
        lda tr_ray_y+1
        and #1
        lsr a
        ror a
        ora tr_ray_x+1
        sta tr_ptr
        ldy #0
        lda (tr_ptr),y
        cmp #255
        bne :+
        jmp @next_sample
:
        sta tmp4
        lda tr_eye_h
        sec
        sbc tmp4
        bcc @negative
        bpl @delta
        lda #40
        bne @projected
@negative:
        bmi @delta
        lda #0
        beq @projected
@delta:
        eor #$80
        pha
        lda tr_step
        cmp #24
        bcc @first_projection
        sbc #24
        clc
        adc #$A8
        sta tr_project+1
        lda #41
        bne @projection_bank
@first_projection:
        clc
        adc #$A8
        sta tr_project+1
        lda #40
@projection_bank:
        jsr tr_bank
        lda #0
        sta tr_project
        pla
        tay
        lda (tr_project),y
@projected:
        jsr tr_zoom_height
        clc
        adc v_half
        sec
        sbc #20
        bcs :+
        lda #0
:       cmp tr_limit
        bcs @next_sample
        sta tmp5
        lda tr_ray_y+1
        lsr a
        lsr a
        lsr a
        lsr a
        lsr a
        clc
        adc #36
        jsr tr_bank
        lda tr_ray_y+1
        and #31
        lsr a
        lsr a
        clc
        adc #$B8
        sta tr_ptr+1
        lda tr_ray_y+1
        and #3
        lsr a
        ror a
        ror a
        sta tmp4
        lda tr_ray_x+1
        lsr a
        ora tmp4
        sta tr_ptr
        ldy #0
        lda (tr_ptr),y
        ldx tr_ray_x+1
        txa
        lsr a
        lda (tr_ptr),y
        bcc :+
        lsr a
        lsr a
        lsr a
        lsr a
:       and #15
        sta tmp7
        lda tr_step
        cmp #31
        beq @last_depth
        asl a
        asl a
        asl a
        clc
        adc #8
        bne @depth_ready
@last_depth:
        lda #254
@depth_ready:
        sta tmp6
        ldy tr_limit
        dey
@span:
        lda tmp7
        sta (tr_pixel),y
        lda tmp6
        sta (tr_depth),y
        dey
        bmi @span_done
        cpy tmp5
        bcs @span
@span_done:
        lda tmp5
        sta tr_limit
        beq @column_done
@next_sample:
        inc tr_step
        lda tr_step
        cmp #32
        beq @column_done
        jmp @sample
@column_done:
        lda tr_stride
        sta tmp6
        sec
        sbc #1
        sta tmp7
        beq @lane_done
@clone:
        ldy tr_height
        dey
@clone_pixel:
        lda (tr_pixel),y
        pha
        lda (tr_depth),y
        pha
        tya
        clc
        adc #40
        tay
        pla
        sta (tr_depth),y
        pla
        sta (tr_pixel),y
        tya
        sec
        sbc #40
        tay
        dey
        bpl @clone_pixel
        clc
        lda tr_pixel
        adc #40
        sta tr_pixel
        bcc :+
        inc tr_pixel+1
:       clc
        lda tr_depth
        adc #40
        sta tr_depth
        bcc :+
        inc tr_depth+1
:       dec tmp7
        bne @clone
@lane_done:
        lda tr_lane
        clc
        adc tmp6
        sta tr_lane
        cmp #4
        beq @encode
        jmp @lane
@encode:
        lda #<tr_structures
        sta UF_DST
        lda #>tr_structures
        sta UF_DST+1
        lda #0
        jsr uf_farcall
        lda #<tr_encode
        sta UF_DST
        lda #>tr_encode
        sta UF_DST+1
        lda #0
        jsr uf_farcall
terrain_game_group_done:
        lda #<terrain_game_yield
        sta UF_DST
        lda #>terrain_game_yield
        sta UF_DST+1
        lda #0
        jsr uf_farcall
        inc tr_group
        lda tr_group
        cmp #14
        beq terrain_game_done
        jmp terrain_game_group
terrain_game_done:
        lda v_stage_hi
        and #4
        lsr a
        lsr a
        tax
        lda #1
        sta attr_dirty,x
        rts

tr_bank:
        pha
        lda #PRG_MODE | R_PRG_A000
        sta bank_select_shadow
        sta MMC3_SELECT
        pla
        sta cur_bank_a000
        sta MMC3_DATA
        rts

; Interpolate between 64 mathematical heading anchors, using the game's finer
; angle/fraction. Then narrow the fan around its centre for 2x / 8x scopes.
; The camera position and source field remain live, not captured camera frames.
tr_setup_rays:
        lda cam_ang
        and #3
        asl a
        asl a
        asl a
        asl a
        asl a
        asl a
        sta tr_weight
        lda cam_frac
        lsr a
        lsr a
        ora tr_weight
        sta tr_weight
        lda cam_zoom
        bne :+
        rts
:       lda #27
        jsr tr_load_rays
        .repeat 2,C
        clc
        lda tr_block+C*8
        adc tr_block+C*8+1
        sta tr_center+C*2
        lda tr_block+C*8+4
        adc tr_block+C*8+5
        cmp #128
        ror a
        sta tr_center+C*2+1
        ror tr_center+C*2
        .endrepeat
        rts

; A = first source fan column. Read only four vectors; the rest of the old
; 224-byte fan cache is now the block's 160-byte depth buffer.
tr_load_rays:
        sta tr_first
        lda cam_ang
        lsr a
        lsr a
        tax
        lda tr_ray_lo,x
        sta tr_ptr
        lda tr_ray_hi,x
        sta tr_ptr+1
        lda tr_ray_banks,x
        jsr tr_bank
        lda #0
        sta tr_component
@plane:
        ldx tr_component
        lda tr_source_offsets,x
        clc
        adc tr_first
        tay
        txa
        asl a
        asl a
        tax
        .repeat 4
        lda (tr_ptr),y
        sta tr_block,x
        iny
        inx
        .endrepeat
        inc tr_component
        lda tr_component
        cmp #4
        bne @plane
        lda tr_weight
        bne :+
        rts
:
        lda cam_ang
        lsr a
        lsr a
        clc
        adc #1
        and #63
        tax
        lda tr_ray_lo,x
        sta tr_ptr
        lda tr_ray_hi,x
        sta tr_ptr+1
        lda tr_ray_banks,x
        jsr tr_bank
        lda #0
        sta tr_lane
tr_adjust_interpolate:
        .repeat 2,C
        lda tr_lane
        clc
        adc tr_first
        clc
        adc #C*112
        tay
        lda (tr_ptr),y
        ldy tr_lane
        sec
        sbc tr_block+C*8,y       ; adjacent heading deltas fit signed 8 bits
        sta tmp5
        bpl :+
        eor #255
        clc
        adc #1
:       ldy tr_weight
        jsr mul8
        lda m_lo
        cmp #128
        lda m_hi
        adc #0                    ; round magnitude to nearest ray subcell
        sta tmp4
        ldx #0
        stx tmp6
        lda tmp4
        beq .ident(.sprintf("tr_interp_apply_%d",C))
        bit tmp5
        bpl .ident(.sprintf("tr_interp_apply_%d",C))
        eor #255
        clc
        adc #1
        ldx #255
        stx tmp6
.ident(.sprintf("tr_interp_apply_%d",C)):
        ldy tr_lane
        clc
        adc tr_block+C*8,y
        sta tr_block+C*8,y
        lda tr_block+C*8+4,y
        adc tmp6
        sta tr_block+C*8+4,y
        .endrepeat
        inc tr_lane
        lda tr_lane
        cmp #4
        bne :+
        rts
:
        jmp tr_adjust_interpolate
tr_zoom_rays:
        lda cam_zoom
        bne :+
        jmp tr_adjust_done
:
        sta tr_step
        .repeat 2,C
        lda tr_center+C*2
        sta tr_project
        lda tr_center+C*2+1
        sta tr_project+1
        ldy #0
.ident(.sprintf("tr_zoom_column_%d",C)):
        sec
        lda tr_block+C*8,y
        sbc tr_project
        sta tmp0
        lda tr_block+C*8+4,y
        sbc tr_project+1
        sta tmp1
        ldx tr_step
.ident(.sprintf("tr_zoom_shift_%d",C)):
        lda tmp1
        cmp #128
        ror a
        sta tmp1
        ror tmp0
        dex
        bne .ident(.sprintf("tr_zoom_shift_%d",C))
        clc
        lda tmp0
        adc tr_project
        sta tr_block+C*8,y
        lda tmp1
        adc tr_project+1
        sta tr_block+C*8+4,y
        iny
        cpy #4
        bne .ident(.sprintf("tr_zoom_column_%d",C))
        .endrepeat
tr_adjust_done:
        rts
tr_source_offsets: .byte 0,56,112,168

; Resident helpers run unchanged while R7 selects source slabs or projection.
tr_structure_column:
        lda ts_row
        asl a
        tay
        lda $A800,y
        clc
        adc ts_payload
        sta tr_ptr
        lda $A801,y
        adc #$A8
        sta tr_ptr+1
        lda ts_col
        asl a
        tay
        lda (tr_ptr),y
        sta tmp1
        iny
        lda (tr_ptr),y
        sta tmp2
        lsr a
        lsr a
        lsr a
        lsr a
        lsr a
        sta ts_record
        beq @done
        asl a
        asl a
        tax
        lda tmp1
        sta tr_ptr
        lda tmp2
        and #31
        ora #$A0
        sta tr_ptr+1
        ldy #0
@copy:
        lda (tr_ptr),y
        sta ts_record+1,y
        iny
        dex
        bne @copy
@done:  lda ts_record
        beq :+
        jmp ts_paint_column
:       rts

; ts_surface = source height; ts_distance = quarter-field forward distance.
tr_project_z:
        lda ts_surface
        sta tmp4
        lda tr_eye_h
        sec
        sbc tmp4
        bcc @negative
        bpl @delta
        lda #40
        bne @result
@negative:
        bmi @delta
        lda #0
        beq @result
@delta:
        eor #128
        pha
        lda ts_distance
        cmp #32
        bcs @far
        cmp #17
        bcs @second_near
        sec
        sbc #1
        clc
        adc #$B0
        sta tr_project+1
        lda #41
        bne @map
@second_near:
        sbc #17
        clc
        adc #$B1
        sta tr_project+1
        lda #45
        bne @map
@far:
        lsr a
        lsr a
        lsr a
        sec
        sbc #1
        cmp #24
        bcc @first_far
        sbc #24
        clc
        adc #$A8
        sta tr_project+1
        lda #41
        bne @map
@first_far:
        clc
        adc #$A8
        sta tr_project+1
        lda #40
@map:   jsr tr_bank
        lda #0
        sta tr_project
        pla
        tay
        lda (tr_project),y
@result:
        jsr tr_zoom_height
        clc
        adc v_half
        sec
        sbc #20
        bcs :+
        lda #0
:       cmp tr_height
        bcc :+
        lda tr_height
:       rts

; Magnify the signed row offset around the 20-row optical centre. Normal
; projection is already clipped to 0..40; zoom cannot bring a clipped sample
; back into view. The 8x interior has just five representable source rows.
tr_zoom_height:
        ldx cam_zoom
        beq @done
        cpx #1
        beq @twice
        cmp #18
        bcc @zero
        cmp #23
        bcs @forty
        sec
        sbc #18
        asl a
        asl a
        asl a
        clc
        adc #4
        rts
@twice:
        asl a
        sec
        sbc #20
        bcc @zero
        cmp #41
        bcs @forty
@done: rts
@zero: lda #0
        rts
@forty:lda #40
        rts

.include "terrain_game_tables.inc"
; Paint before returning to BANK00. Projection can change R7 directly because
; this code is identical in every data bank, avoiding two far calls per slab.
ts_paint_column:
        lda #0
        sta ts_span
ts_span_loop:
        lda ts_span
        asl a
        asl a
        tax
        lda tr_eye_h
        cmp ts_record+1,x
        bcc @underside
        beq @underside
        lda ts_record+4,x
        bne @colour
@underside:
        lda ts_record+3,x
@colour:
        sta ts_colour
        lda ts_record+2,x
        sta ts_surface
        jsr tr_project_z
        sta ts_top
        lda ts_span
        asl a
        asl a
        tax
        lda ts_record+1,x
        sta ts_surface
        jsr tr_project_z
        sta ts_bottom
        cmp ts_top
        bcc @next
        beq @next
        ldy ts_top
@pixel:
        lda ts_distance
        cmp (tr_depth),y
        bcc @write
        beq @write
        bcs @skip
@write: sta (tr_depth),y
        lda ts_colour
        sta (tr_pixel),y
@skip:  iny
        cpy ts_bottom
        bcc @pixel
@next:  inc ts_span
        lda ts_span
        cmp ts_record
        beq :+
        jmp ts_span_loop
:       rts
.include "../game/terrain_query.inc"
terrain_game_kernel_end:
.assert terrain_game_kernel_end-terrain_game_view <= $800,error,"terrain kernel exceeds replicated 2 KiB window"

.segment "BANK00"
tr_encode:
        lda #0
        sta tr_row
tr_encode_quad:
        lda #0
        sta tmp0
        sta tmp1
        sta tmp2
        sta tmp3
        ldy tr_row
        lda tr_stride
        cmp #1
        beq @detail_histogram
        .repeat 4,R
        lda tr_pixels+R,y
        tax
        lda tr_families,x
        tax
        inc tmp0,x
        .endrepeat
        lda tr_stride
        cmp #4
        bne :+
        jmp @histogram_done
:
        .repeat 4,R
        lda tr_pixels+80+R,y
        tax
        lda tr_families,x
        tax
        inc tmp0,x
        .endrepeat
        jmp @histogram_done
@detail_histogram:
        .repeat 4,C
        .repeat 4,R
        lda tr_pixels+C*40+R,y
        tax
        lda tr_families,x
        tax
        inc tmp0,x
        .endrepeat
        .endrepeat
@histogram_done:
        ldx #0
        stx tr_pal
        lda tmp0
@dominant:
        cmp tmp0,x
        bcs :+
        lda tmp0,x
        stx tr_pal
:       inx
        cpx #4
        bne @dominant
        lda tr_pal
        asl a
        asl a
        asl a
        asl a
        sta tmp5
        ; palette quadrant: view starts on an aligned 16-pixel boundary.
        lda tr_row
        lsr a
        lsr a
        sta tmp4
        lda v_half
        cmp #20
        lda #2
        bcs :+
        lda #1
        ldx v_view
        beq :+
        lda #8
:       clc
        adc tmp4
        pha
        and #1
        asl a
        asl a
        sta tmp6
        pla
        lsr a
        asl a
        asl a
        asl a
        sta tmp4
        lda tr_group
        clc
        adc #1
        pha
        and #1
        asl a
        ora tmp6
        sta tmp6
        pla
        lsr a
        ora tmp4
        tay
        lda #0
        sta ptr0
        lda v_stage_hi
        sta ptr0+1
        lda #3
        ldx tmp6
        beq @mask_done
@mask:  asl a
        dex
        bne @mask
@mask_done:
        eor #255
        and (ptr0),y
        sta tmp4
        lda tr_pal
        ldx tmp6
        beq @pal_done
@pal:  asl a
        dex
        bne @pal
@pal_done:
        ora tmp4
        sta (ptr0),y
        .repeat 2,C
        ; staging column for this half of the 16-pixel block.
        lda tr_group
        asl a
        clc
        adc #2+C
        pha
        lsr a
        lsr a
        lsr a
        clc
        adc v_stage_hi
        sta tr_stage+1
        pla
        and #7
        asl a
        asl a
        asl a
        asl a
        asl a
        sta tr_stage
        .repeat 2,R
        ldy tr_row
        lda tr_stride
        cmp #1
        beq .ident(.sprintf("tr_detail_%d_%d",C,R))
        lda tr_pixels+C*80+R*2+1,y
        ora tmp5
        tax
        lda tr_transfer_bottom,x
        sta tmp4
        lda tr_pixels+C*80+R*2,y
        ora tmp5
        tax
        lda tr_transfer_top,x
        ora tmp4
        jmp .ident(.sprintf("tr_code_%d_%d",C,R))
.ident(.sprintf("tr_detail_%d_%d",C,R)):
        lda tr_pixels+C*80+R*2+41,y
        ora tmp5
        tax
        lda tr_transfer,x
        asl a
        asl a
        sta tmp4
        lda tr_pixels+C*80+R*2+1,y
        ora tmp5
        tax
        lda tr_transfer,x
        ora tmp4
        asl a
        asl a
        sta tmp4
        lda tr_pixels+C*80+R*2+40,y
        ora tmp5
        tax
        lda tr_transfer,x
        ora tmp4
        asl a
        asl a
        sta tmp4
        lda tr_pixels+C*80+R*2,y
        ora tmp5
        tax
        lda tr_transfer,x
        ora tmp4
.ident(.sprintf("tr_code_%d_%d",C,R)):
        pha
        lda v_half
        lsr a
        sta tmp4
        lda tr_row
        lsr a
        clc
        adc #R
        cmp tmp4
        bcc :+
        eor #255
        clc
        adc v_half
        clc
        adc tmp4                  ; bottom half is reversed within its own HR rows
:       clc
        adc v_row0
        tay
        pla
        sta (tr_stage),y
        .endrepeat
        .endrepeat
        lda tr_row
        clc
        adc #4
        sta tr_row
        cmp tr_height
        beq :+
        jmp tr_encode_quad
:       rts

.include "terrain_game_encoding.inc"
.include "terrain_structures.inc"
.endif
