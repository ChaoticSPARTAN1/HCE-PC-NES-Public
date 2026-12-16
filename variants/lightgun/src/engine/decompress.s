; Fast 6502 RLE + LZ77 Decompressor for ExGrafix Dual-Block Frames
; Pass 0 (896B): writes NT bytes into both WRAM sled ($6000+$01..$71E5) and CLEAN_NT ($7400-$777F)
; Pass 1 (896B): writes ExRAM bytes into both COMP_EXRAM ($7C00-$7F7F) and CLEAN_EXRAM ($7800-$7B7F)
.include "mmc5.inc"

.segment "ZEROPAGE"
dec_clean:  .res 2
dec_tmp:    .res 1

.segment "RAM_BSS"
dec_ring:   .res 256        ; 256-byte LZ history ring in CPU RAM (leaves ExRAM $5C00 untouched!)

.segment "CODE"

.macro NEXT_SRC
    lda (ptr0),y
    inc ptr0
    bne :+
    inc ptr0+1
:   ora #$00
.endmacro

; Emit A to dec_ring[X++], (dec_clean)++, and (ptr1) (either sled stride-5 or COMP_EXRAM stride-1)
.macro EMIT_Y0
    .local pass1_emit, same_pg, adv_done
    sta dec_ring,x
    inx
    sta (dec_clean),y
    inc dec_clean
    bne :+
    inc dec_clean+1
:   sta (ptr1),y
    lda ptr2+1
    bne pass1_emit
    dec tmp1
    bne same_pg
    lda #50
    sta tmp1
    lda #$01
    sta ptr1
    inc ptr1+1
    bne adv_done
same_pg:
    lda ptr1
    clc
    adc #$05
    sta ptr1
    bcc adv_done
    inc ptr1+1
    bne adv_done
pass1_emit:
    inc ptr1
    bne adv_done
    inc ptr1+1
adv_done:
.endmacro

.macro SUB_REM
    sta dec_tmp
    lda tmp2
    sec
    sbc dec_tmp
    sta tmp2
    bcs :+
    dec tmp3
:
.endmacro

; Input: dec_bank = PRG 8K bank (0..113), dec_src_lo/hi = pointer ($8000-$9FFF)
.proc load_frame_compressed
    lda dec_bank
    ora #$80
    sta MMC5_PRG_8000
    clc
    adc #$01
    sta MMC5_PRG_A000

    lda dec_src_lo
    sta ptr0
    lda dec_src_hi
    sta ptr0+1

    ; Pass 0: 896 bytes -> WRAM sled ($6001..) + CLEAN_NT ($7400..)
    lda #$00
    sta ptr2+1
    sta dec_clean
    lda #>CLEAN_NT
    sta dec_clean+1
    lda #$01
    sta ptr1
    lda #$60
    sta ptr1+1
    lda #50
    sta tmp1
    jsr decompress_896

    ; Pass 1: 896 bytes -> COMP_EXRAM ($7C00..) + CLEAN_EXRAM ($7800..)
    lda #$01
    sta ptr2+1
    lda #$00
    sta dec_clean
    lda #>CLEAN_EXRAM
    sta dec_clean+1
    lda #$00
    sta ptr1
    lda #>COMP_EXRAM
    sta ptr1+1
    jsr decompress_896

    lda #($80 | BANK_META0)
    sta MMC5_PRG_8000
    lda #($80 | BANK_GAMECODE)
    sta MMC5_PRG_A000
    rts
.endproc

.proc decompress_896
    ldx #$00
    lda #$80                ; 896 = $0380
    sta tmp2
    lda #$03
    sta tmp3

cmd_loop:
    ldy #$00
    NEXT_SRC
    bmi not_literal

    sta tmp0
    SUB_REM
lit_loop:
    ldy #$00
    lda (ptr0),y
    inc ptr0
    bne :+
    inc ptr0+1
:   EMIT_Y0
    dec tmp0
    bne lit_loop
    jmp check_done

not_literal:
    cmp #$C0
    bcs lz_copy

    and #$3F
    clc
    adc #$03
    sta tmp0
    SUB_REM
    ldy #$00
    lda (ptr0),y
    inc ptr0
    bne :+
    inc ptr0+1
:   sta dec_tmp
rle_loop:
    lda dec_tmp
    EMIT_Y0
    dec tmp0
    bne rle_loop
    jmp check_done

lz_copy:
    pha
    and #$1F
    clc
    adc #$03
    sta tmp0
    SUB_REM
    pla
    and #$20
    beq lz_read_dist
    lda #32
    bne lz_have_dist
lz_read_dist:
    ldy #$00
    lda (ptr0),y
    inc ptr0
    bne :+
    inc ptr0+1
:   clc
    adc #$01
lz_have_dist:
    sta dec_tmp
    txa
    sec
    sbc dec_tmp
    sta ptr2
    ldy #$00
lz_loop:
    txa
    pha
    ldx ptr2
    lda dec_ring,x
    inc ptr2
    sta dec_tmp
    pla
    tax
    lda dec_tmp
    EMIT_Y0
    dec tmp0
    bne lz_loop

check_done:
    lda tmp2
    ora tmp3
    beq :+
    jmp cmd_loop
:   rts
.endproc
