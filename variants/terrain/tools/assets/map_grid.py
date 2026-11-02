"""Collision-BSP -> walkable floor analysis -> coarse raycaster grid.

Pipeline (all world units are Halo units, 1 unit = 10 ft):
1. `floors()`  rasterise every non-vertical collision polygon onto a fine
   xy lattice (spacing h). Each lattice column gets the sorted list of
   surface crossings. An upward-facing (or two-sided, near-horizontal)
   crossing whose next crossing above is at least `headroom` higher is a
   walkable floor node. Thin vertical two-sided/invisible surfaces (player
   clip, fences) are point-sampled and remove floor nodes they cut through.
2. `reach()`   3D flood fill over floor nodes from every player spawn:
   4-neighbour nodes join when |dz| <= step (walk/slope); a one-way edge
   drops down by at most `drop`. Teleporter pairs link their nodes.
3. `flatten()` choose one floor per column among reachable nodes (rule per
   map: lowest / highest / z-window / region overrides), then a 2D flood
   fill where neighbours join only when their chosen floors differ by
   <= step2d. Unjoined height jumps become walls on the higher side.
4. `coarsen()` box-filter the fine open mask into cells; split cells whose
   fine floors are not actually connected across the shared edge; carve the
   cheapest fine-supported path between disconnected spawn groups.
"""

import math

import numpy as np
from scipy import ndimage
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components, breadth_first_order

K = 8  # max floor layers per column


def surface_geometry(d):
    """Per-surface normal (from polygon winding) + triangle fan list."""
    v = d['vertices']
    tris, tsurf = [], []
    normals = np.zeros((len(d['loops']), 3))
    for s, loop in enumerate(d['loops']):
        p = v[loop]
        n = np.zeros(3)
        for i in range(len(p)):  # Newell normal
            a, b = p[i], p[(i + 1) % len(p)]
            n += np.cross(a, b)
        ln = np.linalg.norm(n)
        normals[s] = n / ln if ln > 1e-12 else n
        for i in range(1, len(loop) - 1):
            tris.append((loop[0], loop[i], loop[i + 1]))
            tsurf.append(s)
    return normals, np.array(tris, dtype=np.int64), np.array(tsurf, dtype=np.int64)


class Lattice:
    def __init__(self, x0, y0, nx, ny, h):
        self.x0, self.y0, self.nx, self.ny, self.h = x0, y0, nx, ny, h

    def index(self, x, y):
        return (int(math.floor((y - self.y0) / self.h)), int(math.floor((x - self.x0) / self.h)))

    def center(self, iy, ix):
        return self.x0 + (ix + 0.5) * self.h, self.y0 + (iy + 0.5) * self.h


def floors(d, lat, walk_nz=0.62, headroom=0.55, exclude=None):
    """Return Fz (ny,nx,K) floor heights (nan = none), Fm (material), and the
    crossing lists needed for previews."""
    normals, tris, tsurf = surface_geometry(d)
    v = d['vertices']
    flags = d['surfaces'][:, 1]
    mats = d['surfaces'][:, 2]
    h, nx, ny = lat.h, lat.nx, lat.ny
    hs, hz, hn, hsurf = [], [], [], []
    blk_s, blk_z = [], []
    for t, s in zip(tris, tsurf):
        if exclude is not None and exclude(s):
            continue
        p = v[t]
        nz = normals[s][2]
        if abs(nz) < 0.08:
            # vertical: only thin (two-sided) or invisible walls need help
            if flags[s] & 0x2 or (flags[s] & 0x1 and not flags[s] & 0x4):
                e1, e2 = p[1] - p[0], p[2] - p[0]
                l1, l2 = np.linalg.norm(e1), np.linalg.norm(e2)
                n1 = max(2, int(l1 / (h * 0.5)) + 1)
                n2 = max(2, int(l2 / (h * 0.5)) + 1)
                a, b = np.meshgrid(np.linspace(0, 1, n1), np.linspace(0, 1, n2))
                m = a + b <= 1.0
                pts = p[0] + a[m][:, None] * e1 + b[m][:, None] * e2
                ix = np.floor((pts[:, 0] - lat.x0) / h).astype(np.int64)
                iy = np.floor((pts[:, 1] - lat.y0) / h).astype(np.int64)
                ok = (ix >= 0) & (ix < nx) & (iy >= 0) & (iy < ny)
                blk_s.append(iy[ok] * nx + ix[ok])
                blk_z.append(pts[ok, 2])
            continue
        xs, ys = p[:, 0], p[:, 1]
        ix0 = max(0, int(math.floor((xs.min() - lat.x0) / h - 0.5)))
        ix1 = min(nx - 1, int(math.ceil((xs.max() - lat.x0) / h - 0.5)))
        iy0 = max(0, int(math.floor((ys.min() - lat.y0) / h - 0.5)))
        iy1 = min(ny - 1, int(math.ceil((ys.max() - lat.y0) / h - 0.5)))
        if ix1 < ix0 or iy1 < iy0:
            continue
        gx = lat.x0 + (np.arange(ix0, ix1 + 1) + 0.5) * h
        gy = lat.y0 + (np.arange(iy0, iy1 + 1) + 0.5) * h
        X, Y = np.meshgrid(gx, gy)
        (x1, y1), (x2, y2), (x3, y3) = p[0, :2], p[1, :2], p[2, :2]
        det = (y2 - y3) * (x1 - x3) + (x3 - x2) * (y1 - y3)
        if abs(det) < 1e-12:
            continue
        l1 = ((y2 - y3) * (X - x3) + (x3 - x2) * (Y - y3)) / det
        l2 = ((y3 - y1) * (X - x3) + (x1 - x3) * (Y - y3)) / det
        l3 = 1 - l1 - l2
        eps = -1e-9
        m = (l1 >= eps) & (l2 >= eps) & (l3 >= eps)
        if not m.any():
            continue
        Z = l1 * p[0, 2] + l2 * p[1, 2] + l3 * p[2, 2]
        iyy, ixx = np.nonzero(m)
        hs.append((iyy + iy0) * nx + (ixx + ix0))
        hz.append(Z[m])
        hsurf.append(np.full(len(iyy), s))
    hs = np.concatenate(hs)
    hz = np.concatenate(hz)
    hsurf = np.concatenate(hsurf)
    order = np.lexsort((hz, hs))
    hs, hz, hsurf = hs[order], hz[order], hsurf[order]
    # dedupe coincident crossings (shared triangle edges)
    keep = np.ones(len(hs), bool)
    keep[1:] = ~((hs[1:] == hs[:-1]) & (np.abs(hz[1:] - hz[:-1]) < 1e-3))
    hs, hz, hsurf = hs[keep], hz[keep], hsurf[keep]
    nzs = normals[hsurf, 2]
    two = (flags[hsurf] & 0x1) != 0
    nxt = np.full(len(hs), np.inf)
    same = hs[1:] == hs[:-1]
    nxt[:-1][same] = hz[1:][same]
    walk = (nzs >= walk_nz) | (two & (np.abs(nzs) >= walk_nz))
    isfloor = walk & (nxt - hz >= headroom)
    # thin walls: a blocker point within (floor+0.15, floor+headroom) kills the node
    if blk_s:
        bs = np.concatenate(blk_s)
        bz = np.concatenate(blk_z)
        zbase = min(bz.min(), hz.min()) - 1.0
        span = 8192.0
        key = bs.astype(np.float64) * span + (bz - zbase)
        key.sort()
        fi = np.nonzero(isfloor)[0]
        base = hs[fi].astype(np.float64) * span - zbase
        lo = np.searchsorted(key, base + hz[fi] + 0.15, 'right')
        hi = np.searchsorted(key, base + hz[fi] + headroom, 'left')
        isfloor[fi[hi > lo]] = False
    fi = np.nonzero(isfloor)[0]
    col = hs[fi]
    # rank within column
    first = np.searchsorted(col, col, 'left')
    rank = np.arange(len(col)) - first
    ok = rank < K
    Fz = np.full((ny * nx, K), np.nan)
    Fs = np.full((ny * nx, K), -1, dtype=np.int64)
    Fz[col[ok], rank[ok]] = hz[fi[ok]]
    Fs[col[ok], rank[ok]] = hsurf[fi[ok]]
    return dict(Fz=Fz.reshape(ny, nx, K), Fs=Fs.reshape(ny, nx, K), hs=hs, hz=hz, hsurf=hsurf,
                normals=normals, tris=tris, tsurf=tsurf)


def _node_ids(Fz):
    valid = ~np.isnan(Fz)
    ids = np.full(Fz.shape, -1, dtype=np.int64)
    ids[valid] = np.arange(valid.sum())
    return ids, valid


def reach(F, lat, seeds, step=0.3, drop=2.5, links=()):
    """3D flood fill. seeds: list of (x,y,z). links: list of ((x,y,z),(x,y,z)) one-way.
    Returns boolean (ny,nx,K) reachable mask."""
    Fz = F['Fz']
    ids, valid = _node_ids(Fz)
    n = int(valid.sum())
    rows, cols = [], []
    for axis in (0, 1):
        a = Fz[:-1] if axis == 0 else Fz[:, :-1]
        b = Fz[1:] if axis == 0 else Fz[:, 1:]
        ia = ids[:-1] if axis == 0 else ids[:, :-1]
        ib = ids[1:] if axis == 0 else ids[:, 1:]
        for i in range(K):
            ai = a[..., i]
            if np.all(np.isnan(ai)):
                continue
            for j in range(K):
                bj = b[..., j]
                dz = bj - ai
                both = ~np.isnan(dz)
                up_ok = both & (np.abs(dz) <= step)
                # a->b (b lower): drop
                down_ab = both & (dz < -step) & (dz >= -drop)
                down_ba = both & (dz > step) & (dz <= drop)
                m = up_ok | down_ab
                rows.append(ia[..., i][m]); cols.append(ib[..., j][m])
                m = up_ok | down_ba
                rows.append(ib[..., j][m]); cols.append(ia[..., i][m])
    for (p, q) in links:
        a, b = node_at(F, lat, p), node_at(F, lat, q)
        if a is not None and b is not None:
            rows.append(np.array([ids[a]])); cols.append(np.array([ids[b]]))
    rows = np.concatenate(rows); cols = np.concatenate(cols)
    g = coo_matrix((np.ones(len(rows), np.int8), (rows, cols)), shape=(n, n)).tocsr()
    seen = np.zeros(n, bool)
    for p in seeds:
        nd = node_at(F, lat, p)
        if nd is None or seen[ids[nd]]:
            continue
        order = breadth_first_order(g, ids[nd], directed=True, return_predecessors=False)
        seen[order] = True
    R = np.zeros(Fz.shape, bool)
    R[valid] = seen
    return R


def node_at(F, lat, p, search=3):
    """Floor node under point p (highest floor <= z+0.6), searching nearby columns."""
    Fz = F['Fz']
    iy, ix = lat.index(p[0], p[1])
    best = None
    for r in range(search + 1):
        for dy in range(-r, r + 1):
            for dx in range(-r, r + 1):
                if max(abs(dy), abs(dx)) != r:
                    continue
                y, x = iy + dy, ix + dx
                if not (0 <= y < lat.ny and 0 <= x < lat.nx):
                    continue
                zs = Fz[y, x]
                cand = [(zs[k], k) for k in range(K) if not np.isnan(zs[k]) and zs[k] <= p[2] + 0.6]
                if cand:
                    z, k = max(cand)
                    if best is None or abs(p[2] - z) < best[0]:
                        best = (abs(p[2] - z), (y, x, k))
        if best is not None:
            return best[1]
    return None
