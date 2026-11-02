"""Verify pause and postgame human names, including a shared default profile."""
import sys
sys.dont_write_bytecode=True
import argparse,hashlib,json,os,re,shutil,subprocess
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'tools'))
import run_game_test as game
from test_zapper import require_full_build


def main():
    ap=argparse.ArgumentParser(description=__doc__);ap.add_argument('--rom',type=Path,default=ROOT/'build/haloce.nes');args=ap.parse_args()
    rom=args.rom.resolve();require_full_build(rom);dbg=(rom.parent/'haloce.dbg').read_text()
    names=['game_tick','pg_draw_row','pg_order','text_big','screen_show','gm_over','gm_winner','a_flags']
    syms={n:int(re.search(r'sym\t[^\n]*name="'+n+r'",[^\n]*val=0x([0-9A-F]+)',dbg)[1],16) for n in names}
    runtime=ROOT/'tools-local/mesen-scoreboard';runtime.mkdir(exist_ok=True);source=ROOT/'tools-local/mesen'
    for p in source.iterdir():
        if p.suffix.lower() in ('.exe','.dll','.txt') and not(runtime/p.name).exists():shutil.copy2(p,runtime/p.name)
    config=json.loads((source/'settings.json').read_text(encoding='utf-8-sig'));config.setdefault('Nes',{}).update(Port1={'Type':'NesController'},Port2={'Type':'NesController'})
    (runtime/'settings.json').write_text(json.dumps(config))
    steps=game.FRONT+game.JOIN_SPLIT+[(10,'A',None),(game.W,'',None)]*3+[(10,'T',None)]
    frame=0;events=[]
    for delay,buttons,_ in steps:
        frame+=delay
        if buttons:events.append(f'{frame}-{frame+2}:{buttons}');frame+=3
    for case in ('default','custom'):
        out=ROOT/'build/previews/scoreboard'/rom.stem/case;out.mkdir(parents=True,exist_ok=True)
        (runtime/'Saves'/rom.with_suffix('.sav').name).unlink(missing_ok=True)
        (out/'result.json').unlink(missing_ok=True)
        env=dict(os.environ,SCORE_OUT=out.as_posix(),SCORE_CASE=case,SCORE_START=str(frame+300),SCORE_SCRIPT=';'.join(events),SCORE_SYMS=';'.join(f'{k}={v}' for k,v in syms.items()))
        subprocess.run([str(runtime/'Mesen.exe'),'--testRunner',str(ROOT/'tools/test_scoreboard.lua'),str(rom),'--timeout=60'],env=env,check=True,timeout=80)
        result=json.loads((out/'result.json').read_text());result['rom_sha256']=hashlib.sha256(rom.read_bytes()).hexdigest()
        (out/'result.json').write_text(json.dumps(result,indent=2)+'\n');print(case,result)
        expected=['PLAYER 1','PLAYER 2'] if case=='default' else ['ALPHA','BRAVO']
        assert result['pause']==result['postgame']==expected


if __name__=='__main__':main()
