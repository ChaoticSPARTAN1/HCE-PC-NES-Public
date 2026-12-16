; NES 2.0 Header: Mapper 5 (MMC5), 1024 KiB PRG, 1024 KiB CHR, 8 KiB Battery PRG-RAM
.segment "HEADER"
    .byte "NES", $1A
    .byte 64            ; PRG-ROM:  64 x 16 KiB = 1024 KiB
    .byte 128           ; CHR-ROM: 128 x  8 KiB = 1024 KiB
    .byte $52           ; Flags 6: Mapper low nibble 5, Battery RAM ($02)
    .byte $08           ; Flags 7: NES 2.0 identifier ($08), Mapper high nibble 0
    .byte $00           ; Flags 8: Mapper/Submapper
    .byte $00           ; Flags 9: PRG/CHR MSB
    .byte $70           ; Flags 10: PRG-NVRAM shift 7 -> 64 << 7 = 8192 bytes
    .byte $00           ; Flags 11: CHR-RAM none
    .byte $00           ; Flags 12: NTSC timing
    .byte $00           ; Flags 13
    .byte $00           ; Flags 14
    .byte $00           ; Flags 15
