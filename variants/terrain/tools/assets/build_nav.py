"""Build bot waypoint graphs (src/gen/nav.s) from the generated map grids.

Input: src/gen/maps.s (decoded with check_nav.load_maps, which reuses the
check_maps.py parser). Output (all private, like maps.s):
  src/gen/nav.s                       one .segment "NAV" region per map
  build/previews/nav/NN.png           grid, nodes, links, cellmap colouring
  build/previews/nav/contact-sheet.png
  docs/NAV.md                         method + per-map table
  build/work/nav_cache/NN.json        per-map results (--reuse rewrites outputs only)

Per map (details in docs/NAV.md "Method"):
  1. initial nodes: every usable teleporter entrance, teleporter exits and
     CTF flags, greedy max-coverage nodes (line of sight within R), then
     link repair until every node reaches every goal node over links;
  2. policy: walking-nearest (Voronoi) cellmap + all-pairs shortest paths over
     straight-steerable links, preferring links into adjacent regions;
  3. simulation-driven local search (check_nav.vec_simulate on fixed random
     pairs): add / move / swap nodes where simulated bots fail, up to 64.
Maps are built in parallel worker processes (--jobs).

Deterministic: fixed seeds, sorted iteration, no set-order dependence.
Usage: python -I tools/assets/build_nav.py [--maps 0,9,...] [--jobs N] [--no-previews] [--reuse]
"""

import argparse
import colorsys
import heapq
import json
import math
import os
import site
import time
import sys
from collections import deque
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
if site.getusersitepackages() not in sys.path:  # numpy/Pillow live in the user site (python -I hides it)
    sys.path.append(site.getusersitepackages())

import numpy as np  # noqa: E402
from PIL import Image, ImageDraw, ImageFont  # noqa: E402

import check_nav as cn  # noqa: E402
from check_nav import is_entrance, is_exit  # noqa: E402

ROOT = HERE.parents[1]
OUT_ASM = ROOT / 'src/gen/nav.s'
PREV = ROOT / 'build/previews/nav'
DOC = ROOT / 'docs/NAV.md'
CACHE = ROOT / 'build/work/nav_cache'

MAX_NODES = cn.MAX_NODES
RMAX = 12                # largest coverage radius considered (visibility cache)
EDGE_MAX = 20.0          # longest node-to-node link (cells)
STEER_MAX = 8.0          # links without line of sight (steering model with wall sliding) up to this length
BUILD_SEED = 1           # simulation seed used while building (check_nav.py uses 7)
BUILD_PAIRS = 4000
SIM_MIN = cn.SUCCESS_MIN
GREEDY_CANDS = 6
SWAPS = 40                # node removals allowed once the search is stuck at the limit
CM_REFINE = 0             # cellmap refinement passes (0 = plain Voronoi)
ADJ_PEN = 3.0            # link not reachable straight from the whole region
ADJ_PEN_ADD = 10.0
BIG = 100000
DEBUG = False

# (coverage radius, soft node kinds, coverage node cap) tried in order; the
# first one whose links can be repaired within 64 nodes is searched
CONFIGS = [
    (8, ('exit', 'flag'), 44),
    (10, ('flag',), 28),
    (12, (), 16),
]


def blk(c):
    return (c[1] >> 1) * 32 + (c[0] >> 1)


def edist(a, b):
    return math.hypot(a[0] - b[0], a[1] - b[1])


def nbr4(c):
    x, y = c
    return ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1))


# ------------------------------------------------------------ map analysis

class Info:
    """Per-map derived data and caches shared by all configurations."""

    def __init__(self, m):
        self.m = m
        W, H = m.W, m.H
        self.core = set(cn.core_cells(m))
        self.core_list = sorted(self.core)
        self.core_std = {c for c in self.core if m.standable(*c)}
        # Chebyshev distance to the nearest wall (8-neighbour BFS)
        cl = [[99] * W for _ in range(H)]
        dq = deque()
        for y in range(H):
            for x in range(W):
                if not m.open(x, y):
                    cl[y][x] = 0
                    dq.append((x, y))
        while dq:
            x, y = dq.popleft()
            for dy in (-1, 0, 1):
                for dx in (-1, 0, 1):
                    nx, ny = x + dx, y + dy
                    if 0 <= nx < W and 0 <= ny < H and cl[ny][nx] > cl[y][x] + 1:
                        cl[ny][nx] = cl[y][x] + 1
                        dq.append((nx, ny))
        self.clear = cl
        # state graph (cell, armed) from spawn 0, reversed for distance-to-goal
        scc = cn.scc_states(m)
        self.rev = {}
        for st in sorted(scc):
            (x, y), armed = st
            for nb in nbr4((x, y)):
                if m.open(*nb):
                    ns = m.enter(nb, armed)
                    if ns in scc:
                        self.rev.setdefault(ns, []).append(st)
        self.scc = scc
        # usable teleporter entrances: entered armed from a core state, exit in the core
        self.entrances = []
        for e in m.entrances:
            ex = m.exit_of[m.grid[e[1]][e[0]] - 0xA0]
            if (ex, False) in scc and any((n, True) in scc for n in nbr4(e)):
                self.entrances.append(e)
        self.walk_ok = {c for c in self.core | m.reach if m.standable(*c)}
        self.near_ent = {}          # cell -> entrances within one cell (8 neighbours)
        for e in m.entrances:
            for dy in (-1, 0, 1):
                for dx in (-1, 0, 1):
                    self.near_ent.setdefault((e[0] + dx, e[1] + dy), set()).add(e)
        self._rs = {}
        self._vis, self._seen, self._los, self._st, self._wd, self._geo = {}, {}, {}, {}, {}, {}
        self._br, self._bt, self._leave = {}, {}, {}

    def clr(self, c):
        return min(self.clear[c[1]][c[0]] - 1, 2)

    # straight-line tests (cached)
    def los(self, a, b, armed=None):
        key = (a, b, armed)
        r = self._los.get(key)
        if r is None:
            r = self._los[key] = cn.los(self.m, a, b, armed)
        return r

    def steer(self, a, b, armed=None):
        key = (a, b, armed)
        r = self._st.get(key)
        if r is None:
            r = self._st[key] = cn.steer(self.m, a, b, armed)
        return r

    def rs(self, a, b, armed=None):
        """a bot on cell a gets to cell b by steering straight at it
        (check_nav.reachable_straight, cached)"""
        if a == b:
            return True
        key = (a, b, armed)
        r = self._rs.get(key)
        if r is not None:
            return r
        d = edist(a, b)
        if d > EDGE_MAX:
            r = False
        elif self.los(a, b, armed):
            r = True
            if self.near_ent:
                for c in cn.line_cells(a[0], a[1], b[0], b[1]):
                    e = self.near_ent.get(c)
                    if e and (len(e) > 1 or b not in e):
                        r = self.steer(a, b, armed)
                        break
        else:
            r = d <= STEER_MAX and self.steer(a, b, armed)
        self._rs[key] = r
        return r

    def leave(self, c, t, armed=None):
        """Movement model from the centre of cell c steering at cell t until
        the bot centre leaves c's 2x2 block -> (cell entered, steps) or None if
        it stalls / reaches t inside the block. Entering an armed entrance
        teleports (the exit cell is returned)."""
        key = (c, t)
        r = self._leave.get(key, 0)
        if r != 0:
            return r
        m = self.m
        b0 = blk(c)
        px, py = c[0] + 0.5, c[1] + 0.5
        cx, cy = c
        if armed is None:
            armed = m.plain(*c)
        tx, ty = t[0] + 0.5, t[1] + 0.5
        r = None
        last = (px, py)
        for k in range(1, 48):
            dx, dy = tx - px, ty - py
            d = math.hypot(dx, dy)
            if d < 1e-6:
                break
            s_ = min(cn.BOT_SPEED, d) / d
            nx = px + dx * s_
            if cn._box_free(m, nx, py):
                px = nx
            ny = py + dy * s_
            if cn._box_free(m, px, ny):
                py = ny
            q = (int(px), int(py))
            if q != (cx, cy):
                cx, cy = q
                q2, armed = m.enter(q, armed)
                if q2 != q:
                    r = (q2, k)
                    break
                if blk(q) != b0:
                    r = (q, k)
                    break
            if k % 8 == 0:
                if abs(px - last[0]) + abs(py - last[1]) < 0.05:
                    break
                last = (px, py)
        self._leave[key] = r
        return r

    def block_reach(self, b, st, p):
        """target cell p reachable by steering straight from every cell in st"""
        key = (b, p)
        r = self._br.get(key)
        if r is None:
            r = self._br[key] = all(self.rs(c, p) for c in st)
        return r

    def seen_by(self, p, R):
        """core standable cells within R with a walkable straight line to p"""
        key = (p, R)
        if key not in self._seen:
            if p not in self._vis:
                out = {}
                for y in range(p[1] - RMAX, p[1] + RMAX + 1):
                    for x in range(p[0] - RMAX, p[0] + RMAX + 1):
                        c = (x, y)
                        d = edist(c, p)
                        if d <= RMAX and c in self.core_std and self.los(c, p):
                            out[c] = d
                self._vis[p] = out
            self._seen[key] = {c for c, d in self._vis[p].items() if d <= R}
        return self._seen[key]

    def wdist(self, p, cells):
        """min plain walking distance (no teleports) from cell p to any of cells"""
        d = self._wd.get(p)
        if d is None:
            d = {p: 0}
            dq = deque([p])
            while dq:
                c = dq.popleft()
                for n in nbr4(c):
                    if n in self.walk_ok and n not in d:
                        d[n] = d[c] + 1
                        dq.append(n)
            self._wd[p] = d
        return min((d[c] for c in cells if c in d), default=999)

    def geo_map(self, t):
        """steps to reach cell t from every (cell, armed) state (teleports
        taken, re-arming rules), via reverse BFS"""
        r = self._geo.get(t)
        if r is None:
            r = {}
            dq = deque()
            for st in ((t, True), (t, False)):
                if st in self.scc:
                    r[st] = 0
                    dq.append(st)
            while dq:
                st = dq.popleft()
                for p in self.rev.get(st, ()):
                    if p not in r:
                        r[p] = r[st] + 1
                        dq.append(p)
            self._geo[t] = r
        return r

    def geo(self, c, t):
        """walking steps from a bot standing on cell c to cell t; an entrance
        cell counts as its exit (stepping onto it teleports)"""
        m = self.m
        r = self.geo_map(t)
        if is_entrance(m.grid[c[1]][c[0]]):
            ex = m.exit_of[m.grid[c[1]][c[0]] - 0xA0]
            return r.get((ex, False), 9999)
        v = r.get((c, m.plain(*c)))
        if v is None:
            v = min(r.get((c, True), 9999), r.get((c, False), 9999))
        return v

    def path_to(self, c, t):
        """walking path from a bot on c to t following decreasing distance:
        [(cell stepped on, teleported)]"""
        m = self.m
        r = self.geo_map(t)
        st = (c, m.plain(*c))
        if st not in r:
            return []
        out = []
        while r[st] > 0 and len(out) < 4096:
            (x, y), armed = st
            best = None
            for nb in nbr4((x, y)):
                if m.open(*nb):
                    ns = m.enter(nb, armed)
                    if ns in r and r[ns] == r[st] - 1 and (best is None or ns < best[0]):
                        best = (ns, nb)
            if best is None:
                break
            ns, nb = best
            out.append((nb, ns[0] != nb))
            if ns[0] != nb:
                out.append((ns[0], False))
            st = ns
        return out


def doorways(info):
    """Cells where the open region narrows: a <= 3-cell run (row or column)
    with runs >= 3 cells longer two cells to either side. One representative
    per 8-connected group."""
    m = info.m

    def run(c, dx, dy):
        if not m.open(*c):
            return 0
        n = 1
        for s in (1, -1):
            x, y = c[0] + s * dx, c[1] + s * dy
            while m.open(x, y):
                n += 1
                x, y = x + s * dx, y + s * dy
        return n
    cells = set()
    for c in info.core_list:
        if not m.plain(*c):
            continue
        for dx, dy in ((1, 0), (0, 1)):
            w = run(c, dx, dy)
            if w > 3:
                continue
            px, py = dy, dx
            q = [(c[0] + k * px, c[1] + k * py) for k in (-2, -1, 1, 2)]
            if all(m.open(*z) for z in q) and run(q[0], dx, dy) >= w + 3 and run(q[3], dx, dy) >= w + 3:
                cells.add(c)
                break
    seen, reps = set(), []
    for c in sorted(cells):
        if c in seen:
            continue
        grp, dq = [], deque([c])
        seen.add(c)
        while dq:
            q = dq.popleft()
            grp.append(q)
            for dy in (-1, 0, 1):
                for dx in (-1, 0, 1):
                    n = (q[0] + dx, q[1] + dy)
                    if n in cells and n not in seen:
                        seen.add(n)
                        dq.append(n)
        cx = sum(q[0] for q in grp) / len(grp)
        cy = sum(q[1] for q in grp) / len(grp)
        reps.append(min(grp, key=lambda q: (edist(q, (cx, cy)), q)))
    return reps


def spawn_clusters(m, radius=4, min_count=3):
    pts = sorted({(s[0], s[1]) for s in m.spawns})
    out = []
    while pts:
        counts = [(sum(1 for q in pts if max(abs(q[0] - p[0]), abs(q[1] - p[1])) <= radius), p) for p in pts]
        cnt, best = max(counts, key=lambda t: (t[0], -t[1][1], -t[1][0]))
        if cnt < min_count:
            break
        grp = [q for q in pts if max(abs(q[0] - best[0]), abs(q[1] - best[1])) <= radius]
        cx = sum(q[0] for q in grp) / len(grp)
        cy = sum(q[1] for q in grp) / len(grp)
        out.append(min(grp, key=lambda q: (edist(q, (cx, cy)), q)))
        pts = [q for q in pts if q not in grp]
    return out


# ------------------------------------------------------------ graph

class Graph:
    def __init__(self, info):
        self.info = info
        self.m = info.m
        self.nodes = []        # cells
        self.kinds = []
        self.blocks = {}       # block -> node index (non-entrance nodes)

    def is_ent(self, i):
        c = self.nodes[i]
        return is_entrance(self.m.grid[c[1]][c[0]])

    def add(self, c, kind):
        i = len(self.nodes)
        self.nodes.append(c)
        self.kinds.append(kind)
        if not is_entrance(self.m.grid[c[1]][c[0]]):
            self.blocks.setdefault(blk(c), i)
        return i

    def free(self, c):
        return blk(c) not in self.blocks

    def place(self, c, kind, dedupe=2.5, reach=2):
        """Soft node near cell c: the best-clearance plain core cell within
        Chebyshev `reach` in mutual sight of c with a free 2x2 block; skipped
        if a node within `dedupe` already sees c."""
        m, info = self.m, self.info
        if c not in info.core:
            return None
        for i, n in enumerate(self.nodes):
            if not self.is_ent(i) and edist(n, c) <= dedupe and info.los(c, n) and info.los(n, c):
                return None
        best = None
        for dy in range(-reach, reach + 1):
            for dx in range(-reach, reach + 1):
                q = (c[0] + dx, c[1] + dy)
                if q in info.core and m.plain(*q) and self.free(q) and \
                        (q == c or (info.los(c, q) and info.los(q, c))):
                    key = (-info.clr(q), edist(q, c), q)
                    if best is None or key < best:
                        best = key
        if best is None:
            return None
        return self.add(best[2], kind)

    def block_cells(self, b):
        """standable cells of block b a bot can be on (core first)"""
        m, info = self.m, self.info
        bx, by = b % 32, b // 32
        cells = [(x, y) for y in (2 * by, 2 * by + 1) for x in (2 * bx, 2 * bx + 1) if m.open(x, y)]
        return [c for c in cells if c in info.core_std] or \
            [c for c in cells if m.standable(*c)] or cells

    def open_blocks(self):
        m = self.m
        return [b for b in range(1024)
                if any(m.open(x, y) for y in (2 * (b // 32), 2 * (b // 32) + 1)
                       for x in (2 * (b % 32), 2 * (b % 32) + 1))]

    # -- policy
    def gdist(self, h, g):
        """walking steps from node h to node g"""
        if h == g:
            return 0
        return self.gdist_cell(self.nodes[h], g)

    def gdist_cell(self, c, g):
        """walking steps from a bot on cell c to node g; to an entrance node =
        steps to step onto it armed (from a plain neighbour)"""
        info, m = self.info, self.m
        pg = self.nodes[g]
        if c == pg:
            return 0
        if self.is_ent(g):
            return 1 + min((info.geo(c, q) for q in nbr4(pg)
                            if q in info.core and m.plain(*q)), default=9998)
        return info.geo(c, pg)

    def voronoi(self):
        """initial cellmap: the node reachable from all the block's cells that
        is nearest by walking (else the nearest by walking)"""
        info = self.info
        n = len(self.nodes)
        goals = [i for i in range(n) if not self.is_ent(i)]
        cm = [0xFF] * 1024
        for b in self.open_blocks():
            st = self.block_cells(b)
            full = [i for i in goals if info.block_reach(b, st, self.nodes[i])]
            pool = full or goals
            cm[b] = min(pool, key=lambda i: (info.wdist(self.nodes[i], st), edist(st[0], self.nodes[i]), i))
        return cm

    def light_data(self):
        """G (node -> node walking steps), PR (links usable from a node's own
        cell / an entrance's exit), D (graph distance over PR links),
        goalmask, cblocks, REACH (core block x node: reachable straight from
        every cell of the block)."""
        info = self.info
        n = len(self.nodes)
        nodes = self.nodes
        self.cblocks = [b for b in self.open_blocks() if any(c in info.core_std for c in self.block_cells(b))]
        self.G = np.array([[self.gdist(h, g) for g in range(n)] for h in range(n)], dtype=np.float32)
        self.goalmask = np.array([not self.is_ent(i) for i in range(n)])
        self.REACH = np.array([[info.block_reach(b, self.block_cells(b), p) for p in nodes]
                               for b in self.cblocks], dtype=bool).reshape(len(self.cblocks), n)
        self.PR = np.zeros((n, n), dtype=bool)
        D = np.full((n, n), np.inf)
        for a in range(n):
            pa = nodes[a]
            src, armed, w0 = pa, None, 0.0
            if self.is_ent(a):
                src, armed, w0 = self.m.exit_of[self.m.grid[pa[1]][pa[0]] - 0xA0], False, 1.0
            D[a, a] = 0.0
            for h in range(n):
                if h != a:
                    self.PR[a, h] = nodes[h] == src or info.rs(src, nodes[h], armed)
                    if self.PR[a, h]:
                        D[a, h] = w0 + edist(src, nodes[h])
        for k in range(n):
            D = np.minimum(D, D[:, k:k + 1] + D[k:k + 1, :])
        self.D = D

    def policy_adj(self):
        """Voronoi cellmap (walking-nearest node reachable from the whole
        block) + hops = shortest paths over links (node h steerable from a's
        cell, or from an entrance's exit). Links between ADJACENT regions that
        every cell of a's region can steer to cost the walking distance; other
        adjacent links cost ADJ_PEN x + ADJ_PEN_ADD, non-adjacent links more,
        so a bot heading for the next node passes straight into that node's
        region."""
        self.light_data()
        cm = self.voronoi()
        hop = self.adj_hops(cm)
        if CM_REFINE:
            for _ in range(CM_REFINE):
                cm2 = self.refine_cellmap(cm, hop)
                if cm2 == cm:
                    break
                cm = cm2
                hop = self.adj_hops(cm)
        n = len(self.nodes)
        self.cm, self.hp = cm, hop
        self.weak, self.broken = [], [(a, b2) for a in range(n) for b2 in range(n) if hop[a][b2] == 0xFF]
        self.fallback = [(b % 32, b // 32) for k, b in enumerate(self.cblocks) if not self.REACH[k, cm[b]]]
        return cm, hop

    def refine_cellmap(self, cm, hop):
        """Re-pick each core block's node among the nodes steerable from all its
        cells: the one whose hop row gives a target steerable from all the
        block's cells and closer to the goal than the block for the most goal
        nodes (its own goal counts as served); ties keep the current node."""
        n = len(self.nodes)
        H = np.array(hop, dtype=np.int64)
        bad = H == 0xFF
        Hs = np.where(bad, 0, H)
        cols = np.arange(n)
        if not hasattr(self, 'CG') or self.CG.shape != (len(self.cblocks), n):
            self.CG = np.array([[min(self.gdist_cell(c, g) for c in self.block_cells(b)) for g in range(n)]
                                for b in self.cblocks], dtype=np.float32).reshape(len(self.cblocks), n)
        nb_of = np.array([blk(p) for p in self.nodes])
        out = list(cm)
        for k, b in enumerate(self.cblocks):
            cands = [i for i in range(n) if self.goalmask[i] and self.REACH[k, i]]
            if len(cands) < 2:
                continue
            Hc = Hs[cands]
            ok = self.REACH[k][Hc] & (self.G[Hc, cols[None, :]] < self.CG[k][None, :]) & ~bad[cands] \
                & (nb_of[Hc] != b)
            ok[np.arange(len(cands)), cands] = True
            score = (ok & self.goalmask[None, :]).sum(axis=1)
            cur = cands.index(cm[b]) if cm[b] in cands else None
            best = int(np.argmax(score))
            if cur is None or score[best] > score[cur]:
                out[b] = cands[best]
        return out

    def adj_hops(self, cm):
        m = self.m
        n = len(self.nodes)
        adj = set()
        for b in self.open_blocks():
            bx, by = b % 32, b // 32
            for nb_ in ((b + 1) if bx < 31 else None, (b + 32) if by < 31 else None):
                if nb_ is None or cm[nb_] == 0xFF or cm[nb_] == cm[b]:
                    continue
                c1 = self.block_cells(b)
                c2 = set(self.block_cells(nb_))
                if any(q in c2 for c in c1 for q in nbr4(c)):
                    adj.add((cm[b], cm[nb_]))
                    adj.add((cm[nb_], cm[b]))
        for e in range(n):
            if not self.is_ent(e):
                continue
            pe = self.nodes[e]
            for q in nbr4(pe):
                if m.plain(*q) and cm[blk(q)] != 0xFF:
                    adj.add((cm[blk(q)], e))
            ex = m.exit_of[m.grid[pe[1]][pe[0]] - 0xA0]
            if cm[blk(ex)] != 0xFF:
                adj.add((e, cm[blk(ex)]))
        W = np.full((n, n), np.inf)
        N = np.full((n, n), -1, dtype=np.int64)
        for a in range(n):
            W[a, a] = 0.0
            N[a, a] = a
        members = {a: [] for a in range(n)}
        for k, b in enumerate(self.cblocks):
            if cm[b] != 0xFF:
                members[cm[b]].append(k)
        for a in range(n):
            ks = members[a]
            for b2 in range(n):
                if b2 == a or not self.PR[a, b2]:
                    continue                 # every link is steerable from the node / exit
                g_ab = float(self.G[a, b2])
                if self.is_ent(a):
                    w = 1.0 + g_ab + (0.0 if (a, b2) in adj else ADJ_PEN_ADD)
                elif (a, b2) in adj and all(self.REACH[k, b2] for k in ks):
                    w = g_ab
                elif (a, b2) in adj:
                    w = ADJ_PEN * g_ab + ADJ_PEN_ADD
                else:
                    w = ADJ_PEN * g_ab + 3 * ADJ_PEN_ADD      # non-adjacent: only to keep the graph connected
                if w < W[a, b2]:
                    W[a, b2] = w
                    N[a, b2] = b2
        for k in range(n):
            cand = W[:, k:k + 1] + W[k:k + 1, :]
            better = cand < W - 1e-9
            W = np.where(better, cand, W)
            N = np.where(better, np.repeat(N[:, k:k + 1], n, axis=1), N)
        return [[int(N[a, b2]) if N[a, b2] >= 0 else 0xFF for b2 in range(n)] for a in range(n)]

    def transition_eval(self, cm, hop, goals=None):
        """Cell-level transition model. For goal node g and core standable cell
        c (bot at the cell centre): target = nodes[hop[cm[blk(c)]][g]];
        next = the cell where the bot leaves the block (Info.leave). J_g(c) =
        steps until a cell of g's region (absorbing), BIG on stall or cycle.
        Returns ({g: {cell: J}}, Counter of terminal cells of failing chains
        weighted by the number of failing cells that end there)."""
        info = self.info
        n = len(self.nodes)
        goals = goals if goals is not None else [i for i in range(n) if not self.is_ent(i)]
        cells = sorted(info.core_std)
        out = {}
        term = {}
        for g in goals:
            J = {}
            T = {}
            for c0 in cells:
                if c0 in J:
                    continue
                chain = []
                onchain = set()
                c = c0
                val, tc = None, None
                while True:
                    if c in J:
                        val, tc = J[c], T.get(c)
                        break
                    r = cm[blk(c)]
                    if r == g:
                        val = 0
                        J[c] = 0
                        break
                    if c in onchain or r == 0xFF or c not in info.core_std:
                        val, tc = BIG, c
                        break
                    h = hop[r][g]
                    if h == 0xFF:
                        val, tc = BIG, c
                        break
                    nx = info.leave(c, self.nodes[h])
                    onchain.add(c)
                    if nx is None:
                        chain.append((c, 0))
                        val, tc = BIG, c
                        break
                    chain.append((c, nx[1]))
                    c = nx[0]
                for cc, st in reversed(chain):
                    if val >= BIG:
                        J[cc] = BIG
                        T[cc] = tc
                    else:
                        val = val + st
                        J[cc] = val
            for cc, v in J.items():
                if v >= BIG and T.get(cc) is not None:
                    term[(T[cc], g)] = term.get((T[cc], g), 0) + 1
            out[g] = J
        self.term = term
        return out

    def failures(self, cm=None, hop=None):
        """Estimated failure probability of a random (start cell, goal cell)
        pair: per goal node, the fraction of core cells whose transition chain
        fails, weighted by the share of core cells in that goal's region (the
        terminal-cell counts in self.term are weighted the same way)."""
        cm = cm if cm is not None else self.cm
        hop = hop if hop is not None else self.hp
        Js = self.transition_eval(cm, hop)
        info = self.info
        size = {}
        for c in info.core_std:
            r = cm[blk(c)]
            size[r] = size.get(r, 0) + 1
        tot = len(info.core_std)
        w = {g: size.get(g, 0) / tot for g in Js}
        self.term = {k: v * w[k[1]] for k, v in self.term.items()}
        f = sum(w[g] * sum(1 for v in J.values() if v >= BIG) / max(len(J), 1) for g, J in Js.items())
        # inside the goal's region the bot steers straight at the goal cell:
        # count region (cell, goal cell) pairs that cannot be steered
        reg = {}
        for c in sorted(info.core_std):
            reg.setdefault(cm[blk(c)], []).append(c)
        for g in Js:
            cs = reg.get(g, [])
            if len(cs) < 2:
                continue
            bad = 0
            for t in cs:
                for c in cs:
                    if c != t and not info.rs(c, t):
                        bad += 1
                        self.term[(c, g)] = self.term.get((c, g), 0) + w[g] / len(cs)
                        self.term[(t, g)] = self.term.get((t, g), 0) + w[g] / len(cs)
            f += w[g] * (len(cs) / tot) * bad / (len(cs) * (len(cs) - 1))
        return f

    def policy(self):
        return self.policy_adj()

    def links(self):
        """distinct (a, hop[a][g]) pairs actually used"""
        out = set()
        n = len(self.nodes)
        for a in range(n):
            for g in range(n):
                h = self.hp[a][g]
                if h != a and h != 0xFF:
                    out.add((a, h))
        return sorted(out)


# ------------------------------------------------------------ construction

def add_along(g, src, t, armed=None, avoid_block=None):
    """Add a node on the walking path from cell src toward cell t: the
    farthest path cell (before any teleport) src can steer straight to whose
    block is free (and not avoid_block). Returns the node index or None."""
    m, info = g.m, g.info
    if armed is None:
        armed = m.plain(*src)
    best = None
    for c, tele in info.path_to(src, t):
        if tele:
            break
        if c in info.core and m.plain(*c) and g.free(c) and blk(c) != avoid_block and \
                info.rs(src, c, armed):
            best = c
    if best is None or len(g.nodes) >= MAX_NODES:
        return None
    return g.add(best, 'path')


def broken_links(g):
    """(a, target) node pairs with no chain of links from a to the target
    (goal nodes first, then teleporter-entrance targets)"""
    n = len(g.nodes)
    br = [(a, t) for a in range(n) for t in range(n) if a != t and not np.isfinite(g.D[a, t])]
    return sorted(br, key=lambda p: (not g.goalmask[p[1]], p))


def repair_step(g):
    """add one node toward the first broken pair, starting from the node
    reachable over links that is closest (walking) to the target; for an
    entrance target the walk ends on a cell from which the bot steps onto
    it armed. -> 'ok' | 'added' | ('fail', target)"""
    br = broken_links(g)
    if not br:
        return 'ok'
    m, info = g.m, g.info
    a, t = br[0]
    dests = [g.nodes[t]]
    if g.is_ent(t):
        e = g.nodes[t]
        dests = sorted(q for q in nbr4(e) if (q, True) in info.scc)
    frontier = [f for f in range(len(g.nodes)) if np.isfinite(g.D[a, f])]
    frontier.sort(key=lambda f: (g.G[f, t], f))
    for f in frontier:
        pf = g.nodes[f]
        src, armed = pf, None
        if g.is_ent(f):
            src, armed = m.exit_of[m.grid[pf[1]][pf[0]] - 0xA0], False
        for d in dests:
            if add_along(g, src, d, armed) is not None:
                return 'added'
        if g.is_ent(t):
            for d in dests:                      # a node right next to the pad
                if m.plain(*d) and g.free(d) and len(g.nodes) < MAX_NODES and info.rs(d, g.nodes[t]):
                    g.add(d, 'path')
                    return 'added'
    if DEBUG:
        print('      repair failed', a, g.nodes[a], '->', t, g.nodes[t])
    return ('fail', t)


def repair_links(g):
    """Add nodes until every node reaches every other node over links (a link
    = straight steering from the node's cell, or from an entrance's exit).
    A teleporter entrance that cannot be linked into is dropped (bots then
    never route through that teleporter). -> False if the goal nodes cannot
    be connected within MAX_NODES."""
    while True:
        g.light_data()
        r = repair_step(g)
        if r == 'ok':
            return True
        if r == 'added':
            if len(g.nodes) > MAX_NODES:
                return False
            continue
        t = r[1]
        if not g.is_ent(t):
            return False
        cell = g.nodes[t]
        keep = [i for i in range(len(g.nodes)) if i != t]
        restore(g, ([g.nodes[i] for i in keep], [g.kinds[i] for i in keep]))
        g.dropped = getattr(g, 'dropped', []) + [cell]


def snapshot(g):
    return (list(g.nodes), list(g.kinds))


def restore(g, snap):
    g.nodes, g.kinds, g.blocks = [], [], {}
    for c, k in zip(*snap):
        g.add(c, k)


def sim_eval(g):
    """policy + simulated failure rate on the build trial set
    -> (rate, failures [(start, goal, stall cell)])"""
    g.policy()
    ok, tot, fails, _ = cn.run_sim(g.m, g.nodes, g.cm, g.hp, BUILD_PAIRS, BUILD_SEED)
    return (tot - ok) / max(tot, 1), fails


def greedy(g, limit, log=None):
    """Simulation-driven local search. Each step simulates the runtime on the
    build trial set, collects the cells where failing bots end up, and tries
    candidate operations around the most frequent ones: add a node at the
    cell, on the walk from it toward the goal (farthest cell steerable from
    it, midway, 1 and 3 steps along), or at the goal; or move the node the
    bot was steering at to a neighbouring cell it can reach (one node per
    2x2 block throughout). The operation with the lowest failure rate is
    applied; stops at a 0 failure rate or when nothing improves (after
    widening the candidate set twice). Node count stays <= limit."""
    m, info = g.m, g.info
    rate, fails = sim_eval(g)
    hist = [(len(g.nodes), rate)]
    top = (rate, len(g.nodes), snapshot(g))
    widen = 1
    swaps = 0
    tabu = set()
    while fails:
        agg = {}
        for s_, gl, last in fails:
            agg.setdefault(last, []).append(gl)
        ops = []

        def add_op(q):
            if len(g.nodes) < limit and q in info.core_std and g.free(q) and \
                    q not in tabu and ('add', q) not in ops:
                ops.append(('add', q))

        def move_op(i, q):
            if g.is_ent(i) or q == g.nodes[i] or q not in info.core_std:
                return
            if blk(q) != blk(g.nodes[i]) and not g.free(q):
                return
            if ('move', i, q) not in ops:
                ops.append(('move', i, q))
        for c, gls in sorted(agg.items(), key=lambda t: (-len(t[1]), t[0]))[:GREEDY_CANDS * widen]:
            gl = max(sorted(set(gls)), key=gls.count)
            gnode = g.cm[blk(gl)]
            add_op(c)
            add_op(gl)
            path = []
            for q, tele in info.path_to(c, gl):
                if tele:
                    break
                path.append(q)
            vis = [q for q in path[:16] if info.rs(c, q)]
            for q in vis[-1:] + vis[len(vis) // 2:len(vis) // 2 + 1] + path[1:2] + path[3:4]:
                add_op(q)
            r = g.cm[blk(c)]
            if r != 0xFF and gnode != 0xFF and r != gnode:
                h = g.hp[r][gnode]
                if h != 0xFF and not g.is_ent(h):
                    ph = g.nodes[h]
                    for dy in (-1, 0, 1):
                        for dx in (-1, 0, 1):
                            q = (ph[0] + dx, ph[1] + dy)
                            if info.rs(c, q):
                                move_op(h, q)
        best = None
        base = snapshot(g)
        for op in ops:
            if op[0] == 'add':
                restore(g, base)
                g.add(op[1], 'fix')
            else:
                nodes = list(base[0])
                nodes[op[1]] = op[2]
                restore(g, (nodes, base[1]))
            if not repair_links(g) or len(g.nodes) > limit:
                continue
            r_, f_ = sim_eval(g)
            key = (r_, len(g.nodes), op)
            if best is None or key < best[0]:
                best = (key, snapshot(g), f_)
        restore(g, base)
        if best is None or best[0][0] >= rate - 1e-12:
            if widen < 3:
                widen += 1
                g.policy()
                continue
            if swaps >= SWAPS:
                break
            # stuck: drop the node whose removal hurts least
            # (never entrances or flags) so the search can place it elsewhere
            best = None
            for i in range(len(base[0])):
                if base[1][i] in ('tele-in', 'flag'):
                    continue
                restore(g, (base[0][:i] + base[0][i + 1:], base[1][:i] + base[1][i + 1:]))
                if not repair_links(g) or len(g.nodes) >= limit:
                    continue
                r_, f_ = sim_eval(g)
                if best is None or (r_, i) < best[0]:
                    best = ((r_, i), snapshot(g), f_)
            restore(g, base)
            if best is None:
                break
            swaps += 1
            tabu.add(base[0][best[0][1]])
            restore(g, best[1])
            g.policy()
            rate, fails = best[0][0], best[2]
            widen = 1
            if log:
                log(f'      greedy remove -> {len(g.nodes)} nodes: build sim failures {100 * rate:.2f}%')
            continue
        widen = 1
        restore(g, best[1])
        g.policy()
        rate, fails = best[0][0], best[2]
        hist.append((len(g.nodes), rate))
        if (rate, len(g.nodes)) < top[:2]:
            top = (rate, len(g.nodes), snapshot(g))
        if log:
            op = best[0][2]
            log(f'      greedy {op[0]} -> {len(g.nodes)} nodes: build sim failures {100 * rate:.2f}%')
    restore(g, top[2])
    g.policy()
    hist.append((len(g.nodes), top[0]))
    return hist


def build_graph(info, R, soft, log=None, cover_max=44):
    m = info.m
    g = Graph(info)
    for e in info.entrances:
        g.add(e, 'tele-in')
    if 'exit' in soft:
        for e in info.entrances:
            g.place(m.exit_of[m.grid[e[1]][e[0]] - 0xA0], 'tele-out', dedupe=1.5, reach=1)
    if 'flag' in soft:
        for f in m.flags:
            g.place(f, 'flag')
    if 'oddball' in soft:
        for it in m.items:
            if it[2] == 15:
                g.place(it[:2], 'oddball')
    if 'hill' in soft:
        for h in m.hills:
            g.place(h, 'hill')
    if 'door' in soft:
        for d in doorways(info):
            g.place(d, 'door', dedupe=3.0, reach=1)
    if 'spawns' in soft:
        for s in spawn_clusters(m):
            g.place(s, 'spawns', dedupe=3.0)
    if len(g.nodes) > MAX_NODES:
        return None
    # coverage: greedy max-coverage (lazy) over core cells not seeing a node within R
    unc = set(info.core_std)
    for i in range(len(g.nodes)):
        if not g.is_ent(i):
            unc -= info.seen_by(g.nodes[i], R)
    heap = [(-(len(info.seen_by(q, R) & unc) + 0.3 * info.clr(q)), q)
            for q in info.core_list if m.plain(*q)]
    heapq.heapify(heap)
    while unc and heap and len(g.nodes) < cover_max:
        _, q = heapq.heappop(heap)
        if not g.free(q):
            continue
        cov = info.seen_by(q, R) & unc
        sc = len(cov) + 0.3 * info.clr(q)
        if heap and -sc > heap[0][0] + 1e-9:
            heapq.heappush(heap, (-sc, q))      # stale score: re-queue
            continue
        if not cov:
            break                               # leftovers only coverable from taken blocks
        g.add(q, 'cover')
        unc -= cov
    n_cov = len(g.nodes)
    if not repair_links(g):
        return None
    g.n_initial = len(g.nodes)
    if log:
        log(f'      R={R}: {n_cov} placed + coverage nodes, {len(g.nodes)} after link repair')
    hist = greedy(g, MAX_NODES, log=log)
    g.tfail = hist[-1][1]
    return g


def build_map(mid, log=None, resume=None):
    """Build one map (runs in a worker process): the first of CONFIGS whose
    links can be repaired within 64 nodes is searched. With `resume` (a
    previous result dict) the search continues from that node set instead
    and the better of the two is kept. Returns a plain dict (picklable, also
    cached as JSON)."""
    m = cn.load_maps()[mid]
    info = Info(m)
    best = None
    lines = []

    def say(t):
        lines.append(t)
        if log:
            log(t)
    if resume is not None:
        # continue on a fresh trial set (less overfitting to one set of pairs)
        global BUILD_SEED
        BUILD_SEED = resume.get('seed', BUILD_SEED) + 1
        ok, tot, _, _ = cn.run_sim(m, [tuple(c) for c in resume['nodes']], resume['cm'], resume['hp'],
                                   BUILD_PAIRS, BUILD_SEED)
        resume = dict(resume, rate=ok / tot if tot else 1.0, seed=BUILD_SEED)
        g = Graph(info)
        for c, k in zip(resume['nodes'], resume['kinds']):
            g.add(tuple(c), k)
        if repair_links(g):
            greedy(g, MAX_NODES, log=say)
            ok, tot, _, _ = cn.run_sim(m, g.nodes, g.cm, g.hp, BUILD_PAIRS, BUILD_SEED)
            rate = ok / tot if tot else 1.0
            say(f'   resumed from {len(resume["nodes"])} nodes / {100 * resume["rate"]:.2f}%: '
                f'{len(g.nodes)} nodes, build sim {100 * rate:.2f}%')
            has_ff = any(v == 0xFF for r in resume['hp'] for v in r)
            if has_ff or rate > resume['rate'] or (rate == resume['rate'] and len(g.nodes) < len(resume['nodes'])):
                resume = dict(resume, nodes=list(g.nodes), kinds=list(g.kinds), cm=list(g.cm),
                              hp=[list(r) for r in g.hp], rate=rate, fallback=list(g.fallback), tfail=1 - rate)
        resume['log'] = lines
        return resume
    for R, soft, cmax in CONFIGS:
        g = build_graph(info, R, soft, log=say, cover_max=cmax)
        if g is None:
            say(f'   R={R} soft={",".join(soft) or "-"} cover<={cmax}: links unrepairable within {MAX_NODES} nodes')
            continue
        ok, tot, _, _ = cn.run_sim(m, g.nodes, g.cm, g.hp, BUILD_PAIRS, BUILD_SEED)
        rate = ok / tot if tot else 1.0
        say(f'   R={R} soft={",".join(soft) or "-"} cover<={cmax}: {g.n_initial} initial -> {len(g.nodes)} nodes, '
            f'build sim {100 * rate:.2f}%')
        best = (None, dict(nodes=list(g.nodes), kinds=list(g.kinds), cm=list(g.cm), hp=[list(r) for r in g.hp],
                           rate=rate, cfg=(R, soft), fallback=list(g.fallback), tfail=1 - rate,
                           n_initial=g.n_initial))
        break
    if best is None:
        raise SystemExit(f'map {mid}: no configuration produced a usable graph')
    best[1]['log'] = lines
    return best[1]


class Result:
    """Rebuilt from build_map's dict in the main process (for output)."""

    def __init__(self, m, d):
        self.info = Info(m)
        self.m = m
        for k, v in d.items():
            setattr(self, k, v)
        self.g = Graph(self.info)
        for c, k in zip(self.nodes, self.kinds):
            self.g.add(c, k)
        self.g.cm, self.g.hp = self.cm, self.hp

    def is_ent(self, i):
        return self.g.is_ent(i)

    def links(self):
        return self.g.links()


# ------------------------------------------------------------ output

def region_bytes(n):
    return 7 + 2 * n + 1024 + n * n


def emit(results):
    L = ['; HaloCE-NES bot navigation -- GENERATED by tools/assets/build_nav.py. Do not edit.',
         '; Derived from src/gen/maps.s (retail-derived): private, never publish.',
         '; Format (docs/NAV.md): per map, in its own .segment "NAV" region:',
         ';   nav_hdr_NN:   .byte node_count',
         ';                 .word nav_nodes_NN  ; node_count x (x, y) cell bytes',
         ';                 .word nav_cells_NN  ; 32x32: node per 2x2 cell block, $FF = no open cell',
         ';                 .word nav_hop_NN    ; node_count^2: hop[from*node_count + to] = next node',
         '; Runtime: node = cells[(y>>1)*32 + (x>>1)]; if node == goal node steer at the goal cell,',
         '; else at nodes[hop[node][goal node]]. Teleporter-entrance nodes own no blocks. Assumes',
         '; a teleport disarms entrances until the bot stands on a plain cell (docs/NAV.md).',
         '']
    syms = []
    for mid in range(len(results)):
        syms += [f'nav_hdr_{mid:02d}', f'nav_nodes_{mid:02d}', f'nav_cells_{mid:02d}', f'nav_hop_{mid:02d}']
    L.append('.export nav_table')
    for i in range(0, len(syms), 4):
        L.append('.export ' + ', '.join(syms[i:i + 4]))
    L += ['', '.segment "RODATA"', '', '; header pointers in map-id order (each header + tables live in segment NAV)',
          'nav_table:']
    L += [f'    .word nav_hdr_{mid:02d}' for mid in range(len(results))]
    for mid, (m, g) in enumerate(results):
        n = len(g.nodes)
        L += ['', f'; ---- {mid} {m.name}: {n} nodes, {region_bytes(n)} bytes',
              '.segment "NAV"', '', f'nav_hdr_{mid:02d}:', f'    .byte {n}',
              f'    .word nav_nodes_{mid:02d}', f'    .word nav_cells_{mid:02d}', f'    .word nav_hop_{mid:02d}',
              f'nav_nodes_{mid:02d}:']
        for i in range(0, n, 8):
            L.append('    .byte ' + ',  '.join(f'{x}, {y}' for x, y in g.nodes[i:i + 8]))
        L.append(f'nav_cells_{mid:02d}:')
        for r in range(32):
            L.append('    .byte ' + ', '.join(f'${v:02X}' for v in g.cm[r * 32:(r + 1) * 32]))
        L.append(f'nav_hop_{mid:02d}:')
        for a in range(n):
            row = g.hp[a]
            for i in range(0, n, 32):
                L.append('    .byte ' + ', '.join(f'${v:02X}' for v in row[i:i + 32]) +
                         (f'  ; from {a}' if i == 0 else ''))
    OUT_ASM.write_text('\n'.join(L) + '\n', encoding='ascii', newline='\n')


def colour(i):
    r, gg, b = colorsys.hsv_to_rgb((i * 0.61803398875) % 1.0, 0.45, 0.95)
    return int(r * 255), int(gg * 255), int(b * 255)


def preview(m, g, path, S=8):
    W, H = m.W, m.H
    img = Image.new('RGB', (W * S, 64 * S + 14), (24, 24, 28))
    d = ImageDraw.Draw(img)
    for y in range(H):
        for x in range(W):
            v = m.grid[y][x]
            if cn.is_wall(v):
                col = (60, 60, 66)
            else:
                node = g.cm[(y >> 1) * 32 + (x >> 1)]
                col = colour(node) if node != 0xFF else (255, 0, 0)
                if (x, y) not in g.info.core:
                    col = tuple(c // 2 for c in col)
                if is_entrance(v):
                    col = (230, 40, 230)
                elif is_exit(v):
                    col = (40, 220, 230)
            d.rectangle([x * S, y * S, x * S + S - 1, y * S + S - 1], fill=col)
    for a, b in g.links():
        pa, pb = g.nodes[a], g.nodes[b]
        if g.is_ent(a):
            ex = m.exit_of[m.grid[pa[1]][pa[0]] - 0xA0]
            d.line([(pa[0] + .5) * S, (pa[1] + .5) * S, (ex[0] + .5) * S, (ex[1] + .5) * S],
                   fill=(200, 0, 200), width=1)
            pa = ex
        d.line([(pa[0] + .5) * S, (pa[1] + .5) * S, (pb[0] + .5) * S, (pb[1] + .5) * S],
               fill=(20, 20, 20), width=1)
    font = ImageFont.load_default()
    for i, (x, y) in enumerate(g.nodes):
        cx, cy = (x + .5) * S, (y + .5) * S
        fill = (255, 60, 255) if g.is_ent(i) else (255, 255, 255)
        d.ellipse([cx - 3, cy - 3, cx + 3, cy + 3], fill=fill, outline=(0, 0, 0))
        d.text((cx + 3, cy - 11), str(i), fill=(0, 0, 0), font=font)
    d.text((2, 64 * S + 1), f'{m.id:02d} {m.name}  nodes {len(g.nodes)}  build sim {100 * g.rate:.1f}%',
           fill=(230, 230, 230), font=font)
    img.save(path)
    return img


def contact_sheet(imgs, path, cols=5, scale=0.5):
    tw, th = int(imgs[0].width * scale), int(imgs[0].height * scale)
    rows = (len(imgs) + cols - 1) // cols
    sheet = Image.new('RGB', (cols * tw, rows * th), (10, 10, 12))
    for k, im in enumerate(imgs):
        sheet.paste(im.resize((tw, th), Image.LANCZOS), ((k % cols) * tw, (k // cols) * th))
    sheet.save(path)


DOC_HEAD = '''# HaloCE-NES bot navigation data

Generated by `tools/assets/build_nav.py` from `src/gen/maps.s`; verified by
`tools/assets/check_nav.py`. Outputs (`src/gen/nav.s`, `build/previews/nav/`)
are derived from the retail-derived maps and are private, like `maps.s`.

Rebuild (each step is deterministic; the shipped data is build + 2 resume
rounds, about 2.5 hours on 19 worker processes):
`python -I tools/assets/build_nav.py` (fresh search, ~40 min), then
`python -I tools/assets/build_nav.py --resume` twice (continue each map's
search from `build/work/nav_cache/` on a fresh set of trial pairs, keeping
the better result). `--reuse` only rewrites nav.s / docs / previews from the
cache. Verify with `python -I tools/assets/check_nav.py` (add `--literal` to
see success rates under literal teleporter semantics; report only).

Teleporter entrances that no node can link into are dropped from the data
(bots never route through them): Death Island (46, 30). Entrances that are
not usable at all (no armed entry from the core, or exit outside the core)
are not nodes: 1 on Boarding Action, 8 on Chiron TL-34, 4 on Infinity.

## Data format (`src/gen/nav.s`)

Per map, one `.segment "NAV"` region (header + tables, always < 8 KB, so the
packer can bank each map's region whole):

```
nav_hdr_NN:
  .byte node_count            ; 1..64
  .word nav_nodes_NN          ; node_count x (x, y) cell bytes
  .word nav_cells_NN          ; 32x32 bytes: node index per 2x2 cell block, $FF = block has no open cell
  .word nav_hop_NN            ; node_count x node_count bytes, row = from, column = to
```

`nav_table` (segment RODATA) holds the 19 `nav_hdr_NN` pointers in map-id
order. Region size = 7 + 2n + 1024 + n^2 bytes. All labels are exported.

## Runtime contract

A bot at cell (x, y): `node = cells[(y>>1)*32 + (x>>1)]`, `goal_node` the same
for the goal cell. If `node == goal_node` steer straight at the goal cell,
else steer at `nodes[hop[node][goal_node]]`. Steering is a straight line to
the target cell centre with axis-separated wall sliding, re-evaluated every
step.

- `hop[a][a] = a`; there are no `$FF` entries (every node reaches every node).
- At most one non-entrance node per 2x2 block; a node's own block normally maps
  to it (it is the walking-nearest node).
- **Teleporter entrances.** Every usable entrance cell (`$A0+c`) is a node so a
  route can lead the bot onto it. Entrance nodes own no cellmap blocks (a bot
  never rests on an entrance) and are never a goal node; their hop row
  continues from the exit cell.
- **Teleporter re-arming (the engine must match).** Many exits (`$C0+c`) sit
  next to the reverse channel's pad, and on Chiron TL-34 every exit is a
  pocket whose only way out crosses the pad. With literal "entering `$A0+c`
  always teleports" most of Chiron is unreachable (4 of 247 cells reachable
  from spawn 0) and several other maps lose pockets. The data and the
  simulation therefore assume: a teleport **disarms** the bot; while disarmed,
  entrance cells are plain floor; the bot re-arms on the first cell that is
  neither entrance nor exit. Straight lines used by the data never cross an
  entrance cell while armed except the intended one, and a route onto an
  entrance always arrives armed.
- "Core" cells = cells reachable from spawn 0 from which spawn 0 is reachable
  again under these rules. Non-core cells (dead-end exit pockets, cells cut off
  behind a pad) are not navigation targets; their blocks still map to a node.

## Method

1. Decode `maps.s` with the `check_maps.py` parser; build the (cell, armed)
   state graph; core = the spawn-0 strongly connected set.
2. Initial nodes: every usable teleporter entrance (exactly on the cell);
   then "soft" nodes per configuration (teleporter exits, CTF flags, oddball
   spawns = item 15, hill centres), each snapped to the highest-clearance core
   cell within 1-2 cells in mutual line of sight and skipped if a node within
   2.5 cells already sees the spot; then coverage: greedy max-coverage until
   every core cell has a node within R cells in walkable line of sight (score
   = cells newly covered + clearance bonus). At most one non-entrance node per
   2x2 block, always.
3. Straight-line test ("link"): supercover line of sight between cell centres
   (at an exact corner crossing both side cells must be open), specials open,
   an entrance cell blocks unless the bot is disarmed or it is the target;
   a line that passes within one cell of another entrance, or a link without
   line of sight up to {steer:.0f} cells, is accepted only if the steering model
   gets there from the cell centre and from 4 points 0.2 cell off-centre
   (`check_nav.reachable_straight`). Links are at most {edge:.0f} cells.
4. Link repair: while some node cannot reach some goal node over links, add
   a node on the walking path from the reachable node closest to the goal, at
   the farthest path cell it can steer to.
5. Policy. Cellmap: each block maps to the node, steerable from all its
   standable cells, that is nearest by walking (else the nearest by walking;
   "fallback" below). Hop table: all-pairs shortest paths (Floyd-Warshall,
   `hop[a][b]` = first node after a) over the links, weighted by walking
   distance between the nodes; a link costs extra ({pen:.0f}x + {padd:.0f}) when the target
   region is not adjacent to a's region or not steerable from every cell of
   a's region, so routes run region -> adjacent region and a bot heading for
   the next node passes straight into that node's region. Every hop link is
   steerable from the node's cell (from the exit cell for an entrance node),
   so consecutive nodes on any route are mutually reachable in a straight
   line, and every hop chain arrives (shortest paths).
6. Simulation-driven local search: the runtime is simulated on {pairs} fixed
   random (start, goal) pairs (seed {seed}); around the cells where failing
   bots end up, candidate operations are evaluated (add a node at the cell, at
   the goal, or on the walk toward the goal; move the node the bot was
   steering at to a neighbouring cell it can reach) and the best one is
   applied. When nothing improves and 64 nodes are in use, the node whose
   removal hurts least is dropped (never entrances or flags; its cell is then
   taboo) and the search continues, up to {swaps} times; the best node set seen
   is kept.
7. Configurations (coverage radius R, soft kinds, coverage-node cap) are tried
   in order until the links can be repaired within 64 nodes: (8, teleporter
   exits + flags, 44), (10, flags, 28), (12, none, 16).
8. Simulation (`check_nav.simulate` / `vec_simulate`, identical results):
   bot radius {rad}, {spd} cell per step toward the target cell centre, x then y,
   an axis move is rejected if the box would touch a wall; node looked up
   every step; teleport on entering an armed entrance. Arrival = bot centre in
   the goal cell within 3 x (walking distance / speed) + 120 steps. Starts and
   goals are standable core cells.
9. Check (`check_nav.py`): independent decode of `nav.s` (and `maps.s`),
   invariants (sizes, ranges, `$FF` placement, one node per block, every hop
   link passes the link test, hop chains arrive), and 3000 fresh pairs per
   map (seed 7), >= 99% required.
'''


def status(results, final):
    below = [(m, 100 * ok / n) for (m, _), (ok, n, _) in zip(results, final) if ok < SIM_MIN * n]
    if not below:
        return '\nAll maps reach the 99% simulation target.\n'
    lst = ', '.join(f'{m.id} {m.name} ({r:.1f}%)' for m, r in below)
    return f'''
## Status: target not met on every map

{len(results) - len(below)} of {len(results)} maps reach the 99% target; below it: {lst}.
`check_nav.py` therefore exits with FAIL on these maps (the invariants pass).

What the failures are (classified on the weakest maps): mostly bots that
stop dead because the straight line to their target is blocked along the
axis they need (axis-separated sliding gives no sideways component), then
bots steering straight at a goal inside a non-convex goal region, then bots
oscillating on a block boundary between two regions whose targets pull in
opposite directions. With one node per 2x2 block, at most 64 nodes and one
hop row per node, maps with many one-cell pillars (trees/rocks: Hang 'Em High,
Death Island, Timberland, Ice Fields) or long twisting one-cell corridors
(Infinity) need more distinct targets than 64 nodes provide; the search runs
out of nodes. On Chiron TL-34 several 2x2 blocks hold two cells that only
touch diagonally (checkerboard pillars in the hill rooms), so no single node
per block serves both, and many routes start in an exit pocket next to the
reverse pad, where a disarmed bot has to step out and back in before the pad
fires.

Untested suggestions for the runtime (the data format would not change): a
stateful unstick (when a bot makes no progress for a few frames, follow the
walking-path direction, e.g. a BFS flow field like the "bot flow fields" WRAM
area in CONTRACTS.md, until it changes cell), or a larger node budget.
A stateless "slide perpendicular when a step does not move" rule was tried in
simulation and did not help (bots slide off and are pulled straight back).
'''


def write_doc(results, final, literal):
    tot = sum(region_bytes(len(g.nodes)) for _, g in results)
    rows = []
    for (m, g), (ok, n, sk), (lok, ln, _) in zip(results, final, literal):
        nn = len(g.nodes)
        kinds = {}
        for k in g.kinds:
            kinds[k] = kinds.get(k, 0) + 1
        ne = [i for i in range(nn) if not g.is_ent(i)]
        clear = sum(1 for i in ne if g.info.clear[g.nodes[i][1]][g.nodes[i][0]] >= 2)
        rows.append(f'| {m.id} | {m.name} | {len(g.info.core_std)} | {nn} | '
                    + ', '.join(f'{k} {v}' for k, v in sorted(kinds.items())) +
                    f' | {clear}/{len(ne)} | {len(g.links())} | {g.cfg[0]} | {region_bytes(nn)} | '
                    f'{100 * ok / n:.2f}% ({ok}/{n}) | {100 * lok / ln:.1f}% | {len(g.fallback)} | {100 * g.tfail:.2f}% |')
    txt = DOC_HEAD.format(steer=STEER_MAX, edge=EDGE_MAX, pairs=BUILD_PAIRS, seed=BUILD_SEED, pen=ADJ_PEN,
                          padd=ADJ_PEN_ADD, swaps=SWAPS, rad=cn.BOT_RADIUS, spd=cn.BOT_SPEED)
    txt += f'''
## Results

Total NAV data: **{tot} bytes** (+ {2 * len(results)} bytes `nav_table`).

core = standable core cells; clear = non-entrance nodes with all 8 neighbours
open; links = distinct node -> next-node pairs used by the hop table; R =
coverage radius used; sim = success of the runtime simulation (3000 pairs,
seed 7, same as check_nav.py); literal = success if entrances always fire
(600 pairs, report only); fallback = blocks whose node is not reachable in a
straight line from all their cells; build fail = simulated failure rate on
the search's own (last) build pair set.

| id | name | core | nodes | kinds | clear | links | R | bytes | sim | literal | fallback | build fail |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
''' + '\n'.join(rows) + '\n' + status(results, final)
    DOC.write_text(txt, encoding='utf-8', newline='\n')


def _work(mid, resume=None):
    return mid, build_map(mid, resume=resume)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--maps', default='', help='comma-separated map ids (partial build: previews only)')
    ap.add_argument('--jobs', type=int, default=min(19, os.cpu_count() or 1))
    ap.add_argument('--no-previews', action='store_true')
    ap.add_argument('--resume', action='store_true',
                    help='continue the search from the cached per-map results (keeps the better)')
    ap.add_argument('--reuse', action='store_true',
                    help='load per-map results from build/work/nav_cache instead of rebuilding (outputs only)')
    args = ap.parse_args()
    maps = cn.load_maps()
    ids = [int(t) for t in args.maps.split(',') if t] or [m.id for m in maps]
    t0 = time.time()
    out = {}
    CACHE.mkdir(parents=True, exist_ok=True)
    prev = {}
    if args.resume:
        for mid in ids:
            f = CACHE / f'{mid:02d}.json'
            if f.exists():
                prev[mid] = json.loads(f.read_text())
    if args.reuse:
        for mid in ids:
            out[mid] = json.loads((CACHE / f'{mid:02d}.json').read_text())
            out[mid]['cfg'] = tuple(out[mid]['cfg'][:1]) + (tuple(out[mid]['cfg'][1]),)
            out[mid]['nodes'] = [tuple(c) for c in out[mid]['nodes']]
        ids = []
    if args.jobs > 1 and len(ids) > 1:
        with ProcessPoolExecutor(max_workers=args.jobs) as ex:
            futs = [ex.submit(_work, mid, prev.get(mid)) for mid in ids]
            for f in as_completed(futs):
                mid, d = f.result()
                out[mid] = d
                (CACHE / f'{mid:02d}.json').write_text(json.dumps(d))
                print(f'{mid:2d} {maps[mid].name}\n' + '\n'.join(d['log']) +
                      f'\n   -> {len(d["nodes"])} nodes, build sim {100 * d["rate"]:.2f}%  '
                      f'[{time.time() - t0:.0f} s]', flush=True)
    else:
        for mid in ids:
            print(f'{mid:2d} {maps[mid].name}', flush=True)
            d = build_map(mid, log=lambda t: print(t, flush=True), resume=prev.get(mid))
            out[mid] = d
            (CACHE / f'{mid:02d}.json').write_text(json.dumps(d))
            print(f'   -> {len(d["nodes"])} nodes, build sim {100 * d["rate"]:.2f}%', flush=True)
    results = [(maps[mid], Result(maps[mid], out[mid])) for mid in sorted(out)]
    if not args.no_previews:
        PREV.mkdir(parents=True, exist_ok=True)
        imgs = [preview(m, r, PREV / f'{m.id:02d}.png') for m, r in results]
    if len(results) != len(maps):
        print('partial build: nav.s / docs not written')
        return
    emit(results)
    final, literal = [], []
    for m, r in results:
        ok, n, _, sk = cn.run_sim(m, r.nodes, r.cm, r.hp, 3000, 7)
        final.append((ok, n, sk))
        cn.set_literal(True)
        lok, ln, _, lsk = cn.run_sim(m, r.nodes, r.cm, r.hp, 600, 7)
        cn.set_literal(False)
        literal.append((lok, max(ln, 1), lsk))
    write_doc(results, final, literal)
    if not args.no_previews:
        contact_sheet(imgs, PREV / 'contact-sheet.png')
    print(f'wrote {OUT_ASM.relative_to(ROOT)}, {DOC.relative_to(ROOT)}' +
          ('' if args.no_previews else f', {PREV.relative_to(ROOT)}/') + f'  [{time.time() - t0:.0f} s]')


if __name__ == '__main__':
    main()
