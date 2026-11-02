; Standalone CNROM colour/heightfield display probe. No gameplay or saves.
.segment "HEADER"
.byte "NES",$1A,2,4,$30,0
.res 8,0
.segment "ZEROPAGE"
ptr: .res 2
frame: .res 1
view: .res 1
previous: .res 1
buttons: .res 1
.segment "CODE"
.export reset, load_done, view, frame
reset:
    sei
    cld
    ldx #$40
    stx $4017
    ldx #$FF
    txs
    inx
    stx $2000
    stx $2001
    stx $4010
    stx $4015
    bit $2002
@warm1:
    bit $2002
    bpl @warm1
    txa
@clear:
    sta $0000,x
    sta $0100,x
    sta $0200,x
    sta $0300,x
    sta $0400,x
    sta $0500,x
    sta $0600,x
    sta $0700,x
    inx
    bne @clear
@warm2:
    bit $2002
    bpl @warm2
    jsr load_view
@loop:
    lda frame
@wait:
    cmp frame
    beq @wait
    lda #1
    sta $4016
    lsr a
    sta $4016
    sta buttons
    ldx #8
@read:
    lda $4016
    lsr a
    rol buttons
    dex
    bne @read
    lda previous
    eor #$FF
    and buttons
    and #$CF                  ; A/B and directions; one change per press
    beq @held
    inc view
    lda view
    and #3
    sta view
    jsr load_view
@held:
    lda buttons
    sta previous
    jmp @loop

load_view:
    lda #0
    sta $2000
    sta $2001
    ldx view
    lda bank_values,x
    sta bank_values,x         ; CNROM bus conflicts: ROM byte equals bank
    lda nt_lo,x
    sta ptr
    lda nt_hi,x
    sta ptr+1
    bit $2002
    lda #$20
    sta $2006
    lda #0
    sta $2006
    tay
    ldx #4
@page:
    lda (ptr),y
    sta $2007
    iny
    bne @page
    inc ptr+1
    dex
    bne @page
    lda #$3F
    sta $2006
    lda #0
    sta $2006
    ldx #0
@palette:
    lda palette,x
    sta $2007
    inx
    cpx #32
    bne @palette
    bit $2002
    lda #0
    sta $2005
    sta $2005
    lda #$80
    sta $2000
    lda #$0A
    sta $2001
load_done:
    rts
nmi:
    inc frame
    rti
irq:
    rti
.segment "RODATA"
bank_values: .byte 0,1,2,3
nt_lo: .lobytes nametable0,nametable1,nametable2,nametable3
nt_hi: .hibytes nametable0,nametable1,nametable2,nametable3
palette: .incbin "probe-palette.bin"
nametable0: .incbin "probe-0.nt"
nametable1: .incbin "probe-1.nt"
nametable2: .incbin "probe-2.nt"
nametable3: .incbin "probe-3.nt"
.segment "VECTORS"
.word nmi,reset,irq
.segment "CHR"
.incbin "probe-0.chr"
.incbin "probe-1.chr"
.incbin "probe-2.chr"
.incbin "probe-3.chr"
