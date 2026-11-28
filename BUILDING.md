# Building HaloCE-NES

This repository holds source and tools only. All maps, sprites, UI art, text,
audio and weapon numbers are generated from **your own legally obtained copies
of Halo: Combat Evolved** (the Xbox maps, plus the PC maps for the six PC-only
multiplayer maps). The generated files (`src/gen/`, `assets/gen/`,
`src/ui/data06.s`, `src/ui/data07.s`, `src/ui/hud_tiles.inc`,
`src/audio/ids.inc`) and `build/` are ignored and stay on your machine.

## Building from a fresh checkout

On 64-bit Windows 10 or 11, double-click **Start Setup.cmd**. The first run needs
internet access to prepare the pinned Python runtime, compiler and conversion tools
in `tools-local/`. The checkout includes both game sources and the blue installer.

Select your own Xbox and retail PC backups and an empty output folder. Choose
**Both ROMs** to build the main and terrain test ROMs. The installer writes the ROMs
under `roms/` in that output folder and records their SHA-256 hashes in
`build-receipt.json`. See the [installer guide](installer/README.md) for accepted
media formats, command-line use and manual tool overrides.

The ROMs target an MMC3-compatible NES cartridge or EverDrive N8 and the Analogue
Pocket NES cores.
