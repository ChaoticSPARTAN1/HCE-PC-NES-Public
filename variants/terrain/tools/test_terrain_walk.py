"""Exercise the native terrain ROM and compare every pixel with a CPU reference."""
import sys
sys.dont_write_bytecode=True
from pathlib import Path
import hashlib
import json
import os
import re
import shutil
import subprocess
import site
import argparse
sys.path.append(site.getusersitepackages())
import numpy as np

ROOT=Path(__file__).resolve().parents[1]
BUILD=ROOT/'build/terrain-walk'


def reference(pose,quality=0):
    x=int.from_bytes(pose[:2],'little');y=int.from_bytes(pose[2:4],'little');h=pose[4];angle=pose[5]
    field=np.frombuffer(b''.join((BUILD/f'field-{b}.bin').read_bytes() for b in range(4)),'u1').reshape(128,128,2)
    rays=b''.join((BUILD/f'rays-{b}.bin').read_bytes()[:7168] for b in range(2))[angle*224:(angle+1)*224]
    project=(BUILD/'projection.bin').read_bytes()
    pixels=np.zeros((56,64),dtype=np.uint8)
    depth=np.zeros((56,64),dtype=np.uint8)
    depth[:,:40]=255
    stride=[2,1,4][quality]
    for c in range(0,56,stride):
        dx=int.from_bytes(bytes([rays[c],rays[56+c]]),'little',signed=True)
        dy=int.from_bytes(bytes([rays[112+c],rays[168+c]]),'little',signed=True)
        rx,ry=x,y;limit=40
        for step in range(32):
            rx=(rx+dx)&65535;ry=(ry+dy)&65535
            gx,gy=rx>>8,ry>>8
            if gx>=128 or gy>=128: break
            height,colour=map(int,field[gy,gx])
            if height==255: continue
            delta=h-height
            top=0 if delta < -128 else 40 if delta>127 else project[step*256+delta+128]
            if top < limit:
                pixels[c,top:limit]=colour
                depth[c,top:limit]=step
                limit=top
            if limit==0: break
        for extra in range(1,stride):
            pixels[c+extra,:40]=pixels[c,:40]
            depth[c+extra,:40]=depth[c,:40]
    return pixels,depth


def encode(pixels):
    nt=np.zeros(1024,dtype=np.uint8)
    transfer=np.frombuffer((BUILD/'colour-transfer.bin').read_bytes(),'u1').reshape(4,256)
    families=np.array(json.loads((BUILD/'build.json').read_text())['families'])
    for by in range(0,40,4):
        for bx in range(0,56,4):
            block=pixels[bx:bx+4,by:by+4]
            hist=np.bincount(families[block].reshape(-1),minlength=4)
            pal=int(hist[1]>=hist[0])
            if hist[2] or hist[3]: pal=2+int(hist[3]>=hist[2])
            ay,ax=by//4+2,bx//4+1
            nt[960+(ay//2)*8+ax//2] |= pal << ((ay%2)*4+(ax%2)*2)
            for ty in range(2):
                for tx in range(2):
                    chunk=transfer[pal,block[tx*2:tx*2+2,ty*2:ty*2+2]]
                    tile=int(chunk[0,0])+int(chunk[1,0])*4+int(chunk[0,1])*16+int(chunk[1,1])*64
                    nt[(4+by//2+ty)*32+2+bx//2+tx]=tile
    return nt


def billboards(pose,pixels,depth,quality=0):
    x=pose[1];y=pose[3];h=pose[4];angle=pose[5]
    objects=json.loads((BUILD/'landmarks/landmarks.json').read_text())['objects']
    textures=b''.join((BUILD/f'landmarks/objects-{b}.bin').read_bytes() for b in range(17))
    products=b''.join((BUILD/f'products-{b}.bin').read_bytes() for b in range(2))
    horizontal=(BUILD/'horizontal.bin').read_bytes();vertical=(BUILD/'vertical.bin').read_bytes()
    scales=(BUILD/'landmarks/scales.bin').read_bytes()
    def signed(v): return v if v<128 else v-256
    def product(a,delta): return signed(products[(a%64)*256+delta+128])
    count=0
    stride=[2,1,4][quality]
    for obj in objects:
        ox,oy,oz=map(round,obj['position']);dx=ox-x;dy=oy-y
        front=product(angle,dx)+product(angle-16,dy)
        if not 3<=front<=64: continue
        side=product(angle,dy)-product(angle-16,dx)
        if not -128<=side<=127: continue
        step=front//2-1
        cx=signed(horizontal[step*256+side+128])
        cy=signed(vertical[step*256+((h-oz+128)&255)])
        w,hgt=scales[obj['scale_offset']+step*2:obj['scale_offset']+step*2+2]
        left=cx-w//2;top=cy-hgt//2
        if left < -128 or top < -128: continue
        direction=1
        if abs(dx)*2<abs(dy): direction=2
        elif abs(dy)*2<abs(dx): direction=0
        if dx>=0: direction=4-direction
        if dy<0: direction=8-direction
        direction &=7
        width=obj['texture_width']
        at=obj['offset']+direction*width*16
        tex=np.frombuffer(textures[at:at+width*16],'u1').reshape(16,width)
        du=(4096//w)*(2 if width==32 else 1)
        dv=4096//hgt
        for ix in range(w):
            sx=signed((left+ix)&255)
            if not 0<=sx<56 or sx%stride: continue
            for iy in range(hgt):
                sy=signed((top+iy)&255)
                if not 0<=sy<40: continue
                value=tex[(iy*dv)>>8,(ix*du)>>8]
                if value and step<depth[sx,sy]:
                    pixels[sx:sx+stride,sy]=value;depth[sx:sx+stride,sy]=step;count+=1
    return count


def main():
    global BUILD
    parser=argparse.ArgumentParser();parser.add_argument('--map',default='bloodgulch');args=parser.parse_args()
    if args.map!='bloodgulch': BUILD=ROOT/('build/terrain-walk-'+args.map)
    manifest=json.loads((BUILD/'build.json').read_text())
    rom=BUILD/manifest['rom']
    assert hashlib.sha256(rom.read_bytes()).hexdigest()==manifest['rom_sha256']
    debug=(BUILD/'terrain-walk.dbg').read_text()
    names=('render','render_done','terrain_done','publish_done','eye_x','eye_y','eye_h','eye_a','cam_x','cam_y','cam_h','angle','visible','paused','quality','eye_quality','display_quality')
    symbols={name:int(re.search(r'sym\tid=\d+,name="'+name+r'",[^\n]*?val=0x([0-9A-F]+)',debug)[1],16) for name in names}
    runtime=ROOT/'tools-local/mesen-terrain-walk'
    runtime.mkdir(parents=True,exist_ok=True)
    original=ROOT/'tools-local/mesen'
    for path in original.iterdir():
        if path.suffix.lower() in ('.exe','.dll','.txt') and not (runtime/path.name).exists(): shutil.copy2(path,runtime/path.name)
    settings=json.loads((original/'settings.json').read_text(encoding='utf-8-sig'))
    settings.setdefault('Nes',{}).update(Port1={'Type':'NesController'},Port2={'Type':'NesController'})
    (runtime/'settings.json').write_text(json.dumps(settings))
    env=dict(os.environ,TERRAIN_OUT=BUILD.as_posix(),TERRAIN_SYMS=';'.join(f'{k}={v}' for k,v in symbols.items()))
    subprocess.run([str(runtime/'Mesen.exe'),'--testRunner',str(ROOT/'tools/test_terrain_walk.lua'),str(rom),'--timeout=45'],env=env,check=True,timeout=55)
    result=json.loads((BUILD/'runtime.json').read_text())
    object_pixels=0
    water_pixels=0
    for n in range(1,result['renders']+1):
        raw=(BUILD/f'native-{n:03}.bin').read_bytes()
        quality=raw[-1]
        pixels,depth=reference(raw[:6],quality)
        if manifest['water_samples']: water_pixels+=int(((pixels[:,:40]==8)|(pixels[:,:40]==9)).sum())
        terrain=(BUILD/f'terrain-{n:03}.bin').read_bytes()
        assert np.array_equal(pixels[:,:40],np.frombuffer(terrain[6:3590],'u1').reshape(56,64)[:,:40]),f'terrain {n} differs'
        object_pixels+=billboards(raw[:6],pixels,depth,quality)
        actual=np.frombuffer(raw[6:3590],'u1').reshape(56,64)
        actual_depth=np.frombuffer(raw[3590:7174],'u1').reshape(56,64)
        assert np.array_equal(pixels[:,:40],actual[:,:40]),f'render {n} differs at {np.argwhere(pixels[:,:40]!=actual[:,:40])[:10]}'
        assert np.array_equal(depth[:,:40],actual_depth[:,:40]),f'depth {n} differs'
        expected_nt=encode(pixels)
        actual_nt=np.frombuffer(raw[7174:8198],'u1')
        assert np.array_equal(expected_nt,actual_nt),f'nametable {n} differs at {np.argwhere(expected_nt!=actual_nt)[:10]}'
    camera=np.array(result.pop('camera'))
    if manifest['water_samples']: assert water_pixels>0,'source water never appeared in the native heightfield'
    floors=np.frombuffer((BUILD/'floors.bin').read_bytes(),'u1').reshape(64,64)
    for frame,x,y,a,h,paused in camera[10:]:
        assert 0<=x<32768 and 0<=y<32768,'camera escaped bounded source field'
        assert floors[y//512,x//512]!=255 and floors[y//512,x//512]==h,'camera is not on its selected source floor'
    def at(frame): return camera[frame-1,1:]
    if args.map=='bloodgulch': assert np.linalg.norm(at(215)[:2]-at(105)[:2])>100,'held up did not walk continuously'
    assert at(315)[2]!=at(245)[2],'held right did not turn'
    assert at(415)[2]==at(345)[2],'B+right unexpectedly turned'
    if args.map=='bloodgulch': assert np.linalg.norm(at(415)[:2]-at(345)[:2])>100,'B+right did not strafe'
    assert np.array_equal(at(555)[:4],at(600)[:4]),'pause did not freeze camera'
    assert at(555)[4]==1 and at(650)[4]==0,'pause edges not honored'
    assert np.linalg.norm(at(700)[:2]-np.array(manifest['spawns'][1][:2]))<1,'Select did not select other end'
    gaps=np.diff(result['render_frames'])
    quality_records=np.array(result.pop('quality_frames'))
    assert quality_records[0,0]==0,'PLAY was not the power-on default'
    mode_stats=[]
    for q in range(3):
        pairs=[quality_records[i,1]-quality_records[i-1,1] for i in range(1,len(quality_records))
               if quality_records[i,0]==q and quality_records[i-1,0]==q and quality_records[i,1]-quality_records[i-1,1]<60]
        assert len(pairs)>=3,f'quality {q} not exercised'
        mode_stats.append(dict(quality=q,name=['PLAY','DETAIL','FAST'][q],renders=int((quality_records[:,0]==q).sum()),median_fps=60/float(np.median(pairs))))
    result.update(rom_sha256=manifest['rom_sha256'],exact_reference_renders=result['renders'],
                  compared_object_pixels=object_pixels,
                  visible_water_samples=water_pixels,fixture_count=len((BUILD/'fixtures.bin').read_bytes())//6,
                  compared_chunky_pixels=result['renders']*56*40,controller_checks=7 if args.map=='bloodgulch' else 5,
                  source_floor_checks=len(camera)-10,
                  quality_modes=mode_stats,
                  median_render_interval_frames=float(np.median(gaps[gaps<40])),
                  hardware_status='Mesen stock NES emulation; physical hardware not yet tested')
    (BUILD/'test.json').write_text(json.dumps(result,indent=2)+'\n')
    print(json.dumps(result,indent=2))


if __name__=='__main__': main()
