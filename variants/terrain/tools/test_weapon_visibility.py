"""Check complete first-person gun cells through the full walking bob cycle.

Executes the full-menu game, reads expected frame sizes from its shipped ROM,
and checks the actual sprite builder output. Display timing has separate gates.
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
    parser.add_argument('--rom', type=Path, default=ROOT/'build/haloce.nes')
    parser.add_argument('--split', action='store_true')
    parser.add_argument('--map', type=int, choices=range(19), default=0)
    parser.add_argument('--pending', action='store_true', help='test expired flash timers retained for presentation')
    parser.add_argument('--pixels', action='store_true',
        help='compare every stable displayed weapon pixel with ROM art/palettes')
    args = parser.parse_args()
    if args.pending and args.pixels: parser.error('--pending is a separate presentation-latch fixture')
    rom = args.rom.resolve()
    require_full_build(rom)
    debug = (rom.parent/'haloce.dbg').read_text()
    names = ['start_match', 'map_id', 'init_bots', 'fp_draw_s', 'fp_draw_d',
             'oam_view', 'oam_end', 'oam_i', 'oam_lim', 'oam_ptr', 'ov_cam',
             'a_flags', 'a_w0', 'a_wpose', 'a_flash', 'a_reload', 'a_cool',
             'a_charge', 'a_carry', 'a_zoom', 'a_walk', 'ov_zoom', 'rad_on',
             'weapon_frame_table', 'weapon_frame_table_split', 'cfg_humans', 'mode',
             'oam_page', 'flip_count', 'fp_fire_pending']
    syms = {}
    for name in names:
        match = re.search(r'sym\t[^\n]*name="'+name+r'",[^\n]*val=0x([0-9A-F]+)', debug)
        if not match:
            raise RuntimeError('Missing symbol '+name)
        syms[name] = int(match[1], 16)
    runtime = ROOT/'tools-local/mesen-weapon-visibility'
    runtime.mkdir(parents=True, exist_ok=True)
    original = ROOT/'tools-local/mesen'
    for path in original.iterdir():
        if path.suffix.lower() in ('.exe', '.dll', '.txt') and not (runtime/path.name).exists():
            shutil.copy2(path, runtime/path.name)
    settings = json.loads((original/'settings.json').read_text(encoding='utf-8-sig'))
    settings.setdefault('Nes', {}).update(Port1={'Type': 'NesController'},
        Port2={'Type': 'NesController'}, EnablePpuOamRowCorruption=True,
        EnableOamDecay=True, EnablePpuSpriteEvalBug=True)
    (runtime/'settings.json').write_text(json.dumps(settings))
    (runtime/'Saves'/rom.with_suffix('.sav').name).unlink(missing_ok=True)
    steps = game.FRONT + (game.JOIN_SPLIT if args.split else game.JOIN_SOLO)
    steps += [(10, 'A', None), (game.W, '', None)]*3 + [(10, 'T', None)]
    frame, events = 0, []
    for delay, buttons, _ in steps:
        frame += delay
        if buttons:
            events.append(f'{frame}-{frame+2}:{buttons}')
            frame += 3
    family = 'weapon-pending' if args.pending else 'weapon-pixels' if args.pixels else 'weapon-visibility'
    out = ROOT/'build/previews'/family/rom.stem/('split' if args.split else 'solo')
    if args.map:out=out.with_name(out.name+'-map-'+str(args.map))
    out.mkdir(parents=True, exist_ok=True)
    for name in ('result.json', 'failures.log', 'pixel-comparison.json'):
        (out/name).unlink(missing_ok=True)
    env = dict(os.environ, VIS_OUT=out.as_posix(), VIS_START=str(frame+300),
        VIS_SPLIT=str(int(args.split)), VIS_PENDING=str(int(args.pending)), VIS_PIXELS=str(int(args.pixels)), VIS_MAP=str(args.map),
        VIS_SCRIPT=';'.join(events),
        VIS_SYMS=';'.join(f'{k}={v}' for k, v in syms.items()))
    timeout=600 if args.map else 120
    subprocess.run([str(runtime/'Mesen.exe'), '--testRunner',
        str(ROOT/'tools/test_weapon_visibility.lua'), str(rom), '--timeout='+str(timeout)],
        env=env, check=True, timeout=timeout+20)
    data = json.loads((out/'result.json').read_text())
    data['rom_sha256'] = hashlib.sha256(rom.read_bytes()).hexdigest()
    data['map']=args.map
    data['validation_passed'] = False
    (out/'result.json').write_text(json.dumps(data, indent=2)+'\n')
    assert data['humans'] == data['mode'] == (2 if args.split else 1)
    expected = 960*(2 if args.split else 1)
    assert (data['cases'] >= expected if args.pixels else data['cases'] == expected)
    assert data['failures'] == data['missing_cells'] == 0
    assert data['actual_cells'] == data['expected_cells'] > 10000
    assert data['captures'] == 12
    if args.pixels:
        from weapon_pixel_reference import compare
        assert data['pixel_captures'] == 960
        comparison = compare(rom, out, args.split, args.map)
        data['pixel_comparison'] = {k: v for k, v in comparison.items()
                                    if k != 'mismatched_cases'}
        data['validation_passed'] = (comparison['different_pixels'] ==
                                     comparison['metadata_mismatches'] == 0)
        (out/'result.json').write_text(json.dumps(data, indent=2)+'\n')
        print(data['pixel_comparison'])
        assert data['validation_passed'], 'displayed gun pixels differ from ROM art'
    else:
        data['validation_passed'] = True
        (out/'result.json').write_text(json.dumps(data, indent=2)+'\n')
    print(data)


if __name__ == '__main__':
    main()
