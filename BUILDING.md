# Building HaloCE-NES

This repository holds source and tools only. All maps, sprites, UI art, text,
audio and weapon numbers are generated from **your own legally obtained copies
of Halo: Combat Evolved** (the Xbox maps, plus the PC maps for the six PC-only
multiplayer maps). The generated files (`src/gen/`, `assets/gen/`,
`src/ui/data06.s`, `src/ui/data07.s`, `src/ui/hud_tiles.inc`,
`src/audio/ids.inc`) and `build/` are ignored and stay on your machine.

## You need

- Python 3 with numpy and Pillow.
- cc65 (ca65/ld65). The reference setup builds it from source into
  `tools-local/cc65-src`.
- Mesen 2 for the test harness (`tools/shoot.sh`, `tools/prof.sh`, the Lua
  scripts).
- Your Halo CE Xbox `maps/*.map` and PC `maps/*.map` folders.
- Invader tag definitions (GPL-3.0), pointed to by `INVADER_DEFINITIONS`.

## Build

```sh
python tools/build.py        # runs the generators, then assembles build/haloce.nes
```

Targets: a TKROM-compatible MMC3 cart or EverDrive N8, and the Analogue Pocket
NES cores. See `docs/EVERDRIVE.md`.

> TODO before inviting collaborators (maintainer):
> `tools/assets/halo_load.py` hard-codes the map and definition folders as
> sibling projects on the maintainer's machine (`XBOX_MAPS`, `PC_RETAIL_MAPS`,
> `INVADER_DEFS`). Make them overridable (for example `HALOCE_XBOX_MAPS`,
> `HALOCE_PC_MAPS`, `INVADER_DEFINITIONS`), document them here, and test the
> steps on a clean clone.
