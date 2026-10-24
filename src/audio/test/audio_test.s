; Standalone audio test ROM (MMC3, 512 KB PRG, 8 KB CHR-RAM).
; Plays the songs, cycles every APU sfx and DMC sample from a script, and stresses the
; bank-select shadow convention (main loop keeps switching R7 while NMIs run the driver).
; Controller: any button switches to manual mode; Start = next song, A = next DMC sample,
; B = next sfx, Select = stop music.
; Backdrop colour: script step (auto) / blue (manual) / red (R7 corruption detected).

.include "driver.inc"
.include "ids.inc"

bank_select_shadow = $F0
nmi_count  = $F1
pad        = $F2
pad_prev   = $F3
r7_toggle  = $F4
color      = $F5
manual     = $F6
song_sel   = $F7
dmc_sel    = $F8
sfx_sel    = $F9
s_ptr      = $FA        ; 2
s_wait     = $FC        ; 2 (16-bit frames to next script event)
pressed    = $FE

; status block for the Mesen test (tools/audio_test.lua)
st_magic   = $0300      ; "AUD!"
st_frames  = $0304      ; 2: NMI count
st_main    = $0306      ; 2: main-loop iterations
st_r7err   = $0308      ; R7 / shadow corruption count
st_brk     = $0309      ; IRQ/BRK count
st_loops   = $030A      ; completed script passes
st_events  = $030B      ; script events executed (wraps)
st_dmc     = $030C      ; dmc_play calls (wraps)
st_sfx     = $030D      ; sfx_play calls (wraps)

CMD_MUSIC = 0
CMD_SFX   = 1
CMD_DMC   = 2
CMD_LOOP  = 3

.macro EV wait, cmd, arg
        .word wait
        .byte cmd, arg
.endmacro

.segment "HEADER"
        .byte "NES", $1A
        .byte 32                ; 32 x 16 KB PRG
        .byte 0                 ; CHR-RAM
        .byte $40               ; mapper 4, horizontal mirroring
        .byte $00
        .res 8, 0

; R7 signature banks for the shadow stress test
.segment "SIG60"
        .byte "BANK60"
.segment "SIG61"
        .byte "BANK61"

.segment "CODE"

reset:
        sei
        cld
        ldx #$FF
        txs
        lda #0
        sta $2000
        sta $2001
        lda #$40
        sta $4017
        lda #0
        sta $4010
        bit $2002
@vb1:   bit $2002
        bpl @vb1
        lda #0
        tax
@clr:   sta $00,x
        sta $0200,x
        sta $0300,x
        sta $0400,x
        sta $0500,x
        sta $0600,x
        sta $0700,x
        inx
        bne @clr
@vb2:   bit $2002
        bpl @vb2
        ; MMC3: PRG mode 1, fixed CHR, IRQ off, PRG-RAM on
        ldx #0
@mmc:   txa
        ora #$40
        sta bank_select_shadow
        sta $8000
        lda mmc3_init,x
        sta $8001
        inx
        cpx #8
        bne @mmc
        lda #0
        sta $A000
        lda #$80
        sta $A001
        sta $E000
        jsr audio_init
        lda #'A'
        sta st_magic
        lda #'U'
        sta st_magic+1
        lda #'D'
        sta st_magic+2
        lda #'!'
        sta st_magic+3
        lda #<script
        sta s_ptr
        lda #>script
        sta s_ptr+1
        lda #1
        sta s_wait
        lda #0
        sta s_wait+1
        lda #$80
        sta $2000                       ; NMI on, rendering stays off

main:   lda nmi_count
@wait:  ; stress: keep switching R7 between banks 60/61 and verify the window
        inc st_main
        bne :+
        inc st_main+1
:       lda r7_toggle
        eor #1
        sta r7_toggle
        ldx #$47                        ; R7 select (PRG mode 1)
        stx bank_select_shadow
        stx $8000
        ora #60
        sta $8001
        and #1
        tax
        lda $A005                       ; '0' or '1'
        cmp sig_digit,x
        beq :+
        inc st_r7err
:       lda nmi_count
        cmp last_nmi
        beq @wait
        sta last_nmi
        jsr frame
        jmp main

sig_digit: .byte "01"

frame:
        jsr read_pad
        lda pad
        beq @auto
        lda #1
        sta manual
@auto:  lda manual
        bne @manual
        jsr run_script
        jmp @color
@manual:
        lda pad
        eor pad_prev
        and pad
        sta pressed
        lda pressed
        and #$10                        ; Start
        beq :+
        inc song_sel
        lda song_sel
        cmp #3
        bcc @sok
        lda #0
        sta song_sel
@sok:   jsr music_play
:       lda pressed
        and #$80                        ; A
        beq :+
        lda dmc_sel
        jsr dmc_play
        inc dmc_sel
        lda dmc_sel
        cmp #DMC_COUNT
        bcc :+
        lda #0
        sta dmc_sel
:       lda pressed
        and #$40                        ; B
        beq :+
        lda sfx_sel
        jsr sfx_play
        inc sfx_sel
        lda sfx_sel
        cmp #SFX_COUNT
        bcc :+
        lda #0
        sta sfx_sel
:       lda pressed
        and #$20                        ; Select
        beq :+
        lda #SONG_STOP
        jsr music_play
:       lda pad
        sta pad_prev
        lda #$12
        sta color
        rts
@color: lda st_r7err
        beq :+
        lda #$16
        sta color
        rts
:       lda st_events
        and #$0F
        ora #$10
        sta color
        rts

read_pad:                               ; DMC-safe: read until two reads agree
@again: jsr read_once
        lda pad
        pha
        jsr read_once
        pla
        cmp pad
        bne @again
        rts
read_once:
        lda #1
        sta $4016
        lda #0
        sta $4016
        ldx #8
@b:     lda $4016
        lsr
        rol pad
        dex
        bne @b
        rts

run_script:
        lda s_wait
        bne @dec
        lda s_wait+1
        beq @event
        dec s_wait+1
@dec:   dec s_wait
        lda s_wait
        ora s_wait+1
        beq @event
        rts
@event: ldy #0
        lda (s_ptr),y
        sta s_wait
        iny
        lda (s_ptr),y
        sta s_wait+1
        iny
        lda (s_ptr),y
        tax
        iny
        lda (s_ptr),y
        inc st_events
        cpx #CMD_MUSIC
        bne :+
        jsr music_play
        jmp @adv
:       cpx #CMD_SFX
        bne :+
        jsr sfx_play
        inc st_sfx
        jmp @adv
:       cpx #CMD_DMC
        bne :+
        jsr dmc_play
        inc st_dmc
        jmp @adv
:       inc st_loops                    ; CMD_LOOP
        lda #<script
        sta s_ptr
        lda #>script
        sta s_ptr+1
        jmp @chk
@adv:   lda s_ptr
        clc
        adc #4
        sta s_ptr
        bcc @chk
        inc s_ptr+1
@chk:   lda s_wait                      ; zero wait: run the next event this frame too
        ora s_wait+1
        beq @event
        rts

nmi:
        pha
        txa
        pha
        tya
        pha
        bit $2002
        lda #$3F
        sta $2006
        lda #$00
        sta $2006
        lda color
        sta $2007
        lda #$3F
        sta $2006
        lda #$00
        sta $2006                       ; rendering off: backdrop shows $3F00
.export nmi_audio, nmi_after_audio
nmi_audio:
        jsr audio_update
nmi_after_audio:
        inc nmi_count
        inc st_frames
        bne :+
        inc st_frames+1
:       pla
        tay
        pla
        tax
        pla
        rti

irq:
        inc st_brk
        rti

mmc3_init: .byte 0, 2, 4, 5, 6, 7, 0, 61     ; R0-R5 CHR (RAM, ignored), R6 (audio sets), R7

; ---------------------------------------------------------------- script (wait frames before next)
script:
        EV 240, CMD_MUSIC, SONG_MENU
        EV 30,  CMD_SFX, SFX_NAV
        EV 30,  CMD_SFX, SFX_NAV
        EV 30,  CMD_SFX, SFX_CONFIRM
        EV 30,  CMD_SFX, SFX_NAV
        EV 1500, CMD_SFX, SFX_BACK
        ; samples while the menu song (bank 0) plays: exercises the R6 swap path
        EV 60,  CMD_DMC, DMC_SLAYER
        EV 70,  CMD_DMC, DMC_AR
        EV 8,   CMD_DMC, DMC_AR
        EV 8,   CMD_DMC, DMC_AR
        EV 60,  CMD_DMC, DMC_CTF
        EV 100, CMD_DMC, DMC_PISTOL
        EV 1500, CMD_SFX, SFX_CONFIRM     ; menu song loops (59.5 s) before the switch
        EV 60,  CMD_MUSIC, SONG_AMBIENT
.repeat DMC_COUNT, I
        EV 50,  CMD_DMC, I
        EV 30,  CMD_SFX, I .mod SFX_COUNT
.endrepeat
        EV 10,  CMD_SFX, SFX_SHIELD_DEPLETED
        EV 60,  CMD_SFX, SFX_SHIELD_CHARGE
        EV 193, CMD_MUSIC, SONG_POSTGAME
        ; worst-case stack-up: an sfx + a sample requested for the NMI in which all four
        ; channels of the postgame cue parse their final chord (song start + 1 + 24*8 frames)
        EV 0,   CMD_SFX, SFX_CONFIRM
        EV 287, CMD_DMC, DMC_FRAG_EXPL
        EV 480, CMD_DMC, DMC_GAME_OVER
        EV 0,   CMD_MUSIC, SONG_STOP
        ; burst: more sfx than the queue holds in one frame, plus a sample storm
.repeat 10, I
        EV 0,   CMD_SFX, I .mod SFX_COUNT
.endrepeat
        EV 7,   CMD_DMC, DMC_AR
.repeat 12, I
        EV 7,   CMD_DMC, DMC_AR
.endrepeat
        EV 3,   CMD_DMC, DMC_PLASMA_RIFLE
        EV 3,   CMD_DMC, DMC_PLASMA_PISTOL
        EV 3,   CMD_DMC, DMC_FRAG_EXPL
        EV 120, CMD_DMC, DMC_NEEDLER
        EV 1,   CMD_LOOP, 0

.segment "BSS"
last_nmi: .res 1

.segment "VECTORS"
        .word nmi, reset, irq
