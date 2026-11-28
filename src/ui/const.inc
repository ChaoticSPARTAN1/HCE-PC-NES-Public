; HaloCE-NES menu constants shared by the UI code banks (split from frontend.s).
.ifndef UI_CONST_INC
UI_CONST_INC = 1
UI_BANK   = 4
TEXT_BANK = 6
ART_BANK  = 7
AF_INGAME = $08
S_TITLE    = 0
S_MENU     = 1
S_JOIN     = 2
S_GAMETYPE = 3
S_MAP      = 4
S_PREGAME  = 5
S_OPTIONS  = 6
S_KEYBOARD = 7
S_EDITTYPE = 8
S_ALERT    = 9
S_POSTGAME = 10
M_MAIN     = 0
M_MP       = 1
M_SETTINGS = 2
M_EDITMENU = 3
M_PROFEDIT = 4
M_PROFILES = 5
M_EDITLIST = 6
GO_MENU    = $40
SP         = $80
NUM_CUSTOM = 4
LEGEND_ROW = 27
; VRAM queue bytes (headers included) per vblank: the menu NMI also does OAM DMA (513
; cycles) and maybe a 32-byte palette upload; vram_drain costs ~15 cycles per byte.
Q_BUDGET = 64
MD_HDR = 0
MD_GET = 2
MD_TAB = 4
MD_CNT = 6
MD_ROW = 7
MD_COL = 8
MD_W   = 9
MD_BC0 = 10
MD_BC1 = 11
MD_VIS = 12
MD_DESC = 13
MD_ACT = 15
MD_B   = 17
MD_SLOT = 18
MD_BG  = 19
X_CAMPAIGN = SP|0
X_DEMOS    = SP|1
X_COOP     = SP|2
X_SYSLINK  = SP|3
X_SPLIT    = SP|4
X_EDIT_MP  = SP|5
X_EDIT_SET = SP|6
X_NAME_VAR = SP|7
X_OPT_GAME = SP|8
X_OPT_PLAYER = SP|9
X_OPT_ITEM = SP|10
X_OPT_IND  = SP|11
X_SAVE_VAR = SP|12
X_EDIT_PROF = SP|13
X_NAME_PROF = SP|14
X_OPT_CTRL = SP|15
X_OPT_ADV  = SP|16
X_SAVE_PROF = SP|17
X_EL_PICK  = SP|18
X_EM_BACK  = SP|19
X_TITLE    = SP|20
X_EL_BACK  = SP|21
X_JOIN     = SP|22
X_PREGAME  = SP|23
X_DEL_YES  = SP|24
X_EDITMENU = SP|25
X_EDITLIST = SP|26
X_PROFEDIT = SP|27
KB_ROW0 = 12
; gametype record byte 29 (V_RSV): unused (ALL WEAPONS is a lobby setting, ST_AW_OFF)
; st_skill saved in SAVE_LAST: low 2 bits bot skill; $80 normal (legacy OFF),
; $00 map cycle (legacy ON), $40 sandbox. $C0 is invalid -> normal.
ST_AW_OFF = $80
ST_AW_SANDBOX = $40
ST_AW_MASK = $C0
; profile byte PR_CONTROLS: bits 0-1 button settings (0 default, 1 southpaw), bits 2-3 rumble 0-3
PR_RUMBLE_SHIFT = 2
.endif
