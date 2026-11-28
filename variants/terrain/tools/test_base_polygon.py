"""Check native near-polygon clipping/projection against independent arithmetic.

Includes source-base triangles and entrance/inside/zoomed cameras. This does not
claim full screen clipping, source shading, drawing or game integration.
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
BUILD=ROOT/'build/bases-polygon-test'


def reference(points,project,focal,half):
    if (project and focal>5120) or (project==2 and half not in (12,20)):
        return [],True
    polygon=[]
    for before,after in zip(points[-1:]+points[:-1],points):
        a,b=before[0]>=128,after[0]>=128
        if a!=b:
            outside,inside=(before,after) if not a else (after,before)
            numerator=128-outside[0]
            denominator=inside[0]-outside[0]
            clipped=[128]
            for axis in (1,2):
                delta=inside[axis]-outside[axis]
                clipped.append(outside[axis]+(1 if delta>=0 else -1)*(abs(delta)*numerator//denominator))
            polygon.append(clipped)
        if b:
            polygon.append(list(after))
    if project:
        polygon=[[(1 if coordinate>=0 else -1)*(abs(coordinate)*focal//point[0])
                  for coordinate in point[1:]] for point in polygon]
    if project==2:
        for axis,bound,upper in ((0,-448,False),(0,448,True),(1,-half*16,False),(1,half*16,True)):
            clipped=[]
            for before,after in zip(polygon[-1:]+polygon[:-1],polygon):
                a=before[axis]<=bound if upper else before[axis]>=bound
                b=after[axis]<=bound if upper else after[axis]>=bound
                if a!=b:
                    outside,inside=(before,after) if not a else (after,before)
                    other=axis^1
                    numerator=abs(bound-outside[axis])
                    denominator=abs(inside[axis]-outside[axis])
                    delta=inside[other]-outside[other]
                    value=outside[other]+(1 if delta>=0 else -1)*(abs(delta)*numerator//denominator)
                    point=list(outside)
                    point[axis]=bound;point[other]=value
                    clipped.append(point)
                if b:
                    clipped.append(list(after))
            polygon=clipped
    return polygon,False


def fixtures():
    rows=[]
    def add(points,project,focal,half=20):
        expected,reject=reference(points,project,focal,half)
        encoded=b''.join((int(value)&0xFFFFFF).to_bytes(3,'little') for point in expected for value in point) if project else b''.join(struct.pack('<3h',*point) for point in expected)
        rows.append(struct.pack('<BBHB9h',int(project),int(reject),focal,half,*sum((list(p) for p in points),[]))
                    +bytes([len(expected)])+encoded.ljust(48,b'\xA5'))
    for depths in itertools.product((-32768,0,127,128,129,32767),repeat=3):
        points=list(zip(depths,(-32768,32767,-1),(32767,-32768,0)))
        for project in (0,1,2):
            add(points,project,5120,12 if sum(depths)%2 else 20)
    rng=random.Random(128147)
    for _ in range(700):
        points=[tuple(rng.randrange(-32768,32768) for _ in range(3)) for _ in range(3)]
        for project in (0,1,2):
            add(points,project,rng.choice((0,640,1280,5120,5121,65535)),rng.choice((12,20)))
    for half in (0,1,11,13,19,21,255):
        add([(1024,0,0),(1024,1024,0),(1024,0,1024)],2,640,half)
    source=ROOT/'build/bases'
    manifest=json.loads((source/'base_geometry.json').read_text())
    data=(source/'base_geometry.bin').read_bytes()
    if hashlib.sha256(data).hexdigest()!=manifest['sha256']:
        raise ValueError('source geometry payload mismatch')
    source_cases=0
    for base in manifest['bases']:
        streams=base['streams']
        vertices=[struct.unpack_from('<3h',data,streams['vertices']['offset']+i*8) for i in range(streams['vertices']['count'])]
        faces=[struct.unpack_from('<3H',data,streams['triangles']['offset']+i*8) for i in range(streams['triangles']['count'])]
        for distance in (0,4,12):
            for angle in (0,math.pi/2,math.pi,math.pi*1.5):
                facing=angle if distance==0 else angle+math.pi
                cx,cy=round(distance*math.cos(angle)*1024),round(distance*math.sin(angle)*1024)
                cosine,sine=round(math.cos(facing)*16384),round(math.sin(facing)*16384)
                cz=round((-.275985+.9-base['centre'][2])*1024)
                for face in faces[::7]:
                    points=[]
                    for index in face:
                        x,y,z=vertices[index]
                        dx,dy=x-cx,y-cy
                        points.append(((dx*cosine+dy*sine)//16384,
                            (dy*cosine-dx*sine)//16384,z-cz))
                    if any(not -32768<=value<=32767 for point in points for value in point):
                        continue
                    add(points,2,rng.choice((640,1280,5120)),rng.choice((12,20)))
                    source_cases+=1
    (BUILD/'polygon-cases.bin').write_bytes(b''.join(rows))
    (BUILD/'base_polygon_fixtures.inc').write_text(f'BASE_POLYGON_COUNT = {len(rows)}\nBASE_SCENE_COUNT = 0\n')
    return len(rows),source_cases


def main():
    BUILD.mkdir(parents=True,exist_ok=True)
    cases,source_cases=fixtures()
    subprocess.run([sys.executable,'-I',str(ROOT/'tools/build.py'),'--polygon-test'],check=True)
    runtime=ROOT/'tools-local/mesen-base-polygon'
    runtime.mkdir(parents=True,exist_ok=True)
    original=ROOT/'tools-local/mesen'
    for path in original.iterdir():
        if path.suffix.lower() in ('.exe','.dll','.txt') and not (runtime/path.name).exists():
            shutil.copy2(path,runtime/path.name)
    (runtime/'settings.json').write_text(json.dumps(json.loads((original/'settings.json').read_text(encoding='utf-8-sig'))))
    debug=(BUILD/'haloce.dbg').read_text()
    symbols={}
    for name in ('base_polygon_case','base_polygon_value','base_test_done'):
        match=re.search(r'sym\tid=\d+,name="'+name+r'",[^\n]*?val=0x([0-9A-F]+)',debug)
        if not match:
            raise ValueError('missing polygon test symbol '+name)
        symbols[name]=int(match[1],16)
    env=dict(os.environ,POLY_OUT=BUILD.as_posix(),POLY_SYMS=';'.join(f'{k}={v}' for k,v in symbols.items()))
    result_path=BUILD/'polygon-test.json'
    result_path.unlink(missing_ok=True)
    rom=BUILD/'haloce_bases.nes'
    subprocess.run([str(runtime/'Mesen.exe'),'--testRunner',str(ROOT/'tools/test_base_polygon.lua'),
                    str(rom),'--timeout=90'],env=env,check=True,timeout=110)
    result=json.loads(result_path.read_text())
    result.update(source_cases=source_cases,rom_sha256=hashlib.sha256(rom.read_bytes()).hexdigest())
    result_path.write_text(json.dumps(result,indent=2)+'\n')
    print(json.dumps(result))
    if result['cases']!=cases or result['failures'] or result['nmis']==0:
        raise ValueError('native polygon gate failed')


if __name__=='__main__':
    main()
