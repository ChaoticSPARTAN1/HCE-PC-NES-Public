; PRIVATE standalone MMC3 test-ROM harness. No shipping fixture content.
; Fixture/config/layout are generated ONLY under private/menu-transport by Python.
.include "menu_stream.inc"
.include "menu_irq.inc"
.import audio_init, audio_update, dmc_play, sfx_play
.import fixture_first, fixture_loop, fixture_max
.export reset, nmi, nmi_exit, irq, main_loop, test_ready, audio_bank_map
.segment "HEADER"
.byte "NES", $1A, 4, 1, $40, 0, 0,0,0,0,0,0,0,0
.segment "AUDIOCODE"
audio_bank_map: .byte 4
reset:
        sei
        cld
        ldx #$FF
        txs
        lda #0
        sta $2000
        sta $2001
        sta $4010
        sta $E000
        lda #$40
        sta $4017
        lda #$80
        sta $A001
        bit $2002
@v1:    bit $2002
        bpl @v1
@v2:    bit $2002
        bpl @v2
        lda #$A5
        ldx #0
@guard: sta $0000,x
        sta $0100,x
        sta $0400,x
        sta $0500,x
        sta $0600,x
        sta $0700,x
        inx
        bne @guard
        lda #$60
        sta $01
        lda #0
        sta $00
        tay
        lda #$A5
@wram:  sta ($00),y
        iny
        bne @wram
        inc $01
        ldx $01
        cpx #$80
        bne @wram
        lda #$47
        sta $F0
        sta $8000
        lda #4
        sta $8001
        jsr audio_init
        lda #$A5
        ldx #14
@zap:   sta $0719,x
        dex
        bpl @zap
        sta $0778
        sta $0779
        sta $ED
        sta $EE
        sta $EF
        lda #0
        ldx #15
@comm:  sta $0300,x
        dex
        bpl @comm
        ; Short real rendering/NMI/MMC3 IRQ load, not a simulated IRQ source.
        lda #$88
        sta $2000
        lda #$18
        sta $2001
        cli
test_ready:
main_loop:
        lda #$47
        sta $F0
        sta $8000
        lda $0305
        eor #1
        and #1
        ora #4
        sta $0305
        sta $8001
        cmp $A7FF                  ; physical R7 bank identity
        beq :+
        inc $0306
:       lda $0300
        beq main_loop
        cmp #1
        bne :+
        lda #<fixture_first
        ldx #>fixture_first
        bne @start
:       cmp #2
        bne :+
        lda #<fixture_loop
        ldx #>fixture_loop
        bne @start
:       cmp #7
        bne :+
        lda #<fixture_max
        ldx #>fixture_max
@start: ldy $0302
        jsr menu_stream_start
        jmp @done
:       cmp #3
        bne :+
        jsr menu_stream_stop
        jmp @done
:       cmp #4
        bne :+
        jsr menu_stream_finish
        jmp @done
:       cmp #5
        bne :+
        lda #0
        jsr dmc_play
        jmp @done
:       cmp #6
        bne @done
        lda #0
        jsr sfx_play
@done:  lda #0
        sta $0300
        inc $0301
        jmp main_loop

nmi:
        pha
        txa
        pha
        tya
        pha
        inc $0303
        lda $0303
        and #1
        sta $0304                  ; atomic MMC3/Zapper-like source mode change
        lda $0309                  ; negative fixture: intentionally unsafe NMI
        beq :+
        ldx #200
@late:  dex
        bne @late
:       lda #$42
        sta $8000
        lda #0
        sta $8001
        jsr audio_update           ; real production ownership/preemption path
        lda #30
        sta $C000
        sta $C001
        sta $E001
        lda $F0
        sta $8000
        pla
        tay
        pla
        tax
        pla
nmi_exit:
        rti
irq:
        MENU_DMC_IRQ_ROUTE mapper_irq
mapper_irq:
        pha
        sta $E000                  ; only the MMC3 path acknowledges MMC3
        lda $0304
        beq @mode0
        inc $0308
        jmp @restore
@mode0: inc $0307
@restore:
        lda #$43
        sta $8000
        lda #0
        sta $8001
        lda $F0
        sta $8000
        pla
        rti
.segment "VECTORS"
.word nmi, reset, irq
