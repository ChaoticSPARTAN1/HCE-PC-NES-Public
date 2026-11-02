# Optional Zapper and two-player controls

The normal controller schemes and two-controller local multiplayer remain
available. The lobby's Select button cycles **AUTO**, **CONTROLLER ONLY**, and
**PAD + ZAPPER (CRT)** for a one-player match. AUTO detects a released, dark
port-2 Zapper signature over 30 menu frames. A detected gun gets its own icon
and a player-one aiming label in the join screen; it never joins as player two.
Two-player matches always disable the Zapper scheme.

Use a controller in port 1 and a Zapper in port 2. The controller keeps movement,
turning, strafing, melee, grenades, weapon selection, reload and pause. The gun
trigger repeats at the weapon's normal firing cadence for weapons whose source
behavior supports held fire (including the assault rifle). The pistol defaults
to one shot per pull. Settings > Player Setup > profile > Advanced Controls >
Pistol Fire selects SEMI AUTO or FULL AUTO; save the profile afterwards. A press
during cooldown stays queued until the weapon is ready. No optical probe or shot
runs while empty, reloading, cooling, overheating, carrying an objective, dead,
or using the radial menu. Presses in these states are discarded rather than
firing unexpectedly after a reload or ammo refill. Select+A still throws a grenade. Controller A (or R
on a detected SNES pad) remains available for normal crosshair fire; optical
shots use the gun's detected target only. The gun does not report coordinates.

With the plasma pistol, hold the gun trigger to charge, then release to run a
fresh optical target test and launch a tracking bolt toward the detected enemy.
A short hold cancels the charge. Empty battery, reload, objective carrying,
death or the radial menu cancel an armed charge. An optical miss still spends
the charged shot's battery but creates no stray centre-screen bolt.

Each shot briefly freezes the completed view, tests a black reference frame,
then flashes individual visible enemy rectangles. The sensor is polled through
the visible frame. A black interval separates target tests. An off-screen shot
or light on the black reference misses and consumes a round. Optical hitscan
shots damage the detected enemy; projectile weapons launch toward that enemy.
The test uses torso rectangles and does not award optical headshots. No optical
target means no invisible crosshair projectile can accidentally hit an enemy.
Grenades retain controller aiming. Six visible enemies can be tested; this is
the one-player bot limit. Target rectangles use the emitted, clipped actor cells
and are quantized to 8-pixel background tiles for the flash. Optical rectangles
have four pixels of tolerance and a minimum 24x24-pixel area inside the view, to give
small targets a usable CRT response. A failed first white scan gets one retry.
This is explicit optical target tolerance; a miss never becomes a centre shot.

On a detected target the reticle briefly moves to its screen-space centre, then
returns after 30 NMI frames. This confirms the identified target, not precise gun
coordinates. The HUD shows ZAP RDY, ZAP WAIT, RELOAD, NO AMMO, CARRYING or RESPAWN.

The original light sensor needs a compatible CRT. AUTO detects the electrical
device; it cannot prove the display will produce a usable optical signal.
The initial controls ROM was reported working with a physical Zapper; the
feedback changes below still need another physical test. A compatible emulator's light-gun
support can exercise the scheme on a computer display.

## Two-player sprites

The existing full-screen and split-screen art sets are retained. Each split view
now owns its OAM range: slots 0–31 for player one and 32–62 for player two. Slot
63 stays hidden. Player one's world actors cannot consume player two's weapon
slots. Large split-view animation overflow groups alternate within each player's
allocation; the single-view priority rotation is preserved. Shared hardware
limits still bound the number of world sprites visible in either half.

First-person frames use at most six sprites per scanline and one graphics page,
leaving the pickup page mapped throughout the view. Ground-weapon icons use at
most two cells. Some held guns are smaller to leave room for world sprites;
busy scenes still share the NES's total sprite and scanline limits.

## Validation

Build the full ROM with `python tools/build.py`, then run:

```
python -I tools/test_zapper.py
python -I tools/test_split_sprites.py
python -I tools/assets/check_sprites.py
```

The Zapper tests use Mesen's actual light sensor for hits and off-screen misses,
including pistol damage and rocket direction/damage, controller-only selection,
and a stuck-light fixture. Those six scenarios pass. Additional checks cover held assault-rifle and pistol
fire (six shots/60 damage and four shots/148 damage), empty/reload/cooldown/
overheat gating (zero probes and shots), queued cooldown presses, and serial
SNES R through expansion D1 with a Zapper still present. Seventeen scenarios cover default semi-auto pistol fire, the full-auto option,
release during an upload wait, release during a reload and a later ammo
refill without a stale queued shot.
Four more scenarios check optical charged hits, charged misses, short holds,
and reload cancellation. Ground-weapon checks cover all ten pickups beside all
ten held guns in idle/fire poses: 200 solo and 400 split-view cases. The live
overview has separate checks for both controller owners and all eight headings.
Detected-hit reticle feedback and its timeout are checked as well. Both-player tests traverse
ten weapons and eight animation/objective poses per player: 160 cases, checking
CHR pages, nonempty weapon sprites, OAM allocations and view clipping. All pass.
All 202 generated metasprites still decode exactly to their source previews.

The quick-ROM accuracy regression passes 20/20 checks with OAM corruption,
decay and evaluation behavior enabled. It covers 1,500 split frames, 1,500 solo
frames and 1,800 kill/pickup frames with zero OAM mismatches. Rebuild `--quick`
before that harness; it shares the debug-symbol filename with the full build.
The new full-ROM test runners reject mismatched ROM/debug hashes.

The initial controls ROM received physical Zapper feedback. Newer development
packages identify their exact ROM hash and included changes in their own README.
Use the combined main-polish hardware test when testing the native Blood Gulch
base exteriors together with the controls changes. The original cart files are
retained for comparison. Current emulator checks do not establish physical
hardware acceptance.

Rumble is off by default. It is configured at Settings > Player Setup > profile
> Controller Setup > Rumble, followed by Save Changes on the profile page. The
setting has been verified in the full ROM UI. Rumble still needs a motor-equipped
controller and an adapter that routes the required IO signal; the user's NES
Hub/SNES add-on wiring and physical rumble remain unverified.

## Implementation notes

`src/core/zapper.inc` documents the reserved state in the audio driver's unused
RAM gaps. During gameplay, the target table reuses the menu's `ui_buf` bytes;
the menu owns them again when gameplay ends. Optical probing uses menu-only
zero page and a staging-buffer palette copy while the normal display is stopped.
It restores the palette, invalidates composition caches and rebuilds the HUD.
Full device detection stays outside the gameplay IRQ schedule.

Frame submission snapshots its CHR pages before publishing the upload job. The
main thread can prepare the next weapon frame while a previous frame waits for
upload bandwidth. The queued snapshot remains paired with its completed OAM and
background. `tools/test_frame_pipeline.py --backpressure` checks this under a
deliberately stalled uploader, including actual PPU pattern-bank bytes, displayed
nametable tiles, all camera headings and ray quadrants. `--split` exercises both
human views; use `--rom build/base-lod-game/haloce_base_lod.nes` for the combined ROM.
The retired upload interrupt also enables interrupts before restoring NMI output;
a delayed NMI can then return without masking the next frame's first screen split.
The pipeline test checks the saved CPU interrupt flag on these handoffs.

Protocol references: [controller detection](https://www.nesdev.org/wiki/Controller_detection),
[Zapper](https://www.nesdev.org/wiki/Zapper), and
[Mesen's Zapper device](https://github.com/SourMesen/Mesen2/blob/master/Core/NES/Input/Zapper.h).


## Loading-screen and palette follow-up

Hang 'Em High's palette configuration now uses neutral stone/metal shades. The
map loader writes all 16 background colors, and the loading screen restores its
saved palette. Fresh Hang 'Em High and Battle Creek -> Hang 'Em High -> Battle
Creek checks match the configured colors; no prior-map palette carryover was
observed in those runs.

The loading sprite bank now has a transparent tile FF for the PPU's empty-sprite
fetches. Solid color 3 moves to FE in a loading-only copy of the final combo page
(CHR251); the sprite-zero timing marker and solid marker shapes use FE. The
background and gameplay sprite banks stay separate. A preserved pre-fix ROM
reproduces intermittent right-edge pixels; the fixed ROM has zero unexplained
background pixel changes after palette settling. Marker blinking can still occur
when more than eight markers share a scanline.

The obsolete background radar patch also replaced 25 combo tiles. Several maps
actually emitted those codes in their loading previews, so all 256 background
combinations are restored. The active radar uses its own HUD-bank artwork.

`python -I tools/test_map_display.py` traverses real match/postgame/lobby flows,
traces the bank-switch scanlines and compares 24 settled captures per loading
screen, masking only actual marker rectangles. It checks map palettes against
the current configuration and the palette saved before loading. `--maps 5`
checks a fresh Hang 'Em High; a comma-separated sequence checks transitions.
`--gametype 1` and `--gametype 2` exercise flag and ball markers. ROM/debug hashes
must match. `--expect-flicker --rom <preserved full ROM>` verifies the pre-fix
artifact instead of silently accepting an unproven before/after claim.


## Consistent D-pad look

Human yaw uses the 60 Hz controller clock, rather than the number of completed
world ticks. Heavy views can drop world ticks without changing a held direction's
angular speed. The renderer consumes a stable yaw snapshot; the NMI never changes
an actor angle or the camera while a frame is being drawn.

Sensitivity 1-10 selects a maximum rate in 256-angle units per 30 Hz interval.
Default 3 rises through 1, 2, 2, 3 at 0, 8, 16, 24 controller samples (0.4 seconds).
The settled default rate is about 127 degrees/second on NTSC. Releasing, changing
direction, holding Select or using the strafe modifier resets acceleration.
Two opposing direction buttons produce no turn. Zoom applies the existing 2x/8x
fine-aim divisors. Respawn and resume start from the player's current pose.
Display frame rate still limits visible smoothness.

`test_control_matrix.py` checks physical NES/SNES-Hub polling, both players,
southpaw, all ten sensitivities, three zoom states, radial modifiers and release.
It verifies yaw on every controller sample and that a world tick cannot apply it
a second time. `test_movement.py` compares equal-duration physical holds with
normal and deliberately delayed uploads, with bots and audio running; it also
checks strafe, scoped turns, release and respawn. Its output records displayed
frames separately from angular distance.
