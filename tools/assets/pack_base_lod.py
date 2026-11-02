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
from bake_base_lod import bake, validate_art_output
from visual_source import ROOT,Scene
from build_maps import process
from map_config import MAPS
from base_visual_profiles import source_structures


STYLES = ('legacy', 'architectural')
STYLE_VERSION = 2
PALETTE_CODES = [0x0F, 0x0F, 0x10, 0x2D]  # shared runtime palette, code1 is skipped


def capture_directory(fit_projection=False, style='legacy'):
    if style not in STYLES:
        raise ValueError('unknown base capture style')
    if style == 'legacy':
        return ROOT/('build/base-lod-fit' if fit_projection else 'build/base-lod')
    return ROOT/'build'/('base-lod-architectural-v2' + ('-fit' if fit_projection else '') + '-32')


def validate_capture(manifest, data, fit_projection=False, style='legacy'):
    """Reject stale caches. Never rebake/reinterpret an existing other-style payload."""
    if style not in STYLES or manifest.get('capture_style', 'legacy') != style:
        raise ValueError('capture style mismatch; use a separate cache and explicitly rebake')
    if ((style == 'architectural' and manifest.get('style_version') != STYLE_VERSION)
            or (style == 'legacy' and 'style_version' in manifest)):
        raise ValueError('capture style version mismatch; explicitly rebake')
    expected = dict(format=2, map='bloodgulch', profile_version=1, tone_version=2,
        width=48, height=24, angles=32, distances=[8,12,24], palette_pair=[16,45],
        transparent_code=1, black_code=0, depth_fraction_bits=4, minimum_distance=6.,
        samples_per_axis=1, fitted_projection=fit_projection, colour_bytes=288,
        column_depth_bytes=48, bytes=64512, world_span=16., world_height=8.,
        clip_policy='reject' if fit_projection else 'legacy')
    if any(type(manifest.get(k)) is not type(v) or manifest[k] != v for k,v in expected.items()):
        raise ValueError('capture format/profile/palette/projection mismatch; explicitly rebake')
    if style == 'architectural':
        from bake_base_lod import ARCHITECTURAL
        if (manifest.get('runtime_palette_codes') != PALETTE_CODES or
                manifest.get('fixed_exposure') != ARCHITECTURAL['bloodgulch'] or
                manifest.get('preview_palette_mode') != 'shared-neutral-concrete'):
            raise ValueError('architectural palette/transfer contract mismatch')
    if len(data) != 64512 or hashlib.sha256(data).hexdigest() != manifest.get('payload_sha256'):
        raise ValueError('capture payload hash/length mismatch')
    views = manifest.get('views', [])
    if len(views) != 192:
        raise ValueError('capture requires all 192 frames')
    for index,view in enumerate(views):
        if (view.get('team') != ('blue' if index<96 else 'red') or
                view.get('distance') != [8,12,24][index%96//32] or
                view.get('direction') != index%32 or view.get('offset') != index*336 or
                view.get('bytes') != 336):
            raise ValueError('directional view ordering/stride differs')
    if fit_projection and manifest.get('edge_touched_views') != 0:
        raise ValueError('fitted source capture clips geometry')


def pack(output,fit_projection=False,style='legacy'):
    source=capture_directory(fit_projection,style)
    output=Path(output)
    if style != 'legacy':
        validate_art_output(output)
    if (output/'base_geometry.json').exists():
        previous=json.loads((output/'base_geometry.json').read_text())
        if previous.get('capture_style','legacy') != style:
            raise ValueError('pack output belongs to another style')
    if not (source/'base-views.json').exists():
        if (source/'base-views.bin').exists():
            raise ValueError('capture payload lacks its manifest; explicitly rebake')
        bake(source,32,fit_projection=fit_projection,style=style)
    manifest=json.loads((source/'base-views.json').read_text())
    data=(source/'base-views.bin').read_bytes()
    validate_capture(manifest,data,fit_projection,style)
    output.mkdir(parents=True,exist_ok=True)
    scene=Scene('bloodgulch')
    _,structures=source_structures(scene)
    if (hashlib.sha256(data).hexdigest()!=manifest['payload_sha256'] or
            scene.input_sha256!=manifest['source_sha256']):
        raise ValueError('directional views differ from their source/manifest')
    expected_structures=[dict(team=b['team'],marker_id=b['marker_id'],
        source_anchor=b['anchor'].tolist(),source_pivot=b['centre'].tolist(),
        eye_world_z=b['eye'],bounds=b['bounds'],radius=b['radius'],
        source_geometry_sha256=b['source_geometry_sha256'],materials=b['materials']) for b in structures]
    if manifest.get('structures') != expected_structures:
        raise ValueError('capture source geometry/anchors/pivots differ')
    result=process(MAPS[10])       # read/analyse; never replace Classic maps
    frame=result['frame'];lat=result['lat'];r0,c0=result['crop']
    if frame.rot!=0 or result['W']!=64:
        raise ValueError('LOD world/grid frame is not the verified Blood Gulch frame')
    x0=lat.x0+(c0-result['off']*result['k'])*lat.h
    y0=lat.y0+(frame.H0-r0)*lat.h
    cell=MAPS[10]['cell']
    bases=[]
    for structure in structures:
        team=structure['team']
        point=structure['anchor'].tolist()
        grid=[round((point[0]-x0)/cell*256),round((y0-point[1])/cell*256)]
        if not all(0<=value<64*256 for value in grid):
            raise ValueError('source base lies outside Classic grid')
        points=[vertex for part in structure['parts']
                for triangle in part['tris'] for vertex in part['xyz'][triangle]]
        if not points:
            raise ValueError('source base has no opaque geometry')
        radius=max(math.hypot(vertex[0]-point[0],vertex[1]-point[1]) for vertex in points)
        if radius>=6:
            raise ValueError('six-unit exterior limit intersects source base geometry')
        gx=[(vertex[0]-x0)/cell for vertex in points]
        gy=[(y0-vertex[1])/cell for vertex in points]
        rx=max(0,math.floor(min(gx))-2);ry=max(0,math.floor(min(gy))-2)
        rw=min(64,math.floor(max(gx))+3)-rx;rh=min(64,math.floor(max(gy))+3)-ry
        if not (0<rw<=64 and 0<rh<=64 and rx+rw<=64 and ry+rh<=64):
            raise ValueError('source structure visual region exceeds map bounds')
        bases.append(dict(team=team,source_position=point,grid_q8=grid,visual_rect=[rx,ry,rw,rh],radius_source=radius))
    header=bytearray(64)
    version=3 if fit_projection else 2
    header[:8]=b'BGLOD'+bytes([version,0,0])
    header[8:16]=bytes([48,24,32,3,2,*manifest['palette_pair'],0])
    planes=[]
    if fit_projection:
        for view in manifest['views']:
            planes.append(dict(span_q8=round(view['capture_span']/cell*256),
                vertical_q8=round(view['capture_vertical_offset']/cell*256)))
        if any(not 1862<=p['span_q8']<=3724 or abs(p['vertical_q8'])>931 for p in planes):
            raise ValueError('fitted projection plane exceeds bounded native inputs')
    plane_data=b''.join(struct.pack('<Hh',p['span_q8'],p['vertical_q8']) for p in planes)
    data_offset=2112+len(plane_data)
    struct.pack_into('<5H',header,16,192,336,data_offset,round(16/cell*256),round(8/cell*256))
    struct.pack_into('<6H',header,26,*bases[0]['grid_q8'],*bases[1]['grid_q8'],round(18/cell*256),round(6/cell*256))
    trig_offset=64
    trig=b''.join(struct.pack('<h',round(math.cos(index*2*math.pi/1024)*16384)) for index in range(1024))
    struct.pack_into('<3H',header,38,trig_offset,1024,16384)
    header[44:52]=bytes(bases[0]['visual_rect']+bases[1]['visual_rect'])
    struct.pack_into('<H',header,52,round(10/cell*256))
    if fit_projection:
        struct.pack_into('<3H',header,54,2112,4,192)
    payload=bytes(header)+trig+plane_data+data
    banks=list(range(35,35+math.ceil(len(payload)/8192)))
    if banks[-1]>=46:
        raise ValueError('directional data exceeds reserved banks')
    for index,bank in enumerate(banks):
        (output/f'base_geometry_{bank:02d}.bin').write_bytes(payload[index*8192:(index+1)*8192].ljust(8192,b'\xff'))
    (output/'base_geometry.bin').write_bytes(payload)
    packed=dict(kind='base_lod',format=version,map='bloodgulch',bytes=len(payload),banks=banks,
        first_bank=35,code_bank=46,geometry_page_bytes=8192,sha256=hashlib.sha256(payload).hexdigest(),
        source_sha256=scene.input_sha256,source_payload_sha256=manifest['payload_sha256'],
        frame_count=192,frame_stride=336,data_offset=data_offset,palette_pair=manifest['palette_pair'],bases=bases,
        trig_offset=trig_offset,trig_sha256=hashlib.sha256(trig).hexdigest(),
        grid_frame=dict(cell=cell,origin=[x0,y0]),
        status='exterior game prototype; markers, close views, occlusion and performance pending')
    if style != 'legacy':
        packed.update(capture_style=style,style_version=STYLE_VERSION,
            runtime_palette_codes=PALETTE_CODES,
            capture_manifest_sha256=hashlib.sha256((source/'base-views.json').read_bytes()).hexdigest())
    if fit_projection:
        packed.update(projection_plane_offset=2112,projection_plane_stride=4,
            projection_planes=planes,projection_plane_sha256=hashlib.sha256(plane_data).hexdigest())
    (output/'base_geometry.json').write_text(json.dumps(packed,indent=2)+'\n')
    constants=dict(BASE_GEOMETRY_BYTES=len(payload),BASE_FIRST_BANK=35,BASE_LAST_BANK=banks[-1],
        BASE_CODE_BANK=46,BASE_LOD_DATA_OFFSET=data_offset,BASE_LOD_FRAME_COUNT=192,BASE_LOD_FRAME_STRIDE=336)
    constants['BASE_LOD_TEAM_FRAMES']=96
    constants['BASE_LOD_NEAR_SWITCH_DISTANCE']=round(10/cell*256)
    constants['BASE_LOD_SWITCH_DISTANCE']=round(18/cell*256)
    constants['BASE_LOD_MIN_DISTANCE']=round(6/cell*256)
    constants['BASE_LOD_COS_OFFSET']=trig_offset
    constants['BASE_LOD_PLANE_OFFSET']=2112 if fit_projection else 0
    for index,base in enumerate(bases):
        constants[f'BASE_LOD_{index}_X']=base['grid_q8'][0]
        constants[f'BASE_LOD_{index}_Y']=base['grid_q8'][1]
        for key,value in zip(('X','Y','W','H'),base['visual_rect']):
            constants[f'BASE_LOD_{index}_RECT_{key}']=value
    (output/'base_geometry.inc').write_text(''.join(f'{name} = {value}\n' for name,value in constants.items()))
    scene.verify_input()
    print(f'Packed192sourcebaseviews: {len(payload)} bytes in{len(banks)}banks')
    return packed


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output',type=Path)
    parser.add_argument('--fit-projection',action='store_true')
    parser.add_argument('--style',choices=STYLES,default='legacy')
    args=parser.parse_args()
    output=args.output or (ROOT/'build'/('base-lod-architectural-v2' +
        ('-fit' if args.fit_projection else '') + '-game') if args.style != 'legacy'
        else ROOT/'build/base-lod-game')
    pack(output,args.fit_projection,args.style)
