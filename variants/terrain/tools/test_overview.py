"""Validate live map entry, participant markers, simulation and game restoration."""
import sys
sys.dont_write_bytecode=True
from pathlib import Path
import argparse,hashlib,json,os,re,shutil,subprocess

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'tools'))
from terrain_game import MAP_IDS


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--split',action='store_true');parser.add_argument('--full',action='store_true');parser.add_argument('--terrain-game',action='store_true');parser.add_argument('--terrain-map',choices=MAP_IDS,default='bloodgulch');parser.add_argument('--map',type=int,default=10,choices=range(19));args=parser.parse_args()
    if args.terrain_game:args.full=True
    build=ROOT/('build/terrain-game' if args.terrain_game else 'build/overview');rom=build/('haloce_terrain.nes' if args.terrain_game else 'haloce_overview.nes' if args.full else 'haloce_overview_quick.nes')
    if args.terrain_game:
        args.map=MAP_IDS[args.terrain_map]
        if args.terrain_map!='bloodgulch':
            build=ROOT/('build/terrain-game-'+args.terrain_map);rom=build/('haloce_terrain_'+args.terrain_map+'.nes')
    dbg=(build/'haloce.dbg').read_text()
    names=['start_match','map_id','init_bots','init_humans','game_tick','overview_match','overview_ready','overview_closed','overview_markers_done',
           'irq_map_combo','irq_map_font','om_markers','a_xl','a_xh','a_yl','a_yh','a_ang','a_flags','a_team','a_flash','a_hp','a_resp','a_w0','gm_teams','pal_buffer','ld_n','ld_bx','ld_by','ld_k','ld_col0','ld_row0']
    if args.terrain_game:names.extend(['terrain_quality','pad_new','pad_held','gm_over'])
    symbols={name:int(re.search(r'sym\tid=\d+,name="'+name+r'",[^\n]*?val=0x([0-9A-F]+)',dbg)[1],16) for name in names}
    runtime=ROOT/'tools-local/mesen-overview';runtime.mkdir(exist_ok=True)
    original=ROOT/'tools-local/mesen'
    for p in original.iterdir():
        if p.suffix.lower() in ('.exe','.dll','.txt') and not(runtime/p.name).exists():shutil.copy2(p,runtime/p.name)
    settings=json.loads((original/'settings.json').read_text(encoding='utf-8-sig'))
    settings.setdefault('Nes',{}).update(Port1={'Type':'NesController'},Port2={'Type':'NesController'},
        EnablePpuOamRowCorruption=True,EnableOamDecay=True,EnablePpuSpriteEvalBug=True)
    (runtime/'settings.json').write_text(json.dumps(settings))
    out=build/(('full-' if args.full else 'test-')+('split' if args.split else 'solo'));out.mkdir(exist_ok=True)
    if args.map!=10 and not args.terrain_game: out=build/(out.name+f'-map-{args.map}');out.mkdir(exist_ok=True)
    for name in ('failures.log','result.json'): (out/name).unlink(missing_ok=True)
    (runtime/'Saves'/rom.with_suffix('.sav').name).unlink(missing_ok=True)
    events=[]
    if args.full:
        sys.path.insert(0,str(ROOT/'tools'))
        import run_game_test as game
        steps=game.FRONT+(game.JOIN_SPLIT if args.split else game.JOIN_SOLO)+[(10,'A',None),(game.W,'',None),(10,'A',None),(game.W,'',None),(10,'A',None),(game.W,'',None),(10,'T',None)]
        frame=0
        for delay,buttons,_ in steps:
            frame+=delay
            if buttons: events.append(f'{frame}-{frame+2}:{buttons}');frame+=3
    env=dict(os.environ,OVERVIEW_OUT=out.as_posix(),OVERVIEW_TERRAIN=str(int(args.terrain_game)),OVERVIEW_MAP=str(args.map),OVERVIEW_SPLIT=str(int(args.split)),OVERVIEW_SCRIPT=';'.join(events),OVERVIEW_SYMS=';'.join(f'{k}={v}' for k,v in symbols.items()))
    subprocess.run([str(runtime/'Mesen.exe'),'--testRunner',str(ROOT/'tools/test_overview.lua'),str(rom),'--timeout=60'],env=env,check=True,timeout=70)
    result=json.loads((out/'result.json').read_text());result['rom_sha256']=hashlib.sha256(rom.read_bytes()).hexdigest()
    (out/'result.json').write_text(json.dumps(result,indent=2)+'\n');print(json.dumps(result,indent=2))


if __name__=='__main__':main()
