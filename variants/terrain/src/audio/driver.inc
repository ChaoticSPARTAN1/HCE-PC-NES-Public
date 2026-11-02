; HaloCE-NES audio driver API (see docs/AUDIO.md and docs/CONTRACTS.md "Audio API").
;
; All routines live in segment AUDIOCODE (place it in a fixed bank: $8000 or $E000 window).
; Data lives in segments AUDIODATA0..AUDIODATA<n-1> (src/gen/audio/audio_data.s), one 8 KB
; bank each, assembled to run at $C000 and mapped by the driver through MMC3 R6. The ld65
; config must give every PRG memory area a `bank = N` attribute (audio_bank_map uses .bank()).
;
;   audio_init   call once at reset, before NMIs are enabled. Clobbers A,X,Y. Maps R6.
;   audio_update call once per NMI (after PPU work). Clobbers A,X,Y. Only touches $8000/$8001
;                (R6) and restores $8000 from bank_select_shadow on exit.
;   music_play   A = song id (ids.inc), $FF = stop. Preserves X,Y. Takes effect next update.
;   sfx_play     A = sfx id. Preserves X,Y. Queued (up to 3 pending), started next update.
;   dmc_play     A = sample id. Preserves X,Y. Started next update (priority-checked).
;
; RAM: zero page $E0-$EF, $0700-$077F (see driver.s). Never touches R7 ($A000).

.global audio_init, audio_update, music_play, sfx_play, dmc_play

