"""Compare native sky staging with an independent ring/clipping reference."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.dont_write_bytecode=True
sys.path.insert(0,str(ROOT/'tools'))
import run_game_test as game
from test_zapper import require_full_build


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--split',action='store_true')
    ap.add_argument('--rom',type=Path,default=ROOT/'build/haloce.nes')
    args=ap.parse_args()
    rom=args.rom.resolve()
    require_full_build(rom)
    runtime=ROOT/'tools-local/mesen-sky'
    runtime.mkdir(parents=True,exist_ok=True)
    original=ROOT/'tools-local/mesen'
    for p in original.iterdir():
        if p.suffix.lower() in ('.exe','.dll','.txt') and not (runtime/p.name).exists():
            shutil.copy2(p,runtime/p.name)
    settings=json.loads((original/'settings.json').read_text(encoding='utf-8-sig'))
    settings.setdefault('Nes',{}).update(Port2={'Type':'NesController'})
    (runtime/'settings.json').write_text(json.dumps(settings))
    (runtime/'Saves'/rom.with_suffix('.sav').name).unlink(missing_ok=True)
    names=['render_skies','v_stage_hi','a_ang','sky_camera','mode','update_weapon_pals','map_id','start_match',
           'game_tick','a_xl','a_xh','a_yl','a_yh','a_flags','a_hp','a_sh']
    debug=(rom.parent/'haloce.dbg').read_text()
    syms={}
    for name in names:
        m=re.search(r'sym\t[^\n]*name="'+name+r'",[^\n]*val=0x([0-9A-F]+)',debug)
        if not m: raise RuntimeError('Missing symbol '+name)
        syms[name]=int(m[1],16)
    bank=re.search(r'sym\t[^\n]*name="SKY_RENDER_BANK",[^\n]*val=0x([0-9A-F]+)',debug)
    syms['SKY_RENDER_BANK']=int(bank[1],16) if bank else 0
    steps=game.FRONT+(game.JOIN_SPLIT if args.split else game.JOIN_SOLO)+[(10,'A',None),(game.W,'',None)]*3+[(10,'T',None)]
    f,events=0,[]
    for delay,buttons,_ in steps:
        f+=delay
        if buttons: events.append(f'{f}-{f+2}:{buttons}');f+=3
    out=ROOT/'build/previews/sky'/('split' if args.split else 'solo')
    if rom.stem!='haloce':
        out=out.parent/rom.stem/out.name
    out.mkdir(parents=True,exist_ok=True)
    env=dict(os.environ,SKY_OUT=out.as_posix(),SKY_START=str(f+300),
        SKY_SYMS=';'.join(f'{k}={v}' for k,v in syms.items()),SKY_SCRIPT=';'.join(events))
    (out/'result.json').unlink(missing_ok=True)
    subprocess.run([str(runtime/'Mesen.exe'),'--testRunner',str(ROOT/'tools/test_sky.lua'),str(rom),
        '--timeout=90'],env=env,check=True,timeout=120)
    result=json.loads((out/'result.json').read_text())
    result['rom_sha256']=hashlib.sha256(rom.read_bytes()).hexdigest()
    (out/'result.json').write_text(json.dumps(result,indent=2)+'\n')
    print(result)
    assert result['failures']==0 and result['checks']>=60 and result['ring_tiles']>0


if __name__=='__main__': main()
