"""Private source-view captures and base mesh inputs; preserves all Classic assets."""
import argparse
import json
import math
from pathlib import Path
import sys

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from visual_source import ROOT, Scene
import numpy as np
from PIL import Image
import render3d
import base_mesh
import base_bsp


def base_parts(scene, centre, radius=8.):
    """Source triangles belonging to the structure, not a generated box hull."""
    out = []
    for part in scene.parts:
        name = part['material']['name'].lower()
        if not any(word in name for word in ('metal', 'cap_ramp', 'bloodgulch light', 'greenlight')):
            continue
        points = part['xyz'][part['tris']]
        keep = np.max(np.linalg.norm(points[..., :2]-centre[:2], axis=2), axis=1) < radius
        if keep.any():
            out.append(dict(part, tris=part['tris'][keep]))
    return out


def placed_scenery(scene):
    parts, missing, models = [], [], {}
    for item in scene.landmarks:
        # All Blood Gulch scenery instances have flags zero. Keep explicit
        # automatic-placement exclusions for other maps rather than guessing.
        if item['not_placed_flags'] & 1 or not item['model']:
            continue
        name = item['model']
        try:
            if name not in models:
                models[name] = render3d.Model(scene.ctx, name, lod='medium').static()[0]
            yaw, pitch, roll = item['rotation']
            matrix = render3d.rotation(yaw, pitch, roll)
            position = np.array(item['position'])
            for part in models[name]:
                parts.append(dict(part, xyz=part['xyz']@matrix+position,
                    normals=part['normals']@matrix, object_id=1000+len(parts)))
        except (ValueError, AssertionError, KeyError, IndexError) as error:
            missing.append(dict(id=item['id'], model=name, reason=str(error)))
    return parts, missing


def capture(parts, camera, facing, out, size=(224, 160), pitch=0.):
    result = render3d.render(parts, size=size, camera=camera,
        basis=render3d.rotation(facing, pitch), fov=math.radians(70), ambient=.6, diffuse=.5, spec=0.)
    rgba = result['rgba'].astype(np.uint8)
    Image.fromarray(rgba).save(out)
    rgb = rgba[..., :3].copy()
    rgb[rgba[..., 3] == 0] = (76, 154, 236)
    image = Image.fromarray(rgb)
    image.resize((size[0]*3, size[1]*3), Image.Resampling.NEAREST).save(out.with_name(out.stem+'-3x.png'))
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('map', default='bloodgulch', nargs='?')
    args = parser.parse_args()
    scene = Scene(args.map)
    source = ROOT / 'private/visual-source' / args.map
    scene.write(source)
    scenery, missing = placed_scenery(scene)
    out = ROOT / 'build/previews/map-visuals' / args.map
    out.mkdir(parents=True, exist_ok=True)
    if args.map != 'bloodgulch':
        raise ValueError('source captures currently defined for Blood Gulch; no other map output was altered')
    # Flag-base placements identify the actual structure centres in source units.
    centres = {}
    for item in scene.landmarks:
        if 'flag_base' in item['source_tag']:
            point = np.array(item['position'])
            centres['red' if point[0] > 70 else 'blue'] = point
    views = []
    for team, centre in sorted(centres.items()):
        isolated = base_parts(scene, centre)
        if not isolated:
            raise ValueError('source base structure missing')
        payload = []
        for part in isolated:
            payload.append(dict(material=part['material']['name'], xyz=part['xyz'].tolist(),
                triangles=part['tris'].tolist(), uv=part['uv'].tolist(),
                lighting=part['source_rgb'].tolist()))
        (source / (team+'-base.json')).write_text(json.dumps(payload, allow_nan=False)+'\n', encoding='utf-8')
        mesh = base_mesh.simplify(isolated)
        (source / (team+'-mesh.json')).write_text(json.dumps({k: v.tolist() if isinstance(v, np.ndarray) else v
            for k, v in mesh.items()}, allow_nan=False)+'\n', encoding='utf-8')
        tree = base_bsp.Tree(isolated)
        (source / (team+'-bsp.json')).write_text(json.dumps(tree.export(), allow_nan=False)+'\n', encoding='utf-8')
        for index, angle in enumerate([0., math.pi/2, math.pi, -math.pi/2]):
            camera = centre + np.array([12*math.cos(angle), 12*math.sin(angle), .8])
            camera[2] = scene.floor_at(camera[0], camera[1])+.6
            facing = math.atan2(centre[1]-camera[1], centre[0]-camera[0])
            name = f'{team}-approach-{index}'
            views.append(dict(name=name, camera=camera.tolist(), facing=facing))
            capture(isolated, camera, facing, out/(name+'-base.png'))
            capture(scene.parts+scenery, camera, facing, out/(name+'-scene.png'))
        print(team, 'source base triangles', sum(len(p['tris']) for p in isolated),
              'reduced triangles', len(mesh['triangles']), 'topology', mesh['topology'],
              'partition nodes', len(tree.nodes), 'partition faces', len(tree.faces))
    (source/'views.json').write_text(json.dumps(views, indent=2)+'\n', encoding='utf-8')
    (source/'scenery-review.json').write_text(json.dumps(dict(instances=len(scene.landmarks),
        rendered_parts=len(scenery), missing=missing), indent=2)+'\n', encoding='utf-8')
    print('source scenery instances', len(scene.landmarks), 'render parts', len(scenery), 'missing', len(missing))
    scene.verify_input()


if __name__ == '__main__':
    main()
