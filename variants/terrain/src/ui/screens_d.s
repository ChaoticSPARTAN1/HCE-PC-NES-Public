; HaloCE-NES loading screen, BANK47 (kept out of the nav packer: tools/bank_maps.py TAKEN).
; main.s start_match: BANK_A000 #<.bank(ui_loading) / jsr ui_loading, right after
; load_map + copy_map_tables (map grid, items, flags, ball and hill known), before
; compose_reset and the gameplay display.
;
; Screen (menu mode, ppu_mode 0, no IRQ chain):
;   rows 0-4    CE menu backdrop, map name (big header), gametype name
;   row 5       black (panel fill T_C1), sprite 0 sits here
;   rows 6-21   overhead map: combo tiles (CHR pages 0-3), 4x4 px chunks (8:7 sampled).
;               Chunk classes: black (rock / outside), floor, wall touching floor (hue A
;               or B from map_styles), special (teleporter; KOTH: the starting hill zone).
;               Two styles, SELECT toggles (remembered in LD_STYLE = $7FFF, not saved):
;               map colours (the map pipeline's preview colours: floor = palette byte 5,
;               walls = byte 2 / 10 by hue) or the Halo UI look (grey floor, blue walls).
;               Each 16 px quad picks P1 [black, floor, wall A, wall B], P2 [.., wall A,
;               special] or P3 [.., wall B, special] (a survey pass finds what it holds).
;   rows 22-23  black
;   rows 24-28  "LOADING..." (animated), marker legend
; The BG table can only hold the menu font or the combo tiles, so the screen is split
; mid-frame without an IRQ: each frame the main thread waits for the sprite-0 hit at
; line 40 (sprite 0 is black, behind the row-5 panel fill), maps the combo pages into
; R0/R1, busy-waits ~138 lines and maps the font back during rows 22-23. Rows 5 and
; 22-23 look the same in both banks (tile 1 = colour 1 = black in palette 0), so the
; exact switch line does not matter.
; Sprites are 8x8 from $1000 with R2-R4 = combo pages 0-2 and R5 = a loading-only
; copy of page 3 (FE solid 3, FF transparent), so any marker shape is a
; sprite: 4x4 dots for weapons / grenades / power-ups, 8x8 shapes for flags and ball.
; The marker list is rotated in OAM every frame (flicker instead of dropouts when
; more than 8 share a line).
; Scratch: STAGE0 ($6000-$63FF, free until compose_reset), ATTR_SHADOW; pal_buffer
; is saved and restored (load_map's BG palette and the sprite palettes).
.include "uihdr.inc"
.import gm_type, it_x, it_y, it_id, item_n, flag_pos, ball_x, ball_y, disp_sp, map_styles
.importzp map_id, map_w_shift, map_h
.import cfg_variant
.export ui_loading

.segment "BANK47"
.include "core.inc"

; game.inc / items.inc values (those headers clash with the UI's equates)
GT_CTF = 1
GT_ODDBALL = 2
GT_KOTH = 3
ITEM_FRAG = 10
ITEM_OVERSHIELD = 12
ITEM_BALL = 15
ITEM_DROP0 = 48 - 6               ; MAX_ITEMS - ITEM_DROPS: map spawn slots

LD_LIST   = STAGE0+$100          ; marker list, 4 bytes per sprite (OAM format)
LD_PALSV  = STAGE0+$3C0          ; pal_buffer saved here (cleared by compose_reset later)
LD_VARS   = STAGE0+$380
ld_tx     = LD_VARS+0            ; map tile being built
ld_ty     = LD_VARS+1
ld_cx     = LD_VARS+2            ; chunk
ld_cy     = LD_VARS+3
ld_x      = LD_VARS+4            ; cell loops
ld_y      = LD_VARS+5
ld_acc    = LD_VARS+6
ld_open   = LD_VARS+7
ld_col0   = LD_VARS+8            ; first tile column / row of the map
ld_row0   = LD_VARS+9
ld_mw     = LD_VARS+10           ; map size in tiles
ld_mh     = LD_VARS+11
ld_n      = LD_VARS+12           ; markers in LD_LIST
ld_rot    = LD_VARS+13
ld_spec   = LD_VARS+14           ; a special (teleporter / hill) cell was drawn
ld_tmr    = LD_VARS+15
ld_r      = LD_VARS+16
ld_c      = LD_VARS+17
ld_i      = LD_VARS+18
ld_lcol   = LD_VARS+19           ; legend cursor
ld_k      = LD_VARS+20           ; cells per chunk side (1 or 2)
ld_bx     = LD_VARS+21           ; map area origin (cells) and size
ld_by     = LD_VARS+22
ld_bw     = LD_VARS+23
ld_bh     = LD_VARS+24
ld_x0     = LD_VARS+25           ; chunk cell range
ld_y0     = LD_VARS+26
ld_xe     = LD_VARS+27
ld_ye     = LD_VARS+28
ld_wc     = LD_VARS+29           ; map width in cells
ld_pass   = LD_VARS+30           ; 0 survey (quad contents), 1 encode tiles
ld_wv     = LD_VARS+31           ; a solid cell of the chunk (wall style)
ld_qi     = LD_VARS+32           ; attribute quad of the current tile
ld_wcol   = LD_VARS+33           ; weapon marker colour (dark on bright floors)
.assert ld_wcol < LD_PAL, error, "LD_VARS overlaps LD_PAL"
LD_QF     = STAGE0+$200          ; 240: per quad: survey flags, then its palette 1-3
LD_T1     = STAGE1               ; 512: map tiles (ty * 32 + tx) for P1 quads
LD_T2     = STAGE1+$200          ; 512: the same for P2 / P3 quads (overlaps ATTR_SHADOW,
                                 ; which ld_attrs rewrites completely afterwards)
ld_acc2   = LD_VARS+34
ld_nr     = LD_VARS+35           ; the chunk has a solid cell next to open floor
LD_NEAR   = STAGE0               ; 512: 64x64 bits "open cell within 1 (8 dirs)", row = 8 bytes
                                 ; (STAGE0+$000-$1FF: LD_LIST is only built after the map)
LD_PAL    = STAGE0+$3B0          ; 16: BG palettes of the current style (LD_VARS ends below $3B0)
LD_STYLE  = $7FFF                ; 0 map colours (default), 1 Halo UI colours: session only

BAND_ROW  = 6                    ; first combo row
BAND_ROWS = 16
HIT_Y     = 40                   ; sprite 0 (row 5)
HOLD      = 160                  ; frames at full brightness (+ 2 x 8 fade = ~3 s)
DLY_OUT   = 31                   ; ~138 lines from the hit to the font switch (row 22)
DLY_IN    = 100
LOADING_SPR_LAST = 251            ; private sprite copy: FE solid 3, FF transparent

ui_loading:
        ldx #31
@sv:    lda pal_buffer,x
        sta LD_PALSV,x
        dex
        bpl @sv
        lda #0
        sta ui_live
        sta vram_queue_len
        sta nmi_ready
        sta ld_spec
        sta ld_rot
        jsr ppu_off
        bit PPUSTATUS             ; black screen while the map is built
        lda #$3F
        sta PPUADDR
        lda #0
        sta PPUADDR
        ldx #32
        lda #$0F
:       sta PPUDATA
        dex
        bne :-
        lda #0
        sta PPUADDR
        sta PPUADDR
        jsr clear_oam
        lda #1
        jsr bg_load               ; CE backdrop + menu font, attributes -> ATTR_SHADOW
        jsr ld_mkpal
        lda #<LD_PAL
        sta ui_palsrc
        lda #>LD_PAL
        sta ui_palsrc+1
        ldx #8
@sp:    lda ld_spr,x
        sta spr_pal,x
        dex
        bpl @sp
        lda #CHR_COMBO            ; sprites: combo pages 0-3 at $1000
        sta disp_chr+4
        lda #CHR_COMBO+1
        sta disp_chr+5
        lda #CHR_COMBO+2
        sta disp_sp
        lda #LOADING_SPR_LAST
        sta disp_sp+1
        jsr ld_band
        jsr ld_text
        jsr ld_markers
        jsr ld_attrs
        jsr attr_upload
        lda #4
        sta st_pal
        jsr ld_pal_build
        lda #$08                  ; 8x8 sprites from $1000, BG $0000
        jsr ppu_on_menu
        lda #$80
        sta ui_live
        ; fade in, hold, fade out (every frame runs the split)
@fi:    dec st_pal
        jsr ld_pal_build
        jsr ld_frame
        jsr ld_frame
        lda st_pal
        bne @fi
        lda #HOLD
        sta ld_tmr
        lda #0
        sta pad_new
        sta pad_new+1
@hold:  lda ld_tmr
        and #$0F
        bne :+
        jsr ld_loading_text
:       jsr ld_frame
        lda pad_new               ; SELECT (either player): other colour style, +2 s
        ora pad_new+1
        and #BTN_SELECT
        beq @nos
        lda #0
        sta pad_new
        sta pad_new+1
        lda LD_STYLE
        eor #1
        and #1
        sta LD_STYLE
        jsr ld_mkpal
        jsr ld_pal_build          ; uploaded by the next NMI (vblank)
        lda #SFX_NAV
        jsr sfx_play
        lda ld_tmr
        clc
        adc #120
        bcc :+
        lda #255
:       sta ld_tmr
@nos:   dec ld_tmr
        bne @hold
@fo:    inc st_pal
        jsr ld_pal_build
        jsr ld_frame
        jsr ld_frame
        lda st_pal
        cmp #4
        bcc @fo
        jsr ppu_off
        jsr clear_oam
        lda #0
        sta ui_live
        sta vram_queue_len
        sta nmi_ready
        ldx #31
@rs:    lda LD_PALSV,x
        sta pal_buffer,x
        dex
        bpl @rs
        lda #1
        sta pal_dirty
        rts

; ---------------------------------------------------------------- one displayed frame
ld_frame:
        lda vram_queue_len
        beq :+
        lda #1
        sta nmi_ready
:       jsr wait_nmi
@clr:   bit PPUSTATUS             ; sprite-0 flag of the last frame clears at pre-render
        bvs @clr
        ldx #0
        ldy #12                   ; timeout ~1 frame (rendering off: no hit)
@hit:   bit PPUSTATUS
        bvs @split
        dex
        bne @hit
        dey
        bne @hit
        beq ld_oam
@split: lda #PRG_MODE | R_BG0     ; line 40 (row 5): map rows from here
        sta MMC3_SELECT
        lda #CHR_COMBO
        sta MMC3_DATA
        lda #PRG_MODE | R_BG1
        sta MMC3_SELECT
        lda #CHR_COMBO+2
        sta MMC3_DATA
        ldx #DLY_OUT
@do:    ldy #DLY_IN
@di:    dey
        bne @di
        dex
        bne @do
        lda #PRG_MODE | R_BG0     ; rows 22-23: back to the font
        sta MMC3_SELECT
        lda disp_chr+0
        sta MMC3_DATA
        lda #PRG_MODE | R_BG1
        sta MMC3_SELECT
        lda disp_chr+1
        sta MMC3_DATA
        lda bank_select_shadow
        sta MMC3_SELECT
ld_oam: ; markers for the next frame, rotated (OAM 0 = sprite 0)
        lda #HIT_Y-1
        sta OAM_PAGE0+0
        lda #$FE
        sta OAM_PAGE0+1
        lda #$21                  ; SP1 (colour 3 black), behind the background
        sta OAM_PAGE0+2
        lda #128
        sta OAM_PAGE0+3
        ldx #4
        lda ld_n
        beq @r
        lda ld_rot
        sta ld_i
@o:     lda ld_i
        asl a
        asl a
        tay
        lda LD_LIST,y
        sta OAM_PAGE0,x
        lda LD_LIST+1,y
        sta OAM_PAGE0+1,x
        lda LD_LIST+2,y
        sta OAM_PAGE0+2,x
        lda LD_LIST+3,y
        sta OAM_PAGE0+3,x
        inc ld_i
        lda ld_i
        cmp ld_n
        bcc :+
        lda #0
        sta ld_i
:       inx
        inx
        inx
        inx
        lda ld_i
        cmp ld_rot
        bne @o
        inc ld_rot
        lda ld_rot
        cmp ld_n
        bcc @r
        lda #0
        sta ld_rot
@r:     rts

; ---------------------------------------------------------------- overhead map
; rows 5, 22, 23 black panel fill; rows 6-21: the map centred, black around it
ld_band:
        jsr ld_bbox
        jsr ld_wchunks            ; width in tiles = ceil(chunks / 2), 8:7 sampled
        clc
        adc #1
        lsr a
        cmp #33
        bcc :+
        lda #32
:       sta ld_mw
        lda ld_bh
        jsr ld_tiles
        cmp #BAND_ROWS+1
        bcc :+
        lda #BAND_ROWS
:       sta ld_mh
        lda #32
        sec
        sbc ld_mw
        lsr a
        sta ld_col0
        lda #BAND_ROWS
        sec
        sbc ld_mh
        lsr a
        clc
        adc #BAND_ROW
        sta ld_row0
        ; survey: which classes each attribute quad holds -> its palette
        ldx #239
        lda #0
:       sta LD_QF,x
        dex
        cpx #$FF
        bne :-
        sta ld_pass
        sta ld_ty
@sy:    lda #0
        sta ld_tx
@sx:    jsr ld_tile
        inc ld_tx
        lda ld_tx
        cmp ld_mw
        bne @sx
        inc ld_ty
        lda ld_ty
        cmp ld_mh
        bne @sy
        ldx #239
@q:     ldy #1                    ; P1: black, floor, wall A, wall B
        lda LD_QF,x
        and #4
        beq @p
        ldy #2                    ; special: P2 (wall A, special) unless only B walls
        lda LD_QF,x
        and #3
        cmp #2
        bne @p
        ldy #3                    ; P3: wall B, special
@p:     tya
        sta LD_QF,x
        dex
        cpx #$FF
        bne @q
        lda #1
        sta ld_pass
        lda #5
        jsr ld_black_row
        lda #22
        jsr ld_black_row
        lda #23
        jsr ld_black_row
        lda #BAND_ROW
        sta ld_r
@row:   lda ld_r
        sta ui_row
        lda #0
        sta ui_col
        jsr calc_addr
        lda #32
        jsr q_open                ; rendering off: sets PPUADDR
        lda #0
        sta ld_c
@col:   lda #0                    ; outside the map: black
        ldx ld_r
        cpx ld_row0
        bcc @put
        lda ld_r
        sec
        sbc ld_row0
        cmp ld_mh
        bcs @put0
        sta ld_ty
        lda ld_c
        sec
        sbc ld_col0
        bcc @put0
        cmp ld_mw
        bcs @put0
        sta ld_tx
        jsr ld_tile
        jmp @put
@put0:  lda #0
@put:   sta PPUDATA
        inc ld_c
        lda ld_c
        cmp #32
        bne @col
        inc ld_r
        lda ld_r
        cmp #BAND_ROW+BAND_ROWS
        bne @row
        rts

ld_black_row:
        sta ui_row
        lda #0
        sta ui_col
        lda #T_C1
        ldx #32
        jmp fill_row

; combo tile of map tile ld_tx/ld_ty: TL | TR<<2 | BL<<4 | BR<<6.
; Survey pass (ld_pass 0): classify the 4 chunks once, keep the tile for both
; palette layouts (LD_T1 for P1 quads, LD_T2 for P2/P3 quads) and OR the classes
; into the quad's flags. Encode pass: the stored tile of the quad's palette.
ld_tile:
        lda ld_ty                 ; tile slot = ty * 32 + tx
        lsr a
        lsr a
        lsr a
        sta ui_ptr+1
        lda ld_ty
        asl a
        asl a
        asl a
        asl a
        asl a
        ora ld_tx
        sta ui_ptr
        lda ld_row0               ; attribute quad: (row / 2) * 16 + col / 2
        clc
        adc ld_ty
        lsr a
        asl a
        asl a
        asl a
        asl a
        sta ld_qi
        lda ld_col0
        clc
        adc ld_tx
        lsr a
        ora ld_qi
        sta ld_qi
        lda ld_pass
        beq @survey
        ldx ld_qi                 ; encode: LD_T1 or LD_T2
        lda LD_QF,x
        cmp #1
        beq :+
        lda ui_ptr+1
        clc
        adc #>(LD_T2-LD_T1)
        sta ui_ptr+1
:       lda ui_ptr+1
        clc
        adc #>LD_T1
        sta ui_ptr+1
        ldy #0
        lda (ui_ptr),y
        rts
@survey:
        lda #0
        sta ld_acc
        sta ld_acc2
        lda ld_tx
        asl a
        ora #1
        sta ld_cx
        lda ld_ty
        asl a
        ora #1
        sta ld_cy
        jsr @add                  ; BR
        dec ld_cx
        jsr @add                  ; BL
        inc ld_cx
        dec ld_cy
        jsr @add                  ; TR
        dec ld_cx
        jsr @add                  ; TL
        lda ui_ptr+1
        clc
        adc #>LD_T1
        sta ui_ptr+1
        ldy #0
        lda ld_acc
        sta (ui_ptr),y
        lda ui_ptr+1
        clc
        adc #>(LD_T2-LD_T1)
        sta ui_ptr+1
        lda ld_acc2
        sta (ui_ptr),y
        rts
@add:   jsr ld_chunk              ; class 0-4
        tax
        lda ld_qflag,x
        ldy ld_qi
        ora LD_QF,y
        sta LD_QF,y
        lda ld_acc
        asl a
        asl a
        ora ld_map1,x             ; class -> colour index in P1
        sta ld_acc
        lda ld_acc2
        asl a
        asl a
        ora ld_map2,x             ; ... in P2 / P3
        sta ld_acc2
        rts

; chunk ld_cx/ld_cy -> A = class: 0 black, 1 floor, 2 wall A, 3 wall B, 4 special
ld_chunk:
        lda #0
        sta ld_open
        sta ld_nr
        lda ld_cx                 ; x: 8/7 cells per chunk column (NES pixels are 8:7)
        jsr ld_mulk
        tax
        lda ld_x87,x
        clc
        adc ld_bx
        sta ld_x0
        lda ld_cx
        clc
        adc #1
        jsr ld_mulk
        tax
        lda ld_x87,x
        clc
        adc ld_bx
        sta ld_xe
        lda ld_cy
        jsr ld_mulk
        clc
        adc ld_by
        sta ld_y0
        clc
        adc ld_k
        sta ld_ye
        lda ld_y0
        sta ld_y
@ry:    lda ld_y                  ; rows outside the map: solid, never next to floor
        cmp map_h
        bcs @nr
        jsr ld_rowptr
        ldx ld_x0
@rx:    cpx ld_wc                 ; columns outside (or -1): likewise
        bcs @n
        txa
        tay
        lda (ui_ptr2),y
        beq @op
        bpl @wall                 ; 1-$7F wall
        stx u3
        jsr ld_special
        ldx u3
        bcc @op
        lda #1
        sta ld_spec
        lda #4
        rts
@wall:  sta u4                    ; solid: is it next to open floor (LD_NEAR)?
        txa
        lsr a
        lsr a
        lsr a
        tay
        lda (uf_dst),y
        and ld_bitx,x
        beq @n
        lda u4
        sta ld_wv                 ; (its wall style gives the hue)
        lda #1
        sta ld_nr
        bne @n
@op:    lda #1
        sta ld_open
@n:     inx
        cpx ld_xe
        bne @rx
@nr:    inc ld_y
        lda ld_y
        cmp ld_ye
        bne @ry
        lda ld_open
        beq @edge
        lda #1                    ; floor
        rts
@edge:  lda ld_nr                  ; all solid: wall when one of its cells touches floor
        bne @is
        rts                       ; (A = 0: black)
@is:    lda ld_wv              ; wall touching open floor: its style's hue
        and #$0F
        tax
        lda map_styles,x
        and #1
        clc
        adc #2
        rts

; row ld_y (< 64): ui_ptr2 = its MAPGRID row, uf_dst = its LD_NEAR row
ld_rowptr:
        lda ld_y
        lsr a
        lsr a
        clc
        adc #>MAPGRID
        sta ui_ptr2+1
        lda ld_y
        and #3
        lsr a
        ror a
        ror a
        sta ui_ptr2
        ; fall through
; uf_dst = LD_NEAR row ld_y
ld_nptr:
        lda ld_y
        asl a
        asl a
        asl a
        sta uf_dst
        lda ld_y
        lsr a
        lsr a
        lsr a
        lsr a
        lsr a
        clc
        adc #>LD_NEAR
        sta uf_dst+1
        rts
ld_bitx:                          ; LD_NEAR bit of column x
        .repeat 64, I
        .byte 1 << (I & 7)
        .endrepeat

; LD_NEAR: the open bits (set by ld_bbox) grown by one cell in all 8 directions
ld_dilate:
        lda #0
        ldx #7
:       sta ui_buf,x              ; ui_buf+0..7: previous row before this pass
        dex
        bpl :-
        sta ld_y
@row:   jsr ld_nptr
        ldy #7                    ; ui_buf+8..15: this row, horizontally grown
@h:     lda (uf_dst),y
        sta ui_buf+16,y
        dey
        bpl @h
        ldx #0
@hb:    lda ui_buf+16,x
        asl a
        ora ui_buf+16,x
        sta u5
        lda ui_buf+16,x
        lsr a
        ora u5
        sta u5
        cpx #0
        beq :+
        lda ui_buf+15,x           ; bit 7 of the byte to the left -> bit 0
        and #$80
        beq :+
        lda #$01
        ora u5
        sta u5
:       cpx #7
        beq :+
        lda ui_buf+17,x           ; bit 0 of the byte to the right -> bit 7
        and #$01
        beq :+
        lda #$80
        ora u5
        sta u5
:       lda u5
        sta ui_buf+8,x
        inx
        cpx #8
        bne @hb
        ; row y-1 |= grown y (written back), row y = prev | grown y (next row ORs in later)
        ldy #7
@v:     lda ui_buf+8,y
        ora ui_buf,y
        sta (uf_dst),y            ; row y: grown y | grown y-1
        dey
        bpl @v
        lda ld_y
        beq @np
        dec ld_y                  ; row y-1 |= grown y
        jsr ld_nptr
        ldy #7
:       lda (uf_dst),y
        ora ui_buf+8,y
        sta (uf_dst),y
        dey
        bpl :-
        inc ld_y
@np:    ldx #7
:       lda ui_buf+8,x
        sta ui_buf,x
        dex
        bpl :-
        inc ld_y
        lda ld_y
        cmp #64
        beq :+
        jmp @row
:       rts

ld_mulk:                          ; A * ld_k (1 or 2)
        ldx ld_k
        cpx #2
        bne :+
        asl a
:       rts

; map width in chunks (A): the first chunk column whose cells start at ld_bw
ld_wchunks:
        lda #0
        sta ld_i
@l:     lda ld_i
        jsr ld_mulk
        tax
        lda ld_x87,x
        cmp ld_bw
        bcs @r
        inc ld_i
        bne @l
@r:     lda ld_i
        rts

; NES pixels are 8:7 (wider than tall): a chunk column covers 8/7 of the cells a
; chunk row does, so square map areas look square on a TV. ld_x87[n] = floor(n*8/7)
; (first cell of chunk unit n), ld_xc[d] = round((d+0.5)*3.5) (centre pixel of
; cell d at 4 px per chunk; /2 at 2 px).
ld_x87:
        .repeat 80, I
        .byte (I*8)/7
        .endrepeat
ld_xc:
        .repeat 72, I
        .byte ((2*I+1)*7+2)/4
        .endrepeat

; A = cells -> tiles: ceil(A / k / 2)
ld_tiles:
        ldx ld_k
        cpx #2
        bne :+
        clc
        adc #1
        lsr a
:       clc
        adc #1
        lsr a
        rts

; bounding box of the open cells, one cell of margin (walls) around it ->
; ld_bx/ld_by (may be -1), ld_bw/ld_bh; ld_k = 1 cell per chunk (4 px) when it
; fits the band (32 rows of cells; any width fits at 8/7 cells per chunk column),
; else 2x2 cells per chunk (2 px per cell vertically)
ld_bbox:
        ldx map_w_shift           ; grid width in cells (rows past map_h are not map)
        lda #1
:       dex
        bmi :+
        asl a
        bne :-
:       sta ld_wc
        ldx #0                    ; LD_NEAR = 0
        txa
:       sta LD_NEAR,x
        sta LD_NEAR+$100,x
        inx
        bne :-
        lda #63
        sta ld_bx                 ; min x
        sta ld_by                 ; min y
        lda #0
        sta ld_bw                 ; max x
        sta ld_bh                 ; max y
        sta ld_y
@y:     jsr ld_rowptr
        ldx #0
@x:     txa
        tay
        lda (ui_ptr2),y
        beq @open
        bpl @n
@open:  txa                       ; open (floor or special): its LD_NEAR bit
        lsr a
        lsr a
        lsr a
        tay
        lda (uf_dst),y
        ora ld_bitx,x
        sta (uf_dst),y
        cpx ld_bx
        bcs :+
        stx ld_bx
:       cpx ld_bw
        bcc :+
        stx ld_bw
:       lda ld_y
        cmp ld_by
        bcs :+
        sta ld_by
:       cmp ld_bh
        bcc @n
        sta ld_bh
@n:     inx
        cpx ld_wc
        bne @x
        inc ld_y
        lda ld_y
        cmp map_h
        bne @y
        jsr ld_dilate
        lda ld_bw                 ; width = max - min + 3 (margin both sides)
        sec
        sbc ld_bx
        clc
        adc #3
        sta ld_bw
        lda ld_bh
        sec
        sbc ld_by
        clc
        adc #3
        sta ld_bh
        dec ld_bx
        dec ld_by
        ldx #1
        lda ld_bh
        cmp #33
        bcc @k
        ldx #2
@k:     stx ld_k
        rts

; A = open special cell ($80+): carry set when it is drawn in colour 3
; (KOTH: the starting hill zone $80; other types: teleporters $A0-$DF)
ld_special:
        ldx gm_type
        cpx #GT_KOTH
        bne @tel
        cmp #$80
        beq @yes
@no:    clc
        rts
@tel:   cmp #$A0
        bcc @no
        cmp #$E0
        bcs @no
@yes:   sec
        rts

; ---------------------------------------------------------------- attributes
; map band (block rows 3-10): each quad's palette; all other rows palette 0
ld_attrs:
        ldy #0
@r:     ldx #15
@c:     stx ld_c
        sty ld_r
        lda #0
        cpy #3
        bcc :+
        cpy #11
        bcs :+
        tya
        asl a
        asl a
        asl a
        asl a
        ora ld_c
        tax
        lda LD_QF,x
        ldx ld_c
:       jsr attr_set
        ldx ld_c
        ldy ld_r
        dex
        bpl @c
        iny
        cpy #15
        bne @r
        rts

; ---------------------------------------------------------------- text
ld_text:
        lda map_id                ; header: the map's CE name
        asl a
        tay
        lda map_name_tab,y
        ldx map_name_tab+1,y
        jsr header
        lda cfg_variant           ; gametype name
        jsr get_variant_name
        lda #4
        sta ui_row
        lda #2
        sta ui_col
        jsr text_small
        lda #0
        sta ld_tmr
        jsr ld_loading_text
        lda #26
        sta ui_row
        lda #9
        sta ui_col
        lda #<s_ld_select
        sta ui_ptr
        lda #>s_ld_select
        sta ui_ptr+1
        jsr text_small
        ; legend
        lda #27
        sta ui_row
        lda #2
        sta ui_col
        lda #<s_ld_weapon
        sta ui_ptr
        lda #>s_ld_weapon
        sta ui_ptr+1
        jsr text_small
        lda #27
        sta ui_row
        lda #12
        sta ui_col
        lda #<s_ld_grenade
        sta ui_ptr
        lda #>s_ld_grenade
        sta ui_ptr+1
        jsr text_small
        lda #27
        sta ui_row
        lda #22
        sta ui_col
        lda #<s_ld_powerup
        sta ui_ptr
        lda #>s_ld_powerup
        sta ui_ptr+1
        jmp text_small

; "LOADING" + 0-3 dots (ld_tmr / 16), big font, rows 24-25
ld_loading_text:
        ldx #0
@c:     lda s_ld_loading,x
        sta ui_buf,x
        beq @d
        inx
        bne @c
@d:     lda ld_tmr
        lsr a
        lsr a
        lsr a
        lsr a
        and #3
        eor #3                    ; ld_tmr counts down
        tay
        beq @e
        lda #'.'
:       sta ui_buf,x
        inx
        dey
        bne :-
@e:     lda #0
        sta ui_buf,x
        jsr set_ptr_buf
        lda #24
        sta ui_row
        lda #11
        sta ui_col
        lda #10
        jmp text_big

; ---------------------------------------------------------------- markers
; screen pixel of the centre of cell A = x, Y = y -> u0, u1
ld_cellpix:
        sec
        sbc ld_bx
        tax
        lda ld_xc,x               ; 8:7 horizontal scale (see ld_x87)
        ldx ld_k
        cpx #2
        bne :+
        lsr a
:       sta u0
        lda ld_col0
        asl a
        asl a
        asl a
        clc
        adc u0
        sta u0
        tya
        sec
        sbc ld_by
        jsr @scale
        sta u1
        lda ld_row0
        asl a
        asl a
        asl a
        clc
        adc u1
        sta u1
        rts
@scale: asl a                     ; k = 2: 2 px per cell, centre +1
        ldx ld_k
        cpx #2
        beq :+
        asl a                     ; k = 1: 4 px per cell, centre +2
        clc
        adc #1
:       clc
        adc #1
        rts

; add a sprite: u0/u1 = top-left screen position, A = tile, X = attributes
ld_add:
        pha
        lda ld_n
        cmp #63
        bcs @full
        asl a
        asl a
        tay
        lda u1
        sec
        sbc #1                    ; OAM y is the line above
        sta LD_LIST,y
        pla
        sta LD_LIST+1,y
        txa
        sta LD_LIST+2,y
        lda u0
        sta LD_LIST+3,y
        inc ld_n
        rts
@full:  pla
        rts

TILE_DOT1 = $01                  ; TL chunk colour 1 / 2 / 3
TILE_DOT2 = $02
TILE_DOT3 = $03
TILE_FLAG1 = $15                 ; TL TR BL in colour 1 (a little flag)
TILE_FLAG2 = $2A
TILE_SQ1  = $55                  ; 8x8 squares
TILE_SQ2  = $AA
TILE_SQ3  = $FE                  ; solid 3 moved so the PPU dummy tile FF is blank

ld_markers:
        lda #0
        sta ld_n
        ; objectives first
        lda gm_type
        cmp #GT_CTF
        bne @nctf
        lda #TILE_FLAG2           ; red flag (SP3 colour 2)
        sta u5
        lda flag_pos+0
        ldy flag_pos+1
        ldx #3
        jsr ld_big_t
        lda #TILE_FLAG1           ; blue flag (SP0 colour 1)
        sta u5
        lda flag_pos+2
        ldy flag_pos+3
        ldx #0
        jsr ld_big_t
@nctf:  lda gm_type
        cmp #GT_ODDBALL
        bne @nball
        lda ball_x
        cmp #$FF
        beq @nball
        lda #TILE_SQ3             ; ball (SP0 colour 3)
        sta u5
        lda ball_x
        ldy ball_y
        ldx #0
        jsr ld_big_t
@nball: ; map item spawns
        ldx #0
@it:    cpx item_n
        bcs @itd
        cpx #ITEM_DROP0
        bcs @itd
        stx ld_i
        lda it_id,x
        cmp #ITEM_FRAG
        bcc @wpn
        cmp #ITEM_OVERSHIELD
        bcc @gren
        cmp #ITEM_BALL
        bcs @next
        lda #TILE_DOT1            ; power-up: green (SP3 colour 1)
        ldx #3
        bne @dot
@gren:  lda #TILE_DOT2            ; grenade: orange (SP0 colour 2)
        ldx #0
        beq @dot
@wpn:   lda #TILE_DOT3            ; weapon: white (SP3 colour 3)
        ldx #3
@dot:   sta ld_acc
        ldy ld_i
        lda it_x,y
        pha
        lda it_y,y
        tay
        pla
        jsr ld_dot_t
@next:  ldx ld_i
        inx
        bne @it
@itd:   ; legend sprites, row 27: weapon, grenade, power-up dots
        lda #27*8+2
        sta u1
        lda #1*8+2
        sta u0
        lda #TILE_DOT3
        ldx #3
        jsr ld_add
        lda #27*8+2
        sta u1
        lda #11*8+2
        sta u0
        lda #TILE_DOT2
        ldx #0
        jsr ld_add
        lda #27*8+2
        sta u1
        lda #21*8+2
        sta u0
        lda #TILE_DOT1
        ldx #3
        jsr ld_add
        ; row 28: objectives of this gametype, then the special colour
        lda #2
        sta ld_lcol
        lda gm_type
        cmp #GT_CTF
        bne @l1
        lda #TILE_FLAG2
        ldx #3
        ldy #0
        jsr ld_legend
        lda #TILE_FLAG1
        ldx #0
        ldy #1
        jsr ld_legend
@l1:    lda gm_type
        cmp #GT_ODDBALL
        bne @l2
        lda #TILE_SQ3
        ldx #0
        ldy #2
        jsr ld_legend
@l2:    lda gm_type
        cmp #GT_KOTH
        bne @l3
        lda #TILE_SQ2             ; hill zone colour (SP1 colour 2 = BG colour 3)
        ldx #1
        ldy #3
        jmp ld_legend
@l3:    lda ld_spec
        beq @r
        lda #TILE_SQ1             ; teleporter colour (SP1 colour 1 = BG colour 3)
        ldx #1
        ldy #4
        jmp ld_legend
@r:     rts

; 8x8 shape u5 centred on cell A = x, Y = y; X = attributes
ld_big_t:
        stx ld_r
        jsr ld_cellpix
        lda u0
        sec
        sbc #4
        sta u0
        lda u1
        sec
        sbc #4
        sta u1
        lda u5
        ldx ld_r
        jmp ld_add

; 4x4 dot ld_acc (TL chunk) centred on cell A = x, Y = y; X = attributes
ld_dot_t:
        stx ld_r
        jsr ld_cellpix
        dec u0
        dec u0
        dec u1
        dec u1
        lda ld_acc
        ldx ld_r
        jmp ld_add

; legend entry at row 28: 8x8 sprite A/X in column ld_lcol-1, text Y (ld_leg_tab) from ld_lcol
ld_legend:
        pha
        tya
        pha
        lda ld_lcol
        sec
        sbc #1
        asl a
        asl a
        asl a
        sta u0
        lda #28*8
        sta u1
        pla
        sta ld_i
        pla
        jsr ld_add
        lda ld_i
        asl a
        tay
        lda ld_leg_tab,y
        sta ui_ptr
        lda ld_leg_tab+1,y
        sta ui_ptr+1
        lda #28
        sta ui_row
        lda ld_lcol
        sta ui_col
        jsr text_small
        lda ld_lcol
        clc
        adc #10
        sta ld_lcol
        rts

ld_leg_tab: .word s_ld_red, s_ld_blue, s_ld_ball, s_ld_hill, s_ld_tele

; LD_PAL for the current style. P0 menu text; P1 [black, floor, wall A, wall B];
; P2 [black, floor, wall A, special]; P3 [black, floor, wall B, special].
; Map colours: floor = BG palette 1 colour 1, wall A / B = palette 0 / 2 colour 2
; (load_map's palette, saved in LD_PALSV) as in tools/assets/map_report.py.
ld_mkpal:
        ldx #15
:       lda ld_pal_ui,x
        sta LD_PAL,x
        dex
        bpl :-
        lda #$24                  ; special: teleporter pink, KOTH hill gold
        ldx gm_type
        cpx #GT_KOTH
        bne :+
        lda #$28
:       sta LD_PAL+11
        sta LD_PAL+15
        lda #$30                  ; weapon markers: white
        sta ld_wcol
        lda LD_STYLE
        and #1
        bne @r                    ; Halo UI look: the table as is
        lda LD_PALSV+5            ; bright floor (snow, pale ground, light metal):
        cmp #$10                  ; dark grey weapon markers (still visible on the
        beq @dk                   ; black legend panel)
        cmp #$20
        bcc @fl
@dk:    lda #$00
        sta ld_wcol
@fl:    lda LD_PALSV+5            ; floor
        sta LD_PAL+5
        sta LD_PAL+9
        sta LD_PAL+13
        lda LD_PALSV+2            ; wall hue A
        sta LD_PAL+6
        sta LD_PAL+10
        lda LD_PALSV+10           ; wall hue B
        sta LD_PAL+7
        sta LD_PAL+14
@r:     rts

; pal_build, then SP3 (pal_build forces the menus' set): power-ups cyan, weapons ld_wcol
ld_pal_build:
        jsr pal_build
        lda #$2C
        jsr dim
        sta pal_buffer+29
        lda ld_wcol
        jsr dim
        sta pal_buffer+31
        rts

ld_pal_ui:   .byte $0F,$0F,$11,$21, $0F,$00,$21,$21, $0F,$00,$21,$24, $0F,$00,$21,$24
; chunk class -> colour index: P1 / P2 and P3 (P3 has no wall A: shown in wall B)
ld_map1:     .byte 0, 1, 2, 3, 3
ld_map2:     .byte 0, 1, 2, 2, 3
ld_qflag:    .byte 0, 0, 1, 2, 4
; SP0: blue flag (periwinkle: the walls are sky blue), grenade orange, ball yellow | SP1: teleporter, hill, black (sprite 0)
; SP2 unused | SP3 is the menus' fixed pal_spr3: power-up green, red flag, weapon white
ld_spr:      .byte $22,$27,$28, $24,$28,$0F, $0F,$0F,$0F

s_ld_loading:  .byte "LOADING", 0
s_ld_select:   .byte "SELECT: COLORS", 0
s_ld_weapon:   .byte "WEAPON", 0
s_ld_grenade:  .byte "GRENADE", 0
s_ld_powerup:  .byte "POWER-UP", 0
s_ld_red:      .byte "RED FLAG", 0
s_ld_blue:     .byte "BLUE FLAG", 0
s_ld_ball:     .byte "BALL", 0
s_ld_hill:     .byte "HILL", 0
s_ld_tele:     .byte "TELEPORT", 0

.ifdef LIVE_OVERVIEW
.include "../game/overview.inc"
.import overview_tick
.import a_xh,a_yh,a_ang,a_flags,a_team,a_flash,gm_teams,gm_over
.ifdef TERRAIN_GAME
.import terrain_quality
.endif
.export ui_overview,overview_ready,overview_markers_done,overview_closed

; Same source-grid overview and CHR split as loading, with live actor markers.
; The caller retires the renderer first. Simulation uses a fixed-bank bridge,
; so the game, bots and projectiles continue while this map is displayed.
ui_overview:
        ldx #31
@save_palette:
        lda pal_buffer,x
        sta LD_PALSV,x
        dex
        bpl @save_palette
        lda #0
        sta ui_live
        sta vram_queue_len
        sta nmi_ready
        sta ld_spec
        sta ld_rot
        sta st_pal
        sta OM_ACC
        ldx #7
@clear_fire:
        sta OM_FIRE,x
        dex
        bpl @clear_fire
        jsr clear_oam
        lda #1
        jsr bg_load
        jsr ld_mkpal
        lda #<LD_PAL
        sta ui_palsrc
        lda #>LD_PAL
        sta ui_palsrc+1
        lda #CHR_COMBO
        sta disp_chr+4
        lda #CHR_COMBO+1
        sta disp_chr+5
        lda #CHR_COMBO+2
        sta disp_sp
        lda #250
        sta disp_sp+1
        jsr ld_band
        jsr ld_text
        lda #<om_title
        sta ui_ptr
        lda #>om_title
        sta ui_ptr+1
        lda #24
        sta ui_row
        lda #1
        sta ui_col
        jsr text_small
        lda #<om_legend
        sta ui_ptr
        lda #>om_legend
        sta ui_ptr+1
        lda #26
        sta ui_row
        jsr text_small
        lda #<om_controls
        sta ui_ptr
        lda #>om_controls
        sta ui_ptr+1
        lda #28
        sta ui_row
        jsr text_small
.ifdef TERRAIN_GAME
        lda #25
        sta ui_row
        lda #1
        sta ui_col
        ldx terrain_quality
        lda om_quality_lo,x
        sta ui_ptr
        lda om_quality_hi,x
        sta ui_ptr+1
        jsr text_small
.endif
        jsr ld_attrs
        jsr attr_upload
        jsr ld_pal_build
        ldx #15
@sprite_palette:
        lda om_palette,x
        sta pal_buffer+16,x
        dex
        bpl @sprite_palette
        lda nmi_count
        sta OM_LAST
        sta OM_MARK_NMI
        jsr om_markers
        lda #$08
        jsr ppu_on_menu
        lda #3                    ; autonomous map/font IRQ split
        sta ppu_mode
        lda #$80
        sta ui_live
        lda #0
        sta pad_new
        sta pad_new+1
overview_ready:
        nop
@loop:
        jsr wait_nmi
        jsr ld_oam
.ifdef TERRAIN_GAME
        ldx OM_VIEWER
        lda pad_new,x
        and #BTN_SELECT
        beq @quality_done
        lda pad_held,x
        ora pad_new,x             ; retain A if the chord ended during a slow tick
        and #BTN_A
        beq @quality_done
        inc terrain_quality
        lda terrain_quality
        cmp #3
        bcc @quality_done
        lda #0
        sta terrain_quality
@quality_done:
.endif
        lda pad_new
        ora pad_new+1
        and #BTN_SELECT|BTN_START
        bne @close
        jsr overview_tick
        lda gm_over
        bne @close
        jsr om_markers
        jmp @loop
@close:
        jsr ppu_off
        jsr clear_oam
        lda #0
        sta ui_live
        sta vram_queue_len
        sta nmi_ready
        sta pad_new
        sta pad_new+1
        ldx #31
@restore:
        lda LD_PALSV,x
        sta pal_buffer,x
        dex
        bpl @restore
        lda #1
        sta pal_dirty
overview_closed:
        nop
        rts

om_markers:
        lda nmi_count
        sec
        sbc OM_MARK_NMI
        sta OM_ELAP
        lda nmi_count
        sta OM_MARK_NMI
        lda #0
        sta ld_n
        sta OM_ACTOR
@actor:
        ldx OM_ACTOR
        lda a_flags,x
        and #$08                  ; participant exists
        bne :+
        jmp @next
:       lda a_flash,x
        beq @dec_fire
        lda #20                   ; retain a short visible pulse after firing
        sta OM_FIRE,x
        bne @shape
@dec_fire:
        lda OM_FIRE,x
        sec
        sbc OM_ELAP
        bcs :+
        lda #0
:       sta OM_FIRE,x
@shape:
        lda #$C9                  ; other live participants: dot
        sta OM_TILE
        lda #2                    ; enemies / FFA opponents: red
        sta OM_PAL
        lda a_flags,x
        bmi @alive
        lda #$C8                  ; X remains while this participant is dead
        sta OM_TILE
        jmp @emit
@alive:
        cpx OM_VIEWER
        bne @team
        lda a_ang,x
        clc
        adc #16
        lsr a
        lsr a
        lsr a
        lsr a
        lsr a
        ora #$C0                  ; white dot/arrow, eight facing directions
        sta OM_TILE
        lda #0
        sta OM_PAL
        jmp @fire
@team:
        lda gm_teams
        beq @fire
        ldy OM_VIEWER
        lda a_team,x
        cmp a_team,y
        bne @fire
        lda #1
        sta OM_PAL
@fire:
        lda OM_FIRE,x
        beq @emit
        lda OM_MARK_NMI           ; one flash phase for this marker refresh
        and #4
        beq @emit
        lda #3                    ; shooting: flash yellow
        sta OM_PAL
@emit:
        ldx OM_ACTOR
        lda a_xh,x
        ldy a_yh,x
        jsr ld_cellpix
        lda u0
        sec
        sbc #4
        sta u0
        lda u1
        sec
        sbc #4
        sta u1
        lda OM_TILE
        ldx OM_PAL
        jsr ld_add
@next:
        inc OM_ACTOR
        lda OM_ACTOR
        cmp #8
        beq overview_markers_done
        jmp @actor
overview_markers_done:
        nop
        rts

om_palette: .byte $0F,$30,$0F,$30, $0F,$22,$0F,$0F, $0F,$16,$0F,$16, $0F,$28,$0F,$28
om_title: .byte "LIVE MAP - MATCH CONTINUES     ",0
om_legend: .byte "YOU:ARROW  OTHERS:DOT  DEAD:X  ",0
.ifdef TERRAIN_GAME
om_controls: .byte "A+SELECT:QUALITY START:RETURN",0
om_quality_lo: .byte <om_quality0,<om_quality1,<om_quality2
om_quality_hi: .byte >om_quality0,>om_quality1,>om_quality2
om_quality0: .byte "QUALITY: PLAY (DEFAULT)",0
om_quality1: .byte "QUALITY: DETAIL (SLOW)",0
om_quality2: .byte "QUALITY: FAST",0
.else
om_controls: .byte "SELECT/START:RETURN FIRE:YELLOW",0
.endif
.endif
