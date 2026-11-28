"""Pack both source base BSPs into bounded, directly addressable NES records.

Inputs and binary output stay private. Coordinates use signed local Q10, plane
normals signed Q14. Original source-face IDs are retained for shading recipes.
No decimation, replacement hull, or cross-team instancing is performed here.
"""
import argparse
import hashlib
import json
from pathlib import Path
import struct

ROOT = Path(__file__).resolve().parents[2]
FIRST_BANK, LAST_BANK = 35, 45
CODE_BANK = 46
PAGE = 8192


def pointer(offset):
    bank = FIRST_BANK + offset // PAGE
    address = 0xA000 + offset % PAGE
    if bank > LAST_BANK:
        raise ValueError('source base geometry exceeds reserved bank capacity')
    return [bank, address & 255, address >> 8]


def signed(values, scale):
    result = [round(v * scale) for v in values]
    if any(v < -32768 or v > 32767 for v in result):
        raise ValueError('base fixed-point coordinate overflow')
    return result


def pack(output):
    output.mkdir(parents=True, exist_ok=True)
    payload = bytearray(64)  # magic/version plus two instance descriptors
    payload[:8] = b'BGBASE\x02\x00'
    entries = []
    for team in ['blue', 'red']:
        path = ROOT / 'private/visual-source/bloodgulch' / (team + '-bsp.json')
        raw = path.read_bytes()
        tree = json.loads(raw)
        if tree['max_depth']>20:
            raise ValueError('base partition exceeds the native21-frame stack')
        all_points = [v for t in tree['triangles'] for v in t['points']]
        centre = [(min(p[i] for p in all_points) + max(p[i] for p in all_points)) / 2 for i in range(3)]
        vertex_ids, vertices, faces = {}, [], []
        maximum_error = 0.
        for face in tree['triangles']:
            indices = []
            for point in face['points']:
                fixed = tuple(signed([p-c for p, c in zip(point, centre)], 1024))
                maximum_error = max(maximum_error, sum((p-c-q/1024)**2 for p,c,q in zip(point,centre,fixed))**.5)
                if fixed not in vertex_ids:
                    vertex_ids[fixed] = len(vertices)
                    vertices.append(fixed)
                indices.append(vertex_ids[fixed])
            faces.append(struct.pack('<4H', *indices, face['source']))
        node_records = []
        for node in tree['nodes']:
            triangles = node['triangles']
            if triangles and triangles != list(range(triangles[0], triangles[0]+len(triangles))):
                raise ValueError('noncontiguous node faces cannot use first/count records')
            normal = signed(node['normal'], 16384)
            distance = signed([node['distance']-sum(n*c for n,c in zip(node['normal'],centre))], 1024)[0]
            node_records.append(struct.pack('<4h4H', *normal, distance,
                node['front'] & 65535, node['back'] & 65535,
                triangles[0] if triangles else 0, len(triangles)))
        streams = dict(vertices=(8, [struct.pack('<3hH', *v, 0) for v in vertices]),
                       nodes=(16, node_records), triangles=(8, faces))
        entry = dict(team=team, centre=centre, root=tree['root'], max_depth=tree['max_depth'],
                     input_sha256=hashlib.sha256(raw).hexdigest(),
                     max_vertex_error=maximum_error, streams={})
        for name, (stride, records) in streams.items():
            payload.extend(bytes((-len(payload)) % 16))
            offset = len(payload)
            payload.extend(b''.join(records))
            entry['streams'][name] = dict(offset=offset, pointer=pointer(offset), stride=stride, count=len(records))
        entries.append(entry)
    count = (len(payload)+PAGE-1)//PAGE
    if count > LAST_BANK-FIRST_BANK+1:
        raise ValueError('both source bases do not fit in reserved geometry banks')
    for i, entry in enumerate(entries):
        header = bytearray()
        for stream in entry['streams'].values():
            header.extend(stream['pointer'])
            header.extend(struct.pack('<H', stream['count']))
        header.extend(struct.pack('<HB', entry['root'], entry['max_depth']))
        payload[8+i*24:8+i*24+len(header)] = header
    manifest = dict(format=2, coordinate_scale=1024, normal_scale=16384, map='bloodgulch', first_bank=FIRST_BANK,
                    code_bank=CODE_BANK, geometry_page_bytes=PAGE,
                    bytes=len(payload), banks=list(range(FIRST_BANK,FIRST_BANK+count)),
                    sha256=hashlib.sha256(payload).hexdigest(), bases=entries,
                    status='fixed-point geometry input; shading and native renderer pending')
    (output/'base_geometry.bin').write_bytes(payload)
    for i in range(count):
        (output/f'base_geometry_{FIRST_BANK+i:02d}.bin').write_bytes(payload[i*PAGE:(i+1)*PAGE].ljust(PAGE,b'\xff'))
    (output/'base_geometry.json').write_text(json.dumps(manifest,indent=2)+'\n')
    (output/'base_geometry.inc').write_text(
        f'BASE_GEOMETRY_BYTES = {len(payload)}\nBASE_FIRST_BANK = {FIRST_BANK}\n'
        f'BASE_LAST_BANK = {FIRST_BANK+count-1}\nBASE_CODE_BANK = {CODE_BANK}\n')
    print(f'Packed both original bases: {len(payload)} bytes in {count} geometry windows')
    return manifest


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, default=ROOT/'build/bases')
    pack(parser.parse_args().output)
