; HaloCE-NES menu core: included into every UI code bank (BANK04, BANK05, BANK12)
; so each bank can draw on its own; labels are module-local.

; finish a screen build (called by every init routine with jmp)
screen_show:
        jsr attr_upload
        lda #4
        sta st_pal
        jsr pal_build
        lda #$20                  ; 8x16 sprites, BG $0000
        jsr ppu_on_menu
        lda #$80
        sta ui_live
        jmp fade_in

; true (carry set) when P1 pressed A or Start
pressed_ok:
        lda ui_in
        and #BTN_A | BTN_START
        cmp #1
        rts

; ================================================================ palette / fades
; pal_buffer = screen palette darkened by st_pal steps of $10.
pal_build:
        ldy #15
@bg:    lda (ui_palsrc),y
        jsr dim
        sta pal_buffer,y
        dey
        bpl @bg
        ldx #0
        ldy #0
@sp:    lda #$0F
        sta pal_buffer+16,y
        iny
        lda spr_pal,x
        jsr dim
        sta pal_buffer+16,y
        iny
        lda spr_pal+1,x
        jsr dim
        sta pal_buffer+16,y
        iny
        lda spr_pal+2,x
        jsr dim
        sta pal_buffer+16,y
        iny
        inx
        inx
        inx
        cpx #9
        bne @sp
        ldx #3
@s3:    lda pal_spr3,x
        jsr dim
        sta pal_buffer+28,x
        dex
        bpl @s3
        lda #$0F
        sta pal_buffer+28
        lda #1
        sta pal_dirty
        rts

dim:    cmp #$0F                  ; A - st_pal*$10, black when it underflows
        beq @r
        pha
        lda st_pal
        asl a
        asl a
        asl a
        asl a
        sta u5
        pla
        sec
        sbc u5
        bcs @r
        lda #$0F
@r:     rts

fade_out:
        lda ui_live
        beq @r
        lda #0
        sta st_pal
@l:     inc st_pal
        jsr pal_build_safe
        jsr wait_nmi
        jsr wait_nmi
        lda st_pal
        cmp #4
        bcc @l
@r:     rts

fade_in:
        lda #4
        sta st_pal
@l:     dec st_pal
        jsr pal_build_safe
        jsr wait_nmi
        jsr wait_nmi
        lda st_pal
        bne @l
        rts

pal_build_safe:
        txa
        pha
        jsr pal_build
        pla
        tax
        rts

; ================================================================ VRAM writer
; ui_live = 0: write the PPU directly (rendering off); $80: append to vram_queue.
calc_addr:
        lda ui_row
        lsr a
        lsr a
        lsr a
        ora #$20
        sta ui_addr+1
        lda ui_row
        and #7
        asl a
        asl a
        asl a
        asl a
        asl a
        ora ui_col
        sta ui_addr
        rts

; open an entry of A bytes at ui_addr
q_open:
        sta ui_qlen
        bit ui_live
        bmi @q
        bit PPUSTATUS
        lda ui_addr+1
        sta PPUADDR
        lda ui_addr
        sta PPUADDR
        rts
@q:     clc
        adc #3
        adc vram_queue_len
        cmp #Q_BUDGET+1           ; keep each vblank's upload short (see Q_BUDGET)
        bcc @ok
        jsr q_flush
@ok:    txa
        pha
        ldx vram_queue_len
        lda ui_addr+1
        sta vram_queue,x
        lda ui_addr
        sta vram_queue+1,x
        lda ui_qlen
        sta vram_queue+2,x
        inx
        inx
        inx
        stx vram_queue_len
        pla
        tax
        rts

q_put:
        bit ui_live
        bmi @q
        sta PPUDATA
        rts
@q:     stx ui_qlen
        ldx vram_queue_len
        sta vram_queue,x
        inc vram_queue_len
        ldx ui_qlen
        rts

; hand the queue to the NMI and wait until it has been drained
q_flush:
        lda vram_queue_len
        beq @r
        lda #1
        sta nmi_ready
@w:     lda nmi_ready
        bne @w
@r:     rts

; A = tile, X = count at ui_row/ui_col
fill_row:
        pha
        stx u0
        jsr calc_addr
        lda u0
        jsr q_open
        pla
        ldx u0
@l:     jsr q_put
        dex
        bne @l
        rts

; clear X columns x Y rows from ui_row/ui_col with the panel fill tile
clear_rect:
        stx u1
        sty u2
@r:     lda #T_C1
        ldx u1
        jsr fill_row
        inc ui_row
        dec u2
        bne @r
        rts

; ================================================================ text
small_char:
        cmp #32
        bcc @q
        cmp #96
        bcc @r
@q:     lda #'?'
@r:     rts

; small font, multi-line ($0A), string at ui_ptr from ui_row/ui_col
text_small:
@line:  ldy #0
@m:     lda (ui_ptr),y
        beq @e
        cmp #$0A
        beq @e
        iny
        bne @m
@e:     sty u0
        cpy #0
        beq @skip
        jsr calc_addr
        lda u0
        jsr q_open
        ldy #0
@o:     lda (ui_ptr),y
        jsr small_char
        jsr q_put
        iny
        cpy u0
        bne @o
@skip:  lda (ui_ptr),y
        beq @done
        tya
        sec
        adc ui_ptr
        sta ui_ptr
        bcc :+
        inc ui_ptr+1
:       inc ui_row
        jmp @line
@done:  rts

; small font, one line padded with blanks to A columns
text_small_pad:
        sta u1
        ldy #0
@m:     lda (ui_ptr),y
        beq @e
        iny
        bne @m
@e:     sty u0
        jsr calc_addr
        lda u1
        jsr q_open
        ldy #0
@o:     lda #' '
        cpy u0
        bcs :+
        lda (ui_ptr),y
        jsr small_char
:       jsr q_put
        iny
        cpy u1
        bne @o
        rts

; big font (8x16), one line at ui_ptr, padded to A columns (0 = no padding)
text_big:
        sta u1
        ldy #0
@m:     lda (ui_ptr),y
        beq @e
        iny
        bne @m
@e:     sty u0
        cpy u1
        bcc :+
        sty u1
:       jsr calc_addr
        lda #0
        sta u2
@half:  lda u1
        beq @done
        jsr q_open
        ldy #0
@c:     lda #BIG_BASE
        cpy u0
        bcs @put
        lda (ui_ptr),y
        jsr big_tile
@put:   clc
        adc u2
        jsr q_put
        iny
        cpy u1
        bne @c
        lda u2
        bne @done
        inc u2
        lda ui_addr
        clc
        adc #32
        sta ui_addr
        bcc @half
        inc ui_addr+1
        bne @half
@done:  rts

big_tile:
        sec
        sbc #32
        bcc @q
        cmp #64
        bcs @q
        tax
        lda big_glyph,x
        asl a
        adc #BIG_BASE
        rts
@q:     lda #BIG_BASE + 2*44
        rts

; right-aligned big text ending at column A (inclusive)
text_big_right:
        sta u3
        ldy #0
@m:     lda (ui_ptr),y
        beq @e
        iny
        bne @m
@e:     tya
        eor #$FF
        sec
        adc u3
        clc
        adc #1
        sta ui_col
        lda #0
        jmp text_big

; far text block (BANK06) at text address ui_ptr: drawn line by line
text_far:
        lda #TEXT_BANK
text_far_bank:
        sta w3
@line:  lda ui_ptr
        sta uf_src
        lda ui_ptr+1
        sta uf_src+1
        lda #<ui_buf
        sta uf_dst
        lda #>ui_buf
        sta uf_dst+1
        ldy #32
        lda w3
        jsr uf_copy
        lda #0
        sta ui_buf+32
        ldy #0
@m:     lda ui_buf,y
        beq @e
        cmp #$0A
        beq @e
        iny
        bne @m
@e:     sty w2
        lda ui_ptr                ; advance the far pointer past this line
        sec
        adc w2
        sta ui_ptr
        bcc :+
        inc ui_ptr+1
:       lda ui_buf,y
        sta w1                    ; 0 = last line
        lda #0
        sta ui_buf,y
        lda ui_ptr
        pha
        lda ui_ptr+1
        pha
        lda #<ui_buf
        sta ui_ptr
        lda #>ui_buf
        sta ui_ptr+1
        jsr text_small
        pla
        sta ui_ptr+1
        pla
        sta ui_ptr
        inc ui_row
        lda w1
        bne @line
        rts

; read word A of the far table at (ui_ptr2) into ui_ptr
far_word:
        asl a
        clc
        adc ui_ptr2
        sta uf_src
        lda ui_ptr2+1
        adc #0
        sta uf_src+1
        lda #<ui_ptr
        sta uf_dst
        lda #>ui_ptr
        sta uf_dst+1
        ldy #2
        lda #TEXT_BANK
        jmp uf_copy

; decimal A -> ui_buf (0-terminated), ui_ptr = ui_buf
num_str:
        ldx #0
        ldy #0
@h:     cmp #100
        bcc @t
        sbc #100
        iny
        bne @h
@t:     sta u0
        tya
        beq :+
        ora #'0'
        sta ui_buf,x
        inx
:       lda u0
        ldy #0
@tl:    cmp #10
        bcc @o
        sbc #10
        iny
        bne @tl
@o:     sta u0
        tya
        bne :+
        cpx #0
        beq @ones
:       ora #'0'
        sta ui_buf,x
        inx
@ones:  lda u0
        ora #'0'
        sta ui_buf,x
        lda #0
        sta ui_buf+1,x
        lda #<ui_buf
        sta ui_ptr
        lda #>ui_buf
        sta ui_ptr+1
        rts

; copy string at ui_ptr into ui_buf at offset X, returns X past the end
str_cat:
        ldy #0
@l:     lda (ui_ptr),y
        sta ui_buf,x
        beq @r
        inx
        iny
        bne @l
@r:     rts

set_ptr_buf:
        lda #<ui_buf
        sta ui_ptr
        lda #>ui_buf
        sta ui_ptr+1
        rts

; ================================================================ attributes
pal_spread: .byte $00, $55, $AA, $FF
attr_mask:  .byte $03, $0C, $30, $C0

; A = palette, X = block column, Y = block row (shadow only)
attr_set:
        sta u4
        tya
        and #1
        asl a
        sta u3
        txa
        and #1
        ora u3
        sta u3
        tya
        lsr a
        asl a
        asl a
        asl a
        sta u5
        txa
        lsr a
        clc
        adc u5
        tay
        ldx u3
        lda attr_mask,x
        eor #$FF
        and ATTR_SHADOW,y
        sta u5
        ldx u4
        lda pal_spread,x
        ldx u3
        and attr_mask,x
        ora u5
        sta ATTR_SHADOW,y
        rts

; A = palette for blocks w0..w1 (inclusive) of block row w2; queued when live
attr_hrow:
        sta w3
        ldx w0
@l:     txa
        pha
        ldy w2
        lda w3
        jsr attr_set
        pla
        tax
        inx
        cpx w1
        beq @l
        bcc @l
        bit ui_live
        bpl @r
        ; queue the 8 attribute bytes of this attribute row
        lda w2
        lsr a
        asl a
        asl a
        asl a
        sta u4
        ora #$C0
        sta ui_addr
        lda #$23
        sta ui_addr+1
        lda #8
        jsr q_open
        ldy u4
        ldx #8
@q:     lda ATTR_SHADOW,y
        jsr q_put
        iny
        dex
        bne @q
@r:     rts

; whole attribute table from the shadow (rendering off)
attr_upload:
        bit PPUSTATUS
        lda #$23
        sta PPUADDR
        lda #$C0
        sta PPUADDR
        ldx #0
@l:     lda ATTR_SHADOW,x
        sta PPUDATA
        inx
        cpx #64
        bne @l
        rts

; ================================================================ screen helpers
clear_oam:
        lda #$FF
        ldx #0
@l:     sta OAM_PAGE0,x
        inx
        bne @l
        rts

; A = 0 title bank, 1 menu bank: CHR, background nametable, palette source
bg_load:
        sta ui_bgkind
        lda #0
        ldx #8
@sp:    sta spr_pal,x
        dex
        bpl @sp
        lda #CHR_UI_SPR-1
        jsr set_chr_sprites
        lda ui_bgkind
        bne @menu
        lda #CHR_UI_TITLE
        jsr set_chr_bg
        lda #<nt_title
        ldx #>nt_title
        ldy #<pal_title_bg
        sty ui_palsrc
        ldy #>pal_title_bg
        sty ui_palsrc+1
        jmp @nt
@menu:  lda #CHR_UI_MENU
        jsr set_chr_bg
        lda #<nt_menu
        ldx #>nt_menu
        ldy #<pal_menu_bg
        sty ui_palsrc
        ldy #>pal_menu_bg
        sty ui_palsrc+1
@nt:    sta uf_src
        stx uf_src+1
        bit PPUSTATUS
        lda #$80
        sta PPUCTRL               ; +1 increment, NMI on
        lda #$20
        sta PPUADDR
        lda #0
        sta PPUADDR
        lda #ART_BANK
        jmp uf_rle_vram

; big header text (string A/X) at row 2, col 2
header:
        sta ui_ptr
        stx ui_ptr+1
        lda #2
        sta ui_row
        sta ui_col
        lda #0
        jmp text_big

; panel box: ui_col, ui_row, w = u1, h = u2 (rendering off or small)
draw_box:
        lda ui_col
        sta w0
        lda u1
        sta w1
        lda u2
        sta w2
        lda #T_TL
        ldx #T_T
        ldy #T_TR
        jsr box_line
        dec w2
@mid:   dec w2
        beq @bot
        inc ui_row
        lda #T_L
        ldx #T_C1
        ldy #T_R
        jsr box_line
        jmp @mid
@bot:   inc ui_row
        lda #T_BL
        ldx #T_B
        ldy #T_BR
box_line:
        sta u3
        stx u4
        sty u5
        lda w0
        sta ui_col
        jsr calc_addr
        lda w1
        jsr q_open
        lda u3
        jsr q_put
        ldx w1
        dex
        dex
@l:     lda u4
        jsr q_put
        dex
        bne @l
        lda u5
        jmp q_put

; button legend at LEGEND_ROW: A label (ui_ptr) and B label (ui_ptr2, high byte 0 = none)
legend:
        lda #LEGEND_ROW
        sta ui_row
        lda #4
        sta ui_col
        lda #0
        jsr text_big_small
        lda #LEGEND_ROW*8-1
        sta OAM_PAGE0+0
        lda #SPR_A
        sta OAM_PAGE0+1
        lda #3
        sta OAM_PAGE0+2
        lda #16
        sta OAM_PAGE0+3
        lda ui_ptr2+1
        beq @r
        lda ui_ptr2
        sta ui_ptr
        lda ui_ptr2+1
        sta ui_ptr+1
        lda #LEGEND_ROW
        sta ui_row
        lda #17
        sta ui_col
        jsr text_big_small
        lda #LEGEND_ROW*8-1
        sta OAM_PAGE0+4
        lda #SPR_B
        sta OAM_PAGE0+5
        lda #3
        sta OAM_PAGE0+6
        lda #120
        sta OAM_PAGE0+7
@r:     rts
text_big_small:
        lda #10
        jmp text_small_pad

legend_std:
        lda #<s_select
        sta ui_ptr
        lda #>s_select
        sta ui_ptr+1
        lda #<s_back
        sta ui_ptr2
        lda #>s_back
        sta ui_ptr2+1
        jmp legend

; ================================================================ list widget
; l_row0/l_col/l_w/l_vis/l_bc0/l_bc1/l_cnt/l_get; ui_sel, ui_top.
list_get:
        jmp (l_get)

get_static:                       ; item A of the table at l_tab
        asl a
        tay
        lda l_tab
        sta ui_ptr
        lda l_tab+1
        sta ui_ptr+1
        lda (ui_ptr),y
        tax
        iny
        lda (ui_ptr),y
        sta ui_ptr+1
        stx ui_ptr
        rts

; draw visible item k (A = k, 0..l_vis-1) with palette (P1 if selected)
list_draw_item:
        sta u3
        clc
        adc ui_top
        sta w3
        lda u3
        asl a
        clc
        adc l_row0
        sta ui_row
        lda l_col
        sta ui_col
        lda w3
        cmp l_cnt
        bcs @blank
        jsr list_get
        lda l_w
        jsr text_big
        jmp @attr
@blank: lda #<s_empty
        sta ui_ptr
        lda #>s_empty
        sta ui_ptr+1
        lda l_w
        jsr text_big
@attr:  lda l_bc0
        sta w0
        lda l_bc1
        sta w1
        lda w3
        sec
        sbc ui_top
        asl a
        clc
        adc l_row0
        lsr a
        sta w2
        lda #0
        ldx w3
        cpx ui_sel
        bne :+
        lda #1
:       jmp attr_hrow

list_draw_all:
        lda #0
@l:     pha
        jsr list_draw_item
        pla
        clc
        adc #1
        cmp l_vis
        bcc @l
        jmp list_arrows

; scroll arrows at the right edge of the list
list_arrows:
        lda l_vis
        cmp l_cnt
        bcc :+
        rts
:       lda l_col
        clc
        adc l_w
        sta ui_col
        lda l_row0
        sta ui_row
        lda #T_R
        ldx ui_top
        beq :+
        lda #T_SCRUP
:       ldx #1
        jsr fill_row
        lda l_vis
        asl a
        clc
        adc l_row0
        sec
        sbc #1
        sta ui_row
        lda l_col
        clc
        adc l_w
        sta ui_col
        lda ui_top
        clc
        adc l_vis
        cmp l_cnt
        lda #T_R
        bcs :+
        lda #T_SCRDN
:       ldx #1
        jmp fill_row

; up/down handling. Returns carry set when the selection changed.
list_nav:
        lda ui_in
        and #BTN_UP
        beq @dn
        lda ui_sel
        bne :+
        lda l_cnt
:       sec
        sbc #1
        jmp @move
@dn:    lda ui_in
        and #BTN_DOWN
        beq @none
        lda ui_sel
        clc
        adc #1
        cmp l_cnt
        bcc @move
        lda #0
@move:  pha
        lda #SFX_NAV
        jsr sfx_play
        lda ui_sel
        sta u5                    ; old selection
        pla
        sta ui_sel
        ; scroll?
        cmp ui_top
        bcc @scrup
        sec
        sbc ui_top
        cmp l_vis
        bcs @scrdn
        ; same page: redraw palettes of old and new rows
        lda u5
        sec
        sbc ui_top
        jsr list_pal_item
        lda ui_sel
        sec
        sbc ui_top
        jsr list_pal_item
        sec
        rts
@scrup: lda ui_sel
        sta ui_top
        jmp @redraw
@scrdn: lda ui_sel
        sec
        sbc l_vis
        clc
        adc #1
        sta ui_top
@redraw:
        jsr list_draw_all
        sec
        rts
@none:  clc
        rts

; palette only for visible item k (A)
list_pal_item:
        sta u3
        clc
        adc ui_top
        sta w3
        lda l_bc0
        sta w0
        lda l_bc1
        sta w1
        lda u3
        asl a
        clc
        adc l_row0
        lsr a
        sta w2
        lda #0
        ldx w3
        cpx ui_sel
        bne :+
        lda #1
:       jmp attr_hrow

; keep ui_top so that ui_sel is visible
list_fix_top:
        lda ui_sel
        cmp ui_top
        bcs :+
        sta ui_top
:       lda ui_sel
        sec
        sbc ui_top
        cmp l_vis
        bcc @r
        lda ui_sel
        sec
        sbc l_vis
        clc
        adc #1
        sta ui_top
@r:     rts

; ================================================================ sprite pictures
; A = picture index, X = 0 map preview / 1 gametype icon; u0 = x, u1 = y
show_picture:
        sta w0
        stx w1
        lda u0
        sta w2
        lda u1
        sta w3
        lda w1
        bne @icon
        lda #<prev_tab
        sta ui_ptr2
        lda #>prev_tab
        sta ui_ptr2+1
        lda #CHR_UI_PREV
        bne @go
@icon:  lda #<icon_tab
        sta ui_ptr2
        lda #>icon_tab
        sta ui_ptr2+1
        lda #CHR_UI_ICON
@go:    clc
        adc w0
        sta disp_chr+4            ; R2 = this picture's 1 KB page
        ; record pointer (word table in BANK07)
        lda w0
        asl a
        clc
        adc ui_ptr2
        sta uf_src
        lda ui_ptr2+1
        adc #0
        sta uf_src+1
        lda #<ui_ptr2
        sta uf_dst
        lda #>ui_ptr2
        sta uf_dst+1
        ldy #2
        lda #ART_BANK
        jsr uf_copy
        ; 9 palette bytes -> spr_pal, 32 cell palettes -> ui_buf
        lda ui_ptr2
        sta uf_src
        lda ui_ptr2+1
        sta uf_src+1
        lda #<spr_pal
        sta uf_dst
        lda #>spr_pal
        sta uf_dst+1
        ldy #9
        lda #ART_BANK
        jsr uf_copy
        lda ui_ptr2
        clc
        adc #9
        sta uf_src
        lda ui_ptr2+1
        adc #0
        sta uf_src+1
        lda #<ui_buf
        sta uf_dst
        lda #>ui_buf
        sta uf_dst+1
        ldy #32
        lda #ART_BANK
        jsr uf_copy
        ; OAM entries 8..39 (32 sprites)
        ldx #0                    ; cell
        ldy #32                   ; OAM offset
@c:     lda ui_buf,x
        cmp #$FF
        beq @hide
        sta OAM_PAGE0+2,y
        txa
        and #$18                  ; row * 8 -> *2 = row*16
        asl a
        clc
        adc w3
        sta OAM_PAGE0,y
        txa
        asl a
        ora #1
        sta OAM_PAGE0+1,y
        txa
        and #7
        asl a
        asl a
        asl a
        clc
        adc w2
        sta OAM_PAGE0+3,y
        jmp @n
@hide:  lda #$FF
        sta OAM_PAGE0,y
@n:     iny
        iny
        iny
        iny
        inx
        cpx #32
        bne @c
        bit ui_live
        bpl @r
        lda st_pal
        jmp pal_build_safe
@r:     rts

hide_picture:
        lda #$FF
        ldx #32
@l:     sta OAM_PAGE0,x
        inx
        inx
        inx
        inx
        cpx #160
        bne @l
        rts

; ================================================================ save data
save_sum:                         ; returns u0/u1 = checksum of $7F00-$7FB4
        lda #$5A
        sta u0
        lda #$C3
        sta u1
        ldx #0
@l:     lda SAVE_SIG,x
        clc
        adc u0
        sta u0
        eor u1
        asl a
        adc #0
        sta u1
        inx
        cpx #<(SAVE_END-SAVE_SIG)
        bne @l
        rts

save_commit:
        ldx #7
@l:     lda st_variant,x
        sta SAVE_LAST,x
        dex
        bpl @l
        jsr save_sum
        lda u0
        sta SAVE_SUM
        lda u1
        sta SAVE_SUM+1
        rts
; ================================================================ gametypes
; list = 26 built-ins then the used custom slots
var_count:
        lda #NUM_BUILTIN
        sta u0
        ldx #0
@l:     jsr slot_ptr
        ldy #0
        lda (ui_ptr2),y
        beq :+
        inc u0
:       inx
        cpx #NUM_CUSTOM
        bne @l
        lda u0
        rts

; X = custom slot -> ui_ptr2 (preserves X)
slot_ptr:
        lda slot_lo,x
        sta ui_ptr2
        lda #>SAVE_CUST
        sta ui_ptr2+1
        lda slot_lo,x
        cmp #<SAVE_CUST
        bcs :+
        inc ui_ptr2+1
:       rts
slot_lo:
        .byte <(SAVE_CUST), <(SAVE_CUST+VREC_SIZE), <(SAVE_CUST+VREC_SIZE*2), <(SAVE_CUST+VREC_SIZE*3)

; A = list index -> ui_ptr2 = record (ROM or WRAM)
var_ptr:
        cmp #NUM_BUILTIN
        bcs @cust
        tax
        lda #<builtin_variants
        sta ui_ptr2
        lda #>builtin_variants
        sta ui_ptr2+1
@m:     cpx #0
        beq @r
        lda ui_ptr2
        clc
        adc #VREC_SIZE
        sta ui_ptr2
        bcc :+
        inc ui_ptr2+1
:       dex
        jmp @m
@r:     rts
@cust:  sec
        sbc #NUM_BUILTIN
        sta u0                    ; k-th used slot
        ldx #0
@s:     jsr slot_ptr
        ldy #0
        lda (ui_ptr2),y
        beq @n
        lda u0
        beq @r
        dec u0
@n:     inx
        cpx #NUM_CUSTOM
        bne @s
        rts

; name getter for the gametype list
get_variant_name:
        jsr var_ptr
name_to_buf:                      ; copy up to 12 chars of (ui_ptr2) into ui_buf
        ldy #0
@l:     lda (ui_ptr2),y
        beq @e
        sta ui_buf,y
        iny
        cpy #12
        bne @l
@e:     lda #0
        sta ui_buf,y
        jmp set_ptr_buf

; copy the record at ui_ptr2 into ui_edit
var_to_edit:
        ldy #VREC_SIZE-1
@l:     lda (ui_ptr2),y
        sta ui_edit,y
        dey
        bpl @l
        rts

; X = profile -> ui_ptr2 (WRAM)
prof_ptr:
        txa
        and #3
        tax
        lda prof_lo,x
        sta ui_ptr2
        lda #>SAVE_PROF
        sta ui_ptr2+1
        rts
prof_lo: .byte <SAVE_PROF, <(SAVE_PROF+PREC_SIZE), <(SAVE_PROF+PREC_SIZE*2), <(SAVE_PROF+PREC_SIZE*3)

get_profile_name:                 ; A = profile -> ui_ptr (copy in ui_buf)
        tax
        jsr prof_ptr
        ldy #0
@l:     lda (ui_ptr2),y
        beq @e
        sta ui_buf,y
        iny
        cpy #10
        bne @l
@e:     lda #0
        sta ui_buf,y
        jmp set_ptr_buf

; ================================================================ generic menus
; descriptor: header(2) getter(2) table(2) count row0 col w bc0 bc1 vis
;             desc_tab(2) actions(2) b_action sel_slot bgkind

goto_menu:
        sta st_menu
        lda #S_MENU
        sta ui_next
        rts

; alerts: A = alert id, X = action after OK/NO, Y = action after YES
alert:
        sta st_alert
        stx st_aret
        sty st_ayes
        lda #S_ALERT
        sta ui_next
        rts

two_panels_gt:                    ; list cols 1-14, detail cols 15-30
        lda #1
        sta ui_col
        lda #4
        sta ui_row
        lda #14
        sta u1
        lda #21
        sta u2
        jsr draw_box
        lda #15
        sta ui_col
        lda #4
        sta ui_row
        lda #16
        sta u1
        lda #21
        sta u2
        jmp draw_box
typedesc_tab: .word txt_typedesc0, txt_typedesc1, txt_typedesc2, txt_typedesc3, txt_typedesc4
; ---------------------------------------------------------------- core strings
; ================================================================ strings
s_empty:        .byte 0
s_select:       .byte "SELECT", 0
s_back:         .byte "BACK", 0
s_hdr_split:    .byte "SPLIT SCREEN", 0
s_hdr_local:    .byte "LOCAL PLAY", 0
s_hdr_solo:     .byte "ONE PLAYER", 0
.include "../gen/ui/ui_core_data.inc"
.include "../gen/ui/ui_vars.inc"
