; Full-game services called by the replicated native renderer at block boundaries.
.ifdef TERRAIN_GAME
.include "../core/defs.inc"
.include "../core/engine.inc"
.include "game.inc"
.importzp last_nmi,tick_acc,tick_pad,tick_edge
.import tick_ext,tick_xedge,pad_ext,pad_xnew
.import bots_think,game_tick,proj_update,uf_farcall,pal_buffer
.import hud_update
.import render_occlusion,render_view,terrain_game_view
.import render_skies,sky_camera
.importzp cam_ang
.import a_floor,terrain_camera_floor
.import look_apply
.importzp ov_cam
.importzp map_id
.importzp pal_dirty
.export terrain_game_yield,terrain_game_palette,terrain_game_dispatch
.export terrain_game_skies
UF_DST=$C6
.macro TR_CALL bank,target
        lda #<target
        sta UF_DST
        lda #>target
        sta UF_DST+1
        lda #bank
        jsr uf_farcall
.endmacro
.segment "WBSS"
native_hud_nmi: .res 1
.segment "BANK00"
terrain_game_dispatch:
        ldx ov_cam
        lda cam_ang
        sta sky_camera,x
        lda map_id
        cmp #TERRAIN_MAP_ID
        beq :+
        jmp render_view
:       jsr render_occlusion
        ldx ov_cam
        lda a_floor,x
        sta terrain_camera_floor
        TR_CALL 35,terrain_game_view
        rts

terrain_game_skies:
        TR_CALL 47,render_skies
        rts

terrain_game_palette:
        ldx #15
@pal:   lda tr_game_palette,x
        sta pal_buffer,x
        dex
        bpl @pal
        lda #1
        sta pal_dirty
        rts
.include "terrain_game_palette.inc"

terrain_game_yield:
        lda nmi_count
        cmp last_nmi
        bne @time
        lda tick_acc
        cmp #2
        bcs @time
        rts                     ; no new simulation or HUD work within this video frame
@time:
        jsr look_apply
        lda nmi_count
        sec
        sbc last_nmi
        clc
        adc tick_acc
        bcs @cap_debt
        cmp #9
        bcc :+
@cap_debt:
        lda #8                  ; bounded debt; overloaded ticks cannot wrap it
:       sta tick_acc
        lda nmi_count
        sta last_nmi
        lda tick_acc
        cmp #2
        bcs @again
        rts                     ; the unchanged HUD need not be rebuilt at 60 Hz
@again:
        lda tick_acc
        cmp #2
        bcc @return
        sec
        sbc #2
        sta tick_acc
        ldx #1
@input:
        lda pad_held,x
        and #<~BTN_START
        sta tick_pad,x
        lda pad_new,x
        and #<~BTN_START
        sta tick_edge,x
        lda pad_new,x
        and #BTN_START          ; main frame handles pause / overview after rendering
        sta pad_new,x
        lda pad_ext,x
        sta tick_ext,x
        lda pad_xnew,x
        sta tick_xedge,x
        lda #0
        sta pad_xnew,x
        dex
        bpl @input
        TR_CALL 3,bots_think
        TR_CALL 1,game_tick
        TR_CALL 13,proj_update
        ; Consume only the bounded snapshot of elapsed time. At most four
        ; ticks run here, so even slow combat returns to the terrain picture.
        jmp @again
@return:
        ; The native picture yields many times before one view is ready. HUD
        ; rebuilding at every simulation tick repeats the same expensive work.
        ; Limit HUD production to 7.5 Hz while retaining every 30 Hz game tick
        ; and the per-video-frame turning/input latch above.
        lda nmi_count
        sec
        sbc native_hud_nmi
        cmp #8
        bcc @hud_done
        lda nmi_count
        sta native_hud_nmi
        TR_CALL 0,hud_update
@hud_done:
        rts
.endif
