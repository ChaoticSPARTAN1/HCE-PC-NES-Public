; Native integration of stable main-lane yaw sampling (f464e8f).
.ifdef TERRAIN_GAME
; Human yaw runs on controller samples, independent of capped world ticks.
.include "defs.inc"
.macro LOOK_JNE target
        beq :+
        jmp target
:
.endmacro
.macro LOOK_JEQ target
        bne :+
        jmp target
:
.endmacro
.include "../game/game.inc"
.import a_turn,a_zoom,cfg_controls,cfg_sens,snes_pad,zoom_shift
.export look_sample,look_apply,look_sample_done

.segment "BSS2"
look_yaw_lo: .res 2
.segment "BSS2"
look_yaw_hi: .res 2
.export look_yaw_lo,look_yaw_hi

.segment "CODE"
; Called only after the live NMI's DMC-safe controller read. IRQs remain live;
; their handlers do not use the switchable program bank or this scratch.
look_sample:
        lda ppu_mode
        beq @done
        lda cur_bank_a000
        pha
        BANK_A000 #3
        jsr look_sample_banked
        lda #PRG_MODE|R_PRG_A000
        sta bank_select_shadow
        sta MMC3_SELECT
        pla
        sta cur_bank_a000
        sta MMC3_DATA
@done:
look_sample_done:
        rts

; Main owns actor/camera state. Retry if an NMI updated either desired yaw
; during this two-player snapshot; the renderer never sees half an angle.
look_apply:
@retry: lda nmi_count
        pha
        ldx #1
@player:
        lda a_flags,x
        and #AF_ALIVE|AF_HUMAN
        cmp #AF_ALIVE|AF_HUMAN
        bne @next
        lda a_tmr,x
        bpl @next
        lda look_yaw_lo,x
        sta a_angf,x
        lda look_yaw_hi,x
        sta a_ang,x
@next:  dex
        bpl @player
        pla
        cmp nmi_count
        bne @retry
        rts

.segment "BANK03"
look_sample_banked:
        ldx #1
@player:
        lda a_flags,x
        and #AF_ALIVE|AF_HUMAN
        cmp #AF_ALIVE|AF_HUMAN
        beq @alive
        lda #0
        sta a_tmr,x
        sta a_turn,x
        jmp @next
@alive: lda a_tmr,x
        bmi @input
        lda a_angf,x
        sta look_yaw_lo,x
        lda a_ang,x
        sta look_yaw_hi,x
        lda #$80
        sta a_tmr,x
@input: lda pad_held,x
        and #BTN_SELECT
        LOOK_JNE @stop
        lda snes_pad,x
        bne @alternate
        txa
        asl a
        tay
        lda cfg_controls,y
        and #1
        bne @alternate
        lda pad_held,x
        and #BTN_B           ; normal NES strafe modifier
        LOOK_JNE @stop
        beq @direction
@alternate:
        lda pad_held,x
        and #BTN_A           ; southpaw A / physical SNES B
        LOOK_JNE @stop
@direction:
        lda pad_held,x
        and #BTN_LEFT|BTN_RIGHT
        LOOK_JEQ @stop
        cmp #BTN_LEFT|BTN_RIGHT
        LOOK_JEQ @stop
        cmp #BTN_LEFT
        lda #0
        bcc :+
        lda #$40
:       sta nmi_tmp          ; direction in bit 6
        eor a_tmr,x
        and #$40
        beq @held
        lda nmi_tmp          ; reversal restarts acceleration
        ora #$80
        sta a_tmr,x
@held:  lda a_tmr,x
        and #$1F
        lsr a
        lsr a
        lsr a                ; 0,8,16,24 samples => four stages
        sta nmi_tmp+1
        lda a_tmr,x
        and #$1F
        cmp #24
        bcs @rate
        inc a_tmr,x
@rate:  txa
        asl a
        tay
        lda cfg_sens,y
        bne :+
        lda #3
:       cmp #11
        bcc :+
        lda #10
:       sec
        sbc #1
        asl a
        asl a
        ora nmi_tmp+1
        tay
        lda look_rates,y
        bit nmi_tmp          ; bit 6 is the negative direction
        bvc :+
        eor #$FF
        clc
        adc #1
:       sta a_turn,x         ; signed velocity in units per 30 Hz
        sta nmi_tmp+2
        lda #0
        sta nmi_tmp+1
        ldy a_zoom,x
        lda zoom_shift,y
        tay
        iny                  ; 30 Hz velocity -> 60 Hz sample
@shift: lda nmi_tmp+2
        cmp #$80
        ror nmi_tmp+2
        ror nmi_tmp+1
        dey
        bne @shift
        lda look_yaw_lo,x
        clc
        adc nmi_tmp+1
        sta look_yaw_lo,x
        lda look_yaw_hi,x
        adc nmi_tmp+2
        sta look_yaw_hi,x
        jmp @next
@stop:  lda #$80
        sta a_tmr,x
        lda #0
        sta a_turn,x
@next:  dex
        bmi @done
        jmp @player
@done:  rts

; Rounded 40/60/80/100 percent of each profile's maximum, minimum one.
; Default 3 rises 1 -> 2 -> 2 -> 3 over 0.4 seconds, then stays constant.
look_rates:
        .byte 1,1,1,1, 1,1,2,2, 1,2,2,3, 2,2,3,4, 2,3,4,5
        .byte 2,4,5,6, 3,4,6,7, 3,5,6,8, 4,5,7,9, 4,6,8,10

; Cold match/resume CHR setup frees resident space for the yaw bridge.
.import disp_chr,job_chr,disp_sp,job_sp
.importzp mode
.include "engine.inc"
.include "sprites.inc"
.export display_chr_setup
.segment "BANK00"
display_chr_setup:
        ; CHR: HUD font, combo tiles, sprite banks
        lda #CHR_HUD
        sta disp_chr+0
        sta job_chr+0
        lda #CHR_HUD+2
        sta disp_chr+1
        sta job_chr+1
        lda #CHR_COMBO
        sta disp_chr+2
        sta job_chr+2
        lda #CHR_COMBO+2
        sta disp_chr+3
        sta job_chr+3
        lda #ACTOR_PAGE
        sta disp_sp
        sta job_sp
        lda #FX_PAGE
        sta disp_sp+1
        sta job_sp+1
        lda #PICKUP_PAGE
        sta disp_chr+5
        sta job_chr+5
        sta disp_chr+7
        sta job_chr+7
        sta disp_chr+6
        sta job_chr+6
        lda mode
        cmp #2
        beq :+
        lda #186-35          ; single view: R3 switch IRQ latch (no switch: near the bottom)
        sta disp_chr+7
        sta job_chr+7
:
        rts

.endif
