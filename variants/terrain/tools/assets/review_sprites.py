"""Before/after review sheet for the sprite pipeline.

    python -I tools/assets/review_sprites.py

Writes build/previews/sprites/review_before_after.png: per item, the high-resolution
full-colour render of the same source asset / pose (the exact window the pipeline
resamples), the previous NES sprite (build/work/review/old/*_1x.png, a copy of the
first-pass previews, if present) and the current NES sprite, all at the same scale
(1 NES px = ZOOM screen px, NES colours from the Mesen 2C02 palette).
"""
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import build_sprites as B  # noqa: E402  (first: adds user site-packages under python -I)
import numpy as np  # noqa: E402
from PIL import Image, ImageDraw  # noqa: E402

import nes  # noqa: E402

OLD = B.WORK/'review/old'
ZOOM = 3


def bg_of(kind):
    return tuple(int(v) for v in nes.NES[B.PREVIEW_BG[kind]])


def over_bg(rgba, size=None, kind='fp'):
    im = Image.fromarray(np.clip(rgba, 0, 255).astype(np.uint8), 'RGBA')
    if size:
        im = im.resize(size, Image.Resampling.LANCZOS)
    bg = Image.new('RGBA', im.size, (*bg_of(kind), 255))
    bg.alpha_composite(im)
    return bg.convert('RGB')


def crop_sprite(im, pad=2):
    """crop a preview to its non-background pixels (the corner pixel is background)"""
    a = np.asarray(im.convert('RGB'))
    m = (a != a[0, 0]).any(-1)
    if not m.any():
        return im
    ys, xs = np.nonzero(m)
    return im.crop((max(0, xs.min()-pad), max(0, ys.min()-pad), min(im.width, xs.max()+1+pad), min(im.height, ys.max()+1+pad)))


def zoom(im, z=ZOOM):
    return im.resize((im.width*z, im.height*z), Image.Resampling.NEAREST)


def old_preview(name):
    p = OLD/f'{name}_1x.png'
    return Image.open(p).convert('RGB') if p.exists() else None


def main():
    import json
    manifest = json.loads((B.WORK/'sprites_manifest.json').read_text())
    rows = []   # (label, [(caption, image)])
    # --- first-person weapons: the source window (same crop the pipeline resamples), per view
    for w, mw in zip(B.WEAPONS, manifest['weapons']):
        src = B.weapon_sources(w)
        for vn in B.VIEW_ORDER:
            mv = mw['views'][vn]
            for k, mf in mv['frames'].items():
                wx, wy, sw, sh = mf['window_wide_px']
                fw, fh = B.VIEWS[vn]['w']+7, B.VIEWS[vn]['h']
                big = Image.fromarray(src['gun'][k], 'RGBA')
                if k in src['fx']:
                    fxim = Image.fromarray(src['fx'][k], 'RGBA')
                    fxim.alpha_composite(big)
                    big = fxim
                hi = big.crop((int(round(wx)), int(round(wy)), int(round(wx+sw)), int(round(wy+sh))))
                hi = over_bg(np.asarray(hi), (fw*ZOOM, fh*ZOOM))
                name = f'weapon{w["id"]}_{w["key"]}_{k}{B.VIEWS[vn]["suffix"]}'
                new = zoom(crop_sprite(Image.open(B.PREV/f'{name}_1x.png').convert('RGB'), 0))
                old = old_preview(name)
                rows.append((f'{w["id"]} {w["label"]} {k} ({vn}, x{mv["scale_of_ce"]:.2f})',
                             [('Halo CE render (window)', hi), ('first pass', zoom(crop_sprite(old, 0)) if old else None), ('now', new)]))
    # --- actors
    src = B.actor_renders()
    hb = B.bbox(src['walk0'][..., 3], 60)
    for size in B.ACTOR_SIZES:
        for k in ('walk0', 'walk1', 'dead'):
            if k == 'dead' and size not in B.ACTOR_DEAD_SIZES:
                continue
            bb = B.bbox(src[k][..., 3], 60)
            sc = (size-2)/(hb[3]-hb[1])*(0.9 if k == 'dead' else 1)
            hi = over_bg(src[k][bb[1]:bb[3], bb[0]:bb[2]], (max(1, int((bb[2]-bb[0])*sc*ZOOM)), max(1, int((bb[3]-bb[1])*sc*ZOOM))), 'actor')
            items = [('Halo CE render', hi)]
            for team in ('red', 'blue'):
                name = f'actor_{team}_{size}_{k}'
                old = old_preview(name)
                items.append((f'first pass {team}', zoom(crop_sprite(old)) if old else None))
                items.append((f'now {team}', zoom(crop_sprite(Image.open(B.PREV/f'{name}_1x.png').convert('RGB')))))
            rows.append((f'Spartan {size} px {k}', items))
    # --- pickups
    for pid, label, mapname, model, pref, fallback in B.PICKUPS:
        ov = B.PICKUP_OVERRIDES.get(pid)
        basis = B.FRONT if pid in (12, 13, 15, 16) else B.PICKUP_VIEW if pid in (1, 5, 7, 10, 11, 14) else B.PICKUP_VIEW_LONG
        rgba = B.object_render(mapname, model, basis, ov)
        if pid in B.PICKUP_ROTATE:
            rgba = np.asarray(Image.fromarray(np.clip(rgba, 0, 255).astype(np.uint8), 'RGBA').rotate(B.PICKUP_ROTATE[pid], Image.Resampling.BICUBIC, expand=True), dtype=np.float64)
        bb = B.bbox(rgba[..., 3], 60)
        hi = over_bg(rgba[bb[1]:bb[3], bb[0]:bb[2]], (24*ZOOM, int(24*ZOOM*(bb[3]-bb[1])/(bb[2]-bb[0]))), 'pickup')
        name = f'pickup{pid:02d}'
        old = old_preview(name)
        rows.append((f'pickup {pid} {label}', [('Halo CE model (24 px wide)', hi), ('first pass', zoom(crop_sprite(old)) if old else None),
                                                 ('now', zoom(crop_sprite(Image.open(B.PREV/f'{name}_1x.png').convert('RGB'))))]))
    # --- projectiles / fx / reticles: source bitmaps where there is one
    fxsrc = {}
    for key, label in B.PROJECTILES:
        if key == 'rocket':
            fxsrc[f'proj_{key}'] = B.object_render('beavercreek', r'weapons\rocket launcher\projectile\projectile', B.SIDE)
        elif key == 'needle':
            fxsrc[f'proj_{key}'] = B.object_render('beavercreek', r'weapons\needler\projectile\projectile', B.SIDE, {'': dict(color=(1.0, 0.45, 0.9), lit=True)})
        elif key == 'frag':
            fxsrc[f'proj_{key}'] = B.object_render('beavercreek', r'weapons\frag grenade\frag grenade', B.SIDE)
        elif key == 'plasma_grenade':
            fxsrc[f'proj_{key}'] = B.object_render('beavercreek', r'weapons\plasma grenade\plasma grenade', B.SIDE)
        elif key == 'flame':
            fxsrc[f'proj_{key}'] = B.additive_to_rgba(B.bitmap_sprite('beavercreek', r'weapons\flamethrower\bitmaps\cloud fire', 0, 12), tint=B.FIRE_TINT)
    fxsrc['muzzle_flash_world'] = B.additive_to_rgba(B.bitmap_sprite('beavercreek', r'effects\particles\flash\bitmaps\flash h ar fp', 6), gain=1.4)
    for n, spr in enumerate((3, 20, 40)):
        fxsrc[f'explosion{n}'] = B.additive_to_rgba(B.bitmap_sprite('beavercreek', r'effects\particles\flash\bitmaps\fire cloud', 0, spr), tint=B.FIRE_TINT, gain=1.3)
    for wid, seq in B.RETICLE_SEQ.items():
        src_im = B.bitmap_sprite('dangercanyon', r'ui\hud\bitmaps\sniper\hud_reticles_scope', 0) if seq is None else B.bitmap_sprite('dangercanyon', B.RETICLE_TAG, seq)
        a = np.asarray(src_im.convert('RGBA'), dtype=np.float64)
        fxsrc[f'reticle{wid}'] = np.dstack((np.full(a.shape[:2]+(3,), 255.), np.minimum(a[..., 3], a[..., :3].max(-1)) if a[..., 3].min() < 250 else a[..., :3].max(-1)))
    names = [f'proj_{k}' for k, _ in B.PROJECTILES]+[f'explosion{i}' for i in range(3)]+['muzzle_flash_world']+[f'reticle{i}' for i in range(10)]
    for name in names:
        items = []
        if name in fxsrc:
            rgba = fxsrc[name]
            bb = B.bbox(rgba[..., 3], 40)
            hi = over_bg(rgba[bb[1]:bb[3], bb[0]:bb[2]], (16*ZOOM, max(1, int(16*ZOOM*(bb[3]-bb[1])/(bb[2]-bb[0])))), 'fx')
            items.append(('Halo CE source (16 px wide)', hi))
        else:
            items.append(('(procedural)', None))
        old = old_preview(name)
        items.append(('first pass', zoom(crop_sprite(old)) if old else None))
        items.append(('now', zoom(crop_sprite(Image.open(B.PREV/f'{name}_1x.png').convert('RGB')))))
        rows.append((name, items))

    # --- compose
    LAB = 230
    COL = 112*ZOOM+12
    ncol = max(len(r[1]) for r in rows)
    height = sum(max(im.height for _, im in r[1] if im is not None)+22 for r in rows)+10
    sheet = Image.new('RGB', (LAB+ncol*COL, height), (24, 24, 24))
    d = ImageDraw.Draw(sheet)
    y = 4
    for label, items in rows:
        d.text((4, y+4), label, fill=(255, 255, 255))
        rh = 0
        for i, (cap, im) in enumerate(items):
            x = LAB+i*COL
            d.text((x, y), cap, fill=(180, 180, 180))
            if im is not None:
                sheet.paste(im, (x, y+12))
                rh = max(rh, im.height)
        y += rh+22
    sheet.save(B.PREV/'review_before_after.png')
    print('wrote', B.PREV/'review_before_after.png', sheet.size)


if __name__ == '__main__':
    main()
