; Shared zero page scratch.
.segment "ZEROPAGE"
.exportzp ptr0, ptr1, ptr2, tmp0, tmp1, tmp2, tmp3, tmp4, tmp5, tmp6, tmp7
.exportzp m_a, m_b, m_lo, m_hi
ptr0: .res 2
ptr1: .res 2
ptr2: .res 2
tmp0: .res 1
tmp1: .res 1
tmp2: .res 1
tmp3: .res 1
tmp4: .res 1
tmp5: .res 1
tmp6: .res 1
tmp7: .res 1
m_a:  .res 1
m_b:  .res 1
m_lo: .res 1
m_hi: .res 1

.segment "HEADER"
        .byte "NES", $1A
        .byte 32            ; PRG-ROM 32 x 16 KB = 512 KB
        .byte 32            ; CHR-ROM 32 x 8 KB = 256 KB
        .byte $42           ; mapper 4 low nibble, battery
        .byte $08           ; NES 2.0
        .byte $00, $00
        .byte $70           ; 8 KB battery PRG-NVRAM (64 << 7)
        .byte $00, $00, $00, $00, $00
