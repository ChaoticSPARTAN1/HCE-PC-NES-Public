# Horizon8 audit: terrain height for HaloCE-NES maps

2026-10-24. Source: [shioken/Horizon8](https://github.com/shioken/Horizon8), commit
`94e032506764cfb856bd5a67a6c547ce9ac773d1`. MIT License. Cloned read-only to
`references/Horizon8/`; nothing from it is linked into our ROM, and its build was not run (the
snapshot can't build on its own anyway: it needs an unpublished emulator backend).

## What Horizon8 is

A Comanche-style **Voxel Space** flight demo: 256x240, 256 rays x 256 depth samples
(65,536 samples a frame), updated at 30 Hz.

**The NES CPU does not render it.** The 6502 program (`src/rom/p6-v2-flight/runtime.s`,
226 lines) only writes an 18-byte camera packet to `$5100-$5111` and commits it at
`$5120`. The terrain is computed by a **virtual cartridge mapper**: a finite-state
"Voxel FSM" clocked as a **150 MHz** coprocessor (84x the NES CPU). It also holds 30 KB of
double-buffered 2bpp image RAM and answers the PPU's background fetches with
generated CHR data, so the picture isn't held in a fixed tile set. The author states it is
**not proven on a real NES or a physical FPGA**.

### The algorithm itself (ARCHITECTURE.md)
- Height map + colour map, 1 byte per point. Rays go one per screen column, sampled near → far.
- `screen_y = 120 + pitch + (camera_alt - height) * 120 / distance`
- One **hidden-y per column**, initialised to the bottom of the screen. A sample draws a
  vertical span only when its projected y is above the hidden-y, then updates it. Near terrain
  occludes far terrain with no depth buffer and no overdraw.

## Can we use it?

| Part | On our targets? | Why |
| --- | --- | --- |
| The virtual mapper / coprocessor | **No** | Neither the Pocket's NES core nor a stock N8 Pro mapper has it. The N8 Pro can load a per-ROM custom mapper (.rbf), but that means writing FPGA hardware: a SuperFX-style cartridge chip, a large separate project. The Pocket couldn't run it at all. |
| Full Voxel Space on the 6502 | **No** | Even at our resolution (56 rays) with ~32 samples a ray, about 1,800 samples a frame at ~60-100 cycles each is 110-180k cycles: 4-6 NES frames per picture on top of everything else. |
| **The hidden-y occlusion idea** | **Yes** | It's cheap per column and fits our raycaster exactly (below). |
| **Height maps per cell** | **Yes** | Our extractor already computes them (docs/MAPS.md, "dominant floor" per cell), then throws them away. |

## How it applies to our renderer

Our view is a grid raycaster (`src/engine/render.s`):
- 56 rays; each tile column holds 2 rays;
- each tile row holds 2 chunk rows (4x4 px chunks, 256 combo tiles);
- the DDA walks cells front to back until it hits a wall.

Maps are **flattened**: one floor per cell. Upper decks, ramps, terraces and hills are
dropped or turned into walls (per-map notes in docs/MAPS.md).

**Proposal: per-cell floor heights rendered with Horizon8's hidden-y rule ("2.5D raycaster").**
1. **Data.** Keep each open cell's dominant floor z from the extractor, quantised to 3-4 bits
   (e.g. 0.25-unit steps). That's half a byte per cell, about 2 KB per 64x64 map, banked like
   the nav data. Steps a player can't walk up stay walls, as now.
2. **Rendering.** The DDA already visits every cell a ray crosses. Where a cell's height differs
   from the previous one, project the step's top edge with the existing reciprocal tables
   (`invc`):

   `y = horizon + (eye_z - h) * k / dist`

   If that's above the column's hidden-y, fill:
   - the riser (the step face) in that cell's wall hue;
   - the floor span above it in ground colour;

   then update hidden-y. The wall at the end of the ray is drawn against the same hidden-y.
   Cost is per **height change**, not per sample: about 2-5 extra steps per ray on hilly maps,
   roughly +10k cycles a frame. A full voxel march would be about 150k.
3. **Camera and gameplay.** Eye height follows the floor under the player, eased over a few
   ticks so steps don't snap. Actors and pickups get feet height h (their projected ground line
   moves). Projectiles and hitscan need z checks across steps. Bots and nav can stay 2D:
   heights only change how things are drawn and what is in line of sight.
4. **The catch: the composer.** Today the lower half of the view is the upper half mirrored
   (floor/ceiling symmetry: codes with nibbles swapped, "mirrored half-view storage"). Raised
   floors break that symmetry, so the lower half would need its own column data and its own
   upload. That's the biggest part of the job: render.s column storage, the staging buffers
   (+50% bytes), and the uploader's column budget.

   It also touches the vblank timing that `tools/regress.py` now gates.
   Option to keep it cheaper: keep the ceiling half mirrored, and draw only the lower half
   unmirrored where a height step is visible.

### What it would look like
- Blood Gulch, Sidewinder, Death Island, Gephyrophobia: rolling ground and terraces as stepped
  bands. Hills read as layered ridges, like the Horizon8 screenshots but blocky (4 px chunks).
- Battle Creek, Hang 'Em High, Damnation: ramps and raised walkways come back as visible
  steps instead of walls.
- **Not** true multi-level floors: a walkway over a corridor is still one floor per cell.

## Recommendation

A **prototype spike** on one map, ~1-2 sessions:
1. Extractor emits a height grid alongside the existing map data.
2. render.s: hidden-y step faces for the lower half only, in a debug build, single view.
3. Measure frame cost with the regress harness and check the vblank margin.
4. Screenshots against the flat version.

Then decide whether to take it to all maps and split screen. Start with Blood Gulch
(open terrain, the biggest visual gain). Don't try the coprocessor route.
