"""Check projectile owners, origins and headings across every map speed and actor.

The full game executes each weapon action in a clear fixture. This isolates the
map-speed arithmetic; it does not claim to play every map's geometry.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools'))
import run_game_test as game
from test_zapper import require_full_build


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--rom', type=Path, default=ROOT / 'build/haloce.nes')
    parser.add_argument('--max-cases', type=int, default=760, choices=range(1, 761))
    args = parser.parse_args()
    rom = args.rom.resolve()
    require_full_build(rom)
    debug = (rom.parent / 'haloce.dbg').read_text()
    names = ['game_tick', 'do_weapons', 'proj_update', 'spawn_proj', 'proj_set_vel',
             'start_match', 'map_id', 'map_speed', 'map_speed_tab', 'cur', 'wp_mag',
             'a_flags', 'a_inp', 'a_turn', 'a_strafe', 'a_hp', 'a_sh', 'a_w0', 'a_w1',
             'a_mag0', 'a_res0', 'a_cool', 'a_reload', 'a_carry', 'a_charge', 'a_wpose',
             'a_frag', 'a_plas', 'a_gsel', 'a_xl', 'a_xh', 'a_yl', 'a_yh', 'a_ang',
             'a_angf', 'a_zoom', 'tmp6', 'p_type', 'p_owner', 'p_xl', 'p_xh', 'p_yl', 'p_yh',
             'p_ang', 'gm_over', 'gm_limit', 'gm_time', 'aw_on']
    syms = {}
    for name in names:
        match = re.search(r'sym\t[^\n]*name="' + name + r'",[^\n]*val=0x([0-9A-F]+)', debug)
        if not match:
            raise RuntimeError('Missing symbol ' + name)
        syms[name] = int(match[1], 16)
    runtime = ROOT / 'tools-local/mesen-projectile-owners'
    runtime.mkdir(parents=True, exist_ok=True)
    source = ROOT / 'tools-local/mesen'
    for path in source.iterdir():
        if path.suffix.lower() in ('.exe', '.dll', '.txt') and not (runtime / path.name).exists():
            shutil.copy2(path, runtime / path.name)
    settings = json.loads((source / 'settings.json').read_text(encoding='utf-8-sig'))
    settings.setdefault('Nes', {}).update(Port1={'Type': 'NesController'},
        Port2={'Type': 'NesController'}, EnablePpuOamRowCorruption=True,
        EnableOamDecay=True, EnablePpuSpriteEvalBug=True)
    (runtime / 'settings.json').write_text(json.dumps(settings))
    (runtime / 'Saves' / rom.with_suffix('.sav').name).unlink(missing_ok=True)
    steps = game.FRONT + game.JOIN_SPLIT + [(10, 'A', None), (game.W, '', None)] * 3 + [(10, 'T', None)]
    frame, events = 0, []
    for delay, buttons, _ in steps:
        frame += delay
        if buttons:
            events.append(f'{frame}-{frame+2}:{buttons}')
            frame += 3
    out = ROOT / 'build/previews/projectile-owners' / rom.stem
    out.mkdir(parents=True, exist_ok=True)
    for name in ('result.json', 'failures.log'):
        (out / name).unlink(missing_ok=True)
    env = dict(os.environ, OWNER_OUT=out.as_posix(), OWNER_START=str(frame + 300),
        OWNER_LIMIT=str(args.max_cases), OWNER_SCRIPT=';'.join(events),
        OWNER_SYMS=';'.join(f'{k}={v}' for k, v in syms.items()))
    subprocess.run([str(runtime / 'Mesen.exe'), '--testRunner',
        str(ROOT / 'tools/test_projectile_owners.lua'), str(rom), '--timeout=90'],
        env=env, check=True, timeout=110)
    data = json.loads((out / 'result.json').read_text())
    data['rom_sha256'] = hashlib.sha256(rom.read_bytes()).hexdigest()
    (out / 'result.json').write_text(json.dumps(data, indent=2) + '\n')
    print(data)
    assert data['cases'] == args.max_cases and data['failures'] == 0
    assert data['spawns'] == data['origins'] == data['cases']
    if args.max_cases == 760:
        assert data['map_speed_entries'] == 19 and data['actors'] == 8 and data['actions'] == 5


if __name__ == '__main__':
    main()
