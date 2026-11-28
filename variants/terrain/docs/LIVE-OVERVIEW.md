# Live match overview experiment

Build the separate game variant with `tools/build.py --overview`. The output is
`build/overview/haloce_overview.nes`; the regular build does not enable this feature.
This variant is based on this isolated checkout and must be integrated with any
newer game changes before replacing a main release.

Hold Select to show the radial menu, then press Start to open its map overview.
The radial menu includes a START MAP hint. Press Select or Start to return.
Either human controller can open the map; their own marker gets the arrow.
The shared display shows the loading screen's source-grid map at its existing
aspect ratio. The match continues: movement, bots, weapons, projectiles, deaths,
respawns and timers remain active. This overview reveals all participants.

| Marker | Meaning |
| --- | --- |
| White dot with arrow | Your position and view direction, rounded to eight headings |
| Blue dot | Living teammate |
| Red dot | Living opponent, including free-for-all opponents |
| Red X | Dead participant, until respawn |
| Yellow pulse | A living participant firing; short pulse retained for visibility |

The yellow pulse follows actual muzzle-flash state, not a prediction of who is
being targeted. Positions use source map cells, so motion is quantized at the
overview's scale. Overlapping markers and NES sprite limits can cause flicker;
rotating marker priority reduces persistent dropouts.

`LIVE_OVERVIEW` gates the source changes. Renderer buffers are retired before
the overview borrows staging RAM; the gameplay display is rebuilt afterward.
The map and font use autonomous MMC3 scanline interrupts, so simulation work
cannot cause missed graphics-bank changes. Ordinary loading screens retain
their original display path. Overview marker art occupies CHR page 250.

`tools/test_overview.py --full` and `--full --split` drive the exact full ROM
through the normal menus, open the map with controller input, move/fire, exercise
death markers and all eight facing arrows, check actor coordinates, check every
map nametable byte, verify both CHR interrupts every frame, and return to gameplay.
They also check palette restoration and preserved profile/save bytes. Tests run
in an isolated Mesen runtime with hardware OAM behavior enabled. Physical-device
qualification remains pending.

Run Python in isolated mode with bytecode disabled before imports, as documented
in TERRAIN-WALK.md. ROMs, screenshots and receipts remain ignored under build.
