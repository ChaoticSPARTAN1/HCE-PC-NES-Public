"""Full-menu two-controller sprite test: all weapons and both view allocations."""
import json
import hashlib
import argparse
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.dont_write_bytecode=True
sys.path.insert(0, str(ROOT / 'tools'))
import run_game_test as game
from test_zapper import require_full_build


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--rom',type=Path,default=ROOT/'build/haloce.nes')
    args=parser.parse_args()
    rom_path=args.rom.resolve()
    require_full_build(rom_path)
    runtime = ROOT / 'tools-local/mesen-split-sprites'
    runtime.mkdir(parents=True, exist_ok=True)
    original = ROOT / 'tools-local/mesen'
    for path in original.iterdir():
        if path.suffix.lower() in ('.exe', '.dll', '.txt') and not (runtime / path.name).exists():
            shutil.copy2(path, runtime / path.name)
    config = json.loads((original / 'settings.json').read_text(encoding='utf-8-sig'))
    config.setdefault('Nes', {}).update(Port2={'Type': 'NesController'},
        EnablePpuOamRowCorruption=True, EnableOamDecay=True, EnablePpuSpriteEvalBug=True)
    (runtime / 'settings.json').write_text(json.dumps(config), encoding='utf-8')
    debug = (rom_path.parent / 'haloce.dbg').read_text()
    names = ['fp_draw_d', 'oam_view', 'oam_i', 'oam_ptr', 'ov_cam', 'fp_pg', 'a_flags',
             'a_w0', 'a_wpose', 'a_flash', 'a_reload', 'a_cool', 'a_charge', 'a_carry',
             'a_zoom', 'a_walk', 'ov_zoom', 'rad_on', 'mode', 'cfg_humans',
             'tracker_dots', 'oam_next_view', 'oam_end', 'oam_lim', 'cfg_tracker',
             'a_xl', 'a_xh', 'a_yl', 'a_yh',
             'weapon_frame_pages_split', 'melee_frame_pages_split',
             'grenade_frame_pages_split', 'objective_frame_pages_split']
    syms = {}
    for name in names:
        match = re.search(r'sym\tid=\d+,name="' + re.escape(name) + r'",[^\n]*?val=0x([0-9A-F]+)', debug)
        if not match:
            raise RuntimeError('missing symbol ' + name)
        syms[name] = int(match[1], 16)
    rom = rom_path.read_bytes()
    # Banked CHR page tables are part of the shipped ROM, not the builder state.
    pages = {}
    for kind, count in [('weapon', 40), ('melee', 10), ('grenade', 6), ('objective', 4)]:
        address = syms[kind + '_frame_pages_split']
        offset = 16 + 32*8192 + address - 0xA000
        pages[kind] = list(rom[offset:offset+count])
    steps = game.FRONT + game.JOIN_SPLIT + [(10, 'A', None), (game.W, '', None),
        (10, 'A', None), (game.W, '', None), (10, 'A', None), (game.W, '', None)]
    frame, events = 0, []
    for wait, buttons, _ in steps:
        frame += wait
        if buttons:
            events.append(f'{frame}-{frame+2}:{buttons}')
            frame += 3
    events.append(f'{frame+20}-{frame+22}:T')
    out = ROOT / 'build/previews/split-sprites'
    if rom_path.stem!='haloce':
        out=out/rom_path.stem
    out.mkdir(parents=True, exist_ok=True)
    save = runtime / 'Saves'/rom_path.with_suffix('.sav').name
    if save.exists():
        save.unlink()
    env = dict(os.environ, PAIR_OUT=out.as_posix(), PAIR_START=str(frame+320),
        PAIR_SCRIPT=';'.join(events), PAIR_SYMS=';'.join(f'{k}={v}' for k,v in syms.items()),
        PAIR_PAGES=';'.join(k+'='+','.join(map(str,v)) for k,v in pages.items()))
    (out / 'result.json').unlink(missing_ok=True)
    subprocess.run([str(runtime / 'Mesen.exe'), '--testRunner',
        (ROOT / 'tools/test_split_sprites.lua').as_posix(),
        rom_path.as_posix(), '--timeout=90'], env=env, timeout=120, check=True)
    result = json.loads((out / 'result.json').read_text())
    result['rom_sha256']=hashlib.sha256(rom_path.read_bytes()).hexdigest()
    (out/'result.json').write_text(json.dumps(result,indent=2)+'\n')
    print(result)
    assert result['humans'] == result['mode'] == 2
    assert result['zapper'] == 0
    assert result['failures'] == 0
    assert result['cases'] == 160, 'each player must exercise 10 weapons x 8 poses'
    assert result['radar_stress_cases'] == 4, 'both players need full and one-slot radar allocation checks'


if __name__ == '__main__':
    main()
