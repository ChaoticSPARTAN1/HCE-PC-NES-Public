; Native source floor/body queries. World trace scratch is independent of the
; renderer's live ray/depth state, including when simulation runs inside a view.
.ifdef TERRAIN_GAME
.include "../core/defs.inc"
.include "../core/engine.inc"
.include "game.inc"
.include "terrain_game_collision_constants.inc"
.importzp map_id,cam_x,cam_y,t_x,t_y,t_sx,t_sy,t_n,t_inc,mv_dx,mv_dy
.import uf_farcall,terrain_query_column,terrain_query_floor,move_actor_classic
.export terrain_query_fast
.macro TC_BCS target
        bcc :+
        jmp target
:
.endmacro
.macro TC_BCC target
        bcs :+
        jmp target
:
.endmacro
.export terrain_actor_move,terrain_actor_spawn,terrain_actor_teleport,terrain_camera_query
.export a_floor,tc_oldfloor,terrain_camera_floor
.export tc_query_mode,tc_point,tc_range_hi
UF_DST=$C6

.segment "BSS"
a_floor: .res MAX_ACT           ; source height units; 255 = not yet selected
tc_actor: .res 1
terrain_camera_floor:
tc_target: .res 1
tc_ceiling: .res 1
tc_oldfloor: .res 1
.segment "WBSS"
tc_query_mode: .res 1           ; 0 floor/body, 1 point occupancy at tc_oldfloor
tc_range_hi:   .res 1           ; inclusive high end for source solid range tests

.macro TC_FAR bank,target
        lda #<target
        sta UF_DST
        lda #>target
        sta UF_DST+1
        lda bank
        jsr uf_farcall
.endmacro

.segment "CODE"
; Two-byte direct floor/roof record; bit 15 delegates to shared source slabs.
terrain_query_fast:
        lda tmp0
        asl a
        tay
        lda (ptr0),y
        sta tmp2
        iny
        lda (ptr0),y
        bpl :+
        lda #2
        rts
:       sta tmp4
        lda tmp2
        and #31
        cmp #31
        bne :+
        lda #0
        rts
:       sta tmp5
        lda tmp2
        lsr a
        lsr a
        lsr a
        lsr a
        lsr a
        sta tmp3
        lda tmp4
        and #3
        asl a
        asl a
        asl a
        ora tmp3
        cmp #31
        bne :+
        lda #255
:       sta tmp3
        lda tc_query_mode
        bne tq_fast_solid
        lda tmp5
        cmp t_inc
        bcc @floor
        bne @roof
@floor: sec
        lda tmp3
        sbc tmp5
        cmp #TC_BODY_HEIGHT
        bcc @roof
        lda tmp5
        sta t_sx
        lda tmp3
        sta t_sy
@roof:  lda tmp4
        lsr a
        lsr a
        and #31
        cmp #31
        beq @done
        cmp t_inc
        bcc @candidate
        bne @done
@candidate:
        sta tmp5
        lda t_sx
        cmp #255
        beq @select
        lda tc_oldfloor
        cmp #255
        beq @done
@select:
        lda tmp5
        sta t_sx
        lda #255
        sta t_sy
@done:  lda #1
        rts

; Direct records retain [0, first top) and an optional second solid interval.
; Point occupancy is independent of standing-body headroom and selected floor.
tq_fast_solid:
        lda #0
        sta t_sx
        lda t_inc
        cmp tmp5
        bcc @hit
        lda tc_range_hi
        cmp tmp3
        bcc @done
        lda tmp4
        lsr a
        lsr a
        and #31
        cmp #31
        beq @done
        cmp t_inc
        beq @done
        bcc @done
@hit:   inc t_sx
@done:  lda #1
        rts

terrain_actor_move:
        stx tc_actor
        lda #<tc_move
        ldy #>tc_move
        bne tc_call
terrain_actor_spawn:
        lda map_id
        cmp #TERRAIN_MAP_ID
        bne @return
        stx tc_actor
        lda #<tc_spawn
        ldy #>tc_spawn
        bne tc_call
@return:rts
terrain_actor_teleport:
        stx tc_actor
        lda #<tc_teleport
        ldy #>tc_teleport
tc_call:
        sta UF_DST
        sty UF_DST+1
        lda #0
        jsr uf_farcall
        ldx tc_actor
        cmp #1
        rts

.segment "BANK00"
tc_teleport:
        ldy tc_actor
        ldx #0
@entry:
        cpx #TC_TELE_COUNT
        bne :+
        jmp @arm
:
        sec
        lda a_floor,y
        sbc tc_entry_height,x
        bcs :+
        eor #255
        clc
        adc #1
:       cmp #3
        bcs @next
        sec
        lda a_xl,y
        sbc tc_entry_x_lo,x
        sta tmp0
        lda a_xh,y
        sbc tc_entry_x_hi,x
        jsr tc_tele_near
        bcs @next
        sec
        lda a_yl,y
        sbc tc_entry_y_lo,x
        sta tmp0
        lda a_yh,y
        sbc tc_entry_y_hi,x
        jsr tc_tele_near
        bcs @next
        lda a_tarm,y
        beq @return
        lda tc_exit_x_lo,x
        sta a_xl,y
        lda tc_exit_x_hi,x
        sta a_xh,y
        lda tc_exit_y_lo,x
        sta a_yl,y
        lda tc_exit_y_hi,x
        sta a_yh,y
        lda tc_exit_angle,x
        sta a_ang,y
        lda tc_exit_height,x
        sta tc_oldfloor
        jsr tc_actor_point
        jsr tc_point
        lda t_sx
        cmp #255
        bne :+
        lda tc_oldfloor
:       ldx tc_actor
        sta a_floor,x
        lda #0
        sta a_tarm,x
        sta a_tmr,x          ; next controller sample starts at the exit facing
        sta a_angf,x
        lda a_flags,x
        and #<~AF_TERRAIN_OK
        sta a_flags,x
        rts
@next:  inx
        jmp @entry
@arm:  lda #1
        sta a_tarm,y
@return:
        rts

; A:tmp0 is signed distance from an entrance centre. Trigger rectangle is
; twice the source body radius; the independent height gate excludes rooms below.
tc_tele_near:
        beq @positive
        cmp #255
        bne @far
        lda tmp0
        cmp #256-TC_RADIUS*2
        bcs @near
@far:   sec
        rts
@positive:
        lda tmp0
        cmp #TC_RADIUS*2+1
        bcs @far
@near:  clc
        rts

tc_spawn:
        ldx tc_actor
        lda a_flags,x
        and #<~AF_TERRAIN_OK
        sta a_flags,x
        lda #255
        sta tc_oldfloor
        jsr tc_actor_point
        jsr tc_point
        ldx tc_actor
        lda t_sx
        sta a_floor,x
        rts

; The dispatch captures the actor's layer before the native camera is sampled.
; Querying the actual camera also supports backed-away death cameras and tests.
terrain_camera_query:
        lda terrain_camera_floor
        sta tc_oldfloor
        lda cam_x
        sta t_x
        lda cam_x+1
        sta t_x+1
        lda cam_y
        sta t_y
        lda cam_y+1
        sta t_y+1
        jsr tc_point
        lda t_sx
        cmp #255
        bne @return
        lda tc_oldfloor
        cmp #255
        bne @return
        lda #0                  ; an unsupported camera does not wrap its eye height
@return:
        rts

tc_actor_point:
        ldx tc_actor
        lda a_xl,x
        sta t_x
        lda a_xh,x
        sta t_x+1
        lda a_yl,x
        sta t_y
        lda a_yh,x
        sta t_y+1
        rts

tc_move:
        ; Outside the base neighbourhood, retain the existing terrain grid
        ; movement. Fine source collision is currently qualified at the bases.
        ldy tc_actor
        ldx #0
@near:
        cpx #TC_STRUCT_COUNT
        beq @classic
        lda a_xh,y
        cmp tc_min_x,x
        bcc @next
        cmp tc_max_x,x
        bcs @next
        lda a_yh,y
        cmp tc_min_y,x
        bcc @next
        cmp tc_max_y,x
        TC_BCC @native
@next:  inx
        bne @near
@classic:
        ; Preserve the old source-column identity across Classic movement.
        ; This branch starts outside the expanded base neighbourhoods. The
        ; generator verifies those include a full field-cell margin around
        ; every solid base column. Within the same 128-unit field cell, only
        ; one ground height is possible. Reuse it instead of mapping/querying
        ; source field on every world tick. Spawn and teleport select floors
        ; explicitly; an unknown floor always takes the query path below.
        lda a_xh,y
        pha
        lda a_yh,y
        pha
        lda a_xl,y
        and #$80
        pha
        lda a_yl,y
        and #$80
        pha
        ldx tc_actor
        jsr move_actor_classic
        php
        pla
        sta tmp7                ; retain the original movement carry
        pla
        eor a_yl,x
        and #$80
        sta tmp6
        pla
        eor a_xl,x
        and #$80
        ora tmp6
        sta tmp6
        pla
        eor a_yh,x
        ora tmp6
        sta tmp6
        pla
        eor a_xh,x
        ora tmp6
        sta tmp6
        lda a_flags,x
        and #<~AF_TERRAIN_OK
        sta a_flags,x
        lda tmp6
        bne @query_floor
        lda a_floor,x
        cmp #255
        bne @return_classic
@query_floor:
        lda a_floor,x
        sta tc_oldfloor
        jsr tc_actor_point
        jsr tc_point
        lda t_sx
        cmp #255
        beq @return_classic
        ldx tc_actor
        sta a_floor,x
@return_classic:
        lda tmp7
        pha
        plp
        lda #0
        rol a
        rts
@native:
        ldx tc_actor
        lda a_floor,x
        cmp #255
        bne :+
        jsr tc_spawn
:       lda #0
        sta tmp7                ; queries preserve tmp6/tmp7 and movement deltas
        lda mv_dx
        ora mv_dx+1
        beq @y
        jsr tc_actor_point
        clc
        lda t_x
        adc mv_dx
        sta t_x
        lda t_x+1
        adc mv_dx+1
        sta t_x+1
        jsr tc_cached_x
        bcc @x_open
        jsr tc_footprint
        bcs @x_blocked
@x_open:
        ldx tc_actor
        lda t_x
        sta a_xl,x
        lda t_x+1
        sta a_xh,x
        lda tc_target
        sta a_floor,x
        lda a_flags,x
        ora #AF_TERRAIN_OK
        sta a_flags,x
        jmp @y
@x_blocked:
        inc tmp7
@y:     lda mv_dy
        ora mv_dy+1
        beq @done
        jsr tc_actor_point
        clc
        lda t_y
        adc mv_dy
        sta t_y
        lda t_y+1
        adc mv_dy+1
        sta t_y+1
        jsr tc_cached_y
        bcc @y_open
        jsr tc_footprint
        bcs @y_blocked
@y_open:
        ldx tc_actor
        lda t_y
        sta a_yl,x
        lda t_y+1
        sta a_yh,x
        lda tc_target
        sta a_floor,x
        lda a_flags,x
        ora #AF_TERRAIN_OK
        sta a_flags,x
        jmp @done
@y_blocked:
        inc tmp7
@done:  lda tmp7
        rts

; Reuse only a previously validated footprint occupying the exact same source
; columns. Sub-quarter motion then needs no source reads. Spawn/teleport and
; classic-grid movement invalidate this flag.
tc_cached_x:
        ldx tc_actor
        lda a_flags,x
        and #AF_TERRAIN_OK
        beq tc_cache_miss
        lda a_xh,x
        cmp t_x+1
        bne tc_cache_miss
        lda a_xl,x
        sta tmp0
        lda t_x
        jmp tc_cached_low
tc_cached_y:
        ldx tc_actor
        lda a_flags,x
        and #AF_TERRAIN_OK
        beq tc_cache_miss
        lda a_yh,x
        cmp t_y+1
        bne tc_cache_miss
        lda a_yl,x
        sta tmp0
        lda t_y
tc_cached_low:
        sta tmp1
        jsr tc_cache_mask
        sta ptr1
        ldx tc_actor
        lda tmp0
        clc
        adc #TC_RADIUS
        sta tmp2
        lda tmp1
        clc
        adc #TC_RADIUS
        eor tmp2
        and ptr1
        bne tc_cache_miss
        lda tmp0
        sec
        sbc #TC_RADIUS
        sta tmp2
        lda tmp1
        sec
        sbc #TC_RADIUS
        eor tmp2
        and ptr1
        bne tc_cache_miss
        lda a_floor,x
        sta tc_target
        clc
        rts
tc_cache_miss:
        sec
        rts

; Outside every base column, source ground changes only at 128-unit field
; boundaries. Retain the finer cache inside or touching any base field box.
; tmp0/tmp1 hold the old/new axis positions and must survive this proof.
.macro TC_FIELD coordinate,destination,subtract
.if subtract
        sec
        lda coordinate
        sbc #TC_RADIUS
        sta destination
        lda coordinate+1
        sbc #0
.else
        clc
        lda coordinate
        adc #TC_RADIUS
        sta destination
        lda coordinate+1
        adc #0
.endif
        asl destination
        rol a
        sta destination
.endmacro
tc_cache_mask:
        TC_FIELD t_x,tmp2,1
        TC_FIELD t_x,tmp3,0
        TC_FIELD t_y,tmp4,1
        TC_FIELD t_y,tmp5,0
        ldx #0
@base:  cpx #TC_STRUCT_COUNT
        beq @ground
        lda tmp3
        cmp tc_field_min_x,x
        bcc @next
        lda tmp2
        cmp tc_field_max_x,x
        bcs @next
        lda tmp5
        cmp tc_field_min_y,x
        bcc @next
        lda tmp4
        cmp tc_field_max_y,x
        bcs @next
        lda #$E0
        rts
@next:  inx
        bne @base
@ground:
        lda #$80
        rts

; Centre and four corners of a conservative source-radius footprint. Choose
; one supporting height and require standing headroom across the whole body.
tc_footprint:
        ldx tc_actor
        lda a_floor,x
        sta tc_oldfloor
        lda #0
        sta tc_target
        lda #255
        sta tc_ceiling
        jsr tc_probe
        bcs @blocked
        clc
        lda t_x
        adc #TC_RADIUS
        sta t_x
        bcc :+
        inc t_x+1
:       clc
        lda t_y
        adc #TC_RADIUS
        sta t_y
        bcc :+
        inc t_y+1
:       jsr tc_probe
        bcs @blocked
        sec
        lda t_x
        sbc #TC_RADIUS*2
        sta t_x
        bcs :+
        dec t_x+1
:       jsr tc_probe
        bcs @blocked
        sec
        lda t_y
        sbc #TC_RADIUS*2
        sta t_y
        bcs :+
        dec t_y+1
:       jsr tc_probe
        bcs @blocked
        clc
        lda t_x
        adc #TC_RADIUS*2
        sta t_x
        bcc :+
        inc t_x+1
:       jsr tc_probe
        bcs @blocked
        sec
        lda t_x
        sbc #TC_RADIUS
        sta t_x
        bcs :+
        dec t_x+1
:       clc
        lda t_y
        adc #TC_RADIUS
        sta t_y
        bcc :+
        inc t_y+1
:       sec
        lda tc_ceiling
        sbc tc_target
        cmp #TC_BODY_HEIGHT
        bcc @blocked
        ; Coarse outdoor terrain keeps the walking experiment's bounded step.
        sec
        lda tc_target
        sbc tc_oldfloor
        bcc @open
        cmp #9
        bcs @blocked
@open:  clc
        rts
@blocked:
        sec
        rts

tc_probe:
        jsr tc_point
        lda t_sx
        cmp #255
        beq @blocked
        cmp tc_target
        bcc :+
        sta tc_target
:       lda t_sy
        cmp tc_ceiling
        bcs :+
        sta tc_ceiling
:       clc
        rts
@blocked:
        sec
        rts

; Query a source column at Classic Q8.8 t_x/y. Outputs floor/ceiling in
; t_sx/t_sy. A floor of 255 means unsupported or blocked at the current layer.
; Only ptr0/ptr1, tmp0..tmp5 and world trace scratch are clobbered.
tc_point:
        lda #255
        sta t_sx
        sta t_sy
        lda t_x+1
        cmp #64
        bcc :+
        rts
:
        lda t_y+1
        cmp #64
        bcc :+
        rts
:
        ; Disjoint source row ranges identify the only possible base. Empty
        ; rows go directly to ground; fine origin/extent checks still run.
        .if TC_STRUCT_COUNT > 0
        ldy t_y+1
        ldx tc_base_by_row,y
        bpl tc_row_candidate
        jmp tc_coarse_floor
        .else
        ldx #0
        .endif
tc_find_base:
        cpx #TC_STRUCT_COUNT
        bne :+
        jmp tc_coarse_floor
:
        lda t_x+1
        cmp tc_column_min_x,x
        TC_BCC tc_next_base
        cmp tc_column_max_x,x
        TC_BCS tc_next_base
        lda t_y+1
        cmp tc_column_min_y,x
        TC_BCC tc_next_base
        cmp tc_column_max_y,x
        TC_BCS tc_next_base
tc_row_candidate:
        sec
        lda t_x
        sbc tc_origin_x_lo,x
        sta tmp0
        lda t_x+1
        sbc tc_origin_x_hi,x
        cmp #8
        TC_BCS tc_next_base
        asl a
        asl a
        asl a
        sta tmp1
        lda tmp0
        lsr a
        lsr a
        lsr a
        lsr a
        lsr a
        ora tmp1
        cmp tc_widths,x
        TC_BCS tc_next_base
        sta tmp4
        sec
        lda t_y
        sbc tc_origin_y_lo,x
        sta tmp0
        lda t_y+1
        sbc tc_origin_y_hi,x
        cmp #8
        TC_BCS tc_next_base
        asl a
        asl a
        asl a
        sta tmp1
        lda tmp0
        lsr a
        lsr a
        lsr a
        lsr a
        lsr a
        ora tmp1
        cmp tc_heights,x
        TC_BCS tc_next_base
        pha                     ; keep source row/base only for rare RLE fallback
        tay
        txa
        pha
        tya
        clc
        adc tc_row_first,x
        tay
        lda tc_row_lo,y
        sta ptr0
        lda tc_row_hi,y
        sta ptr0+1
        lda tmp4
        sta tmp0
        lda tc_oldfloor
        ldx tc_query_mode
        bne @limit
        cmp #255
        beq @lowest
        clc
        adc #TC_STEP
        bcc @limit
@lowest:
        lda #254
@limit: sta t_inc
        lda #<terrain_query_fast
        sta UF_DST
        lda #>terrain_query_fast
        sta UF_DST+1
        lda tc_row_bank,y
        jsr uf_farcall
        cmp #2
        beq @slow
        sta tmp1
        pla
        pla
        lda tmp1
        cmp #0
        beq tc_coarse_floor
        rts
@slow:  pla
        tax
        pla
        asl a
        sta ptr0
        lda #$A8
        sta ptr0+1
        lda tc_payload_offsets,x
        sta tmp1
        lda #<terrain_query_column
        sta UF_DST
        lda #>terrain_query_column
        sta UF_DST+1
        lda tc_banks,x
        jsr uf_farcall
        cmp #0
        beq tc_coarse_floor
tc_point_return:
        rts
tc_next_base:
        inx
        jmp tc_find_base
tc_coarse_floor:
.if TC_STRUCT_COUNT > 0
        ; Blood Gulch excludes base metal from this finer ground field, so it
        ; can support approaches even where the old selected floor has a hole.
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
        lda #<terrain_query_floor
        sta UF_DST
        lda #>terrain_query_floor
        sta UF_DST+1
        lda t_y+1
        lsr a
        lsr a
        lsr a
        lsr a
        clc
        adc #36
        jsr uf_farcall
        jmp tc_ground_result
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
        TC_FAR #42,terrain_query_floor
.endif

tc_ground_result:
        lda tc_query_mode
        beq @done
        lda t_sx
        cmp #255
        beq @hit
        lda tc_oldfloor
        cmp t_sx
        bcc @hit
        lda #0
        beq @store
@hit:   lda #1
@store: sta t_sx
@done:  rts

.include "terrain_game_collision_tables.inc"
.endif
