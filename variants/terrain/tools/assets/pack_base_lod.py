"""Pack private directional base views in a distinct verified native LOD format."""
import argparse
import hashlib
import json
import math
from pathlib import Path
import struct
import sys
sys.dont_write_bytecode=True
sys.path.insert(0,str(Path(__file__).resolve().parent))
from bake_base_lod import bake
from visual_source import ROOT,Scene
from build_maps import process
from map_config import MAPS
from build_map_visuals import base_parts


def pack(output):
    output.mkdir(parents=True,exist_ok=True)
    source=ROOT/'build/base-lod'
    if not (source/'base-views.json').exists():
        bake(source,32)
    manifest=json.loads((source/'base-views.json').read_text())
    if manifest.get('tone_version')!=2:
        manifest=bake(source,32)
    data=(source/'base-views.bin').read_bytes()
    scene=Scene('bloodgulch')
    if (hashlib.sha256(data).hexdigest()!=manifest['payload_sha256'] or
            scene.input_sha256!=manifest['source_sha256']):
        raise ValueError('directional views differ from their source/manifest')
    if (manifest['angles']!=32 or manifest['width']!=48 or manifest['height']!=24 or
            manifest['distances']!=[12,24] or len(manifest['views'])!=128 or len(data)!=43008):
        raise ValueError('unexpected directional-view format; rebake32directions')
    for index,view in enumerate(manifest['views']):
        if (view['team']!=('blue' if index<64 else 'red') or
                view['distance']!=(12 if index%64<32 else 24) or
                view['direction']!=index%32 or view['offset']!=index*336 or view['bytes']!=336):
            raise ValueError('directional view ordering/stride differs')
    result=process(MAPS[10])       # read/analyse; never replace Classic maps
    frame=result['frame'];lat=result['lat'];r0,c0=result['crop']
    if frame.rot!=0 or result['W']!=64:
        raise ValueError('LOD world/grid frame is not the verified Blood Gulch frame')
    x0=lat.x0+(c0-result['off']*result['k'])*lat.h
    y0=lat.y0+(frame.H0-r0)*lat.h
    cell=MAPS[10]['cell']
    bases=[]
    for team in ('blue','red'):
        items=[item for item in scene.landmarks if 'flag_base' in item['source_tag']
               and ('red' if item['position'][0]>70 else 'blue')==team]
        if len(items)!=1:
            raise ValueError('source base centre is ambiguous')
        point=items[0]['position']
        grid=[round((point[0]-x0)/cell*256),round((y0-point[1])/cell*256)]
        if not all(0<=value<64*256 for value in grid):
            raise ValueError('source base lies outside Classic grid')
        points=[vertex for part in base_parts(scene,point) if part['material']['blend'] is None
                for triangle in part['tris'] for vertex in part['xyz'][triangle]]
        if not points:
            raise ValueError('source base has no opaque geometry')
        gx=[(vertex[0]-x0)/cell for vertex in points]
        gy=[(y0-vertex[1])/cell for vertex in points]
        rx=max(0,math.floor(min(gx))-2);ry=max(0,math.floor(min(gy))-2)
        rw=min(64,math.floor(max(gx))+3)-rx;rh=min(64,math.floor(max(gy))+3)-ry
        if not (0<rw<=12 and 0<rh<=12 and rw*rh<=128):
            raise ValueError('base visual wall rectangle exceeds bounded cache')
        bases.append(dict(team=team,source_position=point,grid_q8=grid,visual_rect=[rx,ry,rw,rh]))
    header=bytearray(64)
    header[:8]=b'BGLOD\x01\x00\x00'
    header[8:16]=bytes([48,24,32,2,2,*manifest['palette_pair'],0])
    struct.pack_into('<5H',header,16,128,336,64,round(16/cell*256),round(8/cell*256))
    struct.pack_into('<6H',header,26,*bases[0]['grid_q8'],*bases[1]['grid_q8'],round(18/cell*256),round(8/cell*256))
    trig_offset=len(header)+len(data)
    trig=b''.join(struct.pack('<h',round(math.cos(index*2*math.pi/1024)*16384)) for index in range(1024))
    struct.pack_into('<3H',header,38,trig_offset,1024,16384)
    header[44:52]=bytes(bases[0]['visual_rect']+bases[1]['visual_rect'])
    payload=bytes(header)+data+trig
    banks=list(range(35,35+math.ceil(len(payload)/8192)))
    if banks[-1]>=46:
        raise ValueError('directional data exceeds reserved banks')
    for index,bank in enumerate(banks):
        (output/f'base_geometry_{bank:02d}.bin').write_bytes(payload[index*8192:(index+1)*8192].ljust(8192,b'\xff'))
    (output/'base_geometry.bin').write_bytes(payload)
    packed=dict(kind='base_lod',format=1,map='bloodgulch',bytes=len(payload),banks=banks,
        first_bank=35,code_bank=46,geometry_page_bytes=8192,sha256=hashlib.sha256(payload).hexdigest(),
        source_sha256=scene.input_sha256,source_payload_sha256=manifest['payload_sha256'],
        frame_count=128,frame_stride=336,data_offset=64,palette_pair=manifest['palette_pair'],bases=bases,
        trig_offset=trig_offset,trig_sha256=hashlib.sha256(trig).hexdigest(),
        grid_frame=dict(cell=cell,origin=[x0,y0]),
        status='exterior game prototype; markers, close views, occlusion and performance pending')
    (output/'base_geometry.json').write_text(json.dumps(packed,indent=2)+'\n')
    constants=dict(BASE_GEOMETRY_BYTES=len(payload),BASE_FIRST_BANK=35,BASE_LAST_BANK=banks[-1],
        BASE_CODE_BANK=46,BASE_LOD_DATA_OFFSET=64,BASE_LOD_FRAME_COUNT=128,BASE_LOD_FRAME_STRIDE=336)
    constants['BASE_LOD_SWITCH_DISTANCE']=round(18/cell*256)
    constants['BASE_LOD_MIN_DISTANCE']=round(8/cell*256)
    constants['BASE_LOD_COS_OFFSET']=trig_offset
    for index,base in enumerate(bases):
        constants[f'BASE_LOD_{index}_X']=base['grid_q8'][0]
        constants[f'BASE_LOD_{index}_Y']=base['grid_q8'][1]
        for key,value in zip(('X','Y','W','H'),base['visual_rect']):
            constants[f'BASE_LOD_{index}_RECT_{key}']=value
    (output/'base_geometry.inc').write_text(''.join(f'{name} = {value}\n' for name,value in constants.items()))
    scene.verify_input()
    print(f'Packed128sourcebaseviews: {len(payload)} bytes in{len(banks)}banks')
    return packed


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output',type=Path,default=ROOT/'build/base-lod-game')
    pack(parser.parse_args().output)
