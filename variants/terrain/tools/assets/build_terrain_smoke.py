"""Build a private, standalone NES static heightfield colour probe.

Four baked views check original heights and lit terrain colours on hardware.
This is deliberately labelled a static preview, not a playable terrain engine.
No Classic generated assets, game ROMs, save data or SD files are modified.
"""
import hashlib
import json
import math
from pathlib import Path
import subprocess
import sys
sys.dont_write_bytecode=True
sys.path.insert(0,str(Path(__file__).resolve().parent))
from bake_terrain_probe import bake, unpack3, ROOT
import nes
import numpy as np
from PIL import Image, ImageDraw, ImageFont

BUILD=ROOT/'build/terrain-smoke'


def sha(data):
    return hashlib.sha256(data).hexdigest()


def height_view(height,colours,camera,target,sky):
    """Front-to-back height columns in the proposed 56x40 chunk resolution."""
    x,y,z=camera
    facing=math.atan2(target[1]-y,target[0]-x)
    image=np.broadcast_to(nes.NES[sky],(40,56,3)).copy()
    hit=np.zeros((40,56),dtype=bool)
    for column in range(56):
        lateral=(column+.5-28)/40
        cosine,sine=math.cos(facing),math.sin(facing)
        dx,dy=cosine-lateral*sine,sine+lateral*cosine
        limit=40
        for step in range(2,641):
            depth=step/4
            gx,gy=math.floor(x+dx*depth),math.floor(y+dy*depth)
            if not (0<=gx<128 and 0<=gy<128):
                break
            h=int(height[gy,gx])
            if h==65535:
                continue
            top=max(0,min(40,math.floor(20-(h-z)*40/(16*depth))))
            if top<limit:
                image[top:limit,column]=colours[gy,gx]
                hit[top:limit,column]=True
                limit=top
            if limit==0:
                break
    return image,hit


def tile_bytes(tile):
    data=[]
    for bit in (0,1):
        for row in tile:
            data.append(sum(((int(value)>>bit)&1)<<(7-x) for x,value in enumerate(row)))
    return bytes(data)


def encode_view(rgb,hit,pairs,sky,title):
    # A palette per actual 16x16 NES attribute region, never per source material.
    pixels=np.zeros((240,256),dtype=np.uint8)
    attrs=np.zeros((15,16),dtype=np.uint8)
    actual=np.zeros((240,256,3),dtype=np.uint8)
    for by in range(0,40,4):
        for bx in range(0,56,4):
            block=rgb[by:by+4,bx:bx+4]
            land=hit[by:by+4,bx:bx+4]
            lab=nes.srgb_to_lab(block)
            choices=[]
            for pair in pairs:
                distance=np.stack([nes.lab_dist(lab,nes.NES_LAB[c]) for c in pair],axis=-1)
                choices.append((float(distance.min(axis=-1)[land].sum()),distance.argmin(axis=-1)))
            palette=min(range(4),key=lambda i:choices[i][0])
            local=np.where(land,choices[palette][1]+2,1).astype(np.uint8)
            y,x=32+by*4,16+bx*4
            enlarged=local.repeat(4,axis=0).repeat(4,axis=1)
            pixels[y:y+16,x:x+16]=enlarged
            attrs[y//16,x//16]=palette
            actual[y:y+16,x:x+16]=np.array([nes.NES[15],nes.NES[sky],
                *[nes.NES[c] for c in pairs[palette]]],dtype=np.uint8)[enlarged]
    # Font data is local tooling, not shipped art. Use the same available palette.
    text=Image.new('L',(256,240))
    draw=ImageDraw.Draw(text)
    for y,line in [(6,'TERRAIN COLOUR PROBE'),(18,title),(200,'STATIC HEIGHTFIELD VIEWS'),
                   (214,'A / B / D-PAD: NEXT VIEW'),(228,'STRUCTURES / SCENERY PENDING')]:
        box=draw.textbbox((0,0),line,font=ImageFont.load_default())
        draw.text(((256-(box[2]-box[0]))//2,y),line,fill=255,font=ImageFont.load_default())
    letters=np.array(text)>96
    ui_palette=max(range(4),key=lambda i:nes.NES_LAB[pairs[i][0],0])
    pixels[letters]=2
    for y in list(range(2))+list(range(12,15)):
        attrs[y,:]=ui_palette
    actual[letters]=nes.NES[pairs[ui_palette][0]].astype(np.uint8)
    patterns=[bytes(16)]
    lookup={patterns[0]:0}
    nametable=bytearray(1024)
    for y in range(30):
        for x in range(32):
            tile=tile_bytes(pixels[y*8:y*8+8,x*8:x*8+8])
            if tile not in lookup:
                lookup[tile]=len(patterns)
                patterns.append(tile)
            nametable[y*32+x]=lookup[tile]
    if len(patterns)>256:
        raise ValueError(f'heightfield preview exceeds CHR tile budget: {len(patterns)}')
    for y in range(8):
        for x in range(8):
            value=0
            for dy in range(2):
                for dx in range(2):
                    ay,ax=y*2+dy,x*2+dx
                    if ay<15:
                        value|=int(attrs[ay,ax])<<(dy*4+dx*2)
            nametable[960+y*8+x]=value
    return bytes(nametable),b''.join(patterns).ljust(8192,b'\0'),actual,len(patterns)


def main():
    manifest=bake(BUILD)
    height=np.frombuffer((BUILD/'terrain_heights.bin').read_bytes(),dtype='<u2').reshape(128,128)
    indices=np.array(unpack3((BUILD/'terrain_colours.bin').read_bytes(),16384)).reshape(128,128)
    pairs=manifest['palette_pairs']
    colour=np.array([nes.NES[c] for pair in pairs for c in pair])[indices]
    landmarks=[item['field_position'] for item in manifest['landmarks'] if 'flag_base' in item['source_tag']]
    blue,red=sorted(landmarks,key=lambda p:p[1])
    cameras=[]
    for source,target,label in [(blue,red,'BLUE END'),(red,blue,'RED END')]:
        vector=np.array(target[:2])-source[:2]
        vector=vector/np.linalg.norm(vector)
        for distance in (8,18):
            xy=np.array(source[:2])+vector*distance
            h=int(height[math.floor(xy[1]),math.floor(xy[0])])
            if h==65535:
                raise ValueError('probe camera lacks actual terrain floor')
            cameras.append(([*xy,float(h+16)],target,label+f' {distance}'))
    previews=ROOT/'build/previews/terrain-probe'
    entries=[]
    for i,(camera,target,label) in enumerate(cameras):
        rgb,hit=height_view(height,colour,camera,target,manifest['sky'])
        nt,chrdata,preview,count=encode_view(rgb,hit,pairs,manifest['sky'],label)
        (BUILD/f'probe-{i}.nt').write_bytes(nt)
        (BUILD/f'probe-{i}.chr').write_bytes(chrdata)
        Image.fromarray(preview).resize((768,720),Image.Resampling.NEAREST).save(previews/f'hardware-view-{i}.png')
        entries.append(dict(camera=camera,target=target,title=label,tiles=count,
            nametable_sha256=sha(nt),chr_sha256=sha(chrdata)))
    palette=bytes([c for pair in pairs for c in (15,manifest['sky'],*pair)]+[15,0,16,48]*4)
    (BUILD/'probe-palette.bin').write_bytes(palette)
    compiler=ROOT/'tools-local/cc65-src/bin'
    obj=BUILD/'terrain-smoke.o'
    rom=BUILD/'HaloCE-NES-Terrain-Colour-Probe.nes'
    subprocess.run([str(compiler/'ca65.exe'),'-g','--bin-include-dir',str(BUILD),'-o',str(obj),
                   str(ROOT/'src/tests/terrain_smoke.s')],check=True)
    subprocess.run([str(compiler/'ld65.exe'),'-C',str(ROOT/'cfg/terrain_smoke.cfg'),'-o',str(rom),
        '--dbgfile',str(BUILD/'terrain-smoke.dbg'),str(obj)],check=True)
    data=rom.read_bytes()
    if len(data)!=16+32768+32768 or data[:8]!=bytes([78,69,83,26,2,4,48,0]):
        raise ValueError('unexpected CNROM layout')
    receipt=dict(format=1,rom=rom.name,rom_sha256=sha(data),source_sha256=manifest['source_sha256'],
        palette_sha256=sha(palette),views=entries,
        scope='static hardware colour/heightfield probe; no playable terrain, bases or scenery',
        controls='controller port 1 A/B or D-pad advances one view per press; reset returns to view 0',
        hardware_status='not yet tested on physical NES')
    (BUILD/'probe-build.json').write_text(json.dumps(receipt,indent=2)+'\n')
    print(json.dumps(receipt,indent=2))


if __name__=='__main__':
    main()
