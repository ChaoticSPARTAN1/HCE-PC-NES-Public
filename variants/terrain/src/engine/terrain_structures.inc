; BANK00 supervisor for source-derived local solid intervals. The resident
; decoder/projector uses R7; live audio retains R6 throughout.
.macro TS_CALL bank,target
        lda #<target
        sta UF_DST
        lda #>target
        sta UF_DST+1
        lda bank
        jsr uf_farcall
.endmacro

tr_structures:
        lda #TR_STRUCT_COUNT
        bne :+
        rts
:       lda #0
        sta tr_lane
ts_lane_loop:
        lda tr_lane
        asl a
        asl a
        asl a
        sta tmp7
        asl a
        asl a
        clc
        adc tmp7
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
        ldx tr_lane
        lda tr_block,x
        sta ts_coarse_dx
        sta tr_dx
        lda tr_block+4,x
        sta ts_coarse_dx+1
        sta tr_dx+1
        lda tr_block+8,x
        sta ts_coarse_dy
        sta tr_dy
        lda tr_block+12,x
        sta ts_coarse_dy+1
        sta tr_dy+1
        ldx #3
@divide:
        lda tr_dx+1
        cmp #128
        ror a
        sta tr_dx+1
        ror tr_dx
        lda tr_dy+1
        cmp #128
        ror a
        sta tr_dy+1
        ror tr_dy
        dex
        bne @divide
        lda #0
        sta ts_base
ts_base_loop:
        ldx ts_base
        sec
        lda tr_eye_x
        sbc ts_origin_x_lo,x
        sta tr_ray_x
        lda tr_eye_x+1
        sbc ts_origin_x_hi,x
        sta tr_ray_x+1
        sec
        lda tr_eye_y
        sbc ts_origin_y_lo,x
        sta tr_ray_y
        lda tr_eye_y+1
        sbc ts_origin_y_hi,x
        sta tr_ray_y+1
        jsr ts_may_hit
        bcc :+
        jmp ts_base_done
:
        lda ts_payload_offsets,x
        sta ts_payload
        lda #0
        sta ts_coarse
ts_coarse_loop:
        clc
        lda tr_ray_x
        adc ts_coarse_dx
        sta tr_ray_x
        lda tr_ray_x+1
        adc ts_coarse_dx+1
        sta tr_ray_x+1
        clc
        lda tr_ray_y
        adc ts_coarse_dy
        sta tr_ray_y
        lda tr_ray_y+1
        adc ts_coarse_dy+1
        sta tr_ray_y+1
        ; Expanded box catches crossings between coarse endpoints.
        lda tr_ray_x+1
        clc
        adc #2
        cmp #16
        bcs ts_coarse_next
        asl a
        asl a
        sta tmp0
        lda tr_ray_x
        lsr a
        lsr a
        lsr a
        lsr a
        lsr a
        lsr a
        ora tmp0
        ldx ts_base
        sta tmp0
        lda ts_widths,x
        clc
        adc #16
        cmp tmp0
        bcc ts_coarse_next
        beq ts_coarse_next
        lda tr_ray_y+1
        clc
        adc #2
        cmp #16
        bcs ts_coarse_next
        asl a
        asl a
        sta tmp0
        lda tr_ray_y
        lsr a
        lsr a
        lsr a
        lsr a
        lsr a
        lsr a
        ora tmp0
        sta tmp0
        lda ts_heights,x
        clc
        adc #16
        cmp tmp0
        bcc ts_coarse_next
        beq ts_coarse_next
        jsr ts_refine
        bcs ts_base_done
ts_coarse_next:
        inc ts_coarse
        ; Keep simulation debt bounded even when several refined source
        ; columns are expensive. Empty scans return immediately in the yield.
        jsr terrain_game_yield
        lda ts_coarse
        cmp #32
        beq :+
        jmp ts_coarse_loop
:
ts_base_done:
        inc ts_base
        lda ts_base
        cmp #TR_STRUCT_COUNT
        beq :+
        jmp ts_base_loop
:       jsr ts_clone
        lda tr_lane
        clc
        adc tr_stride
        sta tr_lane
        cmp #4
        beq :+
        jmp ts_lane_loop
:       rts

; Reject a ray segment only when both ends lie outside the same expanded box
; plane. This preserves every coarse/fine sample while avoiding empty scans.
.macro TS_CLIP_AXIS coordinate,maximum_lo,maximum_hi,lowbit,highbit
        .local upper,lower,high,done
        lda coordinate+1
        bpl upper
        cmp #$FE                 ; -512 is the inclusive lower bound
        bcs done
lower:  lda tmp5
        ora #lowbit
        sta tmp5
        jmp done
upper:  cmp maximum_hi,x
        bcc done
        bne high
        lda coordinate
        cmp maximum_lo,x
        bcc done
high:   lda tmp5
        ora #highbit
        sta tmp5
done:
.endmacro
.macro TS_CLIP_END coordinate,delta
        .local negative,store
        lda delta
        sta tmp0
        lda delta+1
        sta tmp1
        .repeat 5
        asl tmp0
        rol tmp1
        .endrepeat
        clc
        lda coordinate
        adc tmp0
        sta coordinate
        lda coordinate+1
        adc tmp1
        bvc store
        lda tmp1
        bmi negative
        lda #255
        sta coordinate
        lda #127
        bne store
negative:
        lda #0
        sta coordinate
        lda #128
store:  sta coordinate+1
.endmacro
ts_may_hit:
        lda tr_ray_x
        sta ts_end_x
        lda tr_ray_x+1
        sta ts_end_x+1
        lda tr_ray_y
        sta ts_end_y
        lda tr_ray_y+1
        sta ts_end_y+1
        jsr ts_outcode
        sta ts_clip
        bne :+
        jmp ts_clip_accept
:
        TS_CLIP_END ts_end_x,ts_coarse_dx
        TS_CLIP_END ts_end_y,ts_coarse_dy
        jsr ts_outcode
        and ts_clip
        beq ts_clip_accept
        sec
        rts
ts_clip_accept:
        clc
        rts
ts_outcode:
        ldx ts_base
        lda #0
        sta tmp5
        TS_CLIP_AXIS ts_end_x,ts_max_x_lo,ts_max_x_hi,1,2
        TS_CLIP_AXIS ts_end_y,ts_max_y_lo,ts_max_y_hi,4,8
        lda tmp5
        rts

ts_refine:
        lda tr_ray_x
        sta ts_end_x
        lda tr_ray_x+1
        sta ts_end_x+1
        lda tr_ray_y
        sta ts_end_y
        lda tr_ray_y+1
        sta ts_end_y+1
        sec
        lda tr_ray_x
        sbc ts_coarse_dx
        sta tr_ray_x
        lda tr_ray_x+1
        sbc ts_coarse_dx+1
        sta tr_ray_x+1
        sec
        lda tr_ray_y
        sbc ts_coarse_dy
        sta tr_ray_y
        lda tr_ray_y+1
        sbc ts_coarse_dy+1
        sta tr_ray_y+1
        lda #0
        sta ts_micro
ts_micro_loop:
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
        lda tr_ray_x+1
        cmp #16
        bcs ts_micro_next
        asl a
        asl a
        sta tmp0
        lda tr_ray_x
        lsr a
        lsr a
        lsr a
        lsr a
        lsr a
        lsr a
        ora tmp0
        ldx ts_base
        cmp ts_widths,x
        bcs ts_micro_next
        sta ts_col
        lda tr_ray_y+1
        cmp #16
        bcs ts_micro_next
        asl a
        asl a
        sta tmp0
        lda tr_ray_y
        lsr a
        lsr a
        lsr a
        lsr a
        lsr a
        lsr a
        ora tmp0
        cmp ts_heights,x
        bcs ts_micro_next
        sta ts_row
        lda ts_coarse
        asl a
        asl a
        asl a
        clc
        adc ts_micro
        clc
        adc #1
        bcs @last_distance
        cmp #255
        bcc @distance_ready
@last_distance:
        lda #254
@distance_ready:
        sta ts_distance
        ; Once every pixel is nearer, later samples from this base cannot win.
        ; Equality remains visible so ties retain the same source ordering.
        ldy tr_height
        dey
@visible:
        cmp (tr_depth),y
        bcc @trace
        beq @trace
        dey
        bpl @visible
        sec
        rts
@trace:
        ldx ts_base
        TS_CALL {ts_banks,x},tr_structure_column
ts_micro_next:
        inc ts_micro
        lda ts_micro
        and #3
        bne :+
        jsr terrain_game_yield
:       lda ts_micro
        cmp #8
        beq :+
        jmp ts_micro_loop
:       lda ts_end_x
        sta tr_ray_x
        lda ts_end_x+1
        sta tr_ray_x+1
        lda ts_end_y
        sta tr_ray_y
        lda ts_end_y+1
        sta tr_ray_y+1
        clc
        rts

ts_clone:
        lda tr_stride
        sec
        sbc #1
        sta tmp7
        beq @return
@column:
        ldy tr_height
        dey
@pixel:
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
        bpl @pixel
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
        bne @column
@return:
        rts

.include "terrain_game_structures.inc"
