"""Local opt-in art comparison, source invariants and legacy-profile gate.

PNGs are owned-input-derived LOCAL review artifacts, not uploads or game shots.
No ROM is built/changed. Numeric cue checks are not artistic acceptance.
"""
import sys
sys.dont_write_bytecode = True
from pathlib import Path
import contextlib
import hashlib
import io
import json
import math
import tempfile
import numpy as np
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'tools/assets'))
from visual_source import Scene
from base_visual_profiles import source_structures, layout_relationship
from bake_base_lod import bake, architectural_luminance, ARCHITECTURAL
import nes
import render3d

OUT = ROOT/'build/previews/base-art-readability'
ANGLES = 8
# Independent actual Mesen/shared NES palette expectations, in capture code order:
# black opaque / transparent / LIGHT gray $10 / DARK gray $2D (not sorted).
NEUTRAL_PALETTE = [0x0F, None, 0x10, 0x2D]
NEUTRAL_RGBA = np.array([[0, 0, 0, 255], [0, 0, 0, 0],
                         [173, 173, 173, 255], [79, 79, 79, 255]], dtype=np.uint8)
# Independently recorded source expectations, not inferred from candidate pixels.
EXPECTED = {
    'bloodgulch': dict(faces=[778, 778], vertices=[392, 392],
        anchors=[[40.2405014, -79.12319946, -.27598512], [95.68789673, -159.44900513, -.27598509]],
        roof=[2.92006397, 2.92006397], front=[6, 2],
        entrance_depths=[[6.094155348877535, 3.717382635484337, 2.9686035564155135],
                         [6.154597229378837, 4.184083797698628, 3.027936203622182]],
        geometry=['0187b2f9110c27fe5572c9cd379cc02ee21461751f4e6530782a35685616d87a',
                  'f11b47767d131bb540168e8ba0f7c7f51c6101e5734c22dacb7dcfffa9b0132b']),
    'beavercreek': dict(faces=[729, 689], vertices=[370, 355],
        anchors=[[-.85957599, 13.7645998, -.14380299], [29.05680084, 13.73209953, -.20570198]],
        roof=[3.09348464, 3.01387739], front=[0, 4],
        entrance_depths=[[11.996925830841064, 10.89096975326538, 10.475516483221183],
                         [12.025007247924805, 10.094902038574219, 10.371903370360323]],
        geometry=['d4debe05d6101946929456e9ee87e8c9864ddc4c1eec3b83aabc1ce1d706a5f9',
                  '0ac62b509999030d129a18e48f82482398308c2e40531e8a3ec4e7bec7d28b83']),
}


def digest_parts(parts):
    """Include shading inputs as well as geometry, including unselected terrain."""
    h = hashlib.sha256()
    for p in parts:
        for key in ('xyz', 'tris', 'uv', 'normals', 'source_rgb', 'light_uv', 'source_lightmap'):
            if p.get(key) is not None:
                h.update(key.encode()); h.update(p[key].tobytes())
        m = p['material']
        h.update(m['name'].encode())
        if m.get('image') is not None:
            h.update(m['image'].tobytes())
    return h.hexdigest()


def vertices(s):
    return np.unique(np.round(np.concatenate([
        p['xyz'][p['tris']].reshape(-1, 3) for p in s['parts']]), 4), axis=0)


def check_layout(name, structures):
    expected = EXPECTED[name]
    for i, s in enumerate(structures):
        assert sum(len(p['tris']) for p in s['parts']) == expected['faces'][i]
        assert len(vertices(s)) == expected['vertices'][i]
        np.testing.assert_allclose(s['anchor'], expected['anchors'][i], atol=1e-7, rtol=0)
        assert abs(s['bounds'][1][2]-expected['roof'][i]) < 1e-7
        assert s['source_geometry_sha256']==expected['geometry'][i]
    relation = layout_relationship(name, structures)
    if name == 'bloodgulch':
        # Independent hard-coded half-turn, not a search fitted to the candidate.
        matrix = np.diag([-1., -1., 1.])
        shift = np.array([135.67621994018555, -238.63236236572266, 0.])
        assert relation['linear'] == matrix.tolist() and relation['translation'] == shift.tolist()
        a, b = vertices(structures[0])@matrix.T+shift, vertices(structures[1])
        d = np.linalg.norm(a[:, None]-b[None], axis=2)
        # Source is layout-symmetric, not bit-exact. Pin the measured exceptions
        # instead of snapping them away or pretending every vertex matches .001.
        assert [int((d.min(axis)>.001).sum()) for axis in (0, 1)] == [7, 7]
        np.testing.assert_allclose([d.min(0).max(), d.min(1).max()], [.005813295160207742]*2, atol=1e-12)
        assert relation['vertex_tolerance']==.006
        # All vertices of each *triangle* must find the same source triangle;
        # matching bounds or a point cloud alone cannot prove matching openings.
        blue = np.concatenate([p['xyz'][p['tris']] for p in structures[0]['parts']])@matrix.T+shift
        red = np.concatenate([p['xyz'][p['tris']] for p in structures[1]['parts']])
        for tri in blue:
            error = np.linalg.norm(tri[None, :, None]-red[:, None], axis=-1)
            assert (error.min(2).max(1) < .006).any(), 'source triangle mirror mismatch'
        # Flag pivots intentionally do NOT coincide under this geometry transform.
        np.testing.assert_allclose(relation['anchor_residual'], [.25217819, .06015778, 0.], atol=1e-6)
        for direction in range(ANGLES):
            a = direction*2*math.pi/ANGLES
            b = ((direction+ANGLES//2)%ANGLES)*2*math.pi/ANGLES
            np.testing.assert_allclose(matrix@np.array([math.cos(a), math.sin(a), 0.]),
                                       [math.cos(b), math.sin(b), 0.], atol=1e-14)
    else:
        assert relation['symmetric_geometry'] is None and relation['symmetry_status']=='unverified'
        assert relation['linear'] is None  # unequal tessellation is not a surface-asymmetry proof
        assert structures[0]['source_geometry_sha256'] != structures[1]['source_geometry_sha256']
    return relation


def ray_depth(parts, camera, direction):
    """Independent double-sided Moller-Trumbore source intersection (no rasterizer)."""
    nearest = np.inf
    for p in parts:
        if p['material']['skip']:
            continue
        tri = p['xyz'][p['tris']]
        e1, e2 = tri[:, 1]-tri[:, 0], tri[:, 2]-tri[:, 0]
        h = np.cross(direction, e2); det = (e1*h).sum(1)
        inv = np.divide(1., det, out=np.zeros_like(det), where=np.abs(det)>1e-12)
        delta = camera-tri[:, 0]
        u = (delta*h).sum(1)*inv
        q = np.cross(delta, e1)
        v = (direction*q).sum(1)*inv
        t = (e2*q).sum(1)*inv
        keep = (np.abs(det)>1e-12) & (u>=-1e-7) & (v>=-1e-7) & (u+v<=1+1e-7) & (t>=.005)
        m = p['material']
        if m['alpha_test'] and m.get('image') is not None:
            uv = p['uv'][p['tris']]
            texuv = (uv[:, 0]*(1-u-v)[:, None]+uv[:, 1]*u[:, None]+uv[:, 2]*v[:, None])*m['scale']+m['offset']
            th, tw = m['image'].shape[:2]
            alpha = m['image'][np.floor(texuv[:, 1]*th).astype(int)%th,
                               np.floor(texuv[:, 0]*tw).astype(int)%tw, 3]
            keep &= alpha>128
        if keep.any():
            nearest = min(nearest, float(t[keep].min()))
    return nearest


def check_rays(item, structure, profile, angles=ANGLES):
    h, w = item['coverage'].shape
    samples = profile.get('samples', 1)
    angle = item['direction']*2*math.pi/angles
    basis = render3d.rotation(angle+math.pi)
    camera = np.array(item['camera'])
    # Rim, central recess/roof area, and distributed covered pixels, deterministically.
    covered = np.argwhere(item['coverage'])
    probes = [(0, 0), (h//2, w//2), (h//2-2, w//2)]
    probes += [tuple(covered[i]) for i in np.linspace(0, len(covered)-1, 5).astype(int)]
    for y, x in probes:
        depths = []
        for sy in range(samples):
            for sx in range(samples):
                u = (x+(sx+.5)/samples-w/2)*item['capture_span']/(w*item['distance'])
                v = (y+(sy+.5)/samples-h/2-item['capture_row_offset'])*item['capture_span']/(w*item['distance'])
                depths.append(ray_depth(structure['parts'], camera, basis[0]-u*basis[1]-v*basis[2]))
        covered_ray = sum(np.isfinite(depths)) >= samples*samples/2
        assert covered_ray == bool(item['coverage'][y, x]), 'independent ray coverage mismatch'
        expected = min(depths) if covered_ray else np.inf
        actual = item['source_depth'][y, x]
        assert (not np.isfinite(expected) and not np.isfinite(actual)) or abs(expected-actual)<1e-6


def check_filter_fixtures():
    # Same luminance survives an unrelated bright patch; no per-view exposure fit.
    rgba = np.full((9, 15, 4), 64, dtype=np.uint8); rgba[..., 3] = 255
    mask = np.ones((9, 15), bool); depth = np.full((9, 15), 10.); ids = np.ones((9, 15), int)
    a = architectural_luminance(rgba, mask, depth, ids, .3, 'bloodgulch')
    modified = rgba.copy(); modified[:, 10:, :3] = 230
    b = architectural_luminance(modified, mask, depth, ids, .3, 'bloodgulch')
    np.testing.assert_array_equal(a[:, :8], b[:, :8])
    # No bleed across a material boundary, a depth edge, or transparent holes.
    for boundary in ('material', 'depth', 'mask'):
        local_ids = ids.copy(); local_depth = depth.copy(); local_mask = mask.copy()
        if boundary == 'material': local_ids[:, 10:] = 2
        if boundary == 'depth': local_depth[:, 10:] = 15
        if boundary == 'mask': local_mask[:, 10:] = False
        c = architectural_luminance(modified, local_mask, local_depth, local_ids, .3, 'bloodgulch')
        np.testing.assert_allclose(c[:, 8:10], a[:, 8:10], atol=1e-12)
    # Meaningful source relief remains nonconstant, without stochastic detail.
    rgba[:, :, :3] = np.arange(15)[None, :, None]*5+24
    c = architectural_luminance(rgba, mask, depth, ids, .3, 'bloodgulch')
    assert np.all(np.diff(c[4])>0)
    np.testing.assert_array_equal(c, architectural_luminance(rgba, mask, depth, ids, .3, 'bloodgulch'))
    # A broad same-material/depth plane must attenuate pixelgrain, not just
    # desaturate it. Preserve the preceding low-frequency ramp/edge assertions.
    yy, xx = np.indices(mask.shape)
    rgba[..., :3] = (64+4*((xx+yy)%2*2-1))[..., None]
    grain = architectural_luminance(rgba, mask, depth, ids, .3, 'bloodgulch')
    source = nes.srgb_to_lab(rgba[..., :3])[..., 0]
    tone = ARCHITECTURAL['bloodgulch']
    unfiltered = 90*((source-tone['black'])/(tone['white']-tone['black']))**tone['exponent']
    grain_ratio = float(grain[2:-2, 2:-2].std()/unfiltered[2:-2, 2:-2].std())
    assert grain_ratio < .5, 'same-surface pixelgrain not attenuated'
    for args in ((OUT, 8, 'bloodgulch', True, 'unknown'),
                 (ROOT/'build/base-lod', 8, 'bloodgulch', True, 'architectural'),
                 (ROOT/'build/base-lod-fit', 8, 'bloodgulch', True, 'architectural')):
        try: bake(*args)
        except ValueError: pass
        else: raise AssertionError('invalid/unsafe candidate bake was accepted')
    with tempfile.TemporaryDirectory(dir=OUT) as folder:
        output = Path(folder)
        (output/'base-views.json').write_text('{"format": 2}')  # legacy predates style field
        try: bake(output, 8, 'bloodgulch', True, 'architectural')
        except ValueError as error: assert 'existing legacy' in str(error)
        else: raise AssertionError('candidate overwrote a legacy capture')
    return dict(same_surface_grain_std_ratio=grain_ratio,
                checks='fixed exposure; material/depth/mask isolation; monotonic low-frequency ramp; deterministic grain attenuation')


def check_png_palettes(name, captures, after):
    """Verify saved PNGs are exactly neutral, not merely neutral in the manifest.

    Hard-coded RGBs and code order reject hidden body tint, swapped grays, lifted
    black shadows and alpha changes across every team/direction/distance.
    """
    assert after['palette_pair']==[0x10, 0x2D]
    assert after['black_code']==0 and after['transparent_code']==1
    assert after['capture_style']=='architectural' and after['style_version']==2
    assert after['preview_palette_mode']=='shared-neutral-concrete'
    assert after['preview_palette_by_team']==dict.fromkeys(('blue', 'red'), NEUTRAL_PALETTE)
    np.testing.assert_array_equal(nes.NES[[0x0F, 0x10, 0x2D]], NEUTRAL_RGBA[[0, 2, 3], :3])
    counts = np.zeros(4, dtype=np.int64)
    for key, item in captures.items():
        team, distance, direction = key
        stem = f'{team}-d{distance}-a{direction}.png'
        image = Image.open(OUT/name/'after'/stem).convert('RGBA')
        h, w = item['codes'].shape
        actual = np.asarray(image.resize((w, h), Image.Resampling.NEAREST))
        scale = image.width//w
        np.testing.assert_array_equal(np.asarray(image), actual.repeat(scale, 0).repeat(scale, 1))
        np.testing.assert_array_equal(actual, NEUTRAL_RGBA[item['codes']])
        np.testing.assert_array_equal(actual[..., 0], actual[..., 1])
        np.testing.assert_array_equal(actual[..., 1], actual[..., 2])
        np.testing.assert_array_equal(actual[..., 3], item['coverage']*255)
        assert ((item['codes']==2) | (item['codes']==3)).any(), 'neutral concrete shades missing'
        counts += np.bincount(item['codes'].ravel(), minlength=4)
        original = np.asarray(Image.open(OUT/name/'before'/stem).convert('RGBA').resize((w, h), Image.Resampling.NEAREST))
        np.testing.assert_array_equal(original[..., 3], actual[..., 3])
        np.testing.assert_array_equal(actual[~item['coverage']], original[~item['coverage']])
    assert (counts>0).all(), 'black/transparent/lightgray/darkgray must all survive'
    return dict(views=len(captures), code_palette=NEUTRAL_PALETTE,
                rgba_by_code=NEUTRAL_RGBA.tolist(), texels_by_code=counts.tolist(),
                tinted_covered_texels=0)


def game_view(image, item, half_height):
    """56x40 solo / 56x24 split nearest sampling at 70deg horizontal FOV.

    Sampling-only neutral backdrop: not a terrain composite or emulator capture.
    """
    w, h = image.size
    focal = 56/(2*math.tan(math.radians(70)/2))
    plane_width = item['capture_span']*focal/item['distance']
    yy, xx = np.mgrid[:half_height*2, :56]
    u = np.floor((xx+.5-28)*w/plane_width+w/2).astype(int)
    v = np.floor((yy+.5-half_height)*w/plane_width+h/2+item['capture_row_offset']).astype(int)
    inside = (u>=0) & (u<w) & (v>=0) & (v<h)
    rgba = np.asarray(image)
    output = np.full((half_height*2, 56, 3), (38, 43, 49), dtype=np.uint8)
    sampled = rgba[np.clip(v, 0, h-1), np.clip(u, 0, w-1)]
    keep = inside & (sampled[..., 3]>0)
    output[keep] = sampled[keep, :3]
    return Image.fromarray(output)


def contact_sheets(name, before, after, captures):
    # Each row is a team/approach/distance, with SOURCE / BEFORE / CANDIDATE,
    # then paired solo/split samples. Both enlarged and 1:1 pairs are provided.
    selected = []
    for i, team in enumerate(('blue', 'red')):
        front = EXPECTED[name]['front'][i]
        for label, delta in (('front', 0), ('side-L', 2), ('rear', 4), ('side-R', 6)):
            for tier, distance in (('near', before['distances'][0]), ('far', before['distances'][-1])):
                selected.append((team, label, tier, distance, (front+delta)%ANGLES))
    w, h = before['width'], before['height']
    scale = 4 if w==48 else 2
    cell = w*scale+8; rowh = max(h*scale+28, 118)
    sheet = Image.new('RGB', (3*cell+4*120, 35+len(selected)*rowh), (18, 19, 24))
    draw = ImageDraw.Draw(sheet)
    draw.text((6, 3), f'{name}: SOURCE | LEGACY FIT | NEUTRAL CONCRETE; shared $0F/$10/$2D, no team tint; NOT game shots', fill='white')
    native = Image.new('RGB', (160+4*64, 22+len(selected)*55), (18, 19, 24))
    nd = ImageDraw.Draw(native)
    nd.text((2, 2), name+' neutral', fill='white')
    nd.text((162, 2), '1:1 solo pre/post | split pre/post', fill='white')
    for row, (team, label, tier, distance, direction) in enumerate(selected):
        key = (team, distance, direction); item = captures[key]
        stem = f'{team}-d{distance}-a{direction}.png'
        images = [Image.open(OUT/name/style/stem).convert('RGBA').resize((w, h), Image.Resampling.NEAREST)
                  for style in ('before', 'after')]
        source = Image.fromarray(item['rgba'].copy()); source.putalpha(Image.fromarray((item['coverage']*255).astype('uint8')))
        y = 30+row*rowh
        draw.text((4, y), f'{team.upper()} {label} {tier} d{distance} a{direction}', fill='white')
        for col, im in enumerate([source, *images]):
            bg = Image.new('RGB', im.size, (38, 43, 49)); bg.paste(im, mask=im.getchannel('A'))
            sheet.paste(bg.resize((w*scale, h*scale), Image.Resampling.NEAREST), (col*cell, y+18))
        for j, half in enumerate((20, 12)):
            for k, im in enumerate(images):
                game = game_view(im, item, half)
                col = j*2+k
                sheet.paste(game.resize((112, half*4), Image.Resampling.NEAREST), (3*cell+col*120, y+18))
                draw.text((3*cell+col*120, y+100), ('solo' if j==0 else 'split')+(' pre' if k==0 else ' post'), fill='white')
                native.paste(game, (160+col*64, 22+row*55))
        nd.text((2, 22+row*55), f'{team.upper()} {label}\n{tier} d{distance} a{direction}', fill='white')
    paths = [OUT/name/'before-after.png', OUT/name/'game-size-pairs.png']
    sheet.save(paths[0]); native.save(paths[1])
    # Reopen the final contact sheets too, not just the per-view PNGs. Body
    # panels must still match independently specified neutral code RGBs after
    # compositing and game-size sampling; labels/backdrops are not body tint.
    saved = np.asarray(Image.open(paths[0]).convert('RGB'))
    saved_native = np.asarray(Image.open(paths[1]).convert('RGB'))
    for row, (team, label, tier, distance, direction) in enumerate(selected):
        item = captures[(team, distance, direction)]
        rgba = NEUTRAL_RGBA[item['codes']]
        neutral = Image.fromarray(rgba)
        bg = Image.new('RGB', neutral.size, (38, 43, 49))
        bg.paste(neutral, mask=neutral.getchannel('A'))
        y = 30+row*rowh+18
        np.testing.assert_array_equal(saved[y:y+h*scale, 2*cell:2*cell+w*scale],
                                      np.asarray(bg.resize((w*scale, h*scale), Image.Resampling.NEAREST)))
        for j, half in enumerate((20, 12)):
            col = j*2+1
            expected = game_view(neutral, item, half)
            x, ny = 160+col*64, 22+row*55
            np.testing.assert_array_equal(saved_native[ny:ny+2*half, x:x+56], np.asarray(expected))
            x = 3*cell+col*120
            np.testing.assert_array_equal(saved[y:y+4*half, x:x+112],
                                          np.asarray(expected.resize((112, half*4), Image.Resampling.NEAREST)))
    return [str(p.relative_to(ROOT)) for p in paths]


def check_cues(name, captures, structures, profile):
    reports = []
    for i, s in enumerate(structures):
        key = (s['team'], profile['distances'][0], EXPECTED[name]['front'][i])
        item = captures[key]; codes = item['codes']; h, w = codes.shape
        # Independently identified source entrance rays in the original 48x24
        # plane: recess is behind the front facade, with dark source jambs.
        # These are geometric/shading cues, NOT a demand to paint a black rectangle.
        probes = ((23 if i==0 else 24), (19 if i==0 else 21), (16 if i==0 else 17)) if name=='bloodgulch' else (22, 24 if i==0 else 23, 29 if i==0 else 20)
        angle = item['direction']*math.pi/4; basis = render3d.rotation(angle+math.pi)
        camera = np.array(item['camera']); measured = []
        for x in probes:
            u = (x+.5-24)*profile['span']/(48*item['distance'])
            v = .5*profile['span']/(48*item['distance'])
            d = ray_depth(s['parts'], camera, basis[0]-u*basis[1]-v*basis[2])
            measured.append(d)
        np.testing.assert_allclose(measured, EXPECTED[name]['entrance_depths'][i], atol=1e-6, rtol=0)
        assert measured[0] > measured[2]+1., 'source entrance no longer recessed from facade'
        # Project the same reference rays into the fitted grid, not guessed boxes.
        pixels = []
        for x in probes:
            px = int((x+.5-24)*profile['span']/48/item['capture_span']*w+w/2)
            py = int(.5*profile['span']/48/item['capture_span']*w+h/2+item['capture_row_offset'])
            assert item['coverage'][py, px]
            pixels.append([py, px, int(codes[py, px])])
        # Roof's top silhouette is the source mask, never an added trim line.
        roof = item['coverage'] & ~np.pad(item['coverage'][:-1], ((1, 0), (0, 0)))
        assert roof.any() and np.any(codes[roof]!=1)
        assert len(np.unique(np.nonzero(roof)[0]))>=3, 'source stepped/sloped roofline lost'
        assert np.count_nonzero((codes[roof]==2) | (codes[roof]==3)) >= roof.sum()/2, 'roofline lost in black'
        cy, cx = pixels[0][:2]
        aperture = codes[cy-2:cy+3, cx-2:cx+3]
        source_lstar = nes.srgb_to_lab(item['rgba'][cy-2:cy+3,cx-2:cx+3,:3])[...,0]
        assert (aperture==0).sum()>=2 and (aperture==3).sum()>=2, 'source entrance edge contrast lost'
        assert source_lstar.min()<12, 'dark cue is not supported by source shading'
        if name=='bloodgulch':
            assert pixels[1][2]==0 and pixels[0][2]==3, 'source dark jamb/recess distinction lost'
        assert np.any(codes==2), 'no light concrete plane survives this approach'
        assert len(np.unique(codes[item['coverage']]))==3, 'all shading flattened'
        # Actual saved-PNG contrast, not just code occupancy: the source dark
        # doorway/jamb remains opaque black against neutral $2D concrete.
        stem = f'{s["team"]}-d{item["distance"]}-a{item["direction"]}.png'
        png = np.asarray(Image.open(OUT/name/'after'/stem).convert('RGBA').resize((w, h), Image.Resampling.NEAREST))
        doorway = png[cy-2:cy+3, cx-2:cx+3]
        black = np.all(doorway==[0, 0, 0, 255], axis=-1)
        darkgray = np.all(doorway==[79, 79, 79, 255], axis=-1)
        assert black.sum()>=2 and darkgray.sum()>=2, 'saved black doorway/concrete contrast lost'
        np.testing.assert_array_equal(png[roof], NEUTRAL_RGBA[codes[roof]])
        reports.append(dict(team=s['team'], entrance_depths=measured, cue_pixels=pixels,
                            roof_texels=int(roof.sum()), highlight_texels=int((codes==2).sum()),
                            dark_entrance_texels=int((aperture==0).sum()),
                            png_doorway_black_texels=int(black.sum()), png_doorway_darkgray_texels=int(darkgray.sum()),
                            png_black_to_darkgray_rgb_step=79))
    return reports


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    filter_checks = check_filter_fixtures()
    primary = ROOT/'build/base-lod/base-views.bin'
    primary_hash = hashlib.sha256(primary.read_bytes()).hexdigest()
    reports = []
    for name in EXPECTED:
        scene = Scene(name); original = digest_parts(scene.parts)
        profile, structures = source_structures(scene)
        relation = check_layout(name, structures)
        captures = {}; comparisons = []
        def observe_before(item, codes, lit):
            captures[(item['team'], item['distance'], item['direction'])] = dict(item, legacy_codes=codes.copy())
        def observe_after(item, codes, lit):
            key = (item['team'], item['distance'], item['direction']); old = captures[key]
            for field in ('camera', 'capture_span', 'capture_vertical_offset', 'capture_row_offset', 'depth'):
                assert old[field] == item[field], field+' changed'
            for field in ('rgba', 'coverage', 'source_depth'):
                np.testing.assert_array_equal(old[field], item[field])
            np.testing.assert_array_equal(codes==1, ~old['coverage'])
            # Shared map exposure and neutral thresholds, including both teams.
            levels = nes.NES_LAB[[15, *profile['palette_pair']], 0]
            expected = np.array([0, 2, 3], dtype=np.uint8)[((lit[..., None]-levels)**2).argmin(-1)]
            expected[~old['coverage']] = 1
            np.testing.assert_array_equal(codes, expected)
            old.update(codes=codes.copy(), materials=item['materials'])
            s = structures[0 if item['team']=='blue' else 1]
            check_rays(item, s, profile)
            comparisons.append(int((codes!=old['legacy_codes']).sum()))
        with contextlib.redirect_stdout(io.StringIO()):
            before = bake(OUT/name/'before', ANGLES, name, True, capture_observer=observe_before)
            after = bake(OUT/name/'after', ANGLES, name, True, 'architectural', observe_after)
        assert before['structures']==after['structures'], 'geometry/anchor metadata changed'
        assert after['edge_touched_views']==0
        assert after['fixed_exposure']==ARCHITECTURAL[name]
        assert sum(comparisons)>0, 'candidate is a no-op'
        png_checks = check_png_palettes(name, captures, after)
        cues = check_cues(name, captures, structures, profile)
        assert digest_parts(scene.parts)==original, 'source or terrain/shading inputs mutated'
        scene.verify_input()
        paths = contact_sheets(name, before, after, captures)
        png_hashes = {p:hashlib.sha256((ROOT/p).read_bytes()).hexdigest() for p in paths}
        manifests = [OUT/name/style/'base-views.json' for style in ('before', 'after')]
        manifest_hashes = {str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in manifests}
        reports.append(dict(map=name, views=len(comparisons), changed_colour_texels=sum(comparisons),
            before_sha256=before['payload_sha256'], after_sha256=after['payload_sha256'],
            source_sha256=scene.input_sha256, source_geometry_sha256=[s['source_geometry_sha256'] for s in structures],
            scene_geometry_shading_sha256=original, layout=relation, cues=cues, png_checks=png_checks,
            contact_sheet_neutral_panels_checked=16, game_size_neutral_panels_checked=32,
            pngs=paths, png_sha256=png_hashes, manifest_sha256=manifest_hashes))
    # Run the unchanged baseline entrypoint too. Keep its detailed diagnostics local.
    import test_base_visual_profiles
    log = io.StringIO()
    with contextlib.redirect_stdout(log):
        test_base_visual_profiles.main()
    (OUT/'base-profiles.log').write_text(log.getvalue())
    assert hashlib.sha256(primary.read_bytes()).hexdigest()==primary_hash
    result = dict(failures=0, maps=reports, primary_legacy_sha256=primary_hash, filter_checks=filter_checks,
        gates='exact legacy/source RGB/mask/depth/projection/anchor preservation; independent rays, source layout/roof/entrance expectations; saved PNG shared neutral palette and opaque black doorway contrast; base-profiles unchanged',
        limits='Local sampling previews only. No visual/hardware acceptance, terrain recoloring or ROM changes. Both-ROM consumption of source symmetry contract remains an integration gate.')
    (OUT/'checks.json').write_text(json.dumps(result, indent=2)+'\n')
    for r in reports:
        print(f"{r['map']}: {r['views']} exact source-preservation views; candidate {r['after_sha256']}; sheets: {', '.join(r['pngs'])}")
        print(json.dumps({key:r[key] for key in ('map', 'before_sha256', 'png_sha256', 'manifest_sha256', 'png_checks', 'cues')}))
    print(json.dumps(dict(filter_checks=filter_checks, checks_sha256=hashlib.sha256((OUT/'checks.json').read_bytes()).hexdigest())))
    print('base-profiles passed unchanged; local cue checks are not artistic acceptance. Receipt: '+str((OUT/'checks.json').relative_to(ROOT)))


if __name__ == '__main__':
    main()
