; Standalone native 2A03/MMC3 transport. Disabled in ordinary builds.
; No generated media or descriptor tables are linked by this module.
.ifdef MENU_DMC_TRANSPORT
.include "menu_stream.inc"
.import menu_stream_acquire, menu_stream_release
.segment "AUDIOCODE"             ; linker MUST place in a fixed window

menu_stream_start:
        cpy #16
        bcc :+
        jmp menu_stream_stop     ; invalid rate fails closed, no masked rate alias
:       php
        sei
        pha
        lda #3                   ; setup/release lock: NMI must not run legacy audio
        sta ms_state
        lda #$0F
        sta $4015
        lda #0
        sta $4010
        sta ms_boundary
        jsr menu_stream_acquire
        pla
        sta ms_next
        stx ms_next+1
        sty ms_rate
        lda #1
        sta ms_state
        tya
        ora #$80                 ; IRQ on; no hardware loop
        sta $4010
        jsr stream_load
        plp
        rts

menu_stream_finish:
        lda #1
        sta ms_boundary          ; atomic request, serviced only at final fetch
        rts

menu_stream_stop:
        php
        sei
        lda #3
        sta ms_state
        lda ms_rate
        and #$0F
        sta $4010                ; disable and acknowledge DMC IRQ, retain rate
        lda #$0F
        sta $4015                ; stop reader; does not reset DAC/output buffer
        lda $F0
        pha
        jsr menu_stream_release  ; restore resident R6 before releasing NMI ownership
        pla
        sta $F0
        sta $8000
        lda #0
        sta ms_boundary
        sta ms_next
        sta ms_next+1
        sta ms_state             ; publish release LAST
        plp
        rts

menu_stream_irq:
        ; DMC IRQ means LAST FETCH, not end of audible output. The current
        ; shifter + buffer must finish unchanged. Never write $4011 here, never
        ; clear $4015 bit 4 and never change rate. Switching R6 is safe now.
        lda ms_state
        cmp #1
        bne stream_end
        lda ms_boundary
        beq stream_load
stream_end:
        lda ms_rate
        and #$0F
        sta $4010                ; ack IRQ without truncating the buffered tail
        lda #2
        sta ms_state             ; keep exclusive ownership until explicit stop
        lda #0
        sta ms_next
        sta ms_next+1
        sta ms_boundary
        rts

stream_load:
        lda ms_next
        ora ms_next+1
        beq stream_end
        lda $F0                  ; private stack save: NMI may use its own shadow
        pha
        ldy #0
        lda #$46
        sta $F0
        sta $8000
        lda (ms_next),y
        sta $8001                ; physical R6 only, no audio_bank_map indirection
        iny
        lda (ms_next),y
        sta $4012
        iny
        lda (ms_next),y
        sta $4013
        iny
        lda (ms_next),y
        sta ms_link_lo
        iny
        lda (ms_next),y
        sta ms_next+1
        lda ms_link_lo
        sta ms_next
        lda #$1F
        sta $4015                ; ack IRQ + rearm reader; buffer/shifter untouched
        pla
        sta $F0
        sta $8000
        rts
.endif
