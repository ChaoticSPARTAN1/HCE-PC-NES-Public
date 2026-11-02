"""Check streamed native terrain against source data inside a live full game."""
import sys
sys.dont_write_bytecode=True
from pathlib import Path
import argparse,bisect,collections,hashlib,json,os,re,shutil,subprocess,struct

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'tools'))
import run_game_test as game
from terrain_game import MAP_IDS


def load_structures(build,metadata):
    structures=[]
    for base in metadata:
        payload=(build/'structures'/(base['team']+'-spans-rle.bin')).read_bytes()
        width,height=base['size'];offset=0;columns=[]
        for _ in range(height):
            row=[]
            while len(row)<width:
                count,spans=payload[offset:offset+2];offset+=2
                intervals=[tuple(payload[offset+i*4:offset+i*4+4]) for i in range(spans)]
                offset+=spans*4;row.extend([intervals]*count)
            assert len(row)==width
            columns.append(row)
        assert offset==len(payload)
        structures.append((base,columns))
    return structures


def source_floor(camera,oldfloor,floors,structures,body_height,fields):
    floor=fields[((camera[1]//256)*128+camera[0]//256)*2] if structures else floors[(camera[1]//512)*64+camera[0]//512]
    for base,columns in structures:
        ox,oy=base['quarter_field_origin'];x,y=camera[0]//64-ox,camera[1]//64-oy
        if not (0<=x<base['size'][0] and 0<=y<base['size'][1]):continue
        spans=columns[y][x]
        if not spans:break
        candidates=[]
        for i,(_,hi,_,_) in enumerate(spans):
            ceiling=spans[i+1][0] if i+1<len(spans) else 255
            if hi<=min(254,oldfloor+2 if oldfloor!=255 else 254) and ceiling-hi>=body_height:candidates.append(hi)
        floor=(max(candidates) if oldfloor!=255 else min(candidates)) if candidates else 255
        break
    return (oldfloor if oldfloor!=255 else 0) if floor==255 else floor


def instruction_profile(out,dbg,ticks):
    """Use emulator-owned opcode counters; no inferred call/return stack."""
    counters={int(k):v for k,v in json.loads((out/'profile-instructions.json').read_text()).items()}
    records=[]
    for line in dbg.splitlines():
        if line.startswith(('seg\t','sym\t','span\t')):
            values={k:v.strip('"') for k,v in re.findall(r'(\w+)=("[^"\n]*"|[^,\n]+)',line)}
            records.append((line.split('\t')[0],values))
    segments={int(v['id']):v for kind,v in records if kind=='seg' and 'ooffs' in v}
    opcodes=set();code_bytes=set()
    for kind,v in records:
        if kind!='span' or 'type' in v or int(v['size'],0)>3:continue
        segment=segments.get(int(v['seg']))
        if not segment:continue
        physical=int(segment['ooffs'],0)-16+int(v['start'],0)
        copies=[physical]
        if physical//8192==35 and physical%8192<2048:copies += [physical+(bank-35)*8192 for bank in range(36,47)]
        for address in copies:
            opcodes.add(address);code_bytes.update(range(address,address+int(v['size'],0)))
    labels={}
    for kind,v in records:
        if kind!='sym' or v.get('type')!='lab' or 'seg' not in v or 'val' not in v or v['name'].startswith('@'):continue
        segment=segments.get(int(v['seg']))
        if not segment:continue
        address=int(v['val'],0);physical=int(segment['ooffs'],0)-16+address-int(segment['start'],0)
        if physical<0 or physical>=524288:continue
        labels[physical]=v['name']
        if physical//8192==35 and physical%8192<2048:
            for bank in range(36,47):labels[physical+(bank-35)*8192]=v['name']
    tick_offset=next(p for p,n in labels.items() if n=='game_tick')
    assert abs(counters.get(tick_offset,0)-ticks)<=1,('counter coverage mismatch',ticks,counters.get(tick_offset,0))
    unmapped=sum(count for address,count in counters.items() if address not in code_bytes)
    assert unmapped==0,('executed bytes outside known instruction spans',unmapped)
    index_base=0;starts=sorted(labels);regions=collections.Counter();banks=collections.Counter();hot=[]
    for index,count in counters.items():
        if index not in opcodes:continue
        physical=index-index_base;bank=physical//8192;banks[bank]+=count
        position=bisect.bisect_right(starts,physical)-1
        name=labels[starts[position]] if position>=0 and starts[position]//8192==bank else 'unlabelled'
        regions[name]+=count;hot.append(dict(bank=bank,address=hex((0x8000 if bank==62 else 0xE000 if bank==63 else 0xC000 if bank>=48 else 0xA000)+physical%8192),region=name,instructions=count))
    result=dict(method='Mesen execution-byte counters filtered to ca65 opcode spans; opcode fetch counts, not cycle timings or a retired-instruction trace',
        source='https://github.com/SourMesen/Mesen2/blob/master/Core/Debugger/LuaApi.cpp',
        counter_index_base=index_base,game_tick_count=counters[tick_offset],unmapped_executed_bytes=unmapped,total_instructions=sum(banks.values()),total_instruction_bytes=sum(counters.values()),
        by_bank=dict(sorted(banks.items())),by_region=dict(regions.most_common()),hottest_addresses=sorted(hot,key=lambda r:-r['instructions'])[:40])
    (out/'profile.json').write_text(json.dumps(result,indent=2)+'\n')
    return result


def reference(path,fields,floors,rays,projection,families,transfer,eye_offset,structures,body_height):
    data=path.read_bytes();xl,xh,yl,yh,angle,half,row0,view,quality,fraction,zoom,oldfloor=data[:12]
    group=int(path.stem.rsplit('-',1)[1]);height=half*2
    camera=(xl+xh*256)*2,(yl+yh*256)*2
    eye_h=(source_floor(camera,oldfloor,floors,structures,body_height,fields)+eye_offset)&255
    pixels=bytearray(160);depth=bytearray([255])*160;stride=(2,1,4)[quality]
    ray=rays[(angle//4)*224:(angle//4+1)*224]
    next_heading=((angle//4)+1)%64
    following=rays[next_heading*224:(next_heading+1)*224]
    weight=((angle&3)<<6)|(fraction>>2)
    def vector(table,column,component):return struct.unpack('<h',bytes([table[column+component*112],table[column+component*112+56]]))[0]
    fan=[]
    for component in range(2):
        values=[]
        for column in range(56):
            value=vector(ray,column,component);delta=vector(following,column,component)-value
            value+=(-1 if delta<0 else 1)*((abs(delta)*weight+128)//256)
            values.append(value)
        if zoom:
            centre=(values[27]+values[28])//2
            values=[centre+(value-centre)//(1<<zoom) for value in values]
        fan.append(values)
    for lane in range(0,4,stride):
        column=group*4+lane
        dx=fan[0][column];dy=fan[1][column]
        x,y=camera;limit=height
        for step in range(32):
            x=(x+dx)&65535;y=(y+dy)&65535
            gx=x//256;gy=y//256
            if gx>=128 or gy>=128:break
            h,c=fields[(gy*128+gx)*2:(gy*128+gx)*2+2]
            if h==255:continue
            delta=eye_h-h
            p=40 if delta>127 else 0 if delta < -128 else projection[step*256+delta+128]
            p=max(0,min(40,20+(p-20)*(1<<zoom)))
            top=max(0,p+half-20)
            if top<limit:
                for target in range(lane,lane+stride):
                    pixels[target*40+top:target*40+limit]=bytes([c])*(limit-top)
                    depth[target*40+top:target*40+limit]=bytes([min(254,8*(step+1))])*(limit-top)
                limit=top
                if limit==0:break
    ground=bytes(pixels)
    def signed(value):return ((value+32768)&65535)-32768
    def project(surface,distance):
        delta=eye_h-surface
        if delta>127:p=40
        elif delta < -128:p=0
        elif distance<32:p=max(0,min(40,20+delta*20//distance))
        else:p=projection[(distance//8-1)*256+delta+128]
        p=max(0,min(40,20+(p-20)*(1<<zoom)))
        return max(0,min(height,p+half-20))
    for lane in range(0,4,stride):
        column=group*4+lane;dx,dy=fan[0][column],fan[1][column]
        for base,columns in structures:
            width,size_y=base['size'];origin=base['quarter_field_origin']
            x,y=signed(camera[0]-origin[0]*64),signed(camera[1]-origin[1]*64)
            for coarse in range(32):
                x,y=signed(x+dx),signed(y+dy)
                if not (0<=(x+512)//64<width+16 and 0<=(y+512)//64<size_y+16):continue
                mx,my=signed(x-dx),signed(y-dy)
                for micro in range(8):
                    mx,my=signed(mx+dx//8),signed(my+dy//8)
                    cx,cy=mx//64,my//64
                    if not (0<=cx<width and 0<=cy<size_y):continue
                    distance=min(254,coarse*8+micro+1)
                    for lo,hi,under,above in columns[cy][cx]:
                        top,bottom=project(hi,distance),project(lo,distance)
                        colour=under if eye_h<=lo else above
                        for target in range(top,bottom):
                            index=lane*40+target
                            if distance<=depth[index]:pixels[index]=colour;depth[index]=distance
        for target in range(lane+1,lane+stride):
            pixels[target*40:target*40+height]=pixels[lane*40:lane*40+height]
            depth[target*40:target*40+height]=depth[lane*40:lane*40+height]
    for lane in range(4):
        actual=data[12+lane*40:12+lane*40+height]
        expected=pixels[lane*40:lane*40+height]
        if actual!=expected:raise AssertionError(f'{path.name} column {lane}: native terrain pixels disagree with source reference: {list(actual)} != {list(expected)}')
        actual_depth=data[172+lane*40:172+lane*40+height]
        expected_depth=depth[lane*40:lane*40+height]
        assert actual_depth==expected_depth,(path.name,lane,'native source depth differs')
    stage=data[332:];checked=0
    for y in range(0,height,4):
        histogram=[0]*4
        for col in range(4):
            for dy in range(4):histogram[families[pixels[col*40+y+dy]]]+=1
        palette=max(range(4),key=lambda p:histogram[p])
        quadrant=(2 if half==20 else (1 if view==0 else 8))+y//4
        shift=(quadrant%2)*4+((group+1)%2)*2
        index=(quadrant//2)*8+(group+1)//2
        assert (stage[index]>>shift)&3==palette,(path.name,'palette',y)
        for col in range(2):
            for row in range(2):
                code=0
                for dy in range(2):
                    for dx in range(2):
                        c=pixels[(col*2+dx)*40+y+row*2+dy]
                        code|=transfer[palette*16+c]<<(dy*4+dx*2)
                physical_row=y//2+row
                staged_row=physical_row if physical_row<half//2 else half+half//2-1-physical_row
                index=(group*2+2+col)*32+row0+staged_row
                assert stage[index]==code,(path.name,'tile',y,col,row,stage[index],code)
                checked+=4
    return checked,sum(value in (8,9) for value in pixels),height*4,sum(a!=b for a,b in zip(ground,pixels))


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--split',action='store_true');parser.add_argument('--profile',action='store_true');parser.add_argument('--rom',type=Path);parser.add_argument('--structure-fixtures',action='store_true');parser.add_argument('--collision-fixtures',action='store_true');parser.add_argument('--map',choices=MAP_IDS,default='bloodgulch');parser.add_argument('--scoped-structures',action='store_true');args=parser.parse_args()
    assert not args.scoped_structures or args.structure_fixtures,'--scoped-structures requires --structure-fixtures'
    build=ROOT/('build/terrain-game' if args.map=='bloodgulch' else 'build/terrain-game-'+args.map)
    if args.rom: build=args.rom.resolve().parent
    source=ROOT/('build/terrain-walk' if args.map=='bloodgulch' else 'build/terrain-walk-'+args.map)
    source_receipt=json.loads((source/'build.json').read_text())
    rom=args.rom.resolve() if args.rom else build/('haloce_terrain.nes' if args.map=='bloodgulch' else 'haloce_terrain_'+args.map+'.nes');dbg=(build/'haloce.dbg').read_text()
    manifest=json.loads(rom.with_suffix('.build.json').read_text())
    assert not manifest['quick'] and manifest['rom_sha256']==hashlib.sha256(rom.read_bytes()).hexdigest() and manifest['debug_sha256']==hashlib.sha256((build/'haloce.dbg').read_bytes()).hexdigest(), 'Matching full ROM/debug required'
    names=['start_match','map_id','init_humans','init_bots','game_tick','terrain_game_view','terrain_game_group_done','terrain_game_done',
           'cam_x','cam_y','cam_ang','cam_frac','cam_zoom','terrain_camera_floor','a_floor','v_half','v_row0','v_view','v_stage_hi','terrain_quality','terrain_depth','ray_f','cl','a_xl','a_xh','a_yl','a_yh','a_ang','a_tmr','a_tarm','a_flags','a_zoom','a_mag0','a_w0','a_hp','a_sh','nmi','irq_blank']
    symbols={n:int(re.search(r'sym\tid=\d+,name="'+n+r'",[^\n]*?val=0x([0-9A-F]+)',dbg)[1],16) for n in names}
    runtime=ROOT/'tools-local/mesen-terrain-game';runtime.mkdir(exist_ok=True)
    original=ROOT/'tools-local/mesen'
    for p in original.iterdir():
        if p.suffix.lower() in ('.exe','.dll','.txt') and not(runtime/p.name).exists():shutil.copy2(p,runtime/p.name)
    settings=json.loads((original/'settings.json').read_text(encoding='utf-8-sig'))
    settings.setdefault('Nes',{}).update(Port1={'Type':'NesController'},Port2={'Type':'NesController'},EnablePpuOamRowCorruption=True,EnableOamDecay=True,EnablePpuSpriteEvalBug=True)
    (runtime/'settings.json').write_text(json.dumps(settings));(runtime/'Saves'/rom.with_suffix('.sav').name).unlink(missing_ok=True)
    out=build/(('scoped-structures-' if args.scoped_structures else 'profile-structures-' if args.profile and args.structure_fixtures else 'collision-' if args.collision_fixtures else 'structures-' if args.structure_fixtures else 'profile-' if args.profile else 'test-')+('split' if args.split else 'solo'));out.mkdir(exist_ok=True)
    for p in list(out.glob('group-*.bin'))+[out/n for n in ('result.json','failures.log','views.log','collision.csv')]:p.unlink(missing_ok=True)
    steps=game.FRONT+(game.JOIN_SPLIT if args.split else game.JOIN_SOLO)+[(10,'A',None),(game.W,'',None),(10,'A',None),(game.W,'',None),(10,'A',None),(game.W,'',None),(10,'T',None)]
    frame=0;events=[]
    for delay,buttons,_ in steps:
        frame+=delay
        if buttons:events.append(f'{frame}-{frame+2}:{buttons}');frame+=3
    water_fixture=''
    if source_receipt['water_samples']:
        values=(source/'fixtures.bin').read_bytes()[-6:]
        water_fixture=','.join(map(str,[(values[0]+values[1]*256)//2,(values[2]+values[3]*256)//2,values[5]*4]))
    structure_fixtures=[]
    if args.structure_fixtures:
        assert args.map=='bloodgulch','source base fixtures currently cover Blood Gulch'
        packed=json.loads((build/'terrain-game-source.json').read_text());floors=(source/'floors.bin').read_bytes()
        for base,columns in load_structures(build,packed['structures']):
            ox,oy=base['quarter_field_origin'];candidates=[]
            for y,row in enumerate(columns):
                for x,spans in enumerate(row):
                    floor=floors[((oy+y)//8)*64+(ox+x)//8]
                    if len(spans)>=2 and spans[0][1]<=floor+packed['eye_height']<spans[1][0]:
                        candidates.append((abs(x-20)+abs(y-20),x,y))
            _,x,y=min(candidates)
            for angle in (0,64,128,192):
                structure_fixtures.append([(ox+x)*32+16,(oy+y)*32+16,angle,len(structure_fixtures)%3])
            # Look out along the source entrance corridor, then approach it.
            # These fixtures leave actor positions and collision untouched.
            for cx,cy,angle in ((20,10,192),(20,-8,64)):
                assert floors[((oy+cy)//8)*64+(ox+cx)//8]!=255
                structure_fixtures.append([(ox+cx)*32+16,(oy+cy)*32+16,angle,0])
        if args.scoped_structures:
            structure_fixtures=[[*fixture,(0,1,3)[fixture[3]]] for fixture in structure_fixtures]
        (out/'fixtures.json').write_text(json.dumps(structure_fixtures,indent=2)+'\n')
    collision_fixtures=[]
    if args.collision_fixtures:
        assert args.map=='bloodgulch' and not args.structure_fixtures
        packed=json.loads((build/'terrain-game-source.json').read_text());floors=(source/'floors.bin').read_bytes()
        fields=b''.join((source/f'field-{i}.bin').read_bytes() for i in range(4));structures=load_structures(build,packed['structures'])
        for base in packed['structures']:
            ox,oy=base['quarter_field_origin']
            for x,y,goal,open_path in ((20,-8,10,1),(30,-8,10,0),(20,29,35,1)):
                cx,cy=(ox+x)*32+16,(oy+y)*32+16
                floor=source_floor((cx*2,cy*2),255,floors,structures,packed['collision_height'],fields)
                collision_fixtures.append([cx,cy,64,floor,oy+goal,open_path])
        for teleport in packed['teleports']:
            entry,exit=teleport['entry'],teleport['exit']
            approach=None
            for dx,dy,angle in ((0,-64,64),(0,64,192),(-64,0,0),(64,0,128)):
                valid=True
                for step in (0,11,22):
                    x=entry['x']+dx-(step*(1 if dx>0 else -1) if dx else 0)
                    y=entry['y']+dy-(step*(1 if dy>0 else -1) if dy else 0)
                    floor=source_floor((x*2,y*2),entry['height'],floors,structures,packed['collision_height'],fields)
                    if abs(floor-entry['height'])>2:valid=False
                    r=packed['collision_radius']
                    for px,py in ((x,y),(x-r,y-r),(x+r,y-r),(x-r,y+r),(x+r,y+r)):
                        for base,columns in structures:
                            ox,oy=base['quarter_field_origin'];cx,cy=px//32-ox,py//32-oy
                            if 0<=cx<base['size'][0] and 0<=cy<base['size'][1]:
                                if any(hi>entry['height'] and lo<entry['height']+packed['collision_height'] for lo,hi,_,_ in columns[cy][cx]):valid=False
                if valid:approach=[entry['x']+dx,entry['y']+dy,angle];break
            assert approach is not None,('no legal roof approach to source teleporter',entry)
            collision_fixtures.append([*approach,entry['height'],0,2,exit['x'],exit['y'],exit['height'],exit['angle']])
        (out/'fixtures.json').write_text(json.dumps(collision_fixtures,indent=2)+'\n')
    env=dict(os.environ,TERRAIN_GAME_OUT=out.as_posix(),TERRAIN_GAME_MAP=str(MAP_IDS[args.map]),TERRAIN_GAME_COLLISIONS=';'.join(','.join(map(str,f)) for f in collision_fixtures),TERRAIN_GAME_STRUCTURES=';'.join(','.join(map(str,f)) for f in structure_fixtures),TERRAIN_GAME_WATER_FIXTURE=water_fixture,TERRAIN_GAME_PROFILE=str(int(args.profile)),TERRAIN_GAME_SPLIT=str(int(args.split)),TERRAIN_GAME_SCRIPT=';'.join(events),TERRAIN_GAME_SYMS=';'.join(f'{k}={v}' for k,v in symbols.items()))
    execution=subprocess.run([str(runtime/'Mesen.exe'),'--testRunner',str(ROOT/'tools/test_terrain_game.lua'),str(rom),'--timeout=60'],env=env,check=False,timeout=70)
    fields=b''.join((source/f'field-{i}.bin').read_bytes() for i in range(4));floors=(source/'floors.bin').read_bytes()
    rays=b''.join((source/f'rays-{i}.bin').read_bytes()[:7168] for i in range(2));projection=(source/'projection.bin').read_bytes()
    packed=json.loads((build/'terrain-game-source.json').read_text());families=source_receipt['families']
    structures=load_structures(build,packed['structures'])
    comparisons=[reference(p,fields,floors,rays,projection,families,packed['transfer'],packed['eye_height'],structures,packed['collision_height']) for p in sorted(out.glob('group-*.bin'))]
    pixels=sum(c[0] for c in comparisons);water=sum(c[1] for c in comparisons) if water_fixture else 0
    if water_fixture:assert water>0,'source water camera fixture did not show any water'
    collision_checks=holes=0;collision_progress=[];teleport_checks=0
    if collision_fixtures:
        rows=[list(map(int,line.split(','))) for line in (out/'collision.csv').read_text().splitlines()]
        for index,fixture in enumerate(collision_fixtures,1):
            poses=[row for row in rows if row[0]==index];assert len(poses)>=150,(index,'short movement case')
            progress=max(row[3]//32 for row in poses)
            jumps=[pose for previous,pose in zip(poses,poses[1:]) if abs(pose[2]-previous[2])>16 or abs(pose[3]-previous[3])>16]
            if fixture[5]==2:
                assert len(jumps)==1,(index,'teleporter must trigger once',jumps)
                jump=jumps[0]
                assert jump[2:4]==fixture[6:8] and abs(jump[4]-fixture[8])<=2 and jump[5]==fixture[9],(index,'wrong source teleporter exit',jump,fixture)
                teleport_checks+=1
            else:
                assert not jumps,(index,'unexpected position jump',jumps)
                assert (progress>=fixture[4] if fixture[5] else progress<fixture[4]),(index,'doorway/wall movement',progress,fixture)
            collision_progress.append(progress)
        radius=packed['collision_radius'];body=packed['collision_height']
        for case,tick,x,y,foot,angle in rows:
            if tick==0:continue
            assert foot!=255,(case,tick,'actor lost its source floor')
            holes+=floors[(y//256)*64+x//256]==255
            for px,py in ((x,y),(x-radius,y-radius),(x+radius,y-radius),(x-radius,y+radius),(x+radius,y+radius)):
                for base,columns in structures:
                    ox,oy=base['quarter_field_origin'];cx,cy=px//32-ox,py//32-oy
                    if not (0<=cx<base['size'][0] and 0<=cy<base['size'][1]):continue
                    for lo,hi,_,_ in columns[cy][cx]:
                        assert hi<=foot or lo>=foot+body,(case,tick,px,py,foot,'body intersects source solid',lo,hi)
                        collision_checks+=1
        assert holes>0,'controller cases never traversed a source room hidden by the coarse floor grid'
    result=json.loads((out/'result.json').read_text());result.update(scope_camera_fixtures=not(args.structure_fixtures or args.collision_fixtures),source_base_camera_fixtures=len(structure_fixtures),collision_fixtures=len(collision_fixtures),collision_solid_checks=collision_checks,coarse_floor_hole_ticks=holes,source_teleporter_checks=teleport_checks,collision_progress=collision_progress,reference_pixels=pixels,reference_depth_samples=sum(c[2] for c in comparisons),source_structure_samples=sum(c[3] for c in comparisons),visible_water_samples=water,rom_sha256=hashlib.sha256(rom.read_bytes()).hexdigest())
    if args.map=='bloodgulch' and not(args.structure_fixtures or args.collision_fixtures):
        # Inspect displayed world pixels above weapon/reticle/HUD areas. This
        # catches the first-buffer starvation that produced HUD over black.
        import site
        sys.path.append(site.getusersitepackages())
        from PIL import Image
        regions=[(16,20,224,66),(16,132,224,178)] if args.split else [(16,34,224,110)]
        displayed=[]
        for capture in ('screen-300.png','screen-650.png'):
            with Image.open(out/capture) as image:
                rgb=image.convert('RGB')
                for region in regions:
                    samples=[rgb.getpixel((x,y)) for y in range(region[1],region[3]) for x in range(region[0],region[2])]
                    fraction=sum(max(pixel)>24 for pixel in samples)/len(samples)
                    assert fraction>.02,(capture,region,'displayed terrain stayed black',fraction)
                    displayed.append(fraction)
        result['displayed_world_lit_fractions']=displayed
    if args.profile:instruction_profile(out,dbg,result['ticks'])
    (out/'result.json').write_text(json.dumps(result,indent=2)+'\n');print(json.dumps(result,indent=2))
    assert execution.returncode==0 and result['failures']==0, 'native game failed runtime qualification; see result.json and failures.log'


if __name__=='__main__':main()
