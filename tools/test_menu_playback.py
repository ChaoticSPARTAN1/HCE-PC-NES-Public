#!/usr/bin/env python3
"""Execute the actual private source-menu game in Mesen; no synthetic ROM."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import shutil
import sys
sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[1]


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--renderer', choices=('main', 'native'), default='main')
    p.add_argument('--split-transition', action='store_true', help='Reserved; use test_source_menu_flow.py for transitions')
    p.add_argument('--project-root', type=Path)
    p.add_argument('--build-dir', type=Path)
    args = p.parse_args()
    if args.split_transition:
        raise ValueError('Run test_source_menu_flow.py for controller/game transitions')
    root = args.project_root.resolve() if args.project_root else (ROOT/'native' if args.renderer == 'native' and (ROOT/'native').is_dir() else ROOT)
    sys.path.insert(0, str(root/'tools/assets'))
    from menu_audio import encode
    lane = 'terrain-game' if args.renderer == 'native' else 'base-lod-architectural-v2-fit-game'
    stem = 'haloce_terrain' if args.renderer == 'native' else 'haloce_base_lod_architectural_v2_fit'
    build = args.build_dir.resolve() if args.build_dir else root/'build'/(lane+'-source-menu')
    rom = build/(stem+'.nes')
    receipt = json.loads((build/'source-menu.private.json').read_text())
    digest = lambda data: hashlib.sha256(data).hexdigest()
    if digest(rom.read_bytes()) != receipt['rom_sha256'] or digest((build/'haloce.dbg').read_bytes()) != receipt['debug_sha256']:
        raise ValueError('ROM/debug changed since private packing receipt')
    selected = receipt['selected']
    source = json.loads((root/'private/menu-source/receipt.json').read_text())
    intros = [d for s in source['sounds'] for d in s['decoded'] if d['sha256'] == selected['source_components_sha256'][0]]
    if len(intros) != 1:
        raise ValueError('No unique exact original intro frame boundary')
    payload, _, report = encode(root/'private/menu-source'/('candidate-%02d.wav' % selected['branch_id']), 0, intros[0]['frames'])
    if report['loop_byte'] != selected['loop_byte'] or report['source_sha256'] != selected['source_sha256']:
        raise ValueError('Exact source frame boundary changed')
    if digest(payload) != selected['payload_sha256']:
        raise ValueError('Independent whole PCM re-encode differs')
    out = root/'private/menu-playback'/('split' if args.split_transition else 'single')
    out.mkdir(parents=True, exist_ok=True)
    labels = {}
    for line in (build/'haloce.dbg').read_text().splitlines():
        m = re.match(r'^sym\s+.*?name="([^"]+)".*?val=0x([0-9A-Fa-f]+)', line)
        if m:
            labels[m[1]] = int(m[2], 16)
    prefixes, level = [], 64
    for value in payload:
        prefixes.append(level)
        for bit in range(8):
            level = min(126, level+2) if value & (1<<bit) else max(0, level-2)
    expected = 'return {payload={' + ','.join(map(str,payload)) + '},prefix={' + ','.join(map(str,prefixes)) + '},runs={'
    expected += ','.join('{bank=%d,address=%d,length=%d}' % (r['bank'],0xC000+r['address']*64,r['bytes']) for r in receipt['runs'])
    expected += '},loopRun=%d,loopByte=%d,split=%s,labels={' % (receipt['boundaries'][1]+1, selected['loop_byte']+1, str(args.split_transition).lower())
    expected += ','.join('[%s]=%d' % (json.dumps(k),v) for k,v in labels.items() if k in ('audio_update','menu_stream_irq','ui_frontend','ui_postgame','source_menu_request','source_menu_stop','sfx_play','dmc_play','cfg_humans','ui_scr','ui_exit','ui_next','ui_sel','game_state','g_state','main_loop','nmi'))
    expected += '}}\n'
    (out/'expected.lua').write_text(expected)
    result = out/'result.json'
    result.unlink(missing_ok=True)
    for name in ('dac', 'shift', 'buffer'):
        (out/(name+'-diagnostic.json')).unlink(missing_ok=True)
    original = root/'tools-local/mesen'
    runtime = root/'tools-local/mesen-source-audio'
    runtime.mkdir(parents=True, exist_ok=True)
    for path in original.iterdir():
        if path.suffix.lower() in ('.exe','.dll','.txt'):
            shutil.copy2(path,runtime/path.name)
    config=json.loads((original/'settings.json').read_text(encoding='utf-8-sig'))
    config.setdefault('Nes',{}).update(Port1={'Type':'NesController'},Port2={'Type':'NesController'},
        EnablePpuOamRowCorruption=True,EnableOamDecay=True,EnablePpuSpriteEvalBug=True)
    (runtime/'settings.json').write_text(json.dumps(config))
    (runtime/'Saves'/rom.with_suffix('.sav').name).unlink(missing_ok=True)
    mesen = runtime/'Mesen.exe'
    env = dict(os.environ, MENU_PLAYBACK_OUT=out.as_posix())
    execution = subprocess.run([str(mesen), '--testRunner', str(root/'tools/test_menu_playback.lua'), str(rom), '--timeout=240'], env=env, capture_output=True, text=True, timeout=260)
    (out/'mesen.log').write_text(execution.stdout+execution.stderr)
    if not result.exists():
        print('Mesen exit', execution.returncode, execution.stdout, execution.stderr)
        raise RuntimeError('No actual game Mesen result; see private log')
    report = json.loads(result.read_text())
    for name in ('dac', 'shift', 'buffer'):
        diagnostic = out/(name+'-diagnostic.json')
        if diagnostic.exists():
            print(name+' diagnostic', diagnostic.read_text())
    print(json.dumps(dict(**report, rom_sha256=receipt['rom_sha256']), sort_keys=True))
    if execution.returncode or not report['pass']:
        raise SystemExit(1)


if __name__ == '__main__':
    main()
