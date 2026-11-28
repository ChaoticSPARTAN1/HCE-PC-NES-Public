# Sprite review: first pass vs. Halo CE, and the polish pass

Private fan project (retail-derived data; do not publish). Companion to `docs/SPRITES.md`.

Method: every NES metasprite was put next to a full-colour render of the same source asset in
the same pose, at the same scale (`build/previews/sprites/review_before_after.png`, columns:
Halo CE render of the exact window the pipeline resamples | first-pass NES sprite | polished
NES sprite; 1 NES px = 3 screen px, Mesen 2C02 colours). The first-person renders use the real
fp models + fp animation frames at Halo's 70 degree FOV with the camera at the graph origin, so
the "Halo CE render" column is where Halo draws the weapon on a 640x480 screen. First-pass
previews are kept in `build/work/review/old/` (the review tool uses them when present).

Regenerate: `python -I tools/assets/build_sprites.py && python -I tools/assets/check_sprites.py
&& python -I tools/assets/review_sprites.py`.

## Problems common to all first-person weapons in the first pass

1. **Random crops instead of CE's framing.** The crop window was the gun's bounding box clipped
   to 62% of the screen width/height and then stretched to fill 48x40. The hands, the gun's lower
   half and anything near the screen's right edge were dropped, so the frames read as grey wedges
   rather than the lower-right first-person pose. Every weapon was also placed as if the view were
   84 px wide (dx scaled with the sprite), i.e. just right of centre, with a vertical cut edge
   visible mid-screen where Halo's screen edge had been.
2. **Washed-out quantising.** One global grey ramp ($0F/$00/$30) and one blue ramp ($0F/$12/$22)
   for all ten weapons: no olive for Master Chief's arms, no gold/yellow for muzzle flashes
   (they became white discs), no green for plasma-pistol/fuel-rod glows, no pink for needles,
   Covenant bodies all the same periwinkle. The 0.18-band ordered dither added checkerboard noise
   across smooth gun bodies (visible on the pistol grip, rocket tube, flamethrower).
3. **Muzzle flashes** were composited as huge white blobs that covered the front of the gun.
4. **Cut-off at the chunk/column grid.** Cells were laid out on an 8 px grid starting at the
   crop's left edge, so a frame's right-most column could extend past where the view would end.

## Per item

Status: fixed = addressed in the pipeline, see "Fixes"; limit = documented limitation.

### Weapons (idle / fire / alt)

| id | weapon | first-pass problems | status |
| -- | --- | --- | --- |
| 0 | Assault Rifle | Only the receiver top was kept (a grey wedge); the ammo-counter display, the barrel/foregrip and the left hand under the barrel were cut off; the flash was a white ball; reload frame showed a black claw. | fixed: whole fp silhouette 285..640 x 205..480 framed 56x43, flush right; display box + barrel + olive hand visible; gold flash; display digits are white on black (limit: no cyan slot left once hands are olive and the flash gold). |
| 1 | Pistol | Cropped to the slide top, no hand, heavy dither; fire frame flash cut at the top. | fixed: pistol + both hands 40x48, proportional screen position (centre-right); flash at the top edge is partially above the frame (limit: 48 px frame height). |
| 2 | Sniper Rifle | Scope/body black blob, barrel and hand cut, white flash. | fixed: full body with scope, barrel to the right edge, olive hand, gold flash. The scope's green LEDs are 1 px and quantise to olive. |
| 3 | Rocket Launcher | The `win=(300,110)` override cut the left hand off; the tube ran off the right of the crop with a vertical cut mid-screen. | fixed: crop from x=184 keeps the hand on the grip; the tube is cut by the frame top (limit: CE's RL fills the whole screen; at 48 px tall the upper tube is off-frame as it is off-screen in CE). Reload frame (frame 105, tube across the view) is coarse. |
| 4 | Shotgun | Cropped to the receiver, hand cut, white flash, dither noise. | fixed: 56x42 flush right with pump hand, gold flash, pump frame. |
| 5 | Plasma Pistol | Periwinkle body, white flash (should be green), overheat frame unreadable. | fixed: indigo body ($03/$13) with the render hue pushed toward purple, olive hands, green flash/glow; overheat frame shows the opened vents (dark). |
| 6 | Plasma Rifle | Periwinkle blob, blue/white flash, no glow. | fixed: navy body with sky-blue edge highlights ($01/$21), cyan flash + the side glow, olive hand; recoil alt frame (idle kicked down 3 px, unchanged: the overheat poses fill the screen). |
| 7 | Needler | Needles blue, body grey, flash white. | fixed: pink needles ($15/$25), near-black indigo body, pink flash. |
| 8 | Flamethrower | Flame jet a white sheet, body grey, dither noise; reload frame mush. | fixed: gold/olive flame puffs, olive/steel body with the red fuel gauge box; reload frame still coarse (gun lifted sideways, limit). |
| 9 | Fuel Rod Gun | Framed from the top of the screen (`win=(370,40)`) so the frame was a thin vertical slab with no hand; white flash. | fixed: crop 330..640 x 130..480 (48x48), green flash, olive glove; the green energy bar on the side quantises grey (limit: SP1 ramp spent on hands + flash). |

All frames: 7 sprites max on a scanline (56 px), within one 32-cell page each (max 20 cells
used), nothing below the view bottom, nothing past the view's right edge (224 px view).

### Spartans (R4, 32 cells)

- 40 px: proportions match the render (front view, AR held across the chest); gold visor and
  black undersuit regions read; walk1 is a real second frame (legs from frame 10). Contrast was
  raised a little (sat 1.3 / gamma 0.7) so the undersuit/armour split survives at 28 px.
- 28/18/10 px: walk1 is the mirror of walk0 (budget). 10 px is a 1-sprite silhouette.
- Dead frames (40/28): a lying body; readable as "down", not as a pose.
- Facing-away / side views: **not added** -- the page is full (32/32) with the four sizes. A side
  view would cost ~6 cells at 40 px; it would need the 18/10 px walk frames dropped or a second
  actor page. Documented as a limit.

### Pickups (now R3, 32 cells, SP2/SP3)

First pass: 16x4..16x10 grey side views, several (sniper, shotgun, pistol, needler) were
unrecognisable smudges; overshield was grey because there was no green/gold slot.
Polish: long guns are 24 px wide 3/4 views from above (AR 24x10, sniper 24x6, RL 24x9, shotgun
24x7, fuel rod 22x12), pistols/Covenant 12-16 px, powerup spheres 16 px (overshield gold, camo
blue), health pack a gold case with the red cross, skull gold, flag pole + red/gold banner.
Because the page shares SP2/SP3 with the actors (black / red|blue / gold), gun metal is tinted
toward the blue ramp before quantising ("cold steel" look) rather than becoming black blobs.
Limit: no neutral grey; human weapons are blue-black on the ground.

### Projectiles, muzzle flash, explosions (R5, SP2/SP3)

Rocket, plasma bolt (blue), needle (red-pink), grenades, flame puff, explosions (red/gold fire)
read fine at 1x; unchanged apart from the palette restriction. Fuel-rod blob is gold (limit: no
green in SP2/SP3). Reticles now use the held weapon's SP1 (last colour) with a black outline:
gold for human weapons, green PP / fuel rod, cyan PR, pink needler.

## Fixes (all in `tools/assets/build_sprites.py`, deterministic)

- Framing: per-weapon crop in Halo 640x480 coordinates (`crop`), union of idle + fire silhouette
  + flash core; the frame is right-aligned to the silhouette; weapons Halo cuts at the right
  screen edge are anchored to the view's right edge (`anchor='right'`), the others keep their
  proportional screen x (`'prop'`); frames up to 56x48 (7 sprite columns), one 1 KB page per
  frame. Alt frames may slide left/right/up within the view, never down or past the right edge.
- Per-weapon palettes (`weapon_palettes`): named NES ramps (`RAMPS`) chosen per weapon
  (`pal=`), with an exhaustive weighted-Lab ranking kept in the manifest for reference.
- Post-processing: milder contrast curve (sat 1.7 / gamma 0.85, per-weapon `gamma`), hand pixels
  (render object id 2) pushed toward olive (`HAND_TINT`), Covenant bodies pushed toward their ramp
  hue (`body_tint`), dither band 0.10, 1 px black outline except along the view bottom, ink lines
  where hands meet the gun.
- Muzzle flashes restored to ~CE size (per-weapon `flash_px`), tinted per weapon.
- Pickups: preferred/fallback boxes with deterministic demotion if the page overflows (none
  needed), symmetric items padded to 16 px so the mirrored cell dedupes, no dither.
- Checker extended: per-frame pages, 32 cells per page, 7 per line, 56x48, view bounds,
  `weapon_palettes` shape (10 x 8, $0F first, light SP1 end colour), reticles in palette 1.

## Scale / FOV pass (2026-10-22)

Goal: the same size and placement as on the Xbox, proportionally. Findings and what changed
(details, the camera derivation and the per-weapon numbers are in `docs/SPRITES.md`):

- The previous renders used a plain 70 deg horizontal camera. The CE camera model's
  projection is `vfov = 2*atan(0.75 * 0.85 * tan(35 deg))` with the x scale from the viewport
  aspect (61.6 deg horizontal on 640x480; 100 deg on a 640x240 split window at half size). The
  gun was therefore drawn 15 % too small relative to the screen, and the split view needs its
  own render (the wider field shows the right end of guns the single window cuts off).
- The previous frames were a fixed 56x48 window (about 0.33-0.5 of CE size). The frames are now
  the CE silhouette mapped onto the view at the largest scale the hardware allows: 8 sprites per
  scanline with freely placed cells, 44 / 24 cells per frame, the view edges cutting the gun
  exactly where CE does. Wide-bodied guns end at 0.35-0.66 of CE size in the single view (the
  solid rows of the AR / shotgun are 106 / 150 px wide at true scale; sprites can cover 64 px
  per line), narrow / diagonal ones at 0.79-0.98; the split view reaches 1.0 for the pistol
  and plasma pistol. Everything is 1.4-2.6x the old frames linearly; a true-scale AR would need
  the gun body drawn as background tiles.
- Fire effects are a separate layer drawn behind the gun (gun cells first in the metasprite),
  in SP1 / SP2 / SP3 only: no grey flashes. Brass, smoke, exhaust, steam, glows, the flamethrower
  jet and lit Covenant parts were added, plus a second fire frame (`fire2`), a melee frame, two
  grenade throws (3 frames each), world flame puffs and plasma-grenade flicker / stuck glow.
- Flamethrower: the dragon-head decal is sampled from the CE texture and placed where the mask
  render finds the panel (enlarged 1.3x for legibility, see `flamethrower_closeup.png`).
- Sheets: `ce_scale_compare.png` (CE window vs NES frame at display aspect, all weapons x
  idle / fire / fire2 / alt / melee, both views), `sandbox_sheet.png` (everything, named),
  `flamethrower_closeup.png`, `review_before_after.png`.
