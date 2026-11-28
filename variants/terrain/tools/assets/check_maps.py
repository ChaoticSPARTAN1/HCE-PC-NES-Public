"""Verify src/gen/maps.s against the map contract (docs/CONTRACTS.md).

Decodes the assembly text back into bytes (no reliance on build_maps.py),
then for every map: header fields, RLE framing and length, power-of-two
width, solid border, cell values, style/palette ranges, spawn/item/flag/hill
cells open, teleporter pairing, and reachability of every spawn, item, flag,
hill and open cell from the first spawn (4-neighbour walking + teleporters).
If ca65/ld65 are present (tools-local/cc65-src/bin) the file is also
assembled and linked with a throwaway config and the segment sizes compared.

Usage: python -I tools/assets/check_maps.py      (exit code 1 on failure)
"""

import re
import subprocess
import sys
from collections import deque
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
ASM = ROOT / 'src/gen/maps.s'
BIN = ROOT / 'tools-local/cc65-src/bin'
WORK = ROOT / 'build/work/check_maps'

errors = []


def fail(msg):
    errors.append(msg)


def parse(text):
    """-> segments {name: bytearray}, labels {name: (seg, off)}, fixups [(seg, off, sym)]"""
    segs, labels, fix = {}, {}, []
    seg = None
    for raw in text.splitlines():
        line = raw.split(';', 1)[0].strip() if '"' not in raw else raw.strip()
        if '"' in raw:  # strip comment outside quotes
            out, q = '', False
            for ch in raw:
                if ch == '"':
                    q = not q
                if ch == ';' and not q:
                    break
                out += ch
            line = out.strip()
        if not line:
            continue
        m = re.match(r'\.segment\s+"(\w+)"', line)
        if m:
            seg = m.group(1)
            segs.setdefault(seg, bytearray())
            continue
        if line.startswith('.export') or re.match(r'\w+\s*=', line):
            continue
        m = re.match(r'(\w+):\s*(.*)$', line)
        if m:
            labels[m.group(1)] = (seg, len(segs[seg]))
            line = m.group(2).strip()
            if not line:
                continue
        m = re.match(r'\.byte\s+(.*)$', line)
        if m:
            for tok in re.findall(r'"[^"]*"|[^,\s]+', m.group(1)):
                if tok.startswith('"'):
                    segs[seg] += tok[1:-1].encode('ascii')
                elif tok.startswith('$'):
                    segs[seg].append(int(tok[1:], 16))
                else:
                    v = int(tok)
                    if not 0 <= v <= 255:
                        fail(f'byte out of range: {tok}')
                    segs[seg].append(v & 255)
            continue
        m = re.match(r'\.word\s+(.*)$', line)
        if m:
            for tok in [t.strip() for t in m.group(1).split(',')]:
                fix.append((seg, len(segs[seg]), tok))
                segs[seg] += b'\0\0'
            continue
        fail(f'unparsed line: {raw}')
    return segs, labels, fix


def main():
    text = ASM.read_text(encoding='ascii')
    segs, labels, fix = parse(text)
    sym_at = {(s, o): sym for s, o, sym in fix}
    count = int(re.search(r'^map_count = (\d+)', text, re.M).group(1))
    if count != 19:
        fail(f'map_count {count} != 19')
    tseg, toff = labels['map_table']
    names_seg, names_off = labels['map_names']
    desc_seg, desc_off = labels['map_descs']
    total = 0
    summary = []
    for mid in range(count):
        hdr_sym = sym_at[(tseg, toff + 2 * mid)]
        name_sym = sym_at[(names_seg, names_off + 2 * mid)]
        desc_sym = sym_at[(desc_seg, desc_off + 2 * mid)]
        ns, no = labels[name_sym]
        name = bytes(segs[ns][no:segs[ns].index(0, no)]).decode()
        ds, do = labels[desc_sym]
        desc = bytes(segs[ds][do:segs[ds].index(0, do)]).decode()
        if name != name.upper() or not name or len(desc) > 28 or not desc:
            fail(f'{mid}: bad name/desc {name!r} {desc!r}')
        seg, p = labels[hdr_sym]
        if seg != 'MAPS':
            fail(f'{mid}: header not in MAPS')
        mem = segs[seg]
        start = p
        name_index, shift, H = mem[p], mem[p + 1], mem[p + 2]
        grid_sym = sym_at[(seg, p + 3)]
        p += 5
        if name_index != mid:
            fail(f'{mid}: name_index {name_index}')
        W = 1 << shift
        if not (4 <= W <= 64 and 1 <= H <= 64):
            fail(f'{mid}: bad size {W}x{H}')
        pal = list(mem[p:p + 16]); p += 16
        if any(v > 0x3F for v in pal) or pal[0] != 0x0F or pal[4] != 0x0F or pal[8] != 0x0F or pal[12] != 0x0F:
            fail(f'{mid}: bad palette {pal}')
        if pal[2:4] != pal[6:8] or pal[10:12] != pal[14:16] or pal[1] != pal[9] or pal[5] != pal[13]:
            fail(f'{mid}: palette layout differs from contract')
        nst = mem[p]; p += 1
        styles = list(mem[p:p + nst]); p += nst
        if not 2 <= nst <= 16 or any(s > 15 for s in styles):
            fail(f'{mid}: bad styles {styles}')
        nsp = mem[p]; p += 1
        spawns = [tuple(mem[p + 4 * i:p + 4 * i + 4]) for i in range(nsp)]; p += 4 * nsp
        nit = mem[p]; p += 1
        items = [tuple(mem[p + 4 * i:p + 4 * i + 4]) for i in range(nit)]; p += 4 * nit
        frx, fry, fbx, fby, nh = mem[p:p + 5]; p += 5
        hills = [(mem[p + 2 * i], mem[p + 2 * i + 1]) for i in range(nh)]; p += 2 * nh
        header_size = p - start
        gseg, g = labels[grid_sym]
        if gseg != 'MAPS':
            fail(f'{mid}: grid not in MAPS')
        gmem = segs[gseg]
        q = g
        cells = []
        while True:
            n = gmem[q]
            if n == 0:
                q += 1
                break
            cells += [gmem[q + 1]] * n
            q += 2
            if len(cells) > W * H:
                break
        grid_size = q - g
        if len(cells) != W * H:
            fail(f'{mid}: RLE decodes to {len(cells)} cells, expected {W * H}')
            continue
        grid = [cells[r * W:(r + 1) * W] for r in range(H)]

        def wall(v):
            return 1 <= v <= 15

        def openc(x, y):
            return 0 <= x < W and 0 <= y < H and not wall(grid[y][x])
        for v in set(cells):
            if v == 0:
                continue
            if wall(v):
                if v >= nst:
                    fail(f'{mid}: wall value {v} outside style table ({nst})')
            elif 0x80 <= v <= 0x8F:
                if v - 0x80 >= nh:
                    fail(f'{mid}: hill cell {v:#x} without hill entry')
            elif 0xA0 <= v <= 0xBF:
                if (v - 0xA0 + 0xC0) not in cells:
                    fail(f'{mid}: teleporter entrance {v:#x} without exit')
            elif 0xC0 <= v <= 0xDF:
                pass
            else:
                fail(f'{mid}: illegal cell value {v:#x}')
        for x in range(W):
            if not wall(grid[0][x]) or not wall(grid[H - 1][x]):
                fail(f'{mid}: border open at column {x}')
        for y in range(H):
            if not wall(grid[y][0]) or not wall(grid[y][W - 1]):
                fail(f'{mid}: border open at row {y}')
        # reachability
        exits = {}
        for y in range(H):
            for x in range(W):
                if 0xC0 <= grid[y][x] <= 0xDF:
                    exits.setdefault(grid[y][x] - 0xC0, (x, y))
        if not spawns:
            fail(f'{mid}: no spawns')
            continue
        seen = set()
        dq = deque([spawns[0][:2]])
        seen.add(spawns[0][:2])
        while dq:
            x, y = dq.popleft()
            nb = [(x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)]
            v = grid[y][x]
            if 0xA0 <= v <= 0xBF and (v - 0xA0) in exits:
                nb.append(exits[v - 0xA0])
            for n_ in nb:
                if n_ not in seen and openc(*n_):
                    seen.add(n_)
                    dq.append(n_)
        n_open = sum(1 for v in cells if not wall(v))
        if len(seen) != n_open:
            fail(f'{mid}: {n_open - len(seen)} open cells unreachable from spawn 0')
        for i, (x, y, a, t) in enumerate(spawns):
            if not openc(x, y) or (x, y) not in seen:
                fail(f'{mid}: spawn {i} at {x},{y} not open/reachable')
            if t > 2:
                fail(f'{mid}: spawn {i} team {t}')
        for i, (x, y, iid, rs) in enumerate(items):
            if not openc(x, y) or (x, y) not in seen:
                fail(f'{mid}: item {i} at {x},{y} not open/reachable')
            if iid > 16:
                fail(f'{mid}: item {i} id {iid}')
        for (x, y) in ((frx, fry), (fbx, fby)) + tuple(hills):
            if not openc(x, y) or (x, y) not in seen:
                fail(f'{mid}: flag/hill at {x},{y} not open/reachable')
        tele_in = sum(1 for v in cells if 0xA0 <= v <= 0xBF)
        total += header_size + grid_size
        summary.append(f'{mid:2d} {name:16s} {W}x{H:<3d} header {header_size:4d} B  grid {grid_size:5d} B  '
                       f'spawns {nsp:3d} items {nit:3d} hills {nh:2d} tele-in {tele_in:2d}  open {n_open}')
    print('\n'.join(summary))
    print(f'total MAPS bytes (headers + grids): {total}; MAPS segment {len(segs["MAPS"])} B, '
          f'RODATA {len(segs["RODATA"])} B')
    if len(segs['MAPS']) != total:
        fail('MAPS segment has bytes outside headers/grids')
    # assemble + link
    ca65, ld65 = BIN / 'ca65.exe', BIN / 'ld65.exe'
    if ca65.exists() and ld65.exists():
        WORK.mkdir(parents=True, exist_ok=True)
        cfg = WORK / 'check.cfg'
        cfg.write_text('MEMORY { M: start=$0, size=$40000, file="%O.maps"; R: start=$0, size=$10000, file="%O.ro"; }\n'
                       'SEGMENTS { MAPS: load=M, type=ro; RODATA: load=R, type=ro; }\n')
        obj = WORK / 'maps.o'
        r = subprocess.run([str(ca65), str(ASM), '-o', str(obj)], capture_output=True, text=True)
        if r.returncode:
            fail('ca65: ' + r.stderr)
        else:
            out = WORK / 'maps'
            r = subprocess.run([str(ld65), '-C', str(cfg), '-o', str(out), str(obj)], capture_output=True, text=True)
            if r.returncode:
                fail('ld65: ' + r.stderr)
            else:
                mb = (WORK / 'maps.maps').read_bytes()
                rb = (WORK / 'maps.ro').read_bytes()
                print(f'ca65/ld65 OK: MAPS {len(mb)} B, RODATA {len(rb)} B')
                if len(mb) != len(segs['MAPS']) or len(rb) != len(segs['RODATA']):
                    fail('linked sizes differ from parsed sizes')
                elif bytes(mb[:20]) != bytes(segs['MAPS'][:3]) + mb[3:5] + bytes(segs['MAPS'][5:20]):
                    fail('linked MAPS bytes differ from parsed bytes')
    else:
        print('ca65/ld65 not found; assembly not checked')
    if errors:
        print('FAIL')
        for e in errors:
            print('  ' + e)
        sys.exit(1)
    print('OK: all checks passed')


if __name__ == '__main__':
    main()
