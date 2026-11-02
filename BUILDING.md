# Building H CE NES

This source-only repository includes MAIN, `variants/terrain`, and the shared
blue [setup wizard](installer/README.md). No ROM, game audio/image/map, or
generated table is supplied. Both named repositories use this same source tree.

Run `Start Setup.cmd` or `python -I installer/launch.py` to validate/stage supplied
Xbox CE and retail PC CE folders or supported images. Ownership is attested;
compatible files do not verify purchase or distribution permission. Setup does
not download game content or execute programs from game media.

Build test ROMs derives both variants locally. Every job checks source/tool
hashes, all 19 map/navigation data structures, sprite data, ROM size/mapper and
packing receipts. It never substitutes a previously generated game or soundtrack.
Bot route-quality simulations are recorded separately; their known failures do
not mean the data is malformed or that gameplay routing has passed. The strict
`check_nav.py` command retains its 99% quality requirement. Physical hardware and
human listening acceptance are separate from installer generation.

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
