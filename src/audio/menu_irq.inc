; Optional IRQ-vector front end. Only DMC owns $4015 bit 7. Frame IRQ must
; already be inhibited ($4017=$40). No MMC3 acknowledge on the DMC path:
; simultaneous MMC3/Zapper remains pending and takes the original vector next.
.include "menu_stream.inc"
.macro MENU_DMC_IRQ_ROUTE other
        .local mapper, dmc
        pha
.ifdef SOURCE_MENU_AUDIO
        ; Source playback has exclusive IRQ ownership (menu MMC3 IRQ disabled).
        ; Reading $4015 here can corrupt a concurrent DMC DMA/internal I/O read.
        lda ms_state
        bne dmc
.endif
        bit $4015
        bpl mapper
dmc:
        txa
        pha
        tya
        pha
        jsr menu_stream_irq
        pla
        tay
        pla
        tax
        pla
        rti
mapper:
        pla
        jmp other
.endmacro
