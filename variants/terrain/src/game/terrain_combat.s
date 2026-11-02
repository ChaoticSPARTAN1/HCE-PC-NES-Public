; Exact source-column traversal for native actor sight and assisted hitscan.
.ifdef TERRAIN_GAME
.include "../core/defs.inc"
.include "../core/engine.inc"
.include "game.inc"
.include "terrain_sight.inc"
.include "terrain_game_collision_constants.inc"
.import actor_rel,atan2,dist16,trace_dir,uf_farcall
.import a_floor,tc_oldfloor,tc_query_mode,tc_range_hi,tc_point
.import terrain_query_ground_sight
.importzp map_id,r_dx,r_dy,r_depth,r_lat,r_ang,t_x,t_y,t_sx,t_half,mv_dx,mv_dy
.importzp r_s,r_c,r_t,r_ax,r_ay
.importzp t_n,t_sy,t_inc
.export terrain_los_actors,tl_trace,tl_from,tl_to,tl_distance
.export terrain_los_points,terrain_sight_eye
UF_DST=$C6
.segment "WBSS2"
tl_from:     .res 1
tl_to:       .res 1
tl_distance: .res 1

; All state aliases idle world/math scratch. The source helpers preserve it.
tl_absx=mv_dx
tl_absy=mv_dy
tl_nextx=r_dx
tl_nexty=r_dy
tl_error=r_depth                ; three contiguous bytes, including r_lat
tl_event=r_lat+1                ; 1 X, 2 Y, 3 both, 4 segment endpoint
tl_incx=m_a                    ; three contiguous multiply bytes
tl_incy=r_t                    ; three contiguous bytes including r_ax
tl_zorigin=r_s
tl_zdelta=r_c
tl_prev_axis=r_ay
tl_query_kind=r_ang             ; 0 source columns, 1 heightfield
tl_zexit=tmp6
tl_exit_exact=tmp7
tl_sign=t_half                  ; X negative 1, Y negative 2, Z negative 4
tl_grid=m_hi                    ; 32 near bases, 128 for disjoint outdoor rays
tl_clear_x=t_n                 ; one whole clear heightfield cell, never a base
tl_clear_y=t_sy
tl_upper_pass=t_inc            ; only read during the coarse envelope pass

.segment "CODE"
terrain_los_actors:
        stx tl_from
        sty tl_to
        lda #<tl_actor_trace
        sta UF_DST
        lda #>tl_actor_trace
        jmp terrain_sight_call

; Point input callers supply actual Z, rather than standing floor heights.
terrain_los_points:
        lda #<tl_trace
        sta UF_DST
        lda #>tl_trace
terrain_sight_call:
        sta UF_DST+1
        lda #14
        jsr uf_farcall
        cmp #1
        lda tl_distance
        ldx tl_from
        ldy tl_to
        rts

; A small fixed helper keeps the main CODE segment below its math-table
; alignment boundary while remaining callable from either switched bank.
.segment "FIXED"
terrain_sight_eye:
        cmp #255
        beq @done
        clc
        adc #TC_EYE_HEIGHT
        bcc @done
        lda #254
@done:  rts

.segment "BANK14"
tl_actor_trace:
        ldx tl_from
        ldy tl_to
        lda a_xl,x
        sta TL_START_X
        lda a_xh,x
        sta TL_START_X+1
        lda a_yl,x
        sta TL_START_Y
        lda a_yh,x
        sta TL_START_Y+1
        lda a_floor,x
        jsr terrain_sight_eye
        sta TL_START_Z
        lda a_xl,y
        sta TL_END_X
        lda a_xh,y
        sta TL_END_X+1
        lda a_yl,y
        sta TL_END_Y
        lda a_yh,y
        sta TL_END_Y+1
        lda a_floor,y
        jsr terrain_sight_eye
        sta TL_END_Z
tl_trace:
        lda #0
        pha                     ; output angle, replaced after the vector math
        lda #255
        sta tl_distance
        jsr tl_vector
        bcc :+
        jmp tl_blocked
:       jsr atan2
        sta r_ang
        pla
        lda r_ang
        pha
        jsr dist16
        sta tl_distance
        lda TL_START_X
        sta t_x
        lda TL_START_X+1
        sta t_x+1
        lda TL_START_Y
        sta t_y
        lda TL_START_Y+1
        sta t_y+1
        lda map_id
        cmp #TERRAIN_MAP_ID
        beq :+
        jmp tl_classic
:       lda TL_START_Z
        cmp #255
        bne :+
        jmp tl_blocked
:       sta tl_zorigin
        lda TL_END_Z
        cmp #255
        bne :+
        jmp tl_blocked
:       sec
        sbc tl_zorigin
        ldx #0
        bcs tl_zpositive
        eor #255
        clc
        adc #1
        ldx #4
tl_zpositive:
        stx tl_sign
        sta tl_zdelta
        jsr tl_box_clear
        bcs :+
        jmp tl_visible
:
        lda #0
        sta tl_prev_axis
        lda #255
        sta tl_clear_x
        sta tl_clear_y
        sec
        lda TL_END_X
        sbc t_x
        sta tmp0
        lda TL_END_X+1
        sbc t_x+1
        ldx #1
        jsr tl_abs_delta
        sta tl_absx+1
        lda tmp0
        sta tl_absx
        sec
        lda TL_END_Y
        sbc t_y
        sta tmp0
        lda TL_END_Y+1
        sbc t_y+1
        ldx #2
        jsr tl_abs_delta
        sta tl_absy+1
        lda tmp0
        sta tl_absy
        jsr tl_choose_grid
        lda #0
        sta tl_upper_pass
        lda tl_grid
        cmp #32
        bne tl_init_grid
        inc tl_upper_pass
        lda #128
        sta tl_grid
tl_init_grid:
        lda TL_START_X
        sta t_x
        lda TL_START_X+1
        sta t_x+1
        lda TL_START_Y
        sta t_y
        lda TL_START_Y+1
        sta t_y+1
        lda #0
        sta tl_prev_axis
        lda #255
        sta tl_clear_x
        sta tl_clear_y
        lda tl_grid
        sec
        sbc #1
        sta tmp1
        ; Distance from the actual origin to each first column boundary.
        lda t_x
        and tmp1
        sta tmp0
        lda tl_sign
        and #1
        bne :+
        lda tl_grid
        sec
        sbc tmp0
        sta tmp0
:       lda tmp0
        sta tl_nextx
        lda t_y
        and tmp1
        sta tmp0
        lda tl_sign
        and #2
        bne :+
        lda tl_grid
        sec
        sbc tmp0
        sta tmp0
:       lda tmp0
        sta tl_nexty
        lda #0
        sta tl_nextx+1
        sta tl_nexty+1
        ; E = nextX * |dy| - nextY * |dx|, exact signed 24-bit.
        lda tl_absy
        sta ptr2
        lda tl_absy+1
        sta ptr2+1
        lda tl_nextx
        jsr tl_multiply
        lda ptr0
        sta tl_error
        lda ptr0+1
        sta tl_error+1
        lda ptr1
        sta tl_error+2
        lda tl_absx
        sta ptr2
        lda tl_absx+1
        sta ptr2+1
        lda tl_nexty
        jsr tl_multiply
        sec
        lda tl_error
        sbc ptr0
        sta tl_error
        lda tl_error+1
        sbc ptr0+1
        sta tl_error+1
        lda tl_error+2
        sbc ptr1
        sta tl_error+2
        ; E advances by 32*|dy| at X crossings and -32*|dx| at Y.
        lda tl_absy
        sta tl_incx
        lda tl_absy+1
        sta tl_incx+1
        lda tl_absx
        sta tl_incy
        lda tl_absx+1
        sta tl_incy+1
        lda #0
        sta tl_incx+2
        sta tl_incy+2
        ldx #5
        lda tl_grid
        cmp #128
        bne tl_scale
        ldx #7
tl_scale:
        asl tl_incx
        rol tl_incx+1
        rol tl_incx+2
        asl tl_incy
        rol tl_incy+1
        rol tl_incy+2
        dex
        bne tl_scale
        lda tl_grid
        eor #255
        clc
        adc #1
        sta tmp0
        lda tl_grid
        lsr a
        sta tmp1
        lda t_x
        and tmp0
        ora tmp1
        sta t_x
        lda t_y
        and tmp0
        ora tmp1
        sta t_y
        lda #1
        sta tc_query_mode
        jmp tl_cell

tl_abs_delta:
        cmp #128
        bcc @done
        pha
        txa
        ora tl_sign
        sta tl_sign
        lda tmp0
        eor #255
        clc
        adc #1
        sta tmp0
        pla
        eor #255
        adc #0
@done:  rts

; Same signed /16 and 15-cell range contract as actor_rel, with arbitrary
; point inputs. The two axes occupy contiguous math words.
tl_vector:
        ldx #0
@axis:  sec
        lda TL_END_X,x
        sbc TL_START_X,x
        sta tmp0
        lda TL_END_X+1,x
        sbc TL_START_X+1,x
        sta tmp1
        bmi @negative
        cmp #15
        bcs @far
        lda #0
        sta tmp2
        beq @shift
@negative:
        cmp #$F1
        bcc @far
        lda #255
        sta tmp2
@shift: lda tmp1
        asl a
        asl a
        asl a
        asl a
        sta tmp4
        lda tmp0
        lsr a
        lsr a
        lsr a
        lsr a
        ora tmp4
        sta r_dx,x
        lda tmp2
        sta r_dx+1,x
        inx
        inx
        cpx #4
        bne @axis
        clc
        rts
@far:   sec
        rts

; An upper envelope only accepts boxes entirely below both eyes. Taller or
; void cells fall through to the exact signed 3D source-column traversal.
tl_box_clear:
        lda TL_START_X+1
        cmp #64
        bcs @possible
        sta tmp0
        lda TL_END_X+1
        cmp #64
        bcs @possible
        sta tmp1
        cmp tmp0
        bcs :+
        ldx tmp0
        sta tmp0
        stx tmp1
:       lda TL_START_Y+1
        cmp #64
        bcs @possible
        sta tmp2
        lda TL_END_Y+1
        cmp #64
        bcs @possible
        sta tmp3
        cmp tmp2
        bcs :+
        ldx tmp2
        sta tmp2
        stx tmp3
:       lda tl_zorigin
        ldx tl_sign
        beq :+
        sec
        sbc tl_zdelta
:       sta tmp4
@row:   ldx tmp2
        lda tl_upper_lo,x
        sta ptr0
        lda tl_upper_hi,x
        sta ptr0+1
        ldy tmp0
@cell:  lda (ptr0),y
        cmp tmp4
        bcc @next
        beq @next
@possible:
        sec
        rts
@next:  cpy tmp1
        beq @next_row
        iny
        bne @cell
@next_row:
        lda tmp2
        cmp tmp3
        beq @clear
        inc tmp2
        bne @row
@clear: clc
        rts

; Coarse cells are safe when the whole segment misses the tile-aligned boxes
; enclosing every source column. Their boundaries also align to field cells.
tl_choose_grid:
        lda #128
        sta tl_grid
        ldx #0
@base:  cpx #TC_STRUCT_COUNT
        beq @done
        lda TL_START_X+1
        cmp tl_tile_min_x,x
        bcs @right
        lda TL_END_X+1
        cmp tl_tile_min_x,x
        bcc @next
@right: lda TL_START_X+1
        cmp tl_tile_max_x,x
        bcc @above
        lda TL_END_X+1
        cmp tl_tile_max_x,x
        bcs @next
@above: lda TL_START_Y+1
        cmp tl_tile_min_y,x
        bcs @below
        lda TL_END_Y+1
        cmp tl_tile_min_y,x
        bcc @next
@below: lda TL_START_Y+1
        cmp tl_tile_max_y,x
        bcc @fine
        lda TL_END_Y+1
        cmp tl_tile_max_y,x
        bcs @next
@fine:  lda #32
        sta tl_grid
        rts
@next:  inx
        bne @base
@done:  rts

; ptr0:ptr1 is a 24-bit product of A:8 and ptr2:16. No multiply-table
; scratch is touched: it holds the persistent traversal increments.
tl_multiply:
        sta tmp4
        lda #0
        sta ptr0
        sta ptr0+1
        sta ptr1
        sta tmp5
        ldx #8
@bit:   lsr tmp4
        bcc @shift
        clc
        lda ptr0
        adc ptr2
        sta ptr0
        lda ptr0+1
        adc ptr2+1
        sta ptr0+1
        lda ptr1
        adc tmp5
        sta ptr1
@shift: asl ptr2
        rol ptr2+1
        rol tmp5
        dex
        bne @bit
        rts

; Divide the 24-bit product by tmp1:tmp0. Quotient is <= 254, returned
; in ptr0; the exact remainder is ptr1:ptr0+1.
tl_divide:
        ldx #8
@bit:   asl ptr0
        rol ptr0+1
        rol ptr1
        bcs @subtract
        lda ptr1
        cmp tmp1
        bcc @next
        bne @subtract
        lda ptr0+1
        cmp tmp0
        bcc @next
@subtract:
        sec
        lda ptr0+1
        sbc tmp0
        sta ptr0+1
        lda ptr1
        sbc tmp1
        sta ptr1
        inc ptr0
@next:  dex
        bne @bit
        rts

tl_cell:
        lda tl_absx
        ora tl_absx+1
        beq tl_choose_y
        lda tl_absy
        ora tl_absy+1
        beq tl_choose_x
        lda tl_error+2
        bmi tl_choose_x
        ora tl_error+1
        ora tl_error
        beq tl_choose_both
tl_choose_y:
        lda #2
        sta tl_event
        lda tl_nexty
        sta ptr2
        lda tl_nexty+1
        sta ptr2+1
        lda tl_absy
        sta tmp0
        lda tl_absy+1
        sta tmp1
        jmp tl_boundary
tl_choose_both:
        lda #3
        bne tl_set_x
tl_choose_x:
        lda #1
tl_set_x:
        sta tl_event
        lda tl_nextx
        sta ptr2
        lda tl_nextx+1
        sta ptr2+1
        lda tl_absx
        sta tmp0
        lda tl_absx+1
        sta tmp1
tl_boundary:
        ; No horizontal movement is a single vertical column segment.
        lda tmp0
        ora tmp1
        beq tl_endpoint
        lda ptr2+1
        cmp tmp1
        bcc tl_before_end
        bne tl_endpoint
        lda ptr2
        cmp tmp0
        bcs tl_endpoint
tl_before_end:
        lda ptr2
        ora ptr2+1
        bne :+
        jmp tl_advance          ; starting on a plane while moving negative
:       jmp tl_probe

; ptr2 is distance to a boundary, tmp1:tmp0 is its axis length.
; Return floor(Z) and whether Z is integral, without rounding the ray.
tl_height_at:
        lda ptr2
        ora ptr2+1
        beq tl_flat
        lda tl_zdelta
        beq tl_flat
        jsr tl_multiply
        ; tl_multiply preserves the selected denominator in tmp0/tmp1.
        jsr tl_divide
        lda #1
        sta tl_exit_exact
        lda ptr0+1
        ora ptr1
        beq :+
        lda #0
        sta tl_exit_exact
:       lda tl_sign
        and #4
        bne tl_descend
        clc
        lda tl_zorigin
        adc ptr0
        jmp tl_exit_store
tl_descend:
        sec
        lda tl_zorigin
        sbc ptr0
        ldx tl_exit_exact
        bne tl_exit_store
        sec
        sbc #1
        jmp tl_exit_store
tl_flat:
        lda #1
        sta tl_exit_exact
        lda tl_zorigin
        jmp tl_exit_store
tl_endpoint:
        lda #4
        sta tl_event
        jmp tl_probe
tl_exit_endpoint:
        lda #1
        sta tl_exit_exact
        lda TL_END_Z
tl_exit_store:
        sta tl_zexit
        rts

; Most cells miss the complete endpoint height interval. Reject those before
; interpolating the two exact column crossings, retaining source geometry.
tl_probe:
        lda t_x+1
        cmp #64
        bcc :+
        jmp tl_blocked
:       lda t_y+1
        cmp #64
        bcc :+
        jmp tl_blocked
:       lda tl_grid
        cmp #128
        bne @exact
        lda tl_upper_pass
        beq @exact
        ldx t_y+1
        lda tl_upper_lo,x
        sta ptr0
        lda tl_upper_hi,x
        sta ptr0+1
        lda tl_sign
        and #4
        beq @low_origin
        sec
        lda tl_zorigin
        sbc tl_zdelta
        jmp @upper_height
@low_origin:
        lda tl_zorigin
@upper_height:
        sta tmp0
        ldy t_x+1
        lda (ptr0),y
        cmp tmp0
        bcc @upper_clear
        beq @upper_clear
        ; A rising/falling segment can clear this tile even when its global
        ; lower eye does not. Use the exact local endpoint heights before
        ; restarting the entire traversal at the finer source-column grid.
        jsr tl_upper_local_clear
        bcc @upper_clear
        ; This coarse box is inconclusive. Restart with all original actor
        ; coordinates and exact fine-column events, preserving eye heights.
        lda #32
        sta tl_grid
        lda #0
        sta tl_upper_pass
        jmp tl_init_grid
@upper_clear:
        jmp tl_cell_clear
@exact: lda t_x
        asl a
        lda t_x+1
        rol a
        cmp tl_clear_x
        bne @uncached
        lda t_y
        asl a
        lda t_y+1
        rol a
        cmp tl_clear_y
        bne @uncached
        jmp tl_cell_clear
@uncached:
        ; The conservative envelope remains valid after a coarse pass needs
        ; exact base columns. Avoid banked ground/solid queries in fine cells
        ; whose entire enclosing tile is below both endpoint eye heights.
        ldx t_y+1
        lda tl_upper_lo,x
        sta ptr0
        lda tl_upper_hi,x
        sta ptr0+1
        lda tl_sign
        and #4
        beq @envelope_origin
        sec
        lda tl_zorigin
        sbc tl_zdelta
        jmp @envelope_height
@envelope_origin:
        lda tl_zorigin
@envelope_height:
        sta tmp0
        ldy t_x+1
        lda (ptr0),y
        cmp tmp0
        bcc @envelope_clear
        beq @envelope_clear
        jmp @source_query
@envelope_clear:
        lda t_x
        asl a
        lda t_x+1
        rol a
        sta tl_clear_x
        lda t_y
        asl a
        lda t_y+1
        rol a
        sta tl_clear_y
        jmp tl_cell_clear
@source_query:
        lda tl_zorigin
        sta tc_oldfloor
        lda TL_END_Z
        sta tc_range_hi
        cmp tc_oldfloor
        bcs :+
        ldx tc_oldfloor
        sta tc_oldfloor
        stx tc_range_hi
:       jsr tl_broad_query
        cmp #0
        bne :+
        jmp tl_cell_clear
:       cmp #2
        bcc :+
        jmp tl_blocked
:       lda tl_zdelta
        bne :+
        jmp tl_blocked
:       lda tl_event
        cmp #4
        beq @endpoint
        and #1
        beq @exit_y
        lda tl_nextx
        sta ptr2
        lda tl_nextx+1
        sta ptr2+1
        lda tl_absx
        sta tmp0
        lda tl_absx+1
        sta tmp1
        jmp @exit_height
@exit_y:
        lda tl_nexty
        sta ptr2
        lda tl_nexty+1
        sta ptr2+1
        lda tl_absy
        sta tmp0
        lda tl_absy+1
        sta tmp1
@exit_height:
        jsr tl_height_at
        jmp @save_exit
@endpoint:
        jsr tl_exit_endpoint
@save_exit:
        lda tl_zexit
        pha
        lda tl_exit_exact
        pha
        lda tl_prev_axis
        beq @origin
        and #1
        beq @entry_y
        sec
        lda tl_nextx
        sbc tl_grid
        sta ptr2
        lda tl_nextx+1
        sbc #0
        sta ptr2+1
        lda tl_absx
        sta tmp0
        lda tl_absx+1
        sta tmp1
        jmp @entry_height
@entry_y:
        sec
        lda tl_nexty
        sbc tl_grid
        sta ptr2
        lda tl_nexty+1
        sbc #0
        sta ptr2+1
        lda tl_absy
        sta tmp0
        lda tl_absy+1
        sta tmp1
@entry_height:
        jsr tl_height_at
        jmp @save_entry
@origin:
        lda tl_zorigin
        sta tl_zexit
        lda #1
        sta tl_exit_exact
@save_entry:
        lda tl_zexit
        sta tc_oldfloor
        lda tl_exit_exact
        sta tc_range_hi          ; entry integral flag, until range selection
        pla
        sta tl_exit_exact
        pla
        sta tl_zexit
        lda tl_zdelta
        beq tl_range_flat
        lda tl_sign
        and #4
        bne tl_range_down
        lda tl_zexit
        sec
        sbc tl_exit_exact       ; ceil(exit Z)-1, excludes the next column
        sta tc_range_hi
        jmp tl_query
tl_range_down:
        lda tc_oldfloor
        sec
        sbc tc_range_hi
        sta tc_range_hi
        lda tl_zexit
        sta tc_oldfloor
        jmp tl_query
tl_range_flat:
        lda tl_zorigin
        sta tc_oldfloor
        sta tc_range_hi
tl_query:
        lda tl_query_kind
        beq tl_query_columns
        lda tc_oldfloor
        cmp t_sx
        bcs tl_cell_clear
        jmp tl_blocked
tl_query_columns:
        lda #<tc_point
        sta UF_DST
        lda #>tc_point
        sta UF_DST+1
        lda #0
        jsr uf_farcall
        lda t_sx
        beq :+
        jmp tl_blocked
:       jmp tl_cell_clear

tl_cell_clear:
        lda tl_event
        cmp #4
        bne :+
        jmp tl_visible
:

.macro TL_MOVE coordinate,direction
        .local positive,done
        lda tl_sign
        and #direction
        beq positive
        sec
        lda coordinate
        sbc tl_grid
        sta coordinate
        bcs done
        dec coordinate+1
        jmp done
positive:
        clc
        lda coordinate
        adc tl_grid
        sta coordinate
        bcc done
        inc coordinate+1
done:
.endmacro
tl_advance:
        lda tl_event
        sta tl_prev_axis
        lda tl_event
        and #1
        beq tl_advance_y
        TL_MOVE t_x,1
        clc
        lda tl_nextx
        adc tl_grid
        sta tl_nextx
        bcc :+
        inc tl_nextx+1
:       clc
        lda tl_error
        adc tl_incx
        sta tl_error
        lda tl_error+1
        adc tl_incx+1
        sta tl_error+1
        lda tl_error+2
        adc tl_incx+2
        sta tl_error+2
tl_advance_y:
        lda tl_event
        and #2
        beq tl_next_cell
        TL_MOVE t_y,2
        clc
        lda tl_nexty
        adc tl_grid
        sta tl_nexty
        bcc :+
        inc tl_nexty+1
:       sec
        lda tl_error
        sbc tl_incy
        sta tl_error
        lda tl_error+1
        sbc tl_incy+1
        sta tl_error+1
        lda tl_error+2
        sbc tl_incy+2
        sta tl_error+2
tl_next_cell:
        jmp tl_cell

; A = conservative tile upper height. C clear only if the complete local
; segment lies above it. Rounded-down endpoint heights are conservative.
tl_upper_local_clear:
        pha
        lda tl_zdelta
        beq @possible
        lda tl_event
        cmp #4
        beq @endpoint
        ldx #0
        jsr tl_boundary_height
        jmp @exit
@endpoint:
        jsr tl_exit_endpoint
@exit:  lda tl_zexit
        pha
        lda tl_prev_axis
        beq @origin
        ldx #1
        jsr tl_boundary_height
        jmp @entry
@origin:
        lda tl_zorigin
        sta tl_zexit
@entry: pla
        cmp tl_zexit
        bcc :+
        lda tl_zexit
:       sta tmp0
        pla
        cmp tmp0
        bcc @clear
        beq @clear
        sec
        rts
@possible:
        pla
        sec
        rts
@clear: clc
        rts

; A = boundary axis mask; X = 0 next boundary, 1 preceding boundary.
tl_boundary_height:
        and #1
        beq @y
        lda tl_nextx
        sta ptr2
        lda tl_nextx+1
        sta ptr2+1
        lda tl_absx
        sta tmp0
        lda tl_absx+1
        sta tmp1
        jmp @offset
@y:     lda tl_nexty
        sta ptr2
        lda tl_nexty+1
        sta ptr2+1
        lda tl_absy
        sta tmp0
        lda tl_absy+1
        sta tmp1
@offset:
        cpx #0
        beq @height
        sec
        lda ptr2
        sbc tl_grid
        sta ptr2
        lda ptr2+1
        sbc #0
        sta ptr2+1
@height:
        jmp tl_height_at

; Query ground directly when the cell cannot belong to any source base.
; Result 0 clears the whole ray height range, 1 needs exact Z, 2 blocks.
tl_broad_query:
        lda #0
        sta tl_query_kind
        lda t_x+1
        cmp #64
        bcs @void
        lda t_y+1
        cmp #64
        bcs @void
        lda tl_grid
        cmp #128
        beq @ground
        ldx #0
@base:  cpx #TC_STRUCT_COUNT
        beq @ground
        lda t_x+1
        cmp tl_tile_min_x,x
        bcc @next
        cmp tl_tile_max_x,x
        bcs @next
        lda t_y+1
        cmp tl_tile_min_y,x
        bcc @next
        cmp tl_tile_max_y,x
        bcs @next
        lda #<tc_point
        sta UF_DST
        lda #>tc_point
        sta UF_DST+1
        lda #0
        jsr uf_farcall
        lda t_sx
        pha
        lda #255
        sta tl_clear_x
        sta tl_clear_y
        pla
        rts
@next:  inx
        bne @base
@void:  lda #2
        rts
@ground:
        inc tl_query_kind
.if TC_STRUCT_COUNT > 0
        lda t_y+1
        and #15
        clc
        adc #$A8
        sta ptr0+1
        lda t_x
        asl a
        lda t_x+1
        rol a
        sta ptr0
        lda t_y
        and #128
        ora ptr0
        sta ptr0
        lda t_y+1
        lsr a
        lsr a
        lsr a
        lsr a
        clc
        adc #36
.else
        lda t_y+1
        lsr a
        lsr a
        clc
        adc #$A8
        sta ptr0+1
        lda t_y+1
        and #3
        lsr a
        ror a
        ror a
        ora t_x+1
        sta ptr0
        lda #42
.endif
        pha
        lda #<terrain_query_ground_sight
        sta UF_DST
        lda #>terrain_query_ground_sight
        sta UF_DST+1
        pla
        jsr uf_farcall
        cmp #0
        bne @return
        lda t_x
        asl a
        lda t_x+1
        rol a
        sta tl_clear_x
        lda t_y
        asl a
        lda t_y+1
        rol a
        sta tl_clear_y
        lda #0
@return:
        rts

tl_visible:
        pla
        sta r_ang
        lda #0
        sta tc_query_mode
        sta t_half
        rts
tl_blocked:
        pla
        sta r_ang
        lda #0
        sta tc_query_mode
        sta t_half
        lda #1
        rts

tl_classic:
        lda tl_distance
        lsr a
        lsr a
        lsr a
        clc
        adc #1
        tax
        lda #1
        sta t_half
        ; The original target angle is still on the stack; r_ang remains
        ; unchanged on this early Classic path.
        lda r_ang
        jsr trace_dir
        cmp tl_distance
        bcc tl_blocked
        jmp tl_visible
.include "terrain_game_sight_tables.inc"
tl_upper_lo:
.repeat 64,I
        .byte <(tl_upper+I*64)
.endrepeat
tl_upper_hi:
.repeat 64,I
        .byte >(tl_upper+I*64)
.endrepeat
tl_upper:
.incbin "terrain_sight_upper.bin"
.endif
