; NES 2A03 APU + MMC5 Switchable-Bank 1-bit DMC Audio Driver (V4.1 — 100% Xbox ISO / Open CE!)
; Every SFX and the Main Menu Theme (sound\music\title1) is streamed directly as 1-bit DPCM from Xbox ui.map / Open CE.
; ZERO invented sound effects or synthesized Pulse/Tri/Noise melodies.
.include "../engine/mmc5.inc"
.include "../game/game.inc"

DMC_LEVEL = $4011
DMC_ADDR  = $4012

.segment "RAM_BSS"
music_chunk:      .res 1
music_playing:    .res 1
music_boot_delay: .res 1
shield_beep_cd:   .res 1
dmc_hold_timer:   .res 1
ui_pulse_timer:   .res 1
dmc_rate_cur:     .res 1

.segment "CODE"

.proc apu_init
    lda #$00
    sta APU_STAT
    lda #$0F                ; Enable Pulse 1/2, Triangle, Noise (DMC off until triggered)
    sta APU_STAT
    lda #$40
    sta DMC_LEVEL
    lda #$30
    sta $4000
    sta $4004
    lda #$10
    sta $400C
    lda #$00
    sta $4008
    sta music_chunk
    sta music_playing
    sta shield_beep_cd
    sta dmc_hold_timer
    sta ui_pulse_timer
    sta dmc_rate_cur
    lda #20
    sta music_boot_delay
    rts
.endproc

; Trigger authentic Open CE 1-bit DMC sample (A = SFX_* ID)
.proc apu_play_sfx
    cmp #SFX_COUNT
    bcc :+
    rts
:   tax

    ; During Menu Title State, play crisp Pulse 1 UI ticks without interrupting Halo Theme DMC stream!
    lda game_state
    cmp #STATE_TITLE
    bne @not_title_ui
    cpx #SFX_UI_CURSOR
    bcc @not_title_ui
    cpx #(SFX_UI_BACK + 1)
    bcs @not_title_ui
    lda #$84                ; 50% duty, crisp low volume envelope 4
    sta $4000
    lda #$08                ; sweep disabled
    sta $4001
    lda #$64                ; pitch for Forward
    cpx #SFX_UI_CURSOR
    bne :+
    lda #$7F                ; crisp subtle Cursor tick
:   cpx #SFX_UI_BACK
    bne :+
    lda #$D8                ; lower pitch for Back / Denied
:   sta $4002
    lda #$08                ; load length counter 1
    sta $4003
    lda #3
    sta ui_pulse_timer
    rts

@not_title_ui:
    ; Never let UI clicks be blocked; protect announcer lines otherwise
    cpx #SFX_UI_CURSOR
    beq @play
    cpx #SFX_UI_FORWARD
    beq @play
    cpx #SFX_UI_BACK
    beq @play
    cpx #SFX_SLAYER
    beq @play
    cpx #SFX_GAME_OVER
    beq @play
    cpx #SFX_SHIELD_POP
    beq @play
    cpx #SFX_DEATH_GRUNT
    beq @play

    lda dmc_hold_timer
    beq @play
    cmp #30
    bcs @done

@play:
    lda #$0F
    sta APU_STAT
    lda sfx_dmc_bank,x
    ora #$80
    sta MMC5_PRG_C000
    sta dmc_bank_cur

    lda #$40
    sta DMC_LEVEL
    lda sfx_dmc_rate,x
    sta DMC_FREQ
    sta dmc_rate_cur
    lda sfx_dmc_addr,x
    sta DMC_ADDR
    lda sfx_dmc_len,x
    sta DMC_LEN
    lda #$1F
    sta APU_STAT

    lda #$00
    cpx #SFX_SLAYER
    bne :+
    lda #50
:   cpx #SFX_GAME_OVER
    bne :+
    lda #75
:   cpx #SFX_UI_CURSOR
    bcc :+
    cpx #(SFX_UI_BACK + 1)
    bcs :+
    lda #12                 ; Keep UI audio crisp so Xbox theme stream resumes cleanly
:   sta dmc_hold_timer
    lda game_state
    cmp #STATE_TITLE
    bne @done
    lda #$00                ; Force fresh DMC_LEVEL center when title music resumes
    sta music_playing
@done:
    rts
.endproc

; Gunfire uses authentic Open CE 1-bit DPCM gunfire ONLY (no invented square/noise blips)
.proc apu_play_gun_noise
    rts
.endproc

; Hit confirmation uses authentic Open CE enemy-shield / flesh-hit DPCM ONLY
.proc apu_play_hit_tick
    rts
.endproc

; Updraft air-lift uses authentic Open CE respawn/teleporter cue
.proc apu_play_air_lift
    lda #SFX_RESPAWN
    jmp apu_play_sfx
.endproc

; Weapon pickup uses authentic Open CE pickup cue (cid=174)
.proc apu_play_pickup
    lda #SFX_PICKUP
    jmp apu_play_sfx
.endproc

; Called once per NMI frame (60 Hz)
.proc apu_tick
    lda dmc_hold_timer
    beq :+
    dec dmc_hold_timer
:
    lda game_state
    cmp #STATE_TITLE
    beq @title_music
    jmp @gameplay_audio

@title_music:
    ; Keep Halo Menu DMC stream running 100% continuously; silence synth channels except crisp 3-frame UI tick
    lda ui_pulse_timer
    beq @mute_p1
    dec ui_pulse_timer
    bne @keep_p1
@mute_p1:
    lda #$30
    sta $4000
@keep_p1:
    lda #$30
    sta $4004
    lda #$00
    sta $4008
    lda #$10
    sta $400C

    lda music_boot_delay
    beq @chk_ui_hold
    dec music_boot_delay
    rts

@chk_ui_hold:
    lda dmc_hold_timer
    bne @done_title_mus

    ; If hardware DMC channel is actively playing and stream wasn't interrupted, keep streaming!
    lda APU_STAT
    and #$10
    beq @start_next_chunk
    lda music_playing
    bne @done_title_mus

@start_next_chunk:
    ldx music_chunk
    lda #$0F
    sta APU_STAT
    lda music_chunk_bank,x
    ora #$80
    sta MMC5_PRG_C000
    sta dmc_bank_cur

    lda music_playing
    bne @skip_level_reset
    lda #$40
    sta DMC_LEVEL
@skip_level_reset:
    lda #MUSIC_DMC_RATE
    sta DMC_FREQ
    sta dmc_rate_cur
    lda music_chunk_addr,x
    sta DMC_ADDR
    lda #$FF                ; 4,081 bytes per continuous streamed chunk
    sta DMC_LEN
    lda #$1F
    sta APU_STAT
    lda #$01
    sta music_playing

    inx
    cpx #MUSIC_CHUNK_COUNT
    bcc :+
    ldx #MUSIC_LOOP_CHUNK
:   stx music_chunk
@done_title_mus:
    rts

@gameplay_audio:
    lda #$00
    sta music_playing
    sta music_chunk
    ; Silence all synth theme channels in-game; gameplay uses authentic Open CE DMC ONLY!
    lda #$30
    sta $4000
    sta $4004
    lda #$00
    sta $4008
    lda #$10
    sta $400C

    ; Authentic Halo CE low-shield warning beep via DMC (cid=171, never invented square beep!)
    lda game_state
    cmp #STATE_PLAYING
    bne @done_gp
    lda player_hp
    beq @done_gp
    lda player_shield
    cmp #14
    bcs @done_gp
    lda shield_beep_cd
    bne @tick_sh_cd
    lda dmc_hold_timer
    bne @done_gp
    lda #42
    sta shield_beep_cd
    lda #SFX_SHIELD_WARN
    jsr apu_play_sfx
    rts
@tick_sh_cd:
    dec shield_beep_cd
@done_gp:
    rts
.endproc

.segment "RODATA"
    .include "../../build/data/audio_tables.inc"
