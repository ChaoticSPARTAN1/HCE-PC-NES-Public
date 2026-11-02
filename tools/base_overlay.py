"""Link one drawing bank and geometry/directional data with a fixed ROM reader.

The audio/DMC C000 window stays untouched. The first link resolves normal ROM
symbols into a separate8KB runtime image; the second embeds it in bank46.
This is build infrastructure, not a completed base renderer.
"""
import hashlib
import json
import math
import struct
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CODE_SIZE = 0x2000
CODE_BANK = 46


def geometry(build):
    manifest = json.loads((build / 'base_geometry.json').read_text())
    payload = (build / 'base_geometry.bin').read_bytes()
    if hashlib.sha256(payload).hexdigest() != manifest['sha256']:
        raise ValueError('base geometry payload does not match its manifest')
    lod=manifest.get('kind')=='base_lod'
    fitted=lod and manifest.get('format')==3
    magic=b'BGLOD'+bytes([manifest['format'],0,0]) if lod else b'BGBASE\x02\x00'
    if len(payload)!=manifest['bytes'] or payload[:8]!=magic:
        raise ValueError('base geometry header/length mismatch')
    banks = manifest['banks']
    if (manifest.get('format') not in ((2,3) if lod else (2,)) or manifest.get('code_bank')!=CODE_BANK
            or manifest.get('geometry_page_bytes')!=CODE_SIZE
            or banks != list(range(35, 35 + len(banks))) or not banks or banks[-1] >= CODE_BANK):
        raise ValueError('base geometry uses unreserved PRG banks')
    for i, bank in enumerate(banks):
        page = (build / f'base_geometry_{bank:02d}.bin').read_bytes()
        if page != payload[i*CODE_SIZE:(i+1)*CODE_SIZE].ljust(CODE_SIZE,b'\xff'):
            raise ValueError('base geometry bank does not match its payload')
    if lod:
        data_offset=2880 if fitted else 2112
        if (len(payload)!=data_offset+64512 or list(payload[8:13])!=[48,24,32,3,2]
                or (manifest['frame_count'],manifest['frame_stride'],manifest['data_offset'])!=(192,336,data_offset)
                or list(payload[13:15])!=manifest['palette_pair']
                or struct.unpack_from('<2H',payload,34)!=(2095,698)
                or struct.unpack_from('<3H',payload,38)!=(64,1024,16384)
                or struct.unpack_from('<H',payload,52)!=(1164,)
                or manifest['trig_offset']!=64
                or hashlib.sha256(payload[data_offset:]).hexdigest()!=manifest['source_payload_sha256']
                or hashlib.sha256(payload[64:2112]).hexdigest()!=manifest['trig_sha256']
                or payload[64:2112]!=b''.join(struct.pack('<h',round(math.cos(i*2*math.pi/1024)*16384)) for i in range(1024))):
            raise ValueError('LOD header/source frame payload mismatch')
        if fitted:
            plane_data=payload[2112:data_offset]
            planes=manifest.get('projection_planes',[])
            if (struct.unpack_from('<3H',payload,54)!=(2112,4,192) or len(planes)!=192
                    or manifest.get('projection_plane_offset')!=2112
                    or manifest.get('projection_plane_stride')!=4
                    or hashlib.sha256(plane_data).hexdigest()!=manifest.get('projection_plane_sha256')
                    or plane_data!=b''.join(struct.pack('<Hh',p['span_q8'],p['vertical_q8']) for p in planes)
                    or any(not 1862<=p['span_q8']<=3724 or abs(p['vertical_q8'])>931 for p in planes)):
                raise ValueError('fitted LOD projection plane metadata mismatch')
        if len(manifest['bases'])!=2:
            raise ValueError('LOD needs both independent source bases')
        for index,base in enumerate(manifest['bases']):
            if (base['team']!=('blue' if index==0 else 'red') or
                    struct.unpack_from('<2H',payload,26+index*4)!=tuple(base['grid_q8']) or
                    not all(0<=value<16384 for value in base['grid_q8'])):
                raise ValueError('LOD world/grid base descriptor mismatch')
            x,y,w,h=base['visual_rect']
            if (list(payload[44+index*4:48+index*4])!=[x,y,w,h] or
                    not (0<=x<64 and 0<=y<64 and 0<w<=64 and 0<h<=64 and x+w<=64 and y+h<=64)):
                raise ValueError('LOD visual rectangle/cache bounds mismatch')
        return manifest
    for index,base in enumerate(manifest['bases']):
        header=8+index*24
        for part,name in enumerate(('vertices','nodes','triangles')):
            stream=base['streams'][name]
            offset=stream['offset']
            address=0xA000+offset%CODE_SIZE
            expected=[35+offset//CODE_SIZE,address&255,address>>8]
            if (stream['pointer']!=expected or list(payload[header+part*5:header+part*5+3])!=expected
                    or struct.unpack_from('<H',payload,header+part*5+3)[0]!=stream['count']
                    or offset+stream['stride']*stream['count']>len(payload)):
                raise ValueError('base stream pointer/count differs from its payload')
        root,depth=struct.unpack_from('<HB',payload,header+15)
        if root!=base['root'] or root>=base['streams']['nodes']['count'] or depth!=base['max_depth'] or depth>20:
            raise ValueError('base root/depth differs from bounded native traversal')
    return manifest


def prepare(build, *, runtime=None):
    build = Path(build)
    build.mkdir(parents=True, exist_ok=True)
    code = build / 'base_code.bin'
    if runtime is not None and len(runtime) != CODE_SIZE:
        raise ValueError('base runtime must occupy exactly8192bytes')
    code.write_bytes(runtime if runtime is not None else bytes([255]) * CODE_SIZE)
    config = (ROOT / 'cfg/haloce.cfg').read_text()
    # A separate output stream prevents the linked code from adding another
    # PRG bank to the iNES image. The code lives in an existing reserved bank.
    config = config.replace('MEMORY {', 'MEMORY {\n    BASERUN: start = $A000, size = $2000, type = ro, '
        f'file = "{(build / "base_runtime.bin").as_posix()}", fill = yes, fillval = $FF;')
    config = config.replace('SEGMENTS {', 'SEGMENTS {\n    BASECODE: load = BASERUN, type = ro, define = yes, align = $100;')
    path = build / 'haloce_bases.cfg'
    path.write_text(config)
    assembly = build / 'base_banks.s'
    banks = geometry(build)['banks']
    assembly.write_text('\n'.join(f'.segment "BANK{bank:02d}"\n'
        f'.incbin "base_geometry_{bank:02d}.bin"\n' for bank in banks)+
        f'\n.segment "BANK{CODE_BANK:02d}"\n.incbin "base_code.bin"\n')
    return path, assembly


def verify(build, rom, runtime):
    build = Path(build)
    if (build / 'base_runtime.bin').read_bytes() != runtime:
        raise ValueError('base code changed between overlay link passes')
    data = Path(rom).read_bytes()
    if len(data) != 16 + 0x80000 + 0x40000 or data[:4] != b'NES\x1a':
        raise ValueError('overlay link changed the iNES layout')
    manifest = geometry(build)
    offset=16+CODE_BANK*CODE_SIZE
    if data[offset:offset+CODE_SIZE]!=runtime:
        raise ValueError('base runtime differs in its dedicated code bank')
    for bank in manifest['banks']:
        offset = 16 + bank * 0x2000
        if data[offset:offset+CODE_SIZE] != (build / f'base_geometry_{bank:02d}.bin').read_bytes():
            raise ValueError(f'base data differs in PRG bank {bank}')
    available=[bank for bank in range(35,CODE_BANK) if bank not in manifest['banks']]
    for bank in available:
        offset=16+bank*CODE_SIZE
        if data[offset:offset+CODE_SIZE]!=b'\xff'*CODE_SIZE:
            raise ValueError('unexpected data occupies a reserved spare geometry bank')
    receipt = dict(code_sha256=hashlib.sha256(runtime).hexdigest(), banks=manifest['banks'],
                   geometry_sha256=manifest['sha256'],
                   code_bytes=CODE_SIZE, code_bank=CODE_BANK, geometry_window=[0xA000,0xBFFF],
                   fixed_reader=True,
                   available_banks=available,
                   data_kind=manifest.get('kind','source_geometry'),
                   status='development kernel; gameplay integration pending')
    (build / 'base_overlay.json').write_text(json.dumps(receipt, indent=2) + '\n')
