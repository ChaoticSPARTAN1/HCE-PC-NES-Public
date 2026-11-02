; Optional controller on port 1 + Zapper on port 2. Never a second player.
; Persistent bytes use the explicitly free audio gap ($0719-$0727).
.ifndef ZAPPER_INC
ZAPPER_INC = 1
zap_choice  = $0719      ; 0 auto, 1 controller only, 2 Zapper
zap_device  = $071A      ; consecutive dark/released signature found
zap_count   = $071B
zap_raw     = $071C      ; previous physical trigger bit
zap_edge    = $071D      ; NMI-latched trigger edges: bit0 press, bit1 release
zap_active  = $071E      ; match setting; always zero for two humans
zap_shot    = $071F      ; pending optical event: 1 shot, 2 charged release
zap_target  = $0720      ; actor id or $FF (off-target / dark check failed)
zap_n       = $0721      ; number of visible actor rectangles (0..6)
zap_first   = $0722      ; OAM start of current actor
zap_actor   = $0723
zap_scan    = $0724      ; NMI-only detection AND
zap_any     = $0725      ; NMI-only detection OR
zap_angle   = $0726      ; projectile direction for optical hit
zap_ready   = $0727      ; optical snapshot valid
; Gameplay-only alias of the menu's 34-byte ui_buf. Menu entry owns it again.
ZAP_BOXES   = $0780      ; 6 records: actor, left, top, right, bottom (exclusive)
zap_menu_device = $0778  ; menu detection status cache (after audio RAM)
zap_firing = $0779       ; optical trigger consumed on this simulation tick
zap_cursor_x = $077A     ; last detected target centre (screen pixels)
zap_cursor_y = $077B
zap_cursor_t = $077C     ; NMI frames before returning reticle to centre
zap_result = $077D       ; 0 none, 1 detected target, 2 miss
zap_hud_prev = $077E     ; last successfully queued firing-status label
zap_repeat_request = $077F ; main-thread request came from held repeat
.global zap_charge_hold   ; BSS2: plasma-pistol charge belongs to the Zapper
ZAP_MAX     = 6
.endif
