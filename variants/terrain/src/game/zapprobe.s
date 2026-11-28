; Optical target test for one-player Zapper games (BANK34).
; Freeze the completed frame, reject light on a black reference, then illuminate
; one visible actor rectangle at a time. Poll the sensor throughout each frame.
; No position is invented from the trigger bit; off-target shots really miss.
.include "../core/defs.inc"
.include "../core/engine.inc"
.include "../core/zapper.inc"
.include "game.inc"
.import wait_nmi, ppu_off, clear_nametables, pal_buffer
.import disp_chr, actor_rel, atan2
.importzp pal_dirty
.export zap_probe

; Menu zero page is available while gameplay owns the display.
zp_box = $C0
zp_col = $C1
zp_row = $C2
zp_end = $C3
zp_tile = $C4
zp_light = $C5
zp_frame = $C6
zp_left = $C7
zp_right = $C8
zp_top = $C9
zp_bottom = $CA

.segment "BANK34"
zap_probe:
        lda #$FF
        sta zap_target
        lda #2
        sta zap_result
        lda #0
        sta zap_ready
        ldx #31
@save:  lda pal_buffer,x
        sta STAGE0,x
        lda #$0F
        sta pal_buffer,x
        dex
        bpl @save
        lda #$30
        sta pal_buffer+1
        lda #0
        sta disp_chr
        lda #2
        sta disp_chr+1
        lda #1
        sta pal_dirty
        jsr clear_nametables
        lda #$80
        sta ppu_ctrl_shadow
        lda #$0A
        sta ppu_mask_shadow
        jsr zap_light_frame
        lda zp_light
        beq :+
        jmp @restore         ; ambient light / stuck sensor: fail closed
:
        lda #0
        sta zp_box
@next:  lda zp_box
        ; Each record is five bytes, sorted by draw order (nearest first).
        ldx zap_n
        bne :+
        jmp @restore
:
        stx zp_end
        lda #0
@size:  clc
        adc #5
        dex
        bne @size
        cmp zp_box
        beq @restore
        jsr ppu_off
        lda #$55             ; solid colour-1 combo tile
        sta zp_tile
        jsr zap_rect
        lda #$0A
        sta ppu_mask_shadow
        jsr zap_light_frame
        lda zp_light
        bne @hit
        ; Small/distant targets get a second scan, without moving the frozen
        ; rectangle or accepting a crosshair-assisted hit.
        jsr zap_light_frame
        lda zp_light
        beq @miss
@hit:
        ldx zp_box
        lda ZAP_BOXES,x
        sta zap_target
        lda ZAP_BOXES+1,x
        clc
        adc ZAP_BOXES+3,x
        ror a
        sta zap_cursor_x
        lda ZAP_BOXES+2,x
        clc
        adc ZAP_BOXES+4,x
        ror a
        sta zap_cursor_y
        lda #30
        sta zap_cursor_t
        lda #1
        sta zap_result
        lda zap_target
        tay
        ldx #0
        jsr actor_rel
        bcs @restore
        jsr atan2
        sta zap_angle
        jmp @restore
@miss:  jsr ppu_off
        lda #0
        sta zp_tile
        jsr zap_rect
        lda #$0A
        sta ppu_mask_shadow
        ; A complete black frame clears the sensor's persistence before the
        ; next target. Reject light here as well, including a stuck-low sensor.
        jsr zap_light_frame
        lda zp_light
        bne @restore
        lda zp_box
        clc
        adc #5
        sta zp_box
        jmp @next
@restore:
        jsr ppu_off
        ldx #31
@pal:   lda STAGE0,x
        sta pal_buffer,x
        dex
        bpl @pal
        lda #1
        sta pal_dirty
        rts

; Screen-space bounds of the emitted actor cells, rounded to BG tile boundaries.
; Rectangle lies inside the single-player view; all attributes are palette 0.
zap_rect:
        ldx zp_box
        jsr zap_bounds
        lda zp_top
        sta zp_row
@row:   lda PPUSTATUS
        lda zp_row
        lsr a
        lsr a
        lsr a
        clc
        adc #$20
        sta PPUADDR
        lda zp_left
        sta zp_col
        lda zp_row
        asl a
        asl a
        asl a
        asl a
        asl a
        ora zp_col
        sta PPUADDR
        lda zp_right
        sta zp_end
@col:   lda zp_tile
        sta PPUDATA
        inc zp_col
        lda zp_col
        cmp zp_end
        bcc @col
        inc zp_row
        lda zp_bottom
        cmp zp_row
        bne @row
        rts

; A narrow sprite can illuminate too few CRT lines for a reliable optical
; response. Add four pixels of tolerance and require at least 24x24 pixels,
; clipped to the actual solo view. Keep original bounds for the feedback cue.
zap_bounds:
        lda ZAP_BOXES+1,x
        sec
        sbc #4
        lsr a
        lsr a
        lsr a
        cmp #2
        bcs :+
        lda #2
:       sta zp_left
        lda ZAP_BOXES+3,x
        clc
        adc #11
        lsr a
        lsr a
        lsr a
        cmp #31
        bcc :+
        lda #30
:       sta zp_right
        sec
        sbc zp_left
        cmp #3
        bcs @vertical
        lda zp_left
        clc
        adc #3
        cmp #31
        bcc :+
        lda #27
        sta zp_left
        lda #30
:       sta zp_right
@vertical:
        lda ZAP_BOXES+2,x
        sec
        sbc #4
        lsr a
        lsr a
        lsr a
        cmp #4
        bcs :+
        lda #4
:       sta zp_top
        lda ZAP_BOXES+4,x
        clc
        adc #11
        lsr a
        lsr a
        lsr a
        cmp #25
        bcc :+
        lda #24
:       sta zp_bottom
        sec
        sbc zp_top
        cmp #3
        bcs @r
        lda zp_top
        clc
        adc #3
        cmp #25
        bcc :+
        lda #21
        sta zp_top
        lda #24
:       sta zp_bottom
@r:     rts

; Start after an NMI, poll D3 until the following NMI. The sensor pulse can
; last only a few scanlines, so one read per frame would lose legitimate hits.
zap_light_frame:
        jsr wait_nmi
        lda nmi_count
        sta zp_frame
        lda #0
        sta zp_light
@poll:  lda JOY2
        and #8
        bne :+
        lda #1
        sta zp_light
:       lda nmi_count
        cmp zp_frame
        beq @poll
        rts
