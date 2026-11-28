"""Verify map-specific source geometry and independently baked view payloads."""
import sys
sys.dont_write_bytecode = True
from pathlib import Path
import hashlib
import json
import math
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'tools/assets'))
from visual_source import Scene
from base_visual_profiles import source_structures
from bake_base_lod import bake
import numpy as np
import render3d


def geometry_digest(parts):
    digest = hashlib.sha256()
    for part in parts:
        for name in ('xyz', 'uv', 'tris'):
            digest.update(part[name].tobytes())
    return digest.hexdigest()


def faces(parts):
    return {(p['object_id'], *map(int, triangle)) for p in parts for triangle in p['tris']}


def check_capture_aspect_ratio():
    """Exercise source selection with coordinate fixtures, not generated art.

    A horizontal world span projects to height/width times that vertical span.
    A short capture must reject geometry outside it; a tall one must not reject
    geometry that fits. These tests need no owned-media inputs or baked payload.
    """
    import base_visual_profiles as profiles

    scene = SimpleNamespace(name='capture-test', ctx=SimpleNamespace(path=Path('unused')),
        landmarks=[dict(id='blue-test', source_tag='flag_base', not_placed_flags=0,
                        position=[0., 0., 0.]),
                   dict(id='red-test', source_tag='flag_base', not_placed_flags=0,
                        position=[20., 0., 0.])])
    layout = dict(flags=[dict(type=0, usage=1, pos=[0., 0., 0.]),
                         dict(type=0, usage=0, pos=[20., 0., 0.])])

    def select(width, height, z):
        profile = dict(selection='local_structure', pivot='flag', span=16.,
                       minimum_distance=6., eye_world_z=0.)
        if width is not None:
            profile['width'] = width
        if height is not None:
            profile['height'] = height

        def parts(_scene, anchor):
            # One non-rendered triangle probes vertical bounds at each anchor.
            xyz = np.array([[0., 0., z], [.1, 0., z], [0., .1, z]])+anchor
            return [dict(xyz=xyz, uv=np.zeros((3, 2)), tris=np.array([[0, 1, 2]]),
                         material=dict(name='test-coordinate-probe', blend=None))]

        with patch.dict(profiles.PROFILES, {'capture-test': profile}), \
                patch.object(profiles.map_extract, 'load', return_value=layout), \
                patch.object(profiles, 'base_parts', side_effect=parts):
            return profiles.source_structures(scene)[1]

    def rejects(width, height, z):
        try:
            select(width, height, z)
        except ValueError as error:
            assert 'capture height clips' in str(error), str(error)
        else:
            raise AssertionError(f'{width}x{height} capture accepted out-of-frame Z={z}')

    # Test both signs, the exact boundary, the legacy default and both existing
    # profile dimensions. Expected heights are independent world-space examples.
    for z in (-3., 3.):
        rejects(80, 20, z)                 # half-height is 2, not 4
    for z in (-2., 2.):
        assert len(select(80, 20, z)) == 2
    for z in (-7., 7.):
        assert len(select(48, 48, z)) == 2  # half-height is 8, not 4
    for width, height in ((None, None), (48, 24), (96, 48)):
        assert len(select(width, height, 4.)) == 2
        rejects(width, height, 4.001)
    for width, height in ((0, 24), (48, 0), (-48, 24), (50, 24), (48, 1.5)):
        try:
            select(width, height, 0.)
        except ValueError as error:
            assert 'invalid structure capture resolution' in str(error), str(error)
        else:
            raise AssertionError(f'invalid capture size accepted: {width}x{height}')
    print('Capture aspect-ratio regression passed: short/tall/default/BG/BC bounds '
          'and invalid dimensions.', flush=True)


def main():
    check_capture_aspect_ratio()
    output = ROOT/'build/base-lod-flex'
    primary = ROOT/'build/base-lod/base-views.bin'
    if not primary.is_file():
        raise FileNotFoundError(
            'Full source-profile checks require build/base-lod/base-views.bin. '
            'Prepare the legacy 32-angle Blood Gulch bake from reviewed local '
            'source inputs with tools/assets/bake_base_lod.py --map bloodgulch '
            '--angles 32; no source/hash/geometry checks have been skipped.')
    primary_hash = hashlib.sha256(primary.read_bytes()).hexdigest()
    try:
        bake(primary.parent, 8, 'beavercreek')
    except ValueError as error:
        assert 'must not replace' in str(error)
    else:
        raise AssertionError('another map replaced the main input')
    assert hashlib.sha256(primary.read_bytes()).hexdigest() == primary_hash
    reports = []
    for name in ('bloodgulch', 'beavercreek'):
        scene = Scene(name)
        before = geometry_digest(scene.parts)
        profile, structures = source_structures(scene)
        assert geometry_digest(scene.parts) == before
        assert [b['team'] for b in structures] == ['blue', 'red']
        assert structures[0]['marker_id'] != structures[1]['marker_id']
        assert structures[0]['source_geometry_sha256'] != structures[1]['source_geometry_sha256']
        owned = [faces(b['parts']) for b in structures]
        assert not owned[0].intersection(owned[1]), 'teams reuse source triangles'
        if name == 'beavercreek':
            # The buildings and detached cliff ladders use some shared materials.
            # Verify the reviewed assemblies without folding those landmarks
            # into the building sprites or substituting new geometry.
            building = [p for p in scene.parts if p['material']['blend'] is None
                        and any(t in p['material']['name'].lower() for t in profile['materials'])]
            selected = owned[0] | owned[1]
            assert selected <= faces(building)
            assert [len(s) for s in owned] == [729, 689]
            omitted = faces(building) - selected
            assert len(omitted) == 20, 'building/landmark recipe changed; review the source'
            for part in building:
                for triangle in part['tris']:
                    if (part['object_id'], *map(int, triangle)) not in omitted:
                        continue
                    centre = part['xyz'][triangle].mean(0)
                    assert not any(all(a-.1 <= v <= b+.1 for a, v, b in zip(
                        s['bounds'][0], centre, s['bounds'][1])) for s in structures), 'omitted face inside a building'
            assert len(owned[0]) != len(owned[1]), 'distinct source layouts were collapsed'
        manifest = bake(output/name, 32, name)
        data = (output/name/'base-views.bin').read_bytes()
        assert hashlib.sha256(data).hexdigest() == manifest['payload_sha256']
        colour_bytes = manifest['colour_bytes']
        assert len(data) == 192*(colour_bytes+manifest['width'])
        for view in manifest['views']:
            start = view['offset']
            packed = data[start:start+colour_bytes]
            colours = [(b >> shift) & 3 for b in packed for shift in (0, 2, 4, 6)]
            assert sum(c != 1 for c in colours) == view['opaque_texels'] > 0
            assert any(c in (2, 3) for c in colours), 'source shading disappeared'
        if name == 'bloodgulch':
            assert manifest['payload_sha256'] == '9fb9ff987500cb4c4fa57afe2aab097dd000d2f166349ef9a71df98f839323a4'
        else:
            assert manifest['edge_touched_views'] == 0, 'source silhouette was clipped'
            assert manifest['depth_fraction_bits'] == 3
            assert manifest['width'] == 96 and manifest['height'] == 48
            assert manifest['tone_version'] == 3 and manifest['samples_per_axis'] == 4
        scene.verify_input()
        reports.append(dict(map=name, views=len(manifest['views']),
            triangles=[len(s) for s in owned], world_span=manifest['world_span'],
            edge_touched_views=manifest['edge_touched_views'],
            payload_sha256=manifest['payload_sha256']))
    fitted=bake(output/'bloodgulch-fitted',32,'bloodgulch',fit_projection=True)
    fitted_data=(output/'bloodgulch-fitted/base-views.bin').read_bytes()
    scene=Scene('bloodgulch');_,structures=source_structures(scene)
    source_data=primary.read_bytes()
    unchanged=0
    for view in fitted['views']:
        structure=structures[0 if view['team']=='blue' else 1]
        points=np.concatenate([p['xyz'][p['tris']].reshape(-1,3) for p in structure['parts']])
        xyz=render3d.to_camera(points,np.array(view['camera']),
            render3d.rotation(view['direction']*2*math.pi/32+math.pi))
        x=xyz[:,0]/xyz[:,2]*view['distance']
        z=-xyz[:,1]/xyz[:,2]*view['distance']
        span,centre=view['capture_span'],view['capture_vertical_offset']
        margin=span/48
        assert max(abs(x.min()),abs(x.max()))<=span/2-margin+1e-7
        assert z.min()>=centre-span/4+margin-1e-7 and z.max()<=centre+span/4-margin+1e-7
        start=view['offset'];frame=fitted_data[start:start+336]
        codes=[(b>>shift)&3 for b in frame[:288] for shift in (0,2,4,6)]
        border=codes[:48]+codes[-48:]+[codes[y*48+i] for y in range(24) for i in (0,47)]
        assert all(c==1 for c in border), 'fitted opaque silhouette reaches the stream boundary'
        original=source_data[start:start+336]
        unchanged+=frame==original
        if view['distance']==24 or (span==16 and centre==0):
            assert frame==original, 'fitting changed a view that already fits'
    assert fitted['edge_touched_views']==0 and unchanged>=64
    assert hashlib.sha256(primary.read_bytes()).hexdigest()==primary_hash
    result = dict(failures=0, maps=reports,
        fitted_blood_gulch=dict(views=192,edge_touched_views=0,unchanged_views=unchanged,
            widest_span=max(v['capture_span'] for v in fitted['views']),
            payload_sha256=fitted['payload_sha256']),
        scope='source asset preparation; Battle Creek runtime integration remains pending')
    (output/'profile-checks.json').write_text(json.dumps(result, indent=2)+'\n')
    print(json.dumps(result))


if __name__ == '__main__':
    main()
