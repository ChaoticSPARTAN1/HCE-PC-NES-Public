"""Check variable source-structure regions and exact collision-grid restoration."""
import sys
sys.dont_write_bytecode=True
from pathlib import Path
import argparse,hashlib,json,os,re,shutil,subprocess
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'tools'))
import run_game_test as game
from test_zapper import require_full_build


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--rom',type=Path,default=ROOT/'build/haloce.nes')
    args=ap.parse_args();rom=args.rom.resolve();require_full_build(rom)
    dbg=(rom.parent/'haloce.dbg').read_text()
    names=['start_match','map_id','init_bots','render_occlusion','base_lod_hide_grid',
           'base_lod_save_pose','base_lod_filter_rect','base_lod_filter_rect_done','base_lod_grid_restored',
           'a_xl','a_xh','a_yl','a_yh','a_ang','a_angf','a_flags','a_hp','a_sh','cam_x','cam_y','cam_ang','cam_frac','map_styles']
    syms={n:int(re.search(r'sym\t[^\n]*name="'+n+r'",[^\n]*val=0x([0-9A-F]+)',dbg)[1],16) for n in names}
    runtime=ROOT/'tools-local/mesen-base-filter';runtime.mkdir(exist_ok=True);source=ROOT/'tools-local/mesen'
    for p in source.iterdir():
        if p.suffix.lower() in ('.exe','.dll','.txt') and not(runtime/p.name).exists():shutil.copy2(p,runtime/p.name)
    settings=json.loads((source/'settings.json').read_text(encoding='utf-8-sig'))
    settings.setdefault('Nes',{}).update(Port1={'Type':'NesController'},Port2={'Type':'NesController'},
        EnablePpuOamRowCorruption=True,EnableOamDecay=True,EnablePpuSpriteEvalBug=True)
    (runtime/'settings.json').write_text(json.dumps(settings))
    (runtime/'Saves'/rom.with_suffix('.sav').name).unlink(missing_ok=True)
    steps=game.FRONT+game.JOIN_SOLO+[(10,'A',None),(game.W,'',None)]*3+[(10,'T',None)]
    frame=0;events=[]
    for delay,buttons,_ in steps:
        frame+=delay
        if buttons:events.append(f'{frame}-{frame+2}:{buttons}');frame+=3
    out=ROOT/'build/previews/base-filter'/rom.stem;out.mkdir(parents=True,exist_ok=True)
    env=dict(os.environ,FILTER_OUT=out.as_posix(),FILTER_START=str(frame+300),
             FILTER_SCRIPT=';'.join(events),FILTER_SYMS=';'.join(f'{k}={v}' for k,v in syms.items()))
    for name in ('result.json','failures.log'):(out/name).unlink(missing_ok=True)
    subprocess.run([str(runtime/'Mesen.exe'),'--testRunner',str(ROOT/'tools/test_base_filter.lua'),str(rom),'--timeout=60'],env=env,check=True,timeout=80)
    data=json.loads((out/'result.json').read_text());data['rom_sha256']=hashlib.sha256(rom.read_bytes()).hexdigest()
    (out/'result.json').write_text(json.dumps(data,indent=2)+'\n');print(data)
    assert data['failures']==0 and data['cases']==15
    assert data['checked_cells']>100000 and data['max_region_cells']==4096
    assert data['skipped_regions']>0 and data['special_checks']>0
    assert data['hidden_cell_checks']>0 and data['invalid_regions']==12


if __name__=='__main__':main()
