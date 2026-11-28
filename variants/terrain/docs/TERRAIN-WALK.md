# Native terrain walking experiment

This standalone ROM renders a navigable outdoor height field on the NES CPU.
It does not replace the normal game. It contains source height, floor, colour
and object texture data, plus mathematical ray/projection tables. It contains
no landscape camera frames, and requires no host renderer or coprocessor.

The cartridge is ordinary MMC3: 256 KiB PRG, 8 KiB CHR ROM and 8 KiB volatile
WRAM. The native 2A03 code performs front-to-back terrain sampling, perspective
projection, hidden-surface drawing, camera movement and controller polling.
Two nametables prevent incomplete pictures from being displayed. NMI transfers
at most 224 bytes per vblank; the emulator tests measure the final write time.

The first emulator-qualified experiment is Blood Gulch. Separate Sidewinder and Timberland
builds broaden the test to snow, forests and a stream. This is not a claim of
complete geometry coverage for the other multiplayer maps.

## Build and test

Run Python in isolated mode with bytecode disabled before imports:

```powershell
python -I -c 'import sys; sys.dont_write_bytecode=True; import runpy; runpy.run_path("tools/assets/build_terrain_walk.py",run_name="__main__")'
python -I -c 'import sys; sys.dont_write_bytecode=True; import runpy; runpy.run_path("tools/test_terrain_walk.py",run_name="__main__")'
```

The default output is `build/terrain-walk/HaloCE-NES-Terrain-Walk.nes`.
For Sidewinder or Timberland, pass `--map sidewinder` or `--map timberland` to
both scripts. With `runpy`, set `sys.argv` before calling `run_path`.
Their output directories are `build/terrain-walk-sidewinder` and
`build/terrain-walk-timberland`. All ROMs, source-derived data, screenshots,
manifests and test receipts stay ignored under `build` or `private`.

The walking scripts do not invoke the normal ROM build or write its generated
assets. They use a dedicated Mesen runtime directory, without stopping other
emulator instances. Nothing here deploys to removable storage or pushes Git.

## Controller port 1

| Input | Action |
| --- | --- |
| Up / Down | Walk forward / backward on the selected source floor |
| Left / Right | Turn through 64 headings |
| B + Left / Right | Strafe |
| Hold A while moving | Double movement speed |
| Select | Reset to the opposite starting end |
| A + Select | Cycle PLAY / DETAIL / FAST quality |
| Start | Pause / resume movement and new rendering |

Blood Gulch starts facing the nearby blue base. Select shows the red end.
Turn around to explore the valley. The other maps use source player spawns.
There is no combat, audio, menu, split screen or save data in this experiment.

## Geometry, art and limits

- The display covers 224 by 160 physical pixels. PLAY is the boot default,
  with 28 by 40 samples (8 by 4 pixels each). DETAIL doubles horizontal detail
  to 56 by 40 samples (4 by 4 pixels); FAST uses 14 by 40 (16 by 4 pixels).
  The current mode appears below the view. Quality affects terrain and objects;
  it does not increase source geometry detail. Cadence depends on the scene.
  Tested median picture rates for PLAY / DETAIL / FAST were 3.53 / 2.22 / 4.62
  FPS in Blood Gulch, 5.45 / 4.29 / 6.00 in Sidewinder and 2.86 / 1.40 / 3.33
  in Timberland. These are scripted emulator measurements, not hardware promises.
- The visible surface uses a 128 by 128 source-derived height field. Movement
  uses the selected 64 by 64 collision floor with blocked cells retained. Height
  precision is one eighth of a field cell. Movement is a point collision probe;
  coarse steps and corner behavior are visible limitations.
  Rays sample every two field cells to a forward distance of 64 cells; thin
  features can be missed. Object centres closer than three cells are clipped.
- Source diffuse texture and lightmap shading choose terrain shades. The NES
  palette and 16 by 16 attribute restrictions can shift hues and lose detail.
  Sky colours are map-specific. Timberland water retains source surface positions
  and static water shading; animation, reflections and refraction are omitted.
  A transparent water shader without a readable bitmap uses its map's water
  colour, multiplied by source lighting.
- Scenery uses source meshes, placements and rotations baked into eight local
  directional textures. The runtime computes their position, size and terrain
  occlusion. These are coarse impostors with rounded positions/depth, rather
  than complete perspective meshes; angle and size transitions can pop.
- Blood Gulch includes all 50 source scenery instances and two exterior base
  objects baked from actual BSP triangles, including roof, ramp and door tones.
  Red/blue markers are retained within the palette budget. This is exterior LOD,
  not accurate near-field base geometry or a representation of the flag rooms.
- The supplied Blood Gulch Xbox and retail PC detail-object blocks are empty.
  The small decorative grass tufts are generated on sampled source grass ground.
  Their silhouettes and placements are explicitly generated, not original
  detail-object instances. They do not add collision obstacles.
- Scenery is bounded to 64 objects per ROM. Timberland samples its larger
  inventory; omissions are enumerated in the private landmark manifest.
- One height per sample cannot represent a roof above an interior, a cave under
  a plateau, bridges over paths, stacked catwalks or overlapping decks. Source
  floor selection also flattens these overlaps. Sidewinder caves and ledges,
  Timberland base interiors, and most multilevel indoor maps need structure or
  portal layers before they can be called complete. Increasing the map count
  does not solve that limitation.
- Functional tests run in Mesen at stock NES timing with randomized power-on
  RAM. Physical NES/EverDrive qualification is still required. The mapper and
  CPU requirements are ordinary hardware, with no custom mapper extension.

## Validation

The test script drives held walking, turning, strafing, reverse, pause and end
reset through controller port 1. It checks that the camera stays on its selected
source floor, compares every rendered terrain and final object pixel against an
independent mathematical reference, compares depth and palette/nametable output,
and verifies complete published PPU buffers. Additional source-floor camera
fixtures exercise eight base approaches or alternate map regions, plus a stream
view when water exists. PPU writes are
checked against the actual scanline throughout the run.
The same controller test cycles all three quality modes and returns to PLAY;
every mode is compared against the independent reference.

These checks establish native rendering and bounded runtime behavior. They do
not establish visual fidelity for every source location or physical-device
acceptance.
