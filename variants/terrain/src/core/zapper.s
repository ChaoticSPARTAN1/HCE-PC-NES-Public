; Device signature and trigger sampling live in fixed CODE, called by NMI.
.include "defs.inc"
.include "zapper.inc"
.ifdef SOURCE_MENU_AUDIO
.include "../audio/menu_stream.inc"
.export zap_poll_cached
.endif
.export zap_poll, zap_apply, zap_sample_trigger
.import cfg_humans
.ifdef TERRAIN_GAME
; Six optical boxes occupy $0780..$079D. The remaining ui_buf byte is
; gameplay-only here; menus reclaim the whole buffer after the match.
zap_charge_hold = $079E
.else
.segment "BSS2"
zap_charge_hold: .res 1
.endif
.segment "CODE"
zap_poll:
.ifdef SOURCE_MENU_AUDIO
        lda ms_state
        beq :+
        rts                     ; stream's OAM-synchronized reader samples ports
:
.endif
        lda #$18
        sta zap_scan
        lda #0
        sta zap_any
        lda #1
        sta JOY1
        lsr a
        sta JOY1
        ldy #9
@sample:
        lda JOY2
        and #$18
        pha
        ora zap_any
        sta zap_any
        pla
        and zap_scan
        sta zap_scan
        dey
        bne @sample
.ifdef SOURCE_MENU_AUDIO
zap_poll_cached:
.endif
        lda zap_scan
        and #8
        beq @absent
        lda zap_any
        and #$10
        bne @trigger
        lda zap_count
        cmp #30
        bcs @found
        inc zap_count
        bne @trigger
@found: lda #1
        sta zap_device
        bne @trigger
@absent:
        ; Light during gameplay is expected. Only a menu's vblank signature
        ; can remove a detected device; require a full second, not one read.
        lda ppu_mode
        bne @trigger
        lda zap_count
        beq :+
        dec zap_count
        bne @trigger
:       lda #0
        sta zap_device
@trigger:
        lda zap_any
        and #$10
        tay
        beq @released
        lda zap_raw
        bne @save
        lda zap_device
        bne @edge
        lda zap_choice
        cmp #2
        bne @save
@edge:  lda zap_edge
        ora #1
        sta zap_edge
@save:  sty zap_raw
        rts
@released:
        lda zap_raw
        beq :+
        lda zap_edge
        ora #2
        sta zap_edge
:
        sty zap_raw
        rts

; Called when applying lobby settings. AUTO is the power-on default.
zap_apply:
        lda #0
        sta zap_active
        sta zap_edge
        sta zap_shot
        sta zap_charge_hold
        sta zap_ready
        sta zap_cursor_t
        sta zap_result
        lda cfg_humans
        cmp #1
        bne @r
        lda zap_choice
        cmp #1
        beq @r
        cmp #2
        beq @on
        lda zap_device
        beq @r
@on:    lda #1
        sta zap_active
@r:     rts

; Gameplay only needs the physical trigger; full device detection stays in menus.
.ifdef SOURCE_MENU_AUDIO
.segment "AUDIOCODE"
.endif
zap_sample_trigger:
        lda zap_cursor_t
        beq :+
        dec zap_cursor_t
:
.ifdef SOURCE_MENU_AUDIO
        lda ms_state
        beq @physical
        lda zap_any             ; never issue an unsynchronized stream I/O read
        jmp @sampled
@physical:
.endif
        lda JOY2
.ifdef SOURCE_MENU_AUDIO
@sampled:
.endif
        and #$10
        tay
        beq @released
        lda zap_raw
        bne @save
        lda zap_edge
        ora #1
        sta zap_edge
@save:  sty zap_raw
        rts
@released:
        lda zap_raw
        beq @save
        lda zap_edge
        ora #2
        sta zap_edge
        jmp @save
