"""Independent check of the generated sprite data.

Re-reads assets/gen/chr_sprites.bin, src/gen/sprites.inc and src/gen/sprites.s (no access to
the map files or the builder's in-memory state), decodes every metasprite through an MMC3
bank mapping exactly as the PPU would see it (first-person frames: R2 = the frame's page from
weapon_frame_pages / melee_frame_pages / grenade_frame_pages (+ _split), R3 = page + 1 for the
2 KB single-view chunks; R3 = PICKUP_PAGE, R4 = ACTOR_PAGE, R5 = FX_PAGE), renders it with the
palettes from sprites.s (weapon frames and reticles with that weapon's weapon_palettes row,
grenade throws with grenade_palettes), and compares against build/previews/sprites/*_1x.png
(and the 4x upscales) pixel for pixel. Also checks the hardware/contract limits.

    python -I tools/assets/check_sprites.py
"""
import re
import ast
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import site  # noqa: E402
sys.path.append(site.getusersitepackages())
import numpy as np  # noqa: E402
from PIL import Image  # noqa: E402

import nes  # noqa: E402

ROOT = HERE.parents[1]
PREV = ROOT/'build/previews/sprites'


def parse_inc(text):
    vals = {'SPRITE_CHR_BASE': 0}   # page numbers relative to the start of chr_sprites.bin
    for line in text.splitlines():
        m = re.match(r'^(\w+)\s*=\s*([^;]+)', line)
        if m and m.group(1) != 'SPRITE_CHR_BASE':
            expr = m.group(2).strip()
            tree = ast.parse(expr, mode='eval')
            def number(node):
                if isinstance(node, ast.Constant) and type(node.value) is int:
                    return node.value
                if isinstance(node, ast.Name) and node.id in vals:
                    return vals[node.id]
                if isinstance(node, ast.BinOp) and isinstance(node.op, (ast.Add, ast.Sub)):
                    a, b = number(node.left), number(node.right)
                    return a + b if isinstance(node.op, ast.Add) else a - b
                raise ValueError('sprite constants accept only integers, names, + and -')
            vals[m.group(1)] = number(tree.body)
    return vals


def parse_s(text):
    labels = {}
    cur = None
    for line in text.splitlines():
        line = line.split(';')[0].rstrip()
        m = re.match(r'^(\w+):$', line)
        if m:
            cur = m.group(1)
            labels[cur] = []
            continue
        m = re.match(r'^\s+\.(byte|word)\s+(.*)$', line)
        if m and cur:
            for v in m.group(2).split(','):
                v = v.strip()
                labels[cur].append((m.group(1), int(v[1:], 16) if v.startswith('$') else (int(v) if v.isdigit() else v)))
    return labels


def meta(labels, name):
    raw = [v for _, v in labels[name]]
    n = raw[0]
    assert len(raw) == 1+4*n, name
    s8 = lambda v: v-256 if v > 127 else v
    return [(s8(raw[1+4*i]), raw[2+4*i], raw[3+4*i], s8(raw[4+4*i])) for i in range(n)]


def main():
    from build_sprites import PREVIEW_CANVAS, PREVIEW_BG, preview_list, preview_palettes, WEAPONS, GRENADES, WEAPON_COLS, OBJECTIVES, OBJECTIVE_COLS
    chr_data = (ROOT/'assets/gen/chr_sprites.bin').read_bytes()
    inc = parse_inc((ROOT/'src/gen/sprites.inc').read_text())
    import build_sprites
    build_sprites.BODY_GUN_EMITTED = 'body_gun_table:' in (ROOT/'src/gen/sprites.s').read_text()
    labels = parse_s((ROOT/'src/gen/sprites.s').read_text())
    assert len(chr_data) == 1024*inc['SPRITE_CHR_PAGES']
    assert inc['SPRITE_CHR_PAGES'] <= 192, 'sprite CHR over 192 KB'
    pal_bytes = [v for _, v in labels['sprite_palettes']]
    assert len(pal_bytes) == 16 and all(pal_bytes[i] == 0x0F for i in (0, 4, 8, 12))
    palettes = [pal_bytes[i*4+1:i*4+4] for i in range(4)]
    nw = inc['WEAPON_FP_COUNT']
    ncol = inc['WEAPON_FRAMES']
    assert ncol == len(WEAPON_COLS) == 4

    def pal_rows(name, n):
        b = [v for _, v in labels[name]]
        assert len(b) == 8*n and all(b[i] == 0x0F for i in range(0, 8*n, 4)), f'{name}: {n} x (SP0, SP1), each starting with $0F'
        return [[b[8*w+1:8*w+4], b[8*w+5:8*w+8]] for w in range(n)]
    weapon_palettes = pal_rows('weapon_palettes', nw)
    grenade_palettes = pal_rows('grenade_palettes', len(GRENADES))
    objective_palettes = pal_rows('objective_palettes', len(OBJECTIVES))
    errors = []
    for w, pal in enumerate(weapon_palettes):
        if nes.NES_LAB[pal[1][1]][0] < 55:
            errors.append(f'weapon {w}: SP1 colour 2 ${pal[1][1]:02X} is too dark for the reticle')
        if any(u not in nes.USABLE for p in pal for u in p):
            errors.append(f'weapon {w}: unusable NES colour in palette')
    # first-person frame sets: (label prefix, pages table, cells table, columns per row, rows)
    SETS = {}
    for kind, sfx, vh, mx, fw, fh, pages in (('fp', '', 'FP_VIEW_H', 'FP_MAX_SPRITES', 'FP_FRAME_W', 'FP_FRAME_H', 'FP_SINGLE_PAGES'),
                                             ('fps', '_split', 'FP_SPLIT_VIEW_H', 'FP_SPLIT_MAX_SPRITES', 'FP_SPLIT_FRAME_W', 'FP_SPLIT_FRAME_H', 'FP_SPLIT_PAGES')):
        s = 's' if kind == 'fps' else ''
        SETS[kind] = dict(view_h=inc[vh], max_cells=inc[mx], fw=inc[fw], fh=inc[fh], pages=inc[pages], tables=[
            (f'wpn{s}_', f'weapon_frame_table{sfx}', f'weapon_frame_pages{sfx}', f'weapon_cells_used{sfx}', f'weapon_flick{sfx}', ncol, nw),
            (f'mel{s}_', f'melee_frame_table{sfx}', f'melee_frame_pages{sfx}', f'melee_cells_used{sfx}', f'melee_flick{sfx}', 1, nw),
            (f'gren{s}_', f'grenade_frame_table{sfx}', f'grenade_frame_pages{sfx}', f'grenade_cells_used{sfx}', f'grenade_flick{sfx}', 3, len(GRENADES)),
            (f'obj{s}_', f'objective_frame_table{sfx}', f'objective_frame_pages{sfx}', f'objective_cells_used{sfx}', f'objective_flick{sfx}', len(OBJECTIVE_COLS), len(OBJECTIVES))])
    page_of, cells_of, flick_of = {}, {}, {}
    all_pages = []
    for kind, S in SETS.items():
        for prefix, table, pages_t, cells_t, flick_t, cols, rows in S['tables']:
            tl = [v for _, v in labels[table]]
            pg = [v for _, v in labels[pages_t]]
            cu = [v for _, v in labels[cells_t]]
            fl = [v for _, v in labels[flick_t]]
            assert len(tl) == len(pg) == len(cu) == cols*rows and len(fl) == 2*cols*rows, table
            for i, (lab, p, c) in enumerate(zip(tl, pg, cu)):
                assert lab.startswith(prefix) and lab in labels, (table, lab)
                page_of[lab] = p
                cells_of[lab] = c
                flick_of[lab] = (fl[2*i], fl[2*i+1])
                all_pages += list(range(p, p+S['pages']))
                if c > 32*S['pages']:
                    errors.append(f'{lab}: {c} cells > {32*S["pages"]}')
                chunk = chr_data[p*1024:(p+S['pages'])*1024]
                if any(chunk[c*32:]):
                    errors.append(f'{lab} page {p}: data beyond the {c} cells reported')
                if c and not any(chunk[(c-1)*32:c*32]):
                    errors.append(f'{lab} page {p}: last reported cell is blank')
    assert len(set(all_pages)) == len(all_pages), 'first-person frames share a CHR page'
    # single view: R3 (cells 32-63) is switched in mid-screen -> only the lowest entries may use it
    r3_top = {}
    for table, r3t, cols, rows in (('weapon_frame_table', 'weapon_r3_top', ncol, nw), ('melee_frame_table', 'melee_r3_top', 1, nw), ('grenade_frame_table', 'grenade_r3_top', 3, len(GRENADES)),
                                   ('objective_frame_table', 'objective_r3_top', len(OBJECTIVE_COLS), len(OBJECTIVES))):
        tl = [v for _, v in labels[table]]
        rv = [v for _, v in labels[r3t]]
        assert len(rv) == cols*rows == len(tl), r3t
        for lab, v in zip(tl, rv):
            r3_top[lab] = v-256 if v > 127 else v
    r3_min = inc['FP_R3_TOP_MIN']-256 if inc['FP_R3_TOP_MIN'] > 127 else inc['FP_R3_TOP_MIN']
    assert max(all_pages) < inc['PICKUP_PAGE'] and not ({inc['PICKUP_PAGE'], inc['ACTOR_PAGE'], inc['FX_PAGE']} & set(all_pages))
    assert inc['WEAPON_BASE_PAGE'] == page_of['wpn_'+WEAPONS[0]['key']+'_idle']
    assert inc['WEAPON_SPLIT_BASE_PAGE'] == page_of['wpns_'+WEAPONS[0]['key']+'_idle']

    def mapping_for(label):
        for kind, S in SETS.items():
            for prefix, *_ in S['tables']:
                if label.startswith(prefix):
                    p = page_of[label]
                    regs = {2: p}
                    if S['pages'] > 1:
                        regs[3] = p+1
                    return regs, (0, 1, 2, 3), kind
        if label.startswith('body_gun_'):
            return {3: inc['PICKUP_PAGE'], 4: inc['ACTOR_PAGE']}, (2,), None
        if label.startswith('actor_'):
            return {4: inc['ACTOR_PAGE']}, (2,), None
        if label.startswith('pickup_'):
            return {3: inc['PICKUP_PAGE']}, (2, 3), None
        if label == 'proj_fuel_rod':
            return {5: inc['FX_PAGE']}, (1,), None  # dedicated fixed green SP1 shade
        if label.startswith('reticle_red_'):
            return {5: inc['FX_PAGE']}, (2,), None
        if label.startswith('reticle_'):
            return {5: inc['FX_PAGE']}, (1,), None
        return {5: inc['FX_PAGE']}, (2, 3), None

    def cell(tile, regs):
        t = tile & 0xFE
        reg = 2+t//64
        if not tile & 1 or reg not in regs:
            raise ValueError(f'tile ${tile:02X} outside the mapped banks {regs}')
        base = regs[reg]*1024+(t % 64)*16
        return np.vstack([nes.decode_tile(chr_data[base:base+16]), nes.decode_tile(chr_data[base+16:base+32])])

    checked = 0
    for name, label, kind, team in preview_list():
        ent = meta(labels, label)
        regs, allowed_pals, fset = mapping_for(label)
        (W, H_), (ax, ay) = PREVIEW_CANVAS[kind]
        img = np.zeros((H_, W, 3), dtype=np.uint8)
        img[...] = nes.NES[PREVIEW_BG[kind]]
        pals = preview_palettes(palettes, weapon_palettes, team, grenade_palettes, objective_palettes)
        for dy, tile, attr, dx in reversed(ent):
            try:
                c = cell(tile, regs)
            except ValueError as e:
                errors.append(f'{label}: {e}')
                continue
            if attr & 0x40:
                c = c[:, ::-1]
            if attr & 0x80:
                c = c[::-1]
            if attr & 3 not in allowed_pals:
                errors.append(f'{label}: palette {attr & 3} not allowed')
            if attr & 0x3C:
                errors.append(f'{label}: stray attribute bits {attr:02X}')
            for y in range(16):
                for x in range(8):
                    v = c[y, x]
                    px, py = ax+dx+x, ay+dy+y
                    if v and 0 <= px < W and 0 <= py < H_:
                        img[py, px] = nes.NES[pals[attr & 3][v-1]]
        if fset:
            S = SETS[fset]
            view_h = S['view_h']
            nA, nB = flick_of[label]
            nsolid = len(ent)-nA-nB
            if nsolid < 0:
                errors.append(f'{label}: flicker counts {nA}+{nB} exceed the {len(ent)} entries')
                nsolid, nA, nB = len(ent), 0, 0
            solid, gA, gB = ent[:nsolid], ent[nsolid:nsolid+nA], ent[nsolid+nA:]
            for gname, grp in (('A', solid+gA), ('B', solid+gB)):
                per_line = max(sum(1 for e in grp if e[0] <= y < e[0]+16) for y in range(-view_h, 0)) if grp else 0
                if per_line > min(inc['FP_MAX_PER_LINE'], 6):
                    errors.append(f'{label}: {per_line} sprites on one scanline (solid + group {gname})')
            if cells_of[label] > 32:
                errors.append(f'{label}: gun borrows the world pickup bank')
            if (nA or nB) and not (label.startswith(('wpn_', 'wpns_')) and label.split('_')[-1] in ('fire', 'fire2')):
                errors.append(f'{label}: only the fire frames may flicker (effect cells)')
            xs = [e[3] for e in ent]
            ys = [e[0] for e in ent]
            transient = label.split('_')[-1] in ('alt', 'melee') or label.startswith(('mel', 'gren')) or (label.startswith('obj') and label.endswith('_fire'))
            budget = inc['FP_MAX_SPRITES_TRANSIENT' if kind == 'fp' else 'FP_SPLIT_MAX_SPRITES_TRANSIENT'] if transient else S['max_cells']
            if len(ent) > budget:
                errors.append(f'{label}: {len(ent)} sprites > {budget}')
            if any(y+16 > 0 for y in ys):
                errors.append(f'{label}: sprite below the view bottom')
            if any(y < -view_h for y in ys):
                errors.append(f'{label}: sprite above the {view_h} px view')
            if min(xs) < -inc['FP_VIEW_W']//2 or max(xs) > inc['FP_VIEW_W']//2-1:
                errors.append(f'{label}: sprite outside the {inc["FP_VIEW_W"]} px view (cells may start up to 7 px before the right edge)')
            tiles = {e[1] for e in ent}
            if max((t & 0xFE)//2 for t in tiles) >= cells_of[label]:
                errors.append(f'{label}: tile beyond the {cells_of[label]} cells reported')
            if fset == 'fp':
                tops = [e[0] for e in ent if (e[1] & 0xFE)//2 >= 32]
                want = min(tops) if tops else 0x7F
                if r3_top.get(label) != want:
                    errors.append(f'{label}: r3_top {r3_top.get(label)} != {want}')
                if tops and min(tops) < r3_min:
                    errors.append(f'{label}: R3 cells start at dy {min(tops)} (above {r3_min})')
                if cells_of[label] <= 32 and tops:
                    errors.append(f'{label}: uses R3 cells with only {cells_of[label]} cells')
            mask = np.zeros((512, 512), bool)
            for dy, tile, attr, dx in ent:
                c = cell(tile, regs)
                c = c[:, ::-1] if attr & 0x40 else c
                c = c[::-1] if attr & 0x80 else c
                mask[256+dy:272+dy, 256+dx:264+dx] |= c > 0
            yy, xx = np.nonzero(mask)
            if xx.max()-xx.min()+1 > S['fw'] or yy.max()-yy.min()+1 > S['fh']:
                errors.append(f'{label}: opaque extent {xx.max()-xx.min()+1}x{yy.max()-yy.min()+1} > {S["fw"]}x{S["fh"]}')
        ref = np.asarray(Image.open(PREV/f'{name}_1x.png').convert('RGB'))
        if label.startswith('pickup_') and len(ent) > 2:
            errors.append(f'{label}: pickup exceeds the two reserved world cells')
        if ref.shape != img.shape or (ref != img).any():
            errors.append(f'{name}: decoded CHR+metasprite differs from preview ({int((ref != img).any(-1).sum()) if ref.shape == img.shape else "shape"} px)')
        big = np.asarray(Image.open(PREV/f'{name}_4x.png').convert('RGB'))
        if (big != np.repeat(np.repeat(img, 4, 0), 4, 1)).any():
            errors.append(f'{name}: 4x preview is not the 1x frame upscaled')
        checked += 1
    for t, cap in (('pickup_table', 17), ('reticle_table', 10), ('reticle_red_table', 10), ('projectile_table', 11), ('explosion_table', 3), ('flame_puff_table', 3), ('grenade_world_table', 4)):
        v = [x for _, x in labels[t]]
        assert len(v) == cap and all(x in labels for x in v), t
    at = [x for _, x in labels['actor_frame_table']]
    assert len(at) == 12 and all(x == 0 or x in labels for x in at)
    print(f'checked {checked} metasprites against previews; {len(chr_data)//1024} CHR pages')
    if errors:
        print('\n'.join(errors))
        sys.exit(1)
    print('OK: CHR + metasprites decode to the preview images exactly; limits respected')


if __name__ == '__main__':
    main()
