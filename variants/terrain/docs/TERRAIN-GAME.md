# Native terrain game integration

The active objective is the complete multiplayer game with native terrain,
structures, combat and map coverage. This integration is an intermediate
checkpoint, not a completed game or a hardware-qualified release.

The October 28 sandbox integration brings across the main game's weapon
charge/reload/vent/ready cues, timed Needler supercombine and splash, projectile
ownership, persistent death records and visible-pickup cache fixes. Weapon art
is freshly regenerated with the walking/frame-bound fixes; displayed pixels
are compared with linked ROM art in both view sizes. Native corpses retain
their death floor independently of a respawned owner's newer floor. Their
source sight and feet projection use that saved floor. OAM draw-order scratch
shares tile-key storage only after view composition has finished, preserving
the 24-entity capacity and the battery-save region.

The shared sky decoration, distinct player names and per-profile pistol auto-fire
option are also integrated. Native sky drawing runs in bank 47 after terrain
attributes are built, preserving occupied foreground quadrants. Optical trigger
handling uses the main game's press, release, repeat and charged-shot rules.
Its native frame routine runs in bank 0 through the fixed-bank far-call helper;
weapon classification and optical probing return to the caller's mapped bank.
The native build passes the 21 actual emulated Zapper scenarios, including
release during an upload wait, cancelled charges and blocked firing states.
`tools/test_weapon_cues.py` additionally verifies seven real reload transfers
and fire lockouts, three energy-weapon reload rejections, reload sample playback,
and charge start/hold/release playback against actual APU registers and ROM bytes.

Build `tools/build.py --terrain-game` to produce
`build/terrain-game/haloce_terrain.nes`. The normal front end, gameplay source,
sprites and audio remain in the ROM. Blood Gulch uses streamed native terrain;
the other map selections currently use the Classic renderer. The standalone
terrain demos and the earlier live-overview package remain separate artifacts.

`--terrain-game --terrain-map sidewinder` and `--terrain-game --terrain-map timberland`
build separate variants under `build/terrain-game-sidewinder` and
`build/terrain-game-timberland`, named `haloce_terrain_sidewinder.nes` and
`haloce_terrain_timberland.nes`. Each variant uses native terrain for its named
map and Classic for the other selections. IDs come from the existing map config.
These are development variants: topmost terrain alone cannot display their
under-roof spawns correctly. They have not passed map visual acceptance.

Use the existing game controls. Hold Select and press Start for the live map.
While that map is open, hold A and press Select to cycle PLAY / DETAIL / FAST
and return to the match. Reopen the map to see the current quality label.
PLAY is the boot default. The separate terrain walkers still use A+Select
directly; this chord throws a grenade during ordinary gameplay.

## What changed

The renderer reads the same source height, floor, colour and mathematical ray
tables as the walking experiment. Camera coordinates come from the real game's
actor state. It computes four columns of temporary colour samples at a time,
chooses each attribute quadrant's palette and emits combo tiles directly into
the game's existing staging buffer. Upper and lower tile rows are independent;
the lower half's reversed storage is respected when uploading it.
The camera offset is read from the source multiplayer biped's standing camera
height (0.62 source world units) and quantized in each map's height units.
Heading interpolation retains the game's finer angle/fraction. Normal, 2x and
8x ray fans are computed from mathematical anchors. Full scope-control, aiming
and visual acceptance remain required.

Human yaw is now sampled after each live NMI's controller read and consumed by
the main thread between native rendering blocks. Turning acceleration and
normal/2x/8x sensitivity therefore follow controller time instead of the number
of world ticks processed after a slow render. World ticks do not turn humans a
second time. Respawn, native teleport and display resume initialize the sampler
from the completed actor pose. This ports stable main-lane commit f464e8f into
the native build; it does not make the still-slow terrain picture responsive.

Queued frames retain their own CHR and sprite-bank metadata until the uploader
takes them, following main-lane commit 69eefb2. A delayed NMI inherits enabled
IRQs after the previous blanking handler retires its scratch state. The yaw
sampler's interrupt scratch is preserved across that handler. Four spare BSS2
bytes hold desired yaw; two spare WRAM bytes and eight unused bytes immediately
after the save checksum ($7FB7-$7FBE) hold queued graphics metadata. The profile
and variant save layout is unchanged. Cold team setup and frame publication
were moved between resident/game banks to fit the existing ROM layout. These
ports apply only to the native builds, preserving the normal Classic binary.

Temporary Classic ray arrays provide the 384-byte workspace for four current
ray vectors, 160 depth samples, 160 colour samples and tracing state. Heading
interpolation and the scoped centre are cached once per view. The
collision map, actors, projectiles, items, bot flow fields, profile data and both
display buffers retain their existing locations. Classic ray heights are still
computed for sprite occlusion; matching terrain/elevation occlusion is pending.
Twelve formerly free CPU-RAM bytes hold eight actor floor heights and four
query variables. Source movement queries use world trace scratch rather than
the renderer's live ray/depth arrays.

The 512 KiB PRG / 256 KiB CHR MMC3 layout is retained. A renderer smaller than
2 KiB is replicated at A000 in banks 35-46, allowing R7 to select native data
while code executes at identical addresses. Data is packed into the remaining
6 KiB of each bank. Heights use one byte and colour codes four bits. Banks 36-39
hold fields, 40-41 projection, 42 floors, and 43-45 rays. Blood Gulch's two source
base span payloads occupy the data tails of banks 35 and 46. Quarter-field near
projection tables occupy spare aligned pages in banks 41 and 45. R6 stays with the
audio driver, including asynchronous DMC playback. The linker and packer bound
the kernel size and verify all replicated copies.
Direct collision records add 6,560 bytes in bank 34's data tail and spare bank
42 space. The optical probe's code at the beginning of bank 34 is retained.
Uncommon columns fall back to the complete visual span records.
Tile encoding lives in BANK00; PLAY and FAST reuse paired pixel contributions
and reduced histograms. DETAIL retains its independent four-pixel samples.

At each 16-pixel block boundary and during base tracing, the renderer yields
to the real game's bot,
simulation and projectile code. This keeps controls, combat and timers advancing
at 30 Hz while a picture is being calculated. HUD differences are also queued
between blocks, with a bounded 40-byte packet to retain NMI timing margin.
HUD work runs after simulation ticks rather than rebuilding unchanged state
between them. Quality is captured at view start
so a mid-render change cannot mix sampling modes in one picture.

## Current evidence and limits

`tools/test_terrain_game.py` and `--split` drive the exact full ROM through its
menus into Blood Gulch, move both players, hold fire, observe ammo consumption
and participant damage, exercise all three quality modes and scope camera
fixtures, and compare streamed
colours, per-pixel depths, palette quadrants and tile codes against an independent
source-data
reference. They check simulation cadence, R6 ownership, every OAM DMA byte and
NMI scanline margin.
Pass `--map sidewinder` or `--map timberland` to test the other variants.
Timberland includes a source-floor stream camera fixture and requires visible
water samples to match the reference. Scope fixtures explicitly control the
camera fan; they do not establish weapon-input acceptance. Quality/scope
fixtures advance by completed views so a slow picture cannot skip a mode.
The test requires at least thirteen completed views and 1,400 game frames;
its duration can increase with renderer cost. Passing it is not FPS acceptance.

`tools/test_overview.py --terrain-game` and `--terrain-game --split` check the
map entry/return, live actor markers, all eight arrow headings, deaths, firing
flashes, per-frame CHR interrupts, palette/profile preservation and the actual
A+Select quality control. Receipts and images stay under build/terrain-game.
Add `--terrain-map sidewinder` or `--terrain-map timberland` for those variants.

`tools/assets/bake_terrain_structures.py` extracts spatial floor/ceiling/roof
columns from the actual 778 opaque source triangles of each Blood Gulch base.
The variable-span payload retains up to three stacked solid intervals per column,
with row RLE decoding checks and bounded height quantization. Runtime packing
uses direct two-byte column descriptors and shares identical slab records.
Both bases occupy 8,436 bytes including row offsets, column indices and slabs.
The packer decodes every descriptor against the original source intervals.
The native renderer traces these solid
intervals before encoding each block. A depth buffer preserves passages below
roofs and resolves base/terrain occlusion. Tracing stops when nearer samples
cover the entire column. Direct lookup removes the per-sample RLE scan and
uses 2,670 fewer bytes than the previous indexed runtime representation.
A conservative segment/box check skips bases outside a ray's expanded bounds.
Both changes preserve the original solid intervals and sampling resolution.
Exact actor sight queries also reuse the conservative height envelope for
fine cells after the coarse pass becomes inconclusive near a base. Cells whose
entire enclosing tile lies below both eyes need no banked ground/solid query;
all inconclusive cells still use the original exact source-column traversal.
These spatial intervals also supply the first native
base floor and collision queries; they are not a camera-frame collection. Fixed
six-byte column files are diagnostic approximations, while the variable-span
payload retains the additional slabs. Outputs stay under build/terrain-game/structures.
`tools/test_terrain_game.py --structure-fixtures` (also with `--split`) checks
source room cameras facing four directions in each base, entrance corridors and
outside approaches. These fixtures deliberately move only the camera. They do
not establish actor traversal, source appearance or door/collision acceptance.
Group binary headers identify exact camera/depth comparisons; pipeline screenshots
can show an earlier view while the completed staging buffer is being uploaded.

Blood Gulch actors now retain a selected floor layer. Near its bases, movement
checks the centre and four corners of a conservative standing-body footprint
against the source intervals, limits upward steps and requires headroom over
the entire body. Body height and radius come from the source multiplayer biped
tag. Floor selection distinguishes room floors from roofs; it also supports
valid room columns absent from the old coarse grid. Approaches use the finer
128-cell ground field. Farther outdoor movement and bot navigation still use
the Classic grid. This is not complete native-map collision or gravity.

Direct collision lookup and a cache of unchanged source-column footprints
reduce query cost. Spawn, teleport and Classic-grid movement invalidate that
cache. Native teleporters use the source flag coordinates, exit facing and a
height gate; a ground-level approach no longer triggers a snapped roof cell.
Their trigger rectangle is a local approximation, twice the source body radius.

`tools/test_terrain_game.py --collision-fixtures` (also with `--split`) drives
forward controller movement with scripted start poses and headings. Eight cases
cover both entrance corridors, blocked walls, lower rooms missing from the coarse
floor grid, and both roof teleporters. Source-body intersection checks use the
recorded actor positions and heights; teleporter checks require exact source
exit coordinates and facing. The player is protected from death in these cases.
Ordinary combat, quality and input checks remain separate tests.

`tools/test_terrain_clip.py` calls the actual 6502 segment/box helper in an
isolated emulator. Its 10,166 cases include both bases, map-edge cameras,
cardinal and angled rays, stationary rays and signed endpoint overflow. A
rejection must never discard any of the original 32 coarse endpoint box hits.

`tools/test_terrain_game.py --profile` records emulator-owned execution-byte
counters and filters them to assembler opcode spans. These are opcode fetch
counts, not cycle timings or a retired-instruction trace; repeated fetches can
contribute to them. `--profile --structure-fixtures` keeps a separate fixed-camera
profile. At checkpoint 8468501e, against 744cff08, thirteen completed structure
views require 2,088 rather than 2,545 emulated game frames (18% less time).
Their 182 camera/colour/depth group records are byte-identical. Renderer-region
opcode fetches decrease by 14%, and the base-column decoder's by 49%.
This measures one controlled emulator fixture, not general gameplay FPS or
physical hardware performance. The replicated renderer kernel is 1,862 bytes.
The yaw integration runs that camera fixture in 1,666 game frames, with the same
182 camera/colour/depth records and identical renderer-region fetch counts to
8468501e. Its live actors follow different input trajectories, so the additional
time reduction is not an isolated renderer-speed measurement.

`tools/test_control_matrix.py --rom build/terrain-game/haloce_terrain.nes --map 10`
and `--split` exercise actual serial controller reads across NES, southpaw, SNES
adapter and mixed layouts, all ten sensitivities, and normal/2x/8x yaw. The SNES
test model latches buttons when the controller strobe falls; polling assertions
compare that snapshot rather than a later input event. The tests check each yaw
increment and verify that rejected bounded read retries retain the previous
valid controller state. The latch model follows the
[controller protocol](https://www.nesdev.org/wiki/Standard_controller).
They also check
the interrupted program bank, absence of a second turn in world
ticks, and the living player's camera heading. They do not establish complete
weapon scope-button or optical-controller acceptance.

`tools/test_terrain_pipeline.py` and `--split` change all ten main-thread graphics
metadata bytes immediately after each frame is published. They require the
uploader to consume that frame's original metadata and check that all 183 bytes
of the battery-save payload remain unchanged throughout the stress run.
The stress test runs at least 4,000 game frames and waits for four completed
graphics jobs; a bounded timeout fails if those jobs never complete. It does
not treat an incomplete slow-render window as a successful ownership test.

Native actor sight now traces the continuous segment between source eye heights
through the complete solid intervals. Base roofs and interior gaps participate
in bot acquisition, assisted hitscan, melee targeting and red-reticle selection.
Candidates hidden by source geometry cannot mask a farther visible candidate.
This is an initial visibility integration: horizontal assist still supplies the
target, and complete vertical aiming, hitboxes and projectile elevation remain
unfinished. Native actor sprites now use source floor heights for their foot
anchors and trace visibility from the rendered camera's actual eye snapshot.
The standing simulation actor can move between rendering and OAM construction;
that newer position is never substituted for the camera. This currently hides
the whole actor when its eye sample is blocked; partial body clipping remains
unfinished. Corpses use a lower visibility sample above their source floor.

Conservative upper envelopes and cached clear ground cells can prove visibility
without walking every fine column. Inconclusive cells retain exact column
crossings and height interpolation. Body-footprint caches use source-field
boundaries outside bases and quarter-field boundaries near source solids.
Bot perception checks its forward half-plane, searches nearest candidates first,
and runs every 16 world ticks, staggered by actor. Movement, tracking and weapons
continue on world ticks. This reduces CPU cost at the expense of slower new-target
detection; it is a development tradeoff, not final bot acceptance.

Simulation catch-up consumes a bounded snapshot of at most four ticks per render
yield. It cannot loop indefinitely while the first terrain buffer remains black.
Native solo uploads reserve one extra column of NMI timing margin. The normal
Classic build retains its original upload budget. Shared October 28 weapon,
audio, sprite and UI fixes intentionally change the earlier Classic binary.

`tools/test_terrain_combat.py` executes the real 6502 queries against independent
source-interval intersections: 28,521 point checks, 3,740 sight segments, 600 bot
selections across four headings, and 500 actual assisted hitscan damage checks.
The shot fixtures include both bases and outdoor terrain, clear rays and blocked
rays. These tests disable interrupts in their RAM harness; the full-game,
controller, overview and asynchronous-upload tests cover concurrent execution.
`tools/test_terrain_actors.py` checks 8,019 signed floor projections, including
extreme heights and three zoom settings, plus 259 saved-floor corpse anchors,
then executes actual OAM construction for 800 mixed live/dead source scenes at
four headings. These include 411 different-floor scenes and both clear and
obstructed actor samples. A respawned corpse owner's current floor deliberately
differs from its saved death floor. Its camera actor is
deliberately somewhere else, testing the independent rendered-camera snapshot.
It also checks every one of the 41 possible terrain projection rows at normal,
2x and 8x magnification (123 real 6502 queries). Scoped terrain now magnifies
vertical offsets around the optical centre as well as narrowing the ray fan;
actor foot anchors magnify by the same factor. Very distant offscreen anchors
saturate safely before signed coordinate overflow. `--structure-fixtures
--scoped-structures` additionally compares scoped base rendering with the
source reference. The minimum simulation-cadence gate passes the current heavy
fixtures; this does not establish an acceptable picture rate.
The ordinary Blood Gulch tests also inspect displayed world pixels above the
HUD and weapons, guarding against the black first-buffer regression.

The picture rate is still low and is not yet accepted as the playable default.
Blood Gulch produces substantially less than one solo picture per second
in the mixed-quality camera matrix with six bots. Simulation targets 30 Hz;
speed results are bound to the exact ROM in each test receipt. Passing the
minimum simulation-cadence gate does not establish playable picture cadence.
Frequent coarse/fine structure yields keep simulation debt bounded; source
slab sharing and conservative local-height proofs reduce unnecessary scans.
Physics initially caused a large regression; direct lookup and footprint
caching reduce it, but performance is still unfinished. The heightfield-only
variants run faster, but still lack their source
interiors and have not passed visual acceptance. Split
screen has a separate budget and remains slower. This is a performance problem
to improve, not a target or a physical-device result.

Outdoor movement reuses an initialized floor while the actor remains in the
same source field cell outside the expanded base neighbourhood. Generated
bounds assert a full field-cell margin around source solids. Unknown floors
and field boundary crossings still query source heights. The real 6502
movement comparison exercises 3,000 cases against Classic positions/carry
and independent source ground heights, including 810 blocked cases. It skips
2,017 floor queries in that fixture. Changed simulation timing changes live
controller trajectories, so elapsed mixed-game picture timings do not isolate
the cost reduction of this optimization.
Paired execution uses 2,448,459 CPU cycles against 2,564,832 for actual Classic
movement followed by an unconditional source query (4.54% less). The comparison
omits the old path's native dispatch overhead, favouring the baseline. Interrupts
are disabled for this measurement; it does not establish gameplay picture rate.

The directional scenery objects have not yet been ported into this streamed
renderer. Source base layers now draw and support initial floor/collision paths,
but source appearance, complete collision, gravity and multilevel traversal remain
unfinished. Complete actor body clipping, projectile
elevation, terrain-consistent weapon interactions,
scope-control acceptance, all-map native coverage, objective acceptance
and complete save/audio/device qualification remain required work. Existing
Classic game logic is reused; its presence does not prove all those features
work correctly with the new geometry. Normal non-terrain builds remain available.

Run Python in isolated mode with bytecode disabled before imports, as shown in
TERRAIN-WALK.md. Native source inputs are reused from the private walking build;
build that first if its generated data is absent.
For Blood Gulch, run `tools/assets/bake_terrain_structures.py` after preparing
the walking source inputs and before building the native game. All generated data stays
ignored. No media is included in these source changes.

For the installer, use `tools/prepare_terrain_game.py --source-maps <staged-v5>
--definitions <Invader-HEK-definitions> --map bloodgulch
--expected-source-sha256 <validated-digest> --build`. It regenerates native
fields, floors, rays and base solids without a standalone demo or cached
landmark artwork. The shared game assets must already have been regenerated
by the installer; this step marks that responsibility separately. The receipt
lists source and definition hashes, generated files, ROM/build-manifest hashes
and all 19 lobby IDs with native versus Classic status. Explicit environment
paths are honored by both source geometry and floor-mask generation. A clean
source-only workspace test exercises this path without developer assets or a
neighboring source project. Sidewinder and Timberland are optional separate
native profiles; neither implies that all 19 maps have native geometry.


The fresh common-asset checkpoint uses the installer's regenerated 13-bank
source-derived audio, captions, sprites and map data. Its Hang 'Em High sky
palette matches the shared map configuration. Source base queries now use a
64-byte row index: empty world rows skip the base scan, and a supported row
selects its only possible base before the existing fine origin/extent and
solid-interval checks. Generation rejects overlapping base row ranges. The
optimization adds no actor RAM and does not simplify collision or rendering.

In the exact split collision fixture, the fresh baseline ran 1,287 simulation
ticks in 3,075 game frames (about 25.1 Hz) and failed the existing cadence gate.
The row-index build runs 1,312 ticks in 2,878 game frames (about 27.4 Hz) and
passes it, with the same eight body/roof fixtures, 3,351 solid checks and two
roof teleport checks. This is a controlled fixture result, not a guarantee of
30 Hz or acceptable picture cadence. Shared routing qualification and complete
game/hardware acceptance remain open.


## Shared-core checkpoint and paired base acceptance

The frozen native build retains its renderer, map geometry and palette recipe.
Shared fixes recheck the display OAM owner before selecting an output page,
keep a scaled negative zero movement component at zero, and track both bot
coordinates in the stuck watchdog. The watchdog stores each bot's actual
position after recovery. These changes add four bytes of working RAM.

Linked-code checks cover 4,864 movement vectors, eighteen watchdog cases and
nine upload handoff replays in each display mode. Existing native source-pixel,
collision, weapon and controller checks remain required. These are emulator
checks; physical picture cadence and hardware acceptance remain open.

Both Classic and native builds require map-specific paired bases to preserve
the source map's mirror or half-turn relation where the layout is symmetric.
Validate shape, readable entrances, world placement and camera orientation
with their actual mesh and flag pivots. Team tint and markers may differ.
Preserve intentionally different source layouts. This requirement is pending
runtime validation; recording it does not qualify new base artwork.
