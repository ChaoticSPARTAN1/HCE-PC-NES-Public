"""Small offline mesh renderer for Halo CE compiled models (bake-only, not a game renderer).

Provenance: model parsing, near clipping and the triangle rasteriser are adapted
from HaloSNES-SuperFX/tools/render_presentation.py (model(), material(),
render(), weapon()); skinning maths is from HaloSNES-SuperFX/tools/
study_actor_pose.py (copied in halo_ref/anim.py). Changes here: vectorised
skinning, region-permutation markers, shader-model multipurpose maps (self
illumination / colour change), per-object id + depth buffers, simple key light.
"""
import math
import struct

import numpy as np
from PIL import Image

from halo_ref import anim


def rotation(yaw=0., pitch=0., roll=0.):
    cy, sy, cp, sp, cr, sr = math.cos(yaw), math.sin(yaw), math.cos(pitch), math.sin(pitch), math.cos(roll), math.sin(roll)
    return np.array(((cy*cp, sy*cr-cy*sp*sr, cy*sp*cr+sy*sr),
                     (-sy*cp, sy*sp*sr+cy*cr, cy*sr-sy*sp*cr), (-sp, -cp*sr, cp*cr)))


def unpack_normal(n):
    def signed(v, b):
        return (v-(1 << b) if v & (1 << (b-1)) else v)/((1 << (b-1))-1)
    return signed(n & 2047, 11), signed((n >> 11) & 2047, 11), signed((n >> 22) & 1023, 10)


def _bitmap(ctx, at, target=512):
    tag = ctx.dependency(at)
    if tag is None or tag.group_name != 'bitm':
        return None, None
    try:
        return np.asarray(ctx.image(tag, target=target), dtype=np.float64), tag.name
    except Exception:  # unsupported format: treat as missing
        return None, tag.name


def material(ctx, tag, colour_change=None, overrides=None):
    for key, ov in (overrides or {}).items():
        if key in tag.name:
            m = dict(name=tag.name, group=tag.group_name, image=None, scale=np.ones(2), offset=np.zeros(2),
                     lit=ov.get('lit', False), layers=[], blend=None, multi=None, alpha_test=False,
                     skip=ov.get('skip', False), tint=None, flat=np.array(ov.get('color', (1, 1, 1)))*255)
            return m
    m = dict(name=tag.name, group=tag.group_name, image=None, scale=np.ones(2), offset=np.zeros(2), lit=False,
             layers=[], blend=None, multi=None, alpha_test=False, skip=False, tint=None)
    if tag.group_name == 'soso':
        f = ctx.fields('ShaderModel')
        m['lit'] = True
        flags = ctx.u16(tag.address+f['shader model flags'])
        m['alpha_test'] = not flags & 4
        m['image'], m['bitmap'] = _bitmap(ctx, tag.address+f['base map'])
        if m['image'] is not None and m['alpha_test']:
            a = m['image'][..., 3]
            # base-map alpha that is not a cut-out mask (continuous values) is a
            # specular/reflection mask in practice: do not punch holes with it
            if ((a > 24) & (a < 232)).mean() > .1 or (a < 128).mean() > .9:
                m['alpha_test'] = False
        m['multi'], _ = _bitmap(ctx, tag.address+f['multipurpose map'])
        m['xbox_multi'] = True
        s = ctx.f32(tag.address+f['map u scale'], 2)
        m['scale'] = np.array([v or 1. for v in s])
        m['colour_change'] = colour_change
    elif tag.group_name in ('schi', 'sotr', 'scex'):
        kind = {'schi': 'ShaderTransparentChicago', 'sotr': 'ShaderTransparentGeneric',
                'scex': 'ShaderTransparentChicagoExtended'}[tag.group_name]
        f = ctx.fields(kind)
        mkind = 'ShaderTransparentChicagoMap' if tag.group_name != 'sotr' else 'ShaderTransparentGenericMap'
        mf = ctx.fields(mkind)
        key = 'maps' if 'maps' in f else '4 stage maps'
        rows = ctx.block(tag.address+f[key], mkind, 16)
        m['blend'] = ctx.u16(tag.address+f['framebuffer blend function'])
        for a in rows[:1]:
            img, _ = _bitmap(ctx, a+mf['map'])
            if img is None:
                continue
            s = ctx.f32(a+mf['map u scale'], 2)
            o = ctx.f32(a+mf['map u offset'], 2)
            m['image'] = img
            m['scale'] = np.array([v or 1. for v in s])
            m['offset'] = np.array(o)
        if m['image'] is None:
            m['skip'] = True
    else:
        m['skip'] = True  # glass/meter/plasma/environment: not baked
    return m


def sample(texture, uv, clamp=False):
    th, tw = texture.shape[:2]
    x = np.floor(uv[..., 0]*tw).astype(np.int64)
    y = np.floor(uv[..., 1]*th).astype(np.int64)
    if clamp:
        x, y = np.clip(x, 0, tw-1), np.clip(y, 0, th-1)
    else:
        x, y = x % tw, y % th
    return texture[y, x]


class Model:
    def __init__(self, ctx, name, permutation=0, colour_change=None, lod='super high', overrides=None):
        tag = ctx.tag('mode', name)
        assert tag is not None, name
        self.name = name
        f = ctx.fields('Model')
        pf = ctx.fields('ModelGeometryPart')
        us, vs = ctx.f32(tag.address+f['base map u scale'], 2)
        uvscale = np.array((us or 1., vs or 1.))
        self.materials = [material(ctx, ctx.dependency(a), colour_change, overrides)
                          for a in ctx.block(tag.address+f['shaders'], 'ModelShaderReference', 256)]
        geometries = ctx.block(tag.address+f['geometries'], 'ModelGeometry', 512)
        nf = ctx.fields('ModelNode')
        self.nodes = []
        for a in ctx.block(tag.address+f['nodes'], 'ModelNode', 128):
            self.nodes.append(dict(name=ctx.read(a, 32).split(b'\0')[0].decode('ascii'),
                                   parent=ctx.i16(a+nf['parent node index']),
                                   default_rotation=tuple(ctx.f32(a+nf['default rotation'], 4)),
                                   default_translation=tuple(ctx.f32(a+nf['default translation'], 3)),
                                   inverse=struct.unpack('<13f', ctx.read(a+nf['scale'], 52))))
        rf = ctx.fields('ModelRegion')
        pp = ctx.fields('ModelRegionPermutation')
        mk = ctx.fields('ModelRegionPermutationMarker')
        selected = set()
        self.markers = {}
        lods = ['super high', 'high', 'medium', 'low', 'super low']
        lods = lods[lods.index(lod):] + lods[:lods.index(lod)][::-1]
        for region in ctx.block(tag.address+f['regions'], 'ModelRegion', 64):
            perms = ctx.block(region+rf['permutations'], 'ModelRegionPermutation', 64)
            if not perms:
                continue
            p = perms[min(permutation, len(perms)-1)]
            for l in lods:
                index = ctx.i16(p+pp[l])
                if index >= 0:
                    selected.add(index)
                    break
            for a in ctx.block(p+pp['markers'], 'ModelRegionPermutationMarker', 64):
                mname = ctx.read(a, 32).split(b'\0')[0].decode('ascii')
                self.markers.setdefault(mname, (ctx.i16(a+mk['node index']),
                                                np.array(ctx.f32(a+mk['translation'], 3)),
                                                tuple(ctx.f32(a+mk['rotation'], 4))))
        mf = ctx.fields('ModelMarker')
        mi = ctx.fields('ModelMarkerInstance')
        for a in ctx.block(tag.address+f['markers'], 'ModelMarker', 256):
            mname = ctx.read(a, 32).split(b'\0')[0].decode('ascii')
            inst = ctx.block(a+mf['instances'], 'ModelMarkerInstance', 64)
            if inst:
                node = ctx.read(inst[0]+mi['node index'], 1)[0]
                self.markers.setdefault(mname, (node, np.array(ctx.f32(inst[0]+mi['translation'], 3)),
                                                tuple(ctx.f32(inst[0]+mi['rotation'], 4))))
        self.parts = []
        for index in sorted(selected):
            for address in ctx.block(geometries[index]+ctx.fields('ModelGeometry')['parts'], 'ModelGeometryPart', 256):
                raw = ctx.read(address, ctx.defs.size('ModelGeometryPart'))
                shader = struct.unpack_from('<h', raw, pf['shader index'])[0]
                nv, entry, nt, ip = [struct.unpack_from('<I', raw, pf[k])[0]
                                     for k in ('vertex count', 'vertex offset', 'triangle count', 'triangle offset')]
                vp = struct.unpack('<I', ctx.read(entry+4, 4))[0]
                data = np.frombuffer(ctx.read(vp, nv*32), dtype=np.dtype([
                    ('p', '<f4', 3), ('n', '<u4'), ('b', '<u4'), ('t', '<u4'), ('uv', '<i2', 2),
                    ('n0', 'i1'), ('n1', 'i1'), ('w', '<u2')]))
                normals = np.array([unpack_normal(int(n)) for n in data['n']])
                uv = data['uv'].astype(np.float64)/32767*uvscale
                w = data['w'].astype(np.int64)
                weight = (w & 32767)/32767 - (w >> 15)
                n0 = data['n0'].astype(np.int64)
                n1 = data['n1'].astype(np.int64)
                idx = struct.unpack('<'+'H'*(nt+2), ctx.read(ip, (nt+2)*2))
                tris = []
                for i in range(nt):
                    a, b, c = idx[i:i+3]
                    if i & 1:
                        a, b = b, a
                    if 0xffff in (a, b, c) or len({a, b, c}) < 3:
                        continue
                    tris.append((a, b, c))
                self.parts.append(dict(xyz=data['p'].astype(np.float64), normals=normals, uv=uv,
                                       node0=np.where(n0 >= 0, n0//3, -1), node1=np.where(n1 >= 0, n1//3, -1),
                                       weight=weight, tris=np.array(tris, dtype=np.int64).reshape(-1, 3),
                                       material=self.materials[shader]))

    def posed(self, world, object_id=1):
        """world: list of 4x4 node matrices (graph space) aligned with self.nodes"""
        skin = np.array([np.array(anim.multiply(w, anim.inverse_bind(n['inverse']))) for w, n in zip(world, self.nodes)])
        out = []
        for p in self.parts:
            ma = skin[np.maximum(p['node0'], 0)]
            mb = skin[np.maximum(p['node1'], 0)]
            wa = np.where(p['node0'] >= 0, p['weight'], 0.)[:, None]
            wb = np.where(p['node1'] >= 0, 1-p['weight'], 0.)[:, None]
            h = np.column_stack((p['xyz'], np.ones(len(p['xyz']))))
            pa = np.einsum('nij,nj->ni', ma, h)[:, :3]
            pb = np.einsum('nij,nj->ni', mb, h)[:, :3]
            xyz = wa*pa+wb*pb
            na = np.einsum('nij,nj->ni', ma[:, :3, :3], p['normals'])
            nb = np.einsum('nij,nj->ni', mb[:, :3, :3], p['normals'])
            nn = wa*na+wb*nb
            nn /= np.maximum(np.linalg.norm(nn, axis=1, keepdims=True), 1e-9)
            out.append(dict(p, xyz=xyz, normals=nn, object_id=object_id))
        return out

    def static(self, object_id=1):
        world = anim.hierarchy(self.nodes, [(n['default_rotation'], n['default_translation'], 1) for n in self.nodes])
        return self.posed(world, object_id), world

    def marker(self, name, world):
        if name not in self.markers:
            return None
        node, t, _ = self.markers[name]
        m = np.array(world[node])
        return m[:3, :3]@t+m[:3, 3]

    def marker_matrix(self, name, world):
        """4x4 world matrix of a marker (node matrix x marker local transform)"""
        node, t, q = self.markers[name]
        return np.array(anim.multiply(world[node], anim.orientation(q, t)))

    def transformed(self, posed_parts, matrix):
        out = []
        for p in posed_parts:
            xyz = p['xyz']@matrix[:3, :3].T+matrix[:3, 3]
            nn = p['normals']@matrix[:3, :3].T
            out.append(dict(p, xyz=xyz, normals=nn))
        return out


def clip_near(poly, near):
    out = []
    for a, b in zip(poly, np.roll(poly, -1, axis=0)):
        ia, ib = a[2] >= near, b[2] >= near
        if ia:
            out.append(a)
        if ia != ib:
            out.append(a+(b-a)*((near-a[2])/(b[2]-a[2])))
    return np.asarray(out)


LIGHT = np.array((-.35, -.45, .82))  # camera space: from upper-left-front


def to_camera(xyz, camera, basis):
    delta = (xyz-np.asarray(camera))@basis.T
    return np.column_stack((-delta[:, 1], -delta[:, 2], delta[:, 0]))


def project(point, size, camera=(0, 0, 0), basis=None, fov=math.radians(70), horizontal=True):
    width, height = size
    basis = np.eye(3) if basis is None else basis
    c = to_camera(np.asarray(point)[None], camera, basis)[0]
    focal = (width if horizontal else height)/(2*math.tan(fov/2))
    return c[0]/c[2]*focal+width/2, c[1]/c[2]*focal+height/2, c[2]


def render(parts, size=(640, 480), camera=(0., 0., 0.), basis=None, fov=math.radians(70), horizontal=True,
           ambient=.5, diffuse=.75, spec=.35, emissive_only=False, depth_test=True):
    """returns dict(rgba float HxWx4 (0-255), depth HxW, ids HxW, glow HxW)"""
    width, height = size
    basis = np.eye(3) if basis is None else basis
    image = np.zeros((height, width, 4))
    glow = np.zeros((height, width))
    zbuf = np.full((height, width), np.inf)
    ids = np.zeros((height, width), dtype=np.int32)
    focal = (width if horizontal else height)/(2*math.tan(fov/2))
    L = LIGHT/np.linalg.norm(LIGHT)
    # opaque first, then transparent layers
    order = sorted(parts, key=lambda p: p['material']['blend'] is not None)
    for part in order:
        mat = part['material']
        if mat['skip'] or len(part['tris']) == 0:
            continue
        cam = to_camera(part['xyz'], camera, basis)
        ncam = part['normals']@basis.T
        ncam = np.column_stack((-ncam[:, 1], -ncam[:, 2], ncam[:, 0]))
        if mat['lit']:
            lam = np.clip(ncam@L, 0, 1)
            view = -cam/np.maximum(np.linalg.norm(cam, axis=1, keepdims=True), 1e-9)
            h = (L+view)
            h /= np.maximum(np.linalg.norm(h, axis=1, keepdims=True), 1e-9)
            sp = np.clip(np.einsum('ij,ij->i', ncam, h), 0, 1)**12
            shade = ambient+diffuse*lam
            spc = spec*sp
        else:
            shade = np.ones(len(cam))
            spc = np.zeros(len(cam))
        uv = part['uv']*mat['scale']+mat['offset']
        source_rgb = part.get('source_rgb', np.ones((len(cam), 3)))
        light_uv = part.get('light_uv', np.zeros((len(cam), 2)))
        attrib = np.column_stack((cam, uv, shade, spc, source_rgb, light_uv))
        tex = mat['image']
        multi = mat.get('multi')
        for tri in part['tris']:
            poly = clip_near(attrib[tri], .005)
            for i in range(1, len(poly)-1):
                a = poly[[0, i, i+1]]
                d = a[:, 2]
                p = a[:, :2]/d[:, None]*focal+np.array((width/2, height/2))
                xmin = max(0, int(np.floor(p[:, 0].min())))
                xmax = min(width-1, int(np.ceil(p[:, 0].max())))
                ymin = max(0, int(np.floor(p[:, 1].min())))
                ymax = min(height-1, int(np.ceil(p[:, 1].max())))
                if xmin > xmax or ymin > ymax:
                    continue
                ax, ay = p[0]
                bx, by = p[1]
                cx, cy = p[2]
                den = (by-cy)*(ax-cx)+(cx-bx)*(ay-cy)
                if abs(den) < 1e-9:
                    continue
                yy, xx = np.mgrid[ymin:ymax+1, xmin:xmax+1]
                xx = xx+.5
                yy = yy+.5
                w0 = ((by-cy)*(xx-cx)+(cx-bx)*(yy-cy))/den
                w1 = ((cy-ay)*(xx-cx)+(ax-cx)*(yy-cy))/den
                w2 = 1-w0-w1
                wts = np.stack((w0, w1, w2), axis=-1)
                inv = (wts/d).sum(axis=-1)
                depth = np.divide(1, inv, out=np.full_like(inv, np.inf), where=inv > 0)
                z = zbuf[ymin:ymax+1, xmin:xmax+1]
                mask = (wts.min(axis=-1) >= -1e-7)
                if depth_test:
                    mask &= depth < z
                if not mask.any():
                    continue
                q = (wts/d)@a[:, 3:]/np.maximum(inv[..., None], 1e-12)
                if mat.get('flat') is not None:
                    t = np.broadcast_to(np.append(mat['flat'], 255.), (*q.shape[:2], 4)).copy()
                elif tex is not None:
                    t = sample(tex, q[..., :2]).astype(np.float64)
                else:
                    t = np.broadcast_to(np.array((140., 140., 140., 255.)), (*q.shape[:2], 4)).copy()
                rgb = t[..., :3].copy()
                emis = np.zeros(q.shape[:2])
                if mat.get('source_lighting'):
                    lightmap = part.get('source_lightmap')
                    lighting = (sample(lightmap, q[..., 7:9], clamp=True)[..., :3]/255.
                                if lightmap is not None else q[..., 4:7])
                    rgb *= lighting
                    alpha = (t[..., 3] > 128).astype(np.float64) if mat['alpha_test'] else np.ones(q.shape[:2])
                elif mat['lit']:
                    alpha = t[..., 3]/255 if mat['alpha_test'] else np.ones(q.shape[:2])
                    if multi is not None:
                        mm = sample(multi, q[..., :2])
                        # Xbox multipurpose channel order: R specular, G self-illum, B colour change(?), A detail
                        emis = mm[..., 1]/255
                        cc = mat.get('colour_change')
                        if cc is not None:
                            k = mm[..., 2:3]/255
                            rgb = rgb*(1-k)+rgb*np.asarray(cc)[None, None]*k
                    lit = rgb*q[..., 2:3]+255*q[..., 3:4]*(1-emis[..., None])
                    rgb = lit*(1-emis[..., None])+rgb*emis[..., None]*1.15
                    alpha = (alpha > .5).astype(np.float64)
                else:
                    alpha = t[..., 3]/255
                    if mat['blend'] in (1, 2, 3, 4, 5, 6, 7) or mat['blend'] == 0 and mat['group'] != 'soso':
                        # additive-ish transparent layers: use brightness as coverage
                        lum = rgb.max(axis=-1)/255
                        alpha = np.minimum(alpha, lum) if mat['blend'] != 0 else alpha
                    emis = alpha
                if emissive_only and mat['lit']:
                    alpha = alpha*0
                mask &= alpha > .1
                target = image[ymin:ymax+1, xmin:xmax+1]
                g = glow[ymin:ymax+1, xmin:xmax+1]
                blend = alpha[..., None]
                if mat['blend'] is not None and mat['blend'] != 0:
                    out = np.minimum(255, target[..., :3]+rgb*blend)
                else:
                    out = rgb*blend+target[..., :3]*(1-blend)
                outa = 255*(alpha+target[..., 3]/255*(1-alpha))
                target[mask, :3] = out[mask]
                target[mask, 3] = np.maximum(outa[mask], target[mask, 3])
                g[mask] = np.maximum(g[mask], emis[mask])
                if mat['blend'] is None:
                    z[mask] = depth[mask]
                    ids[ymin:ymax+1, xmin:xmax+1][mask] = part.get('object_id', 1)
    return dict(rgba=np.clip(image, 0, 255), depth=zbuf, ids=ids, glow=glow)


def animation_graph(ctx, tag):
    af = ctx.fields('ModelAnimations')
    gf = ctx.fields('ModelAnimationsAnimationGraphNode')
    kf = ctx.fields('ModelAnimationsAnimation')
    nodes = []
    for a in ctx.block(tag.address+af['nodes'], 'ModelAnimationsAnimationGraphNode', 128):
        parent = ctx.i16(a+gf['parent node index'])
        nodes.append(dict(name=ctx.read(a, 32).split(b'\0')[0].decode('ascii'), parent=parent if nodes else -1))
    anims = {}
    for a in ctx.block(tag.address+af['animations'], 'ModelAnimationsAnimation', 4096):
        anims[ctx.read(a, 32).split(b'\0')[0].decode('ascii')] = a
    return nodes, anims, kf


def pose(ctx, graph_tag, clip, frame):
    """world matrices (graph node order) of one frame of an uncompressed base animation"""
    nodes, anims, kf = animation_graph(ctx, graph_tag)
    a = anims[clip]
    meta = {k: ctx.u16(a+kf[k]) for k in ['type', 'frame count', 'frame size', 'node count', 'flags']}
    assert meta['node count'] == len(nodes), (clip, meta)
    for k in ['node rotation flag data', 'node transform flag data', 'node scale flag data']:
        meta[k] = list(struct.unpack('<2I', ctx.read(a+kf[k], 8)))
    payload = []
    for k in ['default data', 'frame data']:
        size, _, _, pointer, _ = struct.unpack('<5I', ctx.read(a+kf[k], 20))
        payload.append(ctx.read(pointer, size) if size else b'')
    default, data = payload
    offsets = anim.layout(meta, default, data)
    frame = max(0, min(frame, meta['frame count']-1))
    world = anim.hierarchy(nodes, anim.read_frame(meta, default, data, offsets, frame))
    return nodes, world, meta['frame count']


def bind_world(graph_nodes, world, model):
    names = [n['name'] for n in graph_nodes]
    out = []
    for n in model.nodes:
        out.append(world[names.index(n['name'])])
    return out
