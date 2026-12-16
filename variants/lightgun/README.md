# Battle Creek NES Light Gun (ariants/lightgun)

Unofficial NES MMC5 + Light Gun / Zapper source backend for Halo Battle Creek (1P vs 3 Bots).
No copyrighted assets or prebuilt ROM binaries are included; use the installer to build from your own legally owned Halo CE backups.

## Key Architecture & Features

- **MMC5 ExGrafix ($5104=) Renderer (2,097,168 bytes NES 2.0)**: 1 MB PRG-ROM + 1 MB CHR-ROM with 60 Hz dual-palette mixing, 4-stage IRQ scanline 223 VRAM streaming, and a standard 2KB CHR menu screen with animated 3D Halo Ring loop.
- **Crystal-Locked NES Zapper Tracker (src/zapper/zapper.s, src/engine/nmi.s)**:
  - Constant-time cycle-counted single continuous polling kernel (ZAP_GROUPS=66, sl 2..199) immune to controller retry jitter.
  - Per-rate 2A03 DMC DMA cycle-steal compensation (dmc_rate_cur, zap_dmc_active) keeping the aiming reticle centered during active gunfire and announcer SFX.
  - 12-frame adaptive min/max trimmed-mean X filter (ZAP_WINDOW_DEFAULT=12, <3 px steady deadband, instantaneous fast-sweep snap) and 4-frame Y average.
  - OEM half-pull / full-pull trigger learning and debounce + optional 2-frame white-box optical hit verification (OPTICAL HIT: ON).
- **60 Hz Pass-1 Calibration & Telemetry (src/game/calib.s, 	ools/parse_zapper_log.py)**:
  - 4-point calibration on solid pure-white ($20) at 60 Hz (RESET CALIBRATE in SETTINGS) followed by a live Battle Creek target range with D-pad +/-1 px fine-tuning.
  - Battery-backed WRAM ($7200-, BCAL v2) logs per-shot coordinates, trigger hold frames, and optical cone telemetry.
- **Modes & HUD (src/game/hud.s, src/game/menu.s, src/engine/main.s)**:
  - Slayer (5 kills), Capture the Flag (3 caps), and Oddball (9s hold) across a 30-node Battle Creek graph with 7 authentic weapon palettes/poses, directional damage indicators, VICTORY / DEFEAT Game Over summary + score screen (REMATCH / MAIN MENU), and Pause/Quit (START).
- **2A03 1-Bit DPCM Audio (src/audio/apu.s)**: Menu theme stream and 38 weapon/announcer/UI SFX decoded directly from supplied backups.

## Controls

| Input | Title / Menu | Calibration | In-Game Match |
| --- | --- | --- | --- |
| **Port 1 D-Pad** | Navigate menus | Fine-tune X/Y in Pass 2 | Move (Up/Down), Turn (Left/Right) |
| **Port 1 A** | Confirm | Skip Pass 1 -> Range | Jump (Down + A = Sticky Plasma Grenade) |
| **Port 1 B** | Back | Exit Pass 1 to Settings | Melee / Sniper 2X/10X Zoom (Down + B = Reload, Up + B = Frag Grenade) |
| **Port 1 Select** | -- | Cycle Weapons in Range | Cycle Weapons (B or Select while Paused = Quit to Main Menu) |
| **Port 1 Start** | Confirm | Exit to Settings | Pause / Resume |
| **Port 2 Zapper** | Trigger = Select | Trigger = Calibrate / Shoot | Aim reticle + Shoot |

## Building from Legal Backups

Set HALO_XBOX_MAPS_DIR (or NES_HALO_XBOX_INPUT) to your extracted Xbox Halo CE maps/ folder (containing ui.map and eavercreek.map, or an .iso/.xiso), and optionally HALO_PC_MAPS_DIR to your PC Retail maps/ folder, then run:

`ash
python tools/nes_installer.py --build --output build
`

For quick assembly iteration once uild/data/ is populated:

`ash
python tools/build.py
python tools/test_rom.py
`

Copy uild/battle_creek_nes.nes to your EverDrive N8 Pro SD card (e.g. D:\Homebrew\battle_creek_nes.nes).
