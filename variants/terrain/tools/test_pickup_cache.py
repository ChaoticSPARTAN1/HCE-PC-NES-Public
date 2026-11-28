"""Check visible pickup retention with off-screen or occluded cached items."""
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
sys.path.insert(0, str(ROOT/'tools'))
import run_game_test as game
from test_zapper import require_full_build


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--rom', type=Path, default=ROOT/'build/haloce.nes')
    parser.add_argument('--split', action='store_true')
    parser.add_argument('--out', type=Path)
    args = parser.parse_args()
    rom = args.rom.resolve()
    require_full_build(rom)
    debug = (rom.parent/'haloce.dbg').read_text()
    names = ['start_match','map_id','init_bots','view_one','collect','sort_ents','draw_ent',
             'ov_cam','a_flags','a_hp','a_sh','a_xl','a_xh','a_yl','a_yh','a_ang','a_angf',
             'a_w0','a_wpose','a_flash','a_reload','a_cool','a_charge','a_carry','a_walk','a_zoom',
             'rad_on','p_type','it_id','it_tmr','it_x','it_y','it_near','near_ph',
             'ent_n','ent_k','ent_i','oam_i','oam_ptr','cfg_humans','mode','oam_end']
    syms = {}
    for name in names:
        match = re.search(r'sym\t[^\n]*name="'+name+r'",[^\n]*val=0x([0-9A-F]+)', debug)
        if not match:
            raise RuntimeError('Missing symbol '+name)
        syms[name] = int(match[1], 16)
    parent = re.search(r'sym\tid=(\d+),name="draw_ent",[^\n]*val=',debug)[1]
    for name in ('pput','od'):
        syms[name] = int(re.search(r'sym\t[^\n]*name="@'+name+r'",[^\n]*parent='+parent+r',[^\n]*val=0x([0-9A-F]+)',debug)[1],16)
    runtime = ROOT/'tools-local/mesen-pickup-cache'
    runtime.mkdir(parents=True, exist_ok=True)
    source = ROOT/'tools-local/mesen'
    for path in source.iterdir():
        if path.suffix.lower() in ('.exe','.dll','.txt') and not (runtime/path.name).exists():
            shutil.copy2(path,runtime/path.name)
    config = json.loads((source/'settings.json').read_text(encoding='utf-8-sig'))
    config.setdefault('Nes',{}).update(Port1={'Type':'NesController'},Port2={'Type':'NesController'},
        EnablePpuOamRowCorruption=True,EnableOamDecay=True,EnablePpuSpriteEvalBug=True)
    (runtime/'settings.json').write_text(json.dumps(config))
    (runtime/'Saves'/rom.with_suffix('.sav').name).unlink(missing_ok=True)
    steps = game.FRONT + (game.JOIN_SPLIT if args.split else game.JOIN_SOLO)
    steps += [(10,'A',None),(game.W,'',None)]*3 + [(10,'T',None)]
    frame,events = 0,[]
    for delay,buttons,_ in steps:
        frame += delay
        if buttons:
            events.append(f'{frame}-{frame+2}:{buttons}')
            frame += 3
    out = (args.out or ROOT/'build/previews/pickup-cache'/rom.stem/('split' if args.split else 'solo')).resolve()
    out.mkdir(parents=True,exist_ok=True)
    for name in ('result.json','failures.log'):
        (out/name).unlink(missing_ok=True)
    env = dict(os.environ,CACHE_OUT=out.as_posix(),CACHE_START=str(frame+300),
        CACHE_SPLIT=str(int(args.split)),CACHE_SCRIPT=';'.join(events),
        CACHE_SYMS=';'.join(f'{k}={v}' for k,v in syms.items()))
    subprocess.run([str(runtime/'Mesen.exe'),'--testRunner',str(ROOT/'tools/test_pickup_cache.lua'),
        str(rom),'--timeout=90'],env=env,check=True,timeout=110)
    data = json.loads((out/'result.json').read_text())
    data['rom_sha256'] = hashlib.sha256(rom.read_bytes()).hexdigest()
    (out/'result.json').write_text(json.dumps(data,indent=2)+'\n')
    print(data)
    assert data['humans'] == data['mode'] == (2 if args.split else 1)
    assert len(data['cases']) == 9*(2 if args.split else 1)
    assert data['failures'] == 0
    assert all(c['checks']==16 and c['collected']==c['emitted']==c['visible']==16 for c in data['cases'])


if __name__=='__main__':
    main()
