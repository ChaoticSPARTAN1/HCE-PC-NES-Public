"""Build the 19 HaloCE-NES multiplayer grids from the user's own Halo CE caches.

Usage:  python -I tools/assets/build_maps.py [cache names...]

Outputs (retail-derived, private):
  src/gen/maps.s                      ca65 map headers + RLE grids
  build/previews/maps/<id>-<name>.png grid vs source collision
  build/previews/maps/contact-sheet.png
  docs/MAPS.md                        per-map report
Intermediate cache: private/map-extract/*.json (data only)

Deterministic: same inputs -> byte-identical outputs.
"""

import math
import os
import site
import sys
from pathlib import Path

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
if site.getusersitepackages() not in sys.path:  # numpy/Pillow live in the user site (python -I hides it)
    sys.path.append(site.getusersitepackages())

import numpy as np
from scipy import ndimage

import map_extract
import map_grid
import map_flatten
from map_config import MAPS, DEFAULTS

ROOT = HERE.parents[1]
SRC = Path(os.environ.get('HALO_NES_SOURCE_MAPS') or os.environ.get('HALO_NES_XBOX_MAPS') or
           ROOT.parent / 'Halo64-PC-Expansion/source/build/xbox/disc/maps')
CACHE = ROOT / 'private/map-extract'
OUT_S = ROOT / 'src/gen/maps.s'
OUT_PREV = ROOT / 'build/previews/maps'
OUT_DOC = ROOT / 'docs/MAPS.md'

# ---- contract ids ----
ITEM_IDS = [  # (substring of item tag name, contract id)
    ('assault rifle', 0), ('plasma pistol', 5), ('plasma rifle', 6), ('plasma grenade', 11),
    ('pistol', 1), ('sniper', 2), ('rocket', 3), ('shotgun', 4), ('needler', 7),
    ('flamethrower', 8), ('plasma_cannon', 9), ('fuel rod', 9), ('frag grenade', 10),
    ('over shield', 12), ('active camouflage', 13), ('health pack', 14),
]
ITEM_NAMES = ['AR', 'PISTOL', 'SNIPER', 'ROCKET', 'SHOTGUN', 'PPISTOL', 'PRIFLE', 'NEEDLER', 'FLAME',
              'FUELROD', 'FRAG', 'PLASMA', 'OSHIELD', 'CAMO', 'HEALTH', 'BALL', 'FLAG']
DEFAULT_RESPAWN = 30
SPECIAL_HILL, SPECIAL_TELE_IN, SPECIAL_TELE_OUT = 0x80, 0xA0, 0xC0

# ---- wall material classes ----
PATTERNS = ['plain', 'panel', 'strips', 'rock', 'block', 'grate', 'tech', 'organic']


def material_class(shader, mtype):
    s = shader.lower().split('\\')[-1]
    if 'player_clip' in s:
        return 'invis'
    if any(w in s for w in ('cliff', 'rock', 'boulder', 'cave')):
        return 'rock'
    if 'ice' in s.split() or s.endswith('_ice') or 'ice_' in s or mtype == 'ice':
        return 'ice'
    if any(w in s for w in ('ground', 'sand', 'dirt', 'beach', 'stream')) or mtype in ('dirt', 'sand', 'snow'):
        return 'earth'
    if 'bridge' in s:
        return 'bridge'
    if 'grate' in s or 'ladder' in s:
        return 'grate'
    if any(w in s for w in ('circuit', 'tech', 'generator', 'light', 'flourescent', 'glow', 'sign', 'arrow',
                            'emblem', 'energy', 'decor', 'door')):
        return 'tech'
    if mtype == 'glass' or 'glass' in s:
        return 'glass'
    if 'covenant' in shader.lower() or 'caripace' in s:
        return 'covenant'
    if 'strip' in s or 'tube' in s:
        return 'strips'
    if mtype == 'stone':
        return 'rock'
    return 'panel'


CLASS_OUTDOOR = dict(tree=(0, 7), rock=(0, 3), invis=(0, 3), earth=(0, 0), ice=(0, 7), bridge=(1, 4), grate=(1, 5),
                     tech=(1, 6), glass=(1, 0), covenant=(1, 1), strips=(1, 2), panel=(1, 1))
CLASS_INDOOR = dict(tree=(1, 7), rock=(1, 3), invis=(0, 1), earth=(1, 0), ice=(1, 7), bridge=(0, 4), grate=(1, 5),
                    tech=(1, 6), glass=(1, 0), covenant=(1, 1), strips=(0, 2), panel=(0, 1))

NES_RGB = [
    (84, 84, 84), (0, 30, 116), (8, 16, 144), (48, 0, 136), (68, 0, 100), (92, 0, 48), (84, 4, 0), (60, 24, 0),
    (32, 42, 0), (8, 58, 0), (0, 64, 0), (0, 60, 0), (0, 50, 60), (0, 0, 0), (0, 0, 0), (0, 0, 0),
    (152, 150, 152), (8, 76, 196), (48, 50, 236), (92, 30, 228), (136, 20, 176), (160, 20, 100), (152, 34, 32), (120, 60, 0),
    (84, 90, 0), (40, 114, 0), (8, 124, 0), (0, 118, 40), (0, 102, 120), (0, 0, 0), (0, 0, 0), (0, 0, 0),
    (236, 238, 236), (76, 154, 236), (120, 124, 236), (176, 98, 236), (228, 84, 236), (236, 88, 180), (236, 106, 100), (212, 136, 32),
    (160, 170, 0), (116, 196, 0), (76, 208, 32), (56, 204, 108), (56, 180, 204), (60, 60, 60), (0, 0, 0), (0, 0, 0),
    (236, 238, 236), (168, 204, 236), (188, 188, 236), (212, 178, 236), (236, 174, 236), (236, 174, 212), (236, 180, 176), (228, 196, 144),
    (204, 210, 120), (180, 222, 120), (168, 226, 144), (152, 226, 180), (160, 214, 228), (160, 162, 160), (0, 0, 0), (0, 0, 0),
]


def item_id(entry):
    """Contract id for a netgame equipment entry (highest-weight permutation)."""
    if not entry['items']:
        return None
    best = sorted(entry['items'], key=lambda t: -t[0])[0]
    name = best[2].lower().split('\\')[-1]
    for key, iid in ITEM_IDS:
        if key in name:
            return iid
    return None


def respawn(entry):
    t = entry['spawn_time'] if entry['spawn_time'] > 0 else entry['default_time']
    return max(1, min(255, t if t > 0 else DEFAULT_RESPAWN))


def nearest_open(op, r, c, avoid=None):
    """Nearest open cell (Chebyshev rings, then Euclid tie-break, deterministic)."""
    H, W = op.shape
    r = min(max(r, 0), H - 1)
    c = min(max(c, 0), W - 1)
    for rad in range(0, max(H, W)):
        best = None
        for dr in range(-rad, rad + 1):
            for dc in range(-rad, rad + 1):
                if max(abs(dr), abs(dc)) != rad:
                    continue
                rr, cc = r + dr, c + dc
                if 0 <= rr < H and 0 <= cc < W and op[rr, cc] and (avoid is None or not avoid[rr, cc]):
                    key = (dr * dr + dc * dc, rr, cc)
                    if best is None or key < best:
                        best = key
        if best:
            return best[1], best[2]
    raise RuntimeError('no open cell')


def point_in_poly(px, py, poly):
    inside = False
    n = len(poly)
    for i in range(n):
        x1, y1 = poly[i]
        x2, y2 = poly[(i + 1) % n]
        if (y1 > py) != (y2 > py):
            xi = x1 + (py - y1) * (x2 - x1) / (y2 - y1)
            if px < xi:
                inside = not inside
    return inside


def convex_hull(pts):
    pts = sorted(set(pts))
    if len(pts) <= 2:
        return pts

    def cross(o, a, b):
        return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])
    lower, upper = [], []
    for p in pts:
        while len(lower) >= 2 and cross(lower[-2], lower[-1], p) <= 0:
            lower.pop()
        lower.append(p)
    for p in reversed(pts):
        while len(upper) >= 2 and cross(upper[-2], upper[-1], p) <= 0:
            upper.pop()
        upper.append(p)
    return lower[:-1] + upper[:-1]


def process(cfg):
    c = dict(DEFAULTS)
    c.update(cfg)
    d = map_extract.load(SRC / (c['cache'] + '.map'), CACHE)
    k = c['k']
    h = c['cell'] / k
    pts = np.array([s['pos'] for s in d['spawns']] + [f['pos'] for f in d['flags']] +
                   [e['pos'] for e in d['equipment']])
    lo, hi = pts.min(0), pts.max(0)
    margin = max(8.0, 0.25 * max(hi[0] - lo[0], hi[1] - lo[1]))
    v = d['vertices']
    x0 = max(lo[0] - margin, v[:, 0].min()); x1 = min(hi[0] + margin, v[:, 0].max())
    y0 = max(lo[1] - margin, v[:, 1].min()); y1 = min(hi[1] + margin, v[:, 1].max())
    if 'bounds' in c:
        x0, y0, x1, y1 = c['bounds']
    lat = map_grid.Lattice(x0, y0, int((x1 - x0) / h) + 2, int((y1 - y0) / h) + 2, h)
    excl = None
    if c['no_floor']:
        bad = {i for i, (shader, _) in enumerate(d['materials']) if any(w in shader for w in c['no_floor'])}
        smat = d['surfaces'][:, 2]
        excl = lambda s_: int(smat[s_]) in bad
    F = map_grid.floors(d, lat, c['walk_nz'], c['headroom'], excl)
    tele_in = [f for f in d['flags'] if f['type'] == 6]
    tele_out = {}
    for f in d['flags']:
        if f['type'] == 7:
            tele_out.setdefault(f['usage'], f)
    links = [(f['pos'], tele_out[f['usage']]['pos']) for f in tele_in if f['usage'] in tele_out]
    R = map_grid.reach(F, lat, [s['pos'] for s in d['spawns']], c['step'], c['drop'], links)
    selz, sels = map_flatten.select(F, R, lat, c['rules'])
    L, nc = map_flatten.components_2d(selz, c['step2d'])
    # keep 2D components holding spawns/objects, plus any big ones
    seeds = [s['pos'] for s in d['spawns']] + [f['pos'] for f in d['flags'] if f['type'] in (0, 6, 7)]
    keep = set()
    for p in seeds:
        iy, ix = lat.index(p[0], p[1])
        best = None
        for dy in range(-k, k + 1):
            for dx in range(-k, k + 1):
                y, x = iy + dy, ix + dx
                if 0 <= y < lat.ny and 0 <= x < lat.nx and L[y, x] >= 0:
                    key = (dy * dy + dx * dx, y, x)
                    if best is None or key < best:
                        best = key
        if best:
            keep.add(int(L[best[1], best[2]]))
    sizes = np.bincount(L[L >= 0], minlength=max(nc, 1))
    total = sizes.sum()
    for i in np.nonzero(sizes >= c['min_comp'] * total)[0]:
        keep.add(int(i))
    open_f = np.isin(L, sorted(keep))

    fr = map_flatten.Frame(lat, c['rot'])
    O = fr.arr(open_f)
    Z = np.where(O, fr.arr(selz), np.nan)
    rows, cols = np.nonzero(O)
    r0 = rows.min() - k
    c0 = cols.min() - k
    nh = math.ceil((rows.max() + 1 + k - r0) / k) * k
    nw = math.ceil((cols.max() + 1 + k - c0) / k) * k
    Oc = np.zeros((nh, nw), bool)
    Zc = np.full((nh, nw), np.nan)
    sr0, sc0 = max(r0, 0), max(c0, 0)
    sr1, sc1 = min(r0 + nh, O.shape[0]), min(c0 + nw, O.shape[1])
    Oc[sr0 - r0:sr1 - r0, sc0 - c0:sc1 - c0] = O[sr0:sr1, sc0:sc1]
    Zc[sr0 - r0:sr1 - r0, sc0 - c0:sc1 - c0] = Z[sr0:sr1, sc0:sc1]
    frac, cross_e, cross_s, split = map_flatten.coarsen(Oc, Zc, k, c['thr'], c['step2d'], c['min_part'])
    ch, cw = frac.shape
    if cw > 64 or ch > 64:
        raise ValueError(f"{c['cache']}: grid {cw}x{ch} exceeds 64x64; raise cell size")

    def to_cell(p):
        r, cc = fr.rc(p[0], p[1])
        return (r - r0) / k, (cc - c0) / k

    def cell_of(p):
        r, cc = to_cell(p)
        return int(math.floor(r)), int(math.floor(cc))

    inner = np.zeros(frac.shape, bool)
    inner[1:-1, 1:-1] = True
    op = map_flatten.resolve(frac, cross_e, cross_s, split, c['thr'])
    op &= inner
    spawn_cells = [nearest_open(op, *cell_of(s['pos'])) for s in d['spawns']]
    tin_cells = [nearest_open(op, *cell_of(f['pos'])) for f in tele_in]
    tout_cells = {u: nearest_open(op, *cell_of(f['pos'])) for u, f in tele_out.items()}
    cl = [(a, tout_cells[f['usage']]) for a, f in zip(tin_cells, tele_in) if f['usage'] in tout_cells]
    op, carved = map_flatten.carve(op, frac, cross_e, cross_s, spawn_cells + tin_cells, cl)
    # keep only the walk/teleport-strongly-connected group holding the spawns
    lab, n = ndimage.label(op)
    root = map_flatten.scc_roots(lab, cl)
    counts = {}
    for rc in spawn_cells:
        if lab[rc] > 0:
            counts[int(root[lab[rc]])] = counts.get(int(root[lab[rc]]), 0) + 1
    main_root = max(sorted(counts), key=lambda r_: counts[r_])
    op = (lab > 0) & (root[lab] == main_root)
    unreached = [i for i, rc in enumerate(spawn_cells) if not op[rc]]
    if unreached:
        raise RuntimeError(f"{c['cache']}: spawns not connected: {unreached}")

    # ---- scenery obstacles (trees, boulders) are objects, not BSP: add as pillars ----
    pillars = {}
    if c['scenery']:
        avoid = set(spawn_cells) | set(tin_cells) | set(tout_cells.values())
        for f in d['flags']:
            if f['type'] in (0, 2, 6, 7):
                avoid.add(cell_of(f['pos']))
        for e in d['equipment']:
            avoid.add(cell_of(e['pos']))
        ncomp = ndimage.label(op)[1]
        for sc in sorted(d['scenery'], key=lambda s_: (-s_['radius'], s_['pos'])):
            nm = sc['name'].lower().split(chr(92))[-1]
            if not sc['collision'] or sc['not_placed'] & 1:
                continue
            if 'tree' in nm:
                kind, rad = 'tree', 0.0
            elif ('boulder' in nm or 'rock' in nm) and sc['radius'] >= 0.9:
                kind, rad = 'rock', 0.55 * sc['radius'] / c['cell']
            else:
                continue
            r, q = to_cell(sc['pos'])
            r0_, q0_ = int(math.floor(r)), int(math.floor(q))
            cells = {(r0_, q0_)}
            for dr in range(-3, 4):
                for dq in range(-3, 4):
                    if (r0_ + dr + 0.5 - r) ** 2 + (q0_ + dq + 0.5 - q) ** 2 <= rad * rad:
                        cells.add((r0_ + dr, q0_ + dq))
            cells = sorted(x for x in cells if 0 <= x[0] < ch and 0 <= x[1] < cw and op[x] and x not in avoid)
            if not cells:
                continue
            trial = op.copy()
            for x in cells:
                trial[x] = False
            nc_ = ndimage.label(trial)[1]
            if nc_ != ncomp:
                continue  # would cut a passage
            op = trial
            for x in cells:
                pillars[x] = kind

    # ---- wall styles from vertical surfaces near the chosen floor ----
    normals, tris, tsurf = F['normals'], F['tris'], F['tsurf']
    mats = d['surfaces'][:, 2]
    classes = []
    for (shader, mtype) in d['materials']:
        classes.append(material_class(shader, mtype))
    class_names = sorted(set(classes) | {'panel', 'rock', 'tree'})
    cid = {n_: i for i, n_ in enumerate(class_names)}
    votes = np.zeros((ch, cw, len(class_names)))
    zfill_idx = ndimage.distance_transform_edt(np.isnan(Zc), return_distances=False, return_indices=True)
    Zf = Zc[zfill_idx[0], zfill_idx[1]]
    vv = d['vertices']
    for t, s in zip(tris, tsurf):
        if abs(normals[s][2]) > 0.5 or mats[s] < 0:
            continue
        p = vv[t]
        e1, e2 = p[1] - p[0], p[2] - p[0]
        n1 = min(200, max(2, int(np.linalg.norm(e1) / h) + 1))
        n2 = min(200, max(2, int(np.linalg.norm(e2) / h) + 1))
        a, b = np.meshgrid(np.linspace(0, 1, n1), np.linspace(0, 1, n2))
        m = a + b <= 1.0
        q = p[0] + a[m][:, None] * e1 + b[m][:, None] * e2
        rr, cc = fr.rc(q[:, 0], q[:, 1])
        rr = np.floor(rr - r0).astype(int)
        cc = np.floor(cc - c0).astype(int)
        ok = (rr >= 0) & (rr < nh) & (cc >= 0) & (cc < nw)
        if not ok.any():
            continue
        rr, cc, qz = rr[ok], cc[ok], q[ok, 2]
        zr = Zf[rr, cc]
        ok = (qz >= zr - 0.5) & (qz <= zr + 2.5)
        if ok.any():
            np.add.at(votes, (rr[ok] // k, cc[ok] // k, cid[classes[mats[s]]]), 1)
    cls_cell = np.full((ch, cw), -1)
    has = votes.sum(2) > 0
    cls_cell[has] = votes[has].argmax(1)
    for x, kind in pillars.items():
        votes[x] = 0
        votes[x][cid[kind]] = 1000
    fallback = cid['rock' if not c['indoor'] else 'panel']
    if has.any():
        dist, idx = ndimage.distance_transform_edt(~has, return_indices=True)
        cls_cell = cls_cell[idx[0], idx[1]]
        cls_cell[dist > c['style_reach']] = fallback  # deep solid: terrain/default
    else:
        cls_cell[:] = fallback
    table = dict(CLASS_INDOOR if c['indoor'] else CLASS_OUTDOOR)
    table.update(c['classes'])
    wall_style = np.zeros((ch, cw), int)  # style (hue, pattern) per wall cell
    style_of_cell = {}
    counts = {}
    for r in range(ch):
        for q in range(cw):
            if not op[r, q]:
                st = table[class_names[cls_cell[r, q]]]
                style_of_cell[(r, q)] = st
                counts[st] = counts.get(st, 0) + 1
    order = sorted(counts, key=lambda st: (-counts[st], st))
    if len(order) > 8:
        # merge the rarest styles into the most common style of the same hue
        keep_st = order[:8]
        remap = {}
        for st in order[8:]:
            same = [x for x in keep_st if x[0] == st[0]] or keep_st
            remap[st] = same[0]
        order = keep_st
    else:
        remap = {}
    style_value = {st: i + 1 for i, st in enumerate(order)}

    # ---- assemble grid (pad width to a power of two) ----
    W = 1
    while W < cw:
        W *= 2
    W = max(W, 16)
    off = (W - cw) // 2
    grid = np.zeros((ch, W), np.uint8)
    default_val = style_value[order[0]]
    grid[:, :] = default_val
    for (r, q), st in style_of_cell.items():
        grid[r, q + off] = style_value[remap.get(st, st)]
    grid[:, off:off + cw][op] = 0
    opg = grid == 0

    def gcell(rc):
        return rc[0], rc[1] + off

    # teleporters
    special = np.zeros_like(opg)
    tele = []
    for u, rc in sorted(tout_cells.items()):
        rc = nearest_open(opg, *gcell(rc), avoid=special)
        grid[rc] = SPECIAL_TELE_OUT | u
        special[rc] = True
        tele.append(('out', u, rc))
    for f, rc in zip(tele_in, tin_cells):
        rc = nearest_open(opg, *gcell(rc), avoid=special)
        grid[rc] = SPECIAL_TELE_IN | f['usage']
        special[rc] = True
        tele.append(('in', f['usage'], rc))
    if any(u >= 32 for _, u, _ in tele):
        raise ValueError('teleporter channel >= 32')
    # hills
    hill_ids = sorted({f['usage'] for f in d['flags'] if f['type'] == 8})
    hills = []
    for hi_, u in enumerate(hill_ids[:16]):
        cellpts = [to_cell(f['pos']) for f in d['flags'] if f['type'] == 8 and f['usage'] == u]
        poly = convex_hull([(round(q + off, 4), round(r, 4)) for r, q in cellpts])
        cr = sum(p[0] for p in cellpts) / len(cellpts)
        cq = sum(p[1] for p in cellpts) / len(cellpts)
        centre = nearest_open(opg, int(math.floor(cr)), int(math.floor(cq)) + off)
        marked = 0
        if len(poly) >= 3:
            for r in range(ch):
                for q in range(W):
                    if opg[r, q] and not special[r, q] and point_in_poly(q + 0.5, r + 0.5, poly):
                        grid[r, q] = SPECIAL_HILL | hi_
                        marked += 1
        if marked == 0 and not special[centre]:
            grid[centre] = SPECIAL_HILL | hi_
        hills.append(centre)
    # spawns
    spawns = []
    for s, rc in zip(d['spawns'], spawn_cells):
        rc = gcell(rc)
        if not opg[rc]:
            rc = nearest_open(opg, *rc)
        team = s['team'] if s['team'] in (0, 1) else 2
        spawns.append((rc[1], rc[0], fr.angle(s['facing']), team))
    # items: netgame equipment + oddball spawns
    items = []
    seen = set()
    unknown = []
    for e in d['equipment']:
        iid = item_id(e)
        if iid is None:
            unknown.append(e['collection'])
            continue
        rc = nearest_open(opg, *gcell(cell_of(e['pos'])), avoid=special)
        key = (rc, iid)
        if key in seen:
            continue
        seen.add(key)
        items.append((rc[1], rc[0], iid, respawn(e)))
    for f in d['flags']:
        if f['type'] == 2:
            rc = nearest_open(opg, *gcell(cell_of(f['pos'])), avoid=special)
            if (rc, 15) not in seen:
                seen.add((rc, 15))
                items.append((rc[1], rc[0], 15, 0))
    flags = {}
    for f in d['flags']:
        if f['type'] == 0 and f['usage'] in (0, 1) and f['usage'] not in flags:
            rc = nearest_open(opg, *gcell(cell_of(f['pos'])), avoid=special)
            flags[f['usage']] = (rc[1], rc[0])
    for t in (0, 1):
        flags.setdefault(t, (0, 0))
    styles = [0] + [(pat << 1) | hue for (hue, pat) in order]
    styles[0] = styles[1]
    pal = c['pal']
    palette = [0x0F, pal[0], pal[2], pal[3], 0x0F, pal[1], pal[2], pal[3],
               0x0F, pal[0], pal[4], pal[5], 0x0F, pal[1], pal[4], pal[5]]
    return dict(cfg=c, d=d, lat=lat, frame=fr, F=F, R=R, selz=selz, open_f=open_f, grid=grid, W=W, H=ch,
                off=off, crop=(r0, c0), k=k, spawns=spawns, items=items, flags=flags, hills=hills,
                tele=tele, pillars=pillars, styles=styles, style_order=order, palette=palette, carved=carved,
                unknown=unknown, frac=frac, op=op, class_names=class_names)


# ---------------------------------------------------------------- output

def rle(grid):
    flat = grid.reshape(-1).tolist()
    out = []
    i = 0
    while i < len(flat):
        j = i
        while j < len(flat) and flat[j] == flat[i] and j - i < 255:
            j += 1
        out += [j - i, flat[i]]
        i = j
    return out + [0]


def unrle(data, n):
    out = []
    i = 0
    while data[i] != 0:
        out += [data[i + 1]] * data[i]
        i += 2
    if len(out) != n:
        raise ValueError('RLE length mismatch')
    return out, i + 1


def header_bytes(res):
    """Header bytes after the grid pointer word (for size accounting and the checker)."""
    b = list(res['palette'])
    b += [len(res['styles'])] + res['styles']
    b += [len(res['spawns'])] + [v for s in res['spawns'] for v in s]
    b += [len(res['items'])] + [v for it in res['items'] for v in it]
    fr_, fb = res['flags'][0], res['flags'][1]
    b += [fr_[0], fr_[1], fb[0], fb[1], len(res['hills'])]
    for rc in res['hills']:
        b += [rc[1], rc[0]]
    return b


def emit_asm(results):
    lines = [
        '; HaloCE-NES multiplayer maps -- GENERATED by tools/assets/build_maps.py. Do not edit.',
        '; Retail-derived (from the user\'s own Halo CE caches): private, never publish.',
        '; Format: docs/CONTRACTS.md "Map format". Grid special cells (bit 7 set, open):',
        ';   $80+h  KOTH hill zone h (h = index into the header hill list)',
        ';   $A0+c  teleporter entrance on channel c (0-31)',
        ';   $C0+c  teleporter exit on channel c (walk onto $A0+c -> move to the $C0+c cell)',
        '; Wall cell value v (1-15) uses styles[v]; styles[0] is an unused copy of styles[1].',
        '; Spawn angle: 0 = +column (east), 64 = +row (south, screen down), 256 per turn.',
        '; Item respawn 0 = game-type object (oddball spawn), not a timed pickup.',
        '',
        '.export map_table, map_names, map_descs, map_count',
        '',
        f'map_count = {len(results)}',
        '',
        '.segment "RODATA"',
        '',
        '; header pointers in map-id order (each header + grid lives in segment MAPS)',
        'map_table:',
    ]
    for res in results:
        lines.append(f"    .word map_hdr_{res['cfg']['id']:02d}")
    lines += ['', 'map_names:']
    for res in results:
        lines.append(f"    .word map_name_{res['cfg']['id']:02d}")
    lines += ['', 'map_descs:']
    for res in results:
        lines.append(f"    .word map_desc_{res['cfg']['id']:02d}")
    lines.append('')
    for res in results:
        i = res['cfg']['id']
        lines.append(f'map_name_{i:02d}: .byte "{res["cfg"]["name"]}", 0')
        lines.append(f'map_desc_{i:02d}: .byte "{res["cfg"]["desc"]}", 0')
    for res in results:
        cfg = res['cfg']
        i = cfg['id']
        data = rle(res['grid'])
        res['rle'] = data
        hb = header_bytes(res)
        res['header_size'] = 5 + len(hb)
        shift = int(math.log2(res['W']))
        lines += ['', f'; ---- {i}: {cfg["name"]} ({cfg["cache"]}) {res["W"]}x{res["H"]}, '
                      f'cell {cfg["cell"]} units, header {res["header_size"]} B, grid RLE {len(data)} B',
                  '.segment "MAPS"', f'.export map_hdr_{i:02d}', f'map_hdr_{i:02d}:',
                  f'    .byte {i}, {shift}, {res["H"]}',
                  f'    .word map_grid_{i:02d}']
        pal = res['palette']
        lines.append('    .byte ' + ', '.join(f'${b:02X}' for b in pal) + '  ; palette P0-P3')
        lines.append(f'    .byte {len(res["styles"])}  ; style_count')
        lines.append('    .byte ' + ', '.join(f'${b:02X}' for b in res['styles']) + '  ; styles (bit0 hue B, bits1-3 pattern)')
        lines.append(f'    .byte {len(res["spawns"])}  ; spawn_count (x, y, angle, team)')
        for j in range(0, len(res['spawns']), 4):
            chunk = res['spawns'][j:j + 4]
            lines.append('    .byte ' + ',  '.join(', '.join(str(v) for v in s) for s in chunk))
        lines.append(f'    .byte {len(res["items"])}  ; item_count (x, y, id, respawn s)')
        for j in range(0, len(res['items']), 4):
            chunk = res['items'][j:j + 4]
            lines.append('    .byte ' + ',  '.join(', '.join(str(v) for v in s) for s in chunk))
        fr_, fb = res['flags'][0], res['flags'][1]
        lines.append(f'    .byte {fr_[0]}, {fr_[1]}, {fb[0]}, {fb[1]}  ; flag red x,y  blue x,y')
        hl = ', '.join(f'{rc[1]}, {rc[0]}' for rc in res['hills'])
        lines.append(f'    .byte {len(res["hills"])}' + (f', {hl}' if hl else '') + '  ; hills')
        lines.append(f'map_grid_{i:02d}:')
        for j in range(0, len(data), 24):
            lines.append('    .byte ' + ', '.join(f'${b:02X}' for b in data[j:j + 24]))
    total = sum(r['header_size'] + len(r['rle']) for r in results)
    lines += ['', f'; total map data (headers + grids): {total} bytes', '']
    OUT_S.parent.mkdir(parents=True, exist_ok=True)
    OUT_S.write_text('\n'.join(lines), encoding='ascii', newline='\n')
    return total


def main(argv):
    import map_report
    me = sys.modules[__name__]
    sel = set(argv)
    results = []
    for cfg in MAPS:
        if sel and cfg['cache'] not in sel:
            continue
        res = process(cfg)
        res['rle'] = rle(res['grid'])
        res['header_size'] = 5 + len(header_bytes(res))
        print(f"{cfg['id']:2d} {cfg['cache']:15s} {res['W']}x{res['H']} spawns {len(res['spawns'])} "
              f"items {len(res['items'])} hills {len(res['hills'])} tele {len(res['tele'])} "
              f"styles {len(res['styles']) - 1} carved {len(res['carved'])} rle {len(res['rle'])}", flush=True)
        map_report.preview(me, res)
        results.append(res)
    if sel:
        return
    total = emit_asm(results)
    map_report.contact_sheet(me, results)
    map_report.write_doc(me, results, total)
    print('total bytes', total)


if __name__ == '__main__':
    main(sys.argv[1:])
