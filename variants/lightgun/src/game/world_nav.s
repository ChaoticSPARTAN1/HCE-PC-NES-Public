; Battle Creek 30 FPS World Navigation, Frame Directory Loader & Depth Strip Reader
.include "../engine/mmc5.inc"
.include "../game/game.inc"

.segment "ZEROPAGE"
game_state:     .res 1
nav_dirty:      .res 1
cur_node:       .res 1
cur_dir:        .res 1
cur_frame_lo:   .res 1
cur_frame_hi:   .res 1
nav_mode:       .res 1          ; 0=idle, 1=walk fwd, 2=turn CW, 3=turn CCW, 4=walk back
nav_step:       .res 1
nav_target:     .res 1
nav_param:      .res 1          ; opposite dir used during backpedal

.segment "RAM_BSS"
frame_depth_buf: .res 32        ; 16 top + 16 bottom coarse depth strips (0.25m units 1..120)
frame_depth_top = frame_depth_buf
frame_depth_bot = frame_depth_buf + 16
pending_pal_set: .res 1
applied_pal_set: .res 1

.segment "GAMECODE"

; Upload 32B dual BG palettes for current scene (pending_pal_set 0..3) from BANK_META0
.proc world_apply_frame_pal
    lda pending_pal_set
    cmp applied_pal_set
    beq @done
    sta applied_pal_set
    asl a
    asl a
    asl a
    asl a
    tax
    lda #($80 | BANK_META0)
    sta MMC5_PRG_8000
    ldy #0
@cp:
    lda world_bg_pal_sets_a,x
    sta pal_buf_a,y
    lda world_bg_pal_sets_b,x
    sta pal_buf_b,y
    inx
    iny
    cpy #16
    bne @cp
    lda #1
    sta pal_dirty
@done:
    rts
.endproc

; Load frame directory entry (Bank 0) & depth strip (Bank 112/113) for cur_frame_lo/hi
.proc world_load_frame_dir
    ; Addr = $8000 + cur_frame * 8
    lda cur_frame_lo
    sta ptr0
    lda cur_frame_hi
    sta ptr0+1
    asl ptr0
    rol ptr0+1
    asl ptr0
    rol ptr0+1
    asl ptr0
    rol ptr0+1
    clc
    lda ptr0+1
    adc #$80
    sta ptr0+1

    lda #$80                ; Bank 0 (Frame Directory)
    sta MMC5_PRG_8000
    ldy #$00
    lda (ptr0),y
    sta dec_bank
    iny
    lda (ptr0),y
    sta dec_src_lo
    iny
    lda (ptr0),y
    sta dec_src_hi
    ; Bytes 3..6 unused in ExGrafix mode (per-tile CHR bank lives in ExRAM)

    ; Load 32-byte (16 top + 16 bot) depth occlusion strip:
    ; 8192 / 32 = 256 frames per bank -> bank = 112 + cur_frame_hi,
    ; offset = $8000 + (cur_frame_lo * 32)
    clc
    lda #112
    adc cur_frame_hi
    ora #$80
    sta MMC5_PRG_8000

    lda cur_frame_lo
    sta ptr0
    lda #0
    sta ptr0+1
    asl ptr0
    rol ptr0+1
    asl ptr0
    rol ptr0+1
    asl ptr0
    rol ptr0+1
    asl ptr0
    rol ptr0+1
    asl ptr0
    rol ptr0+1
    clc
    lda ptr0+1
    adc #$80
    sta ptr0+1

    ldy #$1F
:   lda (ptr0),y
    sta frame_depth_buf,y
    dey
    bpl :-

    ; Record per-frame Battle Creek palette set (0..3) for frames 0..734 (skip Menu Ring >= 768)
    lda cur_frame_hi
    cmp #3
    bcs @skip_pal_set
    lda #($80 | BANK_META1)
    sta MMC5_PRG_8000
    lda #<frame_pal_set
    clc
    adc cur_frame_lo
    sta ptr0
    lda #>frame_pal_set
    adc cur_frame_hi
    sta ptr0+1
    ldy #$00
    lda (ptr0),y
    sta pending_pal_set
@skip_pal_set:

    lda #($80 | BANK_META0)
    sta MMC5_PRG_8000
    rts
.endproc

.proc world_nav_reset
    lda #6                  ; Spawn West Center Yard (node 6) facing East (dir 0) through arch & creek!
    sta cur_node
    lda #0
    sta cur_dir
    sta nav_mode
    sta nav_step
    ; Look up static frame
    lda #($80 | BANK_META0)
    sta MMC5_PRG_8000
    lda cur_node
    asl a
    asl a
    clc
    adc cur_dir
    tax
    lda static_frame_lo,x
    sta cur_frame_lo
    lda static_frame_hi,x
    sta cur_frame_hi
    lda #1
    sta nav_dirty
    rts
.endproc

; Advance 30 FPS world animation / accept Port 1 D-Pad movement when idle
; Uses strictly Port 1 D-Pad (+ optional B+L/R strafe); Zapper handles all aiming!
.proc world_nav_tick
    lda #($80 | BANK_META0)
    sta MMC5_PRG_8000

    lda nav_mode
    bne :+
    jmp @check_dpad
:   cmp #1
    beq @step_walk_fwd
    cmp #2
    beq @step_turn_cw
    cmp #3
    beq @step_turn_ccw
    jmp @step_walk_back

@step_walk_fwd:
    inc nav_step
    lda nav_step
    cmp #3
    bcc @emit_walk_fwd
    ; Arrived at nav_target
    lda nav_target
    sta cur_node
    ; Check Battle Creek weapon pickup at newly reached node!
    ldx cur_node
    lda node_pickup_wpn,x
    cmp #$FF
    bne @do_wpn_pick
    jmp @finish_nav
@do_wpn_pick:
    jsr weapon_select_pickup
    jmp @finish_nav_no_drop
@emit_walk_fwd:
    ; Table index = cur_node*4 + cur_dir, step = nav_step (0..3)
    jsr @calc_node_dir_x
    jmp @pick_walk_frame_by_step

@step_walk_back:
    ; Backpedal uses edge (nav_target, cur_dir) played in reverse steps 2..0
    lda nav_step
    beq @finish_back
    dec nav_step
    lda nav_target
    asl a
    asl a
    clc
    adc cur_dir
    tax
    lda nav_step
    jmp @pick_walk_frame_by_step
@finish_back:
    lda nav_target
    sta cur_node
    jmp @finish_nav

@step_turn_cw:
    inc nav_step
    lda nav_step
    cmp #2
    bcc :+
    lda cur_dir
    clc
    adc #1
    and #3
    sta cur_dir
    jmp @finish_nav
:   jsr @calc_node_dir_x
    lda turn_cw_f1_lo,x
    ldy turn_cw_f1_hi,x
    jmp @set_frame

@step_turn_ccw:
    inc nav_step
    lda nav_step
    cmp #2
    bcc :+
    lda cur_dir
    clc
    adc #3
    and #3
    sta cur_dir
    jmp @finish_nav
:   jsr @calc_node_dir_x
    lda turn_ccw_f1_lo,x
    ldy turn_ccw_f1_hi,x
    jmp @set_frame

@finish_nav:
    jsr check_world_drops
    bmi :+
    jsr weapon_select_pickup
:
@finish_nav_no_drop:
    lda #0
    sta nav_mode
    sta nav_step
    jsr @calc_node_dir_x
    lda static_frame_lo,x
    ldy static_frame_hi,x
    jmp @set_frame

@check_dpad:
    ; D-pad bits: Right=$01, Left=$02, Down=$04, Up=$08, B=$40
    lda pad1
    and #$08                ; Up -> Walk Forward (or ride Battle Creek Air Lift!)
    beq @chk_down
    jsr @calc_node_dir_x
    lda walk_target_tbl,x
    cmp #$FF
    beq @chk_down
    sta nav_target
    lda walk_is_lift,x
    beq @walk_norm
    cmp #1
    bne @walk_jump
    jsr apu_play_air_lift
    jmp @walk_norm
@walk_jump:
    lda #14
    sta wpn_jump_timer
@walk_norm:
    lda #1
    sta nav_mode
    lda #0
    sta nav_step
    lda walk_f0_lo,x
    ldy walk_f0_hi,x
    jmp @set_frame

@chk_down:
    lda pad1
    and #$04                ; Down -> Backpedal (if rear node connects back to cur_node)
    beq @chk_lr
    lda cur_dir
    clc
    adc #2
    and #3
    sta tmp2
    lda cur_node
    asl a
    asl a
    clc
    adc tmp2
    tax
    lda walk_target_tbl,x
    cmp #$FF
    beq @chk_lr
    ldy walk_is_lift,x
    bne @chk_lr             ; Never backpedal down one-way drops, jumps, or air lifts
    ; Verify reverse forward link from back node exists cleanly and is standard ground walk
    sta tmp3
    asl a
    asl a
    clc
    adc cur_dir
    tax
    lda walk_target_tbl,x
    cmp cur_node
    bne @chk_lr
    lda walk_is_lift,x
    bne @chk_lr
    lda tmp3
    sta nav_target
    lda #4
    sta nav_mode
    lda #2
    sta nav_step
    lda walk_f2_lo,x
    ldy walk_f2_hi,x
    jmp @set_frame

@chk_lr:
    ; Left ($02) turns Left (dir+1 -> nav_mode 2 turn_cw); Right ($01) turns Right (dir-1 -> nav_mode 3 turn_ccw)
    lda pad1
    and #$02                ; Left
    beq @chk_right
    lda #2
    sta nav_mode
    lda #0
    sta nav_step
    jsr @calc_node_dir_x
    lda turn_cw_f0_lo,x
    ldy turn_cw_f0_hi,x
    jmp @set_frame

@chk_right:
    lda pad1
    and #$01                ; Right
    beq @no_move
    lda #3
    sta nav_mode
    lda #0
    sta nav_step
    jsr @calc_node_dir_x
    lda turn_ccw_f0_lo,x
    ldy turn_ccw_f0_hi,x
    jmp @set_frame

@no_move:
    rts

@calc_node_dir_x:
    lda cur_node
    asl a
    asl a
    clc
    adc cur_dir
    tax
    rts

@pick_walk_frame_by_step:
    lda nav_step
    cmp #0
    bne :+
    lda walk_f0_lo,x
    ldy walk_f0_hi,x
    jmp @set_frame
:   cmp #1
    bne :+
    lda walk_f1_lo,x
    ldy walk_f1_hi,x
    jmp @set_frame
:   lda walk_f2_lo,x
    ldy walk_f2_hi,x

@set_frame:
    sta cur_frame_lo
    sty cur_frame_hi
    lda #1
    sta nav_dirty
    rts
.endproc
