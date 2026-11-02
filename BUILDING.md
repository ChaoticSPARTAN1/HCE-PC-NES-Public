# Building H CE NES

This source-only repository includes MAIN, `variants/terrain`, and the shared
blue [setup wizard](installer/README.md). No ROM, game audio/image/map, or
generated table is supplied. Both named repositories use this same source tree.

Run `Start Setup.cmd` or `python -I installer/launch.py` to validate/stage supplied
Xbox CE and retail PC CE folders or supported images. Ownership is attested;
compatible files do not verify purchase or distribution permission. Setup does
not download game content or execute programs from game media.

Build ROMs stays disabled in GUI and CLI until fresh source-audio compilation,
all-map navigation and complete clean-runtime checks pass. Developer ROM tests
do not establish clean installer qualification.

With regenerated private inputs, MAIN uses `--base-lod --fit-base-lod
--base-art-style architectural --source-menu-audio`. Native uses
`--terrain-game --source-menu-audio` after source input preparation. A separately
selected earlier-NES soundtrack requires a specific local reference and is not
a clean-installer fallback. No recording or reference ROM is shipped.

Python dependencies and reviewed cc65, Mesen and Invader tools are separate.
Input/tool hashes, bounded parsing and output checks apply. Generated files and
build outputs stay ignored. See [NOTICES.md](NOTICES.md).

Installer tests: `python -m unittest discover -s installer -t . -p "test*.py"`.
ROM runtime checks and human hardware/listening acceptance are separate gates.
