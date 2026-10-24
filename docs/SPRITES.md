# Sprite assets (first-person weapons, grenades, Spartans, pickups, FX)

Private fan project. Everything here is generated from the user's own Halo CE map
files and must not be published (`assets/gen/`, `src/gen/`, `build/`).

Regenerate (about 4 min cold, about 2 min with the render cache):

```
python -I tools/assets/build_sprites.py      # add --no-cache to force fresh renders
python -I tools/assets/check_sprites.py      # independent decode + compare + limit checks
python -I tools/assets/review_sprites.py     # CE window vs. NES frame sheet
```

The build is deterministic: a cold rebuild (cache deleted) reproduces `chr_sprites.bin`,
`sprites.s` and `sprites.inc` byte for byte. The first polish pass is in `docs/SPRITE-REVIEW.md`.

## Inputs

| Map | Header | Used for |
| --- | --- | --- |
| `Halo64-PC-Expansion/source/build/xbox/disc/maps/beavercreek.map` | Xbox cache v5, build 01.10.12.2276, sha256 `c65ac17d...f88a60` | Xbox weapons 0-7 (fp models + fp animations), cyborg fp arms, MP Spartan (`characters\cyborg_mp\cyborg_mp`), grenade models, pickups, projectiles, muzzle flashes, fire-cloud bitmaps |
| `.../disc/maps/dangercanyon.map` | Xbox cache v5 layout (PC map converted by the Halo64 PC expansion), sha256 `60a2ad52...f107c7` | PC weapons: Flamethrower (`weapons\flamethrower\fp\fp`, with its diffuse texture incl. the dragon-head decal) and Fuel Rod Gun (`weapons\plasma_cannon\fp\fp`), their world models, the PC HUD reticle sheet |

Headers are validated (`daeh`/`toof`, version 5, name) before inflating.

## Tooling and provenance

`tools/assets/`
- `halo_ref/xboxmap.py`, `tagdefs.py`, `bitmaps.py` -- verbatim CC0 copies (provenance header
  with the upstream sha256) of `Halo64-PC-Expansion/upstream-20261016-v030/main-45a76cd/tools/n64/`.
  Tag layouts come from Invader's GPL-3 JSON definitions, read in place from
  `Halo64/dependencies/invader/src/tag/hek/definition` (never copied).
- `halo_ref/anim.py` -- copied from `HaloSNES-SuperFX/tools/actor_animation.py` and the maths
  of `study_actor_pose.py` (uncompressed animation channels, node hierarchy, skinning).
- `halo_load.py` -- cache loader adapted from `HaloSNES-SuperFX/tools/halo_assets.py`.
- `render3d.py` -- offline rasteriser adapted from `HaloSNES-SuperFX/tools/render_presentation.py`.
- `nes.py` -- Mesen default 2C02 palette, Lab metric, quantising with ordered dither, 8x16 cell
  dedupe (H/V flips), 2bpp CHR encode/decode.
- `build_sprites.py` -- the pipeline; `check_sprites.py` -- the verifier; `review_sprites.py` --
  the CE-window / NES sheet (`build/previews/sprites/review_before_after.png`).

## The Halo CE camera (what "same size as on the Xbox" means)

From the Xbox decomp (`HaloRecomp/src/decomp-2e376b992e92`):

- `main.c set_window_camera_values()`: `vertical_fov = 2*atan(0.75 * tan(fov/2) * 0.85)`
  (`render_cameras.c render_camera_get_adjusted_field_of_view_tangent` is the 0.85). The
  observer fov is 70 deg (`player_control_get_field_of_view`; the cyborg biped's `camera field
  of view` tag field is 70 deg too), so the vertical half-tangent is 0.4464.
- `render_camera_build_projection()`: y scale = 1/tan(vfov/2), x scale = y scale / viewport
  aspect. Single 640x480 window: horizontal half-tangent 0.5952 (61.6 deg; a plain 70 deg
  camera draws the gun 15 % too small). Two-player split (`compute_subframe_counts`: 1 column
  x 2 rows): 640x240 windows with the same vertical fov, horizontal half-tangent 1.1903: the
  weapon is drawn at exactly half size about the window centre and the horizontal field
  doubles (the right end of a gun that is cut by the single window's edge becomes visible).
- `first_person_weapons.c first_person_weapon_draw()` draws the fp model and the hands with the
  window's render camera (graph origin = camera position, graph forward = camera forward); only
  the z range / stencil differ. So the renderer puts the camera at the fp graph origin with
  exactly this projection, and the resulting 640x480 (or 640x240) image is where CE shows the gun.

One "wide" 2560x960 render per pose (the single window is the middle 1280x960 at 2x, the
split window is the whole image at half size). NES mapping: CE window px to NES px is
`x*224/640`, `y*192/480` (single; 8:7 pixels make 224x192 display as 4:3) and `x*224/640`,
`y*96/240` (split, 224x96 = 8:3). The single-player view is 224x160 (screen y 32-191): the same
mapping with 16 view px cropped off the top and the bottom, so the gun is cut 16 px earlier at
the bottom. Anchor: bottom-centre of the view (dy 0 = first row below the view, dx from x=128).

## Scale search (one scale per weapon and view)

Two per-weapon placement knobs exist for guns whose widest rows are the forearm at the very
bottom of the view (the 8-sprite line is the only hard wall): `sink` (NES px the single-view
frame sits lower than CE, so those rows leave the view) and `overflow` (NES px of a right-anchored
gun allowed past the right view edge). The flamethrower uses `sink=12, overflow=8`: x0.52 -> x0.70
in the single view; the gauge box loses its right ~8 px (the red bar stays visible). Nothing else
uses them.

Every frame is drawn on the whole view canvas (224 x 160 single, 224 x 96 split, plus 7 columns
on the right because a cell may start at the last view column: `dx <= 111`): there is no frame
box, only the view's own edges clip the gun, and a reload / melee pose that moves the gun keeps
every visible part. The CE silhouette is mapped at `k` x the true CE scale, anchored like CE
(the view bottom = the window bottom less the cropped rows; weapons CE cuts at the right edge are
anchored to the view's right edge, the pistol / plasma pistol keep their proportional x).

`k` is ONE value per weapon and view: the largest (0.01 steps, coarse-to-fine) at which the
idle, fire and fire2 frames fit **solid**: <= 8 sprites on every scanline (6 on the 16 lines
around the view centre, where the reticle's two sprites sit), cells placed freely (greedy covers
from the top and from the bottom edge, plus the 8-phase column grid; the cover with the lowest
per-line count wins), <= 44 entries / 2 KB single, <= 24 entries / 1 KB split, the R3 rule
below. Every other pose (alt = reload / overheat / pump, melee, the grenade throw poses, the
objective swing) uses the same `k`.

**Transient poses, no flicker.** A transient pose (alt = reload / overheat / pump, melee, the
grenade throw poses, the objective swing) has a bigger entry budget (56 entries / 64 cells
single, R3 rule unchanged; 28 entries / 32 cells split: `FP_MAX_SPRITES_TRANSIENT`,
`FP_SPLIT_MAX_SPRITES_TRANSIENT`) and must fit solid like every other frame: nothing flickers
(all `*_flick` tables are (0, 0); the engine's flicker support is unused) and no body cell is
ever cut by a budget. A pose that does not fit at the weapon's scale gets a slightly smaller scale
of its own (0.02 steps; `scale_per_pose` in the manifest, shown as "x0.nn" in the tables), and
the reload / melee frames are chosen as the most compact frame of their clip that still shows
the gun (reload: the smallest silhouette within +-6 frames of the configured one keeping >= 70 %
of its gun pixels; melee: the smallest-silhouette swing frame keeping >= 60 % of the most gun
seen, with the gun inside the view). Effect cells (flash, brass, smoke, glow overlays beyond the
glow cells) never set a scale: they take the sprite slots left on their lines, nearest the
muzzle first, and are trimmed otherwise.

**The body sets the scale.** The shared scale comes from idle / fire / fire2 bodies only. A fire
pose (recoil / pump) whose silhouette is more than 20 % larger than the idle's is replaced by
the idle pose with the fire effects (shotgun, flamethrower); fire2 is the next fire-animation
frame when it stays within 15 % of the fire pose, otherwise the same pose with the alternate
effect variant (`fire_pose` / `fire2_pose` in the manifest).

**Why not 1.0 everywhere:** 8 sprites x 8 px = 64 px of sprite coverage per scanline. At true
CE scale the Assault Rifle's solid rows are ~106 px wide, the shotgun's ~150 px: no cell layout
can draw those with sprites. Wide-bodied weapons therefore sit at 0.35-0.66 of CE size in the
single view, narrow / diagonal ones (pistol, plasma pistol, plasma rifle, needler) at
0.80-0.99. Going further needs background tiles for the gun body (no BG palette is free) or
wider-than-8 sprite lines (hardware).

## Transient poses: the whole weapon (`reframe_pose`)

CE's melee / reload clips put the camera so close that most of the weapon is outside the window
(the flamethrower bash showed ~20 % of the gun). A transient pose (reload / alt, melee, grenade
throw, the objective swing) whose gun model shows less than 70 % of its projected area inside the
single window is re-rendered with a wider virtual camera (`fov_scale`: the same pose and motion,
the gun pulled back along the view axis) at the smallest widening of 1.25 .. 4.0 that shows >= 97 %
of the gun. For such a pose the view window is anchored to the gun box (its right edge 6 px from the
view's right edge, its bottom just under the gun) and the arm beyond the gun box (+4 %) is not drawn
(the arms would otherwise cross the whole view and break the 8-sprite line). The on-screen size is
then whatever the 8 sprites per line allow for the whole weapon (at most 64 px wide on any
scanline), reported in the manifest as `fov_scale` per pose and the per-pose scale (NES scale /
fov_scale = size vs CE's true close-up size). Poses that already showed >= 70 % keep CE's camera
(sniper, rocket launcher, shotgun, plasma rifle melee / reload, the needler and plasma pistol melee,
both grenades).

## Fire frames: one solid fireball (`FX_MERGE`, `fx_flicker`)

Effect pixels that fall inside a gun cell's rectangle are drawn by that cell: when they fill at
least 35 % of its free area the cell takes the effect palette with the flame painted over the gun
(the nozzle lit by the fire; its gun pixels are pushed toward the flame colour so they land on red /
orange, never black), otherwise they hide behind the gun's edge. The remaining effect is cut into
its own cells and, where a line is full, thinned from its far edge 2 px at a time until every cell
fits (a slightly narrower ball instead of a ball with gaps); the flamethrower ball also sits on the
nozzle tip rather than around it. Only if effect cells still do not fit may they alternate (group
A / B, fire / fire2 frames only, never a gun cell): in this build no frame needed it (all fire
frames are 100 % solid).

## Layers, colours, effects

- Body layer: the fp render (gun + Master Chief arms), object-id ink lines where hands meet the
  gun and between material regions, the model's own panel lines (depth discontinuities of the
  render, darkened), olive gloves, Covenant bodies pushed toward their ramp hue, a contrast
  stretch per pose followed by a tonal split: the body's luminance is posterised around its
  median (soft sigmoid, width a quarter of the interquartile range) onto the ramp's dark and light
  colours (70 % ramp colour, 30 % of the CE hue), so the lit and shaded halves of the gun always
  land on different ramp entries whatever the CE hue is (Covenant purples used to collapse onto
  the dark entry); the hands get the same split with their own ramp (`hand_split`, 0.75 for the
  flamethrower whose arm model carries the tank: forearm and glove dark, dome light); internal
  detail lines (texels under 62 % of their 5x5 neighbourhood on the gun body: grooves, vents,
  seams baked into the texture) are drawn in ink like the model's panel edges (`line_ink`); a
  floor so no lit body pixel collapses to black (dark parts become the ramp's dark colour), silhouette cleanup (islands under 6 px
  removed, detached pieces under a quarter of the main silhouette removed, pinholes up to 4 px
  filled), one 1 px black outline (not along the view bottom). Human guns use `gunmetal`
  `$0F $2D $10` (dark + light metal with black ink). Per-cell palettes: body cells the weapon's
  body palettes (`gun_pals`), cells that are mostly hand (>= 25 % hand pixels) the hand palettes,
  accent-material cells (`accent_mats`, >= 40 %: displays, gauges) the accent palettes, region
  cells (`region_mats` / `region_hue`, >= 30 %: the flamethrower's mossy patches) the region
  palette; a body cell never takes a glow / effect palette.
- Glow layer: self-lit parts (`glow_mats`: needler `luminous` / `core` and the Assault Rifle's
  ammo display (`display` / `numbers` / `ar data` / `icons`, lit cyan, SP1 = olive + cyan; its
  flash uses SP2 only) always, plasma rifle / pistol `luminous` / `amber` and the fuel rod
  displays in the fire frames) lit toward the glow colour. Body cells that are >= 85 % glow pixels are drawn as glow cells (`glow_pals`, e.g. the
  needler's pink needle tips); the remaining glow pixels get separate overlay cells only where
  the line budget allows (dropped otherwise, never recoloured into the body). So the needler
  body stays violet, only its needles are pink.
- Effect layer (fire / fire2; the flag cloth in every frame), composited **behind** the gun and
  listed after the body cells: muzzle flash (source `flash h ar fp` / `flash h generic muzzle` /
  `flash h pistol` bitmaps at the `primary trigger` marker), ejected brass at the `primary
  ejection` marker (AR, pistol; sniper / shotgun estimated), sniper smoke wisps, rocket exhaust
  puffs, plasma vent steam, Covenant muzzle glows, the flamethrower jet (11 fire-cloud puffs
  from the nozzle toward the reticle plus a bright core; fire2 reseeded). The faint halo of a
  flash is pushed toward the effect's edge colour so outer cells take SP2 red/orange (or
  blue/green). Effect cells use `fx_pals` (SP1 and/or SP2 / SP3), never SP0.
- Decal overlay (flamethrower): the dragon face, drawn in front (see below).
- Entry order (front to back): decal, glow, body, effects; then flicker groups A and B.
- Flamethrower dragon-head decal: the decal's UV box (350,150)-(425,255) of the real
  `weapons\flamethrower\bitmaps\flamethrower` diffuse is located on screen with a mask render
  pass (it is on the tank's left flank, mostly behind the hand in the idle pose). Sampling it at
  NES size left an unreadable grey patch, so the face is drawn as an iconic pixel face at a fixed
  size (16x12 single, 10x8 split) centred on that plate: black outline with the snout corner cut,
  white zig-zag teeth and a white eye painted into the body layer (light grey `$10`, those cells
  locked to SP0), and the red gape (`$16`) as an overlay cell in SP2 drawn in front of the gun.
  The gape covers only the front 8 px of the mouth so the face costs one sprite per line.

Palettes (`weapon_palettes`, 10 x 8 bytes to $3F10..$3F17 while weapon `w` is held; SP2 / SP3
are the fixed team palettes `$0F $16 $27` / `$0F $11 $27`):

| id | weapon | SP0 | SP1 | fx palettes | look |
| -- | --- | --- | --- | --- | --- |
| 0 | Assault Rifle | gunmetal `$0F $2D $10` | olive_cyan `$0F $18 $2C` | SP2 | dark / light gunmetal with ink, olive gloves, cyan-lit ammo display (glow cells), red/orange flash, brass |
| 1-4 | Pistol, Sniper, RL, Shotgun | gunmetal | olive_cream `$0F $18 $38` | SP1, SP2 | dark / light gunmetal with ink, olive gloves, flash: red/orange (SP2) with a pale-yellow core (SP1), gold brass |
| 5 | Plasma Pistol | navy_periwinkle `$0F $02 $22` | olive_green `$0F $18 $2A` | SP1 | blue-violet body (best mean dE vs CE of all ramps), green glow / vents |
| 6 | Plasma Rifle | navy_periwinkle | olive_cyan `$0F $18 $2C` | SP1, SP3 | blue-violet body, cyan / blue glow |
| 7 | Needler | plum_violet `$0F $04 $14` | olive_pink `$0F $18 $25` | SP1 | plum / violet body (body cells SP0 only), olive hands, pink needle cells |
| 8 | Flamethrower | gunmetal | olive_lightgrey `$0F $18 $10` | SP2, SP3 | dark / light steel with black ink (hoses, nozzle, seams); moss cells on the dome (the dome is part of the arm model: cells with >= 35 % lit greenish texels, `moss_on='hands'`, never over the face plate, take SP1 = olive shadows under the same light grey; at the shipped scale few cells qualify, so the dome reads as steel), dark forearm / glove (hand split 0.75 + ink), gauge box on SP2 (red bar, digits; the right ~8 px of the box are past the view edge in the single view), fireball orange / red (SP2) with a gold core (SP3), dragon face |
| 9 | Fuel Rod Gun | plum_violet | olive_green | SP1 | plum / violet body, green rod window / muzzle glow |

`grenade_palettes` (2 x 8 bytes, load while throwing): SP0 olive `$0F $08 $18` (hands), SP1
azure `$0F $11 $21` (plasma glow). SP1 rows are stored `$0F, light, dark` (colour 2 = the
light colour): the reticle tiles draw their lines in colour 2, so the same tiles read in the
weapon's light colour under SP1 (`reticle_table`, attr 1) and red `$16` under SP2
(`reticle_red_table`, attr 2, the "target in range" reticle) without any extra CHR. Lines thicker than 1 px get a black core, so every coloured reticle pixel has black on both sides (a double ring): the red variant still reads over red Spartans, whose dark colour is the same `$16` (`build/previews/sprites/reticle_review.png`: SP1 on teal | red over the red 40 px Spartan | over the blue one). Body cells
never bleed: in a glow cell (>= 85 % glow pixels) the body pixels between the glowing parts are
ink, and in a hand-only palette the gun pixels of a hand cell take that palette's dark colour.

## Results (scale = fraction of the true CE size; c = cells, s = sprites, l = max per line incl. both flicker phases, f = flicker A+B, drop = effect / overlay cells dropped for the budget)

Single view (224x160, <= 8 per line, <= 44 entries):

| id | weapon | scale | idle | fire | fire2 | alt (kind) | melee |
| -- | --- | --- | --- | --- | --- | --- | --- |
| 0 | Assault Rifle | x0.62 | 19c 8l fx-2 | 29c 8l fx-2 | 26c 8l fx-3 | 21c 8l (reload) | x0.38 18c 8l |
| 1 | Pistol | x1.00 | 15c 6l | 28c 7l | 26c 7l | 30c 6l (reload) | 16c 4l |
| 2 | Sniper Rifle | x0.54 | 22c 8l | 25c 8l | 24c 8l | 25c 8l (reload) | x0.36 15c 8l |
| 3 | Rocket Launcher | x0.53 | 28c 8l | 26c 8l | 25c 8l | x0.27 15c 8l (reload) | x0.49 42c 8l |
| 4 | Shotgun | x0.58 | 17c 8l | 18c 8l | 18c 8l | 17c 8l (pump) | x0.54 37c 8l |
| 5 | Plasma Pistol | x0.99 | 23c 8l | 36c 8l fx-1 | 33c 8l fx-1 | 31c 6l (overheat) | x0.51 18c 8l |
| 6 | Plasma Rifle | x0.84 | 26c 8l | 26c 8l fx-1 | 28c 8l | 22c/23s 8l (recoil) | x0.48 10c 8l |
| 7 | Needler | x0.78 | 40c/43s 8l fx-17 | 40c/43s 8l fx-17 | 40c/43s 8l fx-17 | 21c 7l (reload) | x0.34 20c 8l fx-4 |
| 8 | Flamethrower | x0.70 | 15c 8l | 29c/31s 8l | 28c 8l | x0.44 15c 8l (reload) | x0.30 19c 8l |
| 9 | Fuel Rod Gun | x0.66 | 41c/42s 7l | 42c/44s 8l fx-1 | 41c 8l | x0.58 37c 7l (overheat) | x0.30 20c 8l |

Split view (224x96, <= 8 per line, <= 24 entries):

| id | weapon | scale | idle | fire | fire2 | alt (kind) | melee |
| -- | --- | --- | --- | --- | --- | --- | --- |
| 0 | Assault Rifle | x1.00 | 18c 8l fx-1 | 24c 8l fx-2 | 22c 8l fx-2 | x0.94 19c 8l (reload) | x0.78 18c 8l |
| 1 | Pistol | x1.00 | 7c 4l | 11c 5l | 10c 5l | 9c 3l (reload) | 6c 2l |
| 2 | Sniper Rifle | x0.85 | 19c 8l | 21c 8l | 21c 8l | 21c 8l (reload) | x0.79 21c 8l |
| 3 | Rocket Launcher | x0.49 | 20c 8l | 18c 8l | 18c 8l | x0.31 12c 8l (reload) | 15c 6l |
| 4 | Shotgun | x0.84 | 14c 8l | 15c 8l | 15c 8l | x0.80 13c 8l (pump) | 27c 8l |
| 5 | Plasma Pistol | x1.00 | 10c 5l | 17c 7l | 14c 6l | 11c 3l (overheat) | x0.88 18c 8l |
| 6 | Plasma Rifle | x0.79 | 14c 8l | 14c 8l fx-1 | 14c 8l fx-1 | 13c 8l (recoil) | x0.77 11c 8l |
| 7 | Needler | x0.65 | 22c 8l fx-8 | 22c 8l fx-9 | 22c 8l fx-9 | 5c 3l (reload) | 22c 8l fx-3 |
| 8 | Flamethrower | x0.70 | 14c 8l | 17c 8l | 17c 8l | x0.44 13c 8l (reload) | x0.60 19c 8l |
| 9 | Fuel Rod Gun | x0.53 | 24c 7l | 23c/24s 7l fx-1 | 23c/24s 7l | x0.49 20c 7l (overheat) | 17c 7l |

"fx-n" = effect / glow-overlay cells dropped for the line or entry budget (best-effort by design);
"**cut-n**" = body cells cut at the gun's far end because the frame exceeds the 44 / 24 entry
budget at the weapon's scale (melee swings, a few reload / overheat poses) — `docs/WEAPON-AUDIT.md`
lists the clipped pixels per frame. Per-frame details are in
`build/work/sprites_manifest.json` (`views.<view>.frames`: cells, sprites, flicker, dropped).

Grenade throws (`grenade_frame_table[_split]`, 2 types x 3 frames: wind-up, throw,
follow-through) use the pistol fp graph's `first-person throw-grenade` clip (its left arm is
free): frame 0 = grenade held in the fist at the chest (lifted 110 CE px: the clip keeps it below
the single view's bottom crop), frame 10 = forearm from the lower left reaching up toward the
centre with the grenade in the fist, frame 26 = open hand at the lower right, grenade gone
(lifted 50 CE px). One scale per type at which all three fit solid (<= 32 cells, no R3, no
flicker): frag x0.58 (11 / 23 / 14 cells) single and x0.85 (6 / 21 / 9 cells) split, plasma
x0.62 (7 / 23 / 16 cells) single and x0.87 (5 / 20 / 9 cells) split. Frag frames use SP0 olive only; the plasma
grenade is blue (`pg body` override) in SP1 azure with a blue/white glow behind the hand.

Objective carry (`objective_frame_table[_split]`, flag / skull x idle / fire = melee swing):
`weapons\flag\fp\fp` and `weapons\ball\fp\fp` with their own fp graphs. In CE's flag carry
the forearm crosses the whole view and the cloth hangs far above the screen, so the carry is
cropped to the fist on the pole at the right of the view (CE x >= 330, anchored right) and a
team cloth (red with a gold band, SP2; the engine sets attr 3 for blue; ~30 px wide in the
single view, a solid front layer, never dropped) is hung from the visible part of the pole above
the fist. Flag x0.58 (42 / 31 sprites) single, x0.82 (24 / 19 sprites) split;
skull (bone override, SP0 `bone` light grey / cream) x0.38 (18 / 8 sprites) single, x0.72 (22 / 12 sprites) split. Palettes in
`objective_palettes` (2 x 8: SP0 pole / bone, SP1 olive hands).

## CHR layout (`sprites.inc`, pages relative to `SPRITE_CHR_BASE`)

| pages | register | content |
| --- | --- | --- |
| 0-79 | R2+R3 | single view, weapon `w`, column `f` (0 idle, 1 fire, 2 alt, 3 fire2): `weapon_frame_pages[4w+f]`, 2 KB each (tiles `(2c)|1`, c < 64; R3 = page + 1) |
| (see `sprites.inc`) | R2(+R3) | then single melee (10 x 2 KB), single grenade throws (6 x 2 KB), single objective carry (4 x 2 KB), split weapons (40 x 1 KB), split melee (10), split grenades (6), split objectives (4) |
| 180 | R3 ($1400) | `PICKUP_PAGE`: world pickup icons, item ids 0-16 (32/32 cells), tiles `(64+2c)|1` |
| 181 | R4 ($1800) | `ACTOR_PAGE`: Spartans (32/32 cells), tiles `(128+2c)|1` |
| 182 | R5 ($1C00) | `FX_PAGE`: reticles, projectiles, flame puffs, world grenades, muzzle flash, explosion (32/32 cells), tiles `(192+2c)|1` |

`SPRITE_CHR_PAGES = 183` (183 KB <= 192 KB). Every page table holds page numbers relative to
`SPRITE_CHR_BASE`; `WEAPON_BASE_PAGE`, `WEAPON_SPLIT_BASE_PAGE`, `MELEE_*`, `GRENADE_*` equates
mark the starts. A single-view frame that uses <= 32 cells only touches its first page.

**R3 mid-screen switch (single view).** R3 is the pickup page for most of the screen; the engine
switches it to the frame's page + 1 with a mid-screen IRQ. So in a 2 KB chunk cells 0-31 hold
the upper part of the frame and cells 32-63 only the lowest part: cells are ordered by the top
row of the highest sprite that uses them, frames with <= 32 cells use cells 0-31 only, and the
R3 region may not start above `FP_R3_TOP_MIN` = dy -56 (a frame that would is rejected by the
scale search). `weapon_r3_top` (10 x 4), `melee_r3_top` (10), `grenade_r3_top` (6) and
`objective_r3_top` (4) give the smallest dy of the sprites using an R3 cell, `$7F` when none.

**Flicker tables.** `weapon_flick[_split]` (10 x 4 x 2 bytes: count A, count B per frame, in
`weapon_frame_pages` order), `melee_flick[_split]` (10 x 2), `grenade_flick[_split]` (6 x 2),
`objective_flick[_split]` (4 x 2); (0, 0) = no flicker.

## Actors (R4, `ACTOR_PAGE`, 32/32 cells)

Model `characters\cyborg\cyborg` (from the `cyborg_mp` biped), animation graph
`characters\cyborg\cyborg`, holding the world Assault Rifle at the `right hand` marker, armour
colour-changed red; visor baked flat gold. Rendered front-on with a near-orthographic 6 deg
camera. CHR is shared by both teams: cells use attr palette 2; for blue players the engine sets
the palette bits to 3.

| size | walk0 | walk1 | dead |
| --- | --- | --- | --- |
| 40 px | `stand rifle move-front` 0 (8 spr) | frame 10 legs spliced under frame 0 upper body (8 spr) | `stand landing-dead` 41, low camera (6 spr) |
| 28 px | frame 0 (4) | h-mirror of walk0 (no new tiles) | landing-dead 41 (4) |
| 18 px | frame 0 (3) | h-mirror | -- (`$0000` in table) |
| 10 px | frame 0 (1) | h-mirror | -- |

## Pickups (R3, `PICKUP_PAGE`, 32/32 cells, attr 2/3, no demotions)

Four pickups are hand-drawn pixel art in the team palette (`PICKUP_ART`, ported from the API
worker's pickup-art patch): the Oddball skull (16x12, mirrored: one cell), the shotgun (24x7, 16x7
fallback), the flamethrower (16x8) and the fuel rod gun (16x10). Black ink, team colour (SP3 blue /
SP2 red) for the gun metal, gold (`$27`) for the one accent each (pump, pilot light + tank, rod
window, bone). The other 13 are model renders as before.

Rendered from each item's world model: long guns in a 3/4 view from above, muzzle right,
pistol / plasma pistol / needler / grenades / health pack turned further, spheres / ball / flag
front-on. Gun metal is tinted toward the blue ramp ("cold steel"). Symmetric items are padded to
16 px and mirrored. The Oddball is the `weaponsallall` skull seen from the front (bone override,
gold in the team palettes: no white slot), the flag is the pole from `weaponslaglag` with a waving
banner (red, gold band) on its base plate (attr 2; the engine sets 3 for blue). Sizes: AR 24x10, Pistol 12x12, Sniper 24x6, RL 24x9, Shotgun 16x5, PP 16x14, PR 16x10, Needler 16x15, Flamethrower 10x10, Fuel Rod 16x9, Frag 8x10, Plasma grenade 8x8, Overshield 16x14, Camo 16x14, Health pack 16x10, Oddball 12x12, Flag 16x16. The page is full, so Flamethrower, Fuel Rod, Shotgun use their fallback boxes.

**[API worker proposal, task 3; not in this tree]** `api-worker/03-pickup-art/pickups.patch` replaces
the four weakest renders with hand-drawn pixel art in the team palette (`PICKUP_ART`, `pickup_art()`;
k = black ink, b = team colour, g = gold): Oddball skull 16x12 (symmetric, so 1 cell by h-flip),
Shotgun 24x7 (3 cells, 16x7 fallback), Flamethrower 16x8, Fuel Rod 16x10. The page stays 32/32 with
no demotions; `body_gun` composites keep the renders (art is used only when it fits the box).
Review: `api-worker/03-pickup-art/pickup_review_4x.png`.

## FX (R5, `FX_PAGE`, 30/30 cells; cells 30 and 31 are the motion-tracker blip dots written by `tools/build_chr.py`)

| item | source | size | palette |
| --- | --- | --- | --- |
| Rocket | `weapons\rocket launcher\projectile\projectile` | 14x6 (2 spr) | 2/3 |
| Plasma bolt | procedural blue glow | 8x6 | 3 |
| Needle | `weapons\needler\projectile\projectile`, flat pink | 8x3 | 2 |
| Frag / plasma grenade (world) | grenade world models | 6x7 / 8x7 | 2 / 3 |
| Fuel rod blob | procedural glow (gold: no green in SP2/SP3) | 8x7 | 2 |
| Flame puff 0 / 1 / 2 (`flame_puff_table`) | `cloud fire` sprite 12 (tight core) / procedural tongues / procedural billow with red edges and dark tips | 8x8 / 14x16 / 20x24 | 2 |
| Plasma grenade flicker, stuck glow (`grenade_world_table`) | procedural blue glow with a white core (one shared cell) | 8x8 | 3 |
| Muzzle flash (world) | `flash h ar fp` seq 6 | 8x8 | 2 |
| Explosion 0/1/2 | `fire cloud` sprites 3/20/40, fire-tinted, h-symmetrised | 8x8 / 16x16 / 16x16 | 2 |
| Reticles 0-9 | PC `hud_reticles` sequences per weapon; sniper `hud_reticles_scope` 0 | 16x16 (2 spr) | 1 |
| Red reticles 0-9 (`reticle_red_table`) | the same tiles, attr palette 2 (SP2 colour 2 = `$16`) | 16x16 (2 spr) | 2 |

`body_gun_table` ("body carries its gun", `.word body_gun_0..9`, 0 new tiles): each composite is
the 28 px dead body's own entries (`actor_28_dead`, R4) plus that weapon's ground pickup entries
(`pickup_N`, R3) one sprite row above the body (dy -32..-17, no scanline shared with the body rows,
so the per-line count is the body's 4 or the pickup's 2-3). Every entry carries palette attribute 2
and the engine ORs the team; the gun is drawn with the body's team palette like a ground pickup.
The engine draws a composite only while its whole extent is above the R3 switch line (the gun row
uses R3). Review: `build/previews/sprites/body_gun_review.png` (each composite at 4x, red and blue).

Engine side (oam.s `body_gun_ptr`): a body uses `body_gun_table[it_id]` only while its drop is live and
the entry is non-zero; a 0 entry means "no composite" and the body and drop draw apart. When
`sprites.s` has no `body_gun_table` at all, `tools/build.py` adds a stub of ten 0 words (and, if
`reticle_red_table` is missing, a copy of `reticle_table`'s words), printing `sprites.s: no ... yet`.
So an older or partial sprite build still links. CHR options for the composites:
`api-worker/06-chr-space/RESULT.md` (worker design note; recommends a stacked R3+R4 composite, 0 tiles).

## Output format

- `assets/gen/chr_sprites.bin` (183 KB): layout above. `sprites.inc` sets `SPRITE_CHR_BASE = 192`
  unless the includer defines it first (`tools/build.py` assembles with `SPRITE_CHR_BASE=64`). Exports `FP_VIEW_W/H`, `FP_SPLIT_VIEW_H`, `FP_FRAME_W/H`,
  `FP_SPLIT_FRAME_W/H` (largest opaque extents), `FP_MAX_PER_LINE = 8`, `FP_MAX_SPRITES = 44`,
  `FP_SPLIT_MAX_SPRITES = 24`, `FP_SINGLE_PAGES = 2`, `FP_SPLIT_PAGES = 1`, `FP_R3_TOP_MIN`,
  `WEAPON_FRAMES = 4`, `WFRAME_*`, `WALT_*`, `GRENADE_*`, `PROJ_*`, `FLAME_PUFF_FRAMES`.
- `src/gen/sprites.s` (`.segment "RODATA"`): `sprite_palettes`, `weapon_palettes` (10 x 8),
  `grenade_palettes` (2 x 8), `weapon_frame_table` (10 x `.word idle, fire, alt, fire2`),
  `weapon_frame_pages` (10 x 4 bytes), `weapon_alt_kind`, `weapon_cells_used` (10 x 4),
  `weapon_r3_top` (10 x 4), `melee_frame_table` (10 words), `melee_frame_pages`,
  `melee_cells_used`, `melee_r3_top`, `grenade_frame_table` (2 x 3 words), `grenade_frame_pages`,
  `grenade_cells_used`, `grenade_r3_top`, the frame / pages / cells tables again with `_split`,
  `actor_frame_table`, `actor_heights`, `pickup_table`, `projectile_table` (11 `PROJ_*`),
  `flame_puff_table` (3), `grenade_world_table` (4), `explosion_table`, `muzzle_flash_world`,
  `reticle_table`, `reticle_red_table` (same tiles, attr 2), `body_gun_table` (only when emitted;
  build.py stubs it otherwise). Metasprites: `.byte count` then `dy, tile, attr, dx` (signed), earlier entries
  in front (decal overlay first, gun body cells, effect cells last). First-person anchor = bottom
  centre of the view; actors/pickups = feet; projectiles/fx/reticles = centre.
- Previews `build/previews/sprites/`: `<name>_1x.png` / `_4x.png` for all 182 metasprites
  (first-person frames on the 224x160 / 224x96 view over teal $0C, a colour no weapon palette
  uses, so every opaque pixel is visible), `contact_sheet.png` and
  `sandbox_sheet.png` (everything at 3x / 2x with names), `ce_scale_compare.png` (per weapon and
  pose: CE 640x480 to 256x192 and 640x240 to 256x96 next to the NES frame on a neutral view at
  the same display aspect), `flamethrower_closeup.png` (CE PC render vs. NES frames at 4x),
  `review_before_after.png`. Details: `build/work/sprites_manifest.json`.

## Verification

`check_sprites.py` re-reads only the generated files, maps each metasprite's tiles through the
MMC3 bank registers its page tables imply, decodes the 2bpp CHR, renders with the palettes from
`sprites.s` and requires an exact match with every `_1x.png` (both flicker groups drawn), plus:
<= 8 sprites per line for solid + A and solid + B, idle / fire / fire2 without flicker, <= 44 / 24
entries, cells inside the view (`dx` -112..111), the `*_r3_top` values, no page shared, the FX
tables, <= 192 pages.

`audit_weapons.py` renders every first-person frame NES-exact from `sprites.s` +
`chr_sprites.bin` with the engine's rules (OAM order, the reticle's two sprites after the gun,
hardware drop of the 9th sprite on a line, emit clipping, flicker as both phases) and compares
it with the CE reference at the same scale and camera: silhouette IoU, fill coverage (NES-opaque
/ CE-opaque inside the gun silhouette, >= 0.97), clipped
pixels (reference pixels inside the view that are not drawn, excluding the view edges), islands,
detached pieces, straight-edge cuts (a long straight silhouette edge that is not the view edge
and not in CE), bleed pixels (body pixels in a glow / effect palette), mean CIE Lab distance vs
CE, dark fills (thick black regions over 6 px where CE is not dark), a detail score (edge-map F1
of the NES render vs the CE reference inside the gun, >= 0.35 and >= 90 % of the stored baseline
`build/work/review/detail_baseline.json`, written with `--set-baseline`), the number of colours
used, flat pixels (7x7 single-colour neighbourhoods where the CE reference has an edge; <= 64 px or 10 % of the compared body area, whichever is larger, so the big smooth Covenant bodies are not failed for being smooth), max per line, flicker counts; writes
`docs/WEAPON-AUDIT.md` and `build/previews/sprites/weapon_audit.png` (CE | NES phase A | NES
phase B | problems).

## Known limits / not verified

- Not run on hardware or in Mesen by this pipeline: OAM placement, the one-line OAM Y offset,
  R2/R3 page switching per view, the mid-screen R3 switch, flicker phase toggling, the
  split-screen palette reload and the grenade / objective palette loads are the engine's job.
- Scale: wide-bodied weapons cannot reach CE size with sprites (see "Scale search"); transient
  poses that cannot meet the 25 % flicker cap at the weapon scale use their own smaller scale
  (marked in the tables), so a reload / melee can shrink slightly against idle.
- Audit (`docs/WEAPON-AUDIT.md`): 116 of 120 frames pass every check; the four misses are mean
  colour distance only (needler reload 35-37, plasma rifle melee 41, plasma pistol split idle 36):
  poses that show the gun's shaded underside, where two ramp colours + black cannot follow CE's
  mid-greys (no straight cuts, no black fills, no detached pieces, no budget cuts anywhere).
- Effects (muzzle flash halo, brass, smoke, glow overlays beyond the glow cells) are best-effort
  and partially dropped where the 8-per-line budget is used by the gun ("fx-n" in the tables).
- The pickup skull is a gold blob at 16x12 (team palettes have no white; see the worker's pixel-art
  proposal under Pickups); the flag pickup's
  thin pole quantises dark; the AR's cyan display costs the AR its pale flash core (SP2 only).
- The flag carry is a deliberate crop (fist on the pole at the right with a drawn cloth); CE's
  own first-person carry shows the forearm across the whole view and no cloth.
- **[API worker finding, task 6]** CHR collisions (radial: fixed, pages 247/248; blips: open): the radial menu art (`RADIAL_PAGE = 236`, pages
  236/237) lies inside the sprite block (pages 64-246) on the split-view Frag throw frame 3 and Plasma
  throw frame 1 (sprite pages 172/173). `build_chr.py` writes the tracker blip dots into sprite page 32
  (abs 96), but the engine draws blips with R5 = `FX_PAGE` cells 30/31 (FX art). Pages 247-255 are free.
