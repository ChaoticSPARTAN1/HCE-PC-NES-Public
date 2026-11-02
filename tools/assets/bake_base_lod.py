"""Bake directional structure views from each map's reviewed source geometry.

Generated images/data remain local. A new map's source recipe and silhouette
checks precede its runtime integration; the main Blood Gulch payload stays pinned.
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
from base_visual_profiles import PROFILES,source_structures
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


def filtered_capture(result,width,height,samples):
    """Area-filter source colour, with conservative depth and explicit coverage.

    Sky/transparent samples never darken a wall. Linear-light averaging removes
    subpixel texture speckling without changing source geometry or lightmaps.
    """
    mask=np.isfinite(result['depth'])
    blocks=(height,samples,width,samples)
    counts=mask.reshape(blocks).sum((1,3))
    coverage=counts>=samples*samples/2
    rgb=result['rgba'][...,:3]/255.
    linear=np.where(rgb<=.04045,rgb/12.92,((rgb+.055)/1.055)**2.4)
    sums=(linear*mask[...,None]).reshape((*blocks,3)).sum((1,3))
    average=sums/np.maximum(1,counts)[...,None]
    srgb=np.where(average<=.0031308,average*12.92,1.055*average**(1/2.4)-.055)
    rgba=np.concatenate((np.clip(srgb*255,0,255),(coverage*255)[...,None]),axis=2).astype(np.uint8)
    depth=result['depth'].reshape(blocks).min((1,3))
    depth[~coverage]=np.inf
    return dict(rgba=rgba,coverage=coverage,depth=depth)


def fit_capture_plane(points,camera,basis,distance,width,height,minimum_span):
    """Fit perspective-projected source vertices with a full transparent pixel rim.

    Keep the original span when it fits. Integer row offsets preserve the same
    sampling grid whenever a vertical crop shift alone recovers the roof.
    """
    xyz=render3d.to_camera(points,camera,basis)
    if xyz[:,2].min()<=0:
        raise ValueError('capture camera intersects its source structure')
    x=xyz[:,0]/xyz[:,2]*distance
    z=-xyz[:,1]/xyz[:,2]*distance
    for step in range(math.ceil(minimum_span*4),math.ceil(minimum_span*8)+1):
        span=step/4
        pixel=span/width
        half_height=span*height/(2*width)
        low=math.ceil((float(z.max())-half_height+pixel)/pixel-1e-9)
        high=math.floor((float(z.min())+half_height-pixel)/pixel+1e-9)
        if low<=high and float(np.abs(x).max())<=span/2-pixel:
            row_offset=min(max(0,low),high)
            return dict(span=span,vertical_offset=row_offset*pixel,row_offset=row_offset,
                projected_bounds=[float(x.min()),float(x.max()),float(z.min()),float(z.max())])
    raise ValueError('source structure cannot fit the bounded capture plane')


# Intentional candidate, not a new baseline. Parameters are fixed across all
# directions, distances and teams of a map; never fit exposure to a single view.
ARCHITECTURAL = {
    'bloodgulch': dict(black=5., white=55., exponent=.8),
    'beavercreek': dict(black=3., white=40., exponent=.8),
}


def capture_material_ids(result,width,height,samples):
    """Dominant *visible* source material, without changing filtered coverage.

    Resolve ties in sample order, not by an arbitrary material number. IDs are
    guides only: the original renderer/filter owns colour, coverage and depth.
    """
    if samples == 1:
        return result['ids'].copy()
    ids=result['ids'].reshape(height,samples,width,samples).transpose(0,2,1,3).reshape(height,width,-1)
    valid=np.isfinite(result['depth']).reshape(height,samples,width,samples).transpose(0,2,1,3).reshape(height,width,-1)
    counts=((ids[...,None]==ids[...,None,:]) & valid[...,None,:]).sum(-1)
    counts[~valid]=-1
    return np.take_along_axis(ids,counts.argmax(-1)[...,None],axis=-1)[...,0]


def architectural_luminance(rgba,coverage,depth,materials,pixel_world,map_name):
    """Source-only bilateral plane cleanup before fixed three-level quantization.

    Do not draw outlines or manufacture a door. A 5x5 tent kernel only mixes
    covered samples of the same source material, within a bounded depth step.
    The range kernel protects source shadow/recess boundaries; 25% unfiltered
    luminance retains texture/lightmap relief. No component-wide flat fills,
    random dithering, silhouette edits or view-specific exposure are used.
    """
    source=nes.srgb_to_lab(rgba[...,:3])[...,0]
    h,w=coverage.shape
    padded=np.pad(source,2,mode='edge')
    masks=np.pad(coverage,2)
    ids=np.pad(materials,2,constant_values=-1)
    depths=np.pad(depth,2,constant_values=np.inf)
    total=np.zeros((h,w));weight=np.zeros((h,w))
    safe_depth=np.where(coverage,depth,0.)
    for dy in range(-2,3):
        for dx in range(-2,3):
            sl=(slice(2+dy,2+dy+h),slice(2+dx,2+dx+w))
            value=padded[sl]
            keep=coverage & masks[sl] & (ids[sl]==materials)
            keep &= np.abs(depths[sl]-safe_depth)<=max(.35,2*pixel_world)
            kernel=(3-abs(dx))*(3-abs(dy))*np.exp(-.5*((value-source)/7.)**2)*keep
            total+=value*kernel;weight+=kernel
    smooth=total/np.maximum(weight,1e-12)
    cleaned=.25*source+.75*smooth
    tone=ARCHITECTURAL[map_name]
    return 90*np.clip((cleaned-tone['black'])/(tone['white']-tone['black']),0,1)**tone['exponent']


def validate_art_output(output):
    """Keep opt-in derived media in a dedicated local build directory.

    Resolve aliases/parent traversal before checking containment. Do not treat a
    redirected build directory as permission to emit assets into source trees.
    This is an accidental-output guard, not protection against filesystem races.
    Legacy entry points retain their existing output behavior.
    """
    destination = Path(output).resolve()
    build = ROOT.resolve()/'build'
    if build not in destination.parents:
        raise ValueError('candidate output requires a dedicated local build subdirectory')
    for name in ('base-lod', 'base-lod-fit', 'base-lod-game', 'base-lod-fit-game',
                 'bases-lod-test', 'bases-lod-fit-test'):
        reserved = (build/name).resolve()
        if destination == reserved or reserved in destination.parents:
            raise ValueError('candidate output must not modify a legacy cache/build')


def bake(output,angles,map_name='bloodgulch',fit_projection=False,style='legacy',capture_observer=None):
    """Bake local inputs; an optional observer receives unmodified source buffers.

    The observer is for independent offline regressions and is not serialized.
    Architectural output requires a separate directory, even for fitted captures.
    """
    if style not in ('legacy','architectural'):
        raise ValueError('unknown base capture style')
    if style != 'legacy':
        validate_art_output(output)
    if (output/'base-views.json').is_file():
        previous=json.loads((output/'base-views.json').read_text())
        if previous.get('capture_style','legacy')!=style:
            raise ValueError('capture style must not replace an existing legacy or other-style capture')
    if angles not in (8,16,32,64):
        raise ValueError('direction count must be8/16/32/64')
    if map_name!='bloodgulch' and output.resolve()==(ROOT/'build/base-lod').resolve():
        raise ValueError('another map must not replace the main Blood Gulch input')
    if fit_projection and output.resolve()==(ROOT/'build/base-lod').resolve():
        raise ValueError('fitted captures need a separate output from the legacy input')
    output.mkdir(parents=True,exist_ok=True)
    scene=Scene(map_name)
    profile,structures=source_structures(scene)
    width,height,span=profile.get('width',48),profile.get('height',24),profile['span']
    samples=profile.get('samples',1)
    if width%4 or samples not in (1,2,4,8):
        raise ValueError('invalid structure capture resolution')
    captures=[]
    for structure in structures:
        centre=structure['centre'];team=structure['team'];parts=structure['parts']
        points=np.concatenate([p['xyz'][p['tris']].reshape(-1,3) for p in parts])
        eye=structure['eye']
        for distance in profile['distances']:
            for direction in range(angles):
                angle=direction*2*math.pi/angles
                camera=centre+np.array([distance*math.cos(angle),distance*math.sin(angle),0])
                camera[2]=eye
                basis=render3d.rotation(angle+math.pi)
                plane=(fit_capture_plane(points,camera,basis,distance,width,height,span)
                       if fit_projection else dict(span=span,vertical_offset=0.,row_offset=0))
                padding=abs(plane['row_offset'])
                result=render3d.render(parts,size=(width*samples,(height+2*padding)*samples),camera=camera,
                    basis=basis,fov=2*math.atan(plane['span']/(2*distance)),
                    ambient=.6,diffuse=.5,spec=0.)
                if padding:
                    start=(padding-plane['row_offset'])*samples
                    result={key:value[start:start+height*samples].copy() for key,value in result.items()}
                materials=(capture_material_ids(result,width,height,samples)
                           if style=='architectural' else None)
                if samples>1:
                    result=filtered_capture(result,width,height,samples)
                rgba=result['rgba'].astype(np.uint8)
                coverage=np.isfinite(result['depth'])
                if not coverage.any():
                    raise ValueError('empty directional source base')
                edge=np.zeros_like(coverage);edge[[0,-1],:]=True;edge[:,[0,-1]]=True
                edge_pixels=int((edge & coverage).sum())
                if edge_pixels and (fit_projection or profile['clip_policy']=='reject'):
                    raise ValueError(f'source structure reaches capture edge: {team}/{distance}/{direction}')
                # World-space view plane uses this map's span, horizon through the eye.
                # A separate conservative column depth will help the game path
                # avoid painting the structure over nearer canyon walls.
                offsets=np.full(width,-128,dtype=np.int16)
                for x in range(width):
                    values=result['depth'][:,x][coverage[:,x]]
                    if len(values):
                        value=math.floor((float(values.min())-distance)*(1<<profile['depth_fraction_bits']))
                        if not -127<=value<=127:
                            raise ValueError('source column depth exceeds the selected signed-depth format')
                        offsets[x]=value
                captures.append(dict(team=team,distance=distance,direction=direction,
                    camera=camera.tolist(),edge_pixels=edge_pixels,rgba=rgba,coverage=coverage,
                    capture_span=plane['span'],capture_vertical_offset=plane['vertical_offset'],
                    capture_row_offset=plane['row_offset'],depth=offsets.astype('i1').tobytes(),
                    source_depth=result['depth'],materials=materials))
    captures.sort(key=lambda item:(item['team'],item['distance'],item['direction']))
    # Preserve actual lit texture luminance. Colour1 is transparent; colour0 is
    # genuinely black opaque geometry, allowing dark doors and recesses.
    pair=list(profile['palette_pair'])              # stable metal shades in both game view palettes
    levels=nes.NES_LAB[[15,*pair],0]
    palette=np.array([nes.NES[15],(0,0,0),nes.NES[pair[0]],nes.NES[pair[1]]],dtype=np.uint8)
    preview_scale=2 if width>48 else 4
    sheet=Image.new('RGB',(8*width*preview_scale,math.ceil(len(captures)/8)*(height*preview_scale+16)),(15,15,20))
    draw=ImageDraw.Draw(sheet)
    payload=bytearray();rows=[]
    for index,item in enumerate(captures):
        if style=='architectural':
            lit=architectural_luminance(item['rgba'],item['coverage'],item['source_depth'],
                item['materials'],item['capture_span']/width,map_name)
        elif profile.get('tone_version',2)==3:
            # Fixed map exposure avoids a new contrast stretch at every angle.
            # Keep source shadow/door recesses, but filter texture-scale noise.
            source=nes.srgb_to_lab(item['rgba'][...,:3])[...,0]
            lit=90*np.clip((source-3)/33,0,1)**.8
        else:
            lit=base_luminance(item['rgba'],item['coverage'])
        nearest=((lit[:,:,None]-levels[None,None,:])**2).argmin(axis=2)
        codes=np.array([0,2,3],dtype=np.uint8)[nearest]
        codes[~item['coverage']]=1
        if (codes[item['coverage']]==1).any():
            raise ValueError('opaque source texels became transparent')
        if capture_observer is not None:
            capture_observer(item,codes,lit)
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
        # Shared neutral concrete/metal, including architectural previews. Code2
        # ($10) is LIGHTER than code3 ($2D); code0 remains opaque black. Team
        # identity belongs in labels/existing flag markers, not painted walls.
        rgba=np.concatenate([palette[codes],(item['coverage']*255).astype(np.uint8)[...,None]],axis=2)
        name=f'{item["team"]}-d{item["distance"]}-a{item["direction"]}'
        Image.fromarray(rgba).resize((width*preview_scale,height*preview_scale),Image.Resampling.NEAREST).save(output/(name+'.png'))
        preview=rgba[:,:,:3].copy();preview[~item['coverage']]=(38,65,85)
        sx,sy=(index%8)*width*preview_scale,(index//8)*(height*preview_scale+16)
        sheet.paste(Image.fromarray(preview).resize((width*preview_scale,height*preview_scale),Image.Resampling.NEAREST),(sx,sy))
        draw.text((sx+2,sy+height*preview_scale),name,fill='white')
        rows.append({key:item[key] for key in ('team','distance','direction','camera','edge_pixels',
                    'capture_span','capture_vertical_offset','capture_row_offset')}|
                    dict(offset=offset,bytes=len(packed)+width,opaque_texels=int(item['coverage'].sum())))
    data=bytes(payload)
    (output/'base-views.bin').write_bytes(data)
    sheet.save(output/'directional-views.png')
    manifest=dict(format=2,map=map_name,profile_version=profile['version'],
        width=width,height=height,world_span=span,world_height=span*height/width,
        depth_fraction_bits=profile['depth_fraction_bits'],minimum_distance=profile['minimum_distance'],
        eye_world_z=profile.get('eye_world_z'),
        angles=angles,distances=list(profile['distances']),palette_pair=pair,transparent_code=1,black_code=0,
        tone_version=profile.get('tone_version',2),samples_per_axis=samples,
        fitted_projection=fit_projection,clip_policy='reject' if fit_projection else profile['clip_policy'],
        edge_touched_views=sum(v['edge_pixels']>0 for v in captures),
        display_transfer=('fixed map Lstar3..36 to0..90, exponent0.8; covered linear-light area filter'
            if profile.get('tone_version',2)==3 else
            'monotonic per-view Lstar contrast:5th..95th percentile to0..80; minimum range20; black preserved'),
        colour_bytes=width*height//4,column_depth_bytes=width,
        source_sha256=scene.input_sha256,payload_sha256=hashlib.sha256(data).hexdigest(),
        bytes=len(data),views=rows,
        structures=[dict(team=b['team'],marker_id=b['marker_id'],
            source_anchor=b['anchor'].tolist(),source_pivot=b['centre'].tolist(),
            eye_world_z=b['eye'],bounds=b['bounds'],radius=b['radius'],
            source_geometry_sha256=b['source_geometry_sha256'],materials=b['materials']) for b in structures],
        scope='source directional LOD capture only; native drawing, parallax, occlusion and game qualification pending')
    if style=='architectural':
        from base_visual_profiles import layout_relationship
        manifest.update(capture_style=style,style_version=2,
            runtime_palette_codes=[15,15,*pair],
            quantization_reference=list(map(float,levels)),
            fixed_exposure=ARCHITECTURAL[map_name],
            preview_palette_mode='shared-neutral-concrete',
            preview_palette_by_team={b['team']:[15,None,*pair] for b in structures},
            team_identity='review labels and existing runtime flag markers; no body tint or invented icons',
            display_transfer='material/depth/range-guided 5x5 tent, 25% source detail; fixed map Lstar transfer; shared nearest-level thresholds',
            layout_relationship=layout_relationship(map_name,structures),
            scope='opt-in local neutral art candidate only; shared palette is not ROM/world-transform or hardware qualification; no ROM integration or acceptance')
    (output/'base-views.json').write_text(json.dumps(manifest,indent=2)+'\n')
    scene.verify_input()
    print(json.dumps({key:manifest[key] for key in ('angles','palette_pair','bytes','payload_sha256','scope')}))
    return manifest


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--map',choices=sorted(PROFILES),default='bloodgulch')
    parser.add_argument('--angles',type=int,default=32)
    parser.add_argument('--output',type=Path)
    parser.add_argument('--fit-projection',action='store_true')
    parser.add_argument('--style',choices=('legacy','architectural'),default='legacy')
    args=parser.parse_args()
    output=args.output or (ROOT/'build'/('base-lod-architectural-v2' +
                          ('-fit' if args.fit_projection else '') + f'-{args.angles}')/args.map
                          if args.style!='legacy' and args.map!='bloodgulch' else
                          ROOT/'build'/('base-lod-architectural-v2' +
                          ('-fit' if args.fit_projection else '') + f'-{args.angles}')
                          if args.style!='legacy' else
                          ROOT/'build/base-lod-fit' if args.fit_projection else
                          ROOT/'build/base-lod' if args.map=='bloodgulch' else ROOT/'build/base-lod-flex'/args.map)
    bake(output,args.angles,args.map,args.fit_projection,args.style)
