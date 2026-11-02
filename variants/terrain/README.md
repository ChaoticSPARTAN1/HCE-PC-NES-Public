# H CE NES native renderer source

> Unofficial fan project; not affiliated with Microsoft or Nintendo.
> No game assets or generated ROMs are included. See [NOTICES.md](NOTICES.md).

This backend is included as `variants/terrain` in the combined source package.
Use the package-root blue installer to validate and stage supplied Xbox CE and
retail PC CE media. Both MAIN and TERRAIN retain 19 map choices; the tested
native build uses Blood Gulch and Classic rendering for the other 18 maps.
Sidewinder and Timberland preparation remains experimental.

The current code includes the shared weapon modes, controller/Zapper support,
menu playback/timing corrections and weapon presentation fixes. Native HUD work
is limited while simulation/input cadence and terrain detail remain intact.
Source-driven base solids and color/depth comparisons remain in the test suite.

Clean ROM generation remains disabled in the installer until fresh source-audio,
all-map navigation and complete clean-runtime checks qualify. Existing developer
ROMs, sample banks and cached assets cannot satisfy that requirement. The source
contains original-menu streaming and a separate explicit earlier-NES option;
no soundtrack, reference ROM or converted media is included.

Development entry: prepare compatible owned-source inputs using
`tools/prepare_terrain_game.py`; the explicit `--build --source-menu-audio` path
selects the original-source backend. Every compiled output and generated table
stays local. Automated checks and human hardware/listening acceptance are separate.
