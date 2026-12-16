# Notices

**Unofficial fan project.** Halo is a trademark of Microsoft Corporation. This
project is not endorsed by, sponsored by, or affiliated with Microsoft, Halo
Studios, or Bungie. No game assets, retail maps, audio streams, artwork, or
compiled ROM images are included in this repository.

## Legal Backup & Asset Extraction

	ools/nes_installer.py and 	ools/install_xbox.py extract level geometry,
textures, animations, and 1-bit DPCM sound/music streams locally from the
user's own legally owned retail Halo: Combat Evolved media (ui.map,
eavercreek.map, and PC Retail maps). All extracted data and generated ROMs
(uild/) remain local to the user's machine and are excluded by .gitignore.

## Third-Party Tooling (Not Included)

| Item | License | Role |
| --- | --- | --- |
| cc65 (ca65 / ld65) | zlib | 6502 assembler and linker (installed locally in 	ools-local/cc65) |
| Mesen 2 | GPL-3.0 | Emulator and headless Lua --testRunner harness (installed locally in 	ools-local/mesen) |
| Blender | GPL-3.0 | Optional headless scene renderer for menu/weapon frames (	ools/blender_render_weapons.py, 	ools/render_menu_ring.py) |

Python runtime dependencies (
umpy, Pillow, opencv-python) are installed separately.

## Microsoft Game-Content Attribution

For local personal builds derived from your own copy of Halo: Combat Evolved,
see [Microsoft Game Content Usage Rules](https://www.xbox.com/en-US/developers/rules).
The NES light-gun engine, MMC5 mapper driver, crystal-locked Zapper tracker,
ExGrafix quantizer, and Lua test suite in this folder are original code and
are not affiliated with, endorsed by, or sponsored by Nintendo or Microsoft.
