"""Build a private MMC3 native heightfield walking experiment.

The ROM contains source height/colour/floor samples and mathematical ray tables,
never camera screenshots. All media-derived output stays in build/terrain-walk.
"""
import sys
sys.dont_write_bytecode = True
from pathlib import Path
import argparse
import hashlib
import json
import math
import subprocess
sys.path.insert(0, str(Path(__file__).resolve().parent))
from bake_terrain_probe import bake, unpack3, ROOT
from build_maps import process
from map_config import MAPS
import numpy as np
import nes
from PIL import Image,ImageDraw,ImageFont

BUILD = ROOT / 'build/terrain-walk'


def digest(data):
    return hashlib.sha256(data).hexdigest()


def tile_bytes(pixels):
    return bytes(sum(((int(pixels[y, x]) >> bit) & 1) << (7-x) for x in range(8))
                 for bit in (0, 1) for y in range(8))


def water_camera(heights,floors,water):
    if not water.any():return b''
    wy,wx=np.nonzero(water)
    mid=np.array([np.median(wx),np.median(wy)])
    i=int(((wx-mid[0])**2+(wy-mid[1])**2).argmin())
    target=np.array([int(wx[i]),int(wy[i])])
    candidates=[(abs(np.linalg.norm(np.array([cx*2+1,cy*2+1])-target)-8),cx*2+1,cy*2+1,int(floors[cy,cx]))
        for cy in range(64) for cx in range(64) if floors[cy,cx]!=255 and heights[cy*2+1,cx*2+1]<int(floors[cy,cx])+12]
    _,x,y,h=min(candidates)
    facing=round(math.atan2(target[1]-y,target[0]-x)*64/math.tau)&63
    return bytes([0,x,0,y,round(h/2),facing])


def main():
    global BUILD
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--reuse-source', action='store_true')
    parser.add_argument('--reuse-landmarks', action='store_true')
    parser.add_argument('--native-inputs-only', action='store_true',
                        help='regenerate native game fields/rays without building the standalone scenery demo')
    parser.add_argument('--map',choices=[m['cache'] for m in MAPS],default='bloodgulch')
    args = parser.parse_args()
    cfg=next(m for m in MAPS if m['cache']==args.map)
    if args.map!='bloodgulch': BUILD=ROOT/('build/terrain-walk-'+args.map)
    BUILD.mkdir(parents=True, exist_ok=True)
    source = BUILD / 'source'
    manifest = json.loads((source/'terrain-manifest.json').read_text()) if args.reuse_source else bake(source,cfg)
    heights = np.frombuffer((source/'terrain_heights.bin').read_bytes(), '<u2').reshape(128, 128)
    colour_codes = np.array(unpack3((source/'terrain_colours.bin').read_bytes(), 16384)).reshape(128,128)
    original = np.array([nes.NES[c] for pair in manifest['palette_pairs'] for c in pair])[colour_codes]
    if (source/'terrain_rgb.bin').exists(): original=np.frombuffer((source/'terrain_rgb.bin').read_bytes(),'u1').reshape(128,128,3)
    # Two terrain palettes plus two structure palettes. The source texture and
    # lightmap choose terrain shades, rather than a material-name flat colour.
    colours = [manifest['sky'], 15, 7, 39, 23, 25, 9, 16, 22, 18, 16]
    palettes = [[0,2,3,4], [0,2,5,6], [0,1,7,8], [0,1,7,9]]
    families=[0,0,0,0,0,1,1,2,2,3,3]
    water=np.zeros((128,128),dtype=bool)
    if (source/'terrain-family.bin').exists(): water=np.frombuffer((source/'terrain-family.bin').read_bytes(),'u1').reshape(128,128)==2
    if args.map!='bloodgulch':
        valid=(heights<65535)&~water
        candidates=sorted(set(c for pair in manifest['palette_pairs'][:3 if water.any() else 4] for c in pair))
        labs=nes.srgb_to_lab(original[valid])
        distances=np.stack([nes.lab_dist(labs,nes.NES_LAB[c]) for c in candidates],axis=1)
        selected=[];nearest=np.full(len(labs),np.inf)
        for _ in range(min(5,len(candidates))):
            costs=np.minimum(distances,nearest[:,None]).sum(axis=0);costs[selected]=np.inf
            i=int(costs.argmin());selected.append(i);nearest=np.minimum(nearest,distances[:,i])
        shades=[candidates[i] for i in selected]
        brightest=max(candidates,key=lambda c:nes.NES_LAB[c,0])
        if brightest not in shades: shades[-1]=brightest
        while len(shades)<5: shades.append(shades[-1])
        common=min(shades,key=lambda c:nes.NES_LAB[c,0]);shades.remove(common)
        shades.sort(key=lambda c:float(nes.NES_LAB[c,1:][0]))
        colours=[manifest['sky'],15,common,*shades,16,22,18,16]
        if args.map=='sidewinder': colours[2:7]=[15,32,16,28,12]
        if args.map=='timberland': colours[2:7]=[15,16,0,25,9]
        if water.any():
            colours[8:10]=manifest['palette_pairs'][3]
            palettes[2]=[0,1,8,9];palettes[3]=[0,1,7,10]
            families=[0,0,0,0,0,1,1,3,2,2,3]
    allowed = [2,3,4,5,6]
    lab = nes.srgb_to_lab(original)
    costs = np.stack([nes.lab_dist(lab, nes.NES_LAB[colours[c]]) for c in allowed],axis=-1)
    colours8 = np.array(allowed,dtype=np.uint8)[costs.argmin(axis=-1)]
    if args.map in ('bloodgulch','timberland'):
        # Keep the hue cue of olive source grass when a neutral NES grey or
        # brown wins the unrestricted perceptual fit. Sand in the same source
        # material remains warm; source lightmap luminance selects the shade.
        r,g,b=np.moveaxis(original.astype(float),-1,0)
        grass=(g>r*.90)&(g>b*1.20)&(heights<65535)&~water
        shade=np.stack([(lab[:,:,0]-nes.NES_LAB[colours[c],0])**2 for c in (5,6)],axis=-1).argmin(axis=-1)
        colours8[grass]=np.array([5,6],dtype=np.uint8)[shade[grass]]
    if water.any():
        costs=np.stack([nes.lab_dist(lab[water],nes.NES_LAB[colours[c]]) for c in (8,9)],axis=-1)
        colours8[water]=np.array([8,9],dtype=np.uint8)[costs.argmin(axis=-1)]
    terrain = np.zeros((128,128,2),dtype=np.uint8)
    terrain[:,:,0] = np.where(heights==65535,255,np.rint(heights/2).clip(0,254)).astype(np.uint8)
    terrain[:,:,1] = colours8
    for bank in range(4):
        (BUILD/f'field-{bank}.bin').write_bytes(terrain[bank*32:(bank+1)*32].tobytes())
    projection = bytes(max(0,min(40,math.floor(20+delta*5/(2*(step+1)))))
                       for step in range(32) for delta in range(-128,128))
    (BUILD/'projection.bin').write_bytes(projection)
    result = process(cfg)
    floors = np.frombuffer((source/'terrain_floors.bin').read_bytes(),'u1').reshape(64,64).copy()
    grid = np.ones((64,64),dtype=np.uint8)
    grid[:result['H'],:result['W']] = result['grid']
    floors[(grid>0)&(grid<128)] = 255
    floor_data = np.where(floors==255,255,np.rint(floors/2)).astype(np.uint8).tobytes()
    (BUILD/'floors.bin').write_bytes(floor_data)
    # Pure mathematical product/projection tables: no source camera frames.
    products=bytes(round(delta*math.cos(a*math.tau/64))&255 for a in range(64) for delta in range(-128,128))
    for bank in range(2): (BUILD/f'products-{bank}.bin').write_bytes(products[bank*8192:(bank+1)*8192])
    (BUILD/'horizontal.bin').write_bytes(bytes(max(-128,min(127,math.floor(28+delta*40/(2*(s+1)))))&255
        for s in range(32) for delta in range(-128,128)))
    (BUILD/'vertical.bin').write_bytes(bytes(max(-128,min(127,math.floor(20+delta*5/(2*(s+1)))))&255
        for s in range(32) for delta in range(-128,128)))
    rays = bytearray()
    for angle in range(64):
        a = angle*math.tau/64
        values = []
        for col in range(56):
            lateral = (col+.5-28)/40
            dx = round(512*(math.cos(a)-lateral*math.sin(a)))
            dy = round(512*(math.sin(a)+lateral*math.cos(a)))
            values.append((dx&255,(dx>>8)&255,dy&255,(dy>>8)&255))
        rays.extend(bytes(v[i] for i in range(4) for v in values))
    for bank in range(2):
        (BUILD/f'rays-{bank}.bin').write_bytes(rays[bank*7168:(bank+1)*7168].ljust(8192,b'\0'))
    if args.native_inputs_only:
        (BUILD/'fixtures.bin').write_bytes(water_camera(heights,floors,water))
        names=[*[f'field-{n}.bin' for n in range(4)],'projection.bin','floors.bin','rays-0.bin','rays-1.bin','fixtures.bin']
        receipt=dict(format=2,map=args.map,source_sha256=manifest['source_sha256'],
                     families=families,colours=colours,palettes=palettes,native_inputs_only=True,
                     water_samples=manifest['water_samples'],
                     files={name:digest((BUILD/name).read_bytes()) for name in names})
        (BUILD/'build.json').write_text(json.dumps(receipt,indent=2)+'\n')
        print(json.dumps(receipt,indent=2));return
    from bake_terrain_landmarks import bake as bake_landmarks
    lm=BUILD/'landmarks'
    landmarks=json.loads((lm/'landmarks.json').read_text()) if args.reuse_landmarks else bake_landmarks(lm,manifest,colours)
    patterns = bytearray()
    for value in range(256):
        tile = np.zeros((8,8),dtype=np.uint8)
        for dy in range(2):
            for dx in range(2):
                tile[dy*4:dy*4+4,dx*4:dx*4+4] = (value >> (2*(dy*2+dx)))&3
        patterns.extend(tile_bytes(tile))
    patterns.extend(bytes(4096))
    for letter in set('PLAYDETAILFAST '):
        glyph=Image.new('1',(8,8));ImageDraw.Draw(glyph).text((0,-2),letter,font=ImageFont.load_default(size=10),fill=1)
        at=4096+ord(letter)*16
        patterns[at:at+16]=tile_bytes(np.array(glyph,dtype=np.uint8)*2)
    (BUILD/'combo.chr').write_bytes(bytes(patterns))
    transfer = []
    for palette in palettes:
        distances = np.stack([nes.lab_dist(nes.NES_LAB[colours],nes.NES_LAB[colours[c]]) for c in palette],axis=1)
        transfer.extend(distances.argmin(axis=1).tolist())
    # Each palette transfer occupies a page for cheap indexed 6502 reads.
    count=len(colours)
    (BUILD/'colour-transfer.bin').write_bytes(b''.join(bytes(transfer[i*count:i*count+count]).ljust(256,b'\0') for i in range(4)))
    fast=bytearray()
    for p in range(4):
        codes=transfer[p*count:p*count+count]
        fast.extend(bytes(v*5 for v in codes).ljust(256,b'\0'))
        fast.extend(bytes(v*80 for v in codes).ljust(256,b'\0'))
    (BUILD/'fast-transfer.bin').write_bytes(fast)
    (BUILD/'palette.bin').write_bytes(bytes(colours[c] for p in palettes for c in p)+bytes([manifest['sky'],16,32,48]*4))
    starts = [i['field_position'] for i in manifest['landmarks'] if 'flag_base' in i['source_tag']]
    if args.map=='bloodgulch': blue,red = sorted(starts,key=lambda p:p[1])
    else:
        valid_spawns=[(sx*2+1,sy*2+1) for sx,sy,_,_ in result['spawns'] if floors[sy,sx]!=255
            and heights[sy*2+1,sx*2+1]<65535 and abs(int(heights[sy*2+1,sx*2+1])-int(floors[sy,sx]))<12]
        if not valid_spawns: raise ValueError('no source outdoor spawn suitable for heightfield experiment')
        blue=valid_spawns[0];red=max(valid_spawns,key=lambda p:np.linalg.norm(np.array(p)-blue))
    spawns = []
    for origin,target in [(blue,red),(red,blue)]:
        direction = np.array(target[:2],dtype=float)-origin[:2]
        direction /= np.linalg.norm(direction)
        point = np.array(origin[:2])+direction*(12 if args.map=='bloodgulch' else 0)
        x,y = point
        if floors[int(y)//2,int(x)//2] == 255:
            raise ValueError('initial position is not on a traversable source floor')
        heading=round(math.atan2(direction[1],direction[0])*64/math.tau)&63
        if args.map=='bloodgulch': heading=(heading+32)&63
        else:
            def view_score(a):
                score=0
                for depth in range(2,25,2):
                    gx=int(x+math.cos(a*math.tau/64)*depth);gy=int(y+math.sin(a*math.tau/64)*depth)
                    if not(0<=gx<128 and 0<=gy<128) or floors[gy//2,gx//2]==255 or heights[gy,gx]>int(floors[int(y)//2,int(x)//2])+24: break
                    score+=1
                return score,-min((a-heading)&63,(heading-a)&63)
            heading=max(range(64),key=view_score)
        spawns.append((round(x*256),round(y*256),heading))
    fixtures=bytearray()
    for centre in (blue,red):
        for heading in range(4):
            a=heading*math.tau/4
            x=centre[0]+12*math.cos(a);y=centre[1]+12*math.sin(a)
            # Find an actual selected floor nearest this approach point.
            candidates=[(math.hypot(cx*2+1-x,cy*2+1-y),cx*2+1,cy*2+1,int(floors[cy,cx]))
                for cy in range(64) for cx in range(64) if floors[cy,cx]!=255]
            _,x,y,h=min(candidates)
            facing=round(math.atan2(centre[1]-y,centre[0]-x)*64/math.tau)&63
            fixtures.extend([0,x,0,y,round(h/2),facing])
    fixtures.extend(water_camera(heights,floors,water))
    (BUILD/'fixtures.bin').write_bytes(fixtures)
    tables = ['; Mathematical tables and source-derived spawn positions. Generated privately.',
              'families: .byte '+','.join(str(v) for v in families)]
    for label,values in [('move_x_lo',[round(32*math.cos(a*math.tau/64))&255 for a in range(64)]),
                         ('move_x_hi',[(round(32*math.cos(a*math.tau/64))>>8)&255 for a in range(64)]),
                         ('move_y_lo',[round(32*math.sin(a*math.tau/64))&255 for a in range(64)]),
                         ('move_y_hi',[(round(32*math.sin(a*math.tau/64))>>8)&255 for a in range(64)]),
                         ('ray_addr_lo',[(a*224)%8192&255 for a in range(32)]),
                         ('ray_addr_hi',[0xA0+((a*224)//256) for a in range(32)]),
                         ('pixel_lo',[(c*64)&255 for c in range(56)]),
                         ('pixel_hi',[0x60+(c*64)//256 for c in range(56)])]:
        tables.append(label+': .byte '+','.join(str(v) for v in values))
    for n,(x,y,a) in enumerate(spawns):
        tables.append(f'spawn_{n}: .byte {x&255},{x>>8},{y&255},{y>>8},{a}')
    for label,values in [('scale_lo',[0]+[(4096//w)&255 for w in range(1,128)]),
                         ('scale_hi',[0]+[(4096//w)>>8 for w in range(1,128)])]:
        tables.append(label+': .byte '+','.join(str(v) for v in values))
    blocks=[(bx,by) for by in range(10) for bx in range(14)]
    for label,values in [
        ('fast_attr_lo',[0xC0+((by+2)//2)*8+(bx+1)//2 for bx,by in blocks]),
        ('fast_attr_shift',[((by+2)%2)*4+((bx+1)%2)*2 for bx,by in blocks]),
        ('fast_nt_lo',[((by*2+4)*32+bx*2+2)&255 for bx,by in blocks]),
        ('fast_nt_hi',[4+((by*2+4)*32+bx*2+2)//256 for bx,by in blocks])]:
        tables.append(label+': .byte '+','.join(str(v) for v in values))
    (BUILD/'tables.inc').write_text('\n'.join(tables)+'\n')
    compiler = ROOT/'tools-local/cc65-src/bin'
    obj = BUILD/'terrain-walk.o'
    rom = BUILD/('HaloCE-NES-Terrain-Walk.nes' if args.map=='bloodgulch' else 'HaloCE-NES-Terrain-'+args.map+'.nes')
    subprocess.run([str(compiler/'ca65.exe'),'-g','--bin-include-dir',str(BUILD),'--bin-include-dir',str(lm),'-I',str(BUILD),'-I',str(lm),
                    '-o',str(obj),str(ROOT/'src/tests/terrain_walk.s')],check=True)
    subprocess.run([str(compiler/'ld65.exe'),'-C',str(ROOT/'cfg/terrain_walk.cfg'),'-o',str(rom),
                    '--dbgfile',str(BUILD/'terrain-walk.dbg'),'-m',str(BUILD/'terrain-walk.map'),str(obj)],check=True)
    data = rom.read_bytes()
    receipt = dict(format=1,map=args.map,rom=rom.name,rom_sha256=digest(data),source_sha256=manifest['source_sha256'],families=families,
                   mapper=4,cpu='stock NTSC NES 2A03; no coprocessor',viewport=[28,40],chunk_pixels=[8,4],
                   renderer='native front-to-back height samples, 64 angles, continuous Q8.8 position',
                   spawns=spawns,colours=colours,palettes=palettes,
                   controls='D-pad move/turn; B + left/right strafe; A faster movement; Select swaps starting ends; A+Select cycles PLAY/DETAIL/FAST quality; Start pauses',
                   quality_modes=[dict(id=0,name='PLAY',samples=[28,40],pixels=[8,4],default=True),
                                  dict(id=1,name='DETAIL',samples=[56,40],pixels=[4,4]),
                                  dict(id=2,name='FAST',samples=[14,40],pixels=[16,4])],
                   limitations=['single exterior height per sample; separate selected floor for movement',
                                *landmarks['limitations'],'no combat or game integration','physical hardware not yet tested'],
                   landmark_count=len(landmarks['objects']),generated_grass_clumps=landmarks['generated_grass_clumps'],
                   movement_floor_limitations=cfg['notes'],water_samples=manifest['water_samples'],
                   clipped_height_samples=int(((heights<65535)&(np.rint(heights/2)>254)).sum()),
                   runtime_sha256=digest((ROOT/'src/tests/terrain_walk.s').read_bytes()),
                   generator_sha256=digest(Path(__file__).read_bytes()))
    (BUILD/'build.json').write_text(json.dumps(receipt,indent=2)+'\n')
    print(json.dumps(receipt,indent=2))


if __name__ == '__main__':
    main()
