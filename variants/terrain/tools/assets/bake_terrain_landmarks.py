"""Private directional object textures from source meshes and placements.

Only object-local textures are baked. Camera placement, perspective scaling and
terrain/object visibility are computed by the stock NES runtime.
"""
import sys
sys.dont_write_bytecode=True
from pathlib import Path
import hashlib
import json
import math
sys.path.insert(0,str(Path(__file__).resolve().parent))
from visual_source import Scene
from build_map_visuals import base_parts
from bake_base_lod import base_luminance
import render3d
import nes
import numpy as np
from PIL import Image,ImageDraw


def bake(output,terrain_manifest,colours):
    output=Path(output)
    output.mkdir(parents=True,exist_ok=True)
    scene=Scene(terrain_manifest['map'])
    x0,y0,z0=terrain_manifest['origin'];cell=terrain_manifest['cell']
    objects=[];models={};omissions=[]
    for item in scene.landmarks:
        if item['not_placed_flags'] & 1 or not item['model']:
            omissions.append(dict(id=item['id'],reason='excluded by placement flag or no model'))
            continue
        try:
            name=item['model']
            if name not in models: models[name]=render3d.Model(scene.ctx,name,lod='medium').static()[0]
            matrix=render3d.rotation(*item['rotation'])
            position=np.array(item['position'])
            parts=[dict(p,xyz=p['xyz']@matrix+position,normals=p['normals']@matrix) for p in models[name]]
            objects.append(dict(id=item['id'],family=item['family'],source_tag=item['source_tag'],parts=parts,base=False))
        except (ValueError,AssertionError,KeyError,IndexError) as error:
            omissions.append(dict(id=item['id'],reason=str(error)))
    for item in scene.landmarks:
        if scene.name!='bloodgulch': continue
        if 'flag_base' not in item['source_tag']: continue
        position=np.array(item['position'])
        team='red' if position[0]>70 else 'blue'
        objects.append(dict(id=team+'-base',family='base',source_tag='render BSP '+team+' base',
                            parts=base_parts(scene,position),base=True,centre=position,team=team))
    payload=bytearray();records=[];scales=bytearray()
    if len(objects)>64:
        keep=np.linspace(0,len(objects)-1,64,dtype=int).tolist()
        omissions.extend(dict(id=o['id'],reason='bounded 64-object experiment; spatial inventory requires further LOD') for i,o in enumerate(objects) if i not in keep)
        objects=[objects[i] for i in keep]
    contact=Image.new('RGB',(8*128,(len(objects)+14)*80),(35,45,55))
    for index,obj in enumerate(objects):
        points=np.concatenate([p['xyz'][p['tris'].reshape(-1)] for p in obj['parts']])
        lo,hi=points.min(0),points.max(0)
        if obj['base']:
            centre=np.array([*obj['centre'][:2],obj['centre'][2]+1.5]);span=16.;height=8.;width=32
        else:
            centre=(lo+hi)/2
            span=max(float(np.ptp(points[:,:2],axis=0).max()),float(hi[2]-lo[2]),.12)*1.12
            height=span;width=16
        gx,gy=(centre[0]-x0)/cell,(y0-centre[1])/cell
        gz=(centre[2]-z0)*8/cell
        if not (0<=gx<128 and 0<=gy<128 and -128<=gz<255):
            omissions.append(dict(id=obj['id'],reason='outside bounded field'));continue
        group_bytes=width*16*8
        if len(payload)%8192+group_bytes>8192: payload.extend(bytes(8192-len(payload)%8192))
        start=len(payload)
        for direction in range(8):
            a=direction*math.tau/8
            distance=256.
            camera=centre+np.array([math.cos(a)*distance,math.sin(a)*distance,0])
            result=render3d.render(obj['parts'],size=(width,16),camera=camera,
                basis=render3d.rotation(a+math.pi),fov=2*math.atan(span/(2*distance)),ambient=.65,diffuse=.45,spec=0.)
            rgba=result['rgba'].astype(np.uint8)
            mask=rgba[:,:,3]>64
            codes=np.zeros((16,width),dtype=np.uint8)
            if obj['base'] and mask.any():
                lum=base_luminance(rgba,mask)
                # Source dark recesses remain opaque black; tone carries mesh
                # doors, roof/ramp and the source emblem rather than a box icon.
                codes[mask]=np.where(lum[mask]<18,1,7 if obj['team']=='red' else 10)
                marker=8 if obj['team']=='red' else 9
                labs=nes.srgb_to_lab(rgba[:,:,:3])
                chroma=np.linalg.norm(labs[:,:,1:],axis=-1)
                codes[mask&(chroma>22)&(lum>18)]=marker
            elif mask.any():
                allowed=[1,2,3,4,5,6,7,8,9]
                if obj['family'] in ('tree','foliage'): allowed=[1,2,5,6]
                elif obj['family']=='rock': allowed=[1,2,3,4]
                labs=nes.srgb_to_lab(rgba[:,:,:3])
                costs=np.stack([nes.lab_dist(labs,nes.NES_LAB[colours[c]]) for c in allowed],axis=-1)
                codes[mask]=np.array(allowed,dtype=np.uint8)[costs.argmin(axis=-1)][mask]
            payload.extend(codes.tobytes())
            display=np.array([nes.NES[c] for c in colours],dtype=np.uint8)[codes]
            display[codes==0]=(35,45,55)
            contact.paste(Image.fromarray(display).resize((width*4,64),Image.Resampling.NEAREST),(direction*128,index*80))
        scale_at=len(scales)
        for step in range(32):
            depth=(step+1)*2
            scales.extend([max(1,min(127,round(40*span/cell/depth))),
                           max(1,min(127,round(40*height/cell/depth)))])
        records.append(dict(id=obj['id'],family=obj['family'],source_tag=obj['source_tag'],
            position=[gx,gy,gz],plane_world_size=[span,height],texture_width=width,offset=start,scale_offset=scale_at))
        print('landmark',len(records),obj['id'],obj['family'],flush=True)
    grass_count=0
    if scene.name=='bloodgulch':
        # Neither supplied edition contains original detail-object placements.
        # These small decorative tufts are explicitly generated on actual green
        # source ground, never represented as original scenery instances.
        source=output.parent/'source'
        heights=np.frombuffer((source/'terrain_heights.bin').read_bytes(),'<u2').reshape(128,128)
        floors=np.frombuffer((source/'terrain_floors.bin').read_bytes(),'u1').reshape(64,64)
        rgb=np.frombuffer((source/'terrain_rgb.bin').read_bytes(),'u1').reshape(128,128,3)
        terrain=np.frombuffer(b''.join((output.parent/f'field-{b}.bin').read_bytes() for b in range(4)),'u1').reshape(128,128,2)
        candidates=[]
        for y in range(8,120):
            for x in range(8,120):
                r,g,b=map(int,rgb[y,x])
                if heights[y,x]<65535 and floors[y//2,x//2]!=255 and abs(int(heights[y,x])-int(floors[y//2,x//2]))<10 and terrain[y,x,1] in (5,6):
                    candidates.append((x,y))
        chosen=[]
        while candidates and len(chosen)<min(14,64-len(records)):
            if not chosen: point=min(candidates,key=lambda p:(p[0]-50)**2+(p[1]-50)**2)
            else: point=max(candidates,key=lambda p:min((p[0]-q[0])**2+(p[1]-q[1])**2 for q in chosen))
            chosen.append(point);candidates.remove(point)
        for x,y in chosen:
            mask=Image.new('L',(16,16));draw=ImageDraw.Draw(mask)
            for blade in range(7):
                root=3+blade*2;tip=max(0,min(15,root+((x+y+blade*3)%9)-4))
                draw.polygon([(root-1,15),(tip,3+(x+blade*5)%8),(root+1,15)],fill=1)
            codes=np.zeros((16,16),dtype=np.uint8)
            yy,xx=np.indices((16,16));codes[np.array(mask)>0]=np.where((yy+xx)[np.array(mask)>0]%3,6,5)
            start=len(payload);payload.extend(codes.tobytes()*8)
            scale_at=len(scales);span=.7
            for step in range(32):
                size=max(1,min(127,round(40*span/cell/(2*(step+1)))))
                scales.extend([size,size])
            records.append(dict(id=f'grass:{grass_count}',family='grass_clump',
                source_tag='generated tuft on sampled source grass ground; placement is not an original detail instance',
                position=[x+.5,y+.5,float(heights[y,x])/2+span*4/cell],plane_world_size=[span,span],
                texture_width=16,offset=start,scale_offset=scale_at))
            grass_count+=1
    if len(scales)>4096: raise ValueError('object scale metadata exceeds floor-bank tail')
    data=bytes(payload)
    for n in range(17):
        (output/f'objects-{n}.bin').write_bytes(data[n*8192:(n+1)*8192].ljust(8192,b'\0'))
    if len(data)>17*8192: raise ValueError('landmark textures exceed private ROM allocation')
    (output/'scales.bin').write_bytes(bytes(scales))
    rows=['; Source object records: x,y,z,texture bank/page,width,scale address.','OBJECT_COUNT = '+str(len(records)),'objects:']
    for item in records:
        address=0xB000+item['scale_offset'];offset=item['offset']
        rows.append('.byte '+','.join(str(v&255) for v in [*[round(c) for c in item['position']],12+offset//8192,
            0x80+(offset%8192)//256,item['texture_width'],address&255,address>>8]))
    (output/'objects.inc').write_text('\n'.join(rows)+'\n')
    contact.save(output/'landmarks.png')
    manifest=dict(format=1,source_sha256=scene.input_sha256,objects=records,omissions=omissions,generated_grass_clumps=grass_count,
        texture_sha256=hashlib.sha256(data).hexdigest(),texture_bytes=len(data),
        limitations=['8 directional object-local textures; coarse perspective scaling and octant selection',
                    'exterior base LOD; interiors and near-plane structure traversal need geometry layers',
                    'Blood Gulch source detail-object blocks are empty; decorative grass placements and silhouettes are generated on sampled source ground'])
    (output/'landmarks.json').write_text(json.dumps(manifest,indent=2)+'\n')
    scene.verify_input()
    return manifest
