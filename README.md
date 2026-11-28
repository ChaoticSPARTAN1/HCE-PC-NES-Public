# HaloCE-NES

![Front and back of the worn silver Halo CE box with the Pretendo Seal of Quality](docs/art/halo-box-mockup.jpg)

**Prototype â€” community contributions are welcome!** HaloCE-NES is a free, non-commercial
fan project that brings *Halo: Combat Evolved* multiplayer to the NES with an original
first-person arena engine. Take on bots, play head-to-head in two-player split screen,
or pair a controller with a light gun for solo play.

**No retail game files or prebuilt ROMs are distributed.** This repository contains the
engine source, build tools, controller guides and legal notices. To build all 19 maps,
supply your own legally obtained copies of *Halo: Combat Evolved* for the original Xbox
(13 maps) and retail PC (six additional maps).

The graphical installer reads your game files on your computer and builds the main ROM,
the experimental terrain ROM, or both. Extracted data and finished ROMs stay in the
local output folder you choose. For source builds, Git ignores `private/`, `assets/gen/`,
`src/gen/` and `build/`. [Graphical installer instructions](installer/README.md)

> Halo is a trademark of Microsoft. This unofficial fan project is not affiliated with
> or endorsed by Microsoft or Nintendo. [Legal notices](NOTICES.md)

The engine targets NTSC NES hardware (MMC3 / TKROM, 512 KB PRG, 256 KB CHR and 8 KB
battery-backed WRAM), including compatible cartridges and the EverDrive N8. It also
targets the agg23 and Spiritualized NES cores on the Analogue Pocket.

Collaborators: see [CONTRIBUTING.md](CONTRIBUTING.md) for setup and the
branch, pull request and review workflow.

![8 Bit Controller with button mappings, radial menu and profile options](docs/controls/8-bit-controller.svg)

![8 Bit Controller and Light Gun with port assignments and one-player setup](docs/controls/8-bit-controller-light-gun.svg)

**Build both ROMs on Windows.** Double-click **Start Setup.cmd** in this
checkout. First run downloads the verified development tools. In the blue
wizard, select your Xbox and retail PC backups, choose an empty local output
folder, and select **Both ROMs**. [Installer guide](installer/README.md)

## What's in the ROM

- **Engine**: grid raycaster drawing a chunky 4x4-pixel framebuffer with 256
  "combo" tiles (the technique the original `doom.nes` uses; its Ghidra
  decompilation is in `decomp/ghidra`). Double-buffered nametables, column
  uploads in an extended bottom blank (MMC3 IRQ turns rendering off early),
  CHR bank switches at the HUD/view boundaries, per-16px wall palettes, black
  outline edges, wall-style patterns, adaptive ray subdivision, scope zoom.
  Single view ~14-15 fps, split ~12.
- **2-player split screen**: two independent views; each player's weapon in
  its own palette (mid-frame palette swap at the divider).
- **All 19 multiplayer maps** (13 Xbox + 6 PC), converted from the real
  collision BSPs with real spawns, weapon/equipment spawns, flags, hills and
  teleporters. Per-map scale (wall height, run speed, radius) from cell size.
- **Full sandbox** (weapon numbers extracted from the CE weapon/projectile/damage tags, decomp-verified hits-to-kill): Assault Rifle, Pistol (2x zoom, headshots), Sniper (2x/8x
  zoom, headshots), Rocket Launcher, Shotgun, Plasma Pistol (overcharge,
  tracking, shield drain), Plasma Rifle (overheat), Needler (homing,
  supercombine), Flamethrower and Fuel Rod Gun (PC); frag (bounce) and plasma
  (stick) grenades; melee with assassinations; overshield, active camo, health
  packs; CE loadout (AR 60/180 + pistol 12/48, 4 frags with up to 4 players),
  weapon swapping, ammo pickups.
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
- **Audio**: Halo theme arrangement (Gregorian chant pitch-tracked from the
  original), ambient and postgame music, all weapon / explosion / melee sounds
  and announcer lines as DMC samples converted from the CE sounds.
- **Sprites**: first-person weapons and Master Chief arms rendered from the CE
  first-person models, Spartans at 4 distances in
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
| Start | pause (shows the match score) |

Radial quick menu (after the HaloSNES v25 design): hold Select, point with the
D-pad (8 directions, diagonals included), release Select to run it (or press
B). The match keeps running; only actions possible right now are shown.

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
(profile, 1-10) scales turning speed. All Weapons (game option, on by default):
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
