"""Drive build/ui_test.nes in Mesen (tools/play.lua) and save named screenshots.

usage: python tools/run_ui_test.py [scenario ...]      (default: all)
Each scenario is a list of steps: (frames_to_wait, buttons, shot_name or None).
A step holds `buttons` for 3 frames after waiting, then waits again before the shot.
Screenshots land in build/previews/ui/<shot>.png; raw runs in build/ui-shots/<scenario>/.
"""
import os
import pathlib
import shutil
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
MESEN = ROOT / "tools-local" / "mesen" / "Mesen.exe"
ROM = ROOT / "build" / "ui_test.nes"
OUT = ROOT / "build" / "previews" / "ui"
RUNS = ROOT / "build" / "ui-shots"

T = 'T'   # start
# boot -> title needs ~40 frames; screen transitions take ~25 frames (fade out + build + fade in)
W = 45
SCENARIOS = {
    'menus': [(90, '', 'ui_01_title'), (20, T, None), (W, '', 'ui_02_main_menu'),
              (10, 'A', None), (W, '', 'ui_03_alert_campaign'), (10, 'A', None), (W, '', None),
              (10, 'D', None), (10, 'A', None), (W, '', 'ui_04_multiplayer'), (10, 'D', None), (15, '', 'ui_05_multiplayer_split'),
              (10, 'D', None), (10, 'A', None), (W, '', 'ui_06_alert_syslink'), (10, 'A', None), (W, '', None),
              (10, 'B', None), (W, '', None), (10, 'D', None), (10, 'A', None), (W, '', 'ui_07_settings'),
              (10, 'A', None), (W, '', 'ui_08_profiles'), (10, 'A', None), (W, '', 'ui_09_profile_edit'),
              (10, 'D', None), (10, 'D', None), (10, 'A', None), (W, '', 'ui_10_advanced_controls'),
              (10, 'R', None), (10, 'R', None), (15, '', 'ui_11_sensitivity_5'), (10, 'B', None), (W, '', None),
              (10, 'U', None), (10, 'U', None), (10, 'A', None), (W, '', 'ui_12_keyboard'),
              (10, 'B', None), (10, 'D', None), (8, 'R', None), (8, 'A', None), (8, 'R', None), (8, 'A', None),
              (15, '', 'ui_13_keyboard_typed'), (10, T, None), (W, '', None), (10, 'B', None), (W, '', None),
              (10, 'B', None), (W, '', None), (10, 'D', None), (10, 'A', None), (W, '', 'ui_14_edit_list'),
              (10, 'A', None), (W, '', 'ui_15_step1_select_game'), (10, 'A', None), (W, '', 'ui_16_edit_gametype'),
              (10, 'D', None), (10, 'A', None), (W, '', 'ui_17_game_options'), (10, 'R', None), (10, 'D', None),
              (10, 'D', None), (10, 'D', None), (15, '', 'ui_18_game_options_time'), (10, 'B', None), (W, '', None),
              (10, 'D', None), (10, 'A', None), (W, '', 'ui_19_player_options'), (10, 'B', None), (W, '', None),
              (10, 'D', None), (10, 'A', None), (W, '', 'ui_20_item_options'), (10, 'B', None), (W, '', None),
              (10, 'D', None), (10, 'A', None), (W, '', 'ui_21_indicator_options'), (10, 'B', None), (W, '', None),
              (10, 'D', None), (10, 'A', None), (W, '', 'ui_22_edit_list_saved'), (10, 'E', None), (W, '', 'ui_23_alert_delete'),
              (10, 'B', None), (W, '', None), (10, 'B', None), (W, '', 'ui_24_back_settings')],
    'match': [(90, '', None), (10, T, None), (W, '', None), (10, 'D', None), (10, 'A', None), (W, '', None),
              (10, 'D', None), (10, 'A', None), (W, '', 'ui_30_join_empty'), (10, 'A', None), (15, '', None),
              (10, 'PA', None), (15, '', 'ui_31_join_choosing'), (10, 'D', None), (10, 'A', None), (10, 'PA', None),
              (15, '', 'ui_32_join_ready'), (10, 'A', None), (W, '', 'ui_33_select_gametype'),
              (8, 'D', None), (8, 'D', None), (8, 'D', None), (8, 'D', None), (8, 'D', None), (8, 'D', None),
              (8, 'D', None), (8, 'D', None), (8, 'D', None), (8, 'D', None), (20, '', 'ui_34_select_gametype_scrolled'),
              (8, 'U', None), (8, 'U', None), (8, 'U', None), (8, 'U', None), (8, 'U', None), (8, 'U', None),
              (8, 'U', None), (8, 'U', None), (8, 'U', None), (8, 'U', None), (8, 'U', None), (20, '', None),
              (10, 'A', None), (W, '', 'ui_35_select_map'), (8, 'D', None), (8, 'D', None), (8, 'D', None),
              (8, 'D', None), (8, 'D', None), (8, 'D', None), (8, 'D', None), (8, 'D', None), (8, 'D', None),
              (8, 'D', None), (20, '', 'ui_36_select_map_blood_gulch'), (8, 'D', None), (8, 'D', None), (8, 'D', None),
              (8, 'D', None), (8, 'D', None), (20, '', 'ui_37_select_map_pc'), (10, 'A', None),
              (W, '', 'ui_38_pregame'), (10, 'D', None), (10, 'D', None), (10, 'R', None), (10, 'D', None),
              (10, 'R', None), (10, 'PR', None), (20, '', 'ui_39_pregame_changed'), (10, T, None),
              (W + 30, '', 'ui_40_postgame'), (10, 'A', None), (W + 20, '', 'ui_41_pregame_again')],
    'alerts': [(90, '', None), (10, T, None), (W, '', None), (8, 'D', None), (8, 'D', None), (8, 'D', None),
               (10, 'A', None), (W, '', 'ui_50_alert_demos'), (10, 'A', None), (W, '', None),
               (8, 'U', None), (8, 'U', None), (10, 'A', None), (W, '', None),
               (8, 'D', None), (8, 'D', None), (8, 'D', None), (10, 'A', None), (W, '', None),
               (10, 'A', None), (W, '', None), (10, 'A', None), (W, '', None),
               (10, 'B', None), (W, '', 'ui_51_alert_discard'), (10, 'A', None), (W, '', None),
               (10, 'B', None), (W, '', None), (8, 'U', None), (8, 'U', None), (10, 'A', None), (W, '', None),
               (10, 'A', None), (10, 'A', None), (10, 'PA', None), (10, 'PA', None), (10, 'A', None), (W, '', None),
               (10, 'U', None), (10, 'A', None), (W, '', None), (10, 'A', None), (W, '', None),
               (8, 'D', None), (8, 'D', None), (8, 'L', None), (8, 'L', None), (8, 'L', None), (8, 'L', None),
               (10, 'PR', None), (20, '', 'ui_52_pregame_same_team'), (10, T, None), (W, '', 'ui_53_alert_teams'),
               (10, 'A', None), (W, '', None), (10, 'B', None), (W, '', None), (10, 'B', None), (W, '', None),
               (10, 'B', None), (W, '', None), (10, 'PB', None), (10, 'PB', None), (10, 'B', None), (10, 'B', None),
               (W, '', 'ui_54_join_left_to_mp')],
}


def run(name, steps):
    frame = 0
    events = []
    shots = {}
    for wait, btn, shot in steps:
        frame += wait
        if btn:
            events.append(f"{frame}-{frame + 2}:{btn}")
            frame += 3
        if shot:
            shots[frame] = shot
    end = frame + 2
    sav = MESEN.parent / "Saves" / "ui_test.sav"      # start every scenario from an empty battery save
    if sav.exists():
        sav.unlink()
    d = RUNS / name
    if d.exists():
        shutil.rmtree(d)
    d.mkdir(parents=True)
    env = dict(os.environ, SHOT_DIR=d.as_posix(), SHOTS=" ".join(str(f) for f in shots), END=str(end),
               SCRIPT=";".join(events))
    subprocess.run([str(MESEN), "--testRunner", (ROOT / "tools" / "play.lua").as_posix(), ROM.as_posix(),
                    f"--timeout={end // 50 + 60}"], env=env, timeout=600, check=False)
    OUT.mkdir(parents=True, exist_ok=True)
    for f, shot in shots.items():
        src = d / f"f{f}.png"
        if src.exists():
            shutil.copy(src, OUT / f"{shot}.png")
            print("shot", shot)
        else:
            print("MISSING", shot, f)


def main():
    names = sys.argv[1:] or list(SCENARIOS)
    for n in names:
        run(n, SCENARIOS[n])


if __name__ == "__main__":
    main()
