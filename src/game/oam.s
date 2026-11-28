; Per-view sprite building (fixed bank; maps the sprite data bank at $A000).
; Draws, front to back: first-person weapon, reticle, damage impacts, then
; world entities (Spartans, projectiles, explosions, pickups) nearest first.
; Impacts share the actors' wall-culled projection, but precede foreground FX:
; an area victim's hit must not lose all eight scanline slots to its blast.
.include "../core/defs.inc"
.include "../core/engine.inc"
.include "game.inc"
.include "sprites.inc"
.include "items.inc"
.include "weapon_stats.inc"
.include "radial.inc"
.include "zapper.inc"

.import rotate_rel, hh_of_depth, mul8, mul8x16, gsin8, gcos8, actor_rel
.importzp r_dx, r_dy, r_ang, r_depth, r_lat
.import ray_hh
.import actor_frame_table, actor_heights
.import projectile_table, explosion_table, reticle_table, reticle_red_table, pickup_table, muzzle_flash_world
.import ret_red, body_gun, body_gun_table
.import map_spartan_tab, map_pxk_tab, cfg_tracker
.import rad_on, rad_dir, aw_on
.import flag_st, flag_x, flag_y, flag_car, ball_st, ball_px, ball_py, ball_car
.importzp map_id, mode, cam_x, cam_y, cam_ang
.export oam_begin, oam_view, oam_end, oam_next_view, fp_pg, fp_r3, fp_r3y
.exportzp ov_cam, ov_top, ov_hor, ov_bot, ov_zoom, oam_ptr, oam_i, ax, ay, mpal, pk_lim
.export oam_lim, flk_b, flk_rot

.segment "BSS2"
bg_drawn: .res 1       ; bit per drop slot: a corpse drew that gun this view
oam_lim:  .res 1       ; emit stops here (flicker group B lives above it)
flk_b:    .res 1       ; flicker group B entries in this page
flk_rot:  .res 4       ; per OAM page ($02/$03/$05 & 3): OAMADDR on odd frames

SPRITE_BANK = 2

.segment "ZEROPAGE"
oam_ptr:  .res 2       ; OAM page being filled
oam_i:    .res 1
ov_cam:   .res 1       ; camera actor
ov_top:   .res 1       ; view top / horizon / bottom (screen y)
ov_hor:   .res 1
ov_bot:   .res 1
ax:       .res 2       ; anchor x (signed 16)
ay:       .res 2       ; anchor y (signed 16)
mpal:     .res 1       ; palette override ($FF none)
ent_n:    .res 1
e_hh:     .res 1
ov_zoom:  .res 1       ; camera zoom shift
ci:       .res 1
pj_max:   .res 1       ; projection distance cap (cells)
di:       .res 1
pk_lim:   .res 1       ; pickups/objectives must end above this line (R3 switch)

.segment "WBSS"
ENT_MAX = 24           ; matches add_ent's existing limit; reclaim two unused rows
ent_d:   .res ENT_MAX  ; depth key (bigger = farther)
ent_k:   .res ENT_MAX  ; kind: 0 actor, 1 projectile, 2 item, 3 objective, 4 corpse
ent_i:   .res ENT_MAX
ent_x:   .res ENT_MAX  ; screen x (low byte, 16..239)
ent_h:   .res ENT_MAX  ; hh at that depth
ent_o:   .res ENT_MAX  ; draw order

; Pickups: per camera a short list of drawable nearby items ($FF = none),
; topped up from a quarter of the item table per frame. Only visible, large
; enough candidates may occupy a slot; off-screen items cannot starve it.
NEAR_N   = 3           ; retained items per view
NEAR_R   = 5           ; list radius (cells, Chebyshev)
ITEM_MIN_HI = 2        ; drawn once a Spartan there would be >= 16 px tall (hh*frac >= $200)
ITEM_SPR_MAX = 7       ; pickup sprites per view (8-per-line budget with reticle/actors)
.segment "WBSS2"
it_near: .res NEAR_N*2
near_ph: .res 1        ; quarter of the item table scanned this frame
it_bud:  .res 1        ; pickup sprites left in this view
fp_pg:   .res 1        ; CHR page of the view's first-person frame (R2; single: +1 = R3 low)
fp_r3:   .res 1        ; dy of its highest R3 sprite ($7F: none)
fp_r3y:  .res 1        ; screen line where that starts ($FF: none)

.segment "BANK02"

; A = OAM page high byte. Starts a new sprite list.
oam_begin:
        sta oam_ptr+1
        lda #0
        sta oam_ptr
        sta oam_i
        sta flk_b
        sta zap_n
        sta zap_ready
        lda #$FC             ; entry 63 stays hidden (the flicker rotation's pad)
        sta oam_lim
        rts

; Hide all unused sprites (y = $FF, odd tile so MMC3 A12 still clocks).
oam_end:
        ldy oam_i
@l:     cpy oam_lim          ; up to the flicker tail (group B)
        bcs @t
        lda #$FF
        sta (oam_ptr),y
        iny
        sta (oam_ptr),y
        iny
        iny
        iny
        bne @l
@t:     ldy #$FC             ; entry 63 hidden
        lda #$FF
        sta (oam_ptr),y
        iny
        sta (oam_ptr),y
        ; flicker: rotate this page's OAM copy by (B + 1) entries on odd frames
        ; so the tail group B comes first (system.s irq_blank)
        lda oam_ptr+1
        and #3
        tax
        lda flk_b
        beq @z
        clc
        adc #1
        asl a
        asl a
@z:     sta flk_rot,x
        rts

; ---------------------------------------------------------------------------
; Body Y = tmp6 with its dropped gun still beside it (body_gun, a live drop
; slot): C clear, ptr1 = the body + gun composite for that weapon. The gun
; rows above the body come from the pickup page (R3), so the composite needs
; them to end above the R3 switch line (pk_lim), like any pickup.
body_gun_ptr:
        ldy tmp6
        lda body_gun,y
; A = raw drop slot. The per-view mask is indexed by drop, so an old corpse
; and a newer death belonging to the same actor do not suppress each other's gun.
body_drop_ptr:
        cmp #ITEM_DROP0
        bcc @bad
        cmp #MAX_ITEMS
        bcc :+
@bad:   sec
        rts
:       pha
        lda ay+1
        bne @no
        lda ay               ; only where the drop beside the body can't fit
        sec                  ; (the sprites already on the body's line, i.e.
        sbc #5               ; the first-person gun, plus the body's 4 and the
        sta tmp0             ; drop's 3 would pass 8); elsewhere they draw
        ldy #0               ; apart, the gun on the floor beside the body,
        sty tmp1             ; not a row above it, which floats at a distance
@cnt:   cpy oam_i
        bcs @cd
        lda tmp0             ; OAM y covers lines y+1..y+16
        sec
        sbc (oam_ptr),y
        cmp #16
        bcs :+
        inc tmp1
:       iny
        iny
        iny
        iny
        bne @cnt
@cd:    lda tmp1
        cmp #2
        bcc @no
        lda ay
        sec
        sbc #16              ; the gun rows end where the body's begin
        bcc :+
        cmp pk_lim
        beq :+
        bcs @no
:       pla
        pha
        tax
        lda it_tmr,x
        bne @no
        lda it_id,x
        cmp #10
        bcs @no
        asl a
        tax
        lda body_gun_table,x
        sta ptr1
        lda body_gun_table+1,x
        sta ptr1+1
        beq @no              ; (no composite art for it: draw them apart)
        pla                  ; this body draws this drop, not all of its owner's drops
        sec
        sbc #ITEM_DROP0
        tax
        lda bit_of,x
        ora bg_drawn
        sta bg_drawn
        clc
        rts
@no:    pla
        sec
        rts

; Emit metasprite at (ptr1) anchored at (ax, ay); clips to the view.
        .include "emit.inc"
; ---------------------------------------------------------------------------
; Build sprites for one view: camera actor ov_cam, view rows ov_top..ov_bot.
oam_view:
        BANK_A000 #SPRITE_BANK
        lda #0
        sta bg_drawn         ; bodies that drew their gun (body_gun_ptr), this view
        ldx ov_cam
        lda a_flags,x
        bmi @alive
        jmp @world
@alive: ; (the first-person gun is drawn first by fp_draw, in the frame banks)
        cpx #2
        bcs @ret
        lda rad_on,x
        beq @ret
        jsr draw_radial      ; the ring replaces the reticle
        lda ov_top           ; ... and borrows the pickup page (R3): no pickups
        sta pk_lim
        jmp @world
@ret:   lda #$FF
        sta mpal
        ; ---- reticle at the view centre ----
        ldx ov_cam
        lda a_w0,x
        asl a
        tay
        lda ret_red,x        ; CE: red over an enemy in auto-aim range
        bne @rr
        lda reticle_table,y
        sta ptr1
        lda reticle_table+1,y
        sta ptr1+1
        bne @rs
@rr:    lda reticle_red_table,y
        sta ptr1
        lda reticle_red_table+1,y
        sta ptr1+1
@rs:
        lda #128
        sta ax
        lda ov_hor
        sta ay
        lda zap_active
        beq :+
        lda zap_cursor_t
        beq :+
        lda zap_cursor_x
        sta ax
        lda zap_cursor_y
        sta ay
:       ; The offset confirms a detected target; it is not a guessed gun ray.
        jsr emit
@world:
.ifdef BASE_LOD_GAME
        jsr base_team_markers
.endif
        jsr collect
        jsr sort_ents
        ; Only impacts get this priority, never bodies or the whole explosion.
        ; collect already rejected actors behind walls; sorted order still
        ; decides between simultaneous impacts. Weapon/reticle stay protected.
        ldx #0
@hit:   cpx ent_n
        bcs @world_draw
        stx di
        lda ent_o,x
        tax
        lda ent_k,x
        bne @hit_next
        ldy ent_i,x
        lda a_hurt,y
        beq @hit_next
        jsr draw_impact
@hit_next:
        ldx di
        inx
        bne @hit
@world_draw:
        ldx #0
@e:     cpx ent_n
        bcs @trk
        stx di
        lda ent_o,x
        tax
        jsr draw_ent
        ldx di
        inx
        bne @e
@trk:   lda #1
        sta zap_ready
        jmp tracker_dots

.ifdef BASE_LOD_GAME
        .include "base_team_markers.inc"
.endif

; ---------------------------------------------------------------------------
; Radial quick menu (hold SELECT) for camera ov_cam, after the HaloSNES v25
; design: Halo-blue octagonal plates on an 8:7 ellipse around the view centre
; (only the actions possible right now), the pointed one inverted (SP1) and
; pushed out, a pointer dot from the hub toward it, its label under the ring.
; Plates come from RADIAL_PLATES_PAGE in R3, labels from RADIAL_LABELS_PAGE in R2.
draw_radial:
.ifdef LIVE_OVERVIEW
        jsr radial_map_hint
.endif
        ldy #0               ; single / split geometry
        lda ov_bot
        sec
        sbc ov_top
        cmp #100
        bcs :+
        ldy #8
:       sty tmp6             ; offset into the radius tables
        lda #0
        sta tmp5             ; wedge
@w:     ldx tmp5
        lda rad_plate,x
        cmp #$FF
        bne :+
        jmp @nx
:       jsr rad_avail        ; C clear = available
        bcc :+
        jmp @nx
:       lda tmp5             ; position: centre + offset (pointed: 1/8 farther out)
        clc
        adc tmp6
        tax
        lda rad_ox,x
        sta tmp0
        lda rad_oy,x
        sta tmp1
        ldx ov_cam
        lda rad_dir,x
        sec
        sbc #1
        cmp tmp5
        bne @np
        lda tmp0
        jsr rad_eighth
        clc
        adc tmp0
        sta tmp0
        lda tmp1
        jsr rad_eighth
        clc
        adc tmp1
        sta tmp1
        lda #1
        bne @pal
@np:    lda #0
@pal:   sta tmp7             ; palette: 0 normal, 1 pointed
        lda tmp0
        clc
        adc #128-8
        sta tmp2             ; x
        lda tmp1
        clc
        adc ov_hor
        sec
        sbc #8
        sta tmp3             ; y
        ldx tmp5
        lda rad_plate,x
        jsr rad_cell         ; left half
        lda tmp2
        clc
        adc #8
        sta tmp2
        ldx tmp5
        lda rad_plate,x
        clc
        adc #1
        jsr rad_cell         ; right half
@nx:    inc tmp5
        lda tmp5
        cmp #8
        beq :+
        jmp @w
:       ldx ov_cam           ; pointer dot: ~45% of the way to the pointed wedge
        lda rad_dir,x        ; (nothing for a wedge that isn't shown)
        beq @r
        cmp #9
        bcs @r
        sec
        sbc #1
        tax
        jsr rad_avail
        bcs @r
        ldx ov_cam
        lda rad_dir,x
        sec
        sbc #1
        clc
        adc tmp6
        tax
        lda rad_ox,x
        jsr rad_045
        clc
        adc #128-2
        sta tmp2
        lda rad_oy,x
        jsr rad_045
        clc
        adc ov_hor
        sec
        sbc #2
        sta tmp3
        lda #0
        sta tmp7
        lda #RADIAL_DOT
        jsr rad_cell
@lab:   lda tmp6             ; label of the pointed wedge under the ring (single view)
        bne @r
        ldx ov_cam
        lda rad_dir,x
        beq @r
        tax
        dex
        lda rad_labn,x
        beq @r
        sta tmp4             ; cells
        lda rad_labw,x
        lsr a
        eor #$FF
        sec
        adc #128
        sta tmp2
        lda ov_hor
        clc
        adc #44+10
        sta tmp3
        lda rad_lab,x
        sta tmp5
        lda #0
        sta tmp7
@lc:    lda tmp5
        ora #$80             ; label page (R2)
        jsr rad_cell
        lda tmp2
        clc
        adc #8
        sta tmp2
        inc tmp5
        dec tmp4
        bne @lc
@r:     rts

; A = cell (bit 7: label page in R2, else plate page in R3) at (tmp2, tmp3), palette tmp7
.ifdef LIVE_OVERVIEW
radial_map_hint:
        lda #128-RADIAL_MAP_WIDTH/2
        sta tmp2
        lda ov_hor
        sec
        sbc #8
        sta tmp3
        lda #0
        sta tmp7
        lda #RADIAL_MAP_LABEL
        sta tmp5
        lda #RADIAL_MAP_CELLS
        sta tmp4
@cell:
        lda tmp5
        ora #$80
        jsr rad_cell
        inc tmp5
        lda tmp2
        clc
        adc #8
        sta tmp2
        dec tmp4
        bne @cell
        rts
.endif
rad_cell:
        ldy oam_i
        cpy #$FC
        bcs @cr
        pha
        lda tmp3
        sec
        sbc #1
        sta (oam_ptr),y
        iny
        pla
        bmi @r2
        clc
        adc #32              ; R3 = 8x16 tile pairs 32-63
@r2:    and #$3F
        asl a
        ora #1
        sta (oam_ptr),y
        iny
        lda tmp7
        sta (oam_ptr),y
        iny
        lda tmp2
        sta (oam_ptr),y
        iny
        sty oam_i
@cr:    rts

rad_eighth:                  ; signed A / 8
        cmp #$80
        ror a
        cmp #$80
        ror a
        cmp #$80
        ror a
        rts

rad_045:                     ; signed A * ~0.44 (A/2 - A/16)
        sta tmp0
        cmp #$80
        ror a
        sta tmp1
        lda tmp0
        jsr rad_eighth
        cmp #$80
        ror a
        eor #$FF
        sec
        adc tmp1
        rts

; Wedge X available for camera ov_cam right now? C clear = yes.
rad_avail:
        ldy ov_cam
        txa
        asl a
        tax
        lda @jt+1,x
        pha
        lda @jt,x
        pha
        rts
@jt:    .word @zoom-1, @frag-1, @prev-1, @plas-1, @pick-1, @rel-1, @prev-1, @yes-1
@zoom:  ldx a_w0,y
        lda rad_zoomok,x
        beq @no
@yes:   clc
        rts
@no:    sec
        rts
@frag:  lda a_frag,y
        beq @no
        clc
        rts
@plas:  lda a_plas,y
        beq @no
        clc
        rts
@rel:   ldx a_w0,y
        lda rad_energy,x
        bne @no
        clc
        rts
@pick:  lda aw_on
        bne @no
        lda pickup_hint,y
        cmp #$FF
        beq @no
        clc
        rts
@prev:  lda aw_on
        bne @yes
        lda a_w1,y
        cmp #W_NONE
        beq @no
        clc
        rts

rad_plate:  .byte RADIAL_PLATE
rad_lab:    .byte RADIAL_LAB
rad_labn:   .byte RADIAL_LABN
rad_labw:   .byte RADIAL_LABW
rad_zoomok: .byte WS_ZOOM
rad_energy: .byte WS_ENERGY
; plate centre offsets per wedge (N NE E SE S SW W NW): single (x 39, y 44),
; split (x 23, y 26) -- x is 7/8 of y so the ring is round on 8:7 NES pixels
rad_ox: .byte 0, 27, 39, 27, 0, <-27, <-39, <-27
        .byte 0, 16, 23, 16, 0, <-16, <-23, <-16
rad_oy: .byte <-44, <-31, 0, 31, 44, 31, 0, <-31
        .byte <-26, <-18, 0, 18, 26, 18, 0, <-18

; Motion tracker blips: enemies (red) and allies (gold) that move or shoot,
; within 15 cells, rotated so forward is up.
tracker_dots:
        lda cfg_tracker      ; "PLAYERS ON RADAR"
        bne @radar
        rts
@radar: ldx ov_cam
        lda a_flags,x
        bmi @on
        rts
@on:    lda #0
        sta ci
@l:     ldy ci
        cpy ov_cam
        bne :+
        jmp @n
:
        lda a_flags,y
        bmi :+
        jmp @n
:
        and #AF_MOVING
        bne @show
        lda a_flash,y
        bne :+
        jmp @n
:
@show:  ldx ov_cam
        jsr actor_rel
        bcc :+
        jmp @n
:
        ldx ov_cam
        lda a_ang,x
        sta r_ang
        jsr rotate_rel
        ; Single view: CE full-circle tracker in the band under the view (centre
        ; x 32, y ov_bot+16, forward up, players behind below the centre).
        ; Split: the one-row band's flattened dome (behind = base line).
        ; dx = lat/16, dy = depth/16 (split /32).
        lda r_lat
        ldx r_lat+1
        jsr shr4
        jsr clamp13
        sta tmp0             ; x 7/8 of y: NES pixels are 8:7 (round tracker)
        cmp #$80
        ror a
        cmp #$80
        ror a
        cmp #$80
        ror a
        eor #$FF
        sec
        adc tmp0
        sta tmp0
        lda r_depth
        ldx r_depth+1
        jsr shr4
        jsr clamp13
        sta tmp1
        lda ov_bot
        sec
        sbc ov_top
        cmp #100
        bcs @big
        lda tmp1
        bpl @fw
        lda #0
@fw:    lsr a                ; split band: half height
        sta tmp1
        lda ov_bot
        clc
        adc #7
        jmp @pos
@big:   lda ov_bot
        clc
        adc #16
@pos:   sec
        sbc tmp1
        sec
        sbc #2
        sta tmp3             ; y
        lda #32
        sta tmp2
        lda tmp2
        clc
        adc tmp0
        sec
        sbc #1
        sta tmp2             ; x
        ; colour: allies gold, enemies red
        ldx ov_cam
        ldy ci
        lda gm_teams
        beq @enemy
        lda a_team,x
        cmp a_team,y
        bne @enemy
        lda #$FF
        ldx #3
        jmp @put
@enemy: lda #$FD
        ldx #2
@put:   sta tmp4
        stx tmp5
        ldy oam_i
        cpy oam_lim          ; keep radar out of the next view / weapon flicker tail
        bcs @n
        lda tmp3
        sta (oam_ptr),y
        iny
        lda tmp4
        sta (oam_ptr),y
        iny
        lda tmp5
        sta (oam_ptr),y
        iny
        lda tmp2
        sta (oam_ptr),y
        iny
        sty oam_i
@n:     inc ci
        lda ci
        cmp #MAX_ACT
        beq :+
        jmp @l
:
        rts

; A signed -> clamped to -13..13 (stay inside the tracker ring)
clamp13:
        cmp #$80
        bcs @n
        cmp #14
        bcc @r
        lda #13
@r:     rts
@n:     cmp #$F3
        bcs @r
        lda #$F3
        rts

; X:A = signed 16 -> A = value/16 clamped to -15..15
shr4:   stx tmp6
        cpx #0
        bmi @neg
        bne @pmax
        lsr a
        lsr a
        lsr a
        lsr a
        cmp #16
        bcc @r
@pmax:  lda #15
@r:     rts
@neg:   cpx #$FF
        bne @nmax
        eor #$FF
        clc
        adc #1
        lsr a
        lsr a
        lsr a
        lsr a
        cmp #16
        bcc @nn
        lda #15
@nn:    eor #$FF
        clc
        adc #1
        rts
@nmax:  lda #$F1
        rts

; A signed -> A*3/4
x34:    sta tmp6
        cmp #$80
        ror a
        cmp #$80
        ror a
        sta tmp7
        lda tmp6
        sec
        sbc tmp7
        rts

; ---------------------------------------------------------------------------
; Project world point (tmp0/tmp1 = x 8.8, tmp2/tmp3 = y 8.8) into the current
; view. C set = not visible. Out: e_hh, ent screen x in ax, depth in r_depth.
project:
        ldx ov_cam
        ; cheap rejects: more than 10 cells away, or clearly behind the camera
        lda tmp1
        sec
        sbc cam_x+1
        sta tmp4
        bcs @ax
        eor #$FF
        adc #1
@ax:    cmp pj_max
        bcc @nx
        jmp @no
@nx:    lda tmp3
        sec
        sbc cam_y+1
        sta tmp5
        bcs @ay
        eor #$FF
        adc #1
@ay:    cmp pj_max
        bcc @ny
        jmp @no
@ny:    ldy cam_ang
        lda gcos8,y
        eor tmp4             ; sign(dx) vs sign(cos)
        bpl @front
        lda gsin8,y
        eor tmp5
        bpl @front
        lda tmp4             ; both terms negative (dx, dy nonzero): behind
        beq @front
        lda tmp5
        beq @front
        jmp @no
@front: lda tmp0
        sec
        sbc cam_x
        sta tmp0
        lda tmp1
        sbc cam_x+1
        jsr to16
        bcc :+
        jmp @no
:
        sta r_dx
        lda tmp6
        sta r_dx+1
        lda tmp2
        sec
        sbc cam_y
        sta tmp0
        lda tmp3
        sbc cam_y+1
        jsr to16
        bcc :+
        jmp @no
:
        sta r_dy
        lda tmp6
        sta r_dy+1
        ldx ov_cam
        lda cam_ang
        sta r_ang
        jsr rotate_rel
        lda r_depth+1
        beq :+
        jmp @no
:
        lda r_depth
        cmp #4
        bcs :+
        jmp @no
:
        ; scale depth by the map's wall factor, then hh
        ldy map_scale_k
        jsr mul8
        lda m_hi
        bne @d
        lda #1
@d:     jsr hh_of_depth
        ldy ov_zoom          ; scope magnifies
        beq @hz
@hs:    asl a
        bcs @hmax
        dey
        bne @hs
        jmp @hz
@hmax:  lda #255
@hz:    sta e_hh
        ; screen x = 128 + lat * hh * wallf / 512
        lda r_lat+1
        sta tmp5             ; sign
        lda r_lat
        ldx tmp5
        bpl @lp
        eor #$FF
        clc
        adc #1
@lp:    ldy e_hh
        jsr mul8
        lda m_lo
        sta ptr1
        lda m_hi
        sta ptr1+1
        ldx map_id           ; CE 70 deg FOV: same focal length as the walls
        lda map_pxk_tab,x
        jsr mul8x16          ; ptr2 = px offset
        ldy ov_zoom
        beq @xz
@xs:    asl ptr2
        rol ptr2+1
        dey
        bne @xs
@xz:    lda ptr2+1
        bne @no
        lda ptr2
        cmp #116
        bcs @no
        bit tmp5
        bpl @pos
        eor #$FF
        sec
        adc #128
        jmp @sx
@pos:   clc
        adc #128
@sx:    sta ax
        lda #0
        sta ax+1
        ; occlusion: wall nearer than the entity at this column
        lda ax
        sec
        sbc #VIEW_COL0*8
        lsr a
        lsr a
        tax
        cpx #RAYS
        bcs @no
        lda ray_hh,x
        cmp e_hh
        beq @vis
        bcs @no
@vis:   clc
        rts
@no:    sec
        rts

; A:tmp0 = signed 8.8 delta -> A = /16 low byte, tmp6 = sign; C = > 15 cells
to16:   sta tmp1
        bmi @neg
        cmp #15
        bcs @oor
        lda #0
        sta tmp6
        beq @sh
@neg:   cmp #$F1
        bcc @oor
        lda #$FF
        sta tmp6
@sh:    lda tmp1
        asl a
        asl a
        asl a
        asl a
        sta tmp1
        lda tmp0
        lsr a
        lsr a
        lsr a
        lsr a
        ora tmp1
        clc
        rts
@oor:   sec
        rts

; Gather visible entities into ent_* (depth key = 255 - hh).
collect:
        lda #0
        sta ent_n
        lda #13
        sta pj_max
        ; Live actors only. Recent-death records own all corpse drawing so an
        ; eliminated participant cannot reappear when its corpse timer expires.
        ldx #0
@a:     stx ci
        lda a_flags,x
        and #AF_INGAME|AF_ALIVE
        cmp #AF_INGAME|AF_ALIVE
        bne @an
        cpx ov_cam
        beq @an
        lda a_xl,x
        sta tmp0
        lda a_xh,x
        sta tmp1
        lda a_yl,x
        sta tmp2
        lda a_yh,x
        sta tmp3
        jsr project
        bcs @an
        lda #0
        jsr add_ent
@an:    ldx ci
        inx
        cpx #MAX_ACT
        bne @a
        ; projectiles / explosions
        ldx #0
@p:     stx ci
        lda p_type,x
        cmp #$FF
        beq @pn
        lda p_xl,x
        sta tmp0
        lda p_xh,x
        sta tmp1
        lda p_yl,x
        sta tmp2
        lda p_yh,x
        sta tmp3
        jsr project
        bcs @pn
        lda #1
        jsr add_ent
@pn:    ldx ci
        inx
        cpx #MAX_PROJ
        bne @p
        ; ---- pickups (map spawns + dropped weapons) ----
        lda #ITEM_SPR_MAX
        sta it_bud
        ldx ov_cam
        bne @c1
        inc near_ph
@c1:    lda near_base,x
        sta di               ; this camera's list
        lda #NEAR_R+1
        sta pj_max
        ; top the list up from a quarter of the item table
        lda near_ph
        and #3
        tax
        lda near_q+1,x
        sta tmp6
        lda near_q,x
        tax
@sc:    lda it_tmr,x
        bne @sn
        lda it_id,x
        bmi @sn
        jsr near_box
        bcs @sn
        stx tmp7
        ldy di
        lda #$FF
        sta tmp4             ; free list slot
        lda #NEAR_N
        sta tmp5
@ck:    lda it_near,y
        cmp tmp7
        beq @sn              ; listed already
        cmp #$FF
        bne @ck2
        sty tmp4
@ck2:   iny
        dec tmp5
        bne @ck
        ldy tmp4
        bmi @sn              ; list full
        sty ci
        tya
        pha
        lda tmp6             ; project_item uses the scan's scratch bytes
        pha
        jsr project_item
        pla
        sta tmp6
        pla
        tay
        bcs @sn              ; don't cache off-screen, hidden or tiny items
        txa
        sta it_near,y
@sn:    inx
        cpx tmp6
        bcc @sc
        ; Project retained items; release slots as they cease to be drawable.
        lda di
        sta ci               ; list slot
@ql:    ldy ci
        ldx it_near,y
        bpl :+
        jmp @qn
:
        lda it_tmr,x
        bne @qe
        lda it_id,x
        bmi @qe
        jsr near_box
        bcs @qe
        jsr project_item
        bcs @qe
        lda ci
        pha
        tay
        lda it_near,y
        sta ci               ; ent_i = item slot
        lda #2
        jsr add_ent
        pla
        sta ci
        jmp @qn
@qe:    ldy ci
        lda #$FF
        sta it_near,y
@qn:    inc ci
        lda di
        clc
        adc #NEAR_N
        cmp ci
        beq @done
        jmp @ql
@done:  ; game objects: CTF flags, oddball (kind 3, index = 0/1 flag, 2 ball)
        lda #13
        sta pj_max
        lda gm_type
        cmp #GT_CTF
        bne @nf
        ldx #1
@fl:    stx ci
        lda flag_st,x
        cmp #1
        bne @fs
        lda flag_car,x
        cmp ov_cam
        beq @fn              ; you're carrying it
@fs:    lda #$80
        sta tmp0
        sta tmp2
        lda flag_x,x
        sta tmp1
        lda flag_y,x
        sta tmp3
        jsr project
        bcs @fn
        lda #3
        jsr add_ent
@fn:    ldx ci
        dex
        bpl @fl
        jmp collect_corpses
@nf:    cmp #GT_ODDBALL
        bne @r
        lda ball_px
        cmp #$FF
        beq @r
        lda ball_st
        beq @bs
        lda ball_car
        cmp ov_cam
        beq @r
@bs:    lda #$80
        sta tmp0
        sta tmp2
        lda ball_px
        sta tmp1
        lda ball_py
        sta tmp3
        jsr project
        bcs @r
        lda #2
        sta ci
        lda #3
        jsr add_ent
@r:     jmp collect_corpses

; Recent deaths are independent of live actor positions and weapon pickup.
; Older records get any remaining entity slots after gameplay entities/objectives.
collect_corpses:
        lda #0
        sta ci
@loop:  ldx ci
        lda corpse_age,x
        beq @next
        lda corpse_owner,x
        and #$18
        asl a
        asl a
        asl a
        ora #$20
        sta tmp0
        lda corpse_owner,x
        and #$60
        asl a
        ora #$20
        sta tmp2
        lda it_x+ITEM_DROP0,x
        sta tmp1
        lda it_y+ITEM_DROP0,x
        sta tmp3
        jsr project
        bcs @next
        lda #4
        jsr add_ent
@next:  inc ci
        lda ci
        cmp #ITEM_DROPS
        bcc @loop
        rts

; X = item slot, ci = its proposed/retained list slot, di = camera list base.
; Keep X; C clear only if the same point used for drawing is visible and large
; enough. Insertion and retention share this check, including stacked drops.
project_item:
        txa
        pha
        stx tmp7
        lda #0
        sta tmp6             ; stack position
        cpx #ITEM_DROP0      ; a dropped weapon sits beside its owner's body
        bcc :+
        inc tmp6
:       ldy di
@st:    cpy ci
        bcs @sd
        lda it_near,y
        bmi @sx
        tax
        lda it_x,x
        sta tmp5
        lda it_y,x
        ldx tmp7
        cmp it_y,x
        bne @sx
        lda tmp5
        cmp it_x,x
        bne @sx
        inc tmp6
@sx:    iny
        bne @st
@sd:    ldx tmp7
        ldy tmp6
        lda stk_dx,y
        sta tmp0
        lda stk_dy,y
        sta tmp2
        lda it_x,x
        sta tmp1
        lda it_y,x
        sta tmp3
        jsr project
        bcs @no
        ldx map_id           ; fixed-size sprites: hidden until near enough
        lda map_spartan_tab,x
        ldy e_hh
        jsr mul8
        lda m_hi
        cmp #ITEM_MIN_HI
        bcc @no
        pla
        tax
        clc
        rts
@no:    pla
        tax
        sec
        rts

near_base: .byte 0, NEAR_N
bit_of:    .byte $01, $02, $04, $08, $10, $20, $40, $80
stk_dx:    .byte $80, $54, $AC, $AC    ; sub-cell position by stack position
stk_dy:    .byte $80, $AC, $54, $AC
near_q:    .byte 0, MAX_ITEMS/4, MAX_ITEMS/2, MAX_ITEMS*3/4, MAX_ITEMS

; C clear when item X lies within NEAR_R cells of the camera and in front of
; it: dx*sgn(cos) + dy*sgn(sin) > 0 with cos/sin quantised to -1/0/1 (|v| >=
; 49/127, i.e. 8 directions; off by <= 22.5 deg, the view is +-35 deg).
; Keeps X; uses tmp4, tmp5, tmp7.
near_box:
        ldy ov_cam
        lda it_x,x
        sec
        sbc a_xh,y
        sta tmp4
        clc
        adc #NEAR_R
        cmp #NEAR_R*2+1
        bcs @r
        lda it_y,x
        sec
        sbc a_yh,y
        sta tmp5
        clc
        adc #NEAR_R
        cmp #NEAR_R*2+1
        bcs @r
        lda a_ang,y
        tay
        lda #0
        sta tmp7
        lda gcos8,y
        bmi @cn
        cmp #49
        bcc @cz
        lda tmp4
        jmp @ca
@cn:    cmp #$D0
        bcs @cz
        lda #0
        sec
        sbc tmp4
@ca:    sta tmp7
@cz:    lda gsin8,y
        bmi @sn
        cmp #49
        bcc @sz
        lda tmp7
        clc
        adc tmp5
        jmp @sa
@sn:    cmp #$D0
        bcs @sz
        lda tmp7
        sec
        sbc tmp5
@sa:    sta tmp7
@sz:    lda tmp7
        beq @back
        bmi @back
        clc
        rts
@back:  sec
@r:     rts

; A = kind. Depth key = (255 - hh) / 2; pickups (kind 2) sort after every
; other entity so Spartans, projectiles and objectives get the OAM slots first.
add_ent:
        ldy ent_n
        cpy #ENT_MAX
        bcs @r
        sta ent_k,y
        lda ci
        sta ent_i,y
        lda ax
        sta ent_x,y
        lda e_hh
        sta ent_h,y
        eor #$FF
        lsr a
        sta ent_d,y
        lda ent_k,y
        cmp #2
        bne @k
        lda ent_d,y
        ora #$80
        sta ent_d,y
@k:     inc ent_n
@r:     rts

; Insertion sort of the index list ent_o by ent_d ascending (nearest first).
sort_ents:
        ldx #0
@init:  cpx ent_n
        bcs @s
        txa
        sta ent_o,x
        inx
        bne @init
@s:     ldx #1
@outer: cpx ent_n
        bcs @done
        stx tmp4
        lda ent_o,x
        sta tmp5
        tay
        lda ent_d,y
        sta tmp6
        txa
        tay                  ; j = i
@inner: cpy #0
        beq @place
        ldx ent_o-1,y
        lda ent_d,x
        cmp tmp6
        bcc @place
        beq @place
        txa
        sta ent_o,y
        dey
        jmp @inner
@place: lda tmp5
        sta ent_o,y
        ldx tmp4
        inx
        jmp @outer
@done:  rts

; Shared body/impact size tier: Y = actor, e_hh = projected half-height.
; Returns tmp6 = actor, tmp5 = tier and clamps the feet anchor identically.
actor_tier:
        sty tmp6
        ; Near actors use capped sprite sizes. Pin their projected floor point
        ; at the lower edge instead of losing their visible upper body.
        lda ay+1
        bne @pin
        lda ov_bot
        sec
        sbc #2
        cmp ay
        bcs @own
@pin:   lda ov_bot
        sec
        sbc #2
        sta ay
        lda #0
        sta ay+1
@own:   ldx map_id
        lda map_spartan_tab,x
        ldy e_hh
        jsr mul8
        lda m_lo
        asl a
        lda m_hi
        rol a
        asl a
        asl a                ; ~ height in px (sat)
        bcc @hok
        lda #255
@hok:   ldx #0
@tier:  cpx #ACTOR_SIZE_COUNT-1
        bcs @tf
        cmp actor_heights+1,x
        bcs @tf
        inx
        jmp @tier
@tf:    stx tmp5
        rts

; One existing spark per hurt actor, not additional scanline load. Only called
; for wall-visible live actors in the prepass, before foreground world sprites.
draw_impact:
        jsr entity_anchor
        ldy ent_i,x
        jsr actor_tier
        ldy tmp6
        sty zap_actor
        lda a_flags,y
        and #AF_CAMO
        beq @visible
        lda nmi_count        ; same shimmer phase as the body
        and #1
        bne @done
@visible:
        lda ay
        sec
        sbc #1
        sta tmp7             ; last on-body row; never search below the feet
        ldy tmp5
        lda actor_heights,y
        lsr a
        sta tmp0
        lda ay
        sec
        sbc tmp0
        sta ay
        lda ay+1
        sbc #0
        sta ay+1
        ; A wide held gun + reticle can already use all eight sprites at the
        ; torso. Search only down this body's lower half for a free centre row;
        ; do not displace protected entries or pretend a ninth sprite fits.
        ; The spark is still clipped normally, and uses exactly one OAM cell.
@fit:   ldy #0
        sty tmp1
@row:   cpy oam_i
        bcs @place
        lda ay
        sec
        sbc (oam_ptr),y       ; OAM Y covers rows Y+1..Y+16
        bcc @next            ; hidden/earlier rows must not wrap around at 255
        beq @next
        cmp #17
        bcs @next
        inc tmp1
        lda tmp1
        cmp #8
        bcs @lower
@next:  iny
        iny
        iny
        iny
        bne @row
@lower: lda ay
        cmp tmp7
        bcs @place           ; no off-body fallback in a fully crowded view
        inc ay
        jmp @fit
@place: lda #<muzzle_flash_world
        sta ptr1
        lda #>muzzle_flash_world
        sta ptr1+1
        ldy zap_actor
        lda #2               ; exposed impact is warm, independent of team
        ldx a_sh,y
        beq :+
        lda #3               ; surviving shield impact is blue
:       sta mpal
        jmp emit
@done:  rts

; Shared anchor for body and impact passes. X remains the collected index.
entity_anchor:
        lda ent_x,x
        sta ax
        lda #0
        sta ax+1
        lda ent_h,x
        sta e_hh
        ; feet on the floor line: horizon + hh*4 (clamped to 16-bit)
        asl a
        asl a
        sta tmp0
        lda #0
        rol a
        sta tmp1
        lda ent_h,x
        cmp #64
        bcc @ok
        lda #255
        sta tmp0
        lda #0
        sta tmp1
@ok:    lda ov_hor
        clc
        adc tmp0
        sta ay
        lda tmp1
        adc #0
        sta ay+1
        rts

; Draw entity X of the sorted list.
draw_ent:
        lda #$FF
        sta mpal             ; every entity owns its own palette override
        jsr entity_anchor
        ldy ent_i,x
        lda ent_k,x
        beq @actor
        cmp #4
        bne :+
        jmp draw_corpse
:
        cmp #1
        bne :+
        jmp @proj
:
        jmp @item
@actor: jsr actor_tier
        ldy tmp6
        lda a_flags,y
        bmi @live
        jsr body_gun_ptr     ; its gun still beside it: body + gun in one
        bcs :+               ; 28 px frame (the same 4 sprites)
        lda #1
        sta tmp5
        jmp @frok
:       lda tmp5             ; bodies: at most the 28 px frame (4 sprites wide),
        bne :+               ; so the dropped weapon beside one fits the 8
        inc tmp5             ; sprites a line with it
:       lda #2               ; dead frame
        jmp @fr
@live:  and #AF_CAMO
        beq @vis
        lda nmi_count        ; active camo: shimmer
        and #1
        beq @vis
        rts
@vis:   lda a_walk,y
        lsr a
        lsr a
        and #1
@fr:    sta tmp4
@frt:   lda tmp5
        asl a
        clc
        adc tmp5             ; tier*3
        adc tmp4
        asl a
        tax
        lda actor_frame_table,x
        sta ptr1
        lda actor_frame_table+1,x
        sta ptr1+1
        ora ptr1
        bne @frok
        lda tmp5             ; the small tiers have no dead frame: use the
        cmp #2               ; 28 px one (death cam, distant bodies)
        bcc @r
        lda #1
        sta tmp5
        bne @frt
@frok:
        ldy tmp6
        sty zap_actor
        ; Impacts were emitted in the prepass. Optical bounds and team colour
        ; belong only to the body, so FX cannot acquire a Zapper target lock.
        lda a_team,y
        and #1
        ora #2
        sta mpal
        lda oam_i
        sta zap_first         ; optical bounds include only the body, not FX
        jsr emit
        jsr zap_record_actor
        lda #$FF
        sta mpal
@r:     rts
@proj:  lda p_type,y
        cmp #P_EXPLODE
        bne @pt
        lda #2               ; rockets: 48x32 near, 32x32 at long range
        ldx p_tgt,y
        cpx #P_ROCKET
        beq @expldepth
        lda #1               ; grenades / fuel / supercombine: one tier smaller
@expldepth:
        ldx e_hh
        cpx #3
        bcs :+
        ldx p_tgt,y
        cpx #P_FRAG
        beq :+               ; a distant frag keeps a readable 32-pixel cloud
        sec
        sbc #1
:       ldx p_life,y
        cpx #4
        bcs :+
        cmp #0
        beq :+
        sec
        sbc #1               ; shrinking final cloud
:       ldx p_tgt,y
        cpx #P_PGREN
        bne :+
        ldx #3               ; iconic plasma-blue explosion
        stx mpal
:
        asl a
        tax
        lda p_tgt,y
        cmp #P_FUELROD
        bne @warmblast
        lda fuel_explosion_table,x
        sta ptr1
        lda fuel_explosion_table+1,x
        jmp @blastptr
@warmblast:
        lda explosion_table,x
        sta ptr1
        lda explosion_table+1,x
@blastptr:
        sta ptr1+1
        sty tmp6             ; emit preserves tmp6, unlike its metasprite Y
        lda ov_hor
        sta ay
        lda #0
        sta ay+1
        lda oam_i
        pha
        jsr emit
        pla
        cmp oam_i
        beq @blastr
        ldy tmp6
        lda #1
        sta p_vx,y           ; presentation observed; never repeats splash damage
@blastr:rts
@pt:    cmp #P_CHARGED
        bne @pn
        lda #P_PBOLT
@pn:    cmp #P_FLAME
        bne @pg
        lda #0               ; flamethrower stream: thin at the nozzle, billowing
        sta tmp4             ; out with age, and bigger up close
        lda p_life,y
        cmp #27
        bcs :+
        inc tmp4
        cmp #14
        bcs :+
        inc tmp4
:       lda e_hh
        cmp #10
        bcc :+
        inc tmp4
        cmp #18
        bcc :+
        inc tmp4
:       lda tmp4
        cmp #3
        bcc :+
        lda #2
:       clc
        adc #PROJ_FLAME
        bne @pn2
@pg:    cmp #P_PGREN
        bne @pn2
        lda p_tgt,y          ; stuck to someone: the glow
        cmp #$FF
        lda #PROJ_STUCK_GLOW
        bcc @pn2
        lda nmi_count
        lsr a
        lsr a
        lda #PROJ_PLASMA_GRENADE
        bcc @pn2
        lda #PROJ_PLASMA_GRENADE_B
@pn2:   cmp #PROJ_COUNT
        bcc :+
        rts
:
        asl a
        tax
        lda projectile_table,x
        sta ptr1
        lda projectile_table+1,x
        sta ptr1+1
        ; grenades roll on the floor, everything else flies at eye level
        lda p_type,y
        cmp #P_FRAG
        beq @floor
        cmp #P_PGREN
        beq @floor
        cmp #P_FLAME
        bne @mid
        ; Marathon 2 stream: the flamethrower's nozzle sits below and right of the
        ; eye, so each flame is offset down and right by its perspective scale:
        ; near the gun up close, converging on the crosshair as it flies
        lda e_hh
        cmp #48
        bcc :+
        lda #48
:       sta tmp0
        clc
        adc ov_hor
        sta ay
        lda #0
        adc #0
        sta ay+1
        lda ax
        clc
        adc tmp0
        sta ax
        lda ax+1
        adc #0
        sta ax+1
        jmp emit
@mid:   lda ov_hor
        sta ay
        lda #0
        sta ay+1
@floor: jmp emit
@item:  lda ay+1               ; pickup page tiles only above the R3 switch line
        bne @ir
        lda pk_lim
        cmp ay
        bcs @iok
@ir:    rts
@iok:   lda ent_k,x
        cmp #3
        bne @pick
        ; objective: flag (team colour) or ball
        cpy #2
        bcs @ball
        tya
        ora #2
        sta mpal
        lda #ITEM_FLAG
        jmp @obj
@ball:  lda #ITEM_BALL
@obj:   asl a
        tax
        lda pickup_table,x
        sta ptr1
        lda pickup_table+1,x
        sta ptr1+1
        jsr emit
        lda #$FF
        sta mpal
        rts
@pick:  cpy #ITEM_DROP0       ; a gun lying with its owner's body: drawn by the body
        bcc @nbg
        tya
        sec
        sbc #ITEM_DROP0
        tax
        lda bit_of,x         ; only if that specific drop drew with a corpse
        and bg_drawn
        beq @nbg
        rts
@nbg:   lda it_id,y
        cmp #PICKUP_COUNT
        bcc :+
        jmp @r
:
        asl a
        tax
        lda pickup_table,x
        sta ptr1
        lda pickup_table+1,x
        sta ptr1+1
        ldy #0               ; per-view pickup sprite budget (nearest first)
        lda it_bud
        sec
        sbc (ptr1),y
        bcs :+
        jmp @r
:       sta tmp0
        ; in the first-person weapon's rows (up to 7 sprites a line) draw the
        ; item only if it fits whole beside the sprites already on its lines
        ; (sampled at ay-4 and ay-10, the sprites' opaque bottom rows)
        lda ay+1
        bne @pput
        lda ov_bot
        sec
        sbc #FP_FRAME_H
        cmp ay
        bcs @pput
        lda #0
        sta tmp2
        sta tmp3
        lda ay
        sec
        sbc #5
        sta tmp4             ; line - 1
        sbc #6
        sta tmp5
        ldy #0
@lc:    cpy oam_i
        bcs @ld
        lda tmp4             ; OAM y covers lines y+1..y+16
        sec
        sbc (oam_ptr),y
        cmp #16
        bcs :+
        inc tmp2
:       lda tmp5
        sec
        sbc (oam_ptr),y
        cmp #16
        bcs :+
        inc tmp3
:       iny
        iny
        iny
        iny
        bne @lc
@ld:    lda tmp2
        cmp tmp3
        bcs :+
        lda tmp3
:       ldy #0
        clc
        adc (ptr1),y
        cmp #9
        bcc @pput
        jmp @r
@pput:  lda tmp0
        sta it_bud
        lda oam_i
        pha
        jsr emit
        ; per 8 px sprite: hidden where a nearer wall covers its centre column
        pla
        tay
@oc:    cpy oam_i
        bcs @od
        iny
        iny
        iny
        lda (oam_ptr),y      ; x
        clc
        adc #4
        sec
        sbc #VIEW_COL0*8
        lsr a
        lsr a
        tax
        cpx #RAYS
        bcs @ov
        lda ray_hh,x
        cmp e_hh
        beq @ov
        bcc @ov
        dey
        dey
        dey
        lda #$FF
        sta (oam_ptr),y
        iny
        iny
        iny
@ov:    iny
        jmp @oc
@od:    rts

draw_corpse:
        sty ci
        lda ay+1
        bne @pin
        lda ov_bot
        sec
        sbc #2
        cmp ay
        bcs @palette
@pin:   lda ov_bot
        sec
        sbc #2
        sta ay
        lda #0
        sta ay+1
@palette:
        lda corpse_owner,y
        and #7
        tax
        lda a_team,x
        and #1
        ora #2
        sta mpal
        lda ci
        clc
        adc #ITEM_DROP0
        jsr body_drop_ptr
        bcc @draw
        lda actor_frame_table+10 ; 28px dead frame, also used for capped actor bodies
        sta ptr1
        lda actor_frame_table+11
        sta ptr1+1
@draw:  jsr emit              ; dead bodies are never optical targets or live hit effects
        lda #$FF
        sta mpal
        rts

; Record only living enemies which actually emitted cells after clipping and
; OAM budgeting. Both-player rendering never uses the optical scratch list.
zap_record_actor:
        lda zap_active
        beq @r
        lda zap_n
        cmp #ZAP_MAX
        bcs @r
        ldy zap_actor
        lda a_flags,y
        bpl @r
        lda gm_teams
        beq @enemy
        lda a_team,y
        cmp a_team
        beq @r
@enemy: lda oam_i
        cmp zap_first
        beq @r
        lda zap_n
        asl a
        asl a
        clc
        adc zap_n
        tax
        lda zap_actor
        sta ZAP_BOXES,x
        lda #255
        sta ZAP_BOXES+1,x
        sta ZAP_BOXES+2,x
        lda #0
        sta ZAP_BOXES+3,x
        sta ZAP_BOXES+4,x
        ldy zap_first
@cell:  lda (oam_ptr),y
        clc
        adc #1
        cmp ZAP_BOXES+2,x
        bcs :+
        sta ZAP_BOXES+2,x
:       clc
        adc #16
        cmp ZAP_BOXES+4,x
        bcc :+
        sta ZAP_BOXES+4,x
:       iny
        iny
        iny
        lda (oam_ptr),y
        cmp ZAP_BOXES+1,x
        bcs :+
        sta ZAP_BOXES+1,x
:       clc
        adc #8
        cmp ZAP_BOXES+3,x
        bcc :+
        sta ZAP_BOXES+3,x
:       iny
        cpy oam_i
        bne @cell
        inc zap_n
@r:     rts

; Finish P1's 32-slot allocation and start P2 at a fixed boundary. The last
; hardware sprite stays hidden for the existing OAM/DMA safety convention.
oam_next_view:
        ldy oam_i
@hide:  cpy #$80
        bcs @next
        lda #$FF
        sta (oam_ptr),y
        iny
        lda #1
        sta (oam_ptr),y
        iny
        iny
        iny
        bne @hide
@next:  lda #$80
        sta oam_i
        lda #$FC
        sta oam_lim
        rts
