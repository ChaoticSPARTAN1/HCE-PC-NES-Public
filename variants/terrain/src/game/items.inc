; HaloCE-NES item slots (map pickups + dropped weapons). Include after game.inc.
.ifndef ITEMS_INC
ITEMS_INC = 1

ITEM_DROPS   = 6                      ; slots for dropped weapons (death / swap)
ITEM_DROP0   = MAX_ITEMS - ITEM_DROPS ; first drop slot; map spawns use 0..ITEM_DROP0-1
ITEM_EMPTY   = $FF                    ; it_id of an unused slot
DROP_LIFE    = 30                     ; seconds a dropped weapon stays on the ground
BODY_LIFE    = 30                     ; seconds a recent corpse remains across respawn

; it_drop: rounds (magazine + reserve, max 255; battery % for energy weapons)
; of each drop slot. pickup_hint: per human (0/1) the id of the weapon under
; them that needs Select held to swap for, $FF none (refreshed every 8 ticks).
.global it_drop, pickup_hint
.global corpse_owner, corpse_age      ; six drop-slot records; age survives gun pickup

.endif
