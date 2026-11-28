# NES game setup

On 64-bit Windows 10 or 11, clone or unzip this repository into a writable
folder, then double-click **Start Setup.cmd** at its top level. On the first
run, leave the console open while setup downloads and verifies a project-local
Python, its libraries and the open-source build tools. The blue wizard opens
when preparation finishes. Subsequent runs can build offline.

On **Game files**, select your own Xbox CE and retail PC CE backups and an empty
local output folder. Ownership attestation is required. Compatibility checks
verify cache identities, versions, bounds and hashes. No purchase keys or personal
identity documents are collected, and no game data is downloaded.

Xbox XDVDFS and PC ISO9660/Joliet images containing map files are supported.
On Windows, standard Microsoft cabinet sets in a PC ISO are read through the
system Cabinet API. Only the required cache filenames are written, with bounded
sizes, memory and allowed input volumes; executable contents are skipped. An
unsupported cabinet format requires the installed Maps folder. Setup never runs
game media programs. Custom Edition v609 and MCC caches are not substitutes for
the required retail inputs. MCC is not needed for these two build recipes.

The **Build tools** tab is filled in automatically. The launcher verifies
the SHA-256 of its portable Python, the Python build and plotting libraries, the Zig compiler,
the Invader sources and each converter. It requests only the eight converter
executables from the upstream release. It builds ca65 and ld65 from pinned cc65
source and checks both executable hashes before use. The native terrain source
ships in `variants/terrain/`. Developers with an existing toolchain can still
select matching tools manually. Downloads and prepared tools stay under the
ignored `tools-local/` directory. Retail input is read locally.

The open-source tool downloads are pinned in [the tool lock](../config/developer-tools.lock.json).
The converter binaries come from [the upstream tool release](https://github.com/JackTulli/halo-64/releases/tag/v0.6.6).
The assembler and linker are compiled from [cc65 source](https://github.com/cc65/cc65/tree/8d86ca7e7ed15300cc4bfaba61a40a3d00f3114d).

Choose `main`, `terrain`, or `both`. Main includes the current architectural Blood Gulch source
bases, three weapon-access modes and the latest shared controller/weapon fixes. Both ROMs retain 19 selectable multiplayer maps. A terrain ROM uses native
geometry for its selected supported map and Classic rendering for the others.
The installer currently offers native Blood Gulch;
all-native coverage of 19 maps is unfinished.

The source-only recipe creates fresh code workspaces and regenerates UI,
original PCM audio, weapon stats, all 19 maps, navigation, sprites and source
bases. Menu music uses the original UI intro and one complete original loop,
converted to NES DMC; deterministic loop selection and immediate transition
stops are hardware adaptations. Concurrent non-musical pulse/noise cues use
measured source waveform periods and envelopes, with reported temporal and
waveform approximations. No custom note songs or cached bank fallback is used.
Map-specific ambience remains unfinished; title music is not assigned to maps.
Native builds share only this job's verified common assets and regenerate their
own terrain inputs. An explicitly selected earlier NES soundtrack remains a
separate developer feature and is not a clean-installer fallback.

Map/navigation data invariants and bank assembly/linking are mandatory. Bot
route-quality simulations retain their failures in `build-receipt.json`; they
are distinct gameplay limitations, not a claim of strict route acceptance.
The default `check_nav.py` command still rejects results below 99% per map.
Navigation optimization can take hours. Cancel stops the owned process tree and
retains unfinished work for diagnosis. Generated test ROMs still need human
listening and physical hardware testing.

Successful builds write `roms/HaloCE-NES-Main.nes` and/or the selected terrain ROM
plus `build-receipt.json`. The receipt binds input, source, generated-asset and
output hashes and records map coverage. It does not assert physical acceptance.
Failures retain `INCOMPLETE`; existing outputs are never overwritten. Setup
rejects removable or recognized Pocket/EverDrive destinations. Copy qualified
ROMs to a card separately.

```bat
"Start Setup.cmd" prepare
"Start Setup.cmd" inspect
"Start Setup.cmd" build --xbox "XBOX_BACKUP" --pc "PC_BACKUP" --out "EMPTY_OUTPUT" --variant both --i-own-the-games
```

For installer tests, run `tools-local\nes-python-env\Scripts\python.exe -m unittest discover -s installer -t .` after preparation.

Generated data and local reports stay outside the source update. See the
project [notices](../NOTICES.md).

The maintainer can prepare one source-only setup folder/archive from the main
checkout and a clean pinned terrain commit using `installer.package_source`.
That local bundle contains both code variants, their notices and a relative
hash inventory; it contains no ROM or game media. Source packaging does not establish physical acceptance or strict bot-routing quality.

The current source snapshot includes the menu-timing, weapon-effect and delayed
flash fixes. The previously tested developer ROM pair used an explicitly selected
earlier NES menu soundtrack; that ROM and its audio streams are not bundled or
downloaded. The clean installer selects the original-source menu backend and cannot
substitute an existing developer ROM or generated cache.
