"""Extract source base floor/ceiling/roof columns for the native structure layer.

This is spatial geometry data, not a set of camera frames. The first format is
an offline prototype; it must not be described as native structure rendering.
"""
import sys
sys.dont_write_bytecode=True
from pathlib import Path
import argparse,hashlib,json,math
sys.path.insert(0,str(Path(__file__).resolve().parent))
from visual_source import Scene
from build_map_visuals import base_parts
from bake_terrain_probe import ROOT
import numpy as np
import render3d,nes
from PIL import Image,ImageDraw


def encode_rows(array):
    rows=[];payload=bytearray()
    for row in array:
        rows.append(len(payload));x=0
        while x<len(row):
            end=x+1
            while end<len(row) and np.array_equal(row[x],row[end]) and end-x<255:end+=1
            payload.append(end-x);payload.extend(row[x].tobytes());x=end
    return rows,bytes(payload)


def decode_rows(rows,payload,width):
    output=[]
    for start in rows:
        row=[];offset=start
        while len(row)<width:
            count=payload[offset];record=payload[offset+1:offset+7];offset+=7
            assert count>0 and len(row)+count<=width
            row.extend([list(record)]*count)
        output.append(row)
    return np.array(output,dtype=np.uint8)


def span_rows(records):
    """RLE variable-length columns: run, span count, then lo/hi/under/top."""
    offsets=[];payload=bytearray()
    for row in records:
        offsets.append(len(payload));x=0
        while x<len(row):
            end=x+1
            while end<len(row) and row[end]==row[x] and end-x<255:end+=1
            payload.append(end-x);payload.extend(row[x]);x=end
    decoded=[]
    for start,row in zip(offsets,records):
        cursor=start;found=[]
        while len(found)<len(row):
            run,count=payload[cursor:cursor+2];cursor+=2
            record=bytes([count])+bytes(payload[cursor:cursor+count*4]);cursor+=count*4
            found.extend([record]*run)
        assert found==row
        decoded.append(found)
    return offsets,bytes(payload)


def sample_colour(part,indices,weights,team):
    uv=weights@part['uv'][indices]
    uv=uv*part['material']['scale']+part['material']['offset']
    texture=part['material']['image']
    colour=render3d.sample(texture,uv)[...,:3].astype(float) if texture is not None else np.full((1,3),160.)
    if part['source_lightmap'] is not None:
        light=render3d.sample(part['source_lightmap'],weights@part['light_uv'][indices],clamp=True)[...,:3]/255
    else:light=weights@part['source_rgb'][indices]
    rgb=np.clip(colour*light,0,255)
    lab=nes.srgb_to_lab(rgb)[0]
    if lab[0]<10:return 1
    if np.linalg.norm(lab[1:])>22 and lab[0]>18:return 8 if team=='red' else 9
    return 7 if team=='red' else 10


def bake(output):
    output=Path(output);output.mkdir(parents=True,exist_ok=True)
    terrain=json.loads((ROOT/'build/terrain-walk/source/terrain-manifest.json').read_text())
    scene=Scene('bloodgulch');assert terrain['source_sha256']==scene.input_sha256
    x0,y0,z0=terrain['origin'];field_cell=terrain['cell'];spacing=field_cell/4
    biped=scene.ctx.tag('bipd',r'characters\cyborg_mp\cyborg_mp')
    camera_height=scene.ctx.f32(biped.address+scene.ctx.fields('Biped')['standing camera height'])
    eye_height=round(camera_height*8/field_cell)
    bases=[];images=[]
    for item in scene.landmarks:
        if 'flag_base' not in item['source_tag']:continue
        centre=np.array(item['position']);team='red' if centre[0]>70 else 'blue'
        parts=[p for p in base_parts(scene,centre) if p['material']['blend'] is None]
        points=np.concatenate([p['xyz'][p['tris']].reshape(-1,3) for p in parts])
        lo=np.array([(points[:,0].min()-x0)/spacing,(y0-points[:,1].max())/spacing])
        hi=np.array([(points[:,0].max()-x0)/spacing,(y0-points[:,1].min())/spacing])
        origin=np.floor(lo).astype(int);size=np.ceil(hi).astype(int)-origin
        width,height=map(int,size);hits=[[[] for _ in range(width)] for _ in range(height)]
        source_triangles=0
        for pi,part in enumerate(parts):
            for ti,indices in enumerate(part['tris']):
                source_triangles+=1;triangle=part['xyz'][indices]
                normal=float(part['normals'][indices,2].mean())
                if abs(normal)<.05:continue
                xy=np.column_stack(((triangle[:,0]-x0)/spacing-origin[0]-.5,
                                    (y0-triangle[:,1])/spacing-origin[1]-.5))
                lower=np.maximum(0,np.floor(xy.min(axis=0)).astype(int))
                upper=np.minimum(size-1,np.ceil(xy.max(axis=0)).astype(int))
                if (lower>upper).any():continue
                a,b,c=xy
                determinant=(b[1]-c[1])*(a[0]-c[0])+(c[0]-b[0])*(a[1]-c[1])
                if abs(determinant)<1e-9:continue
                for gy in range(lower[1],upper[1]+1):
                    for gx in range(lower[0],upper[0]+1):
                        w0=((b[1]-c[1])*(gx-c[0])+(c[0]-b[0])*(gy-c[1]))/determinant
                        w1=((c[1]-a[1])*(gx-c[0])+(a[0]-c[0])*(gy-c[1]))/determinant
                        weights=np.array([w0,w1,1-w0-w1])
                        if weights.min() < -1e-8:continue
                        z=float(weights@triangle[:,2])
                        colour=sample_colour(part,indices,weights[None,:],team)
                        hits[gy][gx].append((z,normal,colour,pi,ti))
        columns=np.full((height,width,6),255,dtype=np.uint8)
        all_spans=[[bytes([0]) for _ in range(width)] for _ in range(height)]
        span_count=unclosed_columns=0;maximum_spans=0
        room_columns=solid_columns=complex_columns=0;max_error=0.
        for gy,row in enumerate(hits):
            for gx,column in enumerate(row):
                unique=[]
                for hit in sorted(column):
                    if unique and abs(hit[0]-unique[-1][0])<1e-5 and (hit[1]>0)==(unique[-1][1]>0):continue
                    unique.append(hit)
                # Retain every finite solid interval, including extra stacked slabs.
                # Upward faces close a solid; downward faces open one above a gap.
                spans=[];inside=bool(unique and unique[0][1]>0);bottom=(0.,1)
                for hit in unique:
                    encoded=round((hit[0]-z0)*8/field_cell)
                    assert 0<=encoded<255
                    if hit[1]<0 and not inside:bottom=(encoded,hit[2]);inside=True
                    elif hit[1]>0 and inside:
                        spans.append([int(bottom[0]),encoded,bottom[1],hit[2]]);inside=False
                if inside:unclosed_columns+=1
                all_spans[gy][gx]=bytes([len(spans),*(v for span in spans for v in span)])
                span_count+=len(spans);maximum_spans=max(maximum_spans,len(spans))
                upward=[h for h in unique if h[1]>0]
                if not upward:continue
                floor=upward[0]
                ceilings=[h for h in unique if h[1]<0 and h[0]>floor[0]+1e-4]
                roof=None;ceiling=None
                if ceilings:
                    ceiling=ceilings[0]
                    roof=next((h for h in upward if h[0]>ceiling[0]+1e-4),None)
                if len(upward)>2 or len(ceilings)>1:complex_columns+=1
                surfaces=[floor,ceiling if roof else None,roof]
                for slot,surface in enumerate(surfaces):
                    if surface is None:continue
                    encoded=round((surface[0]-z0)*8/field_cell)
                    assert 0<=encoded<255,(team,gx,gy,surface)
                    columns[gy,gx,slot]=encoded;columns[gy,gx,slot+3]=surface[2]
                    max_error=max(max_error,abs(z0+encoded*field_cell/8-surface[0]))
                solid_columns+=1
                if roof is not None:
                    assert columns[gy,gx,0]<=columns[gy,gx,1]<=columns[gy,gx,2]
                    if int(columns[gy,gx,1])-int(columns[gy,gx,0])>eye_height:room_columns+=1
        rows,payload=encode_rows(columns)
        assert np.array_equal(decode_rows(rows,payload,width),columns)
        assert room_columns>0 and max_error<=field_cell/16+1e-8
        (output/(team+'-columns.bin')).write_bytes(columns.tobytes())
        (output/(team+'-rows.bin')).write_bytes(np.array(rows,dtype='<u2').tobytes())
        (output/(team+'-rle.bin')).write_bytes(payload)
        span_offsets,span_payload=span_rows(all_spans)
        assert not unclosed_columns,'source column ends in an unclosed upper solid'
        (output/(team+'-span-rows.bin')).write_bytes(np.array(span_offsets,dtype='<u2').tobytes())
        (output/(team+'-spans-rle.bin')).write_bytes(span_payload)
        picture=np.zeros((height,width,3),dtype=np.uint8)
        picture[columns[:,:,0]!=255]=(90,90,90)
        picture[columns[:,:,1]!=255]=(30,170,220)
        picture[(columns[:,:,0]!=255)&(columns[:,:,1]==255)]=(190,100,60)
        image=Image.fromarray(picture).resize((width*8,height*8),Image.Resampling.NEAREST)
        image.save(output/(team+'-occupancy.png'));images.append((team,image))
        bases.append(dict(team=team,quarter_field_origin=origin.tolist(),size=[width,height],
            field_spacing=.25,source_world_spacing=spacing,source_triangles=source_triangles,
            solid_columns=solid_columns,room_columns=room_columns,complex_columns=complex_columns,
            raw_bytes=columns.nbytes,rle_bytes=len(payload)+len(rows)*2,
            variable_span_bytes=len(span_payload)+len(span_offsets)*2,solid_spans=span_count,
            maximum_spans_per_column=maximum_spans,unclosed_columns=unclosed_columns,
            span_payload_sha256=hashlib.sha256(span_payload).hexdigest(),
            max_height_error_world=max_error,payload_sha256=hashlib.sha256(payload).hexdigest()))
    manifest=dict(format=2,map='bloodgulch',source_sha256=scene.input_sha256,bases=bases,
        fields=['floor_top','ceiling_bottom','roof_top','floor_colour','ceiling_colour','roof_colour'],
        standing_camera_source_world=camera_height,eye_height_quantized=eye_height,
        sentinel=255,acceptance_scope='source extraction; native rendering and collision acceptance recorded separately',
        span_encoding='per row: run count, solid span count, [bottom,top,underside colour,topside colour] per span',
        limitations=['spatial column approximation; vertical-face appearance inferred from solid intervals',
                     'fixed six-byte columns are diagnostic; variable-span payload retains all finite stacked intervals',
                     'not a native rendering or collision acceptance result'])
    (output/'structures.json').write_text(json.dumps(manifest,indent=2)+'\n')
    scene.verify_input();print(json.dumps(manifest,indent=2))


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--output',type=Path,default=ROOT/'build/terrain-game/structures')
    bake(parser.parse_args().output)
