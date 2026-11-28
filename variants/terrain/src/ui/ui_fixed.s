; HaloCE-NES menu trampolines (segment UIFIXED, fixed bank 63).
; Code running in an $A000 bank must never remap $A000 itself; these routines
; map a data bank, copy, and put the caller's bank back.
.include "defs.inc"
.include "ui.inc"

.export uf_copy, uf_rle_vram, uf_farcall

.segment "UIFIXED"

; Copy Y bytes (1-255, 0 = 256) from (uf_src) in bank A to (uf_dst).
; Clobbers A, Y. Restores the $A000 bank that was mapped on entry.
uf_copy:
        ldx cur_bank_a000
        stx uf_save
        sta cur_bank_a000
        pha
        lda #PRG_MODE | R_PRG_A000
        sta bank_select_shadow
        sta MMC3_SELECT
        pla
        sta MMC3_DATA
        dey
@l:     lda (uf_src),y
        sta (uf_dst),y
        dey
        cpy #$FF
        bne @l
uf_restore:
        lda #PRG_MODE | R_PRG_A000
        sta bank_select_shadow
        sta MMC3_SELECT
        lda uf_save
        sta cur_bank_a000
        sta MMC3_DATA
        rts

; RLE-decode (uf_src) in bank A to PPUDATA (address already set, rendering off).
; The last 64 of 1024 bytes (attribute table) are mirrored into ATTR_SHADOW.
; Format: n<$80: n+1 literal bytes; $80-$FE: next byte repeated n-$7E times; $FF: end.
uf_rle_vram:
        ldx cur_bank_a000
        stx uf_save
        sta cur_bank_a000
        pha
        lda #PRG_MODE | R_PRG_A000
        sta bank_select_shadow
        sta MMC3_SELECT
        pla
        sta MMC3_DATA
        lda #0
        sta uf_cnt
        sta uf_cnt+1
        ldy #0
@next:  lda (uf_src),y
        cmp #$FF
        beq uf_restore
        jsr @adv
        cmp #$80
        bcs @run
        tax                     ; literal run of X+1
        inx
@lit:   lda (uf_src),y
        jsr @adv
        jsr @out
        dex
        bne @lit
        beq @next
@run:   sec
        sbc #$7E
        tax
        lda (uf_src),y
        jsr @adv
@rep:   jsr @out
        dex
        bne @rep
        beq @next
@adv:   inc uf_src
        bne :+
        inc uf_src+1
:       rts
@out:   sta PPUDATA
        pha
        lda uf_cnt+1            ; >= $3C0 -> attribute byte
        cmp #3
        bcc @o2
        lda uf_cnt
        cmp #$C0
        bcc @o2
        and #$3F
        sty uf_tmp
        tay
        pla
        pha
        sta ATTR_SHADOW,y
        ldy uf_tmp
@o2:    inc uf_cnt
        bne :+
        inc uf_cnt+1
:       pla
        rts

; Call the routine at (uf_dst) in bank A, then remap the caller's bank.
; Y is passed to the callee (X is clobbered); the callee's A is returned.
uf_farcall:
        pha
        lda cur_bank_a000
        sta uf_save
        pla
        pha
        lda uf_save
        pha                     ; caller's bank on the stack
        tsx
        lda $0102,x             ; target bank
        jsr map_a000
        jsr @go
        sta uf_save
        pla
        jsr map_a000
        pla                     ; drop the bank argument
        lda uf_save
        rts
@go:    jmp (uf_dst)

map_a000:
        sta cur_bank_a000
        pha
        lda #PRG_MODE | R_PRG_A000
        sta bank_select_shadow
        sta MMC3_SELECT
        pla
        sta MMC3_DATA
        rts
