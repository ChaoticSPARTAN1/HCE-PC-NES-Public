# Hardware OAM candidate

The build-18 CRT evidence and earlier handoff identify first-person sprites whose
tiles/colors change each frame while the background remains intact. The new
regression probe reproduces the OAM problem with Mesen's hardware options enabled.

## Change

- Refresh OAM in the NMI, after palette work, instead of in an early bottom-blank
  IRQ. This avoids the long idle interval which allowed NTSC OAM DRAM to decay.
- Hide the background while keeping sprite evaluation alive across secondary-OAM
  clear. Disable all rendering later, in the evaluation interval, then explicitly
  reset OAMADDR before resuming. Do not rely on hitting a roughly 20-dot hblank
  window when IRQ and DMC latency vary.
- Resume before sprite fetch and arm the next band IRQ on the resume line. This
  excludes palette-address clocks and partial sprite fetches from the next IRQ's
  countdown. Preserve the original visible band boundaries.
- Preserve the existing fire-only OAM priority rotation when moving DMA.

The exact physical PPU behavior remains a hardware acceptance question. Mesen's
row-corruption model is incomplete; passing it is useful evidence, not physical
proof. See [NESdev OAM](https://www.nesdev.org/wiki/PPU_OAM) and the
[Mesen PPU implementation](https://github.com/SourMesen/Mesen2/blob/master/Core/NES/NesPpu.cpp).

## Regression coverage

`python -I tools/regress.py --build --hardware` uses a separate portable Mesen
instance with OAM row corruption, OAM decay, sprite evaluation accuracy and random
RAM enabled. The user's normal emulator settings are preserved.

The Lua probe snapshots actual DMA bytes and destination rotation, then compares
all OAM bytes at each bottom-blank IRQ. It masks nonexistent attribute bits and
requires a complete frame count. Baseline build 18 failed 1,494/1,500 split frames
and 1,460/1,500 single frames in this run. The candidate passed all 20 checks with
zero mismatches over 1,500 split, 1,500 single and 1,800 kill/pickup frames. It also
exercised all ten weapons. Worst measured NMI margin was about 1.2 scanlines in
single view and 2.4 in split. Default-option regressions also passed 20/20.

Additional checks: 202 metasprites decode exactly to their previews; full menu to
match/postgame/lobby/restart captures; 900-frame split-view soak with no broken
views. Build and test outputs remain local and are not source-package assets.

## Pending physical test

Use the full menu build, retain build 18 as rollback, and copy only after the test
card is inserted. Do not overwrite the earlier ROM without a backup and hash
readback. Check every weapon's idle/fire/reload/melee poses, a kill/pickup, single
and split HUD/radar bands, and several minutes of play. Compare the real NES/CRT
and Pocket. A successful card copy is not a successful hardware test.


## Radar allocation follow-up

Radar dots now compare against the current `oam_lim`, including player one's
128-byte split-view boundary and any reserved single-view weapon flicker tail.
Previously the fixed 252-byte check could write through those reservations.
`tools/test_split_sprites.py` adds four full/one-free-slot stress cases across
both players, with six nearby moving targets. It verifies the final cursor and
every protected OAM byte before the next view or OAM finalization. The preserved
pre-fix code fails this check; the limit fix passes alongside all 160 weapon poses.
