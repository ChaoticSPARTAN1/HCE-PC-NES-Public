"""Automated audit of the first-person frames against the Halo CE reference.

    python -I tools/assets/audit_weapons.py

Renders every first-person frame NES-exact from src/gen/sprites.s + assets/gen/chr_sprites.bin
with the engine's rules (anchor at the view bottom - 1 / view centre column, emit clipping to
the view: cells may start up to 7 px before the right edge, per-scanline drop of entries beyond
8 including the reticle's two sprites, flicker groups shown as both phases), and compares each
frame with the CE reference render mapped onto the view at the same scale and camera (the
builder's own window mapping, no NES limits). Per frame it reports: scale, silhouette IoU and
coverage vs CE inside the view, clipped pixels (reference pixels inside the view that the NES
frame does not draw, excluding the real view edges), islands, bleed pixels (gun body pixels
drawn in a glow / effect colour), max sprites per line, flicker counts.
Writes docs/WEAPON-AUDIT.md and build/previews/sprites/weapon_audit.png.
"""
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import build_sprites as B  # noqa: E402  (adds user site-packages under python -I)
import numpy as np  # noqa: E402
from PIL import Image, ImageDraw  # noqa: E402

import nes  # noqa: E402
from check_sprites import parse_inc, parse_s, meta  # noqa: E402

ROOT = HERE.parents[1]
IOU_TARGET = 0.9
FILL_TARGET = 0.97      # NES-opaque / CE-opaque inside the gun silhouette
DETAIL_TARGET = 0.35    # edge-map F1 (NES vs CE luminance edges at NES scale) inside the gun
FLAT_MAX = 64           # px of flat single-colour area (7x7) where CE shows edges ...
FLAT_FRAC = 0.10        # ... or 10 % of the compared body area for the big smooth bodies (plasma rifle, fuel rod)
BASELINE = ROOT/'build/work/review/detail_baseline.json'   # per-frame detail scores to never fall clearly below


DE_TARGET = 34.0        # mean CIE Lab distance NES vs CE over the gun silhouette (2 ramp colours + ink)
FLICKER_MAX = 0.25      # a flicker group may hold at most this fraction of the entries (now always 0: no flicker)
DARK_FILL = 6           # black NES regions of more than this many px where CE is not dark


def lum(img):
    return img[..., 0]*0.299+img[..., 1]*0.587+img[..., 2]*0.114


def edge_map(l, mask, thr=24.0):
    gx = np.zeros_like(l)
    gy = np.zeros_like(l)
    gx[:, 1:-1] = l[:, 2:]-l[:, :-2]
    gy[1:-1, :] = l[2:, :]-l[:-2, :]
    return (np.hypot(gx, gy) > thr) & mask


def detail_score(nes_img, ref_rgb, mask):
    """edge-map F1 between the NES render and the CE reference inside the gun silhouette (1 px
    tolerance), plus the number of distinct non-black colours used on the gun"""
    en = edge_map(lum(nes_img.astype(np.float64)), mask)
    er = edge_map(lum(ref_rgb.astype(np.float64)), mask)
    def dil(m):
        d = m.copy()
        for sh, ax in ((1, 0), (-1, 0), (1, 1), (-1, 1)):
            d |= np.roll(m, sh, axis=ax)
        return d
    tp = (en & dil(er)).sum()
    prec = tp/max(1, en.sum())
    rec = (er & dil(en)).sum()/max(1, er.sum())
    f1 = 2*prec*rec/max(1e-9, prec+rec)
    cols = {tuple(c) for c in nes_img[mask].reshape(-1, 3)} - {(0, 0, 0)}
    return float(f1), len(cols)


def flat_regions(nes_img, mask, ref_rgb=None):
    """detail lost to flat colour: NES pixels whose 7x7 neighbourhood is one colour (no ink, no
    tone change) while the CE reference has an edge within that neighbourhood (px)"""
    key = nes_img[..., 0].astype(np.int32)*65536+nes_img[..., 1].astype(np.int32)*256+nes_img[..., 2]
    flat = mask.copy()
    for dy in range(-3, 4):
        for dx in range(-3, 4):
            flat &= np.roll(np.roll(key, dy, 0), dx, 1) == key
            flat &= np.roll(np.roll(mask, dy, 0), dx, 1)
    if ref_rgb is None:
        return int(flat.sum())
    er = edge_map(lum(ref_rgb.astype(np.float64)), mask, 20.0)
    near = np.zeros_like(er)
    for dy in range(-3, 4):
        for dx in range(-3, 4):
            near |= np.roll(np.roll(er, dy, 0), dx, 1)
    return int((flat & near).sum())


def straight_cuts(nes_mask, ref_mask, view):
    """long straight horizontal / vertical silhouette edges in the NES frame that are not the view
    edge and not in CE (a budget cut): runs of >= 20 boundary pixels on one row / column where
    CE's boundary is elsewhere"""
    n = 0
    for arr, rarr in ((nes_mask, ref_mask), (nes_mask.T, ref_mask.T)):
        for flip in (False, True):
            m = arr[::-1] if flip else arr
            r = rarr[::-1] if flip else rarr
            top = np.where(m.any(0), m.argmax(0), -1)
            rtop = np.where(r.any(0), r.argmax(0), -1)
            run = 0
            prev = -2
            for x in range(m.shape[1]):
                y = top[x]
                same = y == prev and y > 0 and abs(int(rtop[x])-int(y)) > 2
                run = run+1 if same else 1
                if run == 20:
                    n += 1
                prev = y
    return n


def dark_fills(nes_img, nes_mask, ref_rgb, ref_mask):
    """connected black regions in the NES render (inside the gun) larger than DARK_FILL px whose
    CE pixels are not dark (black is the outline only)"""
    black = nes_mask & (nes_img.max(-1) < 20) & ref_mask & (ref_rgb.max(-1) > 70)
    lab, sizes = B.components(black)
    return sum(1 for s in sizes if s > DARK_FILL), int(sum(s for s in sizes if s > DARK_FILL))


def detached(nes_mask):
    """pieces of the NES silhouette not connected to the main piece and smaller than a quarter of it"""
    lab, sizes = B.components(nes_mask)
    if not sizes:
        return 0
    big = max(sizes)
    return sum(1 for s in sizes if s < 0.25*big)


def nes_frame(ent, cells_of, pals, view, flick, phase):
    """NES-exact composite of one frame: OAM order = entry order (earlier in front), the reticle's
    two sprites after the gun, hardware drop of the 9th+ sprite on a scanline, emit clipping to
    the view; phase 0 hides group A, phase 1 hides group B"""
    W, H_ = view['w'], view['h']
    nA, nB = flick
    nsolid = len(ent)-nA-nB
    shown = ent[:nsolid]+(ent[nsolid+nA:] if phase == 0 else ent[nsolid:nsolid+nA])
    # the reticle: 2 sprites at the view centre (after the gun in OAM)
    ret = [(-H_//2-8, None, 1, -8), (-H_//2-8, None, 1, 0)]
    oam = shown+ret
    # per-scanline: the first 8 sprites (OAM order) are drawn
    lines = {}
    drawn = [True]*len(oam)
    for i, (dy, tile, attr, dx) in enumerate(oam):
        for y in range(H_+dy, H_+dy+16):
            if 0 <= y < H_:
                n = lines.get(y, 0)
                if n >= 8:
                    drawn[i] = False
                lines[y] = n+1
    img = np.zeros((H_, W, 3), np.uint8)
    img[...] = (0x00, 0x40, 0x4D)
    idx = np.zeros((H_, W), np.int8)       # which palette index drew the pixel (0 = none)
    pal_of = np.full((H_, W), -1, np.int8)
    for i in reversed(range(len(shown))):
        if not drawn[i]:
            continue
        dy, tile, attr, dx = shown[i]
        c = cells_of(tile)
        if attr & 0x40:
            c = c[:, ::-1]
        if attr & 0x80:
            c = c[::-1]
        for y in range(16):
            for x in range(8):
                v = c[y, x]
                px, py = W//2+dx+x, H_+dy+y
                if v and 0 <= px < W and 0 <= py < H_:
                    img[py, px] = nes.NES[pals[attr & 3][v-1]]
                    idx[py, px] = v
                    pal_of[py, px] = attr & 3
    dropped = sum(1 for i in range(len(shown)) if not drawn[i])
    return img, idx > 0, pal_of, dropped


def islands(mask):
    lab, sizes = B.components(mask)
    return sum(1 for s in sizes if s < B.MIN_ISLAND), len(sizes)


def main():
    chr_data = (ROOT/'assets/gen/chr_sprites.bin').read_bytes()
    inc = parse_inc((ROOT/'src/gen/sprites.inc').read_text())
    labels = parse_s((ROOT/'src/gen/sprites.s').read_text())
    manifest = json.loads((ROOT/'build/work/sprites_manifest.json').read_text())
    pal_bytes = [v for _, v in labels['sprite_palettes']]
    palettes = [pal_bytes[i*4+1:i*4+4] for i in range(4)]

    def rows(name, n):
        b = [v for _, v in labels[name]]
        return [[b[8*w+1:8*w+4], b[8*w+5:8*w+8]] for w in range(n)]
    wp = rows('weapon_palettes', len(B.WEAPONS))
    gp = rows('grenade_palettes', len(B.GRENADES))
    op = rows('objective_palettes', len(B.OBJECTIVES))
    flick = {}
    for vn in B.VIEW_ORDER:
        sfx = B.VIEWS[vn]['suffix']
        for table, ft, cols in (('weapon_frame_table', 'weapon_flick', 4), ('melee_frame_table', 'melee_flick', 1),
                                ('grenade_frame_table', 'grenade_flick', 3), ('objective_frame_table', 'objective_flick', 2)):
            tl = [v for _, v in labels[table+sfx]]
            fl = [v for _, v in labels[ft+sfx]]
            for i, lab in enumerate(tl):
                flick[lab] = (fl[2*i], fl[2*i+1])
    pages = {}
    for vn in B.VIEW_ORDER:
        sfx = B.VIEWS[vn]['suffix']
        for table, pt in (('weapon_frame_table', 'weapon_frame_pages'), ('melee_frame_table', 'melee_frame_pages'),
                          ('grenade_frame_table', 'grenade_frame_pages'), ('objective_frame_table', 'objective_frame_pages')):
            for lab, pg in zip([v for _, v in labels[table+sfx]], [v for _, v in labels[pt+sfx]]):
                pages[lab] = pg

    def cells_for(label):
        p = pages[label]

        def cells_of(tile):
            t = tile & 0xFE
            base = (p+t//64)*1024+(t % 64)*16
            return np.vstack([nes.decode_tile(chr_data[base:base+16]), nes.decode_tile(chr_data[base+16:base+32])])
        return cells_of

    # entities + references (the builder's own frames at the chosen scale, no NES limits)
    ents = {}
    for wd in B.WEAPONS:
        ents[('weapon', wd['key'])] = (B.weapon_entity(wd), wd)
    for gkey, *_ in B.GRENADES:
        ents[('grenade', gkey)] = (B.grenade_entity(gkey), None)
    for o in B.OBJECTIVES:
        ents[('objective', o['key'])] = (B.weapon_entity(o), o)
    results = []
    tiles = []
    baseline = json.loads(BASELINE.read_text()) if BASELINE.exists() else {}
    for vn, kind, key, pose, name, label in B.fp_frame_list():
        view = B.VIEWS[vn]
        ek = ('weapon', key) if kind in ('weapon', 'melee') else (kind, key)
        ent, cfg = ents[ek]
        mk = 'weapons' if kind in ('weapon', 'melee') else ('grenades' if kind == 'grenade' else 'objectives')
        if mk == 'weapons':
            mrow = [m for m in manifest['weapons'] if B.WEAPONS[m['id']]['key'] == key][0]
        else:
            mrow = [m for m in manifest[mk] if m['key'] == key][0]
        k = mrow['views'][vn].get('scale_per_pose', {}).get('melee' if kind == 'melee' else pose, mrow['views'][vn]['scale_of_ce'])
        frames = ent.frames_at(view, k, (pose if kind != 'melee' else 'melee',) + (('idle',) if cfg and cfg.get('alt_kind') == 'recoil' and pose == 'alt' else ()))
        ref = frames['melee' if kind == 'melee' else pose]
        ref_mask = ref['alpha'][:, :view['w']].copy()          # the gun silhouette (body + hands + glow + decal / cloth)
        for nm in ('decal', 'glow'):
            if nm in ref['layers']:
                ref_mask |= ref['layers'][nm]['alpha'][:, :view['w']]
        fx_mask = ref['layers']['fx']['alpha'][:, :view['w']] if 'fx' in ref['layers'] else np.zeros_like(ref_mask)
        body_mask = ref['alpha'][:, :view['w']] & ~ref['hands'][:, :view['w']]
        for nm in ('glow', 'decal'):
            if nm in ref['layers']:
                body_mask &= ~ref['layers'][nm]['alpha'][:, :view['w']]
        e = meta(labels, label)
        if kind == 'grenade':
            pals = [gp[[g[0] for g in B.GRENADES].index(key)][0], gp[[g[0] for g in B.GRENADES].index(key)][1], palettes[2], palettes[3]]
        elif kind == 'objective':
            i = [o['key'] for o in B.OBJECTIVES].index(key)
            pals = [op[i][0], op[i][1], palettes[2], palettes[3]]
        else:
            i = [w['key'] for w in B.WEAPONS].index(key)
            pals = [wp[i][0], wp[i][1], palettes[2], palettes[3]]
        cells_of = cells_for(label)
        imgs, masks, pal_maps, drops = [], [], [], []
        for phase in (0, 1):
            img, m, pm, dropped = nes_frame(e, cells_of, pals, view, flick[label], phase)
            imgs.append(img)
            masks.append(m)
            pal_maps.append(pm)
            drops.append(dropped)
        nes_mask = masks[0] | masks[1]
        fx_cov = float((nes_mask & fx_mask).sum()/fx_mask.sum()) if fx_mask.sum() else 1.0
        # NES pixels inside the (1 px dilated) effect region are effects, not gun: compare the gun only
        fxd = fx_mask.copy()
        fxd[1:, :] |= fx_mask[:-1, :]
        fxd[:-1, :] |= fx_mask[1:, :]
        fxd[:, 1:] |= fx_mask[:, :-1]
        fxd[:, :-1] |= fx_mask[:, 1:]
        nes_gun = nes_mask & ~(fxd & ~ref_mask)
        fxw = fx_mask.copy()                  # 12 px reach of the effect: gun cells it overlaps may take the effect palette (lit by it)
        for _ in range(12):
            g2 = fxw.copy()
            g2[1:, :] |= fxw[:-1, :]; g2[:-1, :] |= fxw[1:, :]; g2[:, 1:] |= fxw[:, :-1]; g2[:, :-1] |= fxw[:, 1:]
            fxw = g2
        inter = (nes_gun & ref_mask).sum()
        union = (nes_gun | ref_mask).sum()
        loose = detached(nes_mask & ~(fxd & ~ref_mask))   # effects (brass, smoke) are not pieces of the gun; both phases together
        cuts = straight_cuts(nes_mask & ~(fxd & ~ref_mask), ref_mask, view)
        iou = inter/union if union else 1.0
        cov = inter/ref_mask.sum() if ref_mask.sum() else 1.0
        # clipped: reference pixels not drawn, excluding pixels within 1 px of a real view edge
        missing = ref_mask & ~nes_mask
        edge = np.zeros_like(missing)
        edge[:1, :] = edge[-1:, :] = True
        edge[:, :1] = edge[:, -1:] = True
        clipped = int((missing & ~edge).sum())
        isl, ncomp = islands(nes_mask & ~(fx_mask))   # brass / smoke fragments are effects, not islands
        # colour fidelity: mean Lab distance over the gun pixels both draw (phase A render)
        ref_rgb = np.zeros(ce.shape if False else (view['h'], view['w'], 3))
        rr = np.clip(ref['rgb'][:, :view['w']], 0, 255)
        ref_rgb[...] = rr
        for nm, L in ref['layers'].items():
            la = L['alpha'][:, :view['w']]
            ref_rgb[la] = np.clip(L['rgb'][:, :view['w']][la], 0, 255)
        both = nes_mask & ref_mask
        de = float(np.sqrt(((nes.srgb_to_lab(imgs[0][both]) - nes.srgb_to_lab(ref_rgb[both]))**2).sum(-1)).mean()) if both.any() else 0.0
        f1, ncol = detail_score(imgs[0], ref_rgb.astype(np.uint8), masks[0] & ref_mask & ~fxd)
        flat = flat_regions(imgs[0], masks[0] & ref_mask & ~fxd, ref_rgb.astype(np.uint8))
        flat_cap = max(FLAT_MAX, int(FLAT_FRAC*(masks[0] & ref_mask & ~fxd).sum()))
        nfill, fillpx = dark_fills(imgs[0], masks[0], ref_rgb, ref_mask)
        nfill2, fillpx2 = dark_fills(imgs[1], masks[1], ref_rgb, ref_mask)
        nfill, fillpx = max(nfill, nfill2), max(fillpx, fillpx2)
        fratio = max(flick[label])/max(1, len(e))
        # flicker is allowed only for the effect cells of the fire frames: pixels that differ
        # between the two phases must lie within the effect's reach, never on the gun
        flick_px = (masks[0] ^ masks[1]) | ((imgs[0] != imgs[1]).any(-1) & nes_mask)
        flick_gun = int((flick_px & ~fxw).sum())
        fire_pose = pose in ('fire', 'fire2') and kind == 'weapon'
        # bleed: body pixels drawn with a glow / effect palette or a glow colour of SP1
        rules = ent.rules
        body_pals = set(rules['body']) | set(rules['hands']) | set(rules.get('region', ())) | set(rules.get('accent', ()))   # material regions are body, not effects
        bleed = 0
        for pm in pal_maps:
            bl = body_mask & ~fxw & (pm >= 0) & ~np.isin(pm, list(body_pals))   # gun pixels inside the effect's reach may be lit by it (effect palette)
            bleed += int(bl.sum())
        nA, nB = flick[label]
        ns = len(e)-nA-nB
        per_line = max(int(B.line_counts(e[:ns]+e[ns:ns+nA], view).max()), int(B.line_counts(e[:ns]+e[ns+nA:], view).max())) if e else 0
        res = dict(view=vn, kind=kind, key=key, pose=pose, label=label, scale=k, iou=round(float(iou), 3), coverage=round(float(cov), 3),
                   fx_coverage=round(fx_cov, 3), clipped=clipped, islands=isl, bleed=bleed, max_per_line=per_line, flicker=list(flick[label]), sprites=len(e),
                   hw_dropped=max(drops), delta_e=round(de, 1), dark_fills=nfill, dark_fill_px=fillpx, detached=loose, flicker_ratio=round(fratio, 2),
                   straight_cuts=cuts, detail_f1=round(f1, 3), colours=ncol, flat_px=flat, flat_cap=flat_cap, flick_gun_px=flick_gun,
                   ok=bool(iou >= IOU_TARGET and cov >= FILL_TARGET and clipped == 0 and isl == 0 and bleed == 0 and max(drops) == 0 and de <= DE_TARGET
                           and nfill == 0 and loose == 0 and (fratio == 0 or (fire_pose and flick_gun == 0)) and cuts == 0 and f1 >= DETAIL_TARGET and flat <= flat_cap
                           and f1 >= baseline.get(label, 0.0)*0.9))
        results.append(res)
        # sheet tile: CE reference | NES phase 0 | NES phase 1 | problems
        ce = np.zeros((view['h'], view['w'], 3), np.uint8)
        ce[...] = (0x00, 0x40, 0x4D)
        rr = ref['rgb'][:, :view['w']]
        ce[ref['alpha'][:, :view['w']]] = np.clip(rr[ref['alpha'][:, :view['w']]], 0, 255).astype(np.uint8)
        for nm, L in ref['layers'].items():
            a = L['alpha'][:, :view['w']]
            ce[a] = np.clip(L['rgb'][:, :view['w']][a], 0, 255).astype(np.uint8)
        prob = imgs[0].copy()
        prob[missing & ~edge] = (255, 0, 255)
        blk = masks[0] & (imgs[0].max(-1) < 20) & ref_mask & (ref_rgb.max(-1) > 70)
        prob[blk] = (255, 255, 0)
        for pm in pal_maps:
            prob[body_mask & (pm >= 0) & ~np.isin(pm, list(body_pals))] = (0, 255, 255)
        tiles.append((f'{label} x{k:.2f} IoU {iou:.2f} cov {cov:.2f} fx {fx_cov:.2f} clip {clipped} isl {isl} loose {loose} cuts {cuts} bleed {bleed} dE {de:.0f} fill {nfill} detail {f1:.2f} cols {ncol} flat {flat} line {per_line}' + (' HWDROP' if max(drops) else '') + (' OK' if res['ok'] else ' FAIL'),
                      [Image.fromarray(ce), Image.fromarray(imgs[0]), Image.fromarray(imgs[1]), Image.fromarray(prob)]))
    # ---- sheet
    Z = 2
    colw = (B.VIEW_W*Z+6)
    sheet = Image.new('RGB', (10+4*colw, sum(t[1][0].height*Z+22 for t in tiles)+20), (24, 24, 24))
    d = ImageDraw.Draw(sheet)
    d.text((10, 2), 'CE reference (same scale/camera) | NES phase A | NES phase B | problems (magenta = clipped, cyan = bleed, yellow = dark fill)', fill=(220, 220, 220))
    y = 16
    for cap, ims in tiles:
        d.text((10, y), cap, fill=(255, 255, 255) if cap.endswith('OK') else (255, 120, 120))
        for i, im in enumerate(ims):
            sheet.paste(im.resize((im.width*Z, im.height*Z), Image.Resampling.NEAREST), (10+i*colw, y+12))
        y += ims[0].height*Z+22
    sheet.save(B.PREV/'weapon_audit.png')
    # ---- report
    fails = [r for r in results if not r['ok']]
    md = ['# First-person weapon audit', '',
          'Generated by `tools/assets/audit_weapons.py` from `src/gen/sprites.s` + `assets/gen/chr_sprites.bin`',
          '(NES-exact: entry order = OAM order, reticle sprites after the gun, 8 sprites per scanline, emit',
          'clipping to the view, flicker groups shown as both phases) against the CE reference render at the',
          'same scale and camera. Sheet: `build/previews/sprites/weapon_audit.png`.', '',
          f'Frames: {len(results)}, passing: {len(results)-len(fails)}, failing: {len(fails)} (targets: IoU >= {IOU_TARGET}, fill coverage >= {FILL_TARGET}, clipped 0, islands 0, detached 0, straight cuts 0, bleed 0, mean dE <= {DE_TARGET:.0f}, dark fills 0, detail F1 >= {DETAIL_TARGET} and >= 90 % of the baseline, flat pixels <= max({FLAT_MAX} px, {int(FLAT_FRAC*100)} % of the body), no flicker, no hardware drops).', '',
          'IoU / coverage / clipped are measured on the gun silhouette (body, hands, glow, decal); effect layers (muzzle flash, brass,',
          'smoke, steam, cloth) are best-effort by design and reported as "fx cov" only.', '',
          '| view | frame | scale | IoU | coverage | fx cov | clipped px | islands | detached | straight cuts | bleed px | mean dE | dark fills | detail F1 | colours | flat px | max/line | sprites | hw drop | ok |',
          '| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |']
    for r in results:
        md.append(f'| {r["view"]} | {r["label"]} | x{r["scale"]:.2f} | {r["iou"]:.3f} | {r["coverage"]:.3f} | {r["fx_coverage"]:.2f} | {r["clipped"]} | {r["islands"]} | {r["detached"]} | {r["straight_cuts"]} | {r["bleed"]} | {r["delta_e"]} | {r["dark_fills"]} ({r["dark_fill_px"]} px) | {r["detail_f1"]:.2f} | {r["colours"]} | {r["flat_px"]} | {r["max_per_line"]} | {r["sprites"]} | {r["hw_dropped"]} | {"yes" if r["ok"] else "NO"} |')
    if fails:
        md += ['', '## Failing frames', '']
        for r in fails:
            why = []
            if r['iou'] < IOU_TARGET:
                why.append(f'IoU {r["iou"]:.2f}')
            if r['clipped']:
                why.append(f'{r["clipped"]} clipped px')
            if r['islands']:
                why.append(f'{r["islands"]} islands')
            if r['bleed']:
                why.append(f'{r["bleed"]} bleed px')
            if r['hw_dropped']:
                why.append(f'{r["hw_dropped"]} sprites dropped by the 8-per-line hardware limit')
            if r['delta_e'] > DE_TARGET:
                why.append(f'mean dE {r["delta_e"]}')
            if r['dark_fills']:
                why.append(f'{r["dark_fills"]} dark fills ({r["dark_fill_px"]} px)')
            if r['detached']:
                why.append(f'{r["detached"]} detached pieces')
            if r['flicker_ratio'] > 0:
                why.append(f'flicker group {r["flicker_ratio"]:.0%} of the entries (no flicker allowed)')
            if r['coverage'] < FILL_TARGET:
                why.append(f'fill coverage {r["coverage"]:.2f}')
            if r['straight_cuts']:
                why.append(f'{r["straight_cuts"]} straight-edge cuts')
            if r['detail_f1'] < DETAIL_TARGET:
                why.append(f'detail F1 {r["detail_f1"]:.2f}')
            if r['detail_f1'] < baseline.get(r['label'], 0.0)*0.9:
                why.append(f'detail F1 {r["detail_f1"]:.2f} below the baseline {baseline[r["label"]]:.2f}')
            if r['flat_px'] > FLAT_MAX:
                why.append(f'flat region {r["flat_px"]} px (cap {r["flat_cap"]})')
            md.append(f'- {r["view"]} `{r["label"]}`: ' + ', '.join(why))
    (ROOT/'docs/WEAPON-AUDIT.md').write_text('\n'.join(md)+'\n', encoding='utf-8')
    (ROOT/'build/work/weapon_audit.json').write_text(json.dumps(results, indent=1))
    if '--set-baseline' in sys.argv:
        BASELINE.parent.mkdir(parents=True, exist_ok=True)
        BASELINE.write_text(json.dumps({r['label']: r['detail_f1'] for r in results}, indent=1))
        print('detail baseline written')
    print(f'audited {len(results)} frames: {len(results)-len(fails)} pass, {len(fails)} fail -> docs/WEAPON-AUDIT.md, build/previews/sprites/weapon_audit.png')


if __name__ == '__main__':
    main()
