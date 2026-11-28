.export base_test, base_polygon_case, base_polygon_value
.export base_scene_case, base_scene_value
.include "base_polygon_fixtures.inc"
base_test:
        lda #<BASE_POLYGON_COUNT
        sta $6F04
        lda #>BASE_POLYGON_COUNT
        sta $6F05
        ora $6F04
        beq base_scene_start
base_polygon_case:
        nop
        lda $6F01
        beq @near
        cmp #2
        beq @full
        jsr base_project_polygon
        jmp @value
@full:  jsr base_clip_polygon
        jmp @value
@near:  jsr base_clip_near_polygon
@value: php
        pla
        sta $6F02
base_polygon_value:
        nop
        lda $6F04
        bne :+
        dec $6F05
:       dec $6F04
        lda $6F04
        ora $6F05
        bne base_polygon_case
base_scene_start:
        lda #BASE_SCENE_COUNT
        sta $6F04
        beq base_scene_done
base_scene_case:
        nop
        jsr base_cache_clear
        jsr base_walk
        php
        pla
        sta $6F02
base_scene_value:
        nop
        dec $6F04
        bne base_scene_case
base_scene_done:
        rts
