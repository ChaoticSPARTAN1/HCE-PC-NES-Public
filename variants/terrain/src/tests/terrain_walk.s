; Standalone MMC3 native outdoor heightfield experiment. No host renderer.
; RAM: $0400 nametable staging, $6000 columns, $7000 depth columns.
; NMI uploads at most 224 bytes to a hidden nametable; publishes complete frames.
.macro jeq dest
 bne :+
 jmp dest
:
.endmacro
.macro jne dest
 beq :+
 jmp dest
:
.endmacro
.macro jmi dest
 bpl :+
 jmp dest
:
.endmacro
.macro jcs dest
 bcc :+
 jmp dest
:
.endmacro
.segment "HEADER"
.byte "NES",$1A,16,1,$41,0
.res 8,0
.segment "ZEROPAGE"
ptr: .res 2
pix: .res 2
dep: .res 2
proj: .res 2
frame: .res 1
handled: .res 1
buttons: .res 1
previous: .res 1
pressed: .res 1
paused: .res 1
spawn: .res 1
cam_x: .res 2
cam_y: .res 2
cam_h: .res 1
angle: .res 1
eye_x: .res 2
eye_y: .res 2
eye_h: .res 1
eye_a: .res 1
ray_x: .res 2
ray_y: .res 2
dx: .res 2
dy: .res 2
col: .res 1
step: .res 1
limit: .res 1
top: .res 1
colour: .res 1
field_bank: .res 1
try_x: .res 2
try_y: .res 2
move_a: .res 1
speed: .res 1
floor_h: .res 1
ready: .res 1
upload_page: .res 1
visible: .res 1
render_count: .res 2
block_x: .res 1
block_y: .res 1
block_palette: .res 1
hist: .res 4
enc_ptr: .res 2
nt_ptr: .res 2
transfer: .res 2
attr_ptr: .res 2
tmp: .res 1
tmp2: .res 1
tmp3: .res 1
nt_value: .res 1
nmi_hi: .res 1
nmi_target: .res 2
enc_tile: .res 1
tile_chunk_y: .res 1
tile_chunk_x: .res 1
obj_index: .res 1
obj_ptr: .res 2
obj_dx: .res 1
obj_dy: .res 1
product: .res 1
front: .res 1
side: .res 1
obj_step: .res 1
obj_cx: .res 1
obj_cy: .res 1
obj_w: .res 1
obj_height: .res 1
obj_left: .res 1
obj_top: .res 1
obj_dir: .res 1
obj_tex: .res 2
u: .res 2
v: .res 2
du: .res 2
dv: .res 2
obj_x: .res 1
obj_y: .res 1
obj_sx: .res 1
obj_sy: .res 1
abs_x: .res 1
abs_y: .res 1
billboard_pixels: .res 2
transfer_bottom: .res 2
block_index: .res 1
quality: .res 1                 ; 0 PLAY (default), 1 DETAIL, 2 FAST
eye_quality: .res 1
upload_quality: .res 1
display_quality: .res 1
oam_quality: .res 1
ray_stride: .res 1
duplicates: .res 1

.export reset,frame,cam_x,cam_y,cam_h,angle,eye_x,eye_y,eye_h,eye_a
.export render_count,ready,visible,paused,spawn,render_done,publish_done,buttons
.export terrain_done,billboard_done,billboard_pixels
.export quality,eye_quality,display_quality
.segment "CODE"
reset:
 sei
 cld
 ldx #$40
 stx $4017
 ldx #$FF
 txs
 inx
 stx $2000
 stx $2001
 stx $4010
 stx $4015
 stx $E000
 bit $2002
@warm:
 bit $2002
 bpl @warm
 txa
@clear:
 .repeat 8,i
 sta i*$100,x
 .endrepeat
 inx
 bne @clear
@warm2:
 bit $2002
 bpl @warm2
 ; MMC3 mode 0: R6 $8000, R7 $A000, last two banks fixed.
 lda #0
 sta $A000                 ; vertical mirroring: $2000/$2400 separate
 lda #$80
 sta $A001                 ; WRAM enabled, writes enabled
 ldx #0
@chr:
 txa
 sta $8000
 lda chr_banks,x
 sta $8001
 inx
 cpx #6
 bne @chr
 lda #7
 sta $8000
 lda #4
 sta $8001
 lda #$3F
 sta $2006
 lda #0
 sta $2006
 tax
@pal:
 lda palette,x
 sta $2007
 inx
 cpx #32
 bne @pal
 lda #$20
 sta $2006
 lda #0
 sta $2006
 ldx #8
 tay
@nt:
 sta $2007
 iny
 bne @nt
 dex
 bne @nt
 lda #$FF
 sta oam_quality
 ldx #0
@hide_oam:
 sta $0200,x
 inx
 bne @hide_oam
 jsr reset_spawn
 lda #$88
 sta $2000
 lda #$1E
 sta $2001
main_loop:
 jsr controls
 lda paused
 bne main_loop
 jsr render
terrain_done:
 jsr billboards
billboard_done:
@wait_stage:
 jsr controls
 lda ready
 bne @wait_stage
 jsr encode_fast
render_done:
 inc render_count
 bne :+
 inc render_count+1
:
 lda #0
 sta upload_page
 lda eye_quality
 sta upload_quality
 lda #1
 sta ready
 jmp main_loop

reset_spawn:
 lda spawn
 beq :+
 ldx #5
 bne @copy
:
 ldx #0
@copy:
 lda spawn_0,x
 sta cam_x
 lda spawn_0+1,x
 sta cam_x+1
 lda spawn_0+2,x
 sta cam_y
 lda spawn_0+3,x
 sta cam_y+1
 lda spawn_0+4,x
 sta angle
 jsr get_floor
 sta cam_h
 rts

; Read a selected coarse collision floor for try_x/y. Return $FF for solid.
get_floor:
 lda cam_x
 sta try_x
 lda cam_x+1
 sta try_x+1
 lda cam_y
 sta try_y
 lda cam_y+1
 sta try_y+1
read_floor:
 lda try_x+1
 ora try_y+1
 bmi @blocked
 lda #7
 sta $8000
 lda #5
 sta $8001
 lda try_y+1
 lsr a
 lsr a
 lsr a
 sta ptr+1
 lda try_y+1
 lsr a
 and #3
 asl a
 asl a
 asl a
 asl a
 asl a
 asl a
 sta ptr
 lda try_x+1
 lsr a
 ora ptr
 sta ptr
 lda ptr+1
 clc
 adc #$A0
 sta ptr+1
 ldy #0
 lda (ptr),y
 pha
 lda #4
 sta $8001
 pla
 rts
@blocked:
 lda #$FF
 rts

controls:
 lda frame
 cmp handled
 bne :+
 rts
:
 sta handled
 lda previous
 eor #$FF
 and buttons
 sta pressed
 lda buttons
 sta previous
 lda pressed
 and #$10
 beq :+
 lda paused
 eor #1
 sta paused
:
 lda pressed
 and #$20
 beq :+
 lda buttons
 and #$80
 beq @swap_end
 inc quality
 lda quality
 cmp #3
 bcc :+
 lda #0
 sta quality
 jmp :+
@swap_end:
 lda spawn
 eor #1
 sta spawn
 jsr reset_spawn
:
 lda paused
 beq :+
 rts
:
 lda buttons
 and #$40
 bne @motion
 lda frame
 and #3
 bne @motion
 lda buttons
 and #3
 beq @motion
 cmp #3
 beq @motion
 cmp #1
 bne @left
 inc angle
 bne @wrap
@left:
 dec angle
@wrap:
 lda angle
 and #63
 sta angle
@motion:
 lda angle
 sta move_a
 lda buttons
 and #$0C
 beq @strafe
 cmp #$0C
 beq @strafe
 cmp #8
 beq @move
 lda move_a
 clc
 adc #32
 and #63
 sta move_a
 jmp @move
@strafe:
 lda buttons
 and #$40
 jeq @done
 lda buttons
 and #3
 jeq @done
 cmp #3
 jeq @done
 cmp #1
 bne :+
 lda move_a
 clc
 adc #16
 jmp @sa
:
 lda move_a
 sec
 sbc #16
@sa:
 and #63
 sta move_a
@move:
 lda #1
 sta speed
 lda buttons
 and #$80
 beq @again
 inc speed
@again:
 ldx move_a
 clc
 lda cam_x
 adc move_x_lo,x
 sta try_x
 lda cam_x+1
 adc move_x_hi,x
 sta try_x+1
 clc
 lda cam_y
 adc move_y_lo,x
 sta try_y
 lda cam_y+1
 adc move_y_hi,x
 sta try_y+1
 jsr read_floor
 cmp #$FF
 jeq @done
 sta floor_h
 sec
 sbc cam_h
 bcs :+
 eor #$FF
 clc
 adc #1
:
 cmp #9                      ; bounded floor step, not free flight
 bcs @done
 lda floor_h
 sta cam_h
 lda try_x
 sta cam_x
 lda try_x+1
 sta cam_x+1
 lda try_y
 sta cam_y
 lda try_y+1
 sta cam_y+1
 dec speed
 jne @again
@done:
 rts

render:
 lda quality
 sta eye_quality
 tax
 lda quality_strides,x
 sta ray_stride
 lda cam_x
 sta eye_x
 lda cam_x+1
 sta eye_x+1
 lda cam_y
 sta eye_y
 lda cam_y+1
 sta eye_y+1
 lda cam_h
 clc
 adc #8
 sta eye_h
 lda angle
 sta eye_a
 ; Cache this orientation's ray increments in internal RAM.
 lsr a
 lsr a
 lsr a
 lsr a
 lsr a
 clc
 adc #6
 pha
 lda #7
 sta $8000
 pla
 sta $8001
 lda eye_a
 and #31
 tax
 lda ray_addr_lo,x
 sta ptr
 lda ray_addr_hi,x
 sta ptr+1
 ldy #0
@rays:
 lda (ptr),y
 sta $0300,y
 iny
 cpy #224
 bne @rays
 lda #4
 sta $8001
 lda #$FF
 sta field_bank
 lda #0
 sta col
 sta proj
@column:
 jsr controls
 ldx col
 lda pixel_lo,x
 sta pix
 sta dep
 lda pixel_hi,x
 sta pix+1
 clc
 adc #$10
 sta dep+1
 ldy #39
 lda #0
@sky:
 sta (pix),y
 pha
 lda #$FF
 sta (dep),y
 pla
 dey
 bpl @sky
 lda eye_x
 sta ray_x
 lda eye_x+1
 sta ray_x+1
 lda eye_y
 sta ray_y
 lda eye_y+1
 sta ray_y+1
 lda $0300,x
 sta dx
 lda $0338,x
 sta dx+1
 lda $0370,x
 sta dy
 lda $03A8,x
 sta dy+1
 lda #40
 sta limit
 lda #0
 sta step
@sample:
 clc
 lda ray_x
 adc dx
 sta ray_x
 lda ray_x+1
 adc dx+1
 sta ray_x+1
 clc
 lda ray_y
 adc dy
 sta ray_y
 lda ray_y+1
 adc dy+1
 sta ray_y+1
 ora ray_x+1
 jmi @end_column
 lda ray_y+1
 lsr a
 lsr a
 lsr a
 lsr a
 lsr a
 cmp field_bank
 beq @bank_ok
 sta field_bank
 pha
 lda #6
 sta $8000
 pla
 sta $8001
@bank_ok:
 lda ray_y+1
 and #31
 ora #$80
 sta ptr+1
 lda ray_x+1
 asl a
 sta ptr
 ldy #0
 lda (ptr),y
 cmp #255
 jeq @next_sample
 sta tmp
 lda eye_h
 sec
 sbc tmp
 bcc :+
 bpl @delta_ok
 lda #40
 bne @projected
:
 bmi @delta_ok
 lda #0
 beq @projected
@delta_ok:
 eor #$80
 tay
 lda step
 clc
 adc #$A0
 sta proj+1
 lda (proj),y
@projected:
 cmp limit
 jcs @next_sample
 sta top
 ldy #1
 lda (ptr),y
 sta colour
 ldy limit
 dey
@span:
 lda colour
 sta (pix),y
 lda step
 sta (dep),y
 dey
 bmi @filled
 cpy top
 bcs @span
@filled:
 lda top
 sta limit
 beq @end_column
@next_sample:
 inc step
 lda step
 cmp #32
 jne @sample
@end_column:
 lda ray_stride
 sec
 sbc #1
 sta duplicates
 beq @column_advance
@duplicate_column:
 ldy #39
@duplicate:
 lda (pix),y
 pha
 lda (dep),y
 pha
 tya
 clc
 adc #64
 tay
 pla
 sta (dep),y
 pla
 sta (pix),y
 tya
 sec
 sbc #64
 tay
 dey
 bpl @duplicate
 clc
 lda pix
 adc #64
 sta pix
 sta dep
 bcc :+
 inc pix+1
 inc dep+1
:
 dec duplicates
 bne @duplicate_column
@column_advance:
 lda col
 clc
 adc ray_stride
 sta col
 lda col
 cmp #56
 beq :+
 jmp @column
:
 rts

; Product of signed delta (Y, bias 128) and cosine(A), rounded to a cell.
; Tables are mathematical, independent of terrain or camera screenshots.
cos_product:
 and #63
 pha
 and #31
 clc
 adc #$A0
 sta ptr+1
 lda #0
 sta ptr
 lda #7
 sta $8000
 pla
 lsr a
 lsr a
 lsr a
 lsr a
 lsr a
 clc
 adc #9
 sta $8001
 lda (ptr),y
 rts

billboards:
 lda #OBJECT_COUNT
 bne :+
 rts
:
 lda #0
 sta obj_index
 sta billboard_pixels
 sta billboard_pixels+1
@object:
 jsr controls
 ; Record pointer = objects + index*8 (may cross a page).
 lda #0
 sta obj_ptr+1
 lda obj_index
 asl a
 rol obj_ptr+1
 asl a
 rol obj_ptr+1
 asl a
 rol obj_ptr+1
 clc
 adc #<objects
 sta obj_ptr
 lda obj_ptr+1
 adc #>objects
 sta obj_ptr+1
 ldy #0
 lda (obj_ptr),y
 sec
 sbc eye_x+1
 sta obj_dx
 iny
 lda (obj_ptr),y
 sec
 sbc eye_y+1
 sta obj_dy
 lda obj_dx
 eor #$80
 tay
 lda eye_a
 jsr cos_product
 sta front
 lda obj_dy
 eor #$80
 tay
 lda eye_a
 sec
 sbc #16
 jsr cos_product
 clc
 adc front
 bvs @skip
 bmi @skip
 cmp #3
 bcc @skip
 cmp #65
 bcs @skip
 sta front
 lsr a
 sec
 sbc #1
 sta obj_step
 lda obj_dy
 eor #$80
 tay
 lda eye_a
 jsr cos_product
 sta side
 lda obj_dx
 eor #$80
 tay
 lda eye_a
 sec
 sbc #16
 jsr cos_product
 sta product
 lda side
 sec
 sbc product
 bvs @skip
 sta side
 jmp @visible
@skip:
 jmp @next
@visible:
 lda #8
 sta $8001
 lda obj_step
 clc
 adc #$A0
 sta ptr+1
 lda side
 eor #$80
 tay
 lda (ptr),y
 sta obj_cx
 lda #11
 sta $8001
 ldy #2
 lda (obj_ptr),y
 sta tmp
 lda eye_h
 sec
 sbc tmp
 eor #$80
 tay
 lda (ptr),y
 sta obj_cy
 ; Perspective width and height tables share the selected floor bank.
 lda #5
 sta $8001
 ldy #6
 lda (obj_ptr),y
 sta ptr
 iny
 lda (obj_ptr),y
 sta ptr+1
 lda obj_step
 asl a
 tay
 lda (ptr),y
 sta obj_w
 lsr a
 sta tmp
 lda obj_cx
 sec
 sbc tmp
 bvc :+
 jmp @next
:
 sta obj_left
 iny
 lda (ptr),y
 sta obj_height
 lsr a
 sta tmp
 lda obj_cy
 sec
 sbc tmp
 bvc :+
 jmp @next
:
 sta obj_top
 ; Choose a source-view octant from the object-to-camera vector. These are
 ; object-local textures, not pre-rendered landscape camera frames.
 lda obj_dx
 bpl :+
 eor #$FF
 clc
 adc #1
:
 sta abs_x
 lda obj_dy
 bpl :+
 eor #$FF
 clc
 adc #1
:
 sta abs_y
 lda #1
 sta obj_dir
 lda abs_x
 asl a
 cmp abs_y
 bcs :+
 lda #2
 sta obj_dir
 jmp @quadrant
:
 lda abs_y
 asl a
 cmp abs_x
 bcs @quadrant
 lda #0
 sta obj_dir
@quadrant:
 ; obj_dx/dy point toward object; camera vector reverses both signs. Source
 ; Y is the inverse of field Y. Start with its first-quadrant source octant.
 lda obj_dx
 bmi :+
 lda #4
 sec
 sbc obj_dir
 sta obj_dir
:
 lda obj_dy
 bpl :+
 lda #8
 sec
 sbc obj_dir
 sta obj_dir
:
 lda obj_dir
 and #7
 sta obj_dir
 lda #0
 sta obj_tex
 ldy #5
 lda (obj_ptr),y
 cmp #32
 bne :+
 asl obj_dir
:
 ldy #4
 lda (obj_ptr),y
 clc
 adc obj_dir
 sta obj_tex+1
 ldy #3
 lda (obj_ptr),y
 pha
 lda #6
 sta $8000
 pla
 sta $8001
 ; Texture increments, Q8.8; base textures are 32x16, others 16x16.
 ldx obj_w
 lda scale_lo,x
 sta du
 lda scale_hi,x
 sta du+1
 ldy #5
 lda (obj_ptr),y
 cmp #32
 bne :+
 asl du
 rol du+1
:
 ldx obj_height
 lda scale_lo,x
 sta dv
 lda scale_hi,x
 sta dv+1
 lda #0
 sta u
 sta u+1
 sta obj_x
@column:
 lda obj_left
 clc
 adc obj_x
 sta obj_sx
 jmi @next_column
 cmp #56
 jcs @next_column
 ldx eye_quality
 and quality_masks,x
 jne @next_column
 lda obj_sx
 tax
 lda pixel_lo,x
 sta pix
 sta dep
 lda pixel_hi,x
 sta pix+1
 clc
 adc #$10
 sta dep+1
 lda #0
 sta obj_y
 sta v
 sta v+1
@row:
 lda obj_top
 clc
 adc obj_y
 sta obj_sy
 bmi @next_row
 cmp #40
 bcs @next_row
 ; Byte texture address = object plane + v*width + u.
 lda #0
 sta ptr+1
 lda v+1
 ldy #5
 ldx #4
 pha
 lda (obj_ptr),y
 cmp #32
 bne :+
 inx
:
 pla
@multiply:
 asl a
 rol ptr+1
 dex
 bne @multiply
 clc
 adc u+1
 sta ptr
 lda ptr+1
 adc obj_tex+1
 sta ptr+1
 ldy #0
 lda (ptr),y
 beq @next_row
 sta colour
 ldy obj_sy
 lda obj_step
 cmp (dep),y
 bcs @next_row
 lda colour
 sta (pix),y
 lda obj_step
 sta (dep),y
 lda ray_stride
 sec
 sbc #1
 sta duplicates
 beq @pixel_done
@duplicate_pixel:
 tya
 clc
 adc #64
 tay
 lda colour
 sta (pix),y
 lda obj_step
 sta (dep),y
 dec duplicates
 bne @duplicate_pixel
@pixel_done:
 inc billboard_pixels
 bne @next_row
 inc billboard_pixels+1
@next_row:
 clc
 lda v
 adc dv
 sta v
 lda v+1
 adc dv+1
 sta v+1
 inc obj_y
 lda obj_y
 cmp obj_height
 jne @row
@next_column:
 clc
 lda u
 adc du
 sta u
 lda u+1
 adc du+1
 sta u+1
 inc obj_x
 lda obj_x
 cmp obj_w
 jne @column
@next:
 inc obj_index
 lda obj_index
 cmp #OBJECT_COUNT
 jeq @done
 jmp @object
@done:
 lda #7
 sta $8000
 lda #4
 sta $8001
 lda #$FF
 sta field_bank
 rts

encode_fast:
 ldx #0
 lda #0
@clear:
 .repeat 4,i
 sta $0400+i*$100,x
 .endrepeat
 inx
 bne @clear
 sta block_y
 sta block_x
 sta block_index
 sta transfer
 sta transfer_bottom
 sta pix
@block:
 jsr controls
 lda #0
 .repeat 4,i
 sta hist+i
 .endrepeat
 lda block_x
 clc
 adc #$60
 sta pix+1
 lda eye_quality
 cmp #1
 beq @collect_detail
 .repeat 2,c
 lda block_y
 ora #c*128
 tay
 .repeat 4,r
 lda (pix),y
 sta $03E0+c*4+r
 tax
 lda families,x
 tax
 inc hist,x
 iny
 .endrepeat
 .endrepeat
 jmp @choose_palette
@collect_detail:
 .repeat 4,c
 lda block_y
 ora #c*64
 tay
 .repeat 4,r
 lda (pix),y
 sta $03E0+c*4+r
 tax
 lda families,x
 tax
 inc hist,x
 iny
 .endrepeat
 .endrepeat
@choose_palette:
 ldx #0
 lda hist+1
 cmp hist
 bcc :+
 inx
:
 lda hist+2
 ora hist+3
 beq @pal
 ldx #2
 lda hist+3
 cmp hist+2
 bcc @pal
 inx
@pal:
 stx block_palette
 lda eye_quality
 cmp #1
 bne @fast_palette
 txa
 clc
 adc #>colour_transfer
 sta transfer+1
 jmp @attribute
@fast_palette:
 txa
 asl a
 clc
 adc #>fast_transfer
 sta transfer+1
 clc
 adc #1
 sta transfer_bottom+1
@attribute:
 ldx block_index
 lda fast_attr_lo,x
 sta attr_ptr
 lda #7
 sta attr_ptr+1
 lda fast_attr_shift,x
 tax
 lda block_palette
@shift:
 cpx #0
 beq @attr
 asl a
 dex
 bne @shift
@attr:
 ldy #0
 ora (attr_ptr),y
 sta (attr_ptr),y
 ldx block_index
 lda fast_nt_lo,x
 sta nt_ptr
 lda fast_nt_hi,x
 sta nt_ptr+1
 lda eye_quality
 cmp #1
 beq @detail_tiles
 .repeat 2,c
 .repeat 2,r
 ldy $03E0+c*4+r*2
 lda (transfer),y
 sta nt_value
 ldy $03E1+c*4+r*2
 lda (transfer_bottom),y
 ora nt_value
 ldy #c+r*32
 sta (nt_ptr),y
 .endrepeat
 .endrepeat
 jmp @block_finished
@detail_tiles:
 .repeat 2,c
 .repeat 2,r
 ldy $03E5+c*8+r*2
 lda (transfer),y
 .repeat 6
 asl a
 .endrepeat
 sta nt_value
 ldy $03E1+c*8+r*2
 lda (transfer),y
 .repeat 4
 asl a
 .endrepeat
 ora nt_value
 sta nt_value
 ldy $03E4+c*8+r*2
 lda (transfer),y
 asl a
 asl a
 ora nt_value
 sta nt_value
 ldy $03E0+c*8+r*2
 lda (transfer),y
 ora nt_value
 ldy #c+r*32
 sta (nt_ptr),y
 .endrepeat
 .endrepeat
@block_finished:
 inc block_index
 inc block_x
 lda block_x
 cmp #14
 jeq @row
 jmp @block
@row:
 lda #0
 sta block_x
 lda block_y
 clc
 adc #4
 sta block_y
 cmp #40
 jeq @done
 jmp @block
@done:
 rts


nmi:
 pha
 txa
 pha
 tya
 pha
 inc frame
 lda #1
 sta $4016
 lsr a
 sta $4016
 sta buttons
 ldx #8
@read:
 lda $4016
 lsr a
 rol buttons
 dex
 bne @read
 lda ready
 beq nmi_restore
 ; Pointer-free, bounded 224-byte uploads. Main never changes staging until
 ; ready is cleared, and NMI never touches mapper registers or main scratch.
 bit $2002
 ldx upload_page
 lda upload_addr_hi,x
 sta nmi_hi
 lda visible
 eor #1
 asl a
 asl a
 ora #$20
 ora nmi_hi
 sta $2006
 lda upload_addr_lo,x
 sta $2006
 lda upload_page
 asl a
 tax
 lda upload_dispatch,x
 sta nmi_target
 lda upload_dispatch+1,x
 sta nmi_target+1
 jmp (nmi_target)
upload_return:
 inc upload_page
 lda upload_page
 cmp #5
 bne nmi_restore
 lda visible
 eor #1
 sta visible
 lda #0
 sta ready
 lda upload_quality
 sta display_quality
publish_done:
 nop
nmi_restore:
 lda display_quality
 cmp oam_quality
 beq @scroll
 sta oam_quality
 asl a
 sta nmi_hi
 asl a
 clc
 adc nmi_hi
 tay
 ldx #0
@label:
 lda #207
 sta $0200,x
 lda quality_names,y
 sta $0201,x
 lda #0
 sta $0202,x
 txa
 asl a
 clc
 adc #104
 sta $0203,x
 iny
 inx
 inx
 inx
 inx
 cpx #24
 bne @label
 lda #0
 sta $2003
 lda #2
 sta $4014
@scroll:
 bit $2002
 lda #0
 sta $2005
 sta $2005
 lda visible
 ora #$88
 sta $2000
 pla
 tay
 pla
 tax
 pla
 rti
irq:
 rti

.segment "RODATA"
chr_banks: .byte 0,2,4,5,6,7
quality_strides: .byte 2,1,4
quality_masks: .byte 1,0,3
quality_names: .byte "PLAY  ","DETAIL","FAST  "
attr_bits: .byte 0,2,4,6
palette: .incbin "palette.bin"
.include "tables.inc"
.include "objects.inc"
.align 256
colour_transfer: .incbin "colour-transfer.bin"
fast_transfer: .incbin "fast-transfer.bin"
upload_dispatch:
.repeat 5,p
 .word .ident(.sprintf("upload%d",p))
.endrepeat
upload_addr_lo: .byte 0,224,192,160,128
upload_addr_hi: .byte 0,0,1,2,3
.repeat 5,p
.ident(.sprintf("upload%d",p)):
 .repeat .min(224,1024-p*224),i
 lda $0400+p*224+i
 sta $2007
 .endrepeat
 jmp upload_return
.endrepeat
.segment "FIELD0"
.incbin "field-0.bin"
.segment "FIELD1"
.incbin "field-1.bin"
.segment "FIELD2"
.incbin "field-2.bin"
.segment "FIELD3"
.incbin "field-3.bin"
.segment "PROJECT"
.incbin "projection.bin"
.segment "FLOORS"
.incbin "floors.bin"
.incbin "scales.bin"
.segment "RAYS0"
.incbin "rays-0.bin"
.segment "RAYS1"
.incbin "rays-1.bin"
.segment "HORIZONTAL"
.incbin "horizontal.bin"
.segment "PRODUCTS0"
.incbin "products-0.bin"
.segment "PRODUCTS1"
.incbin "products-1.bin"
.segment "VERTICAL"
.incbin "vertical.bin"
.segment "OBJECTS"
.repeat 17,b
.incbin .sprintf("objects-%d.bin",b)
.endrepeat
.segment "VECTORS"
.word nmi,reset,irq
.segment "CHR"
.incbin "combo.chr"
