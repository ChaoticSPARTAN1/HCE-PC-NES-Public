; Map loader: header parse, RLE grid -> WRAM, palettes, wall styles.
.include "../core/defs.inc"
.include "../core/engine.inc"

.import map_table, map_banks, pal_buffer, map_styles
.importzp pal_dirty
.export load_map, map_bank_of
.exportzp map_id, map_w_shift, map_h, spawn_ptr, spawn_count, item_ptr, item_count
.export flag_pos, hill_ptr, hill_count, map_bank_cur

.segment "ZEROPAGE"
map_id:      .res 1
map_w_shift: .res 1
map_h:       .res 1
spawn_ptr:   .res 2    ; absolute address in the map bank
spawn_count: .res 1
item_ptr:    .res 2
item_count:  .res 1
rle_x:       .res 1
rle_y:       .res 1
rle_w:       .res 1

.segment "BSS"
flag_pos:     .res 4   ; red x,y blue x,y
hill_ptr:     .res 2
hill_count:   .res 1
map_bank_cur: .res 1

.segment "CODE"
; A = map id -> A = its bank
map_bank_of:
        tax
        lda map_banks,x
        rts

; pal_buffer,X -> at least luminance row 2 (keeps hue), black stays sky blue
brighten:
        lda pal_buffer,x
        and #$0F
        cmp #$0D
        bcc @hue
        lda #$01             ; greys/black -> blue
@hue:   sta tmp0
        lda pal_buffer,x
        and #$30
        cmp #$20
        bcs @r
        lda tmp0
        ora #$20
        sta pal_buffer,x
@r:     rts

; Advance ptr0 by Y, then Y = 0.
adv_ptr0:
        tya
        clc
        adc ptr0
        sta ptr0
        bcc @n
        inc ptr0+1
@n:     ldy #0
        rts

; A = map id. Leaves the map bank mapped at $A000.
load_map:
        sta map_id
        tax
        lda map_banks,x
        sta map_bank_cur
        BANK_A000 map_bank_cur
        lda map_id
        asl a
        tax
        lda map_table,x
        sta ptr0
        lda map_table+1,x
        sta ptr0+1
        ldy #1
        lda (ptr0),y
        sta map_w_shift
        iny
        lda (ptr0),y
        sta map_h
        iny
        lda (ptr0),y
        sta ptr2
        iny
        lda (ptr0),y
        sta ptr2+1           ; grid
        iny
        ldx #0
@pal:   lda (ptr0),y
        sta pal_buffer,x
        iny
        inx
        cpx #16
        bne @pal
.ifdef BASE_LOD_GAME
        lda map_id
        cmp #10
        bne :+
        lda #$10
        sta pal_buffer+10
        sta pal_buffer+14
        lda #$2D
        sta pal_buffer+11
        sta pal_buffer+15
:
.endif
        lda (ptr0),y         ; style_count
        sta tmp0
        iny
        ldx #0
@sty:   lda (ptr0),y
        sta map_styles,x
        iny
        inx
        cpx tmp0
        bne @sty
@stf:   cpx #16              ; unused styles default to style 1
        beq @sd
        lda map_styles+1
        sta map_styles,x
        inx
        bne @stf
@sd:    jsr adv_ptr0
        lda (ptr0),y
        sta spawn_count
        inc ptr0
        bne @s1
        inc ptr0+1
@s1:    lda ptr0
        sta spawn_ptr
        lda ptr0+1
        sta spawn_ptr+1
        ; skip spawns: count*4
        lda spawn_count
        jsr skip4
        lda (ptr0),y
        sta item_count
        inc ptr0
        bne @i1
        inc ptr0+1
@i1:    lda ptr0
        sta item_ptr
        lda ptr0+1
        sta item_ptr+1
        lda item_count
        jsr skip4
        ldy #0
@fl:    lda (ptr0),y
        sta flag_pos,y
        iny
        cpy #4
        bne @fl
        lda (ptr0),y
        sta hill_count
        iny
        jsr adv_ptr0
        lda ptr0
        sta hill_ptr
        lda ptr0+1
        sta hill_ptr+1
        lda #1
        sta pal_dirty
        jmp decode_grid

; ptr0 += A*4
skip4:
        sta tmp1
        lda #0
        sta tmp2
        asl tmp1
        rol tmp2
        asl tmp1
        rol tmp2
        lda ptr0
        clc
        adc tmp1
        sta ptr0
        lda ptr0+1
        adc tmp2
        sta ptr0+1
        ldy #0
        rts

; RLE (count, value) pairs from ptr2 into the 64-wide WRAM grid.
decode_grid:
        ; fill with solid style 1
        lda #<MAPGRID
        sta ptr1
        lda #>MAPGRID
        sta ptr1+1
        ldx #16
        ldy #0
        lda #1
@f:     sta (ptr1),y
        iny
        bne @f
        inc ptr1+1
        dex
        bne @f
        ldx map_w_shift
        lda #1
@ws:    dex
        bmi @wd
        asl a
        jmp @ws
@wd:    sta rle_w
        lda #0
        sta rle_x
        sta rle_y
@pair:  ldy #0
        lda (ptr2),y
        beq @done
        sta tmp0             ; count
        iny
        lda (ptr2),y
        sta tmp1             ; value
        lda ptr2
        clc
        adc #2
        sta ptr2
        bcc @run
        inc ptr2+1
@run:   ; cell address = MAPGRID + y*64 + x
        lda rle_y
        lsr a
        lsr a
        clc
        adc #>MAPGRID
        sta ptr1+1
        lda rle_y
        and #3
        lsr a
        ror a
        ror a
        ora rle_x
        sta ptr1
        lda tmp1
        ldy #0
        sta (ptr1),y
        inc rle_x
        lda rle_x
        cmp rle_w
        bne @nx
        lda #0
        sta rle_x
        inc rle_y
        lda rle_y
        cmp #64
        beq @done
@nx:    dec tmp0
        bne @run
        jmp @pair
@done:  rts

; ---------------------------------------------------------------------------
; Copy spawns (up to MAX_SPAWN, evenly sampled), items (weapons/equipment,
; up to MAX_ITEMS) and teleporter exits into WRAM. Map bank must be mapped.
.include "game.inc"
.include "items.inc"
.export copy_map_tables, tele_x, tele_y, ball_x, ball_y, hill_x, hill_y

.segment "WBSS2"
tele_x: .res 32
tele_y: .res 32

.segment "BSS2"
ball_x: .res 1
ball_y: .res 1
hill_x: .res 1
hill_y: .res 1

.segment "CODE"
copy_map_tables:
        ; ---- spawns: stride = ceil(count / 32) ----
        lda #1
        sta tmp3
@st:    lda tmp3
        asl a
        asl a
        asl a
        asl a
        asl a                ; stride*32
        cmp spawn_count
        bcs @sd
        inc tmp3
        jmp @st
@sd:    lda spawn_ptr
        sta ptr1
        lda spawn_ptr+1
        sta ptr1+1
        ldx #0               ; out index
        lda #0
        sta tmp4             ; in index
@sl:    lda tmp4
        cmp spawn_count
        bcs @sdone
        cpx #MAX_SPAWN
        bcs @sdone
        ldy #0
        lda (ptr1),y
        sta sp_x,x
        iny
        lda (ptr1),y
        sta sp_y,x
        iny
        lda (ptr1),y
        sta sp_ang,x
        iny
        lda (ptr1),y
        sta sp_team,x
        inx
        ; advance stride entries
        lda tmp3
        clc
        adc tmp4
        sta tmp4
        lda tmp3
        asl a
        asl a
        clc
        adc ptr1
        sta ptr1
        bcc @sl
        inc ptr1+1
        jmp @sl
@sdone: stx spawn_n
        ; ---- items: weapons/powerups first, then grenades, up to ITEM_DROP0
        ; (the last ITEM_DROPS slots are kept for dropped weapons) ----
        lda #$FF
        sta ball_x
        ldx #0
        stx tmp5             ; pass 0 = non-grenades, 1 = grenades
@ipass: lda item_ptr
        sta ptr1
        lda item_ptr+1
        sta ptr1+1
        lda #0
        sta tmp4
@il:    lda tmp4
        cmp item_count
        bcs @inx
        ldy #2
        lda (ptr1),y         ; id
        cmp #ITEM_BALL
        bne @nb
        ldy #0
        lda (ptr1),y
        sta ball_x
        iny
        lda (ptr1),y
        sta ball_y
        jmp @inext
@nb:    bcs @inext
        cmp #ITEM_FRAG       ; grenade (10/11) <=> pass 1
        beq @gr
        cmp #ITEM_PLASMA
        beq @gr
        ldy tmp5
        bne @inext
        beq @take
@gr:    ldy tmp5
        beq @inext
@take:  cpx #ITEM_DROP0
        bcs @inext
        sta it_id,x
        ldy #0
        lda (ptr1),y
        sta it_x,x
        iny
        lda (ptr1),y
        sta it_y,x
        ldy #3
        lda (ptr1),y
        sta it_resp,x
        inx
@inext: inc tmp4
        lda ptr1
        clc
        adc #4
        sta ptr1
        bcc @il
        inc ptr1+1
        jmp @il
@inx:   inc tmp5
        lda tmp5
        cmp #2
        bcc @ipass
@idone: stx item_n
        ; ---- hill 0 ----
        lda #$FF
        sta hill_x
        lda hill_count
        beq @tele
        ldy #0
        lda hill_ptr
        sta ptr1
        lda hill_ptr+1
        sta ptr1+1
        lda (ptr1),y
        sta hill_x
        iny
        lda (ptr1),y
        sta hill_y
        ; ---- teleporter exits: scan the grid for $C0+c ----
@tele:  ldx #31
        lda #$FF
@tc:    sta tele_x,x
        dex
        bpl @tc
        lda #<MAPGRID
        sta ptr1
        lda #>MAPGRID
        sta ptr1+1
        lda #0
        sta tmp4             ; row
@tr:    ldy #0
@tcol:  lda (ptr1),y
        cmp #$C0
        bcc @tn
        cmp #$E0
        bcs @tn
        and #$1F
        tax
        tya
        sta tele_x,x
        lda tmp4
        sta tele_y,x
@tn:    iny
        cpy #64
        bne @tcol
        lda ptr1
        clc
        adc #64
        sta ptr1
        bcc @tr2
        inc ptr1+1
@tr2:   inc tmp4
        lda tmp4
        cmp #64
        bne @tr
        rts
