# HaloCE-NES audio

Current hardware-test candidates use the user-selected October 22 menu
soundtrack through `--reference-menu-audio PATH`. This is an explicit exception
for that exact earlier ROM, including its existing synthesized arrangement.
The source ROM SHA-256 is pinned by the capture tool. Per-channel intro and
loop timing come from its measured APU playback; no notes are transcribed or
new melodies generated. Raw captures, packed media and ROMs stay private.

`tools/test_reference_menu.py` compares the built ROM's actual APU output with
24,000 reference frames. Actual controller flow checks cover menu navigation,
gameplay, split screen, Zapper detection and return to the lobby. Automated
checks do not establish human listening or physical hardware acceptance.

The separate `--source-menu-audio` option preserves the original-source DMC
streaming backend. It is not a fallback for the selected earlier soundtrack.
Neither option authorizes generated media in source packages. Existing weapon
APU cues retain their historical provenance limitations; original map ambience,
clean installer navigation and source qualification remain pending.

The notes below describe historical engine builds and measurements. Their
custom tracks are not approved as new arrangements. The October 22 exception
applies only to the exact menu soundtrack requested by the user.

## Files

| Path | What |
| --- | --- |
| `src/audio/driver.s`, `driver.inc` | the driver (segment `AUDIOCODE`) and its API |
| `src/audio/ids.inc` | song / sfx / sample ids (generated) |
| `src/gen/audio/bank0.bin` .. `bank13.bin` | the 14 audio banks (8 KB each, run at $C000) |
| `src/gen/audio/audio_data.s` | segments `AUDIODATA0`..`AUDIODATA13` + `audio_bank_map` (in `AUDIOCODE`) |
| `src/gen/audio/layout.inc` | addresses of the resident tables (included by the driver) |
| `src/audio/test/audio_test.s` | standalone test ROM source -> `build/audio_test.nes` |
| `tools/assets/extract_sounds.py` | decodes the needed sounds from the Xbox maps -> `private/audio-src/*.wav` |
| `tools/assets/build_audio.py` | regenerates all of the above + builds the test ROM (deterministic) |
| `tools/assets/audio_recipe.py`, `derive_audio.py` | reject retired custom recipes until verified source playback is integrated |
| `tools/assets/analyze_music.py` | historical analysis utility; not a production music derivation recipe |
| `tools/assets/render_apu_log.py` | re-synthesises an APU register log to WAV |
| `tools/audio_test.lua`, `tools/run_audio_test.py` | Mesen 2 headless test |

Rebuild is currently blocked: `build_audio.py` rejects the retired custom recipe.
Do not use existing generated banks as evidence of an authentic clean build.

## API (contract: docs/CONTRACTS.md "Audio API")

All entry points are in `AUDIOCODE`; put that segment in a fixed bank.

| Routine | In | Notes |
| --- | --- | --- |
| `audio_init` | - | once at reset, NMI off. Silences the APU, `$4017=$40` (frame IRQ off), DMC IRQ off, `$4011=$40`, sweep units off, maps an audio bank into R6. Clobbers A/X/Y; leaves `bank_select_shadow`/$8000 as it found them. |
| `audio_update` | - | once per NMI, after PPU work. Clobbers A/X/Y. Saves `bank_select_shadow` ($F0) on entry and rewrites it + $8000 on exit, so an NMI landing between a main-thread `$8000` and `$8001` write is harmless. |
| `music_play` | A = song id, `SONG_STOP` ($FF) = stop | preserves X/Y; applied at the next update; restarting the current song restarts it. |
| `sfx_play` | A = sfx id | preserves X/Y; 3-entry queue (extra requests are dropped); one queued sfx starts per update. |
| `dmc_play` | A = sample id | preserves X/Y; latest request per frame wins; applied at the next update. |

No routine range-checks its id. The three request routines only store into RAM, so they
are safe to call from the main thread at any time (the NMI owns all APU/R6 writes).

The integrated playback gate is
`python -I tools/test_weapons.py --rom build/base-lod-fit-game/haloce_base_lod_fit.nes`.
It checks every weapon's firing sample, charged release, plasma-rifle vent,
plasma-pistol ready and Needler supercombine at the emulated DMC playback start.
The actual rate/address/length register writes, selected physical ROM bank and
all addressed sample bytes must agree. The vent-completion APU cue must acquire
its channel. Isolated weapon shots have natural quiet intervals so the single
DMC channel's priority rules do not suppress the next weapon's test. The same
fixture exercises charge/tracking, heat lockout and splash damage. Its report
lists the samples that reached playback; listening quality, mix balance and
physical hardware acceptance still require separate testing.

Songs: `SONG_MENU` 0 (main menu theme, loops), `SONG_AMBIENT` 1 (in-game ambient, loops),
`SONG_POSTGAME` 2 (7.5 s cue, ends by itself).

APU sfx (channel, priority): `SFX_NAV` (P2,6), `SFX_CONFIRM` (P2,7), `SFX_BACK` (P2,7),
`SFX_SHIELD_CHARGE` (P2,5, 1.1 s), `SFX_SHIELD_DEPLETED` (P2,8, 0.8 s alarm - re-trigger
while empty), `SFX_SHIELD_LOW` (P2,6), `SFX_PICKUP` (P1,6), `SFX_FOOTSTEP` (noise,1),
`SFX_LAND` (noise+triangle,3; starts the internal `SFX_LAND_THUD`), `SFX_EMPTY` (noise,4),
`SFX_RELOAD` (noise,4, 0.6 s), `SFX_COUNTDOWN` / `SFX_COUNTDOWN_END` (P1,7), `SFX_SHIELD_HIT`
(noise,3). An sfx takes its channel if its priority is >= the running sfx on that channel;
the song keeps advancing underneath and gets the channel back the frame the sfx ends.

DMC samples: `DMC_AR`..`DMC_FUEL_ROD` = contract weapon ids 0-9, then `DMC_FRAG_EXPL`,
`DMC_PLASMA_EXPL`, `DMC_MELEE`, and the announcer `DMC_SLAYER`, `DMC_TEAM_SLAYER`,
`DMC_DOUBLE_KILL`, `DMC_TRIPLE_KILL`, `DMC_KILLTACULAR`, `DMC_KILLING_SPREE`, `DMC_CTF`,
`DMC_GAME_OVER`, `DMC_RED_SCORE`, `DMC_BLUE_SCORE`, `DMC_RED_HAS_FLAG`, `DMC_BLUE_HAS_FLAG`.
There is one DMC channel: a new sample replaces the playing one if its priority is >=
(weapons 2-4, explosions 5, announcer 8-10), otherwise it is ignored. Equal priority
restarts, so automatic fire simply re-triggers.

## Engine integration

* ld65: every PRG memory area needs a `bank = N` attribute (`audio_bank_map` is built with
  `.bank()`), `AUDIODATA0`..`AUDIODATA11` must each load into their own 8 KB bank at
  `start = $C000`, any physical banks, any order. `AUDIOCODE` (1717 bytes incl. the 12-byte
  bank map) goes in bank 62 or 63. Example (see `build/audio_test.cfg`, generated):
  ```
  B00: start = $C000, size = $2000, file = %O, fill = yes, bank = 0;
  ...
  AUDIODATA0: load = B00, type = ro;
  AUDIOCODE:  load = B63, type = ro;
  ```
* Assemble with `-I src/audio -I src/gen/audio --bin-include-dir src/gen/audio` and link
  `driver.o` + `audio_data.o`. Include `driver.inc` + `ids.inc` where the API is called.
* R6 belongs to the driver (contract). The engine must never write R6 and must not change
  PRG mode. IRQ handlers that bank-switch must follow the same shadow convention (save
  `bank_select_shadow`, restore it and rewrite $8000 on exit); then an IRQ can safely land
  inside `audio_update` too (the driver never runs with I=0 on its own).
* DMC DMA side effects the engine must respect while samples play: read the controller
  with a repeat-until-two-reads-match loop (the test ROM does) or OAM-DMA-synchronised
  reads (2A03 $4016 bit deletion), and avoid `$2007` reads (double-read glitch). Do not
  enable the APU frame IRQ or DMC IRQ, and do not write $4000-$4017 outside the driver.
* RAM: zero page $E0-$E6 (7 bytes, $E7-$EF free), $0700-$0776 (119 bytes, $0777-$077F free).

## Timing (measured)

Mesen 2 `--testRunner`, `cpu.cycleCount` difference between the `jsr audio_update` and the
instruction after it (so it includes jsr/rts and any DMC DMA stall cycles), every frame of a
7800-frame run of the test ROM (all three songs incl. the menu loop point, all 25 samples,
all 15 sfx, request bursts, a deliberate song-event + sfx + sample stack-up):

* max **1459** cycles, average 654; idle (no song, no sfx) ~200-250; steady song playback
  550-800; frames where all four channels parse events 1100-1460.
* Bounds by design: at most one queued sfx and one sample start per update; on a frame where
  3+ music channels parse events, pending sfx/sample requests wait one frame (16 ms); the
  first events of a new song are parsed the frame after `music_play`.
* Full run: `private/audio-test/audio_test_result.txt` (histogram) and `audio_cost.txt`.

## ROM usage

* `AUDIOCODE`: 1717 bytes (driver 1705 + bank map 12), fixed bank.
* `AUDIODATA`: 12 banks x 8 KB = 96 KB (98,304 bytes):
  * every bank starts with the same 2,354-byte resident block (period/vibrato/envelope/
    instrument/noise tables 828 B, 15 sfx streams ~460 B, the three songs 1,067 B:
    menu 705, ambient 278, postgame 84). It is duplicated so the song, sfx and tables stay
    readable whichever sample bank R6 must hold while the DMC is fetching.
  * DMC sample data 61,080 bytes (24 encodings + 1 alias), 64-byte aligned, never crossing
    $DFFF; 2-6 KB slack spread over the banks.

## Data formats

Channel stream bytes: `$00` rest, `$01-$5F` note (period-table index; noise: 1-16 period,
17-32 short-mode period), `$60` tie, `$80-$BF` duration 1-64 frames, `$C0-$DF` instrument,
`$E0-$EF` attenuation, `$FC n` repeat start, `$FD` repeat end (1 level), `$FE lo hi` jump
(loop), `$FF` end. Instruments: volume envelope (one byte per step, `$FF` holds), frames per
step, duty, vibrato depth/delay. SFX stream: records `frames, reg0, lo, hi`, `frames = 0`
ends. DMC table per sample: audio bank index, `$4012`, `$4013`, `$4010` rate, priority.

The menu song could live outside the resident block (`song_bank` != $FF is supported), but
then R6 would have to be swapped away from a playing sample to parse it; in the test that
corrupted a DMC fetch 9 times out of 14, so all songs are resident.

## Sounds: sources and processing

Decoded with `tools/assets/extract_sounds.py` from `Halo64-PC-Expansion/source/build/xbox/
disc/maps/beavercreek.map` (and `dangercanyon.map` for the PC-only fuel rod) - Xbox IMA
ADPCM, permutation 0. Title music, UI and announcer WAVs are the copies HaloSNES-SuperFX
already decoded from `ui.map` / `beavercreek.map` (same decoder). `private/audio-src/
manifest.json` lists tag, permutation and sha256 of every input.

| Sample | Source tag (`sound\...`) | Rate | Length |
| --- | --- | --- | --- |
| AR | sfx\weapons\assault rifle\fire | 24.9 kHz | 0.20 s |
| Pistol | sfx\weapons\pistol\fire | 24.9 kHz | 0.42 s |
| Sniper | sfx\weapons\sniper rifle\fire | 21.3 kHz | 0.81 s |
| Rocket | sfx\weapons\rocket launcher\fire | 16.9 kHz | 0.86 s |
| Shotgun | sfx\weapons\shotgun\fire | 21.3 kHz | 0.66 s |
| Plasma rifle | sfx\weapons\plasma rifle\fire | 21.3 kHz | 0.27 s |
| Plasma pistol | same data as plasma rifle played at 33.1 kHz (pitched up) | | 0.17 s |
| Needler | sfx\weapons\needler\fire | 24.9 kHz | 0.28 s |
| Flamethrower | sfx\weapons\flamethrower\fire (0.3 s in, re-trigger to sustain) | 16.9 kHz | 0.55 s |
| Fuel rod | sfx\weapons\fuel rod gun\fire (dangercanyon) | 21.3 kHz | 0.70 s |
| Frag explosion | sfx\weapons\frag grenade\expl | 14.0 kHz | 1.21 s |
| Plasma explosion | sfx\weapons\plasma grenade\plasmagrenexpl | 14.0 kHz | 1.05 s |
| Melee | sfx\impulse\melee\melee_armor | 21.3 kHz | 0.25 s |
| Announcer | dialog\multiplayer1\<line> | 24.9 kHz (0.9-1.2 s lines), 21.3 kHz (CTF, game over), 16.9/14.0 kHz (team score / has the flag, 1.8-2.2 s) | |

Processing (build_audio.py): trim silence, cut to length with a cosine fade, 1st-order
high-pass (40-150 Hz), normalise, tanh soft limiting (drive 2-3.5), windowed-sinc resample
to the DMC rate, greedy 1-bit delta encoding around level 64 (weapons peak +-58, voice +-40
after a 5 kHz low-pass, because the DMC can only slew 2 steps per sample), padded to 16n+1
bytes. Each sample fits one DMC run (<= 4081 bytes); the encoder lowers the rate for lines
that would not. Decoded previews: `private/audio-preview/*.wav`.

Announcer lines requested but **not present in Halo CE** (they are Halo 2+): "Red/Blue team
wins", "You have taken the lead", "Flag taken". Substitutes included: `DMC_RED_SCORE` /
`DMC_BLUE_SCORE` ("Red/Blue team scores"), `DMC_RED_HAS_FLAG` / `DMC_BLUE_HAS_FLAG`, and
`DMC_GAME_OVER`. Other CE lines (king of the hill, oddball, flag returned, one minute to
win, running riot...) are extracted to `private/audio-src/` and can be added to `SAMPLES`.

APU sfx are synthesised; menu sound pitches (~G6 / C7 / G7->G6), the shield-depleted beep
(F5, ~5 on / 3 off frames) and shield-charge rise were measured from the CE sounds with
`analyze_music.py`-style FFTs; the rest are designed.

## Source-only music policy

The legacy custom theme, invented map ambience and postgame music are retired.
The installer must derive Halo-specific audio from verified original game media
and preserve source asset identity, timing and loop provenance. It must not
substitute guessed note transcriptions, custom arrangements or cached note songs.
Missing or unsupported source playback must stop generation with a clear error.

Original menu-audio playback is not yet integrated into the clean installer.
The generation capability remains disabled. Conversion tests and old audio-test
results do not establish faithful original music playback in either game ROM.

## Test

`build/audio_test.nes` (MMC3, 512 KB PRG, 8 KB CHR-RAM, own reset/NMI): plays the script
(menu theme with menu sfx, samples during the menu song, the menu loop point, ambient song
while cycling every sample and every sfx, postgame + a worst-case stack-up, stop, a 10-sfx
burst, a 13-shot AR burst, then loops). Its main loop keeps switching R7 between two
signature banks through the shadow convention and checks `$A000` every iteration, so any
leak of the driver's R6 writes into R7 is counted. Manual mode on hardware: any button;
Start = next song, A = next sample, B = next sfx, Select = stop.

`python tools/run_audio_test.py` (7800 frames) fails on: wrong magic, any R7 corruption,
BRK/IRQ, a stalled main loop or NMI, R6 not holding the playing sample's bank at frame end,
a DMC fetch while R6 was swapped away, < 30 sample starts, a static DMC output, or an update
over 1500 cycles. Last result: **PASS** (46-47 sample starts, 0 R7 errors, 0 bad R6 frames,
0 swaps, max 1459 cycles). Mesen's Lua API cannot record audio, so the script logs every
APU and R6 write and `render_apu_log.py` re-synthesises `private/audio-test/
audio_test_run.wav` (frame-granular approximation of the 2A03, non-linear mixer, DMC bytes
read from the ROM bank R6 held).

## Limitations / not verified

* Not run on real hardware or the Analogue Pocket (only Mesen 2). Nothing beyond standard
  MMC3 + 2A03 features is used; NTSC periods only (PAL would play ~6 % flat and slow).
* No one has listened to the output in this pipeline; the arrangement and the sample
  quality need a human ear. 1-bit DMC speech is gritty; lines over ~1.5 s use 14-17 kHz.
* Single DMC channel: announcer lines block weapon samples for their length (by priority).
* Plasma pistol fire is the plasma rifle sample pitched up (no separate CE tag found in
  beavercreek / dangercanyon).
* The DMC rest level is 64, which lowers triangle/noise volume ~35 % (non-linear mixer);
  the mix was balanced with that in place.
* Resident data is duplicated in all 12 banks (~27.5 KB). If 2.3 KB of fixed-bank space
  becomes available, moving it there would free ~2 banks.
