# Running on an EverDrive N8 Pro (real NES)

Checked 2026-10-23 against the SD card (D:) and Krikzz's current downloads.

## Where the builds go

`python tools/deploy.py "what's new"` copies `build/haloce.nes` to both test devices:

| device | file | previous builds |
| --- | --- | --- |
| EverDrive N8 Pro | `<SD>/Homebrew/HaloCE-NES/HaloCE-NES-dev.nes` | `<SD>/Homebrew/HaloCE-NES/backups/` |
| Analogue Pocket | `<SD>/Assets/nes/common/HaloCE-NES/HaloCE-NES-dev-20261022.nes` | `.../HaloCE-NES/backups/` |

The file names stay the same from build to build, so each device keeps its save
(profiles, lobby settings). Every copy is read back and its sha256 checked; the
receipt is `docs/evidence/deploy-<date>-devNN.json`. A device whose card isn't
inserted is skipped and recorded as NOT DEPLOYED.

## Firmware

- On the card: `EDN8/edn8-pro-fw-v25.0107.efu`, with `nesos.nes` dated 2025-01-07,
  so the cart is most likely running **v25.0107**.
- Latest (krikzz.com/pub/support/everdrive-n8/pro-series/firmware/): **v25.1123**
  (2025-11-23). Its changes: v25.1109 added MMC3 with 1 MB PRG, a Start-button
  Recently Played menu, and a File Ops menu; v25.1123 fixed mapper 44.
- HaloCE-NES doesn't need either: it is MMC3 with 512 KB PRG, 256 KB CHR and 8 KB of
  battery RAM, which v25.0107 already supports. Updating is still a good idea.
- 2026-10-23: the card's `EDN8` folder was backed up (36 files, hash-checked) to a
  dated folder on the PC, and
  `edn8-pro-fw-v25.1123.efu` (3,622,976 bytes, sha256 3deadbac…0411, from the
  Krikzz folder above) was copied to `<SD>\EDN8\`. Install it on the cart: open the
  file in the cart menu and confirm the update.

## Cart settings for this game

- **In-Game Menu: OFF** (Options). The cart's In-Game Menu hooks the game's
  vblank interrupt (NMI) and watches the controller for its hotkey combo. That
  adds time to an NMI this game keeps on a tight budget (screen-split interrupts),
  and its combo watcher sees our 16-bit SNES pad reads and the rumble clock
  pulses, which could open the menu by accident. Save states aren't useful here anyway.
- **Saving:** settings and profiles live in the cart's battery RAM. The N8 Pro
  writes battery RAM to the SD card (`EDN8/gamedata/...`) when you go back to the
  cart menu, so **press Reset to return to the menu before switching off**. With
  Reset Delay ON, hold Reset about 1.5 s: a short press only reboots the game.
- **Boot Last Game** (optional) starts HaloCE-NES straight away at power-on.

## NES Hub, SNES add-on, Limited Run rumble pad

None of these go through the cartridge, so the EverDrive doesn't affect them:

- **SNES pads:** read through the normal controller ports ($4016/$4017, 16 bits).
  An SNES pad is detected per port on the first press of A, X, L or R
  (README, SNES controller table).
- **Rumble:** goes out on OUT1/OUT2, which come from the NES CPU's controller
  latch to the console's expansion port, where the NES Hub plugs in.
  The cartridge slot carries none of it. The wiring and protocol are in
  docs/RUMBLE.md. Rumble is OFF by default (Controller Setup > Rumble).
- Turn the cart's In-Game Menu off (above) so it never reacts to the extra pad
  reads.

## What has only been tested in Mesen

- The screen-split IRQ chain relies on MMC3 behaviour: the A12 scanline counter,
  reload on latch writes, and the counter being clocked by the $3Fxx palette
  address write while rendering is off at the split divider. The N8 Pro's MMC3
  core follows the real chip, but this hasn't been run on it yet. If the split
  divider or the HUD band jitters on hardware, note which line and whether it's
  single or split view.
- Rumble packets match the LRG spec bit for bit in Mesen; they haven't been tried
  on a pad yet.
