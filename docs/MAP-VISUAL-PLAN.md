# Map visuals: preserve Classic and prototype Terrain separately

Decision: keep the existing MMC3 build as **Classic**, and develop **Terrain** as a
separate build from the same gameplay source. Do not add a runtime switch yet.
Different column storage, upload budgets and collision/visibility requirements make
separate outputs easier to qualify and revert. Reconsider a menu switch only after
both modes fit the same cartridge and pass the same hardware gates.

Outputs should be `haloce.nes` and `haloce_terrain.nes`, with separate object folders,
debug symbols, generated assets, saves and test receipts. The original build and
its generated data must remain reproducible. All retail-derived outputs stay local.

## What the reference actually supports

The checked-in local Horizon8 reference's `ARCHITECTURE.md`,
`src/rom/p6-v2-flight/runtime.s`, and `tools/p5b-d1/src/engine.rs` describe a
virtual 150 MHz mapper coprocessor. It is not a drop-in MMC3 renderer.
Its useful transferable ideas are front-to-back height samples, a per-column
hidden-y limit, and height/color fields. Estimates in HORIZON8-AUDIT.md are
projections, not measured performance for this game.

A single height per cell cannot represent bridges over traversable passages,
base interiors under roofs, caves, or stacked catwalks. Use a height field for
outdoor terrain, plus explicit structure/portal layers where needed. A successful
terrain demo alone does not establish accurate visuals for all maps.

## Blood Gulch is the first visual acceptance map for both builds

The current conversion uses 2.2-world-unit cells (roughly 6.7 m), with bases about
5x5 cells and interiors only 2â€“3 cells wide. Roofs are discarded and every wall
uses the same vertical extent. Its boundary exists, but cannot convey the real
canyon skyline. This is why scattered pillars and boxes replace recognizable
landmarks. Merely changing the palette will not fix it.

A read-only source audit found 17 rock scenery instances, two desert trees,
seven ferns, three short broadleaf plants and four large shrubs, plus red/blue
beacons and flag bases. The current scenery conversion only retains selected
collidable rocks/trees. Vegetation without collision must be a visual instance,
not converted into an obstacle. Instance placement flags still need to be applied;
these counts are inventory, not a promise that every instance appears in a match.

For both Classic and Terrain:

1. Extract the **render BSP**, materials, UVs, scenery models and placements in
   addition to collision. Render-only base emblems and detail must survive.
2. Preserve each base's squat outline, roof, ramps, entrances, flag room and
   teleporter location. Use locally finer structure geometry or explicit base
   sectors; do not enlarge a generic grid box and call it accurate.
3. Keep the concrete/metal body recognizable and place the source red and blue
   base emblems/beacons at their real locations. These are persistent map
   landmarks in Slayer too, separate from movable CTF flags.
   Doorways must remain clearly visible, with dark actual openings and contrasting
   source door frames. Check approaches and thresholds, not just a distant outline.
   Prefer permanent coloured sprite markers; a subtle red/blue body tint is an
   accepted fallback where an icon cannot identify the base reliably. A tint must
   remain local to its structure and must not recolour the surrounding scene.
4. Keep the canyon perimeter's continuous silhouette, the valley's terrain
   profile, and source rock/tree/shrub clusters. Decorative plants do not alter
   collision or block shots. Use distance tiers and a fixed visual budget.
   Sky, terrain, canyon and water colours are acceptance requirements for the
   map's identity. Preserve their source appearance while changing the bases;
   temporary geometry-test colours must never become a replacement map palette.
5. Share one source-coordinate landmark manifest between both renderers. Give
   each instance a source identity, transform, material, team marker and collision
   policy, so the two builds cannot drift into different interpretations.

First capture matching source and NES views from: each base approach, each flag
room entrance, both roofs, mid-valley toward each base, the rock formations, the
tree/shrub areas and each canyon end. Compare silhouette and landmark placement
before fine texture detail. Include single and split view. Do not substitute a
fabricated dense forest for the sparse source desert vegetation.
Include a doorway-contrast check and a terrain/sky colour comparison for every
base approach. Base emblems, optional tint and local attribute selection must
not turn the canyon grey or lose the sky/ground distinction. Source water colour
belongs only on actual water surfaces; rock names containing a map-name substring
are not evidence of water.

## Implementation sequence and gates

1. Land the hardware OAM fix and retain build 18 as the rollback artifact. Physical
   NES/CRT and Pocket acceptance remain separate from emulator qualification.
2. Add a source-only visual extractor and comparison captures. Save new terrain
   and landmark data under a separate generated namespace. Preserve all existing
   spawns, items, teleporter connectivity and the Classic map output bytes.
3. Audit CHR/OAM budgets before adding billboards: sprites occupy pages 64â€“246,
   radial art 247â€“248, leaving only seven 1 KiB pages. R2/R3/R4/R5 are already used
   by weapons, pickups, actors and FX. Extra art needs an explicit allocation and
   banking design, not an unchecked extra sprite page. Preserve gun priority and
   the no-flicker rule outside approved firing effects.
4. Add Classic landmarks/base silhouettes through an opt-in prototype build.
   Separate visual geometry from collision. Measure sprite overflow, occlusion
   and per-view budgets before promoting it to the normal Classic build.
5. Prototype Blood Gulch terrain in single view. Retain source floor heights,
   project risers/spans front-to-back, and replace mirrored lower-half composition
   with independent lower-column data. Measure actual cycles and upload bytes.
6. Add structure layers for roof/interior overlap, camera/actor elevation and
   consistent shot/grenade visibility. A visual floor must not imply movement or
   cover which collision and gameplay disagree with. Bots need height-aware
   transitions where topology changes; staying 2D is only safe on unchanged paths.
7. Gate every candidate on zero OAM mismatches, zero misplaced IRQs, at least one
   scanline of NMI margin, no broken views, unchanged interaction tests, and new
   elevation/occlusion checks. Target the existing cadence initially; record any
   measured performance loss. Split view gets its own budget and qualification.
8. Promote one map at a time. Require source-comparison views and physical-device
   acceptance before describing either renderer as accurate or hardware-ready.

## Per-map rollout

| Map | Main visual work | Height-field limitation / additional structure |
|---|---|---|
| Blood Gulch | Both identified bases, emblems, canyon rim, rocks, desert plants | Roof/flag-room overlap needs structure layers |
| Battle Creek | Twin bases, creek banks, rock arch, base roofs | Arch over creek and roof/interior overlap |
| Sidewinder | Snow canyon, ice, U-shaped route, base approaches | Cave/ledge overlaps need sectors |
| Damnation | Covenant materials, ramps, hydro pit, catwalks | Multiple stacked walkable floors |
| Rat Race | Tunnel silhouettes, ramp landmarks, industrial lighting | Upper ramp crossing a lower tunnel |
| Prisoner | Central shaft, platforms, bridges and crates | Stacked floors and transparent/overhead geometry |
| Hang 'Em High | Tombstones, trench, side platforms, high walks | Catwalks over the arena floor |
| Chill Out | Covenant room shapes, raised rooms, ramps | Interconnected floor levels |
| Derelict | Central pit, both rings, outer pods | Upper ring above lower circulation |
| Boarding Action | Both facing hulls, deck openings and void | Several decks per hull; never fill the gap as terrain |
| Chiron TL-34 | Distinct rooms, lab materials and teleporter landmarks | Separate room sectors and portal graph |
| Wizard | Symmetric temple and raised corners | Platform/underpass overlap where present |
| Longest | Corridor proportions, doors, repeating structural detail | Good single-level control case |
| Danger Canyon | Gorge, bridges and identified base structures | Bridge/chasm overlap and base interiors |
| Death Island | Beaches, cliffs, caves and base plateaus | Caves under plateaus and base roofs |
| Gephyrophobia | Bridge silhouette, bases, canyon and side routes | Bridge with lower walkways; not just a height field |
| Ice Fields | Snow terrain, frozen channels, rocks and bases | Ice bridges and caves |
| Infinity | Large valley profile and recognizable large bases | Local base detail cannot fit the current coarse grid alone |
| Timberland | Ridges, stream, pines, rocks and both bases | Base roof/interior overlap and wooded occlusion |

This is an implementation plan. The terrain ROM, new base art, persistent base
emblems and scenery renderer have not been implemented by this change.


## Source-geometry checkpoint (2026-10-25)

The optional-control pass is implemented and emulator-qualified. The controls
ROM has also been copied to the user's EverDrive card, with a matching read-back
hash. Physical results remain pending. Blood Gulch native base rendering is still
in progress; this checkpoint does not describe it as fixed.

`tools/assets/visual_source.py` now extracts the actual render BSP, diffuse UVs,
spatial lightmap UVs/pages, material identities and all scenery transforms into a
separate private namespace. Blood Gulch has 5,790 render vertices, 5,503 triangles,
15 lightmap pages and 50 scenery placements. `build_map_visuals.py` produces source
comparison views with the bases, canyon, rocks, trees and plants. It leaves the
existing Classic generated maps and sprites unchanged. The source input, layout
definitions and decoder tools are hash-bound in the private receipt. Omitted
shader stages, including detail/bump/reflection/animation, are explicitly listed;
the captures are diffuse/lightmap comparisons, not exact original-game renders.

Each base has 830 source triangles including transparent lights; its opaque
structure contains 778. Aggressive mesh reduction introduced nonmanifold edges
and changed topology, so it was rejected. A conservative reduction preserves the
source Euler characteristic and all 28 opening-boundary edges but still requires
696 triangles, exceeding the tentative 240-triangle budget. It is an analysis
output, not an accepted native model.

`base_bsp.py` instead retains the original opaque geometry and splits faces at
partition planes for correct painter ordering. Blue has 467 nodes / 1,062 split
triangles; red has 510 nodes / 1,068 split triangles. Maximum traversal depths are
18 and 20. `check_base_geometry.py` compares a painter-only traversal with the
independent depth-buffered source renderer from 24 exterior, entrance and interior
views at 56x40. All pass: zero coverage differences and numerical-only depth error.
These are offline geometry checks; native rendering, palette constraints, frame
time, sprite occlusion and hardware acceptance have not yet been verified.

The isolated native base build now has a separate output directory and a
bank layout for this geometry. Run `python tools/build.py --map-visuals` to
create `build/bases/haloce_bases.nes`, its own objects, CHR, map, debug file and
manifest. This is an infrastructure prototype: `base_draw` is still a stub and
no native base overlay is called by the game yet. Do not stage it as a base-fix
hardware candidate.

The normal controls ROM rebuilds byte-for-byte to the current controls candidate.
The visual variant restores all 256 combo tiles. It reserves PRG35-46 from the
navigation packer. The current layout places one 8 KiB kernel in PRG46 and the
geometry in full A000-BFFF windows in PRG35-40. A small reader in fixed PRG62
temporarily maps a geometry bank, copies a byte or aligned record, and restores
the kernel before returning. Two link passes resolve fixed-bank symbols and
verify the kernel and every geometry bank in the resulting ROM. This supersedes
the earlier duplicated-code/4 KiB-data layout and leaves PRG41-45 available.
The C000 audio/DMC window is never borrowed: restoring it after an interrupt
would not protect asynchronously playing DMC samples. Current audio data banks
48-61 are byte-identical between normal and prototype ROMs.

`pack_base_geometry.py` packs both original structures without decimation or
shared instances. Local Q10 vertices and Q14 plane normals use 41,712 bytes in
six geometry windows, preserving source-face IDs for later shading. Maximum
vertex error is below 0.00076 source units. An initial Q8 attempt failed the
depth bound; Q10 passes the unchanged per-view coverage/depth criteria.
`python -I tools/assets/check_base_geometry.py --native` decodes the actual
packed records and compares 24 exterior/entrance/interior views against the
source geometry: zero coverage differences, worst 99th-percentile depth error
below 0.00635 source units. This checks packed geometry using the offline
projection; native integer projection/rasterization still needs qualification.

Next: native projection, near clipping, painter traversal and rasterization;
source shading, spatial palettes and permanent team icons; coarse-wall removal
and actor occlusion; then solo/split timing and hardware regression. The controls
build stays available as a rollback artifact. Terrain height fields, source
colors/water, structure layers and baked landmarks remain subsequent work.

Native camera arithmetic now runs on the emulated NES CPU as well. The banked
kernel transforms local Q10 source vertices with Q14 camera rotation and rejects
signed-coordinate overflow before projection. Its scratch block belongs to the
caller; gameplay integration must wait for both staging buffers to be free before
using either as scratch. It preserves the separate audio/DMC bank throughout.
The runtime gate checks 14,528 world/camera cases, including every packed vertex
in 24 cardinal views, sampled oblique views, and explicit overflow boundaries.
All pass, alongside 13,464 projection-only cases, 252 arithmetic fixtures and a
byte-for-byte read of the entire geometry stream with NMI/music enabled.

Projection uses an exact 16-iteration division path when the quotient fits in a
word, and multiplication stops after the multiplier's final set bit. The measured
projection-only mean drops from about 4,237 to 2,397 CPU cycles per point. Camera
rotation plus projection averages about 5,639 cycles in this test. These timings
include interrupts and are primitive costs, not a gameplay frame-rate result.
Near-plane edge intersection also runs in the native kernel. It clips crossing
edges at depth 128 Q10, handles full signed-word endpoint spans, preserves the
inside endpoint, and rejects non-crossing edges without changing either point.
All 1,000 corner, exact-plane, invalid-direction and deterministic random tests
pass. Full polygon clipping, traversal, rasterization and integration are still
pending; this is not a completed base-fix ROM. The next hardware candidate must combine completed
base visuals and the latest optional-control fixes, as requested.

The native triangle scan converter now writes the same column-major combo tiles
used by the game. It accepts signed Q4 screen vertices, samples pixel centres,
and uses half-open edges so adjoining polygons do not leave cracks. Rational
edge stepping needs multiplication/division only during edge setup; span filling
writes paired chunk pixels and preserves the other row in each tile. Solo and
both split layouts retain their existing mirrored lower-half buffer format.
An early pixel-bound check rejects subpixel/offscreen faces, and only the covered
row interval is initialized and visited.

The CPU gate compares all 1,024 destination bytes for 450 independent edge-function
fixtures, covering both windings, fractional edges, degenerate triangles, extreme
coordinates, all four colours and both staging addresses. It also checks workspace
and destination guards, including actual CPU writes below the RAM window where
an ordinary read-back cannot validate a guard. These tests pass with no differences.
Arithmetic fixture operands now come from the emulator harness rather than taking
up the common runtime page; the same 252 operations and expected results remain.

Twenty-four complete base views also pass pixel-exact comparison, through 15,189
native triangle calls. Their tile buffers are decoded into local previews under
`build/previews/base-native-raster/`. These are NES CPU raster outputs, **not game
screenshots**: view setup, partition ordering and polygon clipping are still done
by the host fixture, and shading is a temporary two-tone geometry aid. They do
not establish native traversal, source texture fidelity or gameplay integration.
Source-view drawing averages about 6.20 million CPU cycles, with a maximum of
8.34 million. The earlier unbounded-row pass averaged 9.67 million. Even the
improved result is too slow for gameplay; hidden-surface rejection and compatible
surface merging need qualification before a hardware candidate can be produced.

The source material inventory also stops matching water words as substrings of
map names: `beavercreek boulder` is rock, whereas the dedicated water shader or
explicit water/stream/river/creek words identify water, with bed surfaces excluded.
Blood Gulch's private source inventory was regenerated with this correction; its
geometry counts and original source-media hash remain unchanged.

The raster kernel now also supports front-to-back rendering with a separate
280-byte covered-chunk mask. It rejects a fully covered bounding rectangle before
edge setup and writes only uncovered pixels on partially visible spans. Masked
and ordinary painter modes pass 900 byte-exact triangle cases, including seeded
coverage, both staging addresses and both split-screen positions. Mask contents
and surrounding guards are checked as well as the tile buffer.

For the same 24 complete source views, reversing the host-prepared command stream
and using native coverage produces exactly the previous far-to-near reference
pixels. Average raster cost drops from 6.20 million to 2.56 million CPU cycles;
the maximum drops from 8.34 million to 3.24 million. That is useful progress but
still too slow for the existing game cadence. Native visibility traversal,
vertex caching, face preparation, source shading and game integration are not
established by this host-prepared raster test.

Near-to-far partition traversal is now native too. A bounded software stack
stores 21 frames (root depth zero, maximum depth 20), without CPU recursion.
The normal/distance decision compares the full fixed-point dot product rather
than truncating it to a signed word. Node/face indices, stream extents, traversal
budget and stack depth are checked before use. A face callback remains to be
connected to native preparation and drawing; traversal alone renders no pixels.

All 25,560 emitted faces match the independent expected order across the same
24 source cameras. Empty and malformed descriptors are also tested: 27 traversal
cases pass with no errors or stack-guard changes. Twelve direct record-reader
cases cover valid first/last bytes, aligned records, zero/excessive lengths,
invalid banks/windows, and records that would cross into C000. Invalid requests
leave destination bytes unchanged. The harness checks kernel bytes after every
fixed-reader return and continues checking the separate audio window with NMI
and DMC enabled. Full native gate: zero failures.

Batched node reads reduce mean traversal cost from about 3.09 million to
2.23 million CPU cycles, with a maximum of 2.62 million. Combined traversal and
raster costs still exceed the game budget, and vertex preparation is not yet
included. Preserve the visibility and caching work in the plan; these results
do not establish a playable combined build. The normal ROM was rebuilt and its
hash remains unchanged by this isolated renderer work.

Native face preparation is connected to traversal through mode byte127=1.
It bounds face/vertex IDs and record offsets, reads the packed triangle and
vertices, transforms them on the NES CPU, and retains the original source-face
identity. A 32-entry direct-mapped cache keeps both camera-space coordinates and
wide projected coordinates; it must be cleared whenever the camera, focal length
or base descriptor changes. Its 512 bytes fit in the other staging buffer, with
the walk header/stack and face scratch separate from the raster scratch.

The new wide projection preserves signed 24-bit offsets instead of saturating
individual coordinates before polygon clipping. It supports the game's focal
range through 5120 Q4; invalid depth/focal requests leave outputs unchanged.
This preserves the information needed to clip close and zoomed doorway faces.

The expanded CPU gate passes 252 wide-projection cases and 3,580 standalone
face-preparation cases, including oblique/zoomed views, cache collisions/reuse,
near points, malformed descriptors and overflow. Preparation preserves the full
128-byte walk block and the scratch-buffer guards. It also runs complete native
walks with preparation enabled for all 24 source cameras: all 25,560 faces match
independent expected order, camera coordinates, wide coordinates, near flags and
source IDs. The host supplies one camera/descriptor per view, not a per-face
command stream, in this integrated geometry gate.

This integration does not yet clip and draw those faces. Its mean cost is about
12.19 million CPU cycles per complete base walk/preparation, maximum 13.14 million,
before rasterization. Visibility/LOD and rendering-budget work remain essential;
this result is not a playable base-fix build. Merely relaxing the existing mesh
reduction's plane-error bound did not solve the budget: even large bounds leave
roughly 250 triangles while preserving topology, and no relaxed model has passed
the visual acceptance gates or been adopted. Normal generated maps remain intact.

An isolated hardware colour probe can now be built with
`python -I tools/assets/build_terrain_smoke.py` and checked with
`python -I tools/test_terrain_smoke.py`. It creates a standalone CNROM with four
static heightfield views, clearly labelled on screen. Controller port 1 A/B or
the D-pad advances once per press. It does not replace either game build or
implement playable terrain, source base structures or scenery.

Its private 128x128 height field uses the same Blood Gulch world frame as the
Classic map, at half the cell size. Actual surface triangles supply height,
diffuse texture and spatial lightmap samples; missing samples remain explicit.
Height rounding error stays within half a Q4 field unit (0.034375 source units).
Collision-selected floors are stored separately from the topmost terrain.
The colour fit considers individual lit texels because a single ground material
contains both grass and sand. Warm sandstone and olive colour candidates avoid
the neutral grey averages that erase those cues; actual water has a dedicated
blue pair when present. Blood Gulch has no water samples in this field.

The probe applies real 16x16 NES attribute constraints and preserves the original
sky colour across all four terrain palettes. Four views use 139/142/136/140 tiles,
below the 256 background-tile limit. Emulator validation checks every loaded
nametable, CHR and palette byte, the four-view cycle and held-button behaviour:
170 frames, five loads including wraparound, zero failures. Physical NES colour
acceptance is pending. The coarse field and two-colour attribute regions still
lose texture detail; these static views do not validate runtime performance,
terrain-aware gameplay/occlusion, foliage landmarks, caves or base doors.

The source-base geometry path now connects native traversal, cached preparation,
near-plane polygon clipping, viewport clipping and triangle drawing through walk
mode2. Mode1 remains preparation-only. The polygon workspace occupies160 bytes
at raster+272, separate from the live walk and cache. It retains signed24-bit
projected coordinates until clipping, handles both single/split view heights,
and uses exact24x24-to48 multiplication and48/24 division for large crossing
edges. A bounded16-bit operand path handles ordinary edges with the same result.
Triangles whose points are all in front of the near plane reuse their cached
projections instead of repeating transformation/projection.

`python -I tools/test_base_polygon.py` passes6,415 byte-exact clipping/projection
cases, including3,660 source triangles, near-plane equality/crossings, signed-word
endpoint extremes, zooms, both viewport heights and invalid focal/height requests.
Workspace guards and persistent inputs are checked with NMI enabled.

`python -I tools/test_base_scene.py` supplies one camera/descriptor per view and
lets the NES CPU traverse, prepare, clip and rasterize all faces. All24 complete
source views pass:25,560 faces,24 full1KB stage buffers,24 coverage masks, no
failures,23,275 NMIs. The tests cover both bases, entrance/interior/approach
cameras, normal/2x focal lengths and solo/upper-split/lower-split staging layouts.
Kernel restoration is checked after every banked geometry read. Actual write
callbacks guard the lower RAM boundary; below6000 is not readable work RAM and
must not be verified by reading back a sentinel. CPU stage-buffer previews are
under the private `build/previews/base-native-scene/` directory.

This path currently uses flat colour2 to verify geometry. It is not the final
source shading and does not yet run from the game's `base_draw` entry. It also
lacks the terrain/actor occlusion integration and permanent red/blue markers.
Mean complete-base cost drops44.12 million to28.88 million CPU cycles after
cached-projection reuse and the bounded arithmetic path; maximum36.24 million.
That is still far too slow for gameplay. Visibility reduction and source-derived
LOD must address the amount of work, not merely optimize arithmetic. Keep this
full source path as the visual reference while qualifying those reductions;
neither this result nor the static terrain probe is a combined hardware fix.
The existing full native primitive/preparation gate still passes with zero
failures, including55 DMC frames, and the normal game ROM is byte-identical.

The native walk now stops when nearer opaque faces have covered every view
pixel. A monotonic cursor in walk44/45 avoids rescanning already full mask bytes;
this adds only a bounded mask scan plus a failed-byte check per drawn face.
All24 reference stage buffers and masks remain identical. Emitted faces drop
25,560 to13,880; average complete-base work drops28.88 million to17.93 million
cycles. The maximum remains36.37 million, so this does not solve exterior views.
The full primitive/preparation regression still passes with NMI and DMC enabled.

`python -I tools/assets/bake_base_lod.py` now prepares a source-derived distance
LOD input without changing either game build. Each original base has32 view
directions at two source-camera distances (12/24 units), with diffuse texture and
source lighting captured at48x24. The16x8-unit view plane is centred on the eye
horizon. Two-bit texels distinguish transparent1 from opaque black0 and the two
grey metal shades2/3. A monotonic luminance lift keeps shadowed exterior walls
readable with three NES levels, while preserving lighting/texture order and
leaving true black and geometry alpha intact. The selected grey pair is10/2D;
sky, grass and canyon palettes have not been changed by this asset preparation.

Each view also records a conservative nearest-depth offset per column for future
occlusion work. All128 colour streams round-trip exactly; all depth offsets fit
the signed Q4 format. The entire128-view payload is43,008 bytes, with no geometry
replacement or cross-team instancing. The full mesh path remains the reference.
This is currently bake-only: native bounded drawing, camera/parallax qualification,
interior handling, terrain/actor occlusion, palette assignment and game integration
remain required. Do not deploy it as an implemented base fix. The next concrete
step is a budgeted native directional-view drawing path checked against the source
views, then integration with the latest optional controls in the game candidate.

The first bounded directional-view drawing primitive is now native too.
`python -I tools/test_base_lod.py` checks396 cases using all128 source captures,
both staging addresses, solo and both split layouts, clipped/scaled source maps,
opaque black versus transparent pixels, arbitrary initial stage contents and
invalid buffer/layout requests. Entire stage buffers, cached source bytes, input
maps and surrounding guards match the independent reference with zero failures.
It uses the other free staging buffer for a336-byte frame cache and256-byte
workspace, so it does not require overwriting the live collision map.

Measured drawing cost averages118,758 cycles, maximum303,745 across the fixture
scales. These numbers exclude frame-bank loading, game projection, view selection,
occlusion, attributes and integration; they are not a game frame-rate result.
The native gate uses host-prepared source lookup maps. Empty source rows and
clipped destination columns are still traversed and are candidates for bounded
work reduction before gameplay integration. The combined hardware candidate
remains incomplete. The5-percent usage checkpoint rebuilds and preserves these
development artifacts without calling them completed base or terrain fixes.

The directional drawing primitive now skips completely transparent source rows
and destination columns whose source lookup is invalid. With the original396
fixtures, average drawing cost falls118,758 to84,271 cycles with identical bytes.
Opaque black is kept distinct from transparency, including fully black/transparent
synthetic frames. This optimization changes no palette or game state.

Native perspective generation is implemented in `base_lod_project.inc`. It takes
camera-space depth/lateral in Classic-grid Q8.8, focal length in Q4 chunk units
and the actual solo/split height. It generates pixel-centre source lookups using
integer quotient/remainder stepping, avoiding division per output sample. Signed
24-bit origins retain near/zoomed geometry before viewport clipping. Invalid
depth/focal inputs and widths beyond the bounded16-bit scale contract return a
fallback status; interior handling remains a separate required integration.

The initial `pack_base_lod.py` bring-up used a distinct BGLOD format with a
64-byte header and a 43,008-byte directional payload.
The header binds view dimensions/order, both independently sourced base centres
in Classic-grid coordinates, plane dimensions and grey shades. Its data
banks and separate native kernel were verified after linking. The full mesh
reference build remains available independently. `tools/build.py --base-lod`
creates `build/base-lod-game/haloce_base_lod.nes`. This initial stage added data
and the kernel before the live draw hook. The current integration is described
below; these bring-up measurements are retained as historical evidence.

The native frame loader copies all336 bytes through21 aligned16-byte fixed-bank
reads and restores the kernel after each read. The expanded native gate passes
1,169 cases with zero failures, including both complete-ROM loading/drawing and
loading/native-projection/drawing for every source view. All5,376 record returns
restore the correct kernel bytes; the asynchronous audio/DMC bank remains intact.
Entire stage buffers, perspective maps, cached source bytes and guards match the
independent reference. Combined fixture cost averages84,987 cycles, maximum380,393;
this mixed workload is not a gameplay frame-rate measurement. Live world-camera
rotation, directional/tier selection, occlusion, localized attributes, permanent
red/blue markers and game integration are still required before hardware testing.


### Map-specific base layouts and bounded filtering

Structure visuals must retain each map's actual entrances, roofline, footprint,
materials and source lighting. Shared drawing code accepts those differences;
source recipes in `tools/assets/base_visual_profiles.py` select distinct source
building triangles rather than generating a common building shape. Team identity
comes from that map's CTF objective/flag markers, replacing coordinate thresholds
in the new capture path. Unsupported maps require a reviewed recipe explicitly.

Battle Creek (`beavercreek`) now has independent blue/red source captures. Their
729 and 689 opaque building triangles differ. Connectivity separates 20 detached
ladder/landmark triangles from the base assemblies; those landmarks still belong
in the surrounding map. Bounds/pivots come from the respective meshes. Its
32-by-16 source-unit capture plane and signed Q3 depth differ from Blood Gulch's
16-by-8/Q4 recipe. All 192 Battle Creek views pass the no-clipped-silhouette check.
These are draft source assets; Battle Creek is not enabled in the game renderer.

The visual target is the existing in-game Blood Gulch treatment: readable wall
planes, distinct dark entrances and roof shapes, with team markers. Isolated
captures need review at actual game size and in their terrain context before
promotion. Battle Creek's new 96x48 captures use four samples per axis, covered
linear-light colour filtering and fixed map exposure. This reduces texture alias
noise and changing contrast between angles, but does not establish art acceptance.
Blood Gulch's current payload remains unchanged. Other maps default to a separate
output folder and cannot overwrite the main Blood Gulch input.

`test_base_visual_profiles.py` also pins Blood Gulch's previous payload hash and
checks input immutability, geometry ownership, shading, payload round trips and
coverage. New diagnostics report 99 legacy Blood Gulch captures touching a frame
edge, primarily at the nearest tier. That limitation remains visible in the
receipt; the current payload is preserved byte-for-byte. Improving its capture
span together with runtime projection is follow-up work, not a completed fix.

Visual wall filtering no longer copies each structure into a 128-cell buffer.
During the existing render-only interval, reserved E1..EF cells retain the
original low wall ID while the DDA skips them. Restore strips only those codes.
The map producer rejects E0..EF; existing hill and teleporter ranges are left
unchanged. Game ticks do not run in this interval, both staging buffers must be
free, and NMI input/audio never read the collision grid. The input validation
accepts bounded regions up to 64x64 and rejects empty/out-of-map regions before
writing. Overlapping regions restore correctly without a shared-footprint limit.
No permanent RAM was added. Current Blood Gulch regions remain source-derived.

`test_base_filter.py` covers 15 region pairs: normal, full-grid, narrow, corner,
overlapping, disabled and invalid. It checks 274,432 cell states, including 9,008
hidden-wall states and 16,432 preserved special-cell checks. Solo/split game tests
continue to compare full output and attribute masks against independent source
texels, and restore the complete original collision grid before gameplay resumes.
A survey of all 19 map grids finds no reserved-code conflict. The existing profile
estimates roughly 4.22 FPS solo and 2.14 split; hardware feel remains unqualified.

Next integration must carry each map's source pivot, grid transform, dimensions,
depth scale, capture tiers, material choices and frame pointers through the packer
and runtime. The current packer still builds the reviewed Blood Gulch game path.
Do not apply Battle Creek frames using Blood Gulch projection constants. A local
lossless compression probe for all 384 frames measured 38,528 bytes for legacy
Blood Gulch and 41,648 for the new Battle Creek draft, with exact byte round trips.
The 80,176-byte total leaves room to investigate a multi-map package within the
current reserved data banks. A decoder, larger source cache, per-map projection,
terrain context and native runtime selection still need implementation and
qualification; the existing 48x24 loader must reject these larger frames.

### Fitted Blood Gulch captures in the combined game

`python -I tools/build.py --base-lod --fit-base-lod` produces the separate
`build/base-lod-fit-game/haloce_base_lod_fit.nes`. The legacy output and its
source captures remain unchanged. The optional format-3 payload keeps each
48x24 colour/depth record and adds a four-byte projection-plane record per
view. Native drawing uses that view's width and vertical centre; it does not
stretch a larger capture using the old plane dimensions.

All 192 fitted source views contain the complete perspective-projected base
geometry with a transparent border. The minimal width and integer-row crop
offset preserve the old sampling grid wherever possible: 79 views, including
all 64 far views, are byte-identical. Near spans range up to 20.75 source units.
The two independent source buildings, lit texture shading, opaque black doors
and red/blue flag markers are retained. Terrain, grass and sky palette entries
stay unchanged. The native cache and total RAM allocation are unchanged.

The 1,828-case native gate checks source selection, projection, all stage bytes,
record banking/restoration and guards. Combined solo/split fixtures compare
native pixels and masks, restore the original collision grid, and compare the
submitted background with the actual front nametable and background CHR pages.
PPU observations use the emulator's debug memory type to
avoid mapper side effects. The frame-upload stress test passes all 256 headings
with uploader backpressure in both modes. This establishes emulator behavior;
hardware acceptance and crowded-scene performance remain pending.

These are exterior views. Very close/interior positions still use the grid
fallback. Source capture containment does not promise that a nearby building
fits entirely on screen. Other maps still require their own reviewed layouts,
dimensions and depth formats; Battle Creek's larger draft remains separate.

### Paired background-tile writes

The directional blitter now combines two horizontally adjacent source chunks
before updating their shared destination byte. Each chunk retains its own
source lookup and foreground-height test. A 32-entry keep/colour table preserves
transparent halves and opaque black door pixels, with one mask write per pair.
Odd bounds, the folded lower view and both split-screen layouts retain the same
pixel/mask reference results. No extra RAM or source-art changes are required.

The same 1,828 native fixtures average 79,390 CPU cycles, compared with 86,989
before this change (about 8.7% less); the maximum falls from 259,505 to 227,139.
These mixed loader/projector/drawing fixtures are not a whole-game benchmark.
The measured fixed-pose game estimate changes only from 4.116 to 4.148 FPS solo
and 2.141 to 2.174 split. The rendering path remains slow. A four-chunk experiment
passed pixel checks but cost more than paired writes in the live fixture, so it
was not promoted. Additional game fixtures deliberately vary foreground heights
per column and frame, including heights between adjacent chunk rows, and compare
the entire stage and attribute mask with the independent pixel reference.
## Optional neutral directional base art

Classic Blood Gulch has an opt-in neutral-concrete adaptation:
`python tools/build.py --base-lod --fit-base-lod --base-art-style architectural`.
It uses separate versioned capture/build directories. Default legacy output and
its existing pins are retained. Architectural outputs must stay in a dedicated
local build directory outside every legacy capture/build tree.

The adaptation preserves source geometry, masks, depths, projection fit and
pivots while reducing fine texture noise within matching material/depth regions.
Team identity uses the existing markers. Terrain, sky and water palettes remain
separate. Battle Creek captures are experimental and are not enabled in gameplay.

Paired bases must preserve the map's source mirror or half-turn relation in both
Classic and native consumers, including entrances, placement and view direction.
Blood Gulch's source half-turn and host camera contract do not establish actual
paired 6502 projection or native integration. Those remain acceptance checks;
Battle Creek correspondence is still unverified. Preserve deliberately different
source layouts rather than imposing a generic symmetric building.
