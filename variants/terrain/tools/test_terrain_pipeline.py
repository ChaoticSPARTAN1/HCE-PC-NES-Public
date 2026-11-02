"""Stress queued graphics ownership while the native game renders asynchronously."""
import sys
sys.dont_write_bytecode=True
from pathlib import Path
import argparse,hashlib,json,os,re,shutil,subprocess
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'tools'))
import run_game_test as game
from test_zapper import require_full_build

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--rom',type=Path,default=ROOT/'build/terrain-game/haloce_terrain.nes')
    parser.add_argument('--map',type=int,default=10)
    parser.add_argument('--split',action='store_true');args=parser.parse_args()
    rom=args.rom.resolve();require_full_build(rom)
    debug=(rom.parent/'haloce.dbg').read_text()
    names=['start_match','map_id','init_humans','init_bots','game_tick','job_ready','up_active',
           'job_chr','job_sp','queued_chr','queued_sp','job_chr_latch','job_sp_latch','gm_limit','gm_over','gm_time']
    symbols={name:int(re.search(r'sym\t[^\n]*name="'+name+r'",[^\n]*val=0x([0-9A-F]+)',debug)[1],16) for name in names}
    runtime=ROOT/'tools-local/mesen-terrain-pipeline';runtime.mkdir(exist_ok=True)
    original=ROOT/'tools-local/mesen'
    for path in original.iterdir():
        if path.suffix.lower() in ('.exe','.dll','.txt') and not(runtime/path.name).exists():shutil.copy2(path,runtime/path.name)
    settings=json.loads((original/'settings.json').read_text(encoding='utf-8-sig'))
    settings.setdefault('Nes',{}).update(Port1={'Type':'NesController'},Port2={'Type':'NesController'},EnablePpuOamRowCorruption=True,EnableOamDecay=True,EnablePpuSpriteEvalBug=True)
    (runtime/'settings.json').write_text(json.dumps(settings));(runtime/'Saves'/rom.with_suffix('.sav').name).unlink(missing_ok=True)
    steps=game.FRONT+(game.JOIN_SPLIT if args.split else game.JOIN_SOLO)+[(10,'A',None),(game.W,'',None)]*3+[(10,'T',None)]
    frame=0;events=[]
    for delay,buttons,_ in steps:
        frame+=delay
        if buttons:events.append(f'{frame}-{frame+2}:{buttons}');frame+=3
    out=rom.parent/('pipeline-split' if args.split else 'pipeline-solo');out.mkdir(exist_ok=True)
    for name in ('result.json','failures.log'):(out/name).unlink(missing_ok=True)
    env=dict(os.environ,PIPE_OUT=out.as_posix(),PIPE_SPLIT=str(int(args.split)),PIPE_MAP=str(args.map),PIPE_SCRIPT=';'.join(events),PIPE_SYMS=';'.join(f'{k}={v}' for k,v in symbols.items()))
    subprocess.run([str(runtime/'Mesen.exe'),'--testRunner',str(ROOT/'tools/test_terrain_pipeline.lua'),str(rom),'--timeout=60'],env=env,check=True,timeout=70)
    result=json.loads((out/'result.json').read_text())
    assert result['failures']==0 and result['uploaded_jobs']>=4 and result['mutated_bytes']>=40
    result['rom_sha256']=hashlib.sha256(rom.read_bytes()).hexdigest()
    (out/'result.json').write_text(json.dumps(result,indent=2)+'\n');print(json.dumps(result,indent=2))

if __name__=='__main__':main()
