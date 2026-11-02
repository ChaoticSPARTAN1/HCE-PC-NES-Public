"""Run native traversal, preparation, clipping and rasterization for whole bases.

The host supplies a camera and source descriptor, never per-face commands.
Temporary colour2 checks geometry only, not final source material or gameplay.
"""
import hashlib
import json
import math
import os
from pathlib import Path
import re
import shutil
import struct
import subprocess
import sys
sys.dont_write_bytecode=True
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'tools'))
from test_base_polygon import reference
from test_base_runtime import reference_triangle
BUILD=ROOT/'build/bases-scene-test'


def fixtures():
    source=ROOT/'build/bases'
    manifest=json.loads((source/'base_geometry.json').read_text())
    data=(source/'base_geometry.bin').read_bytes()
    if hashlib.sha256(data).hexdigest()!=manifest['sha256']:
        raise ValueError('geometry/manifest mismatch')
    headers,expected,masks,rows=[],[],[],[]
    for base in manifest['bases']:
        streams=base['streams']
        vertices=[struct.unpack_from('<3h',data,streams['vertices']['offset']+i*8)
                  for i in range(streams['vertices']['count'])]
        faces=[struct.unpack_from('<3H',data,streams['triangles']['offset']+i*8)
               for i in range(streams['triangles']['count'])]
        for distance in (0,4,12):
            for direction in range(4):
                angle=direction*math.pi/2
                facing=angle if distance==0 else angle+math.pi
                camera=(round(distance*math.cos(angle)*1024),round(distance*math.sin(angle)*1024),
                        round((-.275985+.9-base['centre'][2])*1024))
                cosine,sine=round(math.cos(facing)*16384),round(math.sin(facing)*16384)
                half,row0=(20,0) if distance==0 else (12,0 if distance==4 else 12)
                focal=640 if direction%2==0 else 1280
                header=bytearray([0]*128)
                struct.pack_into('<3h3H',header,0,*camera,base['root'],streams['nodes']['offset'],streams['triangles']['offset'])
                struct.pack_into('<h',header,12,cosine)
                header[15]=0x64
                struct.pack_into('<h',header,38,sine)
                struct.pack_into('<H',header,42,focal)
                struct.pack_into('<2H',header,50,len(faces),streams['nodes']['count'])
                header[56],header[57]=half,row0
                struct.pack_into('<3H',header,58,streams['vertices']['offset'],len(vertices),0x6800)
                header[127]=2
                points=[]
                for x,y,z in vertices:
                    dx,dy,dz=x-camera[0],y-camera[1],z-camera[2]
                    points.append(((dx*cosine+dy*sine)//16384,(dy*cosine-dx*sine)//16384,dz))
                pixels=bytearray([85]*1024)
                covered=bytearray(280)
                triangles=0
                for face in faces:
                    polygon,reject=reference([points[index] for index in face],2,focal,half)
                    if reject:
                        raise ValueError('valid source camera rejected')
                    polygon=[(448+x,half*16-y) for x,y in polygon]
                    for i in range(1,len(polygon)-1):
                        reference_triangle((polygon[0],polygon[i],polygon[i+1]),half,row0,2,pixels,covered)
                        triangles+=1
                if pixels==bytearray([85]*1024):
                    raise ValueError('empty source base camera')
                headers.append(bytes(header));expected.append(pixels);masks.append(covered)
                rows.append(dict(team=base['team'],distance=distance,direction=direction,
                    camera=camera,half=half,row0=row0,focal=focal,triangles=triangles,
                    scope='complete native geometry pipeline; temporary flat colour'))
    (BUILD/'scene-inputs.bin').write_bytes(b''.join(headers))
    (BUILD/'scene-expected.bin').write_bytes(b''.join(expected))
    (BUILD/'scene-masks.bin').write_bytes(b''.join(masks))
    (BUILD/'scene-views.json').write_text(json.dumps(rows,indent=2)+'\n')
    (BUILD/'base_polygon_fixtures.inc').write_text(f'BASE_POLYGON_COUNT = 0\nBASE_SCENE_COUNT = {len(rows)}\n')
    return len(rows)


def main():
    BUILD.mkdir(parents=True,exist_ok=True)
    count=fixtures()
    subprocess.run([sys.executable,'-I',str(ROOT/'tools/build.py'),'--scene-test'],check=True)
    runtime=ROOT/'tools-local/mesen-base-scene'
    runtime.mkdir(parents=True,exist_ok=True)
    original=ROOT/'tools-local/mesen'
    for path in original.iterdir():
        if path.suffix.lower() in ('.exe','.dll','.txt') and not (runtime/path.name).exists():
            shutil.copy2(path,runtime/path.name)
    (runtime/'settings.json').write_text(json.dumps(json.loads((original/'settings.json').read_text(encoding='utf-8-sig'))))
    debug=(BUILD/'haloce.dbg').read_text()
    symbols={}
    for name in ('base_scene_case','base_scene_value','base_face_drawn','base_test_done','base_fixed_restored'):
        match=re.search(r'sym\tid=\d+,name="'+name+r'",[^\n]*?val=0x([0-9A-F]+)',debug)
        if not match:
            raise ValueError('missing scene symbol '+name)
        symbols[name]=int(match[1],16)
    rom=BUILD/'haloce_bases.nes'
    env=dict(os.environ,SCENE_OUT=BUILD.as_posix(),SCENE_ROM=rom.as_posix(),
        SCENE_SYMS=';'.join(f'{k}={v}' for k,v in symbols.items()))
    result_path=BUILD/'scene-test.json'
    result_path.unlink(missing_ok=True)
    subprocess.run([str(runtime/'Mesen.exe'),'--testRunner',str(ROOT/'tools/test_base_scene.lua'),
        str(rom),'--timeout=180'],env=env,check=True,timeout=210)
    result=json.loads(result_path.read_text())
    result.update(rom_sha256=hashlib.sha256(rom.read_bytes()).hexdigest(),
        geometry_sha256=json.loads((BUILD/'base_geometry.json').read_text())['sha256'])
    result_path.write_text(json.dumps(result,indent=2)+'\n')
    print(json.dumps(result))
    if result['cases']!=count or result['failures'] or not result['nmis']:
        raise ValueError('complete native geometry pipeline failed')
    previews()


def previews():
    import site
    sys.path.append(site.getusersitepackages())
    from PIL import Image,ImageDraw
    rows=json.loads((BUILD/'scene-views.json').read_text())
    output=ROOT/'build/previews/base-native-scene'
    output.mkdir(parents=True,exist_ok=True)
    sheet=Image.new('RGB',(896,1080),(20,20,24))
    draw=ImageDraw.Draw(sheet)
    for index,row in enumerate(rows,1):
        stage=(BUILD/f'native-view-{index}.bin').read_bytes()
        half,row0=row['half'],row['row0']
        image=Image.new('RGB',(56,half*2))
        for y in range(half*2):
            tile_row=y//2 if y<half else half+half//2-1-y//2
            for x in range(56):
                code=stage[(x//2+2)*32+row0+tile_row]
                colour=(code>>((x%2)*2+(y%2)*4))&3
                rgb=[(0,0,0),(75,125,165) if y<half else (105,90,60),(185,190,195),(80,85,90)][colour]
                image.putpixel((x,y),rgb)
        image=image.resize((224,half*8),Image.Resampling.NEAREST)
        label=f'{row["team"]}-d{row["distance"]}-a{row["direction"]}-z{row["focal"]//640}'
        image.save(output/(label+'.png'))
        sx,sy=((index-1)%4)*224,((index-1)//4)*180
        sheet.paste(image,(sx,sy))
        draw.text((sx+4,sy+162),label,fill='white')
    sheet.save(output/'geometry-only-contact-sheet.png')


if __name__=='__main__':
    main()
