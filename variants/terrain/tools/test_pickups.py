"""Check visible ground weapons beside every held gun in both native view sizes."""
import sys
sys.dont_write_bytecode = True
import argparse, hashlib, json, os, re, shutil, subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'tools'))
import run_game_test as game
from test_zapper import require_full_build


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--rom', type=Path, default=ROOT/'build/haloce.nes')
    parser.add_argument('--split', action='store_true')
    args=parser.parse_args();rom=args.rom.resolve();require_full_build(rom)
    dbg=(rom.parent/'haloce.dbg').read_text()
    names=['fp_draw_s','fp_draw_d','collect','draw_ent','oam_i','oam_ptr','ov_cam',
           'a_flags','a_hp','a_sh','a_w0','a_flash','a_wpose','a_reload','a_cool',
           'a_charge','a_carry','a_zoom','a_walk','rad_on','p_type','it_id','it_tmr',
           'it_x','it_y','a_xl','a_xh','a_yl','a_yh','a_ang','start_match','map_id']
    symbols={}
    for name in names:
        symbols[name]=int(re.search(r'sym\t[^\n]*name="'+name+r'",[^\n]*val=0x([0-9A-F]+)',dbg)[1],16)
    parent=re.search(r'sym\tid=(\d+),name="draw_ent",[^\n]*val=',dbg)[1]
    for name in ('item','ir','pput','od'):
        symbols[name]=int(re.search(r'sym\t[^\n]*name="@'+name+r'",[^\n]*parent='+parent+r',[^\n]*val=0x([0-9A-F]+)',dbg)[1],16)
    runtime=ROOT/'tools-local/mesen-pickups';runtime.mkdir(exist_ok=True)
    original=ROOT/'tools-local/mesen'
    for p in original.iterdir():
        if p.suffix.lower() in ('.exe','.dll','.txt') and not (runtime/p.name).exists():shutil.copy2(p,runtime/p.name)
    config=json.loads((original/'settings.json').read_text(encoding='utf-8-sig'))
    config.setdefault('Nes',{}).update(Port1={'Type':'NesController'},Port2={'Type':'NesController'},
        EnablePpuOamRowCorruption=True,EnableOamDecay=True,EnablePpuSpriteEvalBug=True)
    (runtime/'settings.json').write_text(json.dumps(config))
    (runtime/'Saves'/rom.with_suffix('.sav').name).unlink(missing_ok=True)
    steps=game.FRONT+(game.JOIN_SPLIT if args.split else game.JOIN_SOLO)+[(10,'A',None),(game.W,'',None)]*3+[(10,'T',None)]
    frame=0;events=[]
    for delay,buttons,_ in steps:
        frame+=delay
        if buttons:events.append(f'{frame}-{frame+2}:{buttons}');frame+=3
    out=ROOT/'build/previews/pickups'/rom.stem/('split' if args.split else 'solo');out.mkdir(parents=True,exist_ok=True)
    env=dict(os.environ,PICKUP_OUT=out.as_posix(),PICKUP_START=str(frame+300),PICKUP_SPLIT=str(int(args.split)),
        PICKUP_SYMS=';'.join(f'{k}={v}' for k,v in symbols.items()),PICKUP_SCRIPT=';'.join(events))
    (out/'result.json').unlink(missing_ok=True)
    subprocess.run([str(runtime/'Mesen.exe'),'--testRunner',str(ROOT/'tools/test_pickups.lua'),str(rom),'--timeout=90'],env=env,check=True,timeout=110)
    result=json.loads((out/'result.json').read_text());result['rom_sha256']=hashlib.sha256(rom.read_bytes()).hexdigest()
    (out/'result.json').write_text(json.dumps(result,indent=2)+'\n')
    print({k:v for k,v in result.items() if k!='cases'})
    assert len(result['cases'])==(400 if args.split else 200)
    assert all(r['attempts']>0 and r['chr_rejections']==0 and r['emit_calls']==r['attempts'] and r['visible_cells']>=r['emit_calls'] for r in result['cases']), 'ground pickup disappeared beside a gun'


if __name__=='__main__':main()
