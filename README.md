# HaloCE-NES

> Unofficial fan project. Halo is a trademark of Microsoft. Not endorsed by or
> affiliated with Microsoft or Nintendo. No game assets are included; see [NOTICES.md](NOTICES.md).

Private fan project: a Halo: Combat Evolved multiplayer demake for the NES
(MMC3 / TKROM: 512 KB PRG, 256 KB CHR, 8 KB battery WRAM, NTSC). It targets real
NES hardware (TKROM-compatible cart or EverDrive N8) and the Analogue Pocket NES
cores (agg23 / Spiritualized). All assets are derived from the user's own Halo CE
map files and must never be published (`assets/gen`, `src/gen`, `private`,
`build`).

The blue [setup wizard](installer/README.md) builds MAIN and experimental
TERRAIN test ROMs from supplied Xbox and retail PC game files in a fresh local
workspace. It checks source/tool hashes, all 19 maps' data, sprites and ROM
packing. Bot-routing quality, further map fidelity and physical acceptance
remain separate limitations; the build receipt reports them honestly.

Developer builds require private assets regenerated from the supplied game files.
The current MAIN entry is `python -I tools/build.py --base-lod --fit-base-lod
--base-art-style architectural --source-menu-audio`. Native source is included in
`variants/terrain`; use its `--terrain-game --source-menu-audio` entry after its
source inputs have been regenerated. See [BUILDING.md](BUILDING.md).

For the combined game with the reviewed Blood Gulch base art, use
`--base-lod --fit-base-lod --base-art-style architectural`. Its original-menu
output is `build/base-lod-architectural-v2-fit-game-source-menu/haloce_base_lod_architectural_v2_fit.nes`. Fitted directional captures
retain complete roof silhouettes while preserving the existing metal shading,
dark entrances, team markers, sky and terrain colours. Older renderer experiments remain in source; the installer targets the complete
architectural/source-menu build. The base-rendering path is
currently much slower than the original grid renderer (about 4 FPS solo and
2 FPS split in the fixed-pose emulator fixture); hardware acceptance is pending.

When regenerating artwork, set `HALO_NES_PC_MAPS` to your own retail PC maps
folder. The blue [game setup tool](installer/README.md) can validate and stage
owned media and generate both test ROMs locally.

## What's in the ROM

- **Engine**: grid raycaster drawing a chunky 4x4-pixel framebuffer with 256
  "combo" tiles. Double-buffered nametables, column
  uploads in an extended bottom blank (MMC3 IRQ turns rendering off early),
  CHR bank switches at the HUD/view boundaries, per-16px wall palettes, black
  outline edges, wall-style patterns, adaptive ray subdivision, scope zoom.
  Single view ~14-15 fps, split ~12.
- **2-player split screen**: two independent views; each player's weapon in
  its own palette (mid-frame palette swap at the divider).
- **All 19 multiplayer maps** (13 Xbox + 6 PC), converted from the real
  collision BSPs with real spawns, weapon/equipment spawns, flags, hills and
  teleporters. Per-map scale (wall height, run speed, radius) from cell size.
- **Full sandbox** (weapon numbers extracted from the CE weapon/projectile/damage tags, validated hits-to-kill): Assault Rifle, Pistol (2x zoom, headshots), Sniper (2x/8x
  zoom, headshots), Rocket Launcher, Shotgun, Plasma Pistol (overcharge,
  tracking, shield drain), Plasma Rifle (overheat), Needler (homing,
  supercombine), Flamethrower and Fuel Rod Gun (PC); frag (bounce) and plasma
  (stick) grenades; melee with assassinations; overshield, active camo, health
  packs; CE loadout (AR 60/180 + pistol 12/48, 2 starting frags),
  weapon swapping, ammo pickups. Map Default, All Map Cycle and All Weapon Sandbox
  control weapon access; reload, battery and heat limits remain active.
- **Shields/health** CE values: 75/75, shields recharge after 6 s; health does not.
- **Game types**: Slayer / Team Slayer, CTF, Oddball, King of the Hill
  (Race plays as Slayer for now); score and time limits.
- **Bots**: up to 6, skill 0-3, line-of-sight targeting, aim error, strafing,
  melee, grenades, objective seeking.
- **HUD**: Halo CE layout in CE HUD blue: weapon icon, big ammo count and
  bullet-tick / battery meter, frag and plasma counts, shield bar and health
  segments; motion tracker (CE disc, red enemy / gold ally blips).
- **Front end**: the Xbox Halo CE menus (title, main menu, multiplayer,
  gametype list and editor, map select with CE previews, profiles, pregame
  lobby, Postgame Carnage Report), battery-saved profiles and gametypes.
- **Audio**: original-source menu streaming and an explicit earlier-NES menu
  playback option. The latter requires the exact locally supplied reference ROM;
  it is not bundled or a fallback. Weapon/announcer sample handling is retained.
  The installer regenerates source effects and menu audio. Map ambience remains unfinished;
  concurrent pulse/noise cues have documented source-waveform approximations.
- **Sprites**: first-person weapons and Master Chief arms rendered from the CE
  first-person models (Fable-reviewed polish pass), Spartans at 4 distances in
  team colours, pickups, projectiles, explosions, CE reticles.

## Controls

NES controller:

| Input | Action |
| --- | --- |
| D-pad Up / Down | move forward / back |
| D-pad Left / Right | turn (accelerates while held) |
| B + Left / Right | strafe |
| B (tap) | melee |
| A | fire (hold for automatic weapons; hold then release the plasma pistol to overcharge) |
| Select (tap) | next weapon |
| Select (hold) | radial quick menu (below) |
| Select (hold) on a weapon, nothing pointed | pick it up / swap (CE) |
| Select + A | throw grenade (current type) |
| Hold Select, press Start | live map overview; Select or Start returns |
| Start | pause (shows the match score) |

Radial quick menu (after the HaloSNES v25 design): hold Select, point with the
D-pad (8 directions, diagonals included), release Select to run it (or press
B). The match keeps running; only actions possible right now are shown.

The [live map overview](docs/LIVE-OVERVIEW.md) reuses the loading map. Your white
dot has an eight-direction facing arrow. Other participants are dots, dead
participants show Xs, and firing flashes yellow. Movement and the match continue.
Default scoreboard names follow controller ports, even when both players use
the same default profile; custom profile names remain available.

| Direction | Action |
| --- | --- |
| Up | scope zoom (pistol, sniper, rocket) |
| Up-right | throw a frag grenade |
| Right | next weapon |
| Down-right | throw a plasma grenade |
| Down | pick up / swap the weapon underfoot |
| Down-left | reload |
| Left | previous weapon |
| Up-left | ALL GUNS (testing: all 10 weapons, full ammo, for the match; Start pauses) |

SNES controller (through an SNES-to-NES adapter or the NES Hub's SNES add-on;
detected automatically per port on the first press of A, X, L or R):

| Input | Action |
| --- | --- |
| R | fire |
| L | throw grenade |
| Y | reload |
| X (tap / hold) | next weapon / pick up |
| A | melee |
| B + Left / Right | strafe |
| D-pad | move / turn |
| Select | radial quick menu |
| Start | pause |

Southpaw (profile button setting) swaps A and B on the NES pad. Look sensitivity
(profile, 1-10) sets maximum turning speed. Look is sampled at 60 Hz independently
of render rate. Default 3 ramps gently over 0.4 seconds; release or reversal resets
the ramp. Zoom reduces the rate for fine aim. All Weapons (game option, on by default):
every human carries every weapon the map spawns; the weapon spawns refill ammo.

Rumble (experimental, off by default): the Limited Run SNES rumble controller on
port 1. The NES controller port has no IO Bit, so the rumble packet goes out on
OUT1 (expansion port); it only reaches the pad through an adapter that wires
OUT1 to the SNES IO Bit. Not verified on hardware.

## Front end

Boot shows the Halo CE title; Multiplayer -> Split Screen -> join (controller 2
presses A to join) -> gametype (all 26 CE built-ins plus saved custom types) ->
map (all 19, CE previews) -> pregame lobby (teams, bots 0-6, skill) -> match ->
Postgame Carnage Report -> lobby. Honoured CE options: kills/captures/minutes to
win, time limit, team play, shields, maximum health, lives, respawn time,
invisible players, infinite grenades, weapon set, players on radar.
Profiles and custom gametypes are saved in battery WRAM.

## Layout

`src/core` (reset, NMI/IRQ, uploader, math), `src/engine` (renderer), `src/game`
(gameplay, bots, sprites, HUD, map loading), `src/audio` (driver), `src/gen`
(generated data), `tools/` (build, generators, Mesen test harness:
`tools/shoot.sh`, `tools/prof.sh`), `docs/` (contracts, per-system notes).
