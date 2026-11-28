"""Flatten reachable floors to one level, then coarsen to the raycaster grid.

See map_grid.py for the floor/reach stages. Arrays here are in "image"
orientation: row 0 = north (max world y), column 0 = west, optionally
rotated by 90 degree steps (np.rot90, counter-clockwise) per map.
"""

import heapq
import math

import numpy as np
from scipy import ndimage
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components

from map_grid import K


def select(F, R, lat, rules):
    """Pick one reachable floor per column. rules: list of dicts with optional
    box=(x0,y0,x1,y1) world, zmin, zmax, pick ('lowest'|'highest'|'nearest' to z). First rule
    whose box contains the column and that has a candidate wins."""
    Fz = np.where(R, F['Fz'], np.nan)
    ny, nx = lat.ny, lat.nx
    selz = np.full((ny, nx), np.nan)
    sels = np.full((ny, nx), -1, dtype=np.int64)
    done = np.zeros((ny, nx), bool)
    xs = lat.x0 + (np.arange(nx) + 0.5) * lat.h
    ys = lat.y0 + (np.arange(ny) + 0.5) * lat.h
    X, Y = np.meshgrid(xs, ys)
    for rule in list(rules) + [dict()]:
        inbox = np.ones((ny, nx), bool)
        if 'box' in rule:
            x0, y0, x1, y1 = rule['box']
            inbox = (X >= min(x0, x1)) & (X <= max(x0, x1)) & (Y >= min(y0, y1)) & (Y <= max(y0, y1))
        cand = Fz.copy()
        if 'zmin' in rule:
            cand[cand < rule['zmin']] = np.nan
        if 'zmax' in rule:
            cand[cand > rule['zmax']] = np.nan
        has = ~np.all(np.isnan(cand), axis=2) & inbox & ~done
        pick = rule.get('pick', 'lowest')
        if pick == 'lowest':
            k = np.nanargmin(np.where(np.isnan(cand), np.inf, cand), axis=2)
        elif pick == 'nearest':
            k = np.nanargmin(np.where(np.isnan(cand), np.inf, np.abs(cand - rule['z'])), axis=2)
        else:
            k = np.nanargmax(np.where(np.isnan(cand), -np.inf, cand), axis=2)
        z = np.take_along_axis(cand, k[..., None], 2)[..., 0]
        s = np.take_along_axis(F['Fs'], k[..., None], 2)[..., 0]
        selz[has] = z[has]
        sels[has] = s[has]
        done |= has
        if rule.get('solid'):  # box forced solid (no floor)
            selz[inbox] = np.nan
            sels[inbox] = -1
            done |= inbox
    return selz, sels


def components_2d(selz, step2d):
    ny, nx = selz.shape
    valid = ~np.isnan(selz)
    ids = np.full(selz.shape, -1, np.int64)
    ids[valid] = np.arange(valid.sum())
    rows, cols = [], []
    for a, b, ia, ib in ((selz[:-1], selz[1:], ids[:-1], ids[1:]), (selz[:, :-1], selz[:, 1:], ids[:, :-1], ids[:, 1:])):
        m = ~np.isnan(a) & ~np.isnan(b) & (np.abs(a - b) <= step2d)
        rows.append(ia[m]); cols.append(ib[m])
    rows = np.concatenate(rows); cols = np.concatenate(cols)
    n = int(valid.sum())
    g = coo_matrix((np.ones(len(rows), np.int8), (rows, cols)), shape=(n, n))
    nc, lab = connected_components(g, directed=False)
    L = np.full(selz.shape, -1, np.int64)
    L[valid] = lab
    return L, nc


class Frame:
    """Fine lattice -> image orientation (north up, rotated) transform."""

    def __init__(self, lat, rot):
        self.lat, self.rot = lat, rot % 4
        self.H0, self.W0 = lat.ny, lat.nx

    def arr(self, a):
        return np.rot90(a[::-1], self.rot)

    def rc(self, x, y):
        """world -> fractional (row, col) in transformed fine array."""
        r = self.H0 - (y - self.lat.y0) / self.lat.h
        c = (x - self.lat.x0) / self.lat.h
        H, W = self.H0, self.W0
        for _ in range(self.rot):
            r, c = W - c, r
            H, W = W, H
        return r, c

    def angle(self, theta):
        a = (-theta / (2 * math.pi) - self.rot / 4.0) * 256.0
        return int(round(a)) % 256


def coarsen(open_f, z_f, k, thr=0.5, step2d=0.3, min_part=0.15):
    """open_f/z_f in image orientation (already cropped with margin).

    Each cell's fine floor is split into local components (fine edges joining
    samples within the cell, |dz| <= step2d). The largest one is the cell's
    "dominant" floor. Returns:
      frac    dominant floor area / cell area
      cross_e passable fine edges between the dominant floors of (r,c),(r,c+1)
      cross_s same for (r,c),(r+1,c)
      split   a second local component is also large (cell cut by a thin
              wall or a ledge)"""
    H, W = open_f.shape
    ch, cw = H // k, W // k
    o = open_f[:ch * k, :cw * k]
    z = z_f[:ch * k, :cw * k]
    pe = o[:, :-1] & o[:, 1:] & (np.abs(z[:, :-1] - z[:, 1:]) <= step2d)  # (H, W-1)
    ps = o[:-1, :] & o[1:, :] & (np.abs(z[:-1, :] - z[1:, :]) <= step2d)  # (H-1, W)
    ids = np.full(o.shape, -1, np.int64)
    n = int(o.sum())
    ids[o] = np.arange(n)
    inner_e = pe.copy()
    inner_e[:, k - 1::k] = False
    inner_s = ps.copy()
    inner_s[k - 1::k, :] = False
    rows = np.concatenate([ids[:, :-1][inner_e], ids[:-1, :][inner_s]])
    cols = np.concatenate([ids[:, 1:][inner_e], ids[1:, :][inner_s]])
    g = coo_matrix((np.ones(len(rows), np.int8), (rows, cols)), shape=(n, n))
    _, lab = connected_components(g, directed=False)
    rr, cc = np.nonzero(o)
    cell = (rr // k) * cw + (cc // k)
    size = np.bincount(lab)[lab]  # each sample's local component size
    # dominant component per cell: largest size, ties -> smallest label
    order = np.lexsort((lab, -size, cell))
    first = np.ones(len(order), bool)
    first[1:] = cell[order][1:] != cell[order][:-1]
    dom_lab = np.full(ch * cw, -1, np.int64)
    dom_lab[cell[order][first]] = lab[order][first]
    dom = np.zeros(o.shape, bool)
    dom[rr, cc] = lab == dom_lab[cell]
    frac = dom.reshape(ch, k, cw, k).mean(axis=(1, 3))
    # second-largest component size per cell
    pairs, counts = np.unique(np.stack([cell, lab]), axis=1, return_counts=True)
    minsz = max(3, int(round(min_part * k * k)))
    big = counts >= minsz
    nbig = np.bincount(pairs[0][big], minlength=ch * cw).reshape(ch, cw)
    split = nbig >= 2
    de = pe & dom[:, :-1] & dom[:, 1:]
    dsth = ps & dom[:-1, :] & dom[1:, :]
    cross_e = np.zeros((ch, cw), np.int64)
    cross_s = np.zeros((ch, cw), np.int64)
    for c in range(cw - 1):
        cross_e[:, c] = de[:, (c + 1) * k - 1].reshape(ch, k).sum(1)
    for r in range(ch - 1):
        cross_s[r, :] = dsth[(r + 1) * k - 1, :].reshape(cw, k).sum(1)
    return frac, cross_e, cross_s, split


def resolve(frac, cross_e, cross_s, split, thr, min_cross=1, protect=None):
    """Open cells by coverage; cells cut in two by a thin wall or ledge are
    walls; then split adjacent open cells that the fine floor does not
    connect across their shared edge."""
    if protect is None:
        protect = np.zeros(frac.shape, bool)
    op = (frac >= thr) & ~split
    op |= protect
    for _ in range(200):
        changed = False
        bad_e = op[:, :-1] & op[:, 1:] & (cross_e[:, :-1] < min_cross)
        bad_s = op[:-1, :] & op[1:, :] & (cross_s[:-1, :] < min_cross)
        loser = np.zeros_like(op)
        for (r, c) in zip(*np.nonzero(bad_e)):
            a, b = (r, c), (r, c + 1)
            pick = a if (bool(protect[a]), frac[a]) < (bool(protect[b]), frac[b]) else b
            if not protect[pick]:
                loser[pick] = True
        for (r, c) in zip(*np.nonzero(bad_s)):
            a, b = (r, c), (r + 1, c)
            pick = a if (bool(protect[a]), frac[a]) < (bool(protect[b]), frac[b]) else b
            if not protect[pick]:
                loser[pick] = True
        if loser.any():
            op &= ~loser
            changed = True
        if not changed:
            break
    return op


def scc_roots(lab, links):
    """Strongly connected groups of 2D components joined by one-way
    teleporter links: returns root id per label (label 0 = wall -> 0).
    Two components merge only if each can reach the other."""
    n = int(lab.max()) + 1
    rows = [int(lab[p]) for p, q in links if lab[p] > 0 and lab[q] > 0]
    cols = [int(lab[q]) for p, q in links if lab[p] > 0 and lab[q] > 0]
    g = coo_matrix((np.ones(len(rows), np.int8), (rows, cols)), shape=(n, n))
    _, scc = connected_components(g, directed=True, connection='strong')
    # canonical root = smallest label in the group
    root = np.zeros(n, np.int64)
    first = {}
    for i in range(n):
        first.setdefault(int(scc[i]), i)
        root[i] = first[int(scc[i])]
    root[0] = 0
    return root


def carve(op, frac, cross_e, cross_s, groups, links=()):
    """Make all seed groups mutually reachable. groups: list of (r,c) seed cells.
    links: list of ((r,c),(r,c)) teleporter cell pairs (directed).
    Path search: Dijkstra over cells, steps need fine crossing > 0;
    open cells cost 0.01, closed cells 1 + (1-frac)."""
    ch, cw = op.shape
    carved = []

    for _ in range(256):
        lab, _n = ndimage.label(op)
        # union teleport links
        root = scc_roots(lab, links)

        def find(a):
            return int(root[a])
        roots = {}
        for g in groups:
            if lab[g] > 0:
                roots.setdefault(find(lab[g]), []).append(g)
        if len(roots) <= 1:
            break
        # biggest group of seeds is the main set
        main = max(roots, key=lambda r: len(roots[r]))
        target = [r for r in roots if r != main][0]
        rl = root[lab]
        mainmask = (lab > 0) & (rl == main)
        tgtmask = (lab > 0) & (rl == target)
        dist = np.full((ch, cw), np.inf)
        prev = {}
        pq = []
        for (r, c) in zip(*np.nonzero(mainmask)):
            dist[r, c] = 0
            pq.append((0.0, r, c))
        heapq.heapify(pq)
        found = None
        while pq:
            dd, r, c = heapq.heappop(pq)
            if dd > dist[r, c]:
                continue
            if tgtmask[r, c]:
                found = (r, c)
                break
            for dr, dc in ((0, 1), (0, -1), (1, 0), (-1, 0)):
                rr, cc = r + dr, c + dc
                if not (0 < rr < ch - 1 and 0 < cc < cw - 1):
                    continue
                if dc == 1:
                    x = cross_e[r, c]
                elif dc == -1:
                    x = cross_e[r, cc]
                elif dr == 1:
                    x = cross_s[r, c]
                else:
                    x = cross_s[rr, c]
                cost = 0.01 if op[rr, cc] else 1.0 + (1.0 - frac[rr, cc])
                if x <= 0:
                    cost += 6.0  # forced through a wall: avoid unless needed
                nd = dd + cost
                if nd < dist[rr, cc]:
                    dist[rr, cc] = nd
                    prev[(rr, cc)] = (r, c)
                    heapq.heappush(pq, (nd, rr, cc))
        if found is None:
            raise RuntimeError('cannot connect spawn groups')
        cur = found
        while cur in prev:
            if not op[cur]:
                op[cur] = True
                carved.append(cur)
            cur = prev[cur]
    return op, carved
