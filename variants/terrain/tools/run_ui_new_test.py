"""Mesen checks for the loading screen, the pause scoreboard and the ALL WEAPONS option.

usage: python tools/run_ui_new_test.py [qsolo|qsplit|options|rumble|full|maps|lobby_on|lobby_off|split_on|split_off|split_team] ...   (default: all)
qsolo/qsplit use build/haloce_quick.nes (python tools/build.py --quick), options/full
use build/haloce.nes. Screenshots: build/previews/ui_new/<scenario>_<shot>.png.
Step format as tools/run_ui_test.py: (frames_to_wait, buttons, shot or None).
`maps` captures the loading screen of several map / gametype pairs (quick build, values poked
into game_cfg and the engine copies during boot). Every shot also gets an 8:7 copy in
build/previews/ui_new/tv/ (256 -> 292 px wide: what a TV shows).
"""
import pathlib
import sys

import run_ui_test as ui
import run_game_test as game

ROOT = pathlib.Path(__file__).resolve().parents[1]
T, W = ui.T, ui.W
LOAD = 230          # loading screen: ~25 frames of drawing + ~180 shown

# quick build: the match starts at power-on (P2 holding Start = split screen)
QUICK = [(20, '', 'load_a'), (60, '', 'load_b'), (80, '', 'load_c'), (LOAD - 160, '', 'game_start'),
         (120, 'AU', None), (60, '', 'game_live'), (10, T, None), (40, '', 'pause'),
         (30, 'A', None), (20, '', 'pause_still'), (10, T, None), (5, '', 'resume_5'),
         (40, '', 'resume_45'), (100, 'AR', None), (60, '', 'resume_play'),
         (10, 'PT', None), (40, '', 'pause_p2'), (10, 'PT', None), (60, '', 'resume_p2')]
SPLIT_HOLD = [(0, 'PT', None)] * 4

# full ROM: edit a custom gametype -> GAME OPTIONS -> ALL WEAPONS
OPTIONS = [(90, '', None), (10, T, None), (W, '', None), (10, 'D', None), (10, 'A', None), (W, '', None),
           (10, 'D', None), (10, 'D', None), (10, 'D', None), (10, 'A', None), (W, '', None),
           (10, 'A', None), (W, '', None), (10, 'A', None), (W, '', None),     # slot 1 -> STEP 1 -> SLAYER
           (10, 'D', None), (10, 'A', None), (W, '', 'game_options'),
           (10, 'U', None), (20, '', 'all_weapons_on'), (10, 'R', None), (20, '', 'all_weapons_off'),
           (10, 'A', None), (20, '', 'all_weapons_on_again')]

# full ROM: SETTINGS -> PLAYER SETUP -> profile 1 -> CONTROLLER SETUP -> RUMBLE
RUMBLE = [(90, '', None), (10, T, None), (W, '', None), (10, 'D', None), (10, 'D', None), (10, 'A', None), (W, '', None),
          (10, 'A', None), (W, '', None), (10, 'A', None), (W, '', None), (10, 'D', None), (10, 'A', None),
          (W, '', 'controller_setup'), (10, 'D', None), (20, '', 'rumble_off'), (10, 'R', None), (20, '', 'rumble_low'),
          (10, 'R', None), (10, 'R', None), (20, '', 'rumble_high'), (10, 'U', None), (10, 'R', None),
          (20, '', 'button_southpaw_rumble_kept')]

# full ROM lobby: ALL WEAPONS row (FFA rows: BOTS, SKILL, ALL WEAPONS, START), then a match
# with Select taps (P1, and P2 in split screen)
_TO_GT_SOLO = game.FRONT + game.JOIN_SOLO + [(10, 'A', None), (W, '', None)]
_TO_GT_SPLIT = game.FRONT + game.JOIN_SPLIT + [(10, 'A', None), (W, '', None)]


def _lobby(to_gt, off, p2=False):
    steps = to_gt + game.MAP_BG + [(10, 'D', None), (10, 'D', None), (20, '', 'lobby_aw_on')]
    if off:
        steps += [(10, 'R', None), (20, '', 'lobby_aw_off')]
    steps += [(10, T, None), (LOAD + 20, '', 'game')]
    for i in range(3):
        steps += [(10, 'E', None), (60, '', f'select{i + 1}')]
    if p2:
        for i in range(3):
            steps += [(10, 'PE', None), (60, '', f'p2_select{i + 1}')]
    return steps


SCENARIOS = {
    'qsolo': ('haloce_quick.nes', QUICK),
    'qsplit': ('haloce_quick.nes', SPLIT_HOLD + QUICK),
    'options': ('haloce.nes', OPTIONS),
    'rumble': ('haloce.nes', RUMBLE),
    'lobby_on': ('haloce.nes', _lobby(_TO_GT_SOLO, False)),
    'lobby_off': ('haloce.nes', _lobby(_TO_GT_SOLO, True)),
    'split_on': ('haloce.nes', _lobby(_TO_GT_SPLIT, False, True)),
    'split_off': ('haloce.nes', _lobby(_TO_GT_SPLIT, True, True)),
    'split_team': ('haloce.nes', _TO_GT_SPLIT + [(10, 'U', None)] + game.MAP_BG
                   + [(10, 'D', None)] * 5 + [(20, '', 'lobby_scrolled')]),
    'full': ('haloce.nes', game.FRONT + game.JOIN_SOLO + [(10, 'A', None), (W, '', None)] + game.MAP_BG
             + [(10, T, None), (40, '', 'load_a'), (100, '', 'load_b'), (LOAD, '', 'game_start'),
                (10, T, None), (40, '', 'pause'), (10, T, None), (60, '', 'resume')]),
}

MAP_CASES = [(10, 1, 1, "ctf_blood_gulch"), (1, 0, 0, "slayer_sidewinder"), (16, 0, 0, "slayer_ice_fields"),
             (2, 0, 0, "slayer_damnation"), (9, 1, 1, "ctf_chiron"), (0, 1, 1, "ctf_battle_creek"),
             (5, 3, 0, "koth_hang_em_high"), (14, 2, 0, "oddball_death_island"), (4, 0, 0, "slayer_prisoner"),
             (13, 0, 0, "slayer_danger_canyon"), (17, 1, 1, "ctf_infinity"), (6, 0, 0, "slayer_chill_out")]


def tv(png):
    import site
    sys.path.append(site.getusersitepackages())
    from PIL import Image
    out = png.parent / "tv"
    out.mkdir(exist_ok=True)
    im = Image.open(png)
    im.resize((im.width * 8 // 7, im.height), Image.LANCZOS).save(out / png.name)


def run_maps():
    import os
    import subprocess
    sym = lambda n: subprocess.run([sys.executable, str(ROOT / "tools" / "sym.py"), n],
                                   capture_output=True, text=True).stdout.strip()
    addrs = [sym(n) for n in ("cfg_map", "cfg_type", "cfg_teams", "map_id", "gm_type", "gm_teams")]
    ui.ROM = ROOT / "build" / "haloce_quick.nes"
    for m, ty, te, name in MAP_CASES:
        os.environ["POKE"] = " ".join(f"{f}:{a}:{v:X}" for f in range(1, 14)
                                      for a, v in zip(addrs, (m, ty, te, m, ty, te)))
        # map colours, then SELECT -> the Halo UI colours
        ui.run(f"maps_{name}", [(150, '', f"load_{name}"), (5, 'E', None), (12, '', f"load_{name}_ui")])
        os.environ.pop("POKE", None)
        tv(ui.OUT / f"load_{name}.png")
        tv(ui.OUT / f"load_{name}_ui.png")


if __name__ == "__main__":
    ui.OUT = ROOT / "build" / "previews" / "ui_new"
    ui.RUNS = ROOT / "build" / "ui-new-shots"
    for name in sys.argv[1:] or list(SCENARIOS) + ["maps"]:
        if name == "maps":
            run_maps()
            continue
        rom, steps = SCENARIOS[name]
        ui.ROM = ROOT / "build" / rom
        ui.OUT = ROOT / "build" / "previews" / "ui_new"
        ui.RUNS = ROOT / "build" / "ui-new-shots"
        sav = ui.MESEN.parent / "Saves" / "haloce.sav"     # menu checks start from an empty save
        bak = sav.with_suffix(".sav.bak")
        if name not in ('qsolo', 'qsplit', 'full') and sav.exists():
            sav.replace(bak)
        try:
            ui.run(name, [(w, b, f"{name}_{s}" if s else None) for w, b, s in steps])
        finally:
            if bak.exists():
                bak.replace(sav)
        for _, _, s in steps:
            if s and (ui.OUT / f"{name}_{s}.png").exists():
                tv(ui.OUT / f"{name}_{s}.png")
