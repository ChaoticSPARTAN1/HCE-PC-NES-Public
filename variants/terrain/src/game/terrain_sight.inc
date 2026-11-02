; Native point-sight inputs. Positions are Classic Q8.8, heights are absolute
; source units. Menu-only temporary pointers/values are idle during gameplay
; and are refreshed after each live-overview simulation callback. C6/C7 remain
; owned by the far-call trampoline. Interrupt handlers never use these inputs.
.ifndef TERRAIN_SIGHT_INC
TERRAIN_SIGHT_INC=1
TL_START_X=$C0
TL_START_Y=$C2
TL_START_Z=$C4
TL_END_X=$C8
TL_END_Y=$CA
TL_END_Z=$CC
.endif
