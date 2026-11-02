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

## Walking gun clipping

A separate fault removed the lower gun/hand row during walking, including firing
frames. The resting anchor was one pixel above the view bottom, but vertical bob
added up to four pixels downward. The sprite emitter correctly rejects cells
that cross the view boundary, so that small motion discarded a complete 16-pixel
sprite row rather than clipping only the few pixels outside the view.

The vertical bob now lifts from the resting anchor. Horizontal sway, weapon art,
view clipping and sprite limits are unchanged. The fix applies to both native
view sizes through the shared first-person draw code.

`tools/test_weapon_visibility.py --rom build/base-lod-game/haloce_base_lod.nes`
executes every weapon's idle/fire/fire2 frame at all 32 walking phases through the
actual full-game sprite builder. Add `--split` for both players. Expected counts
come from frame tables in the built ROM. Captures wait for a full picture using
the displayed OAM page, rather than taking an image during frame construction.

The preserved baseline lost cells in 840/960 solo cases and 1,680/1,920 split
cases, up to six cells per frame. The fix emits all 17,312 expected solo cells
and 24,640 split cells, with zero missing cells in 2,880 cases. Twelve actual PPU
captures per mode cover assault rifle/pistol idle and fire at the resting and
peak bob phases. This proves the walking clipping fix; physical acceptance of
the remaining weapon/muzzle-flash report is still required.

The combat soak also positions its synthetic target immediately before player
one's weapon action. Controller-clock look and movement can advance between the
previous picture and that action, so updating the target only at picture end
could leave it outside the aim cone and miss the intended kill/pickup coverage.
The same ROM produced three kills/no pickups with the old fixture, and six
kills/three pickups with action-time alignment. Timing and event thresholds are
unchanged; this fixture tests display integrity around real combat events.

## Nearby pickup retention

The three-entry item cache accepted candidates using a broad range/front check,
then kept them even when projection rejected them as off-screen, wall-hidden or
too small. Three such entries could permanently exclude a clearly visible gun.
Removing rejected entries alone was insufficient: the same hidden candidates
could fill the cache before a later item in that quarter was considered again.

Insertion and retention now share the actual projection/size check, including
the existing per-cell offsets for stacked and dropped weapons. Only drawable
candidates occupy a slot; entries release it when they cease to qualify. The
quarter-table search remains bounded, with at most twelve admission projections
and three retained-item projections per view. The change uses 32 additional
bytes in the sprite code bank and no additional persistent RAM or resident code.

`tools/test_pickup_cache.py --rom build/base-lod-game/haloce_base_lod.nes` joins
through real menus and runs nine scenes; add `--split` for both players. These
cover each search quarter, wall occlusion, expired/out-of-range cached items and
a stress case with all 48 item slots occupied. After eight warm-up views, the
fixture checks sixteen consecutive entity collections and actual OAM emissions.
The preserved baseline omitted the visible target in 96 solo and 192 split
checks. The fix passes all 144 solo and 288 split checks, with emitted OAM cells
present throughout. Existing 600 held-gun/ground-weapon combinations also pass.

Admission checks cost CPU time when hidden items cluster near the camera. In the
synthetic 48-item stress scene, mean total collection time including interrupts
increased from about 9,500 to 27,200 cycles solo, and from about 10,000 to
30,000–32,000 cycles per split view. Typical sparse scenes in this fixture did
not show that increase. These measurements describe this fixture, not a general
frame-rate guarantee. The three-item cache, seven pickup-sprite budget and NES
scanline sprite limit still constrain crowded scenes; corpse visibility and
physical hardware acceptance remain separate work.

## Corpses across respawn and gun pickup

Corpse drawing previously reused the dead actor's live position/state. Respawn
removed that body even though its dropped gun could remain for thirty seconds.
Recent deaths now have independent age/owner records alongside the six drop
slots. A body can remain for thirty game seconds after death, including after
respawn or gun pickup. The shared pool is bounded: new weapon drops reuse the
slot closest to expiry when all six are occupied, so a corpse can disappear
earlier under that pressure. Its consumed gun does not reappear with it.

The record uses the owner's team and retains the quarter-cell death position, with at
most one-eighth-cell error per axis. It does not follow the respawned actor.
Only living actors enter the actor list; recent-death records own corpse drawing
and expiry, including when a participant remains dead or has exhausted lives.
Corpse rendering never registers an optical target or a live damage effect.
Composite gun suppression is indexed by the specific drop slot, allowing an
actor's older and newer drops to remain independent.

Six owner bytes and six age bytes use the twelve bytes recovered by reducing
each entity array from 26 entries to its existing 24-entry admission limit.
Total persistent RAM and the resident code layout are unchanged. Corpses use
remaining entity capacity after actors, projectiles, pickups and objectives;
world sprite and scanline limits still apply. The existing corpse artwork and
first-person weapon priority are preserved.

`tools/test_corpse_lifecycle.py --rom build/base-lod-game/haloce_base_lod.nes`
executes real death-drop, respawn, pickup-consumption and second-timer routines
for all ten weapon types, including allocation/eviction through all six slots.
Add `--split` for both players. It checks eight new rendered views after respawn
and another eight after pickup, displayed OAM cells, and expiry with a dead
participant at the old location. The intermediate actor-fallback implementation
failed all 80 solo expiry checks; collecting only living actors fixes them.

`tools/test_body_visibility.py` sweeps all ten held guns, idle/fire, seven
distances, and a corpse with/without its gun. The 280 solo and 560 split cases
read the actual corpse tiles from the built ROM and inspect displayed OAM after
DMA, including the eight-sprite scanline limit. All retain corpse cells and
some scanline-eligible opaque pixels. These counts do not establish arbitrary
crowd visibility or distinguish every pixel hidden by another opaque sprite.
The optional `corpse` scenario in `tools/test_zapper.py` points the emulated gun
at a rendered body: it consumes a shot without selecting/damaging a live actor.
Physical acceptance remains pending.

## Last weapon row at the HUD boundary

Counting emitted cells missed a separate one-pixel defect. At resting bob phases,
the lowest gun pixels reached display row 190 solo or row 222 for player two.
Those rows are blanked during the HUD transition even though their sprite cells
were emitted in full. The shared resting anchor now sits one pixel higher,
keeping the final gun row at 189/221. This adds three bytes in each first-person
code bank and no persistent RAM or resident code.

Run `tools/test_weapon_visibility.py --pixels --rom <full-game-rom>` and repeat
with `--split`. The fixture captures all 960 stable pictures per mode. An
independent reference decodes the linked weapon tiles and palettes, composes
their opaque pixels using actual displayed OAM positions, and compares RGB
values against the emulator pictures. It checks ten weapons, idle/fire/fire2,
all 32 walking phases and both split views. A mismatched pixel fails the gate.

The preserved previous ROM differed at 4,672 solo pixels and 4,480 split pixels,
all on those boundary rows. Raising the anchor eliminates those differences:
1,526,176 solo and 2,035,712 split opaque pixels match exactly. The fixture uses
an empty Battle Creek scene and the default emulator palette. Crowded scenes,
transient upload timing and physical muzzle-flash acceptance retain their
separate checks; this result establishes the boundary-row correction.
