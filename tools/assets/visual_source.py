"""Bounded read-only visual BSP, materials and landmark input for NES map builds.

All outputs are owned-media-derived and local. This module does not change the
Classic collision grids or reuse another project's generated visual assets.
"""
import json
import math
from pathlib import Path
import struct
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
import halo_load
import numpy as np
import render3d

ROOT = Path(__file__).resolve().parents[2]
VERSION = 1


def water_material(group, name):
    """Use shader identity or water words, not substrings of a map name."""
    if group == 'swat':
        return True
    leaf = name.lower().rsplit('\\', 1)[-1]
    words = set(leaf.replace('_', ' ').replace('-', ' ').split())
    return not words.intersection({'bed', 'riverbed', 'streambed'}) and bool(
        words.intersection({'water', 'waterfall', 'waterfalls', 'stream', 'river', 'creek'}))


def finite(values, label):
    result = np.asarray(values, dtype=np.float64)
    if not np.isfinite(result).all():
        raise ValueError('non-finite ' + label)
    return result


def environment(ctx, tag):
    """Keep base UVs and spatial lighting separate; record omitted shader stages."""
    if tag.group_name != 'senv':
        result = render3d.material(ctx, tag)
        result['approximations'] = ['static transparent first-map recipe']
        return result
    f = ctx.fields('ShaderEnvironment')
    image, name = render3d._bitmap(ctx, tag.address + f['base map'])
    if image is None:
        raise ValueError('environment base bitmap missing: ' + tag.name)
    omitted = []
    for field in ['primary detail map', 'secondary detail map', 'micro detail map',
                  'bump map', 'reflection cube map', 'map']:
        dependency = ctx.dependency(tag.address + f[field])
        if dependency is not None:
            omitted.append(field + ': ' + dependency.name)
    # The offline source view retains diffuse textures and spatial lightmaps.
    # View-dependent reflection/bump and animated stages need separate recipes.
    return dict(name=tag.name, group=tag.group_name, image=image, bitmap=name,
                scale=np.ones(2), offset=np.zeros(2), lit=False, layers=[],
                blend=None, multi=None, alpha_test=bool(ctx.u16(tag.address + f['shader environment flags']) & 1),
                skip=False, tint=None, source_lighting=True, approximations=omitted)


class Scene:
    def __init__(self, cache_name, folder=halo_load.XBOX_MAPS):
        self.ctx = halo_load.Cache(cache_name, folder)
        self.input_sha256 = halo_load.sha(self.ctx.path)
        self.stat = self.ctx.path.stat()
        self.name = cache_name
        self.parts = []
        self.materials = []
        self.landmarks = []
        self._read_bsp()
        self._read_landmarks()
        self.verify_input()

    def verify_input(self):
        current = self.ctx.path.stat()
        if (current.st_size, current.st_mtime_ns) != (self.stat.st_size, self.stat.st_mtime_ns):
            raise ValueError('source map changed during extraction')
        if halo_load.sha(self.ctx.path) != self.input_sha256:
            raise ValueError('source map content changed during extraction')

    def floor_at(self, x, y):
        """Highest upward render surface at an XY sample, in source units."""
        found = []
        for part in self.parts:
            points = part['xyz'][part['tris']]
            normals = part['normals'][part['tris']].mean(axis=1)
            chosen = (normals[:, 2] > .5) & (points[:, :, 0].min(1) <= x) & (points[:, :, 0].max(1) >= x)
            chosen &= (points[:, :, 1].min(1) <= y) & (points[:, :, 1].max(1) >= y)
            p = points[chosen]
            if not len(p):
                continue
            a, b, c = p[:, 0], p[:, 1], p[:, 2]
            det = (b[:, 1]-c[:, 1])*(a[:, 0]-c[:, 0])+(c[:, 0]-b[:, 0])*(a[:, 1]-c[:, 1])
            good = np.abs(det) > 1e-9
            det = np.where(good, det, 1)
            w0 = ((b[:, 1]-c[:, 1])*(x-c[:, 0])+(c[:, 0]-b[:, 0])*(y-c[:, 1]))/det
            w1 = ((c[:, 1]-a[:, 1])*(x-c[:, 0])+(a[:, 0]-c[:, 0])*(y-c[:, 1]))/det
            w2 = 1-w0-w1
            keep = good & (np.minimum(np.minimum(w0, w1), w2) >= -1e-6)
            found.extend((w0*a[:, 2]+w1*b[:, 2]+w2*c[:, 2])[keep].tolist())
        if not found:
            raise ValueError('camera sample has no source floor')
        return max(found)

    def _read_bsp(self):
        ctx = self.ctx
        bsp, _, _ = ctx.cache.load_bsp(0)
        bf = ctx.fields('ScenarioStructureBSP')
        lf = ctx.fields('ScenarioStructureBSPLightmap')
        mf = ctx.fields('ScenarioStructureBSPMaterial')
        count, pointer = struct.unpack('<iI', ctx.read(bsp.address + bf['surfaces'], 8))
        if not 0 < count <= 100000:
            raise ValueError('render surface count outside bound')
        surfaces = np.frombuffer(ctx.read(pointer, count*6), '<i2').reshape(-1, 3).astype(np.int64)
        lightmap_tag = ctx.dependency(bsp.address + bf['lightmaps bitmap'])
        page_count = ctx.bitmap_count(lightmap_tag) if lightmap_tag else 0
        pages = {}
        total_vertices = 0
        for lightmap in ctx.block(bsp.address + bf['lightmaps'], 'ScenarioStructureBSPLightmap', 256):
            page = ctx.i16(lightmap + lf['bitmap'])
            for address in ctx.block(lightmap + lf['materials'], 'ScenarioStructureBSPMaterial', 4096):
                raw = ctx.read(address, ctx.defs.size('ScenarioStructureBSPMaterial'))
                first, ntri = struct.unpack_from('<ii', raw, mf['surfaces'])
                nv = struct.unpack_from('<I', raw, mf['rendered vertices count'])[0]
                nl = struct.unpack_from('<I', raw, mf['lightmap vertices count'])[0]
                size, _, _, vp, _ = struct.unpack_from('<iIIII', raw, mf['compressed vertices'])
                if not ntri:
                    continue
                if not 0 <= first < first+ntri <= count or not 0 < nv <= 65535:
                    raise ValueError('render material bounds invalid')
                if size < nv*32 or size > 8 << 20 or not vp or total_vertices+nv > 200000:
                    raise ValueError('render vertex payload bounds invalid')
                data = np.frombuffer(ctx.read(vp, nv*32), dtype=np.dtype([
                    ('xyz', '<f4', 3), ('normal', '<u4'), ('binormal', '<u4'),
                    ('tangent', '<u4'), ('uv', '<f4', 2)]))
                xyz, uv = finite(data['xyz'], 'position'), finite(data['uv'], 'texture coordinate')
                normals = np.array([render3d.unpack_normal(int(n)) for n in data['normal']])
                triangles = surfaces[first:first+ntri].copy()
                if triangles.min() < 0 or triangles.max() >= nv:
                    raise ValueError('render triangle references invalid vertex')
                shader = ctx.dependency(address + mf['shader'])
                if shader is None:
                    raise ValueError('render material has no shader')
                material = environment(ctx, shader)
                ambient = finite(struct.unpack_from('<3f', raw, mf['ambient color']), 'ambient light')
                lighting = np.broadcast_to(ambient, (nv, 3)).copy()
                nlight = struct.unpack_from('<h', raw, mf['distant light count'])[0]
                if not 0 <= nlight <= 2:
                    raise ValueError('distant light count outside bound')
                for i in range(nlight):
                    colour = finite(struct.unpack_from('<3f', raw, mf[f'distant light {i} color']), 'light colour')
                    direction = finite(struct.unpack_from('<3f', raw, mf[f'distant light {i} direction']), 'light direction')
                    lighting += np.maximum(0., -normals @ direction)[:, None]*colour
                lighting = np.clip(lighting, 0, 1)
                light_uv, light_image = np.zeros((nv, 2)), None
                if 0 <= page < page_count and nl >= nv:
                    if size < nv*32+nl*8:
                        raise ValueError('lightmap vertex payload bounds invalid')
                    packed = np.frombuffer(ctx.read(vp+nv*32, nv*8), dtype=np.dtype([
                        ('normal', '<u4'), ('uv', '<i2', 2)]))
                    light_uv = packed['uv'].astype(np.float64)/32767.
                    if page not in pages:
                        pages[page] = np.asarray(ctx.image(lightmap_tag, page, target=1024), dtype=np.float64)
                    light_image = pages[page]
                    lighting = render3d.sample(light_image, light_uv, clamp=True)[..., :3]/255.
                index = len(self.parts)
                part = dict(xyz=xyz, normals=normals, uv=uv, tris=triangles,
                            material=material, object_id=index+1, source_rgb=lighting,
                            light_uv=light_uv, source_lightmap=light_image)
                self.parts.append(part)
                self.materials.append(dict(index=index, shader=shader.name, group=shader.group_name,
                    bitmap=material.get('bitmap'), vertices=nv, triangles=ntri,
                    lightmap_page=page if light_image is not None else None,
                    bounds_min=xyz.min(0).tolist(), bounds_max=xyz.max(0).tolist(),
                    omitted_stages=material.get('approximations', []),
                    water=water_material(shader.group_name, shader.name)))
                total_vertices += nv
        if not self.parts:
            raise ValueError('no visual geometry found')
        self.lightmap_pages = pages

    def _read_landmarks(self):
        ctx = self.ctx
        sf, of = ctx.fields('ScenarioScenery'), ctx.fields('Object')
        fields = ctx.fields('Scenario')
        palettes = []
        for address in ctx.block(ctx.cache.scenario.address + fields['scenery palette'], 'ScenarioSceneryPalette', 1024):
            tag = ctx.dependency(address)
            model = ctx.dependency(tag.address + of['model']) if tag else None
            collision = ctx.dependency(tag.address + of['collision model']) if tag else None
            palettes.append((tag, model, collision))
        for index, address in enumerate(ctx.block(ctx.cache.scenario.address + fields['scenery'], 'ScenarioScenery', 8192)):
            kind = ctx.i16(address + sf['type'])
            if not 0 <= kind < len(palettes):
                raise ValueError('scenery palette index outside bound')
            tag, model, collision = palettes[kind]
            if tag is None:
                continue
            position = finite(ctx.f32(address + sf['position'], 3), 'scenery position')
            angles = finite(ctx.f32(address + sf['rotation'], 3), 'scenery rotation')
            name = tag.name.lower()
            family = ('rock' if any(k in name for k in ('rock', 'boulder')) else
                      'tree' if 'tree' in name else
                      'foliage' if any(k in name for k in ('fern', 'shrub', 'plant', 'grass', 'broadleaf')) else
                      'team_marker' if 'beacon' in name or 'flag_base' in name else 'structure_detail')
            flags = ctx.u16(address + sf['not placed'])
            self.landmarks.append(dict(id=f'scenery:{index}', source_tag=tag.name,
                model=model.name if model else None, position=position.tolist(), rotation=angles.tolist(),
                family=family, not_placed_flags=flags, source_collision=collision is not None,
                # Visual foliage remains separate from Classic collision.
                collision_policy='preserve_existing_grid', team='red' if 'red' in name else 'blue' if 'blue' in name else None))

    def write(self, out):
        out = Path(out)
        out.mkdir(parents=True, exist_ok=True)
        mesh = []
        for part in self.parts:
            mesh.append({key: part[key].tolist() for key in
                ['xyz', 'normals', 'uv', 'tris', 'source_rgb', 'light_uv']})
        definitions = {path.name: halo_load.sha(path) for path in sorted(halo_load.INVADER_DEFS.glob('*.json'))}
        tools = {name: halo_load.sha(Path(__file__).parent/name) for name in
                 ['visual_source.py', 'render3d.py', 'halo_load.py']}
        receipt = dict(version=VERSION, cache=self.name, input_sha256=self.input_sha256,
            definition_sha256=definitions, extractor_sha256=tools,
            vertices=sum(len(p['xyz']) for p in self.parts), triangles=sum(len(p['tris']) for p in self.parts),
            materials=self.materials, lightmap_pages=len(self.lightmap_pages), landmarks=self.landmarks,
            basis='source X,Y horizontal; Z up; radians for scenery yaw,pitch,roll',
            notes='Diffuse base texture plus spatial lightmap retained; omitted shader stages are enumerated per material.')
        for name, data in [('mesh.json', mesh), ('receipt.json', receipt)]:
            target = out / name
            if target.is_symlink():
                raise ValueError('visual output must not be a link')
            target.write_text(json.dumps(data, allow_nan=False, separators=(',', ':'))+'\n', encoding='utf-8')
        self.verify_input()
        return receipt


if __name__ == '__main__':
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('map', default='bloodgulch', nargs='?')
    args = parser.parse_args()
    scene = Scene(args.map)
    receipt = scene.write(ROOT / 'private/visual-source' / args.map)
    print(json.dumps({k: receipt[k] for k in ['cache', 'vertices', 'triangles', 'lightmap_pages']}, indent=2))
