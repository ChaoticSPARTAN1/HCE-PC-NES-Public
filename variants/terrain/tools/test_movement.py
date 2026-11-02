"""Check player facing through real gameplay ticks and asynchronous rendering."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.dont_write_bytecode = True
sys.path.insert(0, str(ROOT / 'tools'))
import run_game_test as game
from test_zapper import require_full_build


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--rom', type=Path, default=ROOT / 'build/haloce.nes')
    ap.add_argument('--map', type=int, choices=range(19), default=10)
    args = ap.parse_args()
    rom = args.rom.resolve()
    require_full_build(rom)
    runtime = ROOT / 'tools-local/mesen-movement'
    runtime.mkdir(parents=True, exist_ok=True)
    original = ROOT / 'tools-local/mesen'
    for p in original.iterdir():
        if p.suffix.lower() in ('.exe', '.dll', '.txt') and not (runtime / p.name).exists():
            shutil.copy2(p, runtime / p.name)
    config = json.loads((original / 'settings.json').read_text(encoding='utf-8-sig'))
    config.setdefault('Nes', {}).update(Port1={'Type':'NesController'}, Port2={'Type':'NesController'},
        EnablePpuOamRowCorruption=True, EnableOamDecay=True, EnablePpuSpriteEvalBug=True)
    (runtime / 'settings.json').write_text(json.dumps(config))
    (runtime / 'Saves' / rom.with_suffix('.sav').name).unlink(missing_ok=True)
    names = ['game_tick', 'do_move', 'a_ang', 'a_angf', 'a_turn', 'a_flags', 'a_hp',
             'a_sh', 'a_zoom', 'a_w0', 'a_mag0', 'a_carry', 'tick_pad', 'tick_edge',
             'cfg_controls', 'cfg_sens', 'snes_pad', 'aw_on', 'a_tmr', 'cam_ang', 'view_one',
             'start_match', 'map_id', 'a_xl', 'a_xh', 'a_yl', 'a_yh',
             'look_sample', 'look_sample_done', 'look_yaw_lo', 'look_yaw_hi', 'irq_budget',
             'pad_held', 'flip_count', 'gm_over', 'gm_limit', 'gm_time', 'a_score', 'a_resp']
    debug = (rom.parent / 'haloce.dbg').read_text()
    syms = {}
    for name in names:
        m = re.search(r'sym\t[^\n]*name="' + name + r'",[^\n]*val=0x([0-9A-F]+)', debug)
        if not m:
            raise RuntimeError('Missing symbol ' + name)
        syms[name] = int(m[1], 16)
    steps = game.FRONT + game.JOIN_SOLO + [(10, 'A', None), (game.W, '', None)] * 3 + [(10, 'T', None)]
    frame, events = 0, []
    for delay, buttons, _ in steps:
        frame += delay
        if buttons:
            events.append(f'{frame}-{frame+2}:{buttons}')
            frame += 3
    out = ROOT / 'build/previews/movement' / rom.stem / ('map-'+str(args.map))
    out.mkdir(parents=True, exist_ok=True)
    env = dict(os.environ, MOVE_OUT=out.as_posix(), MOVE_START=str(frame + 300),
               MOVE_MAP=str(args.map),
               MOVE_SYMS=';'.join(f'{k}={v}' for k, v in syms.items()), MOVE_SCRIPT=';'.join(events))
    for name in ('result.json','trace.txt'): (out/name).unlink(missing_ok=True)
    subprocess.run([str(runtime / 'Mesen.exe'), '--testRunner',
                    str(ROOT / 'tools/test_movement.lua'), str(rom), '--timeout=90'],
                   env=env, timeout=120, check=True)
    result = json.loads((out / 'result.json').read_text())
    result['rom_sha256'] = hashlib.sha256(rom.read_bytes()).hexdigest()
    (out / 'result.json').write_text(json.dumps(result, indent=2) + '\n')
    print(result)
    assert result['look_samples'] >= 2500 and result['ticks'] > 100
    assert result['delayed_reads'] > 100 and result['respawn_resets'] > 0
    for a,b in ((1,3),(5,7)):
        fast,slow=result['phases'][a],result['phases'][b]
        assert abs(fast['yaw_units']-slow['yaw_units']) <= 3, (fast,slow)
        assert slow['flips'] < fast['flips'], 'backpressure did not slow the display'
    assert result['failures'] == 0, 'Unexpected facing write or input direction'


if __name__ == '__main__':
    main()
