; HaloCE-NES menu/UI shared equates (zero page $C0-$DF, RAM $0780-$07FF, WRAM $7F00-$7FFF).
.ifndef UI_INC
UI_INC = 1

; ---- zero page (menu only, $C0-$DF)
ui_ptr     = $C0      ; 2
ui_ptr2    = $C2      ; 2
uf_src     = $C4      ; 2  far source
uf_dst     = $C6      ; 2  far destination / far call target
u0         = $C8
u1         = $C9
u2         = $CA
u3         = $CB
u4         = $CC
u5         = $CD
ui_live    = $CE      ; 0: rendering off, write the PPU directly; 1: VRAM queue
ui_scr     = $CF      ; current screen
ui_next    = $D0      ; screen to build next ($FF none)
ui_sel     = $D1      ; list selection
ui_top     = $D2      ; list scroll
ui_in      = $D3      ; P1 new buttons (with auto-repeat)
ui_in2     = $D4      ; P2 new buttons
ui_row     = $D5      ; text cursor row
ui_col     = $D6      ; text cursor column
ui_addr    = $D7      ; 2  VRAM address
ui_holdb   = $D9
ui_holdc   = $DA
ui_exit    = $DB
ui_bgkind  = $DC      ; 0 title bank, 1 menu bank
ui_palsrc  = $DD      ; 2  BG palette (16 bytes) of the current screen
ui_qlen    = $DF      ; bytes left in the open VRAM queue entry

; ---- RAM $0780-$07FF
ui_buf     = $0780    ; 34  far copies / scratch
ui_edit    = $07A2    ; 30  gametype being edited (VREC)
st_variant = $07C0    ; gametype list index (0..)
st_map     = $07C1
st_bots    = $07C2
st_skill   = $07C3
st_team1   = $07C4
st_team2   = $07C5
st_prof1   = $07C6
st_prof2   = $07C7
st_jst     = $07C8    ; 2  join state per player (0 out, 1 choosing, 2 selected)
st_jsel    = $07CA    ; 2  profile cursor per player
st_slot    = $07CC    ; custom slot being edited
st_optpage = $07CD
st_kcur    = $07CE    ; keyboard cursor 0..49
st_klen    = $07CF
st_kmax    = $07D0
st_kptr    = $07D1    ; 2  name being edited
st_alert   = $07D3
st_aret    = $07D4    ; action after OK / NO
st_ayes    = $07D5    ; action after YES
st_sel     = $07D6    ; 7: remembered selections per menu ($07DD = uf_save)
spr_pal    = $07DE    ; 9  sprite palettes SP0-SP2 (colours 1-3)
l_row0     = $07E7
l_col      = $07E8
l_w        = $07E9
l_vis      = $07EA
l_bc0      = $07EB
l_bc1      = $07EC
l_cnt      = $07ED
l_get      = $07EE    ; 2  item getter (A = index -> ui_ptr)
l_tab      = $07F0    ; 2  static item table
st_humans  = $07F2
ui_action  = $07F3    ; deferred action from another code bank ($FF none)
st_magic   = $07F4    ; $A5 after a match: ui_frontend opens the pregame lobby
st_edret   = $07F5    ; action that leaves the gametype editor
st_menu    = $07F6    ; current menu descriptor index
st_prof    = $07F7    ; profile being edited
w0         = $07F8
w1         = $07F9
w2         = $07FA
w3         = $07FB
st_kret    = $07FC    ; action after the keyboard
st_blink   = $07FD
st_optret  = $07FE    ; action after an option page
st_pal     = $07FF    ; fade level

; ---- UIFIXED scratch (in RAM too)
uf_save    = $07DD    ; st_sel+7 is reserved for the trampolines
uf_cnt     = u4       ; 2: only during uf_rle_vram
uf_tmp     = u3

; ---- WRAM battery save ($7F00-$7FFF)
SAVE_SIG   = $7F00    ; "HCE1"
SAVE_VER   = $7F04
SAVE_PROF  = $7F05    ; 4 x PREC_SIZE (12)
SAVE_CUST  = $7F35    ; 4 x VREC_SIZE (30)
SAVE_LAST  = $7FAD    ; 8: variant, map, bots, skill, team1, team2, prof1, prof2
SAVE_SUM   = $7FB5    ; 2: checksum of $7F00-$7FB4
.ifdef TERRAIN_GAME
.assert SAVE_SUM+2 <= $7FB7, error, "save data overlaps native queued graphics"
.endif
SAVE_END   = $7FB5
; 64: attribute table shadow (scratch). It lives in staging buffer 1's columns
; 30-31 (the renderer's "already sky" rows, cleared by compose_reset), which are
; free whenever the game display is stopped: menus, loading screen, pause screen.
; Anything that uses it during a match must call compose_reset before rendering again.
; ($7FC0-$7FFF is the engine's WBSS3 now.)
ATTR_SHADOW = $67C0

.global uf_copy, uf_rle_vram, uf_farcall

.endif
