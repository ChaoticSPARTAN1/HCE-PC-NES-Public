"""Actual controller/menu/game/reference-menu lifetime checks.

Only gm_over is injected, once, as an explicit match-end fixture. Menu state,
configuration, PC, audio requests and inventory are never injected.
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


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--rom', type=Path, required=True)
    parser.add_argument('--renderer', choices=('main', 'native'), required=True)
    parser.add_argument('--control', choices=('solo', 'split', 'zapper'), required=True)
    args = parser.parse_args()
    native = args.renderer == 'native'
    lane = 'terrain-game' if native else 'base-lod-architectural-v2-fit-game'
    stem = 'haloce_terrain' if native else 'haloce_base_lod_architectural_v2_fit'
    rom = args.rom.resolve()
    build = rom.parent
    digest = lambda p: hashlib.sha256(p.read_bytes()).hexdigest()
    binding = dict(rom_sha256=digest(rom), debug_sha256=digest(build / 'haloce.dbg'))
    manifest = json.loads(rom.with_suffix('.build.json').read_text())
    if not manifest.get('reference_menu_audio') or manifest['quick'] or any(manifest.get(k) != v for k, v in binding.items()):
        raise ValueError('Fresh full ROM/debug binding required')
    text = (build / 'haloce.dbg').read_text()
    names = ('ui_sel', 'ui_scr', 'st_humans', 'st_menu', 'cfg_humans', 'cur_bank_a000',
             'upd_pregame', 'ui_frontend', 'ui_postgame', 'game_tick', 'mode', 'gm_over',
             'source_menu_stop', 'ref_active', 'dmc_play', 'map_id', 'a_flags')
    labels = {}
    for name in names:
        matches = re.findall(r'^sym\s+.*?name="' + name + r'".*?val=0x([0-9A-Fa-f]+)', text, re.M)
        if len(set(matches)) != 1:
            raise ValueError('Missing/ambiguous flow symbol: ' + name)
        labels[name] = int(matches[0], 16)
    out = ROOT / 'private/reference-menu-flow' / binding['rom_sha256'][:16] / args.control
    out.mkdir(parents=True, exist_ok=True)
    runtime = ROOT / 'tools-local' / ('mesen-reference-flow-' + args.control)
    runtime.mkdir(parents=True, exist_ok=True)
    original = ROOT / 'tools-local/mesen'
    for path in original.iterdir():
        if path.suffix.lower() in ('.exe', '.dll', '.txt'):
            shutil.copy2(path, runtime / path.name)
    config = json.loads((original / 'settings.json').read_text(encoding='utf-8-sig'))
    config.setdefault('Nes', {}).update(
        Port1={'Type': 'NesController'},
        Port2={'Type': 'NesZapper' if args.control == 'zapper' else 'NesController'},
        EnablePpuOamRowCorruption=True, EnableOamDecay=True, EnablePpuSpriteEvalBug=True)
    (runtime / 'settings.json').write_text(json.dumps(config))
    save = runtime / 'Saves' / rom.with_suffix('.sav').name
    save.unlink(missing_ok=True)  # disposable test runtime only
    join = game.JOIN_SPLIT if args.control == 'split' else game.JOIN_SOLO
    join = [(n, '' if buttons == 'D' else buttons, shot) for n, buttons, shot in join]
    steps = game.FRONT + join + [(10, 'A', None), (game.W, '', None)] * 3
    frame, events = 0, []
    for delay, buttons, _ in steps:
        frame += delay
        if buttons:
            events.append(dict(first=frame, last=frame + 2, buttons=buttons))
            frame += 3
    (out / 'input.json').write_text(json.dumps(dict(**binding, control=args.control,
                                                 labels=labels, events=events), indent=2))
    expected = 'return {control=' + json.dumps(args.control) + ',labels={'
    expected += ','.join('[' + json.dumps(k) + ']=' + str(v) for k, v in labels.items())
    expected += '},events={' + ','.join('{first=%d,last=%d,buttons=%s}' %
                                      (e['first'], e['last'], json.dumps(e['buttons'])) for e in events) + '}}'
    (out / 'flow.lua').write_text(expected)
    result = out / 'result.json'
    result.unlink(missing_ok=True)
    env = dict(os.environ, SOURCE_FLOW_OUT=out.as_posix())
    execution = subprocess.run([str(runtime / 'Mesen.exe'), '--testRunner',
        str(ROOT / 'tools/test_reference_menu_flow.lua'), str(rom), '--timeout=180'],
        env=env, capture_output=True, text=True, timeout=200)
    (out / 'runtime.log').write_text(execution.stdout + execution.stderr)
    if not result.exists():
        raise RuntimeError('No source-menu flow result; retained private logs')
    report = json.loads(result.read_text())
    report.update(binding)
    result.write_text(json.dumps(report, indent=2))
    print(json.dumps(report, sort_keys=True))
    if execution.returncode or not report['pass']:
        raise SystemExit(1)


if __name__ == '__main__':
    main()
