"""Bake private source heights/texture lighting for the separate hardware probe.

The128x128 field uses the Classic Blood Gulch coordinate frame at half its cell
size. Base structures remain separate; missing samples are explicit, never
silently filled. This creates data, not a terrain ROM or finished map renderer.
"""
import argparse
import hashlib
import itertools
import json
import math
from pathlib import Path
import sys
sys.dont_write_bytecode=True
sys.path.insert(0,str(Path(__file__).resolve().parent))
from visual_source import Scene, ROOT
from build_maps import process
from map_config import MAPS
import render3d
import nes
import numpy as np
from PIL import Image


def pack3(values):
    if any(not 0<=int(value)<8 for value in values):
        raise ValueError('terrain colour is outside the three-bit format')
    result=bytearray((len(values)*3+7)//8)
    for index,value in enumerate(values):
        bit=index*3
        result[bit//8]|=(int(value)<<(bit%8))&255
        if bit%8>5:
            result[bit//8+1]|=int(value)>>(8-bit%8)
    return bytes(result)


def unpack3(data,count):
    return [((data[(i*3)//8] | (data[(i*3)//8+1]<<8
            if (i*3)//8+1<len(data) else 0)) >> ((i*3)%8))&7 for i in range(count)]


def choose_colours(rgb,water,candidates=None):
    """Fit actual lit texels, including sand within the ground material.

    Material names cannot identify the colour: one ground texture contains both
    green grass and warm paths. Water keeps its own pair when samples exist.
    This is a colour-data preview; runtime attribute selection is separate.
    """
    land=rgb[~water]
    labs=nes.srgb_to_lab(land)
    # Warm sandstone and olive vegetation are required map cues. Neutral grey
    # fits their low-resolution average numerically but erases those cues.
    candidates=candidates or [7,8,9,23,24,25,39,40,55,56,15]
    distances=np.stack([nes.lab_dist(labs,nes.NES_LAB[c]) for c in candidates],axis=1)
    count=6 if water.any() else 8
    selected=[]
    nearest=np.full(len(land),np.inf)
    for _ in range(count):
        costs=np.minimum(distances,nearest[:,None]).sum(axis=0)
        costs[selected]=np.inf
        index=int(costs.argmin())
        selected.append(index)
        nearest=np.minimum(nearest,distances[:,index])
    # Coordinate descent improves the greedy palette without changing its size.
    for _ in range(4):
        changed=False
        for slot in range(count):
            other=[value for i,value in enumerate(selected) if i!=slot]
            best_other=distances[:,other].min(axis=1)
            costs=np.minimum(distances,best_other[:,None]).sum(axis=0)
            costs[other]=np.inf
            index=int(costs.argmin())
            if costs[index]<costs[selected[slot]]-1e-7:
                selected[slot]=index
                changed=True
        if not changed:
            break
    colours=[candidates[index] for index in selected]
    # Pair related hues/shades so each eventual attribute palette is useful.
    def matching(items):
        if not items:
            yield []
        else:
            for i in range(1,len(items)):
                for tail in matching(items[1:i]+items[i+1:]):
                    yield [(items[0],items[i])]+tail
    def pair_cost(pairs):
        total=0
        for a,b in pairs:
            delta=nes.NES_LAB[a]-nes.NES_LAB[b]
            total+=.15*delta[0]**2+float(delta[1:]@delta[1:])
        return total
    pairs=min(matching(colours),key=pair_cost)
    pairs=[sorted(pair,key=lambda c:nes.NES_LAB[c,0],reverse=True) for pair in pairs]
    pairs.sort(key=lambda pair:tuple(pair))
    if water.any():
        pairs.append(choose_pair(rgb[water],(1,12,17,28,33,44,49,60),(33,17)))
    return pairs


def choose_pair(rgb,candidates,fallback):
    if not len(rgb):
        return fallback
    # Weight actual source colour/shading distribution, not an invented flat hue.
    labs=nes.srgb_to_lab(rgb)
    best=None
    for pair in itertools.combinations(candidates,2):
        distance=np.minimum(*(nes.lab_dist(labs,nes.NES_LAB[colour]) for colour in pair))
        score=float(distance.mean())
        if best is None or score<best[0]:
            best=score,pair
    return sorted(best[1],key=lambda colour:nes.NES_LAB[colour,0],reverse=True)


def bake(output,cfg=None):
    output=Path(output)
    output.mkdir(parents=True,exist_ok=True)
    cfg=cfg or MAPS[10]
    result=process(cfg)          # analysis only: never emit/replace Classic maps
    frame=result['frame']
    if frame.rot!=0 or result['W']!=64 or result['H']>64:
        raise ValueError('terrain probe requires an unrotated 64-cell frame')
    r0,c0=result['crop']
    lat=result['lat']
    cell=cfg['cell']/2
    x0=lat.x0+(c0-result['off']*result['k'])*lat.h
    y0=lat.y0+(frame.H0-r0)*lat.h
    scene=Scene(cfg['cache'])
    minimum=min(part['xyz'][:,2].min() for part in scene.parts)
    z0=math.floor(minimum*16/cell)*cell/16
    height=np.full((128,128),-np.inf)
    rgb=np.zeros((128,128,3),dtype=float)
    family=np.zeros((128,128),dtype=np.uint8)
    owner=np.full((128,128),-1,dtype=np.int16)
    excluded=[]
    for index,part in enumerate(scene.parts):
        name=part['material']['name'].lower()
        if part['material']['blend'] is not None and not scene.materials[index]['water'] or (cfg['cache']=='bloodgulch' and any(word in name for word in
                ('metal','cap_ramp','bloodgulch light','greenlight','teleporter'))):
            excluded.append(index)
            continue
        group=2 if scene.materials[index]['water'] else 0 if any(word in name for word in ('ground','grass','sand')) else 1
        if group==2 and part['material']['image'] is None:
            # Transparent water often starts with a null reflection stage.
            # Select its first real source texture rather than sampling null.
            tag=scene.ctx.tag(scene.materials[index]['group'],part['material']['name'])
            kind={'schi':'ShaderTransparentChicago','scex':'ShaderTransparentChicagoExtended','sotr':'ShaderTransparentGeneric'}.get(tag.group_name)
            if kind:
                ff=scene.ctx.fields(kind);mk='ShaderTransparentGenericMap' if tag.group_name=='sotr' else 'ShaderTransparentChicagoMap'
                mf=scene.ctx.fields(mk)
                for address in scene.ctx.block(tag.address+ff['maps' if 'maps' in ff else '4 stage maps'],mk,16):
                    image,bitmap=render3d._bitmap(scene.ctx,address+mf['map'])
                    if image is not None:
                        part['material']=dict(part['material'],image=image,bitmap=bitmap)
                        break
        for indices in part['tris']:
            points=part['xyz'][indices]
            gx=(points[:,0]-x0)/cell-.5
            gy=(y0-points[:,1])/cell-.5
            lo=np.maximum(0,np.floor([gx.min(),gy.min()]).astype(int))
            hi=np.minimum(127,np.ceil([gx.max(),gy.max()]).astype(int))
            if np.any(lo>hi):
                continue
            xx,yy=np.meshgrid(np.arange(lo[0],hi[0]+1),np.arange(lo[1],hi[1]+1))
            determinant=(gy[1]-gy[2])*(gx[0]-gx[2])+(gx[2]-gx[1])*(gy[0]-gy[2])
            if abs(determinant)<1e-10:
                continue
            a=((gy[1]-gy[2])*(xx-gx[2])+(gx[2]-gx[1])*(yy-gy[2]))/determinant
            b=((gy[2]-gy[0])*(xx-gx[2])+(gx[0]-gx[2])*(yy-gy[2]))/determinant
            weights=np.stack((a,b,1-a-b),axis=-1)
            z=weights@points[:,2]
            choose=(weights.min(axis=-1)>=-1e-8)&(z>height[yy,xx])
            if not choose.any():
                continue
            w=weights[choose]
            uv=w@part['uv'][indices]
            uv=uv*part['material']['scale']+part['material']['offset']
            tex=part['material']['image']
            colour=(render3d.sample(tex,uv)[...,:3].astype(float) if tex is not None else
                    np.broadcast_to(nes.NES[cfg['pal'][4]],(len(w),3)).copy())
            if part['source_lightmap'] is not None:
                light=render3d.sample(part['source_lightmap'],w@part['light_uv'][indices],clamp=True)[...,:3]/255
            else:
                light=w@part['source_rgb'][indices]
            x,y=xx[choose],yy[choose]
            height[y,x]=z[choose]
            rgb[y,x]=np.clip(colour*light,0,255)
            family[y,x]=group
            owner[y,x]=index
    valid=np.isfinite(height)
    if valid.sum()<128*128//4:
        raise ValueError('too few actual terrain samples')
    encoded=np.full((128,128),65535,dtype='<u2')
    values=np.rint((height[valid]-z0)*16/cell)
    if values.min()<0 or values.max()>=65535:
        raise ValueError('terrain height range exceeds bounded format')
    encoded[valid]=values.astype(np.uint16)
    error=np.abs(z0+encoded[valid]*cell/16-height[valid])
    if error.max()>cell/32+1e-9:
        raise ValueError('source height quantisation exceeds half a unit')
    candidates=None if cfg['cache']=='bloodgulch' else [c for c in range(64) if c%16<13]+[15]
    pairs=choose_colours(rgb[valid],family[valid]==2,candidates)
    colours=np.zeros((128,128),dtype=np.uint8)
    labs=nes.srgb_to_lab(rgb)
    for is_water in (False,True):
        take=valid&((family==2)==is_water)
        if not take.any():
            continue
        allowed=[(i*2+j,colour) for i,pair in enumerate(pairs) for j,colour in enumerate(pair)
                 if not (valid&(family==2)).any() or (i==3)==is_water]
        distances=np.stack([nes.lab_dist(labs[take],nes.NES_LAB[colour]) for _,colour in allowed],axis=-1)
        colours[take]=np.array([index for index,_ in allowed])[distances.argmin(axis=-1)]
    # Collision-selected floor is separate from topmost exterior terrain height.
    selected=frame.arr(result['selz'])
    floors=np.full((64,64),255,dtype=np.uint8)
    for y in range(result['H']):
        for x in range(result['W']):
            fy=r0+y*result['k'];fx=c0+(x-result['off'])*result['k']
            if fy>=selected.shape[0] or fx>=selected.shape[1] or fy+result['k']<=0 or fx+result['k']<=0:
                continue
            block=selected[max(0,fy):min(selected.shape[0],fy+result['k']),
                           max(0,fx):min(selected.shape[1],fx+result['k'])]
            finite=block[np.isfinite(block)]
            if len(finite):
                value=round((float(np.median(finite))-z0)*16/cell)
                if 0<=value<255:
                    floors[y,x]=value
    blobs={'terrain_heights.bin':encoded.tobytes(),'terrain_colours.bin':pack3(colours.reshape(-1)),
           'terrain_floors.bin':floors.tobytes(),'terrain_rgb.bin':np.clip(rgb,0,255).astype(np.uint8).tobytes(),
           'terrain-family.bin':family.tobytes()}
    if unpack3(blobs['terrain_colours.bin'],128*128)!=colours.reshape(-1).tolist():
        raise ValueError('packed terrain colour round trip differs')
    for name,data in blobs.items():
        (output/name).write_bytes(data)
    landmarks=[]
    for item in scene.landmarks:
        landmarks.append(dict(item,field_position=[(item['position'][0]-x0)/cell,
             (y0-item['position'][1])/cell,(item['position'][2]-z0)*16/cell]))
    manifest=dict(format=1,map=cfg['cache'],size=[128,128],height_scale=16/cell,
        origin=[x0,y0,z0],cell=cell,classic_grid=[result['W'],result['H']],
        source_sha256=scene.input_sha256,valid_samples=int(valid.sum()),missing_samples=int((~valid).sum()),
        height_error_max=float(error.max()),water_samples=int((valid&(family==2)).sum()),
        sky=cfg['pal'][0],palette_pairs=pairs,excluded_materials=excluded,landmarks=landmarks,
        blobs={name:dict(bytes=len(data),sha256=hashlib.sha256(data).hexdigest()) for name,data in blobs.items()},
        scope='source height/texture/lightmap data; static water texture, reflection/animation omitted')
    (output/'terrain-manifest.json').write_text(json.dumps(manifest,indent=2)+'\n')
    preview=ROOT/'build/previews/terrain-probe'
    preview.mkdir(parents=True,exist_ok=True)
    source=np.where(valid[...,None],rgb,0).astype(np.uint8)
    quant=np.array([nes.NES[colour] for pair in pairs for colour in pair])[colours].astype(np.uint8)
    quant[~valid]=0
    Image.fromarray(source).resize((512,512),Image.Resampling.NEAREST).save(preview/'source-shading.png')
    Image.fromarray(quant).resize((512,512),Image.Resampling.NEAREST).save(preview/'nes-shading.png')
    scene.verify_input()
    print(json.dumps({key:manifest[key] for key in ('valid_samples','missing_samples','height_error_max','water_samples','palette_pairs')}))
    return manifest


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output',type=Path,default=ROOT/'build/terrain-smoke')
    bake(parser.parse_args().output)
