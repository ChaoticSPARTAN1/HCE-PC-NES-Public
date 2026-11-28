"""Measure native directional-view colour drawing and verify entire stage buffers.

The host supplies scaling maps here; game projection/selection/occlusion are not
established by this primitive gate. Uses real independently baked base texels.
"""
import hashlib
import itertools
import json
import math
import os
from pathlib import Path
import random
import re
import shutil
import struct
import subprocess
import sys
sys.dont_write_bytecode=True
ROOT=Path(__file__).resolve().parents[1]
FITTED='--fit-base-lod' in sys.argv
BUILD=ROOT/('build/bases-lod-fit-test' if FITTED else 'build/bases-lod-test')


def world_pose(camera,bases):
    base,cx,cy,yaw,fraction,focal=camera
    if base not in (0,1) or not 0<=cx<16384 or not 0<=cy<16384:
        return None
    bx,by=bases[base]['grid_q8']
    dx,dy=bx-cx,by-cy
    squared=dx*dx+dy*dy
    if squared<698*698:
        return None
    tier=int(squared>=1164*1164)+int(squared>=2095*2095)
    ax,ay=-dx,dy
    while max(abs(ax),abs(ay))>=256:
        ax//=2;ay//=2
    x,y=abs(ax),abs(ay)
    if x>=y:
        angle=round(math.atan((y*64//x)/64)*256/(2*math.pi))
    else:
        angle=64-round(math.atan((x*64//y)/64)*256/(2*math.pi))
    if ax<0:
        angle=128-angle
    if ay<0:
        angle=-angle
    direction=(((angle&255)+4)&255)//8
    true_angle=math.atan2(dy,-dx)
    error=abs((direction*2*math.pi/32-true_angle+math.pi)%(2*math.pi)-math.pi)
    if math.degrees(error)>8:
        raise ValueError('source directional selection exceeds angular error bound')
    phase=(yaw*4+(fraction>>6))&1023
    cosine=round(math.cos(phase*2*math.pi/1024)*16384)
    sine=round(math.sin(phase*2*math.pi/1024)*16384)
    depth=(dx*cosine+dy*sine)//16384
    lateral=(dy*cosine-dx*sine)//16384
    return depth,lateral,bx,by,direction,tier,base*96+tier*32+direction,math.degrees(error)


def projection_maps(depth,lateral,focal,half,plane=(1862,0)):
    maps=bytearray([255]*96)
    if depth<128 or focal>5120 or half not in (12,20):
        return maps,True
    span,vertical=plane
    width=span*focal//depth
    if width>65535:
        return maps,True
    if not width:
        return maps,False
    centre=448+(1 if lateral>=0 else -1)*(abs(lateral)*focal//depth)
    left=centre-width//2
    for x in range(56):
        sample=(16*x+8-left)*48//width
        if 0<=sample<48:
            maps[x]=sample
    height=width//2
    if height:
        vertical_pixels=(1 if vertical>=0 else -1)*(abs(vertical)*focal//depth)
        top=half*16-vertical_pixels-height//2
        for y in range(half*2):
            sample=(16*y+8-top)*24//height
            if 0<=sample<24:
                maps[56+y]=sample
    return maps,False


def fixtures():
    source=ROOT/('build/base-lod-fit' if FITTED else 'build/base-lod')
    manifest=json.loads((source/'base-views.json').read_text())
    data=(source/'base-views.bin').read_bytes()
    if hashlib.sha256(data).hexdigest()!=manifest['payload_sha256']:
        raise ValueError('directional view source/manifest mismatch')
    rows=[]
    load_records=0
    world_cases=0
    max_world_error=0.
    packed=json.loads((BUILD/'base_geometry.json').read_text())
    rng=random.Random(48336)
    def add(frame,half,row0,stage,width,left,invalid=None,projection=None,load_index=None,world=None,mask=False):
        nonlocal load_records,world_cases,max_world_error
        cache=(stage^4)*256
        work=bytearray([165]*256)
        work[0:3]=bytes([stage,half,row0])
        struct.pack_into('<H',work,16,cache)
        mask_offset=84 if half==12 and row0==12 else 0
        if mask:
            struct.pack_into('<H',work,60,cache+336+mask_offset)
            work[63]=1
        expected_mask=bytearray([0 if mask else 165]*168)
        pose=None
        pose_reject=False
        pose_expected=bytes([165]*11)+bytes([1])
        if world is not None:
            world_cases+=1
            base,cx,cy,yaw,fraction,focal=world
            work[3],work[10],work[11]=yaw,base,fraction
            struct.pack_into('<2H',work,12,cx,cy)
            struct.pack_into('<H',work,8,focal)
            pose=world_pose(world,packed['bases'])
            pose_reject=pose is None
            load_index=0 if pose_reject else pose[6]
            if pose is not None:
                projection=(pose[0],pose[1],focal)
                frame=data[pose[6]*336:(pose[6]+1)*336]
                pose_expected=struct.pack('<hh2H4B',*pose[:7],0)
                max_world_error=max(max_world_error,pose[7])
                load_records+=2
        if load_index is not None and world is None:
            work[58]=load_index
        height=max(1,width//2)
        top=half-height//2
        work[64:120]=bytes(int((x-left)*48//width) if width and 0<=(x-left)*48//width<48 else 255 for x in range(56))
        work[120:160]=bytes(int((y-top)*24//height) if width and 0<=(y-top)*24//height<24 else 255 for y in range(40))
        if invalid is not None:
            index,value=invalid
            work[index]=value
        maps=work[64:160]
        project_reject=False
        if projection is not None:
            if world is None:
                struct.pack_into('<hhH',work,4,*projection)
            plane_index=pose[6] if pose is not None else work[58]
            if FITTED and plane_index>=192:
                maps,project_reject=bytearray([255]*96),True
            else:
                plane=packed['projection_planes'][plane_index] if FITTED else dict(span_q8=1862,vertical_q8=0)
                maps,project_reject=projection_maps(*projection,work[1],
                    plane=(plane['span_q8'],plane['vertical_q8']))
            work[64:160]=bytes([165]*96)
        elif world is not None:
            work[64:160]=bytes([165]*96)
        reject=int(work[0] not in (0x60,0x64) or work[1] not in (12,20) or
            work[2] not in ((0,) if work[1]==20 else (0,12)) or
            struct.unpack_from('<H',work,16)[0]!=cache or project_reject or pose_reject or
            (work[63]==1 and struct.unpack_from('<H',work,60)[0]!=cache+336+mask_offset))
        load_reject=load_index is not None and (load_index>=192 or work[0]!=stage or
            struct.unpack_from('<H',work,16)[0]!=cache or pose_reject)
        if load_reject:
            reject=1
            maps=work[64:160]
        elif load_index is not None:
            load_records+=1
        if (FITTED and projection is not None and not load_reject and not pose_reject
                and projection[0]>=128 and projection[2]<=5120 and work[1] in (12,20)
                and (pose[6] if pose is not None else work[58])<192):
            load_records+=1
        before=bytes(rng.randrange(256) for _ in range(1024))
        expected=bytearray(before)
        if not reject:
            for y in range(half*2):
                sy=maps[56+y]
                if sy>=24:
                    continue
                for x in range(56):
                    sx=maps[x]
                    if sx>=48:
                        continue
                    code=(frame[sy*12+sx//4]>>((sx%4)*2))&3
                    if code==1:
                        continue
                    tile_row=y//2 if y<half else half+half//2-1-y//2
                    address=(x//2+2)*32+row0+tile_row
                    shift=(x%2)*2+(y%2)*4
                    expected[address]=(expected[address]&~(3<<shift))|(code<<shift)
                    if mask:
                        expected_mask[mask_offset+(y//4)*14+x//4]=1
        if not reject and mask:
            for row in range(10 if half==20 else 12):
                qy=row+2 if half==20 or row>=6 else row+1
                for column in range(14):
                    if expected_mask[row*14+column]:
                        qx=column+1
                        address=(qy//2)*8+qx//2
                        expected[address]|=2<<((qy%2)*4+(qx%2)*2)
        expected_cache=bytes([165]*336) if load_reject else frame
        mode=int(projection is not None or world is not None)|(2 if load_index is not None else 0)|(4 if world is not None else 0)|(8 if mask else 0)
        rows.append(struct.pack('<HHBB',cache,stage*256,reject,mode)+
                    expected_cache+work+before+expected+maps+pose_expected+expected_mask)
    for i,entry in enumerate(manifest['views']):
        frame=data[entry['offset']:entry['offset']+336]
        if len(frame)!=336:
            raise ValueError('directional frame length differs')
        for half,row0,stage in ((20,0,0x64),(12,0,0x60),(12,12,0x64)):
            width=(8,16,32,48,64,96,112,0)[i%8]
            left=(56-width)//2+(-20,0,20)[i%3]
            add(frame,half,row0,stage,width,left,mask=True)
    frame=data[:336]
    for change in ((0,0),(0,0x61),(1,0),(1,13),(2,1),(2,12),(16,1),(17,0x64)):
        add(frame,20,0,0x64,48,4,change)
    # Invalid lookup entries must skip pixels, preserving their exact neighbours.
    for change in ((64,48),(70,254),(120,24),(130,254)):
        add(frame,20,0,0x64,48,4,change)
    for packed_code in (0,85,170,255):
        synthetic=bytes([packed_code]*288+[128]*48)
        for half,row0,stage in ((20,0,0x64),(12,0,0x60),(12,12,0x64)):
            add(synthetic,half,row0,stage,48,4,mask=True)
    projections=list(itertools.product((128,129,145,146,255,256,511,1024,2048,8192,16384,32767),
        (-32768,-4096,-1024,-1,0,1,1024,4096,32767),(640,1280,5120)))
    projections += [(rng.randrange(128,32768),rng.randrange(-32768,32768),rng.choice((0,640,1280,5120))) for _ in range(128)]
    projections += list(itertools.product((-32768,-1,0,127,128),(-32768,0,32767),(0,5121,65535)))
    for i,projection in enumerate(projections):
        entry=manifest['views'][i%len(manifest['views'])]
        frame=data[entry['offset']:entry['offset']+336]
        half,row0,stage=((20,0,0x64),(12,0,0x60),(12,12,0x64))[i%3]
        add(frame,half,row0,stage,48,4,projection=projection)
    for change in ((1,13),(2,1),(16,1)):
        add(frame,20,0,0x64,48,4,change,projection=(1024,0,640))
    for i,entry in enumerate(manifest['views']):
        frame=data[entry['offset']:entry['offset']+336]
        half,row0,stage=((20,0,0x64),(12,0,0x60),(12,12,0x64))[i%3]
        add(frame,half,row0,stage,48,4,load_index=i)
        add(frame,half,row0,stage,48,4,load_index=i,
            projection=(round(entry['distance']/2.2*256),0,1280 if i%2 else 640))
    for index in (192,255):
        add(frame,20,0,0x64,48,4,load_index=index)
    for change in ((0,0x61),(16,1),(17,0x64)):
        add(data[:336],20,0,0x64,48,4,change,load_index=0)
    origin=packed['grid_frame']['origin'];cell=packed['grid_frame']['cell']
    for i,entry in enumerate(manifest['views']):
        cx=round((entry['camera'][0]-origin[0])/cell*256)
        cy=round((origin[1]-entry['camera'][1])/cell*256)
        camera=(0 if entry['team']=='blue' else 1,cx,cy,(128-entry['direction']*8)&255,
                (0,63,64,127,128,191,192,255)[i%8],(640,1280,5120)[i%3])
        if world_pose(camera,packed['bases'])[6]!=i:
            raise ValueError('source camera selects a different captured direction/tier')
        half,row0,stage=((20,0,0x64),(12,0,0x60),(12,12,0x64))[i%3]
        add(data[:336],half,row0,stage,48,4,world=camera,mask=True)
    for _ in range(128):
        camera=(rng.randrange(2),rng.randrange(16384),rng.randrange(16384),rng.randrange(256),
                rng.randrange(256),rng.choice((640,1280,5120)))
        add(data[:336],20,0,0x64,48,4,world=camera)
    bx,by=packed['bases'][0]['grid_q8']
    for dx in (0,697,698,699,930,931,932,1163,1164,1165,2094,2095,2096):
        add(data[:336],20,0,0x64,48,4,world=(0,bx+dx,by,128,192,640))
    for camera in ((2,bx,by,0,0,640),(255,bx,by,0,0,640),
                   (0,16384,by,0,0,640),(0,bx,65535,0,0,640)):
        add(data[:336],20,0,0x64,48,4,world=camera)
    for change in ((60,0),(61,0x64)):
        add(data[:336],20,0,0x64,48,4,change,mask=True)
    (BUILD/'lod-cases.bin').write_bytes(b''.join(rows))
    (BUILD/'base_lod_fixtures.inc').write_text(f'BASE_LOD_COUNT = {len(rows)}\n')
    return len(rows),manifest['payload_sha256'],load_records,world_cases,max_world_error


def main():
    BUILD.mkdir(parents=True,exist_ok=True)
    subprocess.run([sys.executable,'-I',str(ROOT/'tools/assets/pack_base_lod.py'),'--output',str(BUILD),
        *(['--fit-projection'] if FITTED else [])],check=True)
    count,source_sha,load_records,world_cases,max_world_error=fixtures()
    subprocess.run([sys.executable,'-I',str(ROOT/'tools/build.py'),'--lod-test',
        *(['--fit-base-lod'] if FITTED else [])],check=True)
    runtime=ROOT/'tools-local/mesen-base-lod'
    runtime.mkdir(parents=True,exist_ok=True)
    original=ROOT/'tools-local/mesen'
    for path in original.iterdir():
        if path.suffix.lower() in ('.exe','.dll','.txt') and not (runtime/path.name).exists():
            shutil.copy2(path,runtime/path.name)
    (runtime/'settings.json').write_text(json.dumps(json.loads((original/'settings.json').read_text(encoding='utf-8-sig'))))
    debug=(BUILD/'haloce.dbg').read_text()
    symbols={}
    for name in ('base_lod_case','base_lod_value','base_test_done','base_fixed_restored','v_stage_hi','mode'):
        match=re.search(r'sym\tid=\d+,name="'+name+r'",[^\n]*?val=0x([0-9A-F]+)',debug)
        if not match:
            raise ValueError('missing LOD test symbol '+name)
        symbols[name]=int(match[1],16)
    rom=BUILD/'haloce_bases.nes'
    env=dict(os.environ,LOD_OUT=BUILD.as_posix(),LOD_ROM=rom.as_posix(),LOD_SYMS=';'.join(f'{k}={v}' for k,v in symbols.items()))
    result_path=BUILD/'lod-test.json'
    result_path.unlink(missing_ok=True)
    subprocess.run([str(runtime/'Mesen.exe'),'--testRunner',str(ROOT/'tools/test_base_lod.lua'),
        str(rom),'--timeout=60'],env=env,check=True,timeout=80)
    result=json.loads(result_path.read_text())
    result.update(rom_sha256=hashlib.sha256(rom.read_bytes()).hexdigest(),source_payload_sha256=source_sha,
        world_cases=world_cases,world_frame_angle_error_max_degrees=max_world_error)
    result_path.write_text(json.dumps(result,indent=2)+'\n')
    print(json.dumps(result))
    if result['cases']!=count or result['failures'] or not result['nmis'] or result['restored_records']!=load_records:
        raise ValueError('native directional colour drawing failed')


if __name__=='__main__':
    main()
