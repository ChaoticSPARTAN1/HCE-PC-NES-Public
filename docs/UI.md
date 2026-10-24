# HaloCE-NES front end (menus, Postgame Carnage Report, HUD art)

Private fan project. Everything under `private/ui-src/`, `src/gen/ui/` and `assets/gen/chr_ui.bin` /
`chr_hud.bin` is derived from the user's own Halo CE files (Xbox `ui.map`, `bloodgulch.map`, and the
PC UI tag `mp_map_grafix.bitmap`): never publish.

The menus copy the Xbox Halo CE shell: the HALO logo over the ring in space, the CE menu wording
(read out of `ui.map`'s unicode string lists), blue CE headers, dark panels with bright blue rounded
borders, dim-blue items with the selected one in white on a blue bar, CE button legends (green A /
red B), CE alerts ("ATTENTION", "ARE YOU SURE?", "OOPS!"), the CE gametype list (all 26 built-in
gametypes with their CE descriptions and CE game-type icons), the CE map previews and map blurbs,
the CE gametype editor (Game / Player / Item / Indicator options with the CE value names and the CE
caption for every value), profiles with the CE virtual keyboard, and the Postgame Carnage Report.

## Files

| Path | What |
| --- | --- |
| `src/ui/frontend.s` | BANK04: `ui_frontend`, `ui_postgame`, main loop + screen dispatcher, save data, title, all list menus, alerts, split-screen join, gametype select, map select; `game_cfg` (BSS2) |
| `src/ui/screens_b.s` | BANK05: pregame lobby, match start (fills `game_cfg`, announcer), Postgame Carnage Report |
| `src/ui/screens_c.s` | BANK12: option pages (+ ALL WEAPONS, RUMBLE), name keyboard, "STEP 1: SELECT GAME" |
| `src/ui/screens_d.s` | BANK47: `ui_loading`, the match loading screen (overhead map, spawn markers) |
| `src/ui/core.inc` | drawing core (VRAM queue, fonts, panels, attributes, list widget, sprite pictures, fades, gametype/profile access) assembled into each of the three code banks |
| `src/ui/ui_fixed.s` | UIFIXED (fixed bank 63, 212 bytes): `uf_copy`, `uf_rle_vram`, `uf_farcall` bank trampolines |
| `src/ui/data06.s`, `data07.s` | BANK06 (+BANK07) texts, BANK07 background nametables + sprite-picture records |
| `src/ui/ui.inc`, `const.inc`, `uihdr.inc` | RAM map, constants, common header |
| `src/ui/hud_tiles.inc` | HUD tile equates + HUD palette (generated) |
| `src/gen/ui/*.inc` | generated data (strings, captions, option tables, gametypes, nametables, previews) |
| `tools/assets/extract_ui.py` | reads `ui.map` / `bloodgulch.map` / PC `mp_map_grafix` (run with `python -I`) into `private/ui-src/` |
| `tools/assets/build_ui.py` | builds all UI + HUD art, CHR, generated asm, previews and HUD mock-ups (deterministic) |
| `tools/build_ui_test.py` | builds `build/ui_test.nes` (core + audio + UI + `src/tests/ui_test.s`) |
| `tools/run_ui_test.py` | drives the test ROM in Mesen (`tools/play.lua`) and saves `build/previews/ui/ui_*.png` |

Rebuild: `python -I tools/assets/extract_ui.py` (only when the sources change), then
`python tools/assets/build_ui.py`, then `python tools/build.py --ui` (game) or
`python tools/build_ui_test.py` + `python tools/run_ui_test.py` (UI test ROM + screenshots).
`tools/build_chr.py` picks up `assets/gen/chr_ui.bin` (pages 8-40) and `chr_hud.bin` (pages 4-7).

## Entry points (engine contract)

Both are called with BANK04 mapped at $A000 (`BANK_A000 #4` / `jsr`), interrupts as in menus
(`ppu_mode = 0`, no IRQ chain: call `game_display_end` first after gameplay). They return with
rendering off (`ppu_off` done), OAM cleared and BANK04 still mapped.

* `ui_frontend` -- cold boot: title -> main menu -> ... Returns when a match starts, with `game_cfg`
  filled, the menu song stopped and the CE announcer line queued (Slayer / Team Slayer / Capture
  the Flag; Oddball, King of the Hill and Race have no sample in the audio set, so they start silently).
  After a match (`ui_postgame` ran) it opens the pregame lobby directly, as CE does (B there goes back
  to map select / gametype select / join / multiplayer).
* `ui_postgame` -- CE "Postgame Carnage Report" from `a_kills`, `a_deaths`, `a_score`, `a_team`,
  `a_flags` (actors with `AF_INGAME` are listed), `team_score` (2 bytes, red, blue) and `gm_winner`
  (team game: 0 red / 1 blue; FFA: actor index; anything else = work it out from the scores, tie -> "TIE GAME").
  Plays `SONG_POSTGAME`; A/B/Start returns. Actors 0-1 show the players' profile names (default
  "PLAYER 1".."PLAYER 4"), bots 2-7 use CE random player names: BUTCHER, SNAKE, SHADOW, KILLER,
  PENGUIN, HOLLYWOOD.
* `ui_loading` (BANK47, `BANK_A000 #<.bank(ui_loading)`) -- called by `start_match` right after
  `load_map` + `copy_map_tables`, before `compose_reset`, rendering off. Shows ~3 s (draw ~25 frames
  black, 8-frame fade in, 160 frames, fade out): CE backdrop, the map's name (header) and gametype
  name, the overhead map, "LOADING..." with animated dots and a legend. Returns with rendering off,
  `ppu_mode` 0, OAM page $02 cleared, `pal_buffer` restored (load_map's BG palette + sprite palettes),
  `disp_chr+4/+5`/`disp_sp` changed (start_match sets them again). Uses STAGE0 ($6000-$63FF) and
  `ATTR_SHADOW` as scratch, which the following `compose_reset` clears.
  - Map: the bounding box of the open cells drawn with the combo tiles (CHR pages 0-3,
    tile = TL | TR<<2 | BL<<4 | BR<<6), 4x4 px chunks: one cell row per chunk row when the box is
    at most 32 cells tall, else two. NES pixels are 8:7, so horizontally a chunk column covers 8/7
    of that (nearest-cell sampling, `ld_x87`); markers use the same mapping (`ld_xc`).
    Chunk classes: black (rock / outside the arena), floor, wall (a solid cell within 1 cell, 8
    directions, of open floor: `LD_NEAR` bitmap), special (teleporters $A0-$DF; KOTH: hill zone $80).
    Wall hue = `map_styles[v & 15] & 1` of such a cell.
  - Two colour styles, SELECT (either player) toggles and adds ~2 s; remembered for the session in
    `LD_STYLE` = $7FFF (engine WBSS3 byte agreed with the engine owner; reset clears it, not saved):
    0 map colours (default, as tools/assets/map_report.py: floor = palette byte 5, walls = byte 2 /
    byte 10 by hue), 1 Halo UI (grey floor, CE-blue walls). Each 16 px quad gets P1 [black, floor,
    wall A, wall B], or with specials P2 [.., wall A, special] / P3 [.., wall B, special] (a survey
    pass sets the quad flags and keeps both tile encodings in STAGE1). Weapon markers turn dark grey
    on bright floors, power-ups are cyan (SP3 patched after `pal_build`). Palette changes go through
    `pal_buffer` (NMI upload). Drawing takes ~1 s of black before the fade-in (64x64 maps).
  - Markers: 8x8 sprites from $1000 with R2-R5 = combo pages 0-3, so any combo tile is a sprite: 4x4
    dots for weapons (white), grenades (orange), power-ups (green) at `it_x/it_y/it_id` (map slots
    0..ITEM_DROP0-1), 8x8 flags for CTF (`flag_pos`, red / periwinkle), a square for the oddball
    (`ball_x/y`). The marker list is rotated in OAM every frame (flicker instead of dropouts).
  - CHR split without an IRQ: rows 5 and 22-23 are the black panel fill (tile 1 is black in both
    banks). Each frame the main thread polls the sprite-0 hit at line 40 (sprite 0 black, behind the
    BG), maps the combo pages into R0/R1, busy-waits ~138 lines, maps the menu font back.
* `ui_pause` (BANK05) -- called by main.s `pause_match` when Start (either player, or the radial
  PAUSE wedge) is pressed in a match. `game_display_end` + `ppu_off`, then the current score in the
  Postgame Carnage Report layout: header = gametype name with the time left (M:SS, timed games),
  "RED TEAM LEADS" / "BLUE TEAM LEADS" / "<NAME> LEADS" / "TIED GAME", team totals (team games) or the
  score limit, every player's kills / deaths / score (`pg_sort`, `pg_draw_row`), legend "START RESUME".
  Start (either player) returns with rendering off, OAM cleared, `pad_new` cleared and `pal_buffer`
  restored (saved at STAGE0+$3C0). main.s then runs `compose_reset` and `match_display` (nametables,
  `hud_init`, CHR banks, `game_display_begin`, pad/tick edges cleared, tick clock reset).
  Without a valid save (quick build) the humans are listed as PLAYER 1 / PLAYER 2.

### `game_cfg` (BSS2, 31 bytes, each field exported)

| Field | Values | Source |
| --- | --- | --- |
| `cfg_map` | 0-18 contract map id | map select |
| `cfg_type` | 0 Slayer, 1 CTF, 2 Oddball, 3 King of the Hill, 4 Race | gametype |
| `cfg_teams` | 0 FFA, 1 teams (CTF always 1) | gametype "TEAM PLAY" |
| `cfg_score_limit` | kills (5/10/15/25/50), captures (1/3/5/10/15), minutes (oddball, KOTH: 1/2/5/10/15), laps (1/3/5/10/15/25) | gametype |
| `cfg_time_limit` | minutes, 0 none (0/5/10/15/20/30/45/60) | gametype (NES addition) |
| `cfg_humans` | 1 or 2 (split screen) | join screen |
| `cfg_bots` | 0-6 (humans + bots <= 8) | lobby |
| `cfg_bot_skill` | 0 Easy, 1 Normal, 2 Heroic, 3 Legendary | lobby |
| `cfg_p1_team`, `cfg_p2_team` | 0 red, 1 blue | lobby (P2 also with its own d-pad) |
| `cfg_shields` | 1 shields on | "SHIELDS" |
| `cfg_tracker` | 1 = other players show on the motion tracker | "PLAYERS ON RADAR" |
| `cfg_weapons` | CE weapon set: 0 Normal, 1 Pistols, 2 Rifles, 3 Plasma, 4 Sniper, 5 No sniping, 6 Rockets, 7 Shotguns, 8 Short range, 9 Human | "WEAPON SET" |
| `cfg_controls`, `cfg_p2_controls` | 0 default, 1 southpaw (alternate layout; suggestion: A/B swapped) | profile |
| `cfg_sens`, `cfg_p2_sens` | look sensitivity 1-10 (CE default 3) | profile |
| `cfg_lives` | 0 infinite, else 1/3/5 | "NUMBER OF LIVES" |
| `cfg_health` | max health in % / 10: 5, 10, 15, 20, 30, 40 | "MAXIMUM HEALTH" |
| `cfg_respawn` | seconds 0/5/10/15 | "RESPAWN TIME" |
| `cfg_growth` | seconds 0/5/10/15 | "RESPAWN GROWTH" |
| `cfg_invisible` | 1 all players camouflaged | "INVISIBLE PLAYERS" |
| `cfg_infgren` | 1 infinite grenades | "INFINITE GRENADES" |
| `cfg_equip` | 0 custom (map) starting weapons, 1 generic (pistol + AR + grenades) | "STARTING EQUIPMENT" |
| `cfg_objectives` | 0 motion tracker, 1 nav points, 2 none | "OBJECTIVES" |
| `cfg_opt1` | Slayer: 1 kill in order; CTF: 1 assault; Oddball: ball type 0 normal / 1 reverse tag / 2 juggernaut; KOTH: 1 moving hill; Race: 0 normal / 1 any order / 2 rally | type options |
| `cfg_opt2` | CTF: 1 flag must be at home to score; Oddball: speed with ball 0 normal / 1 slow / 2 fast | type options |
| `cfg_variant` | gametype list index (0-25 built-in, 26+ saved custom) | -- |
| `cfg_allwpn` | 1 ALL WEAPONS on (default): humans carry every weapon the map spawns, Select cycles them, walking over a weapon spawn adds ammo, no swap prompt; bots play normally. 0 = CE pickups | lobby row "ALL WEAPONS: ON/OFF" (any gametype); `st_skill` bit 7 set = off, saved in SAVE_LAST |
| `cfg_rumble`, `cfg_p2_rumble` | SNES rumble pad on port 1 / port 2: 0 off (default), 1 low, 2 medium, 3 high | profile "RUMBLE" (CONTROLLER SETUP), bits 2-3 of the profile's button-settings byte |

Which options the engine honours is the engine owner's call; the menu only exposes options that a
2D raycaster can implement (vehicles, flight controls, vibration, invert look, odd man out, suicide
penalty, team scoring, ball spawn count, friend indicators are not shown). Expected to be honoured
first: map, type, teams, score/time limit, humans, bots, skill, teams, shields, weapon set, lives,
tracker, sensitivity. Everything else is exported so it can be wired up later.

## Navigation map (CE Xbox structure)

```
TITLE (HALO logo, ring, PRESS START)
 └ Start/A -> MAIN MENU: CAMPAIGN | MULTIPLAYER | SETTINGS | GAME DEMOS      (B -> title)
     CAMPAIGN   -> alert "ATTENTION / THIS LEVEL UNAVAILABLE / YOU CANNOT PLAY THIS LEVEL... YET!"
     GAME DEMOS -> alert "ATTENTION / UNABLE TO COMPLETE THE LAST OPERATION."
     MULTIPLAYER: COOPERATIVE PLAY | SPLIT SCREEN | SYSTEM LINK PLAY | EDIT GAMETYPES   (CE descriptions below)
        COOPERATIVE PLAY -> alert;  SYSTEM LINK PLAY -> CE alert "YOU CAN'T PLAY SYSTEM LINK GAMES..."
        SPLIT SCREEN -> JOIN: one panel per controller: "PRESS A TO JOIN" -> choose a profile ->
                     "PROFILE SELECTED / PRESS A WHEN ALL PLAYERS HAVE SELECTED PROFILES"
                     (B steps back per player; B with nobody joined -> MULTIPLAYER)
          -> SELECT GAMETYPE (26 CE built-ins + saved customs, CE icon + description)
          -> SELECT MAP (19 maps, CE preview picture + CE blurb + player count)
          -> PREGAME LOBBY "SPLIT SCREEN": Map / Game Rules / Mode / Number of Players / Score Limit /
             Time Limit; rows: each human's team (team games, CE "CHOOSE TEAMS USING D-PAD"), BOTS,
             SKILL, ALL WEAPONS (NES addition, left/right: ON / OFF, hint line explains), START GAME
             (2 humans in a team game: 6 rows, 5 visible, the list scrolls). Start anywhere or A on START GAME starts the match
             (team game with 2 humans on one team and no bots -> CE alert "OOPS! YOU MUST FORM 2 TEAMS").
        EDIT GAMETYPES -> SELECT GAMETYPE TO EDIT (4 save slots; SELECT = delete with CE "ARE YOU SURE?")
          empty slot -> STEP 1: SELECT GAME (CTF, KING, SLAYER, ODDBALL, RACE: CE order, icons, descriptions)
          -> EDIT MULTIPLAYER GAMETYPE: CHANGE NAME | GAME OPTIONS | PLAYER OPTIONS | ITEM OPTIONS |
             INDICATOR OPTIONS | SAVE CHANGES  (B -> CE "DO YOU REALLY WANT TO BACK OUT WITHOUT SAVING")
             CHANGE NAME -> GAMETYPE NAME keyboard;  options pages -> SET GAME RULES / PLAYER OPTIONS /
             ITEM OPTIONS / INDICATOR OPTIONS (left/right/A change a value, CE caption for every value)
     SETTINGS: PLAYER SETUP | MULTIPLAYER SETUP (= EDIT GAMETYPES)
        PLAYER SETUP -> SELECT PROFILE TO EDIT (4 profiles) -> EDIT PROFILE SETTINGS:
           CHANGE NAME (PROFILE NAME keyboard) | CONTROLLER SETUP (BUTTON SETTINGS: DEFAULT / SOUTHPAW, RUMBLE) |
           ADVANCED SETUP (ADVANCED CONTROLS: LOOK SENSITIVITY 1-10, CE captions) | SAVE CHANGES
match (loading screen ~3 s; Start = pause scoreboard) -> POSTGAME CARNAGE REPORT -> (A) -> PREGAME LOBBY
```

Items added to generated option pages (screens_c.s `opt_extra_lo/hi`, one per page): a normal item
record with caption base `OPT_CAP_LOCAL` ($FF) followed by a pointer to a caption per value, all in
BANK12. Record kind 2 = profile field, value in bits 2-3 (used by RUMBLE); `opt_rd` / `opt_wr` read
and write values for every kind.

Controls everywhere: d-pad up/down moves the highlight (SFX_NAV, auto-repeat), A confirms
(SFX_CONFIRM), B goes back (SFX_BACK), Start = A (on option pages Start = done). Option pages:
left/right (or A) change the value. Keyboard: d-pad moves, A types / SPACE / DEL / DONE, B deletes,
Start = done (empty name -> CE "SORRY, YOU CAN'T CREATE A SAVED GAME FILE WITH AN EMPTY NAME").
`SONG_MENU` starts in `ui_frontend` and keeps playing across all menu screens.

## Screens (build/previews/ui/)

`ui_01_title`, `ui_02_main_menu`, `ui_03_alert_campaign`, `ui_04_multiplayer`, `ui_05_multiplayer_split`,
`ui_06_alert_syslink`, `ui_07_settings`, `ui_08_profiles`, `ui_09_profile_edit`, `ui_10_advanced_controls`,
`ui_11_sensitivity_5`, `ui_12_keyboard`, `ui_13_keyboard_typed`, `ui_14_edit_list`, `ui_15_step1_select_game`,
`ui_16_edit_gametype`, `ui_17_game_options`, `ui_18_game_options_time`, `ui_19_player_options`,
`ui_20_item_options`, `ui_21_indicator_options`, `ui_22_edit_list_saved`, `ui_23_alert_delete`,
`ui_24_back_settings`, `ui_30_join_empty`, `ui_31_join_choosing`, `ui_32_join_ready`,
`ui_33_select_gametype`, `ui_34_select_gametype_scrolled`, `ui_35_select_map`,
`ui_36_select_map_blood_gulch`, `ui_37_select_map_pc`, `ui_38_pregame`, `ui_39_pregame_changed`,
`ui_40_postgame` (team game), `ui_41_pregame_again`, `ui_50_alert_demos`, `ui_51_alert_discard`,
`ui_52_pregame_same_team`, `ui_53_alert_teams`, `ui_54_join_left_to_mp`; art: `bank_title_bg`,
`bank_menu_bg`, `map_previews_nes` (all 19 previews + 5 gametype icons as they appear on the NES),
`hud_tiles`, `hud_mockup_single`, `hud_mockup_split`. All `ui_*` are real Mesen captures of
`build/ui_test.nes` (`python tools/run_ui_test.py`; each scenario starts from an empty battery save).
`build/previews/ui_new/`: loading screen, pause scoreboard and the new options
(`python tools/run_ui_new_test.py [qsolo|qsplit|options|rumble|full|maps]`), plus `load_<type>_<map>`
captures; `tv/` holds every shot stretched to 8:7 (292 px wide), as a TV shows it.

## Memory

* Zero page $C0-$DF, RAM $0780-$07FF (layout in `src/ui/ui.inc`), BSS2 31 bytes (`game_cfg`).
* WRAM $7F00-$7FB6 battery save: "HCE1" signature, version, 4 profiles x 12 bytes (name[10], button
  setting, sensitivity index), 4 custom gametypes x 30 bytes (`VREC`, see `src/gen/ui/ui_gen.inc`),
  last lobby settings (8), 16-bit checksum at $7FB5. A bad signature/checksum re-initialises the save.
  Profile byte 10 (button settings): bits 0-1 layout, bits 2-3 rumble (screens_c `opt_rd`/`opt_wr` mask them).
  Lobby `st_skill` (SAVE_LAST+3): bits 0-1 bot skill, bit 7 ALL WEAPONS off. Gametype byte 29 is unused.
  $7FC0-$7FFF belongs to the engine (WBSS3).
* `ATTR_SHADOW` (64-byte attribute shadow, scratch) = $67C0, staging buffer 1's columns 30-31 (the
  renderer's "already sky" rows): free while the game display is stopped; `compose_reset` clears it.
* ROM: BANK04 7460 B, BANK05 6414 B, BANK06 6845 B (texts), BANK07 7663 B (1617 B art + caption
  overflow), BANK12 7402 B, BANK47 5314 B (loading screen; `tools/bank_maps.py` keeps nav data out of
  it), UIFIXED 212 B. CHR: pages 8-40 UI (title BG bank 8-11, menu BG bank 12-15,
  button sprites 16, map previews 17-35, gametype icons 36-40), pages 4-7 HUD. No cfg change.
* The drawing core is assembled into each code bank; screens in BANK05/BANK12 are reached through
  `uf_farcall` and request menu actions through `ui_action` ($07F3), executed by the BANK04 loop.
* VRAM updates go through `vram_queue` with at most 64 bytes per frame (`Q_BUDGET`): the menu NMI
  also does OAM DMA and palette uploads, and a full 120-byte queue overran vblank (garbage tiles).

## Art pipeline and provenance

* Strings: every CE string is read from `ui.map` unicode string lists (`private/ui-src/strings.json`),
  upper-cased and re-wrapped for the NES panels. NES-specific texts (time-limit captions, controller
  captions, the split-screen description "two people ... up to six bots", PC map blurbs) are marked
  in `tools/assets/build_ui.py`.
* Fonts: 8x8 and 8x16 bitmap fonts drawn for the NES in a squarish CE style (the CE fonts
  `large_ui`/`small_ui` downscaled to 7 px were not legible). 8x16 = the 5x7 design with doubled
  stems and doubled height; 1-pixel blue drop shadow.
* Logo: `ui\shell\main_menu\halo_logo` letters, 192 px wide. Background: procedural ring rendered with
  the `halo inner ring` texture, Threshold (`sky\planets\threshold space`) and stars, reduced to the
  free tile slots (title bank 193 art tiles, menu bank 50).
* Map previews: `ui\shell\bitmaps\mp_map_grafix` from the Xbox `ui.map` (frames 0-12, the CE order:
  frame per map traced in HaloRecomp `multiplayer_game_set_bitmap_for_map`), the widget-visible
  140x114 crop scaled to 64x52, as 8x16 sprites (one 1 KB page each, 3 sprite palettes + black).
  The Xbox cache has no pictures for the six PC maps; they come from the PC build's 21-frame
  `mp_map_grafix.bitmap` in `Halo64-PC-Expansion/assets/tags-pc-ui` (the user's own tag files):
  frame 13 Ice Fields, 14 Death Island, 15 Danger Canyon, 16 Infinity, 17 Timberland,
  18 Gephyrophobia (order checked against HaloRecomp `custom_edition_maps.c`; pictures checked by eye).
  So no overview renders were needed. Map blurbs: CE `mp_map_select\map_data` for the Xbox maps; the
  PC maps use short blurbs written for this project.
* Gametype icons: `ui\shell\bitmaps\game_type_grafix` (CE order CTF, KOTH, Slayer, Oddball, Race).
* HUD weapon icons: CE pickup-message weapon outlines (`ui\hud\bitmaps\combined\hud_msg_icons`,
  `bloodgulch.map`), filled + outlined at 24x16 and 16x8; the fuel rod gun (not in the Xbox caches)
  is hand drawn. Other HUD pieces are drawn for the NES after the CE HUD bitmaps.

## HUD tiles (`assets/gen/chr_hud.bin`, CHR pages 4-7, `src/ui/hud_tiles.inc`)

Palette (= `hud_pal` in system.s): [$0F, $21 Halo HUD blue, $11 dark blue, $30 white].
Tile 0 blank, 1-3 solid, ASCII 32-95 at their codes (white, dark-blue shadow), and:

| Tiles | Piece |
| --- | --- |
| 4-21 | shield bar: `TILE_SHIELD_L/R` caps, `TILE_SHIELD_0..8` (n px filled), low-shield flash variants `TILE_SHIELD_FL/FR`, `TILE_SHIELD_F0..F4` (white frame) |
| 22-28 | health: caps, `TILE_HEALTH_0..2` (2 CE segments per tile), critical `TILE_HEALTH_C0/C1` |
| 29-31 | icons: shield bolt, health cross, battery |
| 96-115 | big ammo digits 8x16 (`TILE_DIGIT_BIG_n` above `TILE_DIGIT_BIG_n_LO`) |
| 116-138 | magazine meters: AR (4 rounds/tile), pistol (2), sniper (1), shotgun (2), rocket (1), needler (4), fuel rod (2) |
| 139-156 | plasma battery bar 0-8, overheat bar 0-8 |
| 157-158 | frag / plasma grenade icons (count with ASCII digits) |
| 159-218 | weapon icons 3x2 (`TILE_WICON_<W>`, rows base..base+2 / base+3..base+5), weapon id order |
| 219-238 | small weapon icons 2x1 (`TILE_WICON_SM_<W>`) for the split-screen rows |
| 239-250 | motion tracker 4x2 (`TILE_TRACKER`) + 4 blip positions (optional: the engine draws the tracker in the view) |
| 251-255 | flag, ball (skull), hill (crown), race flag, timer |

Layouts: `hud_mockup_single.png` (rows 0-1: shield/health, grenades, weapon icon, big ammo
count, two AR tick rows; optional rows 26-27: tracker, reserve, timer, team scores) and
`hud_mockup_split.png` (P1 rows 1 + 14, P2 row 15: one-row shield/health/weapon/ammo).

## Not verified / limits

* Only tested in Mesen (test ROM). Not run on hardware or the Analogue Pocket.
* The engine does not call `ui_frontend` / `ui_postgame` yet; the full ROM links with `--ui`.
* Announcer lines exist only for Slayer, Team Slayer and CTF.
* The menu text/art is retail-derived and private.
