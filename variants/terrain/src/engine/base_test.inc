; Only in --base-test; runs before the menu owns C0-DF or staging buffers.
.export base_test, base_stream_value, base_math_value, base_invalid_value, base_invalid_window
.export base_project_case, base_project_value
.export base_world_case, base_world_value
.export base_clip_case, base_clip_value
.export base_math_case
.export base_triangle_case, base_triangle_value
.export base_source_case, base_source_value
.export base_walk_case, base_walk_value
.export base_copy_case, base_copy_value
.export base_wide_case, base_wide_value, base_prepare_case, base_prepare_value
.export base_integrated_case, base_integrated_value
bt_left = $D0
bt_cases = $6F00
bt_op = $6F01
bt_status = $6F02
bt_actual = $6F03
bt_proj_left = $6F04
bt_world_status = $6F06

base_test:
        lda #0
        sta b_a
        sta b_a+1
        jsr base_seek
        lda #<BASE_GEOMETRY_BYTES
        sta bt_left
        lda #>BASE_GEOMETRY_BYTES
        sta bt_left+1
bt_read_loop:
        jsr base_get8
base_stream_value:
        nop                    ; test harness observes A and carry here
        lda bt_left
        bne :+
        dec bt_left+1
:       dec bt_left
        lda bt_left
        ora bt_left+1
        bne bt_read_loop
        ; Exercise invalid pointers without ever mapping unrelated code.
        lda #34
        sta b_bank
        jsr base_get8
        sta bt_actual
        php
        pla
        sta bt_status
base_invalid_value:
        nop
        lda #BASE_FIRST_BANK
        sta b_bank
        lda #$C0
        sta b_ptr+1
        jsr base_get8
        sta bt_actual
        php
        pla
        sta bt_status
base_invalid_window:
        nop
        lda #BASE_FIXTURE_COUNT
        sta bt_cases
base_math_case:
        nop                     ; host supplies the arithmetic operands
        lda bt_op
        beq @unsigned
        cmp #1
        beq @signed
        cmp #3
        beq @project
        jsr base_div32
        jmp bt_math_flags
@unsigned:
        jsr base_mul16
        jmp bt_math_flags
@signed:
        jsr base_smul16
        jmp bt_math_flags
@project:
        ldx #7
@point: lda b_a,x
        sta b_depth,x
        dex
        bpl @point
        lda #0
        sta b_screen_x
        sta b_screen_x+1
        sta b_screen_y
        sta b_screen_y+1
        jsr base_project
        lda b_screen_x
        sta b_product
        lda b_screen_x+1
        sta b_product+1
        lda b_screen_y
        sta b_product+2
        lda b_screen_y+1
        sta b_product+3
bt_math_flags:
        php
        pla
        sta bt_status
base_math_value:
        nop
        dec bt_cases
        bne base_math_case
        lda #<BASE_PROJECT_COUNT
        sta bt_proj_left
        lda #>BASE_PROJECT_COUNT
        sta bt_proj_left+1
base_project_case:
        nop                     ; host supplies a real source-view camera point
        jsr base_project
        php
        pla
        sta bt_status
base_project_value:
        nop
        lda bt_proj_left
        bne :+
        dec bt_proj_left+1
:       dec bt_proj_left
        lda bt_proj_left
        ora bt_proj_left+1
        bne base_project_case
        lda #$00
        sta b_work
        lda #$61
        sta b_work+1
        lda #<BASE_WORLD_COUNT
        sta bt_proj_left
        lda #>BASE_WORLD_COUNT
        sta bt_proj_left+1
base_world_case:
        nop                     ; host supplies source XYZ/camera/sin/cos
        lda #$FF
        sta bt_world_status
        jsr base_transform
        php
        pla
        sta bt_status
        and #1
        bne base_world_value
        jsr base_project
        php
        pla
        sta bt_world_status
base_world_value:
        nop
        lda bt_proj_left
        bne :+
        dec bt_proj_left+1
:       dec bt_proj_left
        lda bt_proj_left
        ora bt_proj_left+1
        bne base_world_case
        lda #<BASE_CLIP_COUNT
        sta bt_proj_left
        lda #>BASE_CLIP_COUNT
        sta bt_proj_left+1
base_clip_case:
        nop                     ; host supplies a camera-space edge
        jsr base_clip_edge
        php
        pla
        sta bt_status
base_clip_value:
        nop
        lda bt_proj_left
        bne :+
        dec bt_proj_left+1
:       dec bt_proj_left
        lda bt_proj_left
        ora bt_proj_left+1
        bne base_clip_case
        lda #<BASE_TRIANGLE_COUNT
        sta bt_proj_left
        lda #>BASE_TRIANGLE_COUNT
        sta bt_proj_left+1
base_triangle_case:
        nop                     ; host supplies a screen triangle and stage
        jsr base_triangle
base_triangle_value:
        nop
        lda bt_proj_left
        bne :+
        dec bt_proj_left+1
:       dec bt_proj_left
        lda bt_proj_left
        ora bt_proj_left+1
        bne base_triangle_case
        lda #<BASE_SOURCE_TRIANGLE_COUNT
        sta bt_proj_left
        lda #>BASE_SOURCE_TRIANGLE_COUNT
        sta bt_proj_left+1
base_source_case:
        nop                     ; host provides a source-view screen triangle
        jsr base_triangle
base_source_value:
        nop
        lda bt_proj_left
        bne :+
        dec bt_proj_left+1
:       dec bt_proj_left
        lda bt_proj_left
        ora bt_proj_left+1
        bne base_source_case
        lda #BASE_WALK_COUNT
        sta bt_cases
base_walk_case:
        nop                     ; host supplies the real packed-tree descriptor
        jsr base_walk
        php
        pla
        sta bt_status
base_walk_value:
        nop
        dec bt_cases
        bne base_walk_case
        lda #BASE_COPY_COUNT
        sta bt_cases
base_copy_case:
        nop                     ; host supplies a bounded record-read request
        ldx bt_op
        jsr base_copy_record
        php
        pla
        sta bt_status
base_copy_value:
        nop
        dec bt_cases
        bne base_copy_case
        lda #<BASE_WIDE_COUNT
        sta bt_proj_left
        lda #>BASE_WIDE_COUNT
        sta bt_proj_left+1
base_wide_case:
        nop
        jsr base_project_wide
        php
        pla
        sta bt_status
base_wide_value:
        nop
        lda bt_proj_left
        bne :+
        dec bt_proj_left+1
:       dec bt_proj_left
        lda bt_proj_left
        ora bt_proj_left+1
        bne base_wide_case
        lda #<BASE_PREPARE_COUNT
        sta bt_proj_left
        lda #>BASE_PREPARE_COUNT
        sta bt_proj_left+1
base_prepare_case:
        nop
        lda bt_op
        beq :+
        jsr base_cache_clear
:       jsr base_prepare_face
        php
        pla
        sta bt_status
base_prepare_value:
        nop
        lda bt_proj_left
        bne :+
        dec bt_proj_left+1
:       dec bt_proj_left
        lda bt_proj_left
        ora bt_proj_left+1
        bne base_prepare_case
        lda #BASE_INTEGRATED_COUNT
        sta bt_cases
base_integrated_case:
        nop
        jsr base_cache_clear
        jsr base_walk
        php
        pla
        sta bt_status
base_integrated_value:
        nop
        dec bt_cases
        bne base_integrated_case
        rts

.include "base_fixtures.inc"
