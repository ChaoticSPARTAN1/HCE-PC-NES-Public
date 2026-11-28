; HaloCE-NES audio driver: 2x pulse + triangle + noise music, APU sfx with channel stealing,
; DMC (1-bit delta) samples. NTSC, MMC3. See driver.inc for the API and docs/AUDIO.md.
;
; Banking: every audio bank (AUDIODATA0..n) starts with an identical "resident" block at
; $C000 (period/vibrato/envelope/instrument tables, sfx + DMC + song tables, sfx streams,
; resident songs), so whichever audio bank R6 holds, the resident data is readable. While a
; DMC sample plays, R6 must stay on the sample's bank (the DMC fetches in the background).
; All shipped songs are resident. A song stored in one bank only (RES_SONG_BANK != $FF) still
; works: R6 is moved to it when no sample plays, otherwise swapped just for the event parsing,
; which can make the DMC fetch one byte from the wrong bank (see docs/AUDIO.md).

.include "driver.inc"
.include "layout.inc"
.ifdef REFERENCE_MENU_AUDIO
.include "menu_stream.inc"
.endif
.ifdef MENU_DMC_TRANSPORT
.include "menu_stream.inc"
.export menu_stream_acquire, menu_stream_release
.endif

.import audio_bank_map                  ; src/gen/audio/audio_data.s (AUDIOCODE)

AUDIO_BANK_SHADOW = $F0         ; engine convention: select value written here before $8000
MMC3_SELECT = $8000
MMC3_DATA   = $8001
R6_SELECT   = $46               ; PRG mode 1 (bit 6) | register 6, CHR A12 inversion 0
SFX_PER_UPDATE = 1              ; queued sfx started per update (bounds the worst case)

; ---------------------------------------------------------------- zero page ($E0-$EF)
a_ptr    = $E0                  ; 2: stream pointer
a_tmp    = $E2
a_shadow = $E3                  ; bank_select_shadow saved on audio_update entry
a_r6     = $E4                  ; audio bank index currently mapped in R6
a_need   = $E5
a_cnt    = $E6
; $E7-$EF free

; ---------------------------------------------------------------- RAM ($0700-$077F)
m_ptr_lo   = $0700              ; [4] music channel stream pointer
m_ptr_hi   = $0704
m_wait     = $0708              ; frames until next event read
m_dur      = $070C              ; current event duration (frames)
m_note     = $0710              ; 0 = rest, else period-table index / noise value+1
m_inst     = $0714              ; instrument index (tables RES_INST_*)
m_noise    = $0718              ; noise: $400E value of the current note
; $0719-$0727 reserved for optional Zapper state (core/zapper.inc)
m_envpos   = $0728              ; index into RES_ENV
m_envtimer = $072C
m_atten    = $0730
m_vibpos   = $0734
m_vibwait  = $0738
m_rep_cnt  = $073C
m_rep_lo   = $0740
m_rep_hi   = $0744
m_active   = $0748
s_prio     = $074C              ; [4] per hardware channel; 0 = no sfx
s_wait     = $0750
s_ptr_lo   = $0754
s_ptr_hi   = $0758
o_vol      = $075C              ; [4] values written to the APU this frame
o_lo       = $0760
o_hi       = $0764
o_lasthi   = $0768              ; last value written to $4003/$4007/$400B
sfx_q      = $076C              ; [4] sfx request ring (main thread writes, NMI reads)
sfx_wi     = $0770
sfx_ri     = $0771
req_song   = $0772              ; $FE = none
req_dmc    = $0773              ; $FF = none
song_bank  = $0774              ; audio bank index of song streams, $FF = resident
dmc_prio   = $0775
song_on    = $0776              ; 0 = music_tick does nothing
; $0778-$0779 reserved for Zapper menu/tick state.
AUDIO_RAM_END = $0777

.segment "AUDIOCODE"

silent_vol: .byte $30, $30, $80, $30

; ---------------------------------------------------------------- public API
music_play:
.ifdef SOURCE_MENU_AUDIO
        .import source_menu_request
        jmp source_menu_request  ; explicit title-only adaptation, no legacy songs
.else
        sta req_song
        rts
.endif

dmc_play:
        sta req_dmc
        rts

sfx_play:                               ; A = id; preserves X, Y (no shared zero page)
        pha
        txa
        pha
        tsx
        lda $0102,x                     ; id
        ldx sfx_wi
        sta sfx_q,x
        inx
        txa
        and #3
        cmp sfx_ri
        beq @full                       ; ring full: drop
        sta sfx_wi
@full:  pla
        tax
        pla
        rts

audio_init:
.ifdef MENU_DMC_TRANSPORT
        lda #0
        sta ms_state
        sta ms_next
        sta ms_next+1
        sta ms_boundary
        sta ms_rate
.endif
        lda AUDIO_BANK_SHADOW
        pha
        lda #$0F
        sta $4015                       ; pulses, triangle, noise on; DMC off
        lda #$40
        sta $4017                       ; 4-step sequence, frame IRQ inhibited
        lda #$00
        sta $4010                       ; DMC: IRQ off, no loop
        lda #$40
        sta $4011                       ; DMC rest level (samples are encoded around 64)
        lda #$08
        sta $4001                       ; sweep off; negate bit avoids the low-note mute
        sta $4005
        lda #$30
        sta $4000
        sta $4004
        sta $400C
        lda #$80
        sta $4008
        lda #$F8
        sta $4003
        sta $4007
        sta $400B
        sta $400F
        lda #0
        ldx #AUDIO_RAM_END - $0700 - 1
@clr:   sta $0700,x
        dex
        bpl @clr
        lda #$FE
        sta req_song
        lda #$FF
        sta req_dmc
        ldx #3
@out:   lda silent_vol,x
        sta o_vol,x
        lda #$FF
        sta o_lasthi,x
        dex
        bpl @out
        lda #0
        sta a_r6
        jsr map_r6
        pla
        sta AUDIO_BANK_SHADOW
        sta MMC3_SELECT
        rts

; ---------------------------------------------------------------- per-NMI update
audio_update:
.ifdef REFERENCE_MENU_AUDIO
        lda ms_state
        cmp #3
        bne :+
        rts                      ; start/stop is publishing reference state
:
.endif
.ifdef MENU_DMC_TRANSPORT
        lda ms_state
        beq @legacy
        cmp #3                   ; main-thread start/stop is publishing state
        beq @stream_done
        lda req_dmc
        cmp #$FF
        bne @preempt
        lda req_song
        cmp #$FE
        bne @preempt
.ifdef SOURCE_MENU_AUDIO
        jmp @legacy              ; fixed SFX tables are safe under arbitrary R6
.else
        lda sfx_wi
        cmp sfx_ri
        beq @stream_done
.endif
@preempt:
        jsr menu_stream_stop     ; IRQ disabled/acked, resident R6 restored first
        jmp @legacy
@stream_done:
        rts                      ; no legacy resident-table reads in arbitrary R6
@legacy:
.endif
        lda AUDIO_BANK_SHADOW
        sta a_shadow
        lda req_song
        cmp #$FE
        beq @nosong
        ldx #$FE
        stx req_song
.ifndef SOURCE_MENU_AUDIO
        jsr start_song
.endif
@nosong:
        ; Busy frame (3+ music channels parse events now)? Then leave sample / sfx requests
        ; queued for one more frame: bounds the worst case at the cost of 16 ms latency.
        lda song_on
        beq @light
        ldx #0
        lda m_wait+0
        cmp #1
        bne :+
        inx
:       lda m_wait+1
        cmp #1
        bne :+
        inx
:       lda m_wait+2
        cmp #1
        bne :+
        inx
:       lda m_wait+3
        cmp #1
        bne :+
        inx
:       cpx #3
        bcs @qdone
@light: lda req_dmc
        bmi @nodmc
        ldx #$FF
        stx req_dmc
        jsr start_dmc
@nodmc:
        lda #SFX_PER_UPDATE
        sta a_cnt
@queue: ldx sfx_ri
        cpx sfx_wi
        beq @qdone
        lda sfx_q,x
        pha
        inx
        txa
        and #3
        sta sfx_ri
        pla
        jsr start_sfx
        dec a_cnt
        bne @queue
@qdone:
        .ifdef SOURCE_EFFECTS_R7
        ; Source cue bytes live in the first audio bank, read through R7.
        ; BANK_A000 publishes $F6 before its mapper write, so restoring that
        ; shadow is safe even when NMI interrupted a main-thread bank switch.
        ; R6 and the hardware DMC reader are never changed here.
        lda $F6
        pha
        lda #$47
        sta AUDIO_BANK_SHADOW
        sta MMC3_SELECT
        lda audio_bank_map
        sta MMC3_DATA
        jsr sfx_tick
        lda #$47
        sta AUDIO_BANK_SHADOW
        sta MMC3_SELECT
        pla
        sta MMC3_DATA
        .else
        jsr sfx_tick                    ; first: a finished sfx hands the channel back this frame
        .endif
.ifdef REFERENCE_MENU_AUDIO
        .import reference_menu_tick
        jsr reference_menu_tick
.endif
.ifndef SOURCE_MENU_AUDIO
        jsr music_tick
.endif
        ; ---- APU register writes (pulse/triangle high byte only when it changes)
        lda o_vol+0
        sta $4000
        lda o_lo+0
        sta $4002
        lda o_hi+0
        cmp o_lasthi+0
        beq :+
        sta o_lasthi+0
        sta $4003
:       lda o_vol+1
        sta $4004
        lda o_lo+1
        sta $4006
        lda o_hi+1
        cmp o_lasthi+1
        beq :+
        sta o_lasthi+1
        sta $4007
:       lda o_vol+2
        sta $4008
        lda o_lo+2
        sta $400A
        lda o_hi+2
        cmp o_lasthi+2
        beq :+
        sta o_lasthi+2
        sta $400B
:       lda o_vol+3
        sta $400C
        lda o_lo+3
        sta $400E
.ifdef REFERENCE_MENU_AUDIO
        lda o_hi+3
        cmp o_lasthi+3
        beq :+
        sta o_lasthi+3
        sta $400F
:
.endif
        lda a_shadow                    ; restore the interrupted code's select value
        sta AUDIO_BANK_SHADOW
        sta MMC3_SELECT
.export audio_update_return
audio_update_return:
        rts

.ifdef MENU_DMC_TRANSPORT
; Setup runs under ms_state=3, so NMI cannot touch partially acquired state.
; This transport takes the entire legacy music lifetime, not Zapper/music RAM.
menu_stream_acquire:                 ; preserves X/Y
        lda #0
        sta song_on
        sta sfx_wi
        sta sfx_ri
        sta s_prio+0
        sta s_prio+1
        sta s_prio+2
        sta s_prio+3
        lda #$30
        sta $4000
        sta $4004
        sta $400C
        sta o_vol+0
        sta o_vol+1
        sta o_vol+3
        lda #$80
        sta $4008
        sta o_vol+2
        lda #$FE
        sta req_song
        lda #$FF
        sta req_dmc
        rts
menu_stream_release:
        lda a_r6
        jmp map_r6
.endif

; A = audio bank index -> R6. Preserves Y.
.ifdef REFERENCE_MENU_AUDIO
.export map_r6
.assert m_ptr_lo = $0700 .and m_envpos = $0728 .and song_bank = $0774, error, "Reference music RAM layout changed"
.endif
map_r6:
        tax
        lda audio_bank_map,x
        ldx #R6_SELECT
        stx AUDIO_BANK_SHADOW
        stx MMC3_SELECT
        sta MMC3_DATA
        rts

; ---------------------------------------------------------------- requests
.ifndef SOURCE_MENU_AUDIO
start_song:                             ; A = id or $FF
        ldx #3
        cmp #$FF
        bne @play
        lda #0
        sta song_on
@stop:  sta m_active,x
        sta m_note,x
        ldy s_prio,x
        bne :+                          ; an sfx owns the channel; it silences on its end
        lda silent_vol,x
        sta o_vol,x
        lda #0
:       dex
        bpl @stop
        rts
@play:  tay
        lda #1
        sta song_on
        lda RES_SONG_BANK,y
        sta song_bank
        tya
        asl
        asl
        tay
        ldx #0
@ch:    lda RES_SONG_LO,y
        sta m_ptr_lo,x
        lda RES_SONG_HI,y
        sta m_ptr_hi,x
        lda #1
        sta m_active,x
        sta m_wait,x
        sta m_dur,x
        lda #2
        sta m_wait,x                    ; first events are parsed next frame (spreads the cost)
        lda #0
        sta m_note,x
        sta m_inst,x
        sta m_atten,x
        sta m_rep_cnt,x
        iny
        inx
        cpx #4
        bne @ch
        rts

.endif
start_dmc:                              ; A = sample id
        tay
        lda $4015
        and #$10
        beq @free
        lda RES_DMC_PRIO,y
        cmp dmc_prio
        bcc @done                       ; lower priority than the playing sample
@free:  lda RES_DMC_PRIO,y
        sta dmc_prio
        lda #$0F
        sta $4015                       ; stop the current sample (bytes remaining = 0)
        lda RES_DMC_BANK,y
        sta a_r6
        jsr map_r6                      ; resident tables stay visible in every audio bank
        lda RES_DMC_RATE,y
        sta $4010
        lda #$40
        sta $4011
        lda RES_DMC_ADDR,y
        sta $4012
        lda RES_DMC_LEN,y
        sta $4013
        lda #$1F
        sta $4015
@done:  rts

start_sfx:                              ; A = sfx id
        tay
        lda RES_SFX_CHAN,y
        pha
        and #3
        tax
        lda RES_SFX_PRIO,y
        cmp s_prio,x
        bcc @reject
        sta s_prio,x
        lda RES_SFX_LO,y
        sta s_ptr_lo,x
        lda RES_SFX_HI,y
        sta s_ptr_hi,x
        lda #1
        sta s_wait,x
        lda #$FF
        sta o_lasthi,x                  ; clean attack: rewrite the high period byte
        pla
        bpl @done
        iny                             ; linked: also start the next sfx id
        tya
        jmp start_sfx
@reject:
        pla
@done:  rts

; ---------------------------------------------------------------- sfx
; Records are (frames, reg0, lo, hi); frames = 0 ends. Values go straight into o_*;
; music_tick leaves o_* of a channel alone while its sfx slot is busy.
sfx_tick:
        lda s_prio
        ora s_prio+1
        ora s_prio+2
        ora s_prio+3
        bne :+
        rts
:       ldx #3
@slot:  lda s_prio,x
        beq @next
        dec s_wait,x
        bne @next
        lda s_ptr_lo,x
        sta a_ptr
        lda s_ptr_hi,x
        sta a_ptr+1
        ldy #0
        lda (a_ptr),y
        beq @end
        sta s_wait,x
        iny
        lda (a_ptr),y
        sta o_vol,x
        iny
        lda (a_ptr),y
        sta o_lo,x
        iny
        lda (a_ptr),y
        sta o_hi,x
        lda a_ptr
        clc
        adc #4
        sta s_ptr_lo,x
        bcc @next
        inc s_ptr_hi,x
@next:  dex
        bpl @slot
        rts
@end:   lda #0
        sta s_prio,x
        lda silent_vol,x                ; music takes over again next frame
        sta o_vol,x
        lda #$FF
        sta o_lasthi,x
        bne @next

.ifndef SOURCE_MENU_AUDIO
; ---------------------------------------------------------------- music
; Per-channel processing is unrolled (fixed channel index, specialised per channel type).

.macro DEC_WAIT ch
.local skip
        lda m_active+ch
        beq skip
        dec m_wait+ch
        bne skip
        inc a_need
skip:
.endmacro

.macro DEC_READ ch
.local skip
        lda m_active+ch
        beq skip
        dec m_wait+ch
        bne skip
        ldx #ch
        jsr read_events
skip:
.endmacro

.macro READ_WAIT ch
.local skip
        lda m_active+ch
        beq skip
        lda m_wait+ch
        bne skip
        ldx #ch
        jsr read_events
skip:
.endmacro

; envelope step; leaves (volume - attenuation, clamped) in A
.macro ENVELOPE ch
.local env, ok
        dec m_envtimer+ch
        bne env
        ldy m_inst+ch
        lda RES_INST_SPD,y
        sta m_envtimer+ch
        ldy m_envpos+ch
        lda RES_ENV+1,y
        cmp #$FF
        beq env
        inc m_envpos+ch
env:    ldy m_envpos+ch
        lda RES_ENV,y
        sec
        sbc m_atten+ch
        bcs ok
        lda #0
ok:
.endmacro

; period of m_note+ch (+ vibrato) -> o_lo/o_hi
.macro PERIOD ch
.local plain, vib, run, neg, done
        ldy m_inst+ch
        lda RES_INST_VIBDEP,y
        ldy m_note+ch
        cmp #0
        bne vib
plain:  lda RES_PERIOD_LO,y
        sta o_lo+ch
        lda RES_PERIOD_HI,y
        sta o_hi+ch
        jmp done
vib:    ldx m_vibwait+ch
        beq run
        dec m_vibwait+ch
        jmp plain
run:    sta a_tmp
        lda m_vibpos+ch
        clc
        adc #1
        and #$0F
        sta m_vibpos+ch
        ora a_tmp
        tax
        lda RES_VIB,x                   ; signed offset
        bmi neg
        clc
        adc RES_PERIOD_LO,y
        sta o_lo+ch
        lda RES_PERIOD_HI,y
        adc #0
        sta o_hi+ch
        jmp done
neg:    clc
        adc RES_PERIOD_LO,y
        sta o_lo+ch
        lda RES_PERIOD_HI,y
        adc #$FF
        sta o_hi+ch
done:
.endmacro

.macro PROC_PULSE ch
.local play, done
        lda s_prio+ch
        beq :+
        jmp done                        ; channel stolen by an sfx
:       lda m_note+ch
        bne play
        lda #$30
        sta o_vol+ch
        jmp done
play:   ENVELOPE ch
        ldy m_inst+ch
        ora RES_INST_DUTY,y
        sta o_vol+ch
        PERIOD ch
done:
.endmacro

music_tick:
        lda song_on
        bne :+
        rts
:       lda song_bank                   ; can the song streams be read in place?
        bmi mt_direct                   ; resident
        cmp a_r6
        beq mt_direct
        lda $4015
        and #$10
        bne mt_grouped                  ; a sample from another bank is playing
        lda song_bank                   ; no sample playing: just move R6
        sta a_r6
        jsr map_r6
mt_direct:
        DEC_READ 0
        DEC_READ 1
        DEC_READ 2
        DEC_READ 3
        jmp mt_process
mt_grouped:                             ; swap R6 briefly, only for the event parsing
        lda #0
        sta a_need
        DEC_WAIT 0
        DEC_WAIT 1
        DEC_WAIT 2
        DEC_WAIT 3
        lda a_need
        beq mt_process
        lda song_bank
        jsr map_r6
        jsr read_all
        lda a_r6
        jsr map_r6
mt_process:
        PROC_PULSE 0
        PROC_PULSE 1
        ; triangle
        lda s_prio+2
        beq :+
        jmp mt_tdone
:       lda m_note+2
        bne mt_tplay
mt_tsil:
        lda #$80
        sta o_vol+2
        jmp mt_tdone
mt_tplay:
        ENVELOPE 2
        tax
        beq mt_tsil
        lda #$FF
        sta o_vol+2
        PERIOD 2
mt_tdone:
        ; noise
        lda s_prio+3
        beq :+
        jmp mt_ndone
:       lda m_note+3
        bne mt_nplay
        lda #$30
        sta o_vol+3
        jmp mt_ndone
mt_nplay:
        ENVELOPE 3
        ora #$30
        sta o_vol+3
        lda m_noise
        sta o_lo+3
mt_ndone:
        rts

read_all:
        READ_WAIT 0
        READ_WAIT 1
        READ_WAIT 2
        READ_WAIT 3
        rts

; X = channel. Parses commands until a note / rest / tie, which sets m_wait.
; Stream bytes: $00 rest, $01-$5F note, $60 tie, $80-$BF duration-1, $C0-$DF instrument,
; $E0-$EF attenuation, $FC n repeat-start, $FD repeat-end, $FE lo hi jump, $FF end.
read_events:
        lda m_ptr_lo,x
        sta a_ptr
        lda m_ptr_hi,x
        sta a_ptr+1
        ldy #0
@loop:  lda (a_ptr),y
        iny
        cmp #$60
        bcs @cmd
        sta m_note,x                    ; note or rest
        cmp #0
        beq @hold
        sty a_tmp
        cpx #3
        bne @tonal
        tay
        lda RES_NOISE,y                 ; noise: $400E value
        sta m_noise
@tonal: ldy m_inst,x                    ; note-on: restart envelope and vibrato
        lda RES_INST_ENV,y
        sta m_envpos,x
        lda RES_INST_SPD1,y             ; speed+1: first envelope value lasts a full step
        sta m_envtimer,x
        lda RES_INST_VIBDLY,y
        sta m_vibwait,x
        lda #0
        sta m_vibpos,x
        ldy a_tmp
@hold:  lda m_dur,x
        sta m_wait,x
        tya
        clc
        adc a_ptr
        sta m_ptr_lo,x
        lda a_ptr+1
        adc #0
        sta m_ptr_hi,x
        rts
@cmd:   beq @hold                       ; $60 tie
        cmp #$C0
        bcs @c2
        and #$3F                        ; duration (carry clear)
        adc #1
        sta m_dur,x
        bcc @loop
@c2:    cmp #$E0
        bcs @c3
        and #$1F                        ; instrument (applies from the next note)
        sta m_inst,x
        jmp @loop
@c3:    cmp #$F0
        bcs @c4
        and #$0F
        sta m_atten,x
        jmp @loop
@c4:    cmp #$FC
        beq @repstart
        cmp #$FD
        beq @repend
        cmp #$FE
        beq @jump
        lda #0                          ; $FF: channel ends
        sta m_active,x
        sta m_note,x
        lda m_active
        ora m_active+1
        ora m_active+2
        ora m_active+3
        bne :+
        sta song_on                     ; last channel: process still silences this frame
:       rts
@repstart:
        lda (a_ptr),y
        iny
        sta m_rep_cnt,x
        tya
        clc
        adc a_ptr
        sta m_rep_lo,x
        lda a_ptr+1
        adc #0
        sta m_rep_hi,x
        jmp @loop
@repend:
        dec m_rep_cnt,x
        beq @loopj
        lda m_rep_lo,x
        sta a_ptr
        lda m_rep_hi,x
        sta a_ptr+1
        ldy #0
@loopj: jmp @loop
@jump:  lda (a_ptr),y
        pha
        iny
        lda (a_ptr),y
        sta a_ptr+1
        pla
        sta a_ptr
        ldy #0
        jmp @loop
.endif ; legacy sequencer is absent from source-menu output
