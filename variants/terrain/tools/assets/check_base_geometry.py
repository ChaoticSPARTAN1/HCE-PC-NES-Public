"""Check source base coverage and depth against a painter-only partition walk."""
import json
import math
from pathlib import Path
import sys
import struct

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
from visual_source import ROOT, Scene
from build_map_visuals import base_parts
import base_bsp
import numpy as np
import render3d


def flat_material():
    return dict(name='geometry test', group='senv', skip=False, blend=None,
        lit=False, alpha_test=False, source_lighting=False, image=None,
        flat=np.array([150., 150., 150.]), scale=np.ones(2), offset=np.zeros(2))


def native_tree(team):
    folder = ROOT / 'build/bases'
    manifest = json.loads((folder/'base_geometry.json').read_text())
    data = (folder/'base_geometry.bin').read_bytes()
    import hashlib
    if hashlib.sha256(data).hexdigest() != manifest['sha256']:
        raise ValueError('packed base geometry hash mismatch')
    entry = next(e for e in manifest['bases'] if e['team'] == team)
    centre = np.array(entry['centre'])
    scale = manifest['coordinate_scale']
    def records(name, fmt):
        stream = entry['streams'][name]
        size = struct.calcsize(fmt)
        if size != stream['stride']:
            raise ValueError('packed base stride mismatch')
        return [struct.unpack_from(fmt, data, stream['offset']+i*size) for i in range(stream['count'])]
    vertices = np.array([v[:3] for v in records('vertices','<3hH')])/scale+centre
    faces = records('triangles','<4H')
    tree = base_bsp.Tree.__new__(base_bsp.Tree)
    tree.root, tree.nodes, tree.faces = entry['root'], [], []
    for nx, ny, nz, distance, front, back, first, count in records('nodes','<4h4H'):
        normal = np.array([nx,ny,nz])/16384
        tree.nodes.append(dict(normal=normal, distance=distance/scale+normal@centre,
            front=-1 if front == 65535 else front, back=-1 if back == 65535 else back,
            triangles=list(range(first,first+count))))
    for a,b,c,original in faces:
        tree.faces.append((vertices[[a,b,c]],original))
    # Source-face IDs are intentionally preserved in the packed stream.
    source = json.loads((ROOT/'private/visual-source/bloodgulch'/f'{team}-bsp.json').read_text())
    tree.source = source['source']
    return tree


def check(native=False):
    scene = Scene('bloodgulch')
    rows, metrics = [], []
    for landmark in scene.landmarks:
        if 'flag_base' not in landmark['source_tag']:
            continue
        centre = np.array(landmark['position'])
        team = 'red' if centre[0] > 70 else 'blue'
        source = [p for p in base_parts(scene, centre) if p['material']['blend'] is None]
        tree = native_tree(team) if native else base_bsp.Tree(source)
        source = [dict(p, material=flat_material()) for p in source]
        original_area = sum(np.linalg.norm(np.cross(p['xyz'][p['tris'][:, 1]]-p['xyz'][p['tris'][:, 0]],
            p['xyz'][p['tris'][:, 2]]-p['xyz'][p['tris'][:, 0]]), axis=1).sum()/2 for p in source)
        partition_area = sum(np.linalg.norm(np.cross(p[1]-p[0], p[2]-p[0]))/2 for p, _ in tree.faces)
        metrics.append(dict(team=team, source_area=original_area, packed_area=partition_area,
            zero_area_triangles=sum(base_bsp.plane(p) is None for p,_ in tree.faces)))
        if abs(original_area-partition_area) > (.5 if native else .01):
            raise AssertionError('partition changed source surface area')
        for distance in [0., 4., 12.]:
            for direction in range(4):
                angle = direction*math.pi/2
                camera = centre+np.array([distance*math.cos(angle), distance*math.sin(angle), .9])
                facing = angle if distance == 0 else angle+math.pi
                painter = []
                order = tree.order(camera)
                if len(order) != len(tree.faces) or len(set(order)) != len(order):
                    raise AssertionError('partition traversal omitted or duplicated a face')
                for face in order:
                    points, original = tree.faces[face]
                    pi, _ = tree.source[original]
                    definition = base_bsp.plane(points)
                    if definition is None:
                        if not native:
                            raise AssertionError('source partition contains a degenerate triangle')
                        continue  # zero-area fixed-point faces emit no pixels
                    normal, _ = definition
                    painter.append(dict(xyz=points, uv=np.zeros((3, 2)), tris=np.array([[0, 1, 2]]),
                        normals=np.broadcast_to(normal, (3, 3)), material=flat_material(), object_id=pi+1))
                options = dict(size=(56, 40), camera=camera, basis=render3d.rotation(facing))
                reference = render3d.render(source, **options)
                actual = render3d.render(painter, depth_test=False, **options)
                a, b = np.isfinite(reference['depth']), np.isfinite(actual['depth'])
                disagreement = int((a ^ b).sum())
                union = int((a | b).sum())
                error = np.abs(reference['depth'][a & b]-actual['depth'][a & b])
                q99 = float(np.quantile(error, .99)) if len(error) else 0.
                ok = disagreement <= max(2, .005*union) and q99 < .02
                rows.append(dict(team=team, distance=distance, direction=direction,
                    differing_coverage_pixels=disagreement, covered_pixels=union,
                    depth_error_99_percent=q99, pass_geometry=ok))
                if not ok:
                    raise AssertionError('source base differs from painter geometry: '+repr(rows[-1]))
    result = dict(input_sha256=scene.input_sha256, views=rows, bases=metrics, checked_views=len(rows),
        status='PASS', scope=('56x40 packed Q10/Q14 geometry' if native else '56x40 source geometry')+
        '; native ROM drawing and texture/shading qualification remain pending')
    out = ROOT / ('build/bases/geometry-check.json' if native else 'private/visual-source/bloodgulch/geometry-check.json')
    out.write_text(json.dumps(result, indent=2)+'\n', encoding='utf-8')
    print('PASS:', len(rows), 'packed' if native else 'source', 'outside/entrance/interior geometry views; native ROM drawing still pending')


if __name__ == '__main__':
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--native', action='store_true', help='decode packed fixed-point geometry instead of the floating-point tree')
    check(parser.parse_args().native)
