# NES game setup

Double-click `Start Setup.cmd`, or run `python -I installer/launch.py`. The blue
wizard validates your supplied game files and builds experimental MAIN and
TERRAIN test ROMs locally. It does not include a ROM or game media.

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

On **Build tools**, select reviewed Invader/ogg2wav executables, pinned tag
definitions, the ca65/ld65 `bin` folder (with its matching `asminc` folder beside
it), and the separate terrain source project. Executable, macro and layout
hashes are checked before conversion. Their existing notices apply.
The blue interface starts with empty path fields; it does not include developer
directories or save selected paths to the source package.
The source-only setup bundle includes the reviewed terrain code and selects it
automatically. A developer checkout can instead select that source folder.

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

```text
python -I installer/launch.py inspect
python -I installer/launch.py validate --xbox XBOX --pc PC --i-own-the-games
python -I installer/launch.py stage --xbox XBOX --pc PC --out OUTPUT --i-own-the-games
python -I installer/launch.py build --xbox XBOX --pc PC --out OUTPUT --tools TOOLS --definitions DEFINITIONS --terrain-source TERRAIN --variant both --i-own-the-games
python -m unittest discover -s installer -t . -p "test*.py"
```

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
