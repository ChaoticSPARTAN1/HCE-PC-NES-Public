; HaloCE-NES grid raycaster and chunky-tile composer (renderer bank BANK00).
;
; The view is 28 tile columns x (2*HR) tile rows. Each tile column holds two
; rays (4 px each) and each tile row two chunk rows (4 px each), so a tile is
; a 2x2 block of chunk pixels drawn with the 256 "combo" tiles:
;   code = TL | TR<<2 | BL<<4 | BR<<6   (2-bit colours)
; Colour 0 black (outlines), 1 sky (upper palettes) / ground (lower palettes),
; 2 lit wall, 3 shaded wall. The lower half mirrors the upper half: its codes
; are the upper codes with nibbles swapped.
.include "../core/defs.inc"
.include "../core/engine.inc"
.include "tracker.inc"

.import invc_lo, invc_hi, cosm, ray_off0, ray_off1, ray_off2, seccor, seccor1, seccor2
.import map_scale_k, attr_dirty
.import hh_lo_tab, hh_hi_tab, nibswap, mul8, mul8x16

.export render_view, build_attrs, render_set_scale, compose_reset
.ifdef BASE_LOD_GAME
.export render_occlusion
.endif
.exportzp cam_x, cam_y, cam_ang, v_half, v_row0, v_stage_hi, v_view, cam_zoom, cam_frac
.export ray_hh, view_hue, map_styles
.ifdef TERRAIN_GAME
.export ray_w,ray_f
.export oam_sort_scratch
.exportzp ang_hi,ray_i,ang,ddx,ddy,sdx,sdy,dcx,dcy,rowp,dist,colptr,colptr2
.exportzp v_hr,sub_d,ytop,ybot,tkl,tkr,fl,fr,wwl,wwr,cl
.importzp map_id
.import terrain_game_palette
.import terrain_game_skies
.export render_occlusion
.export render_skies
.endif

MAXD = 16              ; draw distance in cells

.segment "ZEROPAGE"
cam_x:      .res 2     ; 8.8, high byte = cell
cam_y:      .res 2
cam_ang:    .res 1
cam_frac:   .res 1     ; sub-unit facing (zoom)
cam_zoom:   .res 1     ; 0 none, 1 = 2x, 3 = 8x
ang_hi:     .res 1
v_half:     .res 1     ; chunk rows above the horizon (2*HR)
v_row0:     .res 1     ; first staging row of this view (0 or 12)
v_stage_hi: .res 1     ; $60 / $64
v_view:     .res 1     ; 0 / 1
ray_i:      .res 1
ang:        .res 1
ddx:        .res 2
ddy:        .res 2
sdx:        .res 2
sdy:        .res 2
dcx:        .res 2
dcy:        .res 2
rowp:       .res 2
dist:       .res 2
colptr:     .res 2
colptr2:    .res 2
v_hr:       .res 1
sub_d:      .res 1
ytop:       .res 1
ybot:       .res 1
tkl:        .res 1
tkr:        .res 1
fl:         .res 1
fr:         .res 1
wwl:        .res 1
wwr:        .res 1
cl:         .res 1

.segment "WBSS"
ray_hh:   .res RAYS
ray_w:    .res RAYS
ray_hue:  .res RAYS
ray_key:  .res RAYS
ray_tk:   .res RAYS
.ifdef TERRAIN_GAME
; Composition finishes before OAM sorting. No simulation/NMI service reads
; tile keys, so the 24-byte draw order can share this dead renderer scratch.
oam_sort_scratch = ray_tk
.endif
ray_f:    .res RAYS
ray_plane: .res RAYS
ray_ww:   .res RAYS
view_hue: .res 32      ; [view*16 + quadrant column]
map_styles: .res 16    ; per wall style: bit0 = hue B
seccor_ram: .res RAYS  ; fisheye correction x map wall scale

.segment "BANK00"

; A = map wall factor (256ths): taller walls on maps with small cells.
render_set_scale:
.ifdef TERRAIN_GAME
        pha
        lda map_id
        cmp #TERRAIN_MAP_ID
        bne :+
        jsr terrain_game_palette
:       pla
.endif
        sta tmp0
        ldx #RAYS-1
@l:     stx tmp1
        lda seccor,x
        ldy tmp0
        jsr mul8
        ldx tmp1
        lda m_hi
        sta seccor_ram,x
        dex
        bpl @l
        rts

; Forget the per-buffer "already sky" rows (new match / view mode).
compose_reset:
        lda #1
        sta attr_dirty
        sta attr_dirty+1
        lda #0
        ldx #63
@l:     sta STAGE0+$3C0,x
        sta STAGE1+$3C0,x
        dex
        bpl @l
        rts

; Legacy unused tracker helper (the active radar is in the HUD bank).
; Motion tracker disc in the bottom-left of the current view (call after
; render_view). Single view: 4x4 tiles, split: 3x3. The bottom half of each
; view is stored mirrored in staging, hence the descending row offsets.
draw_tracker:
        lda v_half
        cmp #24
        bne @split
        lda #4
        sta tmp3             ; size in tiles
        ldx #3
@s1:    lda trk_off32,x
        sta trk_off,x
        dex
        bpl @s1
        lda #<trk32
        sta ptr1
        lda #>trk32
        sta ptr1+1
        jmp @draw
@split: lda #4
        sta tmp3
        ldx #3
@s2:    lda trk_off24,x
        clc
        adc v_row0
        sta trk_off,x
        dex
        bpl @s2
        lda #<trk32
        sta ptr1
        lda #>trk32
        sta ptr1+1
@draw:  lda #0
        sta tmp4             ; column
@col:   lda tmp4
        clc
        adc #VIEW_COL0
        asl a
        asl a
        asl a
        asl a
        asl a
        sta colptr
        lda v_stage_hi
        sta colptr+1
        lda #0
        sta tmp5             ; row
@row:   lda tmp5
        ldx tmp3
        jsr @mul             ; A = row * size
        clc
        adc tmp4
        tay
        lda (ptr1),y
        ldx tmp5
        ldy trk_off,x
        sta (colptr),y
        inc tmp5
        lda tmp5
        cmp tmp3
        bne @row
        inc tmp4
        lda tmp4
        cmp tmp3
        bne @col
        rts
@mul:   sta tmp6
        lda #0
@m:     dex
        bmi @md
        clc
        adc tmp6
        jmp @m
@md:    rts

trk32: .byte TRACKER32
trk24: .byte TRACKER24
trk_off32: .byte 15, 14, 13, 12
trk_off24: .byte 9, 8, 7, 6     ; split views: rows 8-11 mirrored

.segment "WBSS"
trk_off: .res 4
attr_mode: .res 1
attr_chg:  .res 1

.segment "BANK00"
; Fold a 10-bit angle (A = low 8 bits, X = high bits 0-3) into 0..90 deg.
; Returns A:Y = |1/cos| (8.8, capped), X = |cos| * 127.
fold:
        sta tmp0
        txa
        and #1
        beq @lo              ; within 0..255 of the half turn
        lda tmp0
        bne @mirror
        lda #$FF             ; exactly 90 deg: cos = 0
        ldy #$3F
        ldx #0
        rts
@mirror:
        lda #0               ; 512 - m = 256 - low byte
        sec
        sbc tmp0
        tax
        jmp @get
@lo:    ldx tmp0
@get:   lda invc_hi,x
        tay
        lda cosm,x
        pha
        lda invc_lo,x
        sta tmp1
        pla
        tax
        lda tmp1
        rts

; ---------------------------------------------------------------------------
render_view:
.ifdef BASE_LOD_GAME
        jsr render_occlusion
.else
        ; camera facing in 1024ths: (cam_ang:cam_frac) >> 6
        lda cam_frac
        rol a
        rol a
        rol a
        and #3
        sta tmp0
        lda cam_ang
        asl a
        asl a
        ora tmp0
        sta cam10
        lda cam_ang
        lsr a
        lsr a
        lsr a
        lsr a
        lsr a
        lsr a
        sta cam10+1
        jsr cast_rays
.endif
        jsr mark_edges
        jsr finalize_rays
        jsr compose
        jmp view_hues
.if .defined(BASE_LOD_GAME) .or .defined(TERRAIN_GAME)
; Original collision-grid ray heights for sprites, before visual-only filtering.
render_occlusion:
        lda cam_frac
        rol a
        rol a
        rol a
        and #3
        sta tmp0
        lda cam_ang
        asl a
        asl a
        ora tmp0
        sta cam10
        lda cam_ang
        lsr a
        lsr a
        lsr a
        lsr a
        lsr a
        lsr a
        sta cam10+1
        jmp cast_rays
.endif

; ---------------------------------------------------------------------------
cast_rays:
        ; pass A: every 4th ray, plus the last ray
        ldx #0
@pa:    stx ray_i
        jsr cast_one
        lda ray_i
        clc
        adc #4
        tax
        cpx #RAYS
        bcc @pa
        ldx #RAYS-1
        stx ray_i
        jsr cast_one
        ldx #RAYS-2
        stx ray_i
        jsr cast_one
        ; pass B: rays 2, 6, ... from neighbours two away
        lda #2
        sta sub_d
        ldx #2
@pb:    jsr fill_or_cast
        txa
        clc
        adc #4
        tax
        cpx #RAYS-2
        bcc @pb
        ; pass C: odd rays from immediate neighbours (split screen: always the
        ; left neighbour's hit -- 8 px wall columns, about a third fewer casts)
        lda v_half
        cmp #20
        bcs @full
        ldx #1
@pcs:   lda ray_hh-1,x
        sta ray_hh,x
        lda ray_w-1,x
        sta ray_w,x
        lda ray_hue-1,x
        sta ray_hue,x
        lda ray_plane-1,x
        sta ray_plane,x
        lda ray_u-1,x
        sta ray_u,x
        lda ray_key-1,x
        sta ray_key,x
        inx
        inx
        cpx #RAYS-1
        bcc @pcs
        rts
@full:  lda #1
        sta sub_d
        ldx #1
@pc:    jsr fill_or_cast
        inx
        inx
        cpx #RAYS-1
        bcc @pc
        rts

; Ray X lies midway between X-d and X+d (d = sub_d). Interpolate when both
; neighbours hit similar walls (same colour, height within 2), else cast.
fill_or_cast:
        stx ray_i
        txa
        sec
        sbc sub_d
        tay                  ; left neighbour
        txa
        clc
        adc sub_d
        tax                  ; right neighbour
        lda ray_key,y
        cmp #$FF
        beq @cast
        lda ray_key,x
        cmp #$FF
        beq @cast
        lda ray_w,y
        cmp ray_w,x
        bne @cast
        lda ray_hue,y
        cmp ray_hue,x
        bne @cast
        lda ray_hh,y
        sec
        sbc ray_hh,x
        bcs @pos
        eor #$FF
        adc #1
@pos:   sta tmp1             ; |hh difference|; allow 2 + hh/8 (relative error)
        lda ray_hh,y
        lsr a
        lsr a
        lsr a
        clc
        adc #3
        cmp tmp1
        bcc @cast
        beq @cast
        lda ray_hh,y
        clc
        adc ray_hh,x
        ror a
        sty tmp0
        ldy ray_i
        sta ray_hh,y
        ldx tmp0
        lda ray_w,x
        sta ray_w,y
        lda ray_hue,x
        sta ray_hue,y
        lda ray_plane,x
        sta ray_plane,y
        ; texture coordinate: left + (right - left) / 2 (signed: wraps at cell edges)
        stx tmp1
        lda ray_i
        clc
        adc sub_d
        tax
        lda ray_u,x          ; right
        ldx tmp1
        sec
        sbc ray_u,x
        cmp #$80
        ror a
        clc
        adc ray_u,x
        sta ray_u,y
        lda ray_key,x        ; same key as the left neighbour: no outline
        sta ray_key,y
        ldx ray_i
        rts
@cast:  jsr cast_one
        ldx ray_i
        rts

; ptr2 = ptr1 (distance 8.8) * |A| / 128, A = signed direction component
dist_mul:
        bpl @p
        eor #$FF
        clc
        adc #1
@p:     asl a
        jmp mul8x16

; DDA inner loop for one quadrant. Y = map column, rowp = map row pointer.
.macro DDA_LOOP xpos, ypos
.local step, sx, sx2, sy, xok, yok
step:   lda sdx+1
        cmp sdy+1
        bcc sx               ; A = sdx+1 already
        bne sy
        lda sdx
        cmp sdy
        bcs sy
sx2:    lda sdx+1
sx:     cmp #MAXD
        bcc xok
        jmp ray_far
xok:    lda sdx
        clc
        adc ddx
        sta sdx
        lda sdx+1
        adc ddx+1
        sta sdx+1
.if xpos
        iny
.else
        dey
.endif
        lda (rowp),y
        beq step
        bmi step
        ldx #0
        jmp ray_hit
sy:     lda sdy+1
        cmp #MAXD
        bcc yok
        jmp ray_far
yok:    lda sdy
        clc
        adc ddy
        sta sdy
        lda sdy+1
        adc ddy+1
        sta sdy+1
.if ypos
        lda rowp
        clc
        adc #64
        sta rowp
        bcc :+
        inc rowp+1
:
.else
        lda rowp
        sec
        sbc #64
        sta rowp
        bcs :+
        dec rowp+1
:
.endif
        lda (rowp),y
        beq step
        bmi step
        ldx #1
        jmp ray_hit
.endmacro

; Cast ray ray_i: fills ray_hh / ray_w / ray_hue / ray_key.
cast_one:
        ; ray angle (1024ths of a turn) = camera + perspective-correct offset
        ; of this column for the current zoom (Xbox CE: 70 deg horizontal FOV)
        ldy ray_i
        lda cam_zoom
        beq @z0
        cmp #1
        beq @z1
        lda ray_off2,y
        jmp @zo
@z1:    lda ray_off1,y
        jmp @zo
@z0:    lda ray_off0,y
@zo:    ldx #0
        cmp #$80
        bcc @op
        dex
@op:    clc
        adc cam10
        sta ang
        txa
        adc cam10+1
        and #3
        sta ang_hi
        ; x: |1/cos| and signed |cos| (negative in quadrants 1-2)
        lda ang
        ldx ang_hi
        jsr fold
        sta ddx
        sty ddx+1
        lda ang_hi
        cmp #1
        beq @cn
        cmp #2
        bne @cp
@cn:    txa
        eor #$FF
        clc
        adc #1
        tax
@cp:    stx tmp3
        ; y: angle - 90 deg folded the same way (negative in quadrants 2-3)
        lda ang_hi
        sec
        sbc #1
        and #3
        tax
        lda ang
        jsr fold
        sta ddy
        sty ddy+1
        lda ang_hi
        cmp #2
        bcc @sp
        txa
        eor #$FF
        clc
        adc #1
        tax
@sp:    stx tmp4
@sides: lda ddx
        sta ptr1
        lda ddx+1
        sta ptr1+1
        ; side distance x
        lda cam_x
        bit tmp3
        bmi @xn
        eor #$FF
@xn:    jsr mul8x16
        lda ptr2
        sta sdx
        lda ptr2+1
        sta sdx+1
        ; side distance y
        lda ddy
        sta ptr1
        lda ddy+1
        sta ptr1+1
        lda cam_y
        bit tmp4
        bmi @yn
        eor #$FF
@yn:    jsr mul8x16
        lda ptr2
        sta sdy
        lda ptr2+1
        sta sdy+1
        ; row pointer = MAPGRID + y*64, Y = x
        lda cam_y+1
        lsr a
        lsr a
        clc
        adc #>MAPGRID
        sta rowp+1
        lda cam_y+1
        and #3
        lsr a
        ror a
        ror a
        sta rowp
        ldy cam_x+1
        bit tmp3
        bmi @xneg
        bit tmp4
        bmi @q_pn
        jmp dda_pp
@q_pn:  jmp dda_pn
@xneg:  bit tmp4
        bmi @q_nn
        jmp dda_np
@q_nn:  jmp dda_nn

dda_pp: DDA_LOOP 1, 1
dda_pn: DDA_LOOP 1, 0
dda_np: DDA_LOOP 0, 1
dda_nn: DDA_LOOP 0, 0

ray_far:
        ldx ray_i
        lda #0
        sta ray_hh,x
        sta ray_hue,x
        lda #$FF
        sta ray_key,x
        sta ray_plane,x
        rts

; A = cell value, X = side (0 x face, 1 y face), Y = map column
ray_hit:
        sty tmp5
        stx tmp2             ; side
        and #$0F
        tay
        lda map_styles,y     ; bit0 hue B, bits 1-3 pattern
        and #$0F
        ldy ray_i
        sta ray_hue,y
        txa
        clc
        adc #2
        sta ray_w,y
        ; key = cell address lo ^ (side<<7 | rowp_hi>>1)
        txa
        lsr a
        lda rowp+1
        ror a
        sta tmp6
        lda rowp
        ora tmp5
        eor tmp6
        sta ray_key,y
        ; plane = map column (x faces) or row|$80 (y faces)
        cpx #0
        bne @py
        lda tmp5
        jmp @ps
@py:    lda rowp+1
        asl a
        asl a
        sta tmp6
        lda rowp
        rol a
        rol a
        rol a
        and #3
        ora tmp6
        ora #$80
@ps:    sta ray_plane,y
        ; distance to the wall = side distance before the last step
        cpx #0
        bne @dy
        lda sdx
        sec
        sbc ddx
        sta ptr1
        lda sdx+1
        sbc ddx+1
        sta ptr1+1
        jmp @perp
@dy:    lda sdy
        sec
        sbc ddy
        sta ptr1
        lda sdy+1
        sbc ddy+1
        sta ptr1+1
@perp:
        lda cam_zoom
        bne @pzz
        lda seccor_ram,y     ; fisheye term x map wall scale
        jmp @pzm
@pzz:   cmp #1               ; zoomed fans: their own cos(offset) x wall scale
        bne @pz8
        lda seccor1,y
        jmp @pzk
@pz8:   lda seccor2,y
@pzk:   ldy map_scale_k
        jsr mul8
        lda m_hi
@pzm:   jsr mul8x16
        ldy cam_zoom         ; zoom magnifies: perp / 2^zoom
        beq @pd
@zs:    lsr ptr2+1
        ror ptr2
        dey
        bne @zs
@pd:
        lda ptr2+1           ; perp >> 3 as a 9-bit index
        cmp #16
        bcs @tiny
        asl a
        asl a
        asl a
        asl a
        asl a
        sta tmp0
        lda ptr2
        lsr a
        lsr a
        lsr a
        ora tmp0
        tax
        lda ptr2+1
        cmp #8
        bcs @hi
        lda hh_lo_tab,x
        jmp @hset
@hi:    lda hh_hi_tab,x
        jmp @hset
@tiny:  lda #1
@hset:  cmp v_half
        bcc @hok
        lda v_half
@hok:   ldy ray_i
        sta ray_hh,y
        ; texture coordinate across the face (fraction of the other axis at the
        ; hit) -- only where the wall patterns are drawn (hh 6..21)
        cmp #6
        bcc @nou
        cmp #22
        bcs @nou
        lda tmp2
        bne @uy
        lda tmp4             ; x face: u = frac(cam_y + dist * sin)
        jsr dist_mul
        lda tmp4
        bmi @usy
        lda cam_y
        clc
        adc ptr2
        jmp @us
@usy:   lda cam_y
        sec
        sbc ptr2
        jmp @us
@uy:    lda tmp3             ; y face: u = frac(cam_x + dist * cos)
        jsr dist_mul
        lda tmp3
        bmi @usx
        lda cam_x
        clc
        adc ptr2
        jmp @us
@usx:   lda cam_x
        sec
        sbc ptr2
@us:    ldy ray_i
        sta ray_u,y
@nou:   rts

; Black outline column where a ray hits a different wall face than its left
; neighbour (corners and wall ends), only for walls big enough to read.
mark_edges:
        ldx #1
@l:     lda ray_key,x
        cmp ray_key-1,x
        beq @n
        lda ray_hh,x
        cmp #4
        bcc @n
        lda ray_hh-1,x
        cmp ray_hh,x
        bcs @n               ; keep the outline on the nearer wall's edge
        lda #0
        sta ray_w,x
@n:     inx
        cpx #RAYS
        bne @l
        rts

; Per ray: tk (first tile row touching the wall), F (that row's left-aligned
; contribution) and WW (full wall contribution).
finalize_rays:
        ldx #0
@l:     lda v_half
        cmp #20
        bcs @fr              ; split screen: odd rays are copies of their left
        txa                  ; neighbour (cast_rays), so are their results
        lsr a
        bcc @fr
        lda ray_tk-1,x
        sta ray_tk,x
        lda ray_f-1,x
        sta ray_f,x
        lda ray_ww-1,x
        sta ray_ww,x
        jmp @nx
@fr:    lda v_half
        sec
        sbc ray_hh,x         ; T = half - hh (top wall chunk row)
        sta tmp0
        lsr a
        sta ray_tk,x
        lda ray_w,x
        sta tmp1             ; W
        beq @nopat           ; outline column stays black
        lda ray_hh,x
        cmp #6
        bcc @nopat           ; far walls: plain (avoids shimmer)
        cmp #22
        bcs @nopat           ; very near: plain (patterns would be huge)
        sta tmp7
        lda ray_hue,x        ; pattern id * 8 + u / 32
        and #$0E
        asl a
        asl a
        sta tmp2
        lda ray_u,x
        lsr a
        lsr a
        lsr a
        lsr a
        lsr a
        ora tmp2
        tay
        lda wall_pattern,y
        beq @nopat
        cmp #1
        bne @pb
        lda tmp1             ; 1: swap lit/shaded
        eor #1
        sta tmp1
        jmp @nopat
@pb:    lda tmp7             ; 2: black seam at mid range, shade flip up close
        cmp #12
        bcc @seam
        lda tmp1
        eor #1
        sta tmp1
        jmp @nopat
@seam:  lda #0
        sta tmp1
@nopat: lda tmp1
        asl a
        asl a
        asl a
        asl a
        ora tmp1
        sta ray_ww,x         ; W | W<<4
        ; edge colour: black outline unless the wall is tiny
        lda ray_hh,x
        cmp #3
        lda #0
        bcs @e
        lda tmp1
@e:     sta tmp2             ; E
        lda tmp0
        and #1
        bne @odd
        lda tmp1             ; even: (E top, W bottom)
        asl a
        asl a
        asl a
        asl a
        ora tmp2
        jmp @s
@odd:   lda tmp2             ; odd: (sky top, E bottom)
        asl a
        asl a
        asl a
        asl a
        ora #1
@s:     sta ray_f,x
@nx:    inx
        cpx #RAYS
        beq :+
        jmp @l
:
        rts

; ---------------------------------------------------------------------------
compose:
        lda v_half
        lsr a
        sta v_hr
        lda #0
        sta cl               ; tile column 0..27
@col:   ; colptr = stage + (cl+2)*32 + row0, colptr2 = colptr + HR
        lda cl
        clc
        adc #VIEW_COL0
        pha
        lsr a
        lsr a
        lsr a
        clc
        adc v_stage_hi
        sta colptr+1
        sta colptr2+1
        pla
        and #7
        asl a
        asl a
        asl a
        asl a
        asl a
        ora v_row0
        sta colptr
        clc
        adc v_hr
        sta colptr2
        lda cl
        asl a
        tax                  ; left ray
        lda ray_tk,x
        sta tkl
        lda ray_f,x
        sta fl
        lda ray_ww,x
        sta wwl
        lda ray_tk+1,x
        sta tkr
        lda ray_f+1,x
        asl a
        asl a
        sta fr
        lda ray_ww+1,x
        asl a
        asl a
        sta wwr
        ; rows above both walls' tops are sky; the ones that were already sky
        ; in this buffer two frames ago need no rewrite
        lda tkl
        cmp tkr
        bcc @mn
        lda tkr
@mn:    cmp v_hr
        bcc @mc
        lda v_hr
@mc:    sta tmp1             ; m
        lda v_stage_hi
        clc
        adc #3
        sta ptr2+1
        lda v_view
        beq @v0
        lda #28
@v0:    clc
        adc #$C0
        adc cl
        sta ptr2             ; prev_m slot (staging column 30/31 area)
        ldy #0
        lda (ptr2),y
        cmp tmp1
        bcc @pm
        lda tmp1
@pm:    pha
        lda tmp1
        sta (ptr2),y
        pla
.ifdef TERRAIN_GAME
        ldy #0               ; repaint old sky decoration on Classic fallback views
.else
        tay
.endif
        lda tkl
        cmp tkr
        bcc @lless
        beq @equal
        ; ---- right wall starts higher: rows sky | FR | WWR | FL+WWR | WW ----
        ldx tkr
        lda #$55
        jsr fill_to
        lda fr
        ora #$11
        jsr put1
        ldx tkl
        lda wwr
        ora #$11
        jsr fill_to
        lda fl
        ora wwr
        jsr put1
        jmp @rest
@lless: ldx tkl
        lda #$55
        jsr fill_to
        lda fl
        ora #$44
        jsr put1
        ldx tkr
        lda wwl
        ora #$44
        jsr fill_to
        lda wwl
        ora fr
        jsr put1
        jmp @rest
@equal: ldx tkl
        lda #$55
        jsr fill_to
        lda fl
        ora fr
        jsr put1
@rest:  ldx v_hr
        lda wwl
        ora wwr
        jsr fill_to
        inc cl
        lda cl
        cmp #28
        beq @done
        jmp @col
@done:  rts

; Fill rows Y..min(X,HR)-1 of both halves with A (a vertically symmetric code).
fill_to:
        cpx v_hr
        bcc @c
        ldx v_hr
@c:     stx tmp0
        cpy tmp0
        bcs @r
@l:     sta (colptr),y
        sta (colptr2),y
        iny
        cpy tmp0
        bcc @l
@r:     rts

; Write one row (Y < HR): A on top, nibble-swapped A mirrored below.
put1:
        cpy v_hr
        bcs @r
        sta (colptr),y
        tax
        lda nibswap,x
        sta (colptr2),y
        iny
@r:     rts

; Wall hue (palette pair) per 16 px attribute column, from the second ray
; of each 4-ray group.
view_hues:
        lda v_view
        asl a
        asl a
        asl a
        asl a
        tay                  ; view_hue base
        lda #0
        sta view_hue,y
        sta view_hue+15,y
        iny
        ldx #1
@l:     lda ray_hue,x
        and #1
        sta view_hue,y
        iny
        inx
        inx
        inx
        inx
        cpx #RAYS
        bcc @l
        rts

; ---------------------------------------------------------------------------
; Build the 64-byte attribute table for staging buffer v_stage_hi.
; A = mode (1 single, 2 split). Row type per quadrant row: 0 HUD (palette 0),
; 1 view0 sky, 2 view0 ground, 3 view1 sky, 4 view1 ground.
build_attrs:
.ifdef TERRAIN_GAME
        ldx map_id
        cpx #TERRAIN_MAP_ID
        bne :+
        jmp terrain_game_skies    ; preserve native quadrant colours, then add distant sky
:
.endif
        sta attr_mode
        lda #0
        sta attr_chg
        ldx attr_mode
        lda attr_rowtype_lo-1,x
        sta ptr1
        lda attr_rowtype_hi-1,x
        sta ptr1+1
        lda v_stage_hi
        sta ptr0+1
        lda #0
        sta ptr0
        sta nib
        sta nibh
        ; unpack the 8 row-type pairs once
        ldy #7
@u:     lda (ptr1),y
        and #$0F
        sta rt_lo,y
        lda (ptr1),y
        lsr a
        lsr a
        lsr a
        lsr a
        sta rt_hi,y
        dey
        bpl @u
        lda #0
        sta tmp4             ; ax 0..7
@ax:    lda tmp4
        asl a
        tax                  ; quadrant column of the left half
        lda view_hue+1,x
        asl a
        asl a
        asl a
        sta tmp1
        lda view_hue,x
        asl a
        ora tmp1
        sta nib+1            ; view0 sky
        ora #$05
        sta nib+2            ; view0 ground
        lda view_hue+17,x
        asl a
        asl a
        asl a
        sta tmp1
        lda view_hue+16,x
        asl a
        ora tmp1
        sta nib+3
        ora #$05
        sta nib+4
        ldx #4
@sh:    lda nib,x
        asl a
        asl a
        asl a
        asl a
        sta nibh,x
        dex
        bne @sh
        ldy tmp4
        .repeat 8, AY
        ldx rt_lo+AY
        lda nib,x
        ldx rt_hi+AY
        ora nibh,x
        cmp (ptr0),y
        beq :+
        sta (ptr0),y
        inc attr_chg
:
        .if AY < 7
        tya
        clc
        adc #8
        tay
        .endif
        .endrepeat
        inc tmp4
        lda tmp4
        cmp #8
        beq @d
        jmp @ax
@d:     lda attr_chg       ; tell the uploader whether this buffer's attributes changed
        beq @nc
        lda v_stage_hi
        and #4
        lsr a
        lsr a
        tax
        lda #1
        sta attr_dirty,x
@nc:
.ifdef TERRAIN_GAME
        jmp terrain_game_skies
.else
        rts
.endif

; Column patterns per wall style (map pipeline ids): 8 slots across the face.
; 0 keep, 1 swap lit/shaded, 2 black seam
wall_pattern:
        .byte 0,0,0,0,0,0,0,0      ; plain
        .byte 2,0,0,0,0,0,0,0      ; panel: seam at the cell edge
        .byte 0,0,1,1,0,0,1,1      ; strips
        .byte 0,1,0,0,1,0,1,0      ; rock
        .byte 2,0,0,0,2,0,0,0      ; block: two blocks per cell
        .byte 1,0,1,0,1,0,1,0      ; grate
        .byte 0,0,0,2,2,0,0,0      ; tech: centre seam
        .byte 0,1,1,0,0,0,1,0      ; organic


.segment "WBSS"
nib:   .res 5

.segment "WBSS2"
ray_u: .res RAYS       ; texture coordinate across the hit face (0-255)
cam10: .res 2          ; camera facing, 1024ths of a turn

.segment "WBSS"
nibh:  .res 5
rt_lo: .res 8
rt_hi: .res 8

.segment "BANK00"
.ifdef TERRAIN_GAME
.include "sky.inc"
.endif
; quadrant rows 2ay (low nibble) / 2ay+1 (high nibble)
; single: qr0-1 HUD, qr2-6 sky, qr7-11 ground, qr12-14 HUD band
attr_rows_single: .byte $00, $11, $11, $21, $22, $22, $00, $00
; split: qr0 HUD, qr1-3 v0 sky, qr4-6 v0 ground, qr7 HUD, qr8-10 v1 sky, qr11-13 v1 ground, qr14 HUD
attr_rows_split:  .byte $10, $11, $22, $02, $33, $43, $44, $00
attr_rowtype_lo: .byte <attr_rows_single, <attr_rows_split
attr_rowtype_hi: .byte >attr_rows_single, >attr_rows_split
