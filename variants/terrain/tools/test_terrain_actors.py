"""Check source-floor actor projection and actual native OAM collection."""
import sys
sys.dont_write_bytecode=True
from pathlib import Path
import collections,hashlib,json,os,random,re,shutil,struct,subprocess
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'tools'))
import run_game_test as game
from source_solid_reference import SourceSolids

def main():
    build=ROOT/'build/terrain-game';rom=build/'haloce_terrain.nes';world=SourceSolids(build)
    out=build/'test-actors';out.mkdir(exist_ok=True)
    anchors=[]
    for eye in (0,1,5,15,31,63,127,200,254):
        for foot in (0,1,5,15,31,63,127,200,254):
            for depth in (4,5,7,8,16,31,32,63,64,127,239):
                for horizon in (64,112,176):
                    for zoom in (0,1,3):
                        delta=(eye-foot)*160//depth
                        anchors.append((eye,foot,depth,horizon,zoom,horizon+max(-16383,min(16383,delta*(1<<zoom)))))
    (out/'anchors.bin').write_bytes(b''.join(struct.pack('<BBBBBh',*c) for c in anchors))
    corpse_anchors=anchors[::31]
    (out/'corpse-anchors.bin').write_bytes(b''.join(struct.pack('<BBBBBh',*c) for c in corpse_anchors))
    zooms=[(row,zoom,max(0,min(40,20+(row-20)*(1<<zoom)))) for row in range(41) for zoom in (0,1,3)]
    (out/'zooms.bin').write_bytes(b''.join(bytes(c) for c in zooms))
    rng=random.Random(71941);scenes=[];eye_height=world.metadata['eye_height']
    for base,columns in world.structures:
        rows=collections.defaultdict(list);cols=collections.defaultdict(list);ox,oy=base['quarter_field_origin']
        for cy,row in enumerate(columns):
            for cx,spans in enumerate(row):
                for i,(_,top,*_) in enumerate(spans):
                    ceiling=spans[i+1][0] if i+1<len(spans) else 255
                    if ceiling-top>=world.metadata['collision_height']:
                        point=((ox+cx)*32+16,(oy+cy)*32+16,top)
                        rows[cy].append(point);cols[cx].append(point)
        accepted=0
        while accepted<400:
            angle=(accepted%4)*64;axis=(angle//64)%2
            points=rng.choice(list((cols if axis else rows).values()))
            if len(points)<2:continue
            a,b=sorted(rng.sample(points,2),key=lambda p:p[axis])
            if angle>=128:a,b=b,a
            alive=rng.randrange(2)
            if not alive:
                # Corpse records retain quarter-cell positions independently
                # of the respawned owner, matching the death-record contract.
                b=((b[0]&~63)+32,(b[1]&~63)+32,b[2])
            depth=(abs(b[axis]-a[axis])//16)*127//128
            if not 4<=depth<240:continue
            eye=a[2]+eye_height
            anchor=112+(eye-b[2])*160//depth
            if not 52<=anchor<=180:continue
            visible=1-world.segment((*a[:2],eye),(*b[:2],b[2]+(eye_height if alive else 1)))
            scenes.append((*a,*b,alive,angle,visible,anchor));accepted+=1
    assert sum(c[-2] for c in scenes)>20 and sum(not c[-2] for c in scenes)>20
    assert sum(c[2]!=c[5] for c in scenes)>20
    (out/'scenes.bin').write_bytes(b''.join(struct.pack('<HHBHHBBBBh',*c) for c in scenes))
    debug=(build/'haloce.dbg').read_text()
    names=['start_match','map_id','init_humans','init_bots','ts_may_hit','uf_farcall','terrain_actor_anchor','terrain_actor_anchor_done','tr_zoom_height','cam_zoom','oam_view','ent_h','ent_i','ay','ang_hi','ov_hor','ov_top','ov_bot','ov_zoom','ov_cam','a_floor','a_xl','a_xh','a_yl','a_yh','a_flags','a_team','a_w0','p_type','it_id','cfg_tracker','rad_on','oam_ptr','oam_i','oam_lim','cam_x','cam_y','cam_ang','r_depth']
    names+=['terrain_corpse_anchor','corpse_owner','corpse_age','corpse_floor','it_x','it_y']
    symbols={n:int(re.search(r'sym\t[^\n]*name="'+n+r'",[^\n]*val=0x([0-9A-F]+)',debug)[1],16) for n in names}
    constants=(ROOT/'src/game/game.inc').read_text()
    for name in ('MAX_PROJ','MAX_ITEMS'):
        symbols[name]=int(re.search(name+r'\s*=\s*(\d+)',constants)[1])
    symbols['ITEM_DROPS']=int(re.search(r'ITEM_DROPS\s*=\s*(\d+)',(ROOT/'src/game/items.inc').read_text())[1])
    symbols['ITEM_DROP0']=symbols['MAX_ITEMS']-symbols['ITEM_DROPS']
    runtime=ROOT/'tools-local/mesen-terrain-actors';runtime.mkdir(exist_ok=True);original=ROOT/'tools-local/mesen'
    for p in original.iterdir():
        if p.suffix.lower() in ('.exe','.dll','.txt') and not(runtime/p.name).exists():shutil.copy2(p,runtime/p.name)
    settings=json.loads((original/'settings.json').read_text(encoding='utf-8-sig'));settings.setdefault('Nes',{}).update(Port1={'Type':'NesController'},Port2={'Type':'NesController'})
    (runtime/'settings.json').write_text(json.dumps(settings));(runtime/'Saves'/rom.with_suffix('.sav').name).unlink(missing_ok=True)
    frame=0;events=[]
    for delay,buttons,_ in game.FRONT+game.JOIN_SOLO+[(10,'A',None),(game.W,'',None)]*3+[(10,'T',None)]:
        frame+=delay
        if buttons:events.append(f'{frame}-{frame+2}:{buttons}');frame+=3
    for name in ('result.json','failure.txt'):(out/name).unlink(missing_ok=True)
    env=dict(os.environ,ACTORS_OUT=out.as_posix(),ACTORS_SCRIPT=';'.join(events),ACTORS_EYE=str(eye_height),ACTORS_SYMS=';'.join(f'{k}={v}' for k,v in symbols.items()))
    subprocess.run([str(runtime/'Mesen.exe'),'--testRunner',str(ROOT/'tools/test_terrain_actors.lua'),str(rom),'--timeout=60'],env=env,check=True,timeout=70)
    result=json.loads((out/'result.json').read_text());assert result['failures']==0 and result['anchor_cases']==len(anchors) and result['corpse_anchor_cases']==len(corpse_anchors) and result['scene_cases']==len(scenes) and result['zoom_row_cases']==len(zooms)
    result.update(rom_sha256=hashlib.sha256(rom.read_bytes()).hexdigest(),source_visible_scenes=sum(c[-2] for c in scenes),source_hidden_scenes=sum(not c[-2] for c in scenes),different_floor_scenes=sum(c[2]!=c[5] for c in scenes),camera_headings=sorted({c[-3] for c in scenes}),scope='real 6502 anchors and OAM, frozen camera origin/eye independent of the current actor; whole-actor source eye occlusion, not per-pixel clipping')
    (out/'result.json').write_text(json.dumps(result,indent=2)+'\n');print(json.dumps(result,indent=2))

if __name__=='__main__':main()
