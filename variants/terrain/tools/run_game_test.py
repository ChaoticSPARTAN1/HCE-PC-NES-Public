"""Drive the full game ROM through the Halo CE front end into a match (Mesen).

usage: python tools/run_game_test.py [split|solo|ctf] ...
Uses the step format of tools/run_ui_test.py: (frames_to_wait, buttons, shot or None).
Screenshots land in build/previews/game/<shot>.png.
"""
import pathlib
import sys

import run_ui_test as ui

ROOT = pathlib.Path(__file__).resolve().parents[1]
ui.ROM = ROOT / "build" / "haloce.nes"
ui.OUT = ROOT / "build" / "previews" / "game"
ui.RUNS = ROOT / "build" / "game-shots"
T, W = ui.T, ui.W

FRONT = [(90, '', 'g01_title'), (10, T, None), (W, '', None), (10, 'D', None), (10, 'A', None), (W, '', None),
         (10, 'D', None), (10, 'A', None), (W, '', None)]
JOIN_SOLO = [(10, 'A', None), (15, '', None), (10, 'D', None), (10, 'A', None), (15, '', None)]
JOIN_SPLIT = [(10, 'A', None), (15, '', None), (10, 'PA', None), (15, '', None), (10, 'D', None), (10, 'A', None),
              (10, 'PA', None), (15, '', None)]
MAP_BG = [(10, 'A', None), (W, '', None)] + [(8, 'D', None)] * 10 + [(20, '', 'g02_map'), (10, 'A', None), (W, '', 'g03_lobby')]


def play(prefix, frames=900, script='UR'):
    steps = [(10, T, None)]
    t = 0
    while t < frames:
        steps.append((60, '', f'{prefix}_{t // 60:02d}'))
        steps.append((0, 'A' + script + 'PA' * 0, None))
        t += 63
    return steps


GAMEPLAY = [(10, T, None), (120, '', 'g10_start'), (5, 'AU', None), (120, '', 'g11'), (5, 'AR', None),
            (200, '', 'g12'), (5, 'AUL', None), (200, '', 'g13'), (300, '', 'g14')]

SCENARIOS = {
    'solo': FRONT + JOIN_SOLO + [(10, 'A', None), (W, '', 'g04_gametypes')] + MAP_BG + GAMEPLAY,
    'split': FRONT + JOIN_SPLIT + [(10, 'A', None), (W, '', 'g04_gametypes')] + MAP_BG + GAMEPLAY,
}

def frames_of(steps):
    f = 0
    for wait, btn, _ in steps:
        f += wait + (3 if btn else 0)
    return f


# match end: force gm_over a few seconds in -> Postgame Carnage Report -> lobby
_pre = FRONT + JOIN_SOLO + [(10, 'A', None), (W, '', None)] + MAP_BG + [(10, T, None)]
SCENARIOS['end'] = _pre + [(400, '', 'g20_ingame'), (260, '', 'g21_postgame'), (10, 'A', None),
                           (W + 40, '', 'g22_lobby_again'), (10, T, None), (200, '', 'g23_second_match')]

if __name__ == "__main__":
    import os
    import subprocess
    for name in sys.argv[1:] or list(SCENARIOS):
        if name == 'end':
            addr = subprocess.run([sys.executable, str(ROOT / "tools" / "sym.py"), "gm_over"],
                                  capture_output=True, text=True).stdout.strip()
            os.environ["POKE"] = f"{frames_of(_pre) + 300}:{addr}:1"
        ui.run(name, SCENARIOS[name])
        os.environ.pop("POKE", None)
