# Notices

**Unofficial fan project.** Halo is a trademark of Microsoft. This project is not
endorsed by, sponsored by or affiliated with Microsoft, Halo Studios or Bungie.
No game assets are included in this repository. The build reads data from your
own copy of the game, and everything it produces from that data (`src/gen/`,
`assets/gen/`, `private/`, `build/`) stays local and must never be published.

## Third-party material

| Item | Licence | How it is used here |
| --- | --- | --- |
| cc65 (ca65 / ld65) | zlib | Assembler and linker, built locally; not included |
| Mesen 2 | GPL-3.0 | Emulator and headless test harness, fetched locally; not included. The Lua test scripts here are original code that call its API |
| Halo 64 format readers (JackTulli/halo-64 v0.3.0): `tools/assets/halo_ref/` `xboxmap.py`, `tagdefs.py`, `bitmaps.py`, `anim.py`; `tools/assets/ext/xboxmap.py` | CC0-1.0 | Copied with provenance headers (`tools/assets/ext/PROVENANCE.txt`). The CC0 grant covers these readers only |
| Invader (SnowyMouse) tag definitions | GPL-3.0-only | Read at build time from the user's own copy; not copied |
| PC preparation adapter (`tools/assets/pc_normalize.py`) | CC0-1.0 | Adapted from this project family's CC0 adapter and the Halo 64 preparation helper; uses reviewed, hash-pinned external Invader/ogg2wav tools |
| Limited Run Games snes-rumble protocol | none published | Protocol facts only (docs/RUMBLE.md); no code copied |
| Aleph One / Marathon 2 source | GPL-3.0 / GPL-2.0 | Read for design facts (flamethrower behaviour); no code copied |
| Horizon8 (shioken) | MIT | Read for the voxel-terrain technique (docs/HORIZON8-AUDIT.md); no code copied, the clone stays local |

Python dependencies (Pillow, numpy, SciPy) are installed separately and not included.

## Not in this repository

- `tools/assets/audio_music.py` (a transcription of the game's music) stays local.
- Retail game code is never added to this repository.

## Microsoft game-content attribution

For local generated game-content builds that qualify under Microsoft's rules,
the requested attribution is:

> Halo: Combat Evolved © Microsoft Corporation. H CE NES was created under
> Microsoft's "Game Content Usage Rules" using assets from Halo: Combat Evolved,
> and it is not endorsed by or affiliated with Microsoft.

H CE NES is not affiliated with, endorsed by, or sponsored by Nintendo.

[Microsoft Game Content Usage Rules](https://www.xbox.com/en-US/developers/rules)

This attribution grants no additional permission beyond the linked rules. Their
asset-extraction, audio/music and other conditions still apply. Ownership of a
source copy or a personally made backup does not by itself establish that every
derived use satisfies those conditions. The source repository includes no retail
game assets or generated ROMs.
