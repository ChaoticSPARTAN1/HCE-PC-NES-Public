"""Exercise the real 6502 conservative base culler against original ray samples."""
import sys
sys.dont_write_bytecode=True
from pathlib import Path
import hashlib,json,os,re,shutil,struct,subprocess

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'tools'))
import run_game_test as game

def main():
    build=ROOT/'build/terrain-game';rom=build/'haloce_terrain.nes'
    source=ROOT/'build/terrain-walk';packed=json.loads((build/'terrain-game-source.json').read_text())
    dbg=(build/'haloce.dbg').read_text()
    names=['ts_may_hit','tr_ray_x','tr_ray_y','ts_coarse_dx','ts_coarse_dy','ts_base','start_match','map_id','init_humans','init_bots']
    symbols={n:int(re.search(r'sym\tid=\d+,name="'+n+r'",[^\n]*?val=0x([0-9A-F]+)',dbg)[1],16) for n in names}
    rays=b''.join((source/f'rays-{i}.bin').read_bytes()[:7168] for i in range(2))
    vectors=[]
    for angle in range(64):
        ray=rays[angle*224:(angle+1)*224]
        for column in (0,14,27,28,42,55):
            vectors.append(tuple(struct.unpack('<h',bytes([ray[column+c*112],ray[column+c*112+56]]))[0] for c in range(2)))
    vectors+= [(0,0),(1,-1),(-1,1),(640,0),(-640,0),(0,640),(0,-640)]
    cameras=[(0,0),(0,32767),(32767,0),(32767,32767),(16384,16384)]
    for base in packed['structures']:
        ox,oy=(v*64 for v in base['quarter_field_origin']);width,height=base['size']
        cameras += [(ox,oy),(ox-513,oy-513),(ox+width*64+512,oy),(ox,oy+height*64+512)]
    cases=[]
    for index,base in enumerate(packed['structures']):
        ox,oy=(v*64 for v in base['quarter_field_origin'])
        for x,y in cameras:
            for dx,dy in vectors:cases.append((x-ox,y-oy,dx,dy,index))
    out=build/'test-clipping';out.mkdir(exist_ok=True)
    (out/'cases.bin').write_bytes(b''.join(struct.pack('<hhhhB',*c) for c in cases))
    for name in ('result.json','failure.txt','timeout.txt'):(out/name).unlink(missing_ok=True)
    runtime=ROOT/'tools-local/mesen-terrain-clip';runtime.mkdir(exist_ok=True)
    original=ROOT/'tools-local/mesen'
    for p in original.iterdir():
        if p.suffix.lower() in ('.exe','.dll','.txt') and not(runtime/p.name).exists():shutil.copy2(p,runtime/p.name)
    settings=json.loads((original/'settings.json').read_text(encoding='utf-8-sig'));settings.setdefault('Nes',{}).update(Port1={'Type':'NesController'},Port2={'Type':'NesController'})
    (runtime/'settings.json').write_text(json.dumps(settings));(runtime/'Saves'/rom.with_suffix('.sav').name).unlink(missing_ok=True)
    steps=game.FRONT+game.JOIN_SOLO+[(10,'A',None),(game.W,'',None),(10,'A',None),(game.W,'',None),(10,'A',None),(game.W,'',None),(10,'T',None)]
    frame=0;events=[]
    for delay,buttons,_ in steps:
        frame+=delay
        if buttons:events.append(f'{frame}-{frame+2}:{buttons}');frame+=3
    env=dict(os.environ,CLIP_OUT=out.as_posix(),CLIP_SCRIPT=';'.join(events),CLIP_SYMS=';'.join(f'{k}={v}' for k,v in symbols.items()),CLIP_DIMS=';'.join(','.join(map(str,b['size'])) for b in packed['structures']))
    subprocess.run([str(runtime/'Mesen.exe'),'--testRunner',str(ROOT/'tools/test_terrain_clip.lua'),str(rom),'--timeout=60'],env=env,check=True,timeout=70)
    result=json.loads((out/'result.json').read_text());assert result['cases']==len(cases) and result['failures']==0
    result.update(rom_sha256=hashlib.sha256(rom.read_bytes()).hexdigest(),reference='original 32 coarse endpoint box checks; native rejection must never discard a hit')
    (out/'result.json').write_text(json.dumps(result,indent=2)+'\n');print(json.dumps(result,indent=2))

if __name__=='__main__':main()
