"""Verify src/gen/nav.s (bot waypoint graphs) against src/gen/maps.s.

Decodes both assembly files back into bytes with the parser of
check_maps.py (no reliance on build_nav.py), then for every map checks:
  * nav_table order, header layout, each map's NAV region <= 8 KB;
  * node count 1..64, nodes on open reachable cells (teleporter-entrance
    nodes exactly on entrance cells), at most one non-entrance node per 2x2
    block;
  * cellmap: $FF exactly for blocks without open cells (incl. rows past the
    grid height), values < node_count, never a teleporter-entrance node;
    blocks whose node is not in line of sight of all their standable cells
    are counted (reported, not an error);
  * hop table: hop[a][a] = a, no $FF anywhere, every hop step passes the
    link test (reachable_straight from the node's cell, or from the exit cell
    for an entrance node), and following hops from any node reaches any other
    node within node_count steps;
then simulates the runtime policy (see docs/NAV.md; vec_simulate, identical
to simulate) for random (start, goal) pairs of core cells and requires
>= 99% arrivals per map.

If ca65/ld65 are present (tools-local/cc65-src/bin) nav.s is also assembled
and linked the way the engine banks it: each map's NAV region in its own
8 KB window at $A000 (a region over 8 KB fails to link).

Usage: python -I tools/assets/check_nav.py [--pairs N] [--seed S] [--literal]
       (exit code 1 on failure)
"""

import argparse
import json
import math
import random
import re
import subprocess
import sys
from collections import deque
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import site  # noqa: E402
if site.getusersitepackages() not in sys.path:  # numpy lives in the user site (python -I hides it)
    sys.path.append(site.getusersitepackages())
import numpy as np  # noqa: E402
import check_maps  # noqa: E402  (parse() is reused; main() is not run)

ROOT = HERE.parents[1]
MAPS_ASM = ROOT / 'src/gen/maps.s'
NAV_ASM = ROOT / 'src/gen/nav.s'
BIN = ROOT / 'tools-local/cc65-src/bin'
WORK = ROOT / 'build/work/check_nav'

MAX_NODES = 64
REGION_MAX = 8192
BOT_RADIUS = 0.3
BOT_SPEED = 0.25
SUCCESS_MIN = 0.99


# ---------------------------------------------------------------- map loading

def is_wall(v):
    return 1 <= v <= 15


def is_entrance(v):
    return 0xA0 <= v <= 0xBF


def is_exit(v):
    return 0xC0 <= v <= 0xDF


def is_plain(v):
    """Open cell that is not a teleporter cell (re-arms a teleported bot)."""
    return not is_wall(v) and not is_entrance(v) and not is_exit(v)


# Teleporter semantics. LITERAL: entering an entrance cell always teleports.
# Default (re-arming): entering an entrance cell teleports only while the bot
# is armed; a teleport disarms it and it re-arms on the first plain cell
# (neither entrance nor exit). Needed because many exits sit next to (or in a
# pocket behind) the reverse pad. Switch with set_literal().
LITERAL = False


def set_literal(flag):
    global LITERAL
    LITERAL = flag


class Map:
    """Decoded map: grid[y][x] cell values, W x H, placements, teleporters."""

    def __init__(self, mid, name, W, H, grid, spawns, items, flags, hills):
        self.id, self.name, self.W, self.H = mid, name, W, H
        self.grid = grid
        self.spawns, self.items, self.flags, self.hills = spawns, items, flags, hills
        # walking onto $A0+c moves to the first $C0+c cell in row-major order
        self.exit_of = {}
        for y in range(H):
            for x in range(W):
                v = grid[y][x]
                if is_exit(v):
                    self.exit_of.setdefault(v - 0xC0, (x, y))
        self.entrances = [(x, y) for y in range(H) for x in range(W)
                          if is_entrance(grid[y][x]) and (grid[y][x] - 0xA0) in self.exit_of]
        self.reach = set(self.walk_dist(tuple(self.spawns[0][:2])))

    def open(self, x, y):
        return 0 <= x < self.W and 0 <= y < self.H and not is_wall(self.grid[y][x])

    def standable(self, x, y):
        """Open and not a teleporter entrance (a bot never rests on one)."""
        return self.open(x, y) and not is_entrance(self.grid[y][x])

    def plain(self, x, y):
        return self.open(x, y) and is_plain(self.grid[y][x])

    def enter(self, cell, armed):
        """Bot centre enters cell (open) while armed -> (cell', armed')."""
        v = self.grid[cell[1]][cell[0]]
        if is_entrance(v):
            if armed or LITERAL:
                ex = self.exit_of.get(v - 0xA0)
                if ex:
                    return ex, False
            return cell, armed
        if is_exit(v):
            return cell, armed
        return cell, True

    def walk_dist(self, src):
        """BFS walking distance (4-neighbour moves, teleports free) from cell
        src (bot armed iff src is plain) -> {cell: steps}."""
        s0 = (src, self.plain(*src))
        seen = {s0}
        dist = {src: 0}
        dq = deque([(s0, 0)])
        while dq:
            ((x, y), armed), d = dq.popleft()
            for n in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
                if not self.open(*n):
                    continue
                st = self.enter(n, armed)
                if st in seen:
                    continue
                seen.add(st)
                if n not in dist:
                    dist[n] = d + 1
                if st[0] not in dist:
                    dist[st[0]] = d + 1
                dq.append((st, d + 1))
        return dist


def load_maps(path=MAPS_ASM):
    text = path.read_text(encoding='ascii')
    segs, labels, fix = check_maps.parse(text)
    sym_at = {(s, o): sym for s, o, sym in fix}
    count = int(re.search(r'^map_count = (\d+)', text, re.M).group(1))
    tseg, toff = labels['map_table']
    nseg, noff = labels['map_names']
    maps = []
    for mid in range(count):
        ns, no = labels[sym_at[(nseg, noff + 2 * mid)]]
        name = bytes(segs[ns][no:segs[ns].index(0, no)]).decode()
        seg, p = labels[sym_at[(tseg, toff + 2 * mid)]]
        mem = segs[seg]
        shift, H = mem[p + 1], mem[p + 2]
        gseg, g = labels[sym_at[(seg, p + 3)]]
        p += 5 + 16
        p += 1 + mem[p]
        nsp = mem[p]; p += 1
        spawns = [tuple(mem[p + 4 * i:p + 4 * i + 4]) for i in range(nsp)]; p += 4 * nsp
        nit = mem[p]; p += 1
        items = [tuple(mem[p + 4 * i:p + 4 * i + 4]) for i in range(nit)]; p += 4 * nit
        frx, fry, fbx, fby, nh = mem[p:p + 5]; p += 5
        hills = [(mem[p + 2 * i], mem[p + 2 * i + 1]) for i in range(nh)]
        W = 1 << shift
        gm = segs[gseg]
        cells = []
        while gm[g]:
            cells += [gm[g + 1]] * gm[g]
            g += 2
        assert len(cells) == W * H, f'map {mid}: bad RLE'
        grid = [cells[r * W:(r + 1) * W] for r in range(H)]
        maps.append(Map(mid, name, W, H, grid, spawns, items, [(frx, fry), (fbx, fby)], hills))
    return maps


# ------------------------------------------------------------- line of sight

def line_cells(x0, y0, x1, y1):
    """Supercover line between the centres of cells (x0,y0) and (x1,y1): every
    cell the segment touches; at an exact corner crossing both side cells."""
    dx, dy = x1 - x0, y1 - y0
    nx, ny = abs(dx), abs(dy)
    sx = 1 if dx > 0 else -1
    sy = 1 if dy > 0 else -1
    x, y = x0, y0
    out = [(x, y)]
    ix = iy = 0
    while ix < nx or iy < ny:
        d = (1 + 2 * ix) * ny - (1 + 2 * iy) * nx
        if d == 0:
            out.append((x + sx, y))
            out.append((x, y + sy))
            x += sx
            y += sy
            ix += 1
            iy += 1
        elif d < 0:
            x += sx
            ix += 1
        else:
            y += sy
            iy += 1
        out.append((x, y))
    return out


def los(m, a, b, armed=None):
    """Walkable line of sight from cell a to cell b: every supercover cell is
    open, crossing it would not fire a teleporter, and if b is an entrance the
    bot is armed on arrival (so it fires). armed defaults to "a is plain"."""
    if armed is None:
        armed = m.plain(*a)
    for c in line_cells(a[0], a[1], b[0], b[1])[1:]:
        x, y = c
        if not m.open(x, y):
            return False
        v = m.grid[y][x]
        if is_entrance(v):
            fires = armed or LITERAL
            if fires != (c == b):
                return False
        elif not is_exit(v):
            armed = True
    return True


# ---------------------------------------------------------------- simulation

def _box_free(m, px, py):
    r = BOT_RADIUS
    x0, x1 = math.floor(px - r), math.floor(px + r - 1e-9)
    y0, y1 = math.floor(py - r), math.floor(py + r - 1e-9)
    for y in range(y0, y1 + 1):
        for x in range(x0, x1 + 1):
            if not m.open(x, y):
                return False
    return True


STEER_OFFSETS = ((0.0, 0.0), (-0.2, 0.0), (0.2, 0.0), (0.0, -0.2), (0.0, 0.2))


def steer(m, a, b, armed=None):
    """Runtime steering straight from cell a at cell b (the movement model of
    simulate()), from the cell centre and from points 0.2 cell off-centre
    (a bot rarely sits exactly at a centre): True if every start reaches b
    without being teleported on the way and, when b is an entrance, arrives
    armed."""
    if armed is None:
        armed = m.plain(*a)
    for ox, oy in STEER_OFFSETS:
        px, py = a[0] + 0.5 + ox, a[1] + 0.5 + oy
        if not _box_free(m, px, py):
            continue
        if not _steer1(m, a, b, armed, px, py):
            return False
    return True


def _steer1(m, a, b, armed, px, py):
    cx, cy = a
    tx, ty = b[0] + 0.5, b[1] + 0.5
    for _ in range(int(math.hypot(tx - px, ty - py) * 1.6 / BOT_SPEED) + 8):
        dx, dy = tx - px, ty - py
        d = math.sqrt(dx * dx + dy * dy)
        if d < 1e-6:
            return False
        s = min(BOT_SPEED, d) / d
        nx = px + dx * s
        if _box_free(m, nx, py):
            px = nx
        ny = py + dy * s
        if _box_free(m, px, ny):
            py = ny
        c = (int(px), int(py))
        if c != (cx, cy):
            cx, cy = c
            v = m.grid[cy][cx]
            if is_entrance(v):
                if c == b:
                    return armed or LITERAL
                if armed or LITERAL:
                    return False
            elif not is_exit(v):
                armed = True
            if c == b:
                return True
    return False


def near_entrance(m, a, b):
    """True if a teleporter entrance other than b lies on or next to (8
    neighbours) the supercover line from a to b."""
    for x, y in line_cells(a[0], a[1], b[0], b[1]):
        for dy in (-1, 0, 1):
            for dx in (-1, 0, 1):
                q = (x + dx, y + dy)
                if q != b and m.open(*q) and is_entrance(m.grid[q[1]][q[0]]):
                    return True
    return False


def reachable_straight(m, a, b, armed=None, steer_max=8.0):
    """Link test: a walkable supercover line of sight that keeps clear of
    other teleporter entrances, else the steering model (from the centre and
    off-centre starts) gets there: lines near an entrance at any length,
    wall-sliding links up to steer_max cells."""
    if los(m, a, b, armed):
        return not near_entrance(m, a, b) or steer(m, a, b, armed)
    return math.hypot(a[0] - b[0], a[1] - b[1]) <= steer_max and steer(m, a, b, armed)


def simulate(m, nodes, cellmap, hop, start, goal, budget, trace=False):
    """Runtime policy: node = cellmap[(y>>1)*32 + (x>>1)], goal node likewise;
    node == goal node -> steer at the goal cell, else at nodes[hop[node][goal]].
    Move BOT_SPEED per step straight at the target cell centre, x then y, each
    axis move rejected if the bot box (radius BOT_RADIUS) would touch a wall;
    stepping onto a teleporter entrance moves the bot to the exit cell centre.
    Returns (arrived, steps, last_cell, path)."""
    px, py = start[0] + 0.5, start[1] + 0.5
    armed = m.plain(*start)
    gx, gy = goal
    gnode = cellmap[(gy >> 1) * 32 + (gx >> 1)]
    path = []
    for step in range(budget):
        cx, cy = int(px), int(py)
        if (cx, cy) == (gx, gy):
            return True, step, (cx, cy), path
        node = cellmap[(cy >> 1) * 32 + (cx >> 1)]
        if node == 0xFF or gnode == 0xFF:
            return False, step, (cx, cy), path
        if node == gnode:
            tx, ty = gx, gy
        else:
            h = hop[node][gnode]
            if h == 0xFF:
                return False, step, (cx, cy), path
            tx, ty = nodes[h]
        if trace:
            path.append((px, py, node, tx, ty))
        dx, dy = tx + 0.5 - px, ty + 0.5 - py
        d = math.sqrt(dx * dx + dy * dy)
        if d < 1e-6:
            return False, step, (cx, cy), path
        s = min(BOT_SPEED, d) / d
        nx = px + dx * s
        if _box_free(m, nx, py):
            px = nx
        ny = py + dy * s
        if _box_free(m, px, ny):
            py = ny
        c = (int(px), int(py))
        if c != (cx, cy):
            c2, armed = m.enter(c, armed)
            if c2 != c:
                px, py = c2[0] + 0.5, c2[1] + 0.5
    return False, budget, (int(px), int(py)), path


def scc_states(m):
    """(cell, armed) states reachable from spawn 0 that can also get back to
    spawn 0 (cached on the map)."""
    if getattr(m, '_scc', None) is not None:
        return m._scc
    src = tuple(m.spawns[0][:2])
    s0 = (src, m.plain(*src))
    fwd = {s0}
    rev_adj = {}
    dq = deque([s0])
    while dq:
        st = dq.popleft()
        (x, y), armed = st
        for n in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
            if not m.open(*n):
                continue
            ns = m.enter(n, armed)
            rev_adj.setdefault(ns, []).append(st)
            if ns not in fwd:
                fwd.add(ns)
                dq.append(ns)
    back = {st for st in fwd if st[0] == src}
    dq = deque(back)
    while dq:
        st = dq.popleft()
        for p in rev_adj.get(st, ()):
            if p not in back:
                back.add(p)
                dq.append(p)
    m._scc = fwd & back
    return m._scc


def core_cells(m):
    """Cells with some state in the spawn-0 strongly connected set."""
    return sorted({c for c, _ in scc_states(m)})


def sim_cells(m):
    """Cells a bot can start from / be sent to: standable, and the bot standing
    there (armed iff plain) can reach spawn 0 and be reached from it."""
    scc = scc_states(m)
    return sorted({c for c, _ in scc if m.standable(*c) and (c, m.plain(*c)) in scc})


def trial_set(m, pairs, seed, per_start=20):
    """Random (start, goal) pairs (starts and goals: sim_cells), deterministic
    per (map, seed): per_start goals per random start; pairs whose goal the
    start cannot reach are skipped. -> (starts, goals, budgets, skipped);
    budget = 3 x walking distance / speed + 120 steps. Cached on the map."""
    key = (pairs, seed, per_start, LITERAL)
    cache = m.__dict__.setdefault('_trials', {})
    if key in cache:
        return cache[key]
    rng = random.Random(seed * 1000 + m.id)
    cells = sim_cells(m)
    S, Gl, B = [], [], []
    skipped = 0
    for _ in range((pairs + per_start - 1) // per_start):
        s = cells[rng.randrange(len(cells))]
        dist = m.walk_dist(s)
        for _ in range(per_start):
            g = cells[rng.randrange(len(cells))]
            wd = dist.get(g)
            if wd is None:
                skipped += 1
                continue
            S.append(s)
            Gl.append(g)
            B.append(int(3 * wd / BOT_SPEED) + 120)
    cache[key] = (S, Gl, B, skipped)
    return cache[key]


def _grids(m):
    g = m.__dict__.get('_grids')
    if g is None:
        H, W = m.H, m.W
        op = np.zeros((H, W), dtype=bool)
        ent = np.zeros((H, W), dtype=bool)
        exc = np.zeros((H, W), dtype=bool)
        exx = np.full((H, W), -1, dtype=np.int64)
        exy = np.full((H, W), -1, dtype=np.int64)
        for y in range(H):
            for x in range(W):
                v = m.grid[y][x]
                op[y, x] = not is_wall(v)
                if is_entrance(v):
                    ent[y, x] = True
                    e = m.exit_of.get(v - 0xA0)
                    if e:
                        exx[y, x], exy[y, x] = e
                elif is_exit(v):
                    exc[y, x] = True
        g = m._grids = (op, ent, exc, exx, exy)
    return g


def vec_simulate(m, nodes, cellmap, hop, S, Gl, B):
    """simulate() for many (start, goal, budget) trials at once with numpy
    (same arithmetic). -> (arrived bool array, last cell x, last cell y)"""
    op, ent, exc, exx, exy = _grids(m)
    H, W = op.shape
    N = len(S)
    px = np.array([s[0] for s in S], dtype=np.float64) + 0.5
    py = np.array([s[1] for s in S], dtype=np.float64) + 0.5
    gx = np.array([g[0] for g in Gl], dtype=np.int64)
    gy = np.array([g[1] for g in Gl], dtype=np.int64)
    bud = np.array(B, dtype=np.int64)
    armed = np.array([m.plain(*s) for s in S], dtype=bool)
    cm = np.array(cellmap, dtype=np.int64)
    n = len(nodes)
    hp = np.array(hop, dtype=np.int64).reshape(n, n)
    nx_ = np.array([q[0] for q in nodes] + [0], dtype=np.int64)
    ny_ = np.array([q[1] for q in nodes] + [0], dtype=np.int64)
    gnode = cm[(gy >> 1) * 32 + (gx >> 1)]
    ok = np.zeros(N, dtype=bool)
    lx = np.zeros(N, dtype=np.int64)
    ly = np.zeros(N, dtype=np.int64)
    r = BOT_RADIUS

    def openat(x, y):
        v = (x >= 0) & (x < W) & (y >= 0) & (y < H)
        return v & op[np.clip(y, 0, H - 1), np.clip(x, 0, W - 1)]

    def free(qx, qy):
        x0 = np.floor(qx - r).astype(np.int64)
        x1 = np.floor(qx + r - 1e-9).astype(np.int64)
        y0 = np.floor(qy - r).astype(np.int64)
        y1 = np.floor(qy + r - 1e-9).astype(np.int64)
        return openat(x0, y0) & openat(x1, y0) & openat(x0, y1) & openat(x1, y1)
    idx = np.arange(N)
    step = 0
    nm = max(n - 1, 0)
    while len(idx):
        x, y = px[idx], py[idx]
        cx = x.astype(np.int64)
        cy = y.astype(np.int64)
        out = step >= bud[idx]                       # budget used up after the last move
        arr = ~out & (cx == gx[idx]) & (cy == gy[idx])
        live = ~out & ~arr
        node = cm[(cy >> 1) * 32 + (cx >> 1)]
        gn = gnode[idx]
        bad = live & ((node == 0xFF) | (gn == 0xFF))
        same = node == gn
        h = hp[np.clip(node, 0, nm), np.clip(gn, 0, nm)]
        bad |= live & ~bad & ~same & (h == 0xFF)
        hh = np.where(h == 0xFF, n, h)
        tx = np.where(same, gx[idx], nx_[hh]) + 0.5
        ty = np.where(same, gy[idx], ny_[hh]) + 0.5
        dx, dy = tx - x, ty - y
        d = np.sqrt(dx * dx + dy * dy)
        bad |= live & (d < 1e-6)
        fin = out | arr | bad
        if fin.any():
            fi = idx[fin]
            ok[fi] = arr[fin]
            lx[fi], ly[fi] = cx[fin], cy[fin]
            keep = ~fin
            idx, x, y, cx, cy, dx, dy, d = idx[keep], x[keep], y[keep], cx[keep], cy[keep], dx[keep], dy[keep], d[keep]
            if not len(idx):
                break
        s_ = np.minimum(BOT_SPEED, d) / d
        nxv = x + dx * s_
        x = np.where(free(nxv, y), nxv, x)
        nyv = y + dy * s_
        y = np.where(free(x, nyv), nyv, y)
        qx = x.astype(np.int64)
        qy = y.astype(np.int64)
        ch = (qx != cx) | (qy != cy)
        if ch.any():
            a_ = armed[idx]
            e = ch & ent[qy, qx]
            tel = e & (a_ | LITERAL) & (exx[qy, qx] >= 0)
            x = np.where(tel, exx[qy, qx] + 0.5, x)
            y = np.where(tel, exy[qy, qx] + 0.5, y)
            a_ = np.where(tel, False, a_)
            a_ = np.where(ch & ~ent[qy, qx] & ~exc[qy, qx], True, a_)
            armed[idx] = a_
        px[idx], py[idx] = x, y
        step += 1
    return ok, lx, ly


def run_sim(m, nodes, cellmap, hop, pairs, seed, per_start=20):
    """Simulate trial_set(m, pairs, seed) with the runtime policy
    (vec_simulate). -> (successes, trials, failures [(start, goal,
    stuck_cell)], skipped)"""
    S, Gl, B, skipped = trial_set(m, pairs, seed, per_start)
    if not S:
        return 0, 0, [], skipped
    ok, lx, ly = vec_simulate(m, nodes, cellmap, hop, S, Gl, B)
    fails = [(S[i], Gl[i], (int(lx[i]), int(ly[i]))) for i in range(len(S)) if not ok[i]]
    return int(ok.sum()), len(S), fails, skipped


# ------------------------------------------------------------- nav.s decoding

def load_nav(path=NAV_ASM):
    """-> (list of (nodes, cellmap, hop, region_bytes)), segs, errors"""
    text = path.read_text(encoding='ascii')
    check_maps.errors.clear()
    segs, labels, fix = check_maps.parse(text)
    errs = list(check_maps.errors)
    sym_at = {(s, o): sym for s, o, sym in fix}
    tseg, toff = labels['nav_table']
    count = 0
    while (tseg, toff + 2 * count) in sym_at:
        count += 1
    # region boundaries: the NAV offsets of every nav_hdr_NN in order
    hdr_offs = sorted(labels[f'nav_hdr_{i:02d}'][1] for i in range(count))
    out = []
    for mid in range(count):
        hsym = sym_at[(tseg, toff + 2 * mid)]
        if hsym != f'nav_hdr_{mid:02d}':
            errs.append(f'nav_table[{mid}] = {hsym}')
        seg, p = labels[hsym]
        if seg != 'NAV':
            errs.append(f'{mid}: header not in NAV')
        mem = segs[seg]
        n = mem[p]
        syms = [sym_at[(seg, p + 1 + 2 * i)] for i in range(3)]
        if syms != [f'nav_nodes_{mid:02d}', f'nav_cells_{mid:02d}', f'nav_hop_{mid:02d}']:
            errs.append(f'{mid}: header pointers {syms}')
        ns, no = labels[syms[0]]
        cs, co = labels[syms[1]]
        hs, ho = labels[syms[2]]
        nodes = [(segs[ns][no + 2 * i], segs[ns][no + 2 * i + 1]) for i in range(n)]
        cellmap = list(segs[cs][co:co + 1024])
        hop = [list(segs[hs][ho + n * a:ho + n * a + n]) for a in range(n)]
        nxt = [o for o in hdr_offs if o > p]
        end = nxt[0] if nxt else len(mem)
        for s_, o_, ln in ((ns, no, 2 * n), (cs, co, 1024), (hs, ho, n * n)):
            if s_ != 'NAV' or not (p <= o_ and o_ + ln <= end):
                errs.append(f'{mid}: table outside its NAV region')
        out.append((nodes, cellmap, hop, end - p))
    return out, segs, errs


# ---------------------------------------------------------------- invariants

def check_map(m, nodes, cellmap, hop, region):
    errs, notes = [], []
    n = len(nodes)
    if not 1 <= n <= MAX_NODES:
        errs.append(f'node count {n}')
    if region > REGION_MAX:
        errs.append(f'NAV region {region} B > {REGION_MAX}')
    if region != 7 + 2 * n + 1024 + n * n:
        errs.append(f'NAV region {region} B has extra bytes')
    entr = set()
    blocks = {}
    for i, (x, y) in enumerate(nodes):
        if not m.open(x, y) or (x, y) not in m.reach:
            errs.append(f'node {i} at {x},{y} not open/reachable')
            continue
        if is_entrance(m.grid[y][x]):
            entr.add(i)
        else:
            b = (y >> 1) * 32 + (x >> 1)
            if b in blocks:
                errs.append(f'nodes {blocks[b]} and {i} share block {b}')
            blocks[b] = i
    for i in entr:
        x, y = nodes[i]
        if [j for j in range(n) if nodes[j] == nodes[i]] != [i]:
            errs.append(f'duplicate entrance node {i}')
    # cellmap
    no_los = 0
    for by in range(32):
        for bx in range(32):
            b = by * 32 + bx
            cells = [(x, y) for y in (2 * by, 2 * by + 1) for x in (2 * bx, 2 * bx + 1) if m.open(x, y)]
            v = cellmap[b]
            if not cells:
                if v != 0xFF:
                    errs.append(f'block {bx},{by} has no open cell but node {v}')
                continue
            if v == 0xFF or v >= n:
                errs.append(f'block {bx},{by} -> {v}')
                continue
            if v in entr:
                errs.append(f'block {bx},{by} mapped to entrance node {v}')
            stand = [c for c in cells if m.standable(*c)]
            if any(not los(m, c, nodes[v]) for c in stand):
                no_los += 1
    if no_los:
        notes.append(f'{no_los} blocks not fully in sight of their node')
    for i, b in blocks.items():
        if cellmap[i] != b:
            notes.append(f'node {b} block mapped to node {cellmap[i]}')
    # hop table
    for a in range(n):
        if hop[a][a] != a:
            errs.append(f'hop[{a}][{a}] = {hop[a][a]}')
        for b in range(n):
            h = hop[a][b]
            if h == 0xFF or h >= n:
                errs.append(f'hop[{a}][{b}] = {h}')
                continue
            if a == b:
                continue
            if a in entr:
                ex = m.exit_of[m.grid[nodes[a][1]][nodes[a][0]] - 0xA0]
                if not (ex == nodes[h] or reachable_straight(m, ex, nodes[h], armed=False)):
                    errs.append(f'teleporter hop {a}->{h} not in sight of exit {ex}')
            elif not reachable_straight(m, nodes[a], nodes[h]):
                errs.append(f'hop {a}->{h} neither in sight nor steerable')
    if not errs:
        for a in range(n):
            for b in range(n):
                c, k = a, 0
                while c != b and k <= n:
                    c = hop[c][b]
                    k += 1
                if c != b:
                    errs.append(f'hop chain {a}->{b} does not arrive')
    return errs, notes


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--pairs', type=int, default=3000)
    ap.add_argument('--seed', type=int, default=7)
    ap.add_argument('--scope', choices=('strict','data'), default='strict',
                    help='data still validates/links every table; route-quality failures are reported separately')
    ap.add_argument('--report', type=Path, help='private machine-readable data and route-quality results')
    ap.add_argument('--literal', action='store_true',
                    help='entering a teleporter entrance always fires (no re-arming); report only')
    args = ap.parse_args()
    set_literal(args.literal)
    maps = load_maps()
    navs, segs, errors = load_nav()
    if len(navs) != len(maps):
        errors.append(f'nav_table has {len(navs)} maps, maps.s {len(maps)}')
    total = 0
    worst = 1.0
    quality_errors, results = [], []
    for m, (nodes, cellmap, hop, region) in zip(maps, navs):
        errs, notes = check_map(m, nodes, cellmap, hop, region)
        ok, tot, fails, skipped = run_sim(m, nodes, cellmap, hop, args.pairs, args.seed)
        rate = ok / tot if tot else 0.0
        worst = min(worst, rate)
        total += region
        print(f'{m.id:2d} {m.name:16s} nodes {len(nodes):2d}  NAV {region:4d} B  '
              f'sim {ok}/{tot} = {100 * rate:6.2f}%' + (f' (skipped {skipped})' if skipped else '') + (f'  ({"; ".join(notes)})' if notes else ''))
        for s, g, last in fails[:3]:
            print(f'     fail {s} -> {g} stuck at {last}')
        if rate < SUCCESS_MIN and not args.literal:
            quality_errors.append(f'{m.id}: simulation success {100 * rate:.2f}% < {100 * SUCCESS_MIN:.0f}%')
        results.append(dict(map_id=m.id, trials=tot, arrivals=ok, route_quality_pass=rate>=SUCCESS_MIN, data_errors=errs))
        errors += [f'{m.id}: {e}' for e in errs]
    print(f'total NAV {total} B (segment {len(segs.get("NAV", b""))} B), RODATA {len(segs.get("RODATA", b""))} B; '
          f'worst map success {100 * worst:.2f}%')
    if len(segs.get('NAV', b'')) != total:
        errors.append('NAV segment has bytes outside the per-map regions')
    ca65, ld65 = BIN / 'ca65.exe', BIN / 'ld65.exe'
    assembly_checked=ca65.exists() and ld65.exists()
    if assembly_checked:
        # like the engine's bank packer: each map's NAV region gets its own
        # 8 KB window at $A000 (segment NAVnn), RODATA elsewhere
        WORK.mkdir(parents=True, exist_ok=True)
        text = NAV_ASM.read_text(encoding='ascii')
        k = [0]

        def seg(_):
            k[0] += 1
            return f'.segment "NAV{k[0] - 1:02d}"'
        banked = re.sub(r'^\.segment "NAV"', seg, text, flags=re.M)
        src = WORK / 'nav_banked.s'
        src.write_text(banked, encoding='ascii', newline='\n')
        nreg = k[0]
        mem = ''.join(f'  N{i:02d}: start=$A000, size=$2000, file="%O.nav{i:02d}";\n' for i in range(nreg))
        segs_ = ''.join(f'  NAV{i:02d}: load=N{i:02d}, type=ro;\n' for i in range(nreg))
        cfg = WORK / 'check.cfg'
        cfg.write_text('MEMORY {\n' + mem + '  R: start=$8000, size=$4000, file="%O.ro";\n}\n'
                       'SEGMENTS {\n' + segs_ + '  RODATA: load=R, type=ro;\n}\n')
        obj = WORK / 'nav.o'
        r = subprocess.run([str(ca65), str(src), '-o', str(obj)], capture_output=True, text=True)
        if r.returncode:
            errors.append('ca65: ' + r.stderr)
        else:
            out = WORK / 'nav'
            r = subprocess.run([str(ld65), '-C', str(cfg), '-o', str(out), str(obj)], capture_output=True, text=True)
            if r.returncode:
                errors.append('ld65: ' + r.stderr)
            else:
                sizes = [(WORK / f'nav.nav{i:02d}').stat().st_size for i in range(nreg)]
                rb = (WORK / 'nav.ro').read_bytes()
                print(f'ca65/ld65 OK: {nreg} NAV regions linked at $A000 (largest {max(sizes)} B, total {sum(sizes)} B), '
                      f'RODATA {len(rb)} B')
                if sum(sizes) != len(segs['NAV']) or len(rb) != len(segs['RODATA']):
                    errors.append('linked sizes differ from parsed sizes')
    else:
        print('ca65/ld65 not found; assembly not checked')
    report=dict(schema='halo-nes-navigation-validation/1',scope=args.scope,
        data_valid=not errors,assembly_checked=assembly_checked,
        route_quality_pass=not args.literal and not quality_errors,
        data_errors=errors,route_quality_errors=quality_errors,maps=results)
    if args.report:
        args.report.parent.mkdir(parents=True,exist_ok=True)
        args.report.write_text(json.dumps(report,indent=2)+'\n')
    if args.scope=='strict':errors=errors+quality_errors
    elif quality_errors:
        print('DATA VALIDATION ONLY: route-quality failures remain; this is not strict navigation acceptance')
        for issue in quality_errors:print('  '+issue)
    if errors:
        print('FAIL')
        for e in errors:
            print('  ' + e)
        sys.exit(1)
    print('OK: all checks passed' if args.scope=='strict' else 'OK: data validation passed; see separate route-quality results')


if __name__ == '__main__':
    main()
