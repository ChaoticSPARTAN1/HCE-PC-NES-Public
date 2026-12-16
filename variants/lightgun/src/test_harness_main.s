; Step 2 MMC5 + Zapper Harness Test Main
.include "mmc5.inc"

.segment "CODE"

.proc apu_init
    lda #$00
    sta APU_STAT
    rts
.endproc

.proc apu_tick
    rts
.endproc

.proc game_main
    ; Load bright test palette so Zapper photodiode sees light across all 4 bands
    ldx #$1F
:   lda test_palette,x
    sta pal_buf,x
    dex
    bpl :-
    lda #$01
    sta pal_dirty

    ; Set 4 distinct 4KB BG CHR banks (0, 1, 2, 3 -> 2KB pairs 0/1, 2/3, 4/5, 6/7)
    lda #$00
    sta bg_chr_cur+0
    sta bg_chr_next+0
    lda #$01
    sta bg_chr_cur+1
    sta bg_chr_next+1
    lda #$02
    sta bg_chr_cur+2
    sta bg_chr_next+2
    lda #$03
    sta bg_chr_cur+3
    sta bg_chr_next+3

    ; Decompress frame 0 into WRAM sled and stream over 2 frames
    lda #$00
    sta dec_bank
    lda #<test_frame0
    sta dec_src_lo
    lda #>test_frame0
    sta dec_src_hi
    jsr load_frame_compressed
    lda #$02
    sta stream_ready
    lda #$01
    sta stream_state
    sta stream_commit

    ; Wait for initial 2-frame upload to commit
:   jsr wait_nmi
    lda stream_state
    bne :-

@loop:
    ; Alternate: Even frame -> Zapper scan; Odd frame -> decompress alternate frame + stream
    lda frame_lo
    and #$01
    bne @odd_frame

    ; Request Zapper scan on next wait_nmi
    lda #$01
    sta zap_do_scan
    jsr wait_nmi
    jsr zap_process
    jmp @draw_sprites

@odd_frame:
    jsr wait_nmi
    lda stream_state
    bne @draw_sprites
    ; Stream alternating frame (frame0 / frame1) every 2 frames = 30 FPS
    lda frame_lo
    and #$02
    beq @use_f0
    lda #<test_frame1
    sta dec_src_lo
    lda #>test_frame1
    sta dec_src_hi
    jmp @do_load
@use_f0:
    lda #<test_frame0
    sta dec_src_lo
    lda #>test_frame0
    sta dec_src_hi
@do_load:
    lda #$00
    sta dec_bank
    jsr load_frame_compressed
    lda #$02
    sta stream_ready
    lda #$01
    sta stream_state
    sta stream_commit

@draw_sprites:
    jsr oam_clear
    ; Draw 4 test 8x16 sprites (one in each band, using sprite bank $5121 tile $02)
    ; plus reticle sprite at (zap_x, zap_y) using tile $04
    lda #$00
    sta tmp0
    lda #$02                ; 8x16 tile $02 -> $0000 (uses $5121)
    ldx #40
    ldy #24
    jsr oam_push
    lda #$02
    ldx #100
    ldy #80
    jsr oam_push
    lda #$02
    ldx #160
    ldy #136
    jsr oam_push
    lda #$02
    ldx #210
    ldy #192
    jsr oam_push

    ; Reticle sprite at (zap_x, zap_y) if zap_valid
    lda zap_valid
    beq @skip_ret
    lda #$01
    sta tmp0
    lda #$04
    ldx zap_x
    ldy zap_y
    jsr oam_push
@skip_ret:
    jmp @loop
.endproc

.segment "RODATA"
test_palette:
    ; Bright colors ($30/$2C/$27/$37) so all 4 bands trigger Zapper light
    .byte $30, $2C, $21, $11, $30, $2A, $1A, $0A
    .byte $30, $27, $17, $07, $30, $26, $16, $06
    .byte $30, $16, $27, $37, $30, $11, $21, $31
    .byte $30, $0F, $10, $30, $30, $27, $38, $17

.segment "WORLD_DATA"
; Two compressed 952-byte test frames in Bank 0 ($8000):
; Frame 0: RLE patterns using tile 1 across Band 0, tile 2 Band 1, etc.
test_frame0:
    ; 224 tiles x 4 bands = 896 tiles + 56 attrs = 952 bytes
    ; Band 0 (224 tiles of $01): 4 x 56 RLE ($80 + 53 = $B5, val $01)
    .byte $B5, $01, $B5, $01, $B5, $01, $B5, $01
    ; Band 1 (224 tiles of $02)
    .byte $B5, $02, $B5, $02, $B5, $02, $B5, $02
    ; Band 2 (224 tiles of $03)
    .byte $B5, $03, $B5, $03, $B5, $03, $B5, $03
    ; Band 3 (224 tiles of $04)
    .byte $B5, $04, $B5, $04, $B5, $04, $B5, $04
    ; 56 attributes = $00
    .byte $B5, $00
test_frame1:
    .byte $B5, $02, $B5, $02, $B5, $02, $B5, $02
    .byte $B5, $03, $B5, $03, $B5, $03, $B5, $03
    .byte $B5, $04, $B5, $04, $B5, $04, $B5, $04
    .byte $B5, $01, $B5, $01, $B5, $01, $B5, $01
    .byte $B5, $55

.segment "CHR_BG"
    ; 4 x 4KB BG banks (banks 0..3 -> 2KB pairs 0/1, 2/3, 4/5, 6/7)
    ; Every bank defines tiles 1..4 with bright high-luminance patterns so Zapper triggers everywhere
    ; Bank 0 (4KB): tile 1 = light grid, tile 2 = light bars
    .res 16, $00
    .byte $FE,$FE,$82,$FE,$FE,$82,$FE,$FE, $00,$00,$00,$00,$00,$00,$00,$00
    .byte $FF,$00,$FF,$00,$FF,$00,$FF,$00, $00,$FF,$00,$FF,$00,$FF,$00,$FF
    .byte $AA,$55,$AA,$55,$AA,$55,$AA,$55, $00,$00,$00,$00,$00,$00,$00,$00
    .byte $F0,$F0,$F0,$F0,$0F,$0F,$0F,$0F, $00,$00,$00,$00,$00,$00,$00,$00
    .res 4096 - 80, $00
    ; Bank 1 (4KB)
    .res 16, $00
    .byte $CC,$CC,$33,$33,$CC,$CC,$33,$33, $00,$00,$00,$00,$00,$00,$00,$00
    .byte $FE,$FE,$82,$FE,$FE,$82,$FE,$FE, $00,$00,$00,$00,$00,$00,$00,$00
    .byte $FF,$00,$FF,$00,$FF,$00,$FF,$00, $00,$FF,$00,$FF,$00,$FF,$00,$FF
    .byte $AA,$55,$AA,$55,$AA,$55,$AA,$55, $00,$00,$00,$00,$00,$00,$00,$00
    .res 4096 - 80, $00
    ; Bank 2 (4KB)
    .res 16, $00
    .byte $AA,$55,$AA,$55,$AA,$55,$AA,$55, $00,$00,$00,$00,$00,$00,$00,$00
    .byte $CC,$CC,$33,$33,$CC,$CC,$33,$33, $00,$00,$00,$00,$00,$00,$00,$00
    .byte $FE,$FE,$82,$FE,$FE,$82,$FE,$FE, $00,$00,$00,$00,$00,$00,$00,$00
    .byte $FF,$00,$FF,$00,$FF,$00,$FF,$00, $00,$FF,$00,$FF,$00,$FF,$00,$FF
    .res 4096 - 80, $00
    ; Bank 3 (4KB)
    .res 16, $00
    .byte $F0,$F0,$F0,$F0,$0F,$0F,$0F,$0F, $00,$00,$00,$00,$00,$00,$00,$00
    .byte $AA,$55,$AA,$55,$AA,$55,$AA,$55, $00,$00,$00,$00,$00,$00,$00,$00
    .byte $CC,$CC,$33,$33,$CC,$CC,$33,$33, $00,$00,$00,$00,$00,$00,$00,$00
    .byte $FE,$FE,$82,$FE,$FE,$82,$FE,$FE, $00,$00,$00,$00,$00,$00,$00,$00
    .res 4096 - 80, $00

.segment "CHR_SPR"
    ; Sprite Bank 160 ($5121 = 160):
    ; Tiles 0..1 ($00) = blank
    ; Tiles 2..3 ($02) = 8x16 diamond
    ; Tiles 4..5 ($04) = 8x16 reticle box
    .res 32, $00
    .byte $18,$3C,$7E,$FF,$FF,$7E,$3C,$18, $00,$18,$3C,$7E,$7E,$3C,$18,$00
    .byte $18,$3C,$7E,$FF,$FF,$7E,$3C,$18, $00,$18,$3C,$7E,$7E,$3C,$18,$00
    .byte $FF,$81,$81,$81,$81,$81,$81,$FF, $FF,$FF,$81,$81,$81,$81,$FF,$FF
    .byte $FF,$81,$81,$81,$81,$81,$81,$FF, $FF,$FF,$81,$81,$81,$81,$FF,$FF
