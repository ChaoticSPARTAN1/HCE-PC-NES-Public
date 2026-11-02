.export base_test, base_lod_case, base_lod_value
.include "base_lod_fixtures.inc"
base_test:
        lda #<BASE_LOD_COUNT
        sta $6F04
        lda #>BASE_LOD_COUNT
        sta $6F05
base_lod_case:
        nop
        lda $6F01
        and #4
        beq @load
        jsr base_lod_world_pose
        bcs @status
@load:
        lda $6F01
        and #2
        beq @project
        jsr base_lod_load_frame
        bcs @status
@project:
        lda $6F01
        and #1
        beq @draw
        jsr base_lod_project
        bcs @status
@draw:
        jsr base_lod_blit
        bcs @status
        lda $6F01
        and #8
        beq @success
        jsr base_lod_patch_attrs
@success:
        clc
@status:
        php
        pla
        sta $6F02
base_lod_value:
        nop
        lda $6F04
        bne :+
        dec $6F05
:       dec $6F04
        lda $6F04
        ora $6F05
        bne base_lod_case
        rts
