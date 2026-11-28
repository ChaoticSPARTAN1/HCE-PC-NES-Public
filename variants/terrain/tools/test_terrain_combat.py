"""Compare native point occupancy and actor sight with independent source slabs."""
import sys
sys.dont_write_bytecode=True
from pathlib import Path
import hashlib,json,os,random,re,shutil,struct,subprocess
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'tools'))
import run_game_test as game
from source_solid_reference import SourceSolids

def main():
    build=ROOT/'build/terrain-game';rom=build/'haloce_terrain.nes'
    reference=SourceSolids(build)
    metadata,structures,fields=reference.metadata,reference.structures,reference.fields
    intervals,occupied,sight=reference.intervals,reference.occupied,reference.sight
    cases=[];stances=[]
    for base,columns in structures:
        ox,oy=base['quarter_field_origin'];points=[]
        for cy,row in enumerate(columns):
            for cx,spans in enumerate(row):
                x,y=(ox+cx)*32+16,(oy+cy)*32+16
                heights={0,1,30,31,32,254}
                for lo,hi,*_ in spans:heights.update((max(0,lo-1),lo,max(0,hi-1),hi))
                for z in sorted(heights):cases.append((0,x,y,z,0,0,0,occupied(x,y,z)))
                for i,(_,hi,*_) in enumerate(spans):
                    ceiling=spans[i+1][0] if i+1<len(spans) else 255
                    if ceiling-hi>=metadata['collision_height']:points.append((x,y,hi))
        stances.append(points)
    # Map edges, outdoor field cells and boundary positions exercise ground
    # ownership rather than the compressed base records.
    rng=random.Random(4861)
    for _ in range(600):
        x,y=rng.randrange(16384),rng.randrange(16384);h=fields[((y//128)*128+x//128)*2]
        for z in {0,max(0,h-1),h,min(254,h+metadata['eye_height'])}:
            if z<255:cases.append((0,x,y,z,0,0,0,occupied(x,y,z)))
    for points in stances:
        for _ in range(500):
            a,b=rng.choice(points),rng.choice(points)
            a=(a[0]+rng.randrange(-16,16),a[1]+rng.randrange(-16,16),a[2])
            b=(b[0]+rng.randrange(-16,16),b[1]+rng.randrange(-16,16),b[2])
            cases.append((1,*a,*b,sight(a,b)))
        by_xy={}
        for p in points:by_xy.setdefault(p[:2],[]).append(p)
        for floors in by_xy.values():
            if len(floors)>1:
                a,b=floors[0],floors[-1]
                cases.extend([(1,*a,*b,sight(a,b)),(1,*b,*a,sight(b,a))])
    outdoor=0
    while outdoor<1000:
        x,y=rng.randrange(16384),rng.randrange(16384)
        tx=x+rng.randrange(-3500,3501);ty=y+rng.randrange(-3500,3501)
        if not(0<=tx<16384 and 0<=ty<16384):continue
        ah=fields[((y//128)*128+x//128)*2];bh=fields[((ty//128)*128+tx//128)*2]
        if max(ah,bh)+metadata['eye_height']>=255:continue
        if occupied(x,y,ah+metadata['eye_height']) or occupied(tx,ty,bh+metadata['eye_height']):continue
        a,b=(x,y,ah),(tx,ty,bh)
        cases.append((1,*a,*b,sight(a,b)));outdoor+=1
    out=build/'test-combat';out.mkdir(exist_ok=True)
    (out/'cases.bin').write_bytes(b''.join(struct.pack('<BHHBHHBB',*case) for case in cases))
    def distance(a,b):
        dx,dy=abs((b[0]-a[0])//16),abs((b[1]-a[1])//16)
        return min(255,max(dx,dy)+(min(dx,dy)>>2)+(min(dx,dy)>>3))
    ai_cases=[];hidden_nearer=0;behind_nearer=0
    for points in stances:
        for _ in range(300):
            shooter,a,b=(rng.choice(points) for _ in range(3))
            angle=rng.choice((0,64,128,192))
            def forward(p):
                dx,dy=(p[0]-shooter[0])//16,(p[1]-shooter[1])//16
                return (dx,dy,-dx,-dy)[angle//64]*127//128>0
            candidates=[(distance(shooter,p),i) for i,p in enumerate((a,b)) if forward(p) and not sight(shooter,p) and distance(shooter,p)<255]
            expected=min(candidates)[1] if candidates else 255
            nearer=min((distance(shooter,p),i) for i,p in enumerate((a,b)))[1]
            hidden_nearer+=int(expected!=255 and nearer!=expected and sight(shooter,(a,b)[nearer]))
            behind_nearer+=int(expected!=255 and nearer!=expected and not forward((a,b)[nearer]))
            ai_cases.append((*shooter,*a,*b,angle,expected))
    assert hidden_nearer>20
    (out/'ai-cases.bin').write_bytes(b''.join(struct.pack('<HHBHHBHHBBB',*case) for case in ai_cases))
    shot_pool=[(*c[1:7],1-c[-1]) for c in cases if c[0]==1 and abs(c[1]-c[4])+abs(c[2]-c[5])>=64 and distance(c[1:4],c[4:7])<240]
    shot_cases=rng.sample(shot_pool,500)
    assert any(c[-1] for c in shot_cases) and any(not c[-1] for c in shot_cases)
    (out/'shot-cases.bin').write_bytes(b''.join(struct.pack('<HHBHHBB',*case) for case in shot_cases))
    (out/'case-summary.json').write_text(json.dumps(dict(points=sum(c[0]==0 for c in cases),sight=sum(c[0]==1 for c in cases),sight_visible=sum(c[0]==1 and c[-1]==0 for c in cases),sight_blocked=sum(c[0]==1 and c[-1]==1 for c in cases)),indent=2)+'\n')
    debug=(build/'haloce.dbg').read_text()
    names=['tc_point','tc_query_mode','tc_range_hi','tc_oldfloor','t_x','t_y','t_sx','los_actors','ts_may_hit','uf_farcall','a_floor','a_xl','a_xh','a_yl','a_yh','start_match','map_id','init_humans','init_bots','native_look_candidates','bi','a_tgt','a_flags','gm_teams','a_ang']
    names+=['fire_hitscan','cur','a_hp','a_sh','a_w0','r_ang']
    symbols={n:int(re.search(r'sym\t[^\n]*name="'+n+r'",[^\n]*val=0x([0-9A-F]+)',debug)[1],16) for n in names}
    runtime=ROOT/'tools-local/mesen-terrain-combat';runtime.mkdir(exist_ok=True)
    original=ROOT/'tools-local/mesen'
    for p in original.iterdir():
        if p.suffix.lower() in ('.exe','.dll','.txt') and not(runtime/p.name).exists():shutil.copy2(p,runtime/p.name)
    settings=json.loads((original/'settings.json').read_text(encoding='utf-8-sig'));settings.setdefault('Nes',{}).update(Port1={'Type':'NesController'},Port2={'Type':'NesController'})
    (runtime/'settings.json').write_text(json.dumps(settings));(runtime/'Saves'/rom.with_suffix('.sav').name).unlink(missing_ok=True)
    steps=game.FRONT+game.JOIN_SOLO+[(10,'A',None),(game.W,'',None)]*3+[(10,'T',None)]
    frame=0;events=[]
    for delay,buttons,_ in steps:
        frame+=delay
        if buttons:events.append(f'{frame}-{frame+2}:{buttons}');frame+=3
    for name in ('result.json','failure.txt','timeout.txt'):(out/name).unlink(missing_ok=True)
    env=dict(os.environ,COMBAT_OUT=out.as_posix(),COMBAT_SCRIPT=';'.join(events),COMBAT_SYMS=';'.join(f'{k}={v}' for k,v in symbols.items()))
    subprocess.run([str(runtime/'Mesen.exe'),'--testRunner',str(ROOT/'tools/test_terrain_combat.lua'),str(rom),'--timeout=60'],env=env,check=True,timeout=70)
    result=json.loads((out/'result.json').read_text());assert result['cases']==len(cases)+len(ai_cases)+len(shot_cases) and result['failures']==0 and result['ai_checks']==len(ai_cases) and result['hitscan_checks']==len(shot_cases)
    result['hidden_nearer_ai_cases']=hidden_nearer
    result['behind_nearer_ai_cases']=behind_nearer
    result['blocked_hitscan_cases']=sum(not c[-1] for c in shot_cases)
    result.update(rom_sha256=hashlib.sha256(rom.read_bytes()).hexdigest(),reference='complete source interval columns and continuous segment intersections')
    (out/'result.json').write_text(json.dumps(result,indent=2)+'\n');print(json.dumps(result,indent=2))

if __name__=='__main__':main()
