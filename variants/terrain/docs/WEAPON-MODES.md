# Weapon access and map equipment

This is the required behavior for both ROM variants. Runtime qualification is
tracked separately; this specification does not certify an existing ROM.

| Access option | Starting inventory and cycling | Ammunition |
|---|---|---|
| Map Default | The selected gametype and starting-equipment options supply the normal loadout. Use the normal two-weapon inventory and acquire other weapons from map pickups. | Source starting magazines and reserves; normal pickups and depletion. |
| All Map Cycle | Manually cycle the weapons available for the selected map and gametype, together with the legitimate starting loadout. | Normal starting quantities and map pickups; cycling must not refill ammunition. |
| All Weapon Sandbox | Manually cycle all ten implemented weapons, independently of the map's normal weapon set. | Generous, bounded debug reserves; firing, reload, charging and overheating rules still apply. |

The ten weapons are assault rifle, pistol, sniper rifle, rocket launcher,
shotgun, plasma pistol, plasma rifle, needler, flamethrower and fuel rod gun.

## Physical map equipment

The access option changes carried inventory. It must not change the physical
equipment layout. All three options retain the selected map and gametype's
weapon, ammunition, grenade, powerup and health placements and respawn rules.
Gametype weapon-set and starting-equipment options remain effective. Normal
map pickups continue to supply additional ammunition in the sandbox.

Use source equipment filters, item-collection defaults and explicit scenario
spawn times. Do not combine mutually exclusive gametype placements or guess a
missing respawn rule. Preserve recognizable source locations in the map's
coordinate transform. If the renderer cannot represent a source level or
location, record that limitation instead of silently claiming exact placement.

Do not truncate the map arsenal to the runtime pickup cache. A physical pickup
capacity limit must be reported and resolved separately; it is not permission
to omit source equipment or scatter substitute weapons elsewhere.

## Acceptance

- Both ROMs, all 19 maps, solo and both human players in split screen.
- Menu selection, new saves, old-save migration, match restart, map change,
  death and respawn preserve the chosen mode and unrelated settings.
- Real Select/radial input reaches the expected arsenal without injected weapon
  IDs or inventory contents. The ordinary weapon-swap path still works.
- Starting magazines and reserves match the selected source loadout. Cycling
  preserves rounds, depletion stays depleted, and map pickups add ammunition.
- Physical equipment identities, transformed locations and respawn behavior
  agree across all three modes for the same map and gametype settings.
- Firing remains blocked during reload, empty magazines and required cooldown;
  battery, plasma-pistol charge and other weapon-specific behavior remain valid.
- ROM, debug symbols, generated source metadata and test receipts bind to the
  same fresh build. Emulator evidence and hardware acceptance remain separate.
