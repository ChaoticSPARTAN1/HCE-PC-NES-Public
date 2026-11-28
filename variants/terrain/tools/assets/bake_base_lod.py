"""Bake private source-derived directional base views for a bounded drawing LOD.

The full native source mesh remains the geometry reference. These captures are
inputs for a future fast game path, not an integrated or qualified base fix.
"""
import argparse
import hashlib
import json
import math
from pathlib import Path
import sys
sys.dont_write_bytecode=True
sys.path.insert(0,str(Path(__file__).resolve().parent))
from visual_source import ROOT,Scene
from build_map_visuals import base_parts
import render3d
import nes
import numpy as np
from PIL import Image,ImageDraw


def base_luminance(rgba,coverage):
    """Monotonic source contrast: retain dark recesses with only three levels."""
    source=nes.srgb_to_lab(rgba[...,:3])[...,0]
    low,high=np.percentile(source[coverage],[5,95])
    # A bounded exposure range avoids amplifying nearly uniform surfaces.
    # Black and the darkest recesses stay black; geometry/alpha is unchanged.
    return np.clip((source-low)*80/max(20.,high-low),0,100)


def bake(output,angles):
    if angles not in (8,16,32,64):
        raise ValueError('direction count must be8/16/32/64')
    output.mkdir(parents=True,exist_ok=True)
    scene=Scene('bloodgulch')
    width,height,span=48,24,16.
    eye=-.275985+.9
    captures=[]
    for item in scene.landmarks:
        if 'flag_base' not in item['source_tag']:
            continue
        centre=np.array(item['position'])
        team='red' if centre[0]>70 else 'blue'
        parts=[p for p in base_parts(scene,centre) if p['material']['blend'] is None]
        if not parts:
            raise ValueError('source base structure missing')
        for distance in (12,24):
            for direction in range(angles):
                angle=direction*2*math.pi/angles
                camera=centre+np.array([distance*math.cos(angle),distance*math.sin(angle),0])
                camera[2]=eye
                result=render3d.render(parts,size=(width,height),camera=camera,
                    basis=render3d.rotation(angle+math.pi),fov=2*math.atan(span/(2*distance)),
                    ambient=.6,diffuse=.5,spec=0.)
                rgba=result['rgba'].astype(np.uint8)
                coverage=np.isfinite(result['depth'])
                if not coverage.any():
                    raise ValueError('empty directional source base')
                # World-space view plane is16x8 units, horizon through the eye.
                # A separate conservative column depth will help the game path
                # avoid painting the structure over nearer canyon walls.
                offsets=np.full(width,-128,dtype=np.int16)
                for x in range(width):
                    values=result['depth'][:,x][coverage[:,x]]
                    if len(values):
                        value=math.floor((float(values.min())-distance)*16)
                        if not -127<=value<=127:
                            raise ValueError('source column depth exceeds signedQ4 format')
                        offsets[x]=value
                captures.append(dict(team=team,distance=distance,direction=direction,
                    camera=camera.tolist(),rgba=rgba,coverage=coverage,depth=offsets.astype('i1').tobytes()))
    captures.sort(key=lambda item:(item['team'],item['distance'],item['direction']))
    # Preserve actual lit texture luminance. Colour1 is transparent; colour0 is
    # genuinely black opaque geometry, allowing dark doors and recesses.
    pair=[16,45]              # stable metal shades in both game view palettes
    levels=nes.NES_LAB[[15,*pair],0]
    palette=np.array([nes.NES[15],(0,0,0),nes.NES[pair[0]],nes.NES[pair[1]]],dtype=np.uint8)
    sheet=Image.new('RGB',(8*width*4,math.ceil(len(captures)/8)*(height*4+16)),(15,15,20))
    draw=ImageDraw.Draw(sheet)
    payload=bytearray();rows=[]
    for index,item in enumerate(captures):
        lit=base_luminance(item['rgba'],item['coverage'])
        nearest=((lit[:,:,None]-levels[None,None,:])**2).argmin(axis=2)
        codes=np.array([0,2,3],dtype=np.uint8)[nearest]
        codes[~item['coverage']]=1
        if (codes[item['coverage']]==1).any():
            raise ValueError('opaque source texels became transparent')
        packed=bytearray()
        for y in range(height):
            for x in range(0,width,4):
                packed.append(sum(int(codes[y,x+i])<<(i*2) for i in range(4)))
        # Validate all encoded pixels, including black and transparent texels.
        decoded=np.array([(packed[i//4]>>((i%4)*2))&3 for i in range(width*height)],dtype=np.uint8).reshape(height,width)
        if not np.array_equal(decoded,codes):
            raise ValueError('base colour stream round-trip mismatch')
        offset=len(payload)
        payload.extend(packed);payload.extend(item['depth'])
        rgba=np.concatenate([palette[codes],(item['coverage']*255).astype(np.uint8)[...,None]],axis=2)
        name=f'{item["team"]}-d{item["distance"]}-a{item["direction"]}'
        Image.fromarray(rgba).resize((width*4,height*4),Image.Resampling.NEAREST).save(output/(name+'.png'))
        preview=rgba[:,:,:3].copy();preview[~item['coverage']]=(38,65,85)
        sx,sy=(index%8)*width*4,(index//8)*(height*4+16)
        sheet.paste(Image.fromarray(preview).resize((width*4,height*4),Image.Resampling.NEAREST),(sx,sy))
        draw.text((sx+2,sy+height*4),name,fill='white')
        rows.append({key:item[key] for key in ('team','distance','direction','camera')}|
                    dict(offset=offset,bytes=len(packed)+width,opaque_texels=int(item['coverage'].sum())))
    data=bytes(payload)
    (output/'base-views.bin').write_bytes(data)
    sheet.save(output/'directional-views.png')
    manifest=dict(format=1,width=width,height=height,world_span=span,eye_world_z=eye,
        angles=angles,distances=[12,24],palette_pair=pair,transparent_code=1,black_code=0,
        tone_version=2,
        display_transfer='monotonic per-view Lstar contrast:5th..95th percentile to0..80; minimum range20; black preserved',
        colour_bytes=width*height//4,column_depth_bytes=width,
        source_sha256=scene.input_sha256,payload_sha256=hashlib.sha256(data).hexdigest(),
        bytes=len(data),views=rows,
        scope='source directional LOD capture only; native drawing, parallax, occlusion and game qualification pending')
    (output/'base-views.json').write_text(json.dumps(manifest,indent=2)+'\n')
    scene.verify_input()
    print(json.dumps({key:manifest[key] for key in ('angles','palette_pair','bytes','payload_sha256','scope')}))
    return manifest


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--angles',type=int,default=32)
    parser.add_argument('--output',type=Path,default=ROOT/'build/base-lod')
    args=parser.parse_args()
    bake(args.output,args.angles)
