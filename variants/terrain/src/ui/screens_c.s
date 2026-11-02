; HaloCE-NES menus, BANK12: option pages (gametype editor, profile controls),
; the name keyboard and "STEP 1: SELECT GAME". Called from BANK04 through uf_farcall.
.include "uihdr.inc"
.export init_options, upd_options, init_keyboard, upd_keyboard, init_edittype, upd_edittype

.segment "BANK12"
.include "core.inc"
; ================================================================ OPTIONS page
; item record: kind field nvals capbase label(2) values(2)
opt_page_ptr:                     ; ui_ptr2 = page descriptor
        lda st_optpage
        asl a
        tax
        lda opt_pages,x
        sta ui_ptr2
        lda opt_pages+1,x
        sta ui_ptr2+1
        rts

opt_item_ptr:                     ; A = item -> u0/u1 = record (clobbers Y)
        ldy #0
        cmp (ui_ptr2),y           ; past the generated items: the ALL WEAPONS record
        bcs opt_extra_ptr
        asl a
        asl a
        asl a
        sec                       ; +1 (count byte)
        adc ui_ptr2
        sta u0
        lda ui_ptr2+1
        adc #0
        sta u1
        rts

; extra item appended to a generated page (see opt_count)
opt_extra_ptr:
        ldx st_optpage
        lda opt_extra_lo,x
        sta u0
        lda opt_extra_hi,x
        sta u1
        rts

; A = number of items on the current page: the generated count, +1 on the
; pages that end with an item added here (opt_extra_hi non-zero)
opt_count:
        ldy #0
        lda (ui_ptr2),y
        ldx st_optpage
        ldy opt_extra_hi,x
        beq :+
        clc
        adc #1
:       rts

; value of item A -> A. The profile's PR_CONTROLS byte is shared: bits 0-1
; BUTTON SETTINGS (kind 1 record), bits 2-3 RUMBLE (kind 2 record).
opt_rd:
        jsr opt_var
        lda (ui_ptr),y
        ldx u4
        cpx #3
        beq @pistol
        cpx #2
        beq @hi
        jsr opt_shared
        bne @r
        and #3
@r:     rts
@hi:    lsr a
        lsr a
        and #3
        rts
@pistol:
        .repeat 4
        lsr a
        .endrepeat
        and #1
        rts

; A = new value of item ui_sel
opt_wr:
        sta u5
        lda ui_sel
        jsr opt_var
        lda u4
        cmp #3
        beq @pistol
        cmp #2
        beq @hi
        jsr opt_shared
        beq @lo
        lda u5
        sta (ui_ptr),y
        rts
@lo:    lda (ui_ptr),y
        and #$FC
        ora u5
        sta (ui_ptr),y
        rts
@hi:    lda u5
        asl a
        asl a
        sta u5
        lda (ui_ptr),y
        and #$F3
        ora u5
        sta (ui_ptr),y
        rts
@pistol:
        lda u5
        .repeat 4
        asl a
        .endrepeat
        sta u5
        lda (ui_ptr),y
        and #<~PISTOL_AUTO_BIT
        ora u5
        sta (ui_ptr),y
        rts

; Z set when the item opt_var just resolved is the kind 1 PR_CONTROLS byte
; (A and Y kept, X clobbered)
opt_shared:
        ldx u4
        cpx #1
        bne @r
        ldx w0                    ; field (opt_var)
        cpx #PR_CONTROLS
@r:     rts

; value pointer of item A -> ui_ptr (the byte), Y = 0
opt_var:
        jsr opt_item_ptr
        ldy #0
        lda (u0),y                ; kind (0 gametype, 1 profile, 2 profile bits 2-3)
        sta u4
        pha
        iny
        lda (u0),y                ; field
        sta w0
        pla
        bne @prof
        lda #<ui_edit
        clc
        adc w0
        sta ui_ptr
        lda #>ui_edit
        adc #0
        sta ui_ptr+1
        ldy #0
        rts
@prof:  ldx st_prof
        jsr prof_ptr
        lda ui_ptr2
        clc
        adc w0
        sta ui_ptr
        lda ui_ptr2+1
        adc #0
        sta ui_ptr+1
        jsr opt_page_ptr
        ldy #0
        rts

init_options:
        lda #1
        jsr bg_load
        lda st_optpage
        asl a
        tax
        lda opt_hdr,x
        pha
        lda opt_hdr+1,x
        tax
        pla
        jsr header
        lda #1
        sta ui_col
        lda #4
        sta ui_row
        lda #30
        sta u1
        jsr opt_page_ptr
        jsr opt_count
        sta l_cnt
        sta l_vis
        asl a
        clc
        adc #3
        sta u2
        jsr draw_box
        lda #1
        sta ui_col
        lda #19
        sta ui_row
        lda #30
        sta u1
        lda #7
        sta u2
        jsr draw_box
        lda #<opt_get
        sta l_get
        lda #>opt_get
        sta l_get+1
        lda #6
        sta l_row0
        lda #2
        sta l_col
        lda #28
        sta l_w
        lda #1
        sta l_bc0
        lda #14
        sta l_bc1
        lda #0
        sta ui_sel
        sta ui_top
        jsr list_draw_all
        jsr opt_caption
        lda #<s_select
        sta ui_ptr
        lda #>s_select
        sta ui_ptr+1
        lda #<s_done
        sta ui_ptr2
        lda #>s_done
        sta ui_ptr2+1
        jsr legend
        jmp screen_show

opt_hdr:
        .word s_hdr_rules, s_hdr_rules, s_hdr_rules, s_hdr_rules, s_hdr_rules
        .word s_hdr_playeropt, s_hdr_itemopt, s_hdr_indopt, s_hdr_controller, s_hdr_advanced

; "LABEL            VALUE" for item A, in ui_buf (28 chars)
opt_get:
        sta w2
        jsr opt_page_ptr
        lda w2
        jsr opt_item_ptr
        ldy #4
        lda (u0),y
        sta ui_ptr
        iny
        lda (u0),y
        sta ui_ptr+1
        ldx #0
        jsr str_cat               ; label
        lda #' '
@pad:   cpx #28
        bcs @val
        sta ui_buf,x
        inx
        bne @pad
@val:   lda #0
        sta ui_buf+28
        ; value string
        lda w2
        jsr opt_rd
        sta w0                    ; value index
        jsr opt_page_ptr
        lda w2
        jsr opt_item_ptr
        ldy #6
        lda (u0),y
        sta ui_ptr
        iny
        lda (u0),y
        sta ui_ptr+1
        lda w0
        asl a
        tay
        lda (ui_ptr),y
        tax
        iny
        lda (ui_ptr),y
        sta ui_ptr+1
        stx ui_ptr
        ldy #0                    ; length -> right align at 28
@m:     lda (ui_ptr),y
        beq @e
        iny
        bne @m
@e:     sty w1
        lda #28
        sec
        sbc w1
        tax
        ldy #0
@c:     lda (ui_ptr),y
        beq @d
        sta ui_buf,x
        inx
        iny
        bne @c
@d:     jmp set_ptr_buf

opt_caption:
        lda #20
        sta ui_row
        lda #2
        sta ui_col
        ldx #28
        ldy #5
        jsr clear_rect
        jsr opt_page_ptr
        lda ui_sel
        jsr opt_item_ptr
        ldy #3
        lda (u0),y                ; caption base
        cmp #OPT_CAP_LOCAL
        beq opt_caption_local
        sta w2
        lda ui_sel
        jsr opt_rd
        clc
        adc w2
        sta w2                    ; caption index
        lda #<caption_bank        ; its bank
        clc
        adc w2
        sta uf_src
        lda #>caption_bank
        adc #0
        sta uf_src+1
        lda #<w1
        sta uf_dst
        lda #>w1
        sta uf_dst+1
        ldy #1
        lda #TEXT_BANK
        jsr uf_copy
        lda #<caption_tab
        sta ui_ptr2
        lda #>caption_tab
        sta ui_ptr2+1
        lda w2
        asl a
        php
        clc
        adc ui_ptr2
        sta uf_src
        lda ui_ptr2+1
        adc #0
        plp
        adc #0
        sta uf_src+1
        lda #<ui_ptr
        sta uf_dst
        lda #>ui_ptr
        sta uf_dst+1
        ldy #2
        lda #TEXT_BANK
        jsr uf_copy
        lda #20
        sta ui_row
        lda #2
        sta ui_col
        lda w1
        jmp text_far_bank

; caption of an item added here (not in the CE caption tables): text in this bank
; (record bytes 8/9 point at a caption per value)
opt_caption_local:
        jsr opt_page_ptr
        lda ui_sel
        jsr opt_item_ptr
        ldy #8
        lda (u0),y
        sta u2
        iny
        lda (u0),y
        sta u3
        lda ui_sel
        jsr opt_rd
        asl a
        tay
        lda (u2),y
        tax
        iny
        lda (u2),y
        sta ui_ptr+1
        stx ui_ptr
        lda #20
        sta ui_row
        lda #2
        sta ui_col
        lda #<.bank(opt_rumble)
        jmp text_far_bank

upd_options:
        jsr list_nav
        bcc @lr
        jsr opt_caption
@lr:    lda ui_in
        and #BTN_LEFT | BTN_RIGHT | BTN_A
        beq @b
        jsr opt_page_ptr
        lda ui_sel
        jsr opt_item_ptr
        ldy #2
        lda (u0),y
        sta w3                    ; number of values
        lda ui_sel
        jsr opt_rd
        sta w0
        lda ui_in
        and #BTN_LEFT
        bne @dec
        lda w0                    ; right / A: next value (wraps)
        clc
        adc #1
        cmp w3
        bcc @set
        lda #0
        beq @set
@dec:   lda w0
        bne :+
        lda w3
:       sec
        sbc #1
@set:   jsr opt_wr
        lda #SFX_NAV
        jsr sfx_play
        lda ui_sel
        sec
        sbc ui_top
        jsr list_draw_item
        jsr opt_caption
@b:     lda ui_in
        and #BTN_B | BTN_START
        beq @r
        lda #SFX_BACK
        jsr sfx_play
        lda st_optret
        sta ui_action             ; run by the BANK04 loop
        rts
@r:     rts

; ================================================================ STEP 1: SELECT GAME (new gametype)
CE_TYPE_ORDER: .byte 1, 3, 0, 2, 4        ; CTF, KOTH, SLAYER, ODDBALL, RACE
TYPE_DEFAULT:  .byte 0, 17, 7, 12, 15     ; built-in template per engine type

init_edittype:
        lda #1
        jsr bg_load
        lda #<s_hdr_step1
        ldx #>s_hdr_step1
        jsr header
        jsr two_panels_gt
        lda #<get_static
        sta l_get
        lda #>get_static
        sta l_get+1
        lda #<t_types
        sta l_tab
        lda #>t_types
        sta l_tab+1
        lda #5
        sta l_cnt
        sta l_vis
        lda #6
        sta l_row0
        lda #2
        sta l_col
        lda #12
        sta l_w
        lda #1
        sta l_bc0
        lda #6
        sta l_bc1
        lda #2
        sta ui_sel
        lda #0
        sta ui_top
        jsr list_draw_all
        jsr et_detail
        jsr legend_std
        jmp screen_show

et_detail:
        ldx ui_sel
        lda CE_TYPE_ORDER,x
        pha
        lda #152
        sta u0
        lda #47
        sta u1
        pla
        pha
        ldx #1
        jsr show_picture
        lda #16
        sta ui_col
        lda #15
        sta ui_row
        ldx #14
        ldy #9
        jsr clear_rect
        pla
        asl a
        tax
        lda typedesc_tab,x
        sta ui_ptr
        lda typedesc_tab+1,x
        sta ui_ptr+1
        lda #16
        sta ui_col
        lda #15
        sta ui_row
        jmp text_far

upd_edittype:
        jsr list_nav
        bcc @k
        jsr et_detail
@k:     jsr pressed_ok
        bcc @b
        lda #SFX_CONFIRM
        jsr sfx_play
        ldx ui_sel
        lda CE_TYPE_ORDER,x
        tax
        lda TYPE_DEFAULT,x
        jsr var_ptr
        jsr var_to_edit
        ldx #11                   ; name "NEW00n"
        lda #0
@z:     sta ui_edit,x
        dex
        bpl @z
        ldx #4
@n:     lda s_new00,x
        sta ui_edit,x
        dex
        bpl @n
        lda st_slot
        clc
        adc #'1'
        sta ui_edit+5
        lda #0
        sta st_sel+3
        lda #M_EDITMENU
        jmp goto_menu
@b:     lda ui_in
        and #BTN_B
        beq @r
        lda #SFX_BACK
        jsr sfx_play
        lda #M_EDITLIST
        jmp goto_menu
@r:     rts

t_types: .word s_t_ctf, s_t_koth, s_t_slayer, s_t_oddball, s_t_race

; ================================================================ KEYBOARD (name entry)
; 4 rows x 10 keys + SPACE / DEL / DONE. Cursor 0..39 keys, 40 space, 41 del, 42 done.
init_keyboard:
        lda #1
        jsr bg_load
        lda #<s_hdr_gtname
        ldx #>s_hdr_gtname
        ldy st_kmax
        cpy #12
        beq :+
        lda #<s_hdr_profname
        ldx #>s_hdr_profname
:       jsr header
        lda #1
        sta ui_col
        lda #4
        sta ui_row
        lda #30
        sta u1
        lda #21
        sta u2
        jsr draw_box
        lda #5
        sta ui_row
        lda #3
        sta ui_col
        lda #<s_enter_name
        sta ui_ptr
        lda #>s_enter_name
        sta ui_ptr+1
        jsr text_small
        ; current length
        lda st_kptr
        sta ui_ptr2
        lda st_kptr+1
        sta ui_ptr2+1
        ldy #0
@len:   lda (ui_ptr2),y
        beq @le
        iny
        cpy st_kmax
        bne @len
@le:    sty st_klen
        lda #0
        sta st_kcur
        jsr kb_name
        ; key area: black gaps (so the highlight is only the key cell), text palette
        lda #KB_ROW0
        sta ui_row
@gap:   lda #2
        sta ui_col
        lda #T_BLANK
        ldx #28
        jsr fill_row
        inc ui_row
        lda ui_row
        cmp #KB_ROW0+10
        bne @gap
        lda #3
        sta w0
        lda #12
        sta w1
        lda #KB_ROW0/2
        sta w2
@kp:    lda #0
        jsr attr_hrow
        inc w2
        lda w2
        cmp #KB_ROW0/2+5
        bne @kp
        ; keys
        lda #0
@k:     pha
        jsr kb_key
        pla
        clc
        adc #1
        cmp #43
        bne @k
        jsr kb_hilite_on
        lda #<s_select
        sta ui_ptr
        lda #>s_select
        sta ui_ptr+1
        lda #<s_delete
        sta ui_ptr2
        lda #>s_delete
        sta ui_ptr2+1
        jsr legend
        jmp screen_show

; name field with cursor
kb_name:
        lda st_kptr
        sta ui_ptr2
        lda st_kptr+1
        sta ui_ptr2+1
        ldy #0
@c:     cpy st_klen
        bcs @pad
        lda (ui_ptr2),y
        sta ui_buf,y
        iny
        bne @c
@pad:   lda #'_'
        sta ui_buf,y
        iny
        lda #' '
@p2:    cpy #13
        bcs @e
        sta ui_buf,y
        iny
        bne @p2
@e:     lda #0
        sta ui_buf,y
        jsr set_ptr_buf
        lda #8
        sta ui_row
        lda #9
        sta ui_col
        lda #0
        jmp text_big

; draw key A
kb_key:
        sta w2
        cmp #40
        bcs @sp
        tax
        lda kb_chars,x
        sta ui_buf
        lda #0
        sta ui_buf+1
        jsr set_ptr_buf
        jsr kb_pos
        lda #1
        jmp text_big
@sp:    sec
        sbc #40
        asl a
        tax
        lda kb_special,x
        sta ui_ptr
        lda kb_special+1,x
        sta ui_ptr+1
        jsr kb_pos
        lda #0
        jmp text_big

; key w2 -> ui_row/ui_col and block range w0..w1, block row in u5
kb_pos:
        lda w2
        cmp #40
        bcs @sp
        ldx #0
@d:     cmp #10
        bcc @e
        sbc #10
        inx
        bne @d
@e:     asl a
        clc
        adc #6
        sta ui_col
        lsr a
        sta w0
        sta w1
        txa
        asl a
        clc
        adc #KB_ROW0
        sta ui_row
        lsr a
        sta u5
        rts
@sp:    sec
        sbc #40
        tax
        lda kb_spcol,x
        sta ui_col
        lsr a
        sta w0
        lda kb_spend,x
        sta w1
        lda #KB_ROW0+8
        sta ui_row
        lsr a
        sta u5
        rts
kb_spcol: .byte 6, 14, 20
kb_spend: .byte 5, 8, 11

kb_hilite_on:
        lda #1
        bne kb_hl
kb_hilite_off:
        lda #0
kb_hl:  pha
        lda st_kcur
        sta w2
        jsr kb_pos
        lda u5
        sta w2
        pla
        jmp attr_hrow

upd_keyboard:
        lda ui_in
        and #$0F
        bne :+
        jmp @btn
:
        jsr kb_hilite_off
        lda ui_in
        and #BTN_RIGHT
        beq @l
        lda st_kcur
        cmp #40
        bcs @rsp
        tax
        inx
        txa
        jsr kb_wrap_row
        jmp @mv
@rsp:   lda st_kcur
        clc
        adc #1
        cmp #43
        bcc :+
        lda #40
:       jmp @mv
@l:     lda ui_in
        and #BTN_LEFT
        beq @u
        lda st_kcur
        cmp #40
        bcs @lsp
        sec
        sbc #1
        jsr kb_wrap_row_l
        jmp @mv
@lsp:   lda st_kcur
        sec
        sbc #1
        cmp #40
        bcs :+
        lda #42
:       jmp @mv
@u:     lda ui_in
        and #BTN_UP
        beq @dn
        lda st_kcur
        cmp #40
        bcs @usp
        sec
        sbc #10
        bcs @mv
        ldx st_kcur               ; wrap to the specials row
        lda kb_down_sp,x
        jmp @mv
@usp:   sec
        sbc #40
        tax
        lda kb_sp_up,x
        jmp @mv
@dn:    lda st_kcur
        cmp #40
        bcs @dsp
        clc
        adc #10
        cmp #40
        bcc @mv
        sec
        sbc #40
        tax
        lda kb_down_sp,x
        jmp @mv
@dsp:   sec
        sbc #40
        tax
        lda kb_sp_dn,x
@mv:    sta st_kcur
        lda #SFX_NAV
        jsr sfx_play
        jmp kb_hilite_on
@btn:   lda ui_in
        and #BTN_START
        bne @done
        lda ui_in
        and #BTN_B
        bne @del
        lda ui_in
        and #BTN_A
        bne :+
        rts
:
        lda st_kcur
        cmp #42
        beq @done
        cmp #41
        beq @del
        ldx #' '
        cmp #40
        beq :+
        tax
        lda kb_chars,x
        tax
:       ldy st_klen
        cpy st_kmax
        bcc :+
        rts
:
        lda st_kptr
        sta ui_ptr2
        lda st_kptr+1
        sta ui_ptr2+1
        txa
        sta (ui_ptr2),y
        iny
        sty st_klen
        cpy st_kmax
        bcs :+
        lda #0
        sta (ui_ptr2),y
:       lda #SFX_CONFIRM
        jsr sfx_play
        jmp kb_name
@del:   ldy st_klen
        beq @r
        dey
        sty st_klen
        lda st_kptr
        sta ui_ptr2
        lda st_kptr+1
        sta ui_ptr2+1
        lda #0
        sta (ui_ptr2),y
        lda #SFX_BACK
        jsr sfx_play
        jmp kb_name
@done:  ; trailing spaces off; empty names are refused (CE message)
        lda st_kptr
        sta ui_ptr2
        lda st_kptr+1
        sta ui_ptr2+1
@trim:  ldy st_klen
        beq @empty
        dey
        lda (ui_ptr2),y
        cmp #' '
        bne @ok
        lda #0
        sta (ui_ptr2),y
        sty st_klen
        jmp @trim
@ok:    lda #SFX_CONFIRM
        jsr sfx_play
        lda st_kret
        sta ui_action             ; run by the BANK04 loop
        rts
@empty: lda #SFX_BACK
        jsr sfx_play
        lda #7
        ldx #$FF
        ldy #$FF
        jsr alert
        lda #S_KEYBOARD           ; OK returns to the keyboard
        sta st_aret
        rts
@r:     rts

kb_wrap_row:                      ; A = cur+1, wrap inside the row of 10
        sta u0
        and #$FF
        ldx #0
@l:     cmp #10
        bcc @e
        sbc #10
        inx
        bne @l
@e:     cmp #0
        bne @ok
        lda u0
        sec
        sbc #10
        rts
@ok:    lda u0
        rts
kb_wrap_row_l:                    ; A = cur-1 (may be -1 / row-1)
        sta u0
        clc
        adc #1                    ; original cursor
        ldx #0
@l:     cmp #10
        bcc @e
        sbc #10
        inx
        bne @l
@e:     cmp #0
        bne @ok
        lda u0
        clc
        adc #10
        rts
@ok:    lda u0
        rts
kb_sp_up:   .byte 32, 34, 37
kb_sp_dn:   .byte 2, 4, 7
kb_down_sp: .byte 40, 40, 40, 40, 41, 41, 41, 42, 42, 42
kb_chars:   .byte "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-'.!"
kb_special: .word s_k_space, s_k_del, s_k_done

; ---------------------------------------------------------------- items added to generated pages
; A normal record (kind, field, count, caption base OPT_CAP_LOCAL, label, values)
; + a word: caption table (one per value). (ALL WEAPONS moved to the pregame lobby.)
OPT_CAP_LOCAL = $FF
opt_extra_lo:   .byte 0, 0, 0, 0, 0, 0, 0, 0, <opt_rumble, <opt_pistol
opt_extra_hi:   .byte 0, 0, 0, 0, 0, 0, 0, 0, >opt_rumble, >opt_pistol
.assert OPG_CONTROLLER = 8 && OPG_ADVANCED = 9, error, "option page order"
s_off:          .byte "OFF", 0

; ---------------------------------------------------------------- RUMBLE (NES addition)
; CONTROLLER SETUP page, profile byte PR_CONTROLS bits 2-3 (record kind 2): 0 off (default).
; cfg_build: player 1's profile -> cfg_rumble (port 1), player 2's -> cfg_p2_rumble (port 2).
opt_rumble:
        .byte 2, PR_CONTROLS, 4, OPT_CAP_LOCAL
        .word ol_rumble, ov_rumble, rumble_caps
ol_rumble:      .byte "RUMBLE:", 0
ov_rumble:      .word s_off, s_low, s_medium, s_high
s_low:          .byte "LOW", 0
s_medium:       .byte "MEDIUM", 0
s_high:         .byte "HIGH", 0
rumble_caps:    .word cap_rumble, cap_rumble, cap_rumble, cap_rumble
cap_rumble:     .byte "SNES RUMBLE CONTROLLER", $0A, "(LIMITED RUN) ON THIS", $0A
                .byte "PLAYER'S PORT THROUGH AN", $0A, "ADAPTER THAT CARRIES THE IO", $0A, "BIT. EXPERIMENTAL.", 0

; ADVANCED CONTROLS: unused bit4 preserves the existing profile save format.
opt_pistol:
        .byte 3, PR_CONTROLS, 2, OPT_CAP_LOCAL
        .word ol_pistol, ov_pistol, pistol_caps
ol_pistol:      .byte "PISTOL FIRE:", 0
ov_pistol:      .word s_semi, s_auto
s_semi:        .byte "SEMI AUTO", 0
s_auto:        .byte "FULL AUTO", 0
pistol_caps:   .word cap_semi, cap_auto
cap_semi:      .byte "ONE PISTOL SHOT FOR EACH", $0A, "TRIGGER PULL. DEFAULT.", 0
cap_auto:      .byte "HOLD FIRE TO REPEAT PISTOL", $0A, "SHOTS AT ITS NORMAL CADENCE.", 0

s_done:         .byte "DONE", 0
s_delete:       .byte "DELETE", 0
s_hdr_rules:    .byte "SET GAME RULES", 0
s_hdr_playeropt: .byte "PLAYER OPTIONS", 0
s_hdr_itemopt:  .byte "ITEM OPTIONS", 0
s_hdr_indopt:   .byte "INDICATOR OPTIONS", 0
s_hdr_controller: .byte "CONTROLLER SETUP", 0
s_hdr_advanced: .byte "ADVANCED CONTROLS", 0
s_hdr_step1:    .byte "STEP 1: SELECT GAME", 0
s_hdr_gtname:   .byte "GAMETYPE NAME", 0
s_hdr_profname: .byte "PROFILE NAME", 0
s_enter_name:   .byte "ENTER A NAME", 0
s_k_space:      .byte "SPACE", 0
s_k_del:        .byte "DEL", 0
s_k_done:       .byte "DONE", 0
s_t_ctf:        .byte "CTF", 0
s_t_koth:       .byte "KING", 0
s_t_slayer:     .byte "SLAYER", 0
s_t_oddball:    .byte "ODDBALL", 0
s_t_race:       .byte "RACE", 0
s_new00:        .byte "NEW00"
.include "../gen/ui/ui_opts.inc"
