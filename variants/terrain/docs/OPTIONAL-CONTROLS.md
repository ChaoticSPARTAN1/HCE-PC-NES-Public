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
behavior supports held fire (including the assault rifle and pistol). A press
during cooldown stays queued until the weapon is ready. No optical probe or shot
runs while empty, reloading, cooling, overheating, carrying an objective, dead,
or using the radial menu. Presses in these states are discarded rather than
firing unexpectedly after a reload or ammo refill. Select+A still throws a grenade. Controller A (or R
on a detected SNES pad) remains available for normal crosshair fire; optical
shots use the gun's detected target only. The gun does not report coordinates.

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
have one tile of tolerance and a minimum 32x32-pixel area inside the view, to give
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
SNES R through expansion D1 with a Zapper still present. Fifteen scenarios pass, including release during a reload and a later ammo
refill without a stale queued shot.
Detected-hit reticle feedback and its timeout are checked as well. Both-player tests traverse
ten weapons and eight animation/objective poses per player: 160 cases, checking
CHR pages, nonempty weapon sprites, OAM allocations and view clipping. All pass.
All 202 generated metasprites still decode exactly to their source previews.

The quick-ROM accuracy regression passes 20/20 checks with OAM corruption,
decay and evaluation behavior enabled. It covers 1,500 split frames, 1,500 solo
frames and 1,800 kill/pickup frames with zero OAM mismatches. Rebuild `--quick`
before that harness; it shares the debug-symbol filename with the full build.
The new full-ROM test runners reject mismatched ROM/debug hashes.

The development ROM is staged locally under
`build/releases/controls-development-20261025/`. That initial build was copied to the EverDrive and received physical Zapper
feedback. The new feedback development build has not been copied to the card.
Neither build includes the pending native Blood Gulch base renderer.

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
