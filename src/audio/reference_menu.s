; Exact per-video-frame APU states captured from the user-selected earlier ROM.
; No score, guessed pitches, instruments or media bytes are written in source.
.ifdef REFERENCE_MENU_AUDIO
.include "ids.inc"
.include "menu_stream.inc"
.import map_r6
.export reference_menu_request, reference_menu_stop, reference_menu_tick
.export reference_menu_started, reference_menu_tick_done

; Reuse legacy music-only RAM; SOURCE_MENU_AUDIO excludes its old sequencer.
; Never touch $0719-$0727 or $0778-$0779 (Zapper state).
ref_ptr_lo=$0700
ref_ptr_hi=$0704
ref_repeat=$0708
ref_block=$070C
ref_vol=$0710
ref_low=$0714
ref_high=$0728
ref_active=$0774
s_prio=$074C
o_vol=$075C
o_lo=$0760
o_hi=$0764
o_last=$0768
req_dmc=$0773
rp=$E0
mask=$E2
audio_r6=$E4
channel=$E5
mapped=$E6

.segment "AUDIOCODE"
reference_menu_request:
        cmp #SONG_MENU
        beq @menu
        jmp reference_menu_stop
@menu:  pha
        txa
        pha
        tya
        pha
        php
        sei
        lda ref_active
        bne reference_menu_request_done
        lda #3
        sta ms_state          ; NMI cannot see a partially published start
        lda #$0F
        sta $4015             ; release any old postgame sample before R6 reads
        lda #$FF
        sta req_dmc
        ldx #3
@init:  lda ref_start_lo,x
        sta ref_ptr_lo,x
        lda ref_start_hi,x
        sta ref_ptr_hi,x
        lda ref_start_block,x
        sta ref_block,x
        lda #0
        sta ref_repeat,x
        sta ref_vol,x
        sta ref_low,x
        sta ref_high,x
        sta s_prio,x
        lda #$FF
        sta o_last,x
        dex
        bpl @init
        lda #1
        sta ref_active
reference_menu_started:
        lda #0
        sta ms_state
reference_menu_request_done:
        plp
        pla
        tay
        pla
        tax
        pla
        rts

reference_menu_stop:
        pha
        txa
        pha
        tya
        pha
        php
        sei
        lda #3
        sta ms_state
        lda #0
        sta ref_active
        ldx #3
@mute:  lda ref_silent,x
        sta o_vol,x
        dex
        bpl @mute
        lda #$30
        sta $4000
        sta $4004
        sta $400C
        lda #$80
        sta $4008
        lda #0
        sta ms_state
        plp
        pla
        tay
        pla
        tax
        pla
        rts

reference_menu_tick:
        lda ref_active
        bne :+
        rts
:       lda $4015
        and #$10
        beq :+
        rts                   ; never bank-switch under sample DMA
:       lda #$FF
        sta mapped
        ldx #0
@next:  lda ref_repeat,x
        beq @record
        dec ref_repeat,x
        jmp @apply
@record:
        jsr ref_get
        cmp #$FF
        bne @mask
        lda ref_loop_block,x
        sta ref_block,x
        lda ref_loop_lo,x
        sta ref_ptr_lo,x
        lda ref_loop_hi,x
        sta ref_ptr_hi,x
        jmp @record
@mask:  cmp #0
        bne @changes
        jsr ref_get
        sec
        sbc #1
        sta ref_repeat,x
        jmp @apply
@changes:
        sta mask
        lsr mask
        bcc :+
        jsr ref_get
        sta ref_vol,x
:       lsr mask
        bcc :+
        jsr ref_get
        sta ref_low,x
:       lsr mask
        bcc @apply
        jsr ref_get
        sta ref_high,x
@apply: lda s_prio,x
        bne @owned            ; SFX steals its channel; music clocks keep going
        lda ref_vol,x
        sta o_vol,x
        lda ref_low,x
        sta o_lo,x
        lda ref_high,x
        sta o_hi,x
@owned: inx
        cpx #4
        bne @next
        ; Every subsequent sample/SFX request sees a compatible resident bank.
        ; Samples were inactive throughout this serialized CPU-read window.
        lda #0
        sta audio_r6
        jsr map_r6
reference_menu_tick_done:
        rts

; Read one byte from a proven PRG tail; code remains in the fixed window.
; Preserves channel X and the decoder mask. Physical blocks can cross banks,
; while all channel/loop pointers come from the post-link packing receipt.
ref_get:
        stx channel
        ldy ref_block,x
        lda ref_ptr_lo,x
        cmp ref_block_end_lo,y
        bne @at
        lda ref_ptr_hi,x
        cmp ref_block_end_hi,y
        bne @at
        inc ref_block,x
        ldy ref_block,x
        lda ref_block_lo,y
        sta ref_ptr_lo,x
        lda ref_block_hi,y
        sta ref_ptr_hi,x
@at:    lda ref_ptr_lo,x
        sta rp
        lda ref_ptr_hi,x
        sta rp+1
        lda ref_block_bank,y
        cmp mapped
        beq @mapped
        sta mapped
        ldx #$46
        stx $F0
        stx $8000
        sta $8001
@mapped:
        ldy #0
        lda (rp),y
        pha
        ldx channel
        inc ref_ptr_lo,x
        bne :+
        inc ref_ptr_hi,x
:       pla
        rts

ref_silent: .byte $30,$30,$80,$30
.include "reference_menu_data.inc"
.endif
