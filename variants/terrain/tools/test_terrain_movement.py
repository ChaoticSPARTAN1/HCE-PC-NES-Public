"""Compare native outdoor movement/floor reuse with Classic and source ground."""
import sys
sys.dont_write_bytecode=True
from pathlib import Path
import argparse,hashlib,json,os,random,re,shutil,struct,subprocess
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'tools'))
import run_game_test as game
from source_solid_reference import SourceSolids
from terrain_game import MAP_IDS

def main():
    parser=argparse.ArgumentParser();parser.add_argument('--map',choices=MAP_IDS,default='bloodgulch');args=parser.parse_args()
    build=ROOT/('build/terrain-game' if args.map=='bloodgulch' else 'build/terrain-game-'+args.map)
    rom=build/('haloce_terrain.nes' if args.map=='bloodgulch' else 'haloce_terrain_'+args.map+'.nes');source=SourceSolids(build)
    if source.structures:ground=source.fields[::2]
    else:
        coarse=(source.source/'floors.bin').read_bytes()
        ground=bytes(coarse[(y//2)*64+x//2] for y in range(128) for x in range(128))
    out=build/'test-movement';out.mkdir(exist_ok=True)
    rng=random.Random(716490);cases=[]
    while len(cases)<3000:
        x,y=(rng.randrange(1,125)*128+rng.choice((0,1,23,24,31,32,63,64,103,104,127)) for _ in range(2))
        # Keep both endpoints clear of the native base neighbourhood. The
        # existing full-game fixtures independently cover fine base physics.
        if any((ox//8-1)*256<=x<((ox+w)//8+2)*256 and (oy//8-1)*256<=y<((oy+h)//8+2)*256 for base,_ in source.structures for ox,oy in [base['quarter_field_origin']] for w,h in [base['size']]):continue
        floor=ground[(y//128)*128+x//128]
        if floor==255:continue
        dx,dy=(rng.choice((-32,-16,-1,0,1,16,32)) for _ in range(2))
        if len(cases)%7==0:floor=255
        cases.append((x,y,floor,dx,dy))
    (out/'cases.bin').write_bytes(b''.join(struct.pack('<HHBhh',*c) for c in cases))
    (out/'ground.bin').write_bytes(ground)
    dbg=(build/'haloce.dbg').read_text();names=['start_match','map_id','init_humans','init_bots','terrain_game_view','move_actor_classic','terrain_actor_move','a_xl','a_xh','a_yl','a_yh','a_floor','a_flags','mv_dx','mv_dy','tc_point','tc_oldfloor','t_x','t_y','t_sx','uf_farcall']
    symbols={n:int(re.search(r'sym\t[^\n]*name="'+n+r'",[^\n]*val=0x([0-9A-F]+)',dbg)[1],16) for n in names}
    runtime=ROOT/'tools-local/mesen-terrain-movement';runtime.mkdir(exist_ok=True);original=ROOT/'tools-local/mesen'
    for p in original.iterdir():
        if p.suffix.lower() in ('.exe','.dll','.txt') and not(runtime/p.name).exists():shutil.copy2(p,runtime/p.name)
    settings=json.loads((original/'settings.json').read_text(encoding='utf-8-sig'));settings.setdefault('Nes',{}).update(Port1={'Type':'NesController'},Port2={'Type':'NesController'})
    (runtime/'settings.json').write_text(json.dumps(settings));(runtime/'Saves'/rom.with_suffix('.sav').name).unlink(missing_ok=True)
    frame=0;events=[]
    for delay,buttons,_ in game.FRONT+game.JOIN_SOLO+[(10,'A',None),(game.W,'',None)]*3+[(10,'T',None)]:
        frame+=delay
        if buttons:events.append(f'{frame}-{frame+2}:{buttons}');frame+=3
    for name in ('result.json','failure.txt'):(out/name).unlink(missing_ok=True)
    env=dict(os.environ,MOVEMENT_OUT=out.as_posix(),MOVEMENT_MAP=str(MAP_IDS[args.map]),MOVEMENT_SCRIPT=';'.join(events),MOVEMENT_SYMS=';'.join(f'{k}={v}' for k,v in symbols.items()))
    subprocess.run([str(runtime/'Mesen.exe'),'--testRunner',str(ROOT/'tools/test_terrain_movement.lua'),str(rom),'--timeout=60'],env=env,check=True,timeout=70)
    result=json.loads((out/'result.json').read_text());assert result['cases']==len(cases) and result['failures']==0 and result['reuse_cases']>500 and result['queried_cases']>500 and result['blocked_cases']>20
    result.update(rom_sha256=hashlib.sha256(rom.read_bytes()).hexdigest(),reference='actual Classic movement position/carry plus independent source heightfield; unknown floors and source column boundaries included',cycle_reference='paired actual Classic movement plus unconditional source query; excludes the old native dispatch overhead, conservatively favouring baseline; interrupts disabled, not gameplay FPS')
    (out/'result.json').write_text(json.dumps(result,indent=2)+'\n');print(json.dumps(result,indent=2))
if __name__=='__main__':main()
