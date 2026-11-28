# HaloCE-NES engine/data contracts

Private fan project. Retail-derived data (anything generated from `.map` files)
lives under `assets/gen/`, `src/gen/` and `private/`, and must not be published.

## Hardware target

- iNES 2.0, mapper 4 (MMC3, TKROM-class board): PRG-ROM 512 KB (64 x 8 KB),
  CHR-ROM 256 KB (256 x 1 KB), 8 KB battery PRG-RAM at $6000. NTSC.
- Must run on real NES (TKROM-compatible cart / EverDrive N8) and Analogue Pocket
  (openFPGA NES core). No mapper-specific extras beyond standard MMC3.
- PRG mode 1 (bit 6 of $8000 select = 1):
  - $8000-$9FFF fixed = bank 62 (second-last) -- core code
  - $A000-$BFFF swappable via R7 -- general data/code banks
  - $C000-$DFFF swappable via R6 -- **owned by the audio driver** (DMC samples + music)
  - $E000-$FFFF fixed = bank 63 (last) -- core code + vectors
- CHR mode: A12 inversion = 0. BG uses $0000-$0FFF (R0, R1 = 2 KB banks).
  Sprites are **8x16**, tiles in $1000-$1FFF (odd tile numbers), R2-R5 1 KB banks:
  - R2+R3 ($1000-$17FF): first-person weapon (one 2 KB chunk per animation set)
  - R4 ($1800-$1BFF): actors (Spartans)
  - R5 ($1C00-$1FFF): pickups, projectiles, fx, crosshair, HUD sprites
- Bank switching: always write the select value through `bank_select_shadow`
  (zero page) so NMI/IRQ can restore it. Use the `MMC3_SET reg, value` macro in
  `src/core/mmc3.inc`.

## RAM ownership

| Range | Owner |
| --- | --- |
| $00-$BF | engine / game |
| $C0-$DF | menu/UI scratch (only valid outside gameplay) |
| $E0-$EF | audio driver zero page |
| $F0-$FF | system (NMI flags, bank shadows, pad state) |
| $0100-$01FF | stack |
| $0200-$02FF | OAM shadow |
| $0300-$06FF | engine |
| $0700-$077F | audio driver |
| $0780-$07FF | menu/UI |
| $6000-$7EFF | WRAM: engine buffers (staging, map grid) |
| $7F00-$7FFF | WRAM: battery save (settings/profiles), menu owns |

## Sprite CHR conventions (8x16 mode)

An 8x16 sprite with OAM tile byte `t` (t odd => $1000 table) uses 8x8 tiles
`t & $FE` (top) and `(t & $FE)+1` (bottom) of the $1000 table. Inside a 1 KB
bank there are 64 8x8 tiles = 32 8x16 cells. Cell `c` in bank Rn has OAM tile
number `((n-2)*64 + c*2) | 1`.

## Sprite palettes (global, both split-screen views share them)

- SP0, SP1: first-person weapons and hands (6 colors total; each 8x16 cell picks one).
- SP2: red team actors, SP3: blue team actors.
- Projectiles/fx/pickups reuse SP0-SP3 colors.
The weapon pipeline chooses SP0/SP1 colors; the actor pipeline chooses SP2/SP3.
Universal backdrop $3F00 = $0F (black).

## Metasprite format (ca65, `src/gen/*.s`)

```
; frame label:
.byte count
.repeat count: .byte dy, tile, attr, dx   ; dy/dx signed, relative to anchor
```
`attr` uses OAM attribute bits (palette 0-3, bit 6 hflip, bit 7 vflip). Anchor for
first-person weapons = bottom-center of the view (dx 0, dy 0 is the pixel just below
the view's bottom edge, centre column). Anchor for actors/pickups = feet centre.

## Map format (`src/gen/maps.s` + `src/gen/map_*.s`)

Grid is 64x64 cells max (power-of-two width `MAP_W` = 64; unused cells solid).
One byte per cell:
- `0` = open floor
- `1..15` = wall, low nibble = wall style index into the map's style table
- bit 7 set = open but "special" (hill zone / teleporter), low bits = id

A map header (in a swappable $A000 bank) is:
```
map_hdr:
  .byte name_index, width_shift, height       ; width = 1<<width_shift
  .word grid_ptr                              ; RLE-compressed grid (see below)
  .byte palette[16]                           ; BG palettes P0..P3 (P0 = [$0F,sky,wallA_lit,wallA_dark], P1 = [$0F,ground,A_lit,A_dark], P2/P3 same with wall style B)
  .byte style_count
  .byte styles[style_count]                   ; per wall style: bit0 = hue B (palettes 2/3), bits 1-3 = pattern id
  .byte spawn_count
  .byte spawns[spawn_count*4]                 ; x(8.8 hi), y hi, angle(0-255), team(0 red,1 blue,2 any)
  .byte item_count
  .byte items[item_count*4]                   ; x hi, y hi, item id (see weapon ids), respawn seconds
  .byte flag_red_x, flag_red_y, flag_blue_x, flag_blue_y, hill_count, hill[x,y]*hill_count
```
Grid RLE: sequence of `(count, value)` byte pairs, count 1-255, row-major,
terminated by `count = 0`.

## Weapon ids

0 Assault Rifle, 1 Pistol, 2 Sniper Rifle, 3 Rocket Launcher, 4 Shotgun,
5 Plasma Pistol, 6 Plasma Rifle, 7 Needler, 8 Flamethrower (PC), 9 Fuel Rod Gun (PC),
10 Frag Grenade (pickup), 11 Plasma Grenade (pickup), 12 Overshield, 13 Active Camo,
14 Health pack, 15 Oddball, 16 Flag.

## Map ids (order of the multiplayer map list)

Xbox: 0 Battle Creek (beavercreek), 1 Sidewinder, 2 Damnation, 3 Rat Race,
4 Prisoner, 5 Hang 'Em High, 6 Chill Out, 7 Derelict (carousel), 8 Boarding Action,
9 Chiron TL-34 (putput), 10 Blood Gulch, 11 Wizard, 12 Longest.
PC: 13 Danger Canyon, 14 Death Island, 15 Gephyrophobia, 16 Ice Fields,
17 Infinity, 18 Timberland.

## Audio API (src/audio/)

Callable from fixed banks; the driver maps its own data into $C000 (R6) and must
restore nothing else. All routines preserve the R7 ($A000) mapping.
- `audio_init` -- call once at reset.
- `audio_update` -- call once per NMI (from the NMI handler, after PPU work).
- `music_play` (A = song id, $FF = stop), `sfx_play` (A = sfx id), `dmc_play` (A = sample id).
Song ids: 0 main menu theme, 1 in-game ambient/loop, 2 postgame. SFX/DMC ids are
listed in `src/audio/ids.inc` (generated by the audio pipeline).

## Revisions (engine owner, 2026-10-22)

- RAM: $0200, $0300 and $0500 are the three OAM pages; $0400-$047F VRAM queue;
  BSS = $0600-$06FF, BSS2 = $0480-$04FF. WRAM: $6000/$6400 staging, $6800-$77FF map,
  $7800-$79FF bot flow fields, $7A00-$7EFF WBSS, $7F00-$7FFF save.
- Sprite pattern table: R2 = current first-person weapon frame (1 KB per frame),
  R3 = pickups, R4 = actors, R5 = FX/projectiles/reticles.
- CHR pages: 0-3 combo, 4-7 HUD BG bank, 8-63 UI, 64+ sprites (SPRITE_CHR_BASE = 64).
- Menus run with `ppu_mode = 0`: plain NMI, no IRQ chain, `vram_queue` drained each NMI
  when `nmi_ready = 1`.

## Revisions (engine owner, 2026-10-22, later)

- Screen layout, all inside the TV-safe area (lines 16-231):
  - Single view: HUD rows 2-3 | 3D view rows 4-23 (224x160 at y 32-191, horizon
    line 112, `v_half` 20) | band rows 24-27 (full-circle CE motion tracker at
    columns 2-5, pickup prompt on row 24, score row 25 and timer row 26 at column 21)
    | blank from line 224.
  - Split: P1 HUD row 1 | P1 view rows 2-13 (rendering off from line 108) | P1 band
    row 14 | P2 HUD row 15 | P2 view rows 16-27 | P2 band row 28 | blank.
- Sprites never cover the view's last line (`emit` clips at `ov_bot`); the first-person
  anchor is `ov_bot - 1`. Metasprite dy 0 is still the row below the view.
- HUD bands: rendering comes back in the previous line's hblank and the BG palette
  writes happen inside hblank (no colour streaks). Sprites come back two lines into
  each HUD band.
- HUD bank: CE tracker circle `TRK_C0`-`TRK_C15` (`src/gen/hudtrk.inc`, codes 239-246
  and 33-40, so ASCII `!`-`(` are not available in-game). The split mini tracker is in
  247-250.
- Items: slots 0..`ITEM_DROP0`-1 are map spawns and the last `ITEM_DROPS` (6) are
  dropped weapons. `it_id = $FF` marks an empty slot. `it_drop` holds a drop's rounds.
  `pickup_hint` (2 bytes) is the weapon id under each human that needs Select held,
  `$FF` for none; the HUD shows it. These 16 bytes live in WBSS2 (`src/game/items.inc`).
- First-person frames (`src/gen/sprites.s` is split by `tools/build.py`): world sprites stay in
  BANK02 with oam.s; single-view weapon/melee/grenade frames and their tables go to
  BANK15, split-view ones to BANK32. `fp_draw_s` / `fp_draw_d` (src/game/fpdraw.inc,
  assembled twice) draw the gun first in each view; `emit` is shared via `emit.inc`.
- Single view R3 switch: frames over 32 cells keep their extra cells at the bottom
  (`weapon_r3_top` etc.). `job_chr+6` = R3 page below the switch, `job_chr+7` = IRQ
  latch (switch line = 32 + latch); pickups and objectives are only drawn above it.
- `a_wpose` bits 4-7 = melee/throw countdown, bit 2 = grenade throw, bit 3 = plasma.
- Weapon palettes are written per staging buffer (`wpal_job`) and applied when that
  frame is flipped on screen; all palette uploads happen in the NMI (true vblank).
- Bot nav (src/gen/nav.s, docs/NAV.md) is packed by tools/bank_maps.py into PRG banks
  16-31 and 33+ (32 = split-view sprites). Teleporters re-arm: a teleport clears
  `a_tarm`; entrances are plain floor until the actor steps on a cell that is neither
  an entrance nor an exit (logic.s `teleport_check`), as the nav data assumes.

## Revisions (2026-10-23, synced from the code; API worker)

Facts in this section were read from the lane's tree (`src/`, `tools/`) on 2026-10-23.
Items marked **[worker proposal]** exist only in the API worker's copy
(`HaloCE-NES-api-worker/api-worker/`), not in this tree yet. Tasks 1 and 2 and the radial page fix have since been merged.

- **Reticle lock** (`ret_red`, 2 bytes in logic.s, one per human). `ret_lock` sets it each
  tick when `find_target` finds an enemy in the cone the shot uses (`wp_cone`*2+2), in front
  of the first wall and within the weapon's auto-aim range (`wp_aimr` x `map_cpu16`; past
  16 cells anything targetable counts). It is 0 for weapon ids >= 10. oam.s draws
  `reticle_red_table[a_w0]` instead of `reticle_table[a_w0]` while it is set: the same
  tiles with attr palette 2.
- **Body keeps its gun** (`body_gun`, `MAX_ACT` bytes in logic.s): the drop slot of the
  weapon lying beside an actor's body, `$FF` = none. `drop_dead` sets it. Respawn, match
  start and reuse of that drop slot (`drop_weapon`) clear it. oam.s `body_gun_ptr` returns
  the composite `body_gun_table[it_id]` only while the drop is live (`it_tmr` = 0,
  `it_id` < 10) **and the table entry is non-zero**. An entry of 0 means no composite
  art: the body (at most the 28 px frame, 4 sprites wide) and the drop draw apart. The
  pickup loop skips a drop that its owner's body draws (only when that entry is non-zero).
  `body_gun_table` = 10 words (weapon ids 0-9), anchor and attr like `actor_28_dead`.
- **Radial quick menu / ALL GUNS.** Hold Select: the D-pad points a wedge (`dir_wedge`,
  clockwise from up: ZOOM, FRAG, NEXT GUN, PLASMA, PICK UP, RELOAD, PREV GUN, **ALL GUNS =
  up-left / NW**). B runs the pointed wedge (`rad_jt`); with nothing pointed, Select+B is
  the quick reload. `rw_all` sets `aw_all = 1` for the rest of the match (cleared at match
  start). If All Weapons (`aw_on`) was off it is switched on and `aw_fill` runs; otherwise
  `aw_base` + `aw_every` refill all ten. It plays `SFX_COUNTDOWN_END`. While `aw_all` is
  set, the respawn loadout is all ten weapons and Select / NEXT GUN / PREV GUN cycle all ten
  (`aw_step` 1 / 9). While the ring is open it borrows R3 (`RADIAL_PLATES_PAGE`; labels in
  R2, `RADIAL_LABELS_PAGE`), so no pickups are drawn (`pk_lim = ov_top`).
- **Flamethrower stream (Marathon 2 style).** Flames are `P_FLAME` projectiles with a
  near-straight spread (random waver -2..+1). A flame that hits a wall stops and burns in
  place (`p_tgt = FL_SPENT` = `$FE`, velocity 0). A flame that hits an actor damages once
  with `DF_FLAME` (`$10`), then becomes `FL_SPENT`. `hit_actors` ignores spent flames.
  `DF_FLAME` on a human victim sets `fire_tint` (2 bytes, logic.s) = 8 ticks; it fades by 1
  per tick. main.s ORs PPUMASK red emphasis (`$20`, orange) into that human's frame,
  **single view only** (split shares one PPUMASK). oam.s draws each flame puff sized by age
  (`p_life` < 27 / < 14) and distance (`e_hh` >= 10 / >= 18), capped at `PROJ_FLAME`+2. It is
  offset down and right by its perspective scale (`e_hh`, clamped to 48), so the stream
  starts near the gun and converges on the crosshair.
- **build.py fallback stubs** (`sources()`, when it splits `src/gen/sprites.s` into
  BANK02/15/32): if `sprites.s` has no `reticle_red_table`, one is synthesized from
  `reticle_table`'s words (normal reticle stands in). If it has no `body_gun_table`, one
  with ten 0 words is added (bodies and guns draw apart). Each case prints a
  `sprites.s: no ... yet` line. Separate stub: `src/audio_stub.s` replaces `src/audio/`
  when `driver.s` is missing or `--stub-audio` is passed.
- **tools/deploy.py** `"what this build adds" [--rom build/haloce.nes]`: copies a dev build
  to the Analogue Pocket SD (`<pocket target>`)
  and the EverDrive N8 Pro SD (`<everdrive target>`); the targets come from the untracked
  `tools/deploy.local.json` (see `tools/deploy.example.json`). File names never
  change, so battery saves persist. The build already there moves to
  `backups/HaloCE-NES-devNN.nes` first. Each copy is read back and sha256-checked. A missing
  drive is recorded as `NOT DEPLOYED`. Receipt: `docs/evidence/deploy-<date>-devNN.json`
  (dev number = last receipt + 1).
- **Vblank timing (from API worker task 1, merged 2026-10-23)** `src/core/system.s`: `pal_dirty` bit 1 = only SP0/SP1
  colours 1-3 changed on a frame flip (the NMI uploads those 7 bytes through `pal_sp01`
  instead of all 32); bit 0 = full upload as before. Main-thread code keeps writing 1. The
  attribute pass needs `attr_need` slots (5 single / 3 split). `SPLIT_W3 = 52`.
  `rumble_kick` uses its own `rk_tmp` (`rd_tmp` belongs to the NMI).
- **Regression harness (from API worker task 2, merged 2026-10-23)** `tools/regress.py` (+ `tools/regress.lua`):
  `python -I tools/regress.py [ROM] [--build] [--only split,single,kills,allguns]`. It runs
  four headless Mesen scenarios on the quick ROM with pass/fail thresholds: soak black
  frames 0, every IRQ on its expected line, NMI rendering-enable >= 1 line before line 261,
  no even-tile visible sprite, >= 5 kills and >= 1 human pickup with no broken frame around
  them, `ret_red` both set and clear, a body with its gun, ALL GUNS visiting weapons 0-9.
  Contract it enforces: **every visible sprite tile is odd** (8x16 mode; an even tile =
  pattern table $0000 = extra MMC3 A12 clocks).
- **CHR collisions (API worker task 6).** Radial: FIXED 2026-10-23, `RADIAL_PAGE = 247`, radial.inc 247/248, and build_chr.py asserts no overlap with the sprite block. Tracker blips: still open (FX cells 30/31 must be reserved). Original finding: `RADIAL_PAGE = 236` (build_chr.py)
  / `RADIAL_*_PAGE = 236/237` (radial.inc) lie inside the sprite block (64 + 183 pages =
  64-246), on top of the split-view Frag throw frame 3 and Plasma throw frame 1 (sprite pages
  172/173). The tracker blip dots are written to "sprite page 32" (abs 96), but the blips are
  drawn from R5 = `FX_PAGE` (abs 246) cells 30/31, which hold FX art. Free pages: 247-255.
