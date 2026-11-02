# Main NES sandbox coverage

This ledger distinguishes source features, tested logic and displayed feedback.
A table or sound ID alone does not establish its in-game presentation. Every
result belongs to its recorded ROM hash. Physical acceptance remains pending.
The clean installer candidate must repeat the relevant runtime checks after
fresh generation; its generation and route-quality checks are unfinished.

## Weapons and player feedback

| Feature | Current evidence | Remaining acceptance |
| --- | --- | --- |
| All ten weapons, including Fuel Rod Gun | `test_weapons.py`: actual shots, ammunition use and playback for all ten; `test_weapon_visibility.py --pixels`: solo/split idle/fire/fire2 at all 32 walking phases | Physical appearance, mix and handling |
| Ammunition numbers and held-weapon HUD icons | `test_hud_feedback.py`: actual tiles in both nametables for all ten weapons and byte/count boundaries; solo/split | Magazine meter shape and transitions across every weapon |
| Reserve and grenade counts | HUD gate checks reserve, frag/plasma counters and compact health digits in both split views | Reserve presentation differs in the full-screen HUD; full event-to-display coverage remains open |
| Reload and empty firing locks | Optical empty/reload/release cases; split reload pose CHR/allocation; `test_weapon_cues.py` checks all seven applicable reload transfers, shooting lock during reload, three energy reload rejections and actual reload DMC bytes/registers | Physical reload animation/timing and audible mix |
| Plasma-pistol hold/release and tracking | Weapon logic, actual startup/release DMC playback and hold-cue APU admission; optical charge hit/miss/cancel/reload cases | Charged-bolt appearance, charge meter and hardware listening |
| Overheat, vent and ready | Weapon test checks lockout, rifle vent/pistol ready DMC playback and actual ready APU channel; optical cooldown/overheat locks | Every heat/battery meter and vent animation; hardware listening |
| Needler supercombine | Real timed trigger, nearby splash damage and actual supercombine sample playback | Attached-needle buildup and final blast pixels/scale |
| Melee and grenade throw poses | Split sprite gate selects the melee/throw frames, validates CHR and reserved view allocations for every held gun | Actual melee contact and damage feedback; full throw-to-explosion event chain |
| Rockets, frags and plasma grenades | Projectile owner/direction checks on all 19 maps; 32 near/far rocket, frag, plasma and Needler event cases verify separate-victim damage, admitted explosion samples, blast placement/scale and plasma-blue palette in solo/split | Physical audio/visual acceptance and arbitrary overlapping blasts; sample admission is not listening acceptance |
| Shield/body impacts on targets | Impact prepass preserves protected weapon/reticle priority; bounded placement stays on the victim. The 32 event cases cover 48 victim views and 26,439 displayed FX pixels against linked-ROM art/palettes, including previously starved split-view impacts | Lethal-hit/corpse feedback, arbitrary saturated crowds, additional wall scenes and hardware acceptance |
| Red targeting reticle | Source selection and generated red/normal art tables present | Actual color transition, visibility/occlusion and hit feedback across weapons |
| Fire release and semi-auto pistol | Optical repeat-release gate; controller matrix and semi/auto pistol cases | Physical controllers/adapters and menu-to-match option persistence |
| Optional one-player Zapper | Actual emulator optical model, port detection, hit/miss/ambient rejection, ammo/heat/reload gating, cursor appearance/return; never joins as P2 | CRT/EverDrive acceptance of this exact candidate |
| Optical firing-readiness words | HUD gate displays RDY, WAIT, RELOAD, NO AMMO, CARRYING and RESPAWN in both actual nametables | Verify readability on the CRT; gate uses controlled display states |
| SNES R fire | Controller matrix and optical suite exercise extended polling and R mapping | Specific adapter/controller on hardware |
| Rumble | Experimental protocol and settings present | Compatible physical pad/adapter/expansion wiring; not established by emulator tests |

## World, modes and menus

| Feature | Current evidence | Remaining acceptance |
| --- | --- | --- |
| Ground guns | Pickup-cache fixtures and held-gun/ground-item combinations retain emitted cells | Arbitrary crowds and physical scanline competition |
| Corpses | Death/respawn/pickup/expiry cases for all ten weapons; body CHR and actual displayed OAM/scanline eligibility checks | Arbitrary crowds; exact full-body pixels and long hardware sessions |
| Live overview | Real play, motion, eight facing directions, shooting highlights, death marks, palette/nametable/save restoration in solo/split | Readability and usefulness on hardware |
| Independent 2P guns | 160 weapon/pose cases plus radar stress; independent CHR and reserved OAM; displayed-pixel sweep covers both views | Sustained physical 2P play and worst-case world sprites |
| All 19 maps | All-map loading/palette/IRQ/background checks, plus projectile-owner cases on every map | Full matches, items, goals, traversal and visual review on every map; loading alone is not this proof |
| Blood Gulch bases | Independent source buildings, fitted directional captures, readable door/flag art, native/foreground clipping and real game approach/orbit checks | Hardware readability, source appearance and picture-rate acceptance |
| Other map bases | Map-specific capture validation passes for Blood Gulch and Battle Creek, including distinct source buildings and configurable aspect ratios | Battle Creek runtime drawing, matching layouts/art per map; BG qualification does not cover other bases |
| Symmetric base layouts in both ROMs | Required acceptance criterion: maps with symmetric bases retain the map-specific mirror relationship | Verify matched silhouettes, entrances, orientation and placement in both Classic and native terrain; team tint/markers remain distinct |
| Terrain/sky/water colors | Per-map palette and sky/ring gates; source terrain shading and water stay in the separate native lane | Native all-map color/scenery acceptance, especially water and multilevel maps |
| Flag and ball carrying art | Split sprite gate selects carrying frames and validates allocation/CHR | Pickup/drop/score event flow, indicators and announcements |
| Hill and race feedback | Mode logic/HUD source exists | Semantic HUD, route/goal progress, scoring and corresponding audio under real matches |
| Pause/postgame names | Real text calls with default P1/P2 and custom ALPHA/BRAVO; pause/postgame transitions | Every mode's final scores, rankings and win conditions |
| Save/profile restoration | Existing display/control/overview tests exercise saved-state checks | Power-cycle and hardware save acceptance for all options |

## Known navigation qualification issue

The inherited static navigation report misses its 99% route target on multiple
maps. A 200-pair baseline has eleven failed maps, worst 52.5% on Chiron TL-34;
the older 3,000-pair report lists fifteen. Region sizes, links and data invariants
pass. That simulator omits the real bot's stuck/home recovery, so its percentages
must not be presented as measured full-game success rates. The fresh recipe
currently retains the strict check and can fail there. The check has not been
relaxed or claimed passed; runtime navigation and its acceptance model need
further work.

The October 28 clean generation completed all nineteen navigation data sets,
then failed the retained 200-pair static gate on fourteen maps (worst 51.5%).
An independent diagnostic also exercised actual 6502 bot, movement and teleport
code on 3,800 fixed-goal routes, using each map's speed and collision radius:
3,578 reached within the speed-aware budget, 3,597 within the extended budget.
All grids and 704,328 navigation lookups matched their linked data. This isolates
real stalls/loops from the static model's mismatched movement assumptions;
neither result establishes full-match or physical navigation acceptance.
Steering-only and fractional-target experiments were rejected as regressions.
Qualified runtime source has been preserved while further candidates are tested.

The October 31 component checkpoint fixes a signed scaled-zero movement error
that could add a full negative cell, and a bot watchdog that confused diagonal
or transposed cell changes with no movement. The linked-code regression passes
4,864 movement vectors and eighteen watchdog cases. This does not qualify the
remaining all-map route failures or enable the clean installer.

The same checkpoint closes an OAM page-selection race during upload completion.
Deterministic handoff replay and live solo/split contention checks pass alongside
the existing weapon-pixel gates. Physical weapon/muzzle-flash acceptance remains
open. The loading regression additionally verifies all nineteen maps in both
modes and independently checks Hang Em High's grey palette under blue sky.

The controlled current-data route diagnostic reaches 3,670 of 3,800 fixed-goal
routes within the speed-aware budget and 3,694 within its extended budget, with
zero navigation/grid mismatches. This executes bot, game-tick and projectile
code without IRQ/NMI, rendering or combat, and does not qualify the 99% target.
Its map and navigation inputs differ from the historical diagnostic above.
Experimental waypoint changes remain outside the hardware checkpoint while
their broader route regressions are investigated.
