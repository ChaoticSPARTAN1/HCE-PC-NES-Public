"""Preview PNGs, contact sheet and docs/MAPS.md for build_maps.py.

Functions take `B`, the build_maps module, for its constants and paths.
"""

import math

import numpy as np
from PIL import Image, ImageDraw, ImageFont


def _font(size):
    for name in ('consola.ttf', 'DejaVuSansMono.ttf', 'arial.ttf'):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            pass
    return ImageFont.load_default()


def _crop(res, a, fill):
    A = res['frame'].arr(a)
    r0, c0 = res['crop']
    nh, nw = res['H'] * res['k'], res['frac'].shape[1] * res['k']
    out = np.full((nh, nw) + A.shape[2:], fill, dtype=A.dtype)
    sr0, sc0 = max(r0, 0), max(c0, 0)
    sr1, sc1 = min(r0 + nh, A.shape[0]), min(c0 + nw, A.shape[1])
    out[sr0 - r0:sr1 - r0, sc0 - c0:sc1 - c0] = A[sr0:sr1, sc0:sc1]
    return out


def _height_rgb(z, zmin, zmax, dim=False):
    from matplotlib import cm
    n = np.clip((z - zmin) / max(1e-6, zmax - zmin), 0, 1)
    rgb = cm.viridis(np.nan_to_num(n))[..., :3]
    gy, gx = np.gradient(np.nan_to_num(z, nan=zmin))
    shade = np.clip(1.0 - 0.6 * (gx - gy), 0.55, 1.25)
    rgb = np.clip(rgb * shade[..., None], 0, 1)
    if dim:
        rgb *= 0.45
    rgb = (rgb * 255).astype(np.uint8)
    rgb[np.isnan(z)] = (12, 12, 16)
    return rgb


def grid_image(B, res, S):
    grid, W, H = res['grid'], res['W'], res['H']
    pal = res['palette']
    rgb = B.NES_RGB
    ground = rgb[pal[5]]
    hue = [(rgb[pal[2]], rgb[pal[3]]), (rgb[pal[10]], rgb[pal[11]])]
    img = Image.new('RGB', (W * S, H * S), ground)
    dr = ImageDraw.Draw(img)
    for r in range(H):
        for q in range(W):
            v = int(grid[r, q])
            x, y = q * S, r * S
            if v == 0:
                continue
            if v & 0x80:
                col = ((60, 230, 90) if v < B.SPECIAL_TELE_IN else
                       (40, 220, 255) if v < B.SPECIAL_TELE_OUT else (255, 70, 230))
                if v < B.SPECIAL_TELE_IN:
                    dr.point([(x + S // 2, y + S // 2), (x + S // 2 - 1, y + S // 2)], fill=col)
                    continue
                dr.rectangle((x, y, x + S - 1, y + S - 1), fill=tuple((a + 2 * b) // 3 for a, b in zip(ground, col)))
                if v >= B.SPECIAL_TELE_IN:
                    dr.rectangle((x + 1, y + 1, x + S - 2, y + S - 2), outline=(255, 255, 255))
                continue
            st = res['styles'][v & 15]
            lit, dark = hue[st & 1]
            pat = st >> 1
            dr.rectangle((x, y, x + S - 1, y + S - 1), fill=lit)
            m = S // 2
            if pat == 1:
                dr.rectangle((x + 1, y + 1, x + S - 2, y + S - 2), outline=dark)
            elif pat == 2:
                dr.line((x + m, y, x + m, y + S - 1), fill=dark)
            elif pat == 3:
                dr.point([(x + 1, y + 2), (x + m + 1, y + 1), (x + 2, y + m + 1), (x + m, y + m + 2)], fill=dark)
            elif pat == 4:
                dr.line((x, y + m, x + S - 1, y + m), fill=dark)
                dr.line((x + m, y, x + m, y + m), fill=dark)
            elif pat == 5:
                dr.line((x, y + 2, x + S - 1, y + 2), fill=dark)
                dr.line((x, y + S - 3, x + S - 1, y + S - 3), fill=dark)
            elif pat == 6:
                dr.rectangle((x + m - 1, y + m - 1, x + m, y + m), fill=dark)
            elif pat == 7:
                dr.line((x, y + S - 1, x + S - 1, y), fill=dark)
    return img


def draw_markers(B, res, draw, S, labels=True):
    font = _font(max(10, S + 2))
    small = _font(max(8, S))
    for x, y, ang, team in res['spawns']:
        cx, cy = (x + 0.5) * S, (y + 0.5) * S
        col = (255, 40, 40) if team == 0 else (40, 120, 255) if team == 1 else (255, 255, 255)
        rr = max(2, S // 4)
        draw.ellipse((cx - rr, cy - rr, cx + rr, cy + rr), fill=col, outline=(0, 0, 0))
        a = ang / 256 * 2 * math.pi
        draw.line((cx, cy, cx + math.cos(a) * S * 0.7, cy + math.sin(a) * S * 0.7), fill=(255, 255, 255))
    for x, y, iid, _t in res['items']:
        cx, cy = (x + 0.5) * S, (y + 0.5) * S
        rr = max(2, S // 3)
        draw.rectangle((cx - rr, cy - rr, cx + rr, cy + rr), fill=(255, 230, 40), outline=(0, 0, 0))
        if labels:
            draw.text((cx + rr + 1, cy - rr - 2), B.ITEM_NAMES[iid][:2], fill=(255, 255, 160), font=small)
    for t, col in ((0, (255, 40, 40)), (1, (40, 120, 255))):
        x, y = res['flags'][t]
        cx, cy = (x + 0.5) * S, (y + 0.5) * S
        draw.rectangle((cx - S * 0.8, cy - S * 0.8, cx + S * 0.8, cy + S * 0.8), fill=col, outline=(255, 255, 255), width=2)
        if labels:
            draw.text((cx - S * 0.35, cy - S * 0.75), 'RB'[t], fill=(255, 255, 255), font=font)
    if labels:
        for i, (r, q) in enumerate(res['hills']):
            draw.text(((q + 0.5) * S - 3, (r + 0.5) * S - 6), str(i), fill=(40, 255, 80), font=small)


def preview(B, res):
    W, H, off, k = res['W'], res['H'], res['off'], res['k']
    S = max(6, min(16, 640 // max(W, H)))
    gimg = grid_image(B, res, S)
    draw_markers(B, res, ImageDraw.Draw(gimg), S)
    nh, nw = H * k, res['frac'].shape[1] * k
    F, R = res['F'], res['R']
    selz = np.where(res['open_f'], res['selz'], np.nan)
    Fz = F['Fz']
    high = np.nanmax(np.where(R, Fz, -np.inf), axis=2)
    high[np.isinf(high)] = np.nan
    allz = np.nanmax(np.where(~np.isnan(Fz), Fz, -np.inf), axis=2)
    allz[np.isinf(allz)] = np.nan
    zs = high[~np.isnan(high)]
    zmin, zmax = float(np.percentile(zs, 1)), float(np.percentile(zs, 99))
    p2 = _height_rgb(_crop(res, selz, np.nan), zmin, zmax)
    hz = _crop(res, high, np.nan)
    az = _crop(res, allz, np.nan)
    p3 = _height_rgb(hz, zmin, zmax)
    unreach = np.isnan(hz) & ~np.isnan(az)
    p3[unreach] = _height_rgb(az, zmin, zmax, dim=True)[unreach]
    panels = []
    for arr in (p2, p3):
        im = Image.fromarray(arr).resize((nw * S // k, nh * S // k), Image.NEAREST)
        canvas = Image.new('RGB', (W * S, H * S), (12, 12, 16))
        canvas.paste(im, (off * S, 0))
        panels.append(canvas)
    d, fr = res['d'], res['frame']
    r0, c0 = res['crop']

    def pos(p):
        r, q = fr.rc(p[0], p[1])
        return ((q - c0) / k + off) * S, (r - r0) / k * S
    for canvas in panels:
        draw = ImageDraw.Draw(canvas)
        for s in d['spawns']:
            cx, cy = pos(s['pos'])
            col = (255, 40, 40) if s['team'] == 0 else (40, 120, 255) if s['team'] == 1 else (255, 255, 255)
            draw.ellipse((cx - 3, cy - 3, cx + 3, cy + 3), outline=col, width=2)
        if res['cfg'].get('scenery'):
            for sc in d['scenery']:
                nm = sc['name'].lower()
                if sc['collision'] and ('tree' in nm or 'boulder' in nm or 'rock' in nm):
                    cx, cy = pos(sc['pos'])
                    draw.ellipse((cx - 2, cy - 2, cx + 2, cy + 2), fill=(140, 90, 40), outline=(0, 0, 0))
        for e in d['equipment']:
            cx, cy = pos(e['pos'])
            draw.rectangle((cx - 3, cy - 3, cx + 3, cy + 3), outline=(255, 230, 40))
        for f in d['flags']:
            if f['type'] in (0, 6, 7):
                cx, cy = pos(f['pos'])
                col = {0: (255, 255, 255), 6: (40, 220, 255), 7: (255, 70, 230)}[f['type']]
                draw.rectangle((cx - 5, cy - 5, cx + 5, cy + 5), outline=col, width=2)
    titles = [f"{res['cfg']['id']} {res['cfg']['name']}: NES grid {W}x{H}, cell {res['cfg']['cell']:.2f} u",
              'flattened floor kept (height-coloured)', 'source collision: highest reachable floor (dim = unreachable)']
    gap, top = 10, 24
    out = Image.new('RGB', (3 * W * S + 2 * gap, H * S + top), (30, 30, 34))
    dr = ImageDraw.Draw(out)
    for i, im in enumerate([gimg] + panels):
        out.paste(im, (i * (W * S + gap), top))
        dr.text((i * (W * S + gap) + 4, 4), titles[i], fill=(230, 230, 230), font=_font(15))
    cfg = res['cfg']
    B.OUT_PREV.mkdir(parents=True, exist_ok=True)
    out.save(B.OUT_PREV / f"{cfg['id']:02d}-{cfg['cache']}.png")
    clean = grid_image(B, res, S)
    draw_markers(B, res, ImageDraw.Draw(clean), S, labels=False)
    res['grid_img'] = clean


def contact_sheet(B, results):
    cols, tile = 5, 300
    rows = math.ceil(len(results) / cols)
    sheet = Image.new('RGB', (cols * (tile + 10) + 10, rows * (tile + 30) + 10), (24, 24, 28))
    dr = ImageDraw.Draw(sheet)
    for i, res in enumerate(results):
        im = res['grid_img']
        sc = tile / max(im.size)
        im = im.resize((max(1, int(im.width * sc)), max(1, int(im.height * sc))), Image.LANCZOS)
        x = 10 + (i % cols) * (tile + 10)
        y = 10 + (i // cols) * (tile + 30)
        sheet.paste(im, (x, y + 24))
        dr.text((x, y + 4), f"{res['cfg']['id']} {res['cfg']['name']}", fill=(240, 240, 240), font=_font(16))
    sheet.save(B.OUT_PREV / 'contact-sheet.png')


def write_doc(B, results, total):
    P = B.PATTERNS
    L = ['# HaloCE-NES multiplayer maps', '',
         'Generated by `tools/assets/build_maps.py` (do not edit by hand; per-map settings and notes live in '
         '`tools/assets/map_config.py`). Retail-derived outputs (`src/gen/maps.s`, `build/previews/maps/`, '
         '`private/map-extract/`) are private.', '',
         'Rebuild: `python -I tools/assets/build_maps.py` then verify with `python -I tools/assets/check_maps.py`.', '',
         '## Method', '',
         "1. **Source.** Each map is read from the user's Xbox cache in "
         '`Halo64-PC-Expansion/source/build/xbox/disc/maps/` (cache v5, build 01.10.12.2276; header/footer '
         'signatures, version 5, multiplayer map type, declared size, tag table bounds and the full zlib stream '
         'are validated). The six PC maps are the Xbox-format caches in the same folder. Read from the scenario '
         'tag: player starting locations, netgame flags, netgame equipment (+ their item collections); from the '
         'single structure BSP: collision BSP surfaces/edges/vertices and collision materials.',
         '2. **Floors.** Every non-vertical collision polygon is rasterised on a fine lattice (cell/6 spacing). '
         'A crossing whose normal points up (n.z >= 0.62, about 52 degrees; two-sided surfaces either way) '
         'with >= 0.55 units of clearance to the next crossing above is a floor sample. Thin vertical two-sided '
         'or invisible surfaces (player clip, fences, railings) are point-sampled and remove floors they cut.',
         '3. **Reachability.** 3D flood fill over floor samples from every player spawn: neighbours join '
         'when |dz| <= 0.3 units (walking and slopes), drops of up to 2.5 units are one-way, teleporters link '
         'entrance to exit. Unreachable geometry (roofs, outer shells, sealed volumes) is discarded.',
         '4. **Flattening.** One reachable floor per column is chosen (default the lowest; per-map rules '
         'can pick the highest, the one nearest a given height, or z windows inside boxes). Neighbouring chosen floors that differ by more than `step2d` are not '
         'connected; only 2D components holding spawns/flags/teleporters (or > 1% of the area) are kept.',
         '5. **Grid.** Inside each cell the fine floor is split into local components (|dz| <= 0.3 between '
         "neighbours); the largest is the cell's dominant floor. A cell opens when its dominant floor covers "
         '>= 50% (per-map `thr`) and no second large part exists (a cell cut by a thin wall or ledge is a wall). '
         'Two open neighbouring cells whose dominant floors do not join across the shared edge are split by '
         'closing the emptier one. Spawn groups left disconnected are joined by carving '
         'the cheapest path through cells that carry real floor ("carved" below). Components not reachable '
         'from the spawns are filled (teleporters are one-way links; a component is kept only when it can both '
         'reach and be reached from the main spawn area). The border is always solid; the width is padded '
         'to a power of two with solid columns (map centred).',
         '6. **Wall styles.** Vertical collision faces within -0.5..+2.5 units of the local floor vote their '
         'collision material into each cell; the material class (rock, earth, ice, panel, strips, tech, grate, '
         'glass, covenant, bridge, invisible clip) maps to (hue A/B, pattern). Cells without a vote copy the '
         'nearest voted cell. At most 8 styles per map, ordered by frequency.',
         '7. **Scenery.** Trees and boulders are scenery objects, not BSP; on outdoor maps each collidable tree '
         'becomes a 1-cell pillar and each boulder a pillar of ~0.55 x its bounding radius, skipped when it '
         'would cut a passage or cover a spawn/flag/item/teleporter cell.',
         '8. **Placements.** Spawns, items, CTF flags, hill centres and teleporters are snapped to the nearest '
         'open cell. Duplicate items in one cell are merged. Oddball spawns are emitted as item 15, respawn 0.', '',
         '## Encoding notes (proposed where the contract is silent; confirm with the engine)', '',
         '- Wall value v (1..8) indexes `styles[v]`; `styles[0]` is a copy of `styles[1]` and never referenced, '
         'so `style_count` = number of styles + 1.',
         '- Style byte: bit0 = hue B (palettes P2/P3), bits1-3 = pattern id: ' +
         ', '.join(f'{i} {p}' for i, p in enumerate(P)) + ' (pattern art is up to the engine CHR).',
         '- Palette: P0 = [$0F, sky, A lit, A dark], P1 = [$0F, ground, A lit, A dark], P2/P3 the same with hue B.',
         '- Special open cells: `$80+h` KOTH hill zone h (h = index in the header hill list, cells inside the '
         "hill's marker polygon); `$A0+c` teleporter entrance on channel c; `$C0+c` teleporter exit on "
         'channel c. Walking onto `$A0+c` moves the player to the `$C0+c` cell (scan the grid once at load). '
         'Teleporter cells win over hill cells.',
         '- Spawn and item x/y are whole cell coordinates (the 8.8 high byte). Spawn angle: 256 per turn, '
         '0 = +x (east, increasing column), 64 = +y (south, increasing row). Grids are north-up (world +y = up, '
         'optionally rotated by 90-degree steps), never mirrored, so handedness matches Halo.',
         '- Team: 0 red, 1 blue, 2 any (source team indices other than 0/1).',
         '- Item respawn: netgame equipment spawn time, else the item collection default, else 30 s; capped '
         'at 255. Multi-item collections (e.g. shield-invisibility) use their highest-weight permutation.',
         '- `map_table`, `map_names`, `map_descs` (word pointer tables) and the strings are in segment RODATA; '
         'each header + grid follows its own `.segment "MAPS"` directive. Every header/grid is well under 8 KB; '
         'see the sizes below for bank packing.',
         '', f'Total map data (headers + RLE grids): **{total} bytes** '
         f'(+ {sum(len(r["cfg"]["name"]) + len(r["cfg"]["desc"]) + 2 for r in results) + 6 * len(results)} bytes of '
         'RODATA tables/strings).', '',
         '## Summary', '',
         '| id | name | source | grid | cell (units) | spawns | items | hills | teleporters | header B | grid B |',
         '|---|---|---|---|---|---|---|---|---|---|---|']
    for res in results:
        c = res['cfg']
        tin = sum(1 for t in res['tele'] if t[0] == 'in')
        tout = sum(1 for t in res['tele'] if t[0] == 'out')
        L.append(f"| {c['id']} | {c['name']} | `{c['cache']}.map` | {res['W']}x{res['H']} | {c['cell']:.2f} | "
                 f"{len(res['spawns'])} | {len(res['items'])} | {len(res['hills'])} | {tin} in / {tout} out | "
                 f"{res['header_size']} | {len(res['rle'])} |")
    L.append('')
    L += ['## Per map', '']
    for res in results:
        c = res['cfg']
        d = res['d']
        ids = {}
        for it in res['items']:
            ids[B.ITEM_NAMES[it[2]]] = ids.get(B.ITEM_NAMES[it[2]], 0) + 1
        st = ', '.join(f'{i + 1}={"AB"[h]}/{P[p]}' for i, (h, p) in enumerate(res['style_order']))
        L += [f"### {c['id']} {c['name']} (`{c['cache']}`)", '',
              f"- Source: `{c['cache']}.map`, BSP `{d['bsp_tag']}`, {len(d['surfaces'])} collision surfaces, "
              f"{len(d['materials'])} collision materials.",
              f"- Grid {res['W']}x{res['H']} (map uses {res['frac'].shape[1]} columns starting at column "
              f"{res['off']}), cell {c['cell']:.2f} units (~{c['cell'] * 3.05:.1f} m), "
              f"rotation {c['rot'] * 90} deg CCW from north-up. Preview: `build/previews/maps/{c['id']:02d}-{c['cache']}.png`.",
              f"- Flattened: {c['notes']}",
              f"- Spawns {len(res['spawns'])} (all {len(d['spawns'])} source starts kept); items {len(res['items'])} "
              f"from {len(d['equipment'])} netgame equipment entries + oddball spawns: "
              + ', '.join(f'{n} x{v}' for n, v in sorted(ids.items())) + '.',
              f"- CTF flags red {res['flags'][0]}, blue {res['flags'][1]} (x, y); hills {len(res['hills'])}; "
              f"teleporter channels {sorted({t[1] for t in res['tele']}) or 'none'}.",
              f"- Styles: {st}. Palette sky ${c['pal'][0]:02X}, ground ${c['pal'][1]:02X}, "
              f"A ${c['pal'][2]:02X}/${c['pal'][3]:02X}, B ${c['pal'][4]:02X}/${c['pal'][5]:02X}.",
              f"- Connectivity repair: {len(res['carved'])} carved cells."]
        if res['unknown']:
            L.append(f"- Unmapped item collections skipped: {sorted(set(res['unknown']))}.")
        if c.get('problems'):
            L.append(f"- Problems: {c['problems']}")
        L.append('')
    B.OUT_DOC.parent.mkdir(parents=True, exist_ok=True)
    B.OUT_DOC.write_text('\n'.join(L), encoding='utf-8', newline='\n')
