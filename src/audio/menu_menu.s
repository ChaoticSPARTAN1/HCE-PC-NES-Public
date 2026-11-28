; Source-menu lifetime. No media or handwritten descriptor arrays in source.
.ifdef SOURCE_MENU_AUDIO
.ifdef REFERENCE_MENU_AUDIO
.import reference_menu_request, reference_menu_stop
.export source_menu_request, source_menu_stop
.segment "AUDIOCODE"
source_menu_request:
        jmp reference_menu_request
source_menu_stop:
        jmp reference_menu_stop
.else
.include "menu_stream.inc"
.include "ids.inc"
.export source_menu_request, source_menu_stop
.segment "AUDIOCODE"

; music_play compatibility: only MENU is supported. Ambient/postgame/stop
; requests release ownership; no title music is assigned to those contexts.
; Preserve X/Y and caller I flag, including an interrupt during acquisition.
source_menu_request:
        cmp #SONG_MENU
        beq @menu
        jmp source_menu_stop
@menu:  pha
        txa
        pha
        tya
        pha
        php
        sei
        lda ms_state
        bne @done
        lda #64
        sta $4011
        lda #<source_menu_first
        ldx #>source_menu_first
        ldy #0                   ; NTSC 4181.712 Hz, whole PCM rate-0 bake
        jsr menu_stream_start
@done:  plp
        pla
        tay
        pla
        tax
        pla
        rts

source_menu_stop:
        pha
        txa
        pha
        tya
        pha
        jsr menu_stream_stop
        pla
        tay
        pla
        tax
        pla
        rts

.include "menu_descriptors.inc"
.endif
.endif
