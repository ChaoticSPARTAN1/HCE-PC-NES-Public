# HaloCE-NES audio

The source-only installer derives audio from supplied original game files.
No soundtrack, recorded stream, reference ROM, note-song recipe or generated
bank is included in the repository or source bundle.

The separately delivered hardware-test pair used the explicitly selected
October 22 NES menu soundtrack. That narrowly approved developer option uses
`--reference-menu-audio PATH` with an exact locally supplied ROM. It is not
original-cache audio and is not an installer fallback.

## Fresh source pipeline

1. `extract_sounds.py` decodes effects, interface sounds and announcer lines
   afresh, recording cache/tag/permutation identities, hashes and durations.
2. `build_audio.py --no-rom` verifies those receipts and encodes bounded DMC
   effects. Non-musical pulse/noise cues follow measured source waveform periods
   and amplitude envelopes. Carrier shape, temporal quantization and sample
   bandwidth are hardware approximations, recorded in the private build report.
   No FFT-to-note, scale fitting, new melody or cached song is used.
3. `source_menu_build.py` freshly decodes the original UI title graph. It packs
   the complete original intro and one complete eligible loop, using the
   existing whole-waveform DMC encoder and bounded physical-bank inventory.
   Selection of one branch and immediate transition stops are explicit NES
   adaptations; full original random selection and UI script behavior are not
   claimed. PCM conversion is approximately 4.18 kHz mono/1-bit delta.
4. The compiled MAIN and native builds use `--source-menu-audio`. All generated
   IDs, waveforms, banks, descriptors, receipts and ROMs remain local.

The retired melody-analysis utility and note compiler are removed. The old
`derive_audio.py` entry point and song-file loader reject note-song generation.
Missing source, changed PCM or an unsupported layout produces an error.

## Driver and banking

`audio_init`, `audio_update`, `music_play`, `sfx_play` and `dmc_play` retain the
existing game API. `music_play(SONG_MENU)` starts source menu playback; other
music requests stop it. Map ambience is still unfinished, and title music is
never assigned to map/postgame ambience. Human listening and hardware acceptance
remain separate from software checks.

DMC sample playback owns R6 at `$C000`. Fresh non-musical cue streams are read
through R7 at `$A000` during NMI, then the interrupted bank is restored from its
published shadow before returning. This needs no additional game RAM and does
not remap the active DMC stream. Fixed tables and transport code remain in fixed
ROM windows. Every relocated DMC sample and cue is checked byte-for-byte.

`dmc_play` queues the latest request; hardware sample priorities may preempt a
lower-priority effect. `sfx_play` uses the existing bounded queue and channel
priorities. Weapon IDs 0-9 retain the public DMC API. Existing effect duration,
encoding limits and the faster plasma-pistol/rifle sample alias are explicit
hardware adaptations, not assertions of lossless source playback.

## Verification

- `tools/test_menu_audio.py`: synthetic encoder/storage bounds and rejection of
  retired song mappings; no retail media is loaded.
- `tools/test_source_effects.py`: source/PCM hash binding and waveform-derived
  effect timing/period conversion.
- `tools/test_menu_playback.py`: full original intro/loop playback in the actual
  compiled game, including sample fetches, buffered output, DAC and IRQ timing.
- `tools/test_source_menu_flow.py`: controller-driven solo, split and Zapper
  transitions, menu release/restart and R7 restoration under real cue reads.
- `tools/test_weapons.py`: actual sample requests, selected bank, DMC register
  writes and addressed sample bytes, plus charge/heat/projectile behavior.

Passing an encoder or source-only test does not establish audible or hardware
acceptance. New build qualification must use its own ROM/debug hashes.
