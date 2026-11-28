"""before/after sheets: CE (new audit reference) | old NES (pass_detail snapshot) | new NES, 4x.
reframe_before_after.png: poses rendered with a wider virtual camera (alt / melee / throws).
fire_before_after.png: fire / fire2 frames: CE | old | new phase A | new phase B | 50/50 blend."""
import pathlib
import sys
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import json
from pathlib import Path
import build_sprites as B
import numpy as np
from PIL import Image, ImageDraw
ROOT = B.ROOT
FILTER = sys.argv[1] if len(sys.argv) > 1 else None
OUTDIR = Path(sys.argv[2]) if len(sys.argv) > 2 else B.PREV
OLD = ROOT/'build/work/review/pass_detail'
audit = Image.open(B.PREV/'weapon_audit.png')
rows = {}
y = 16
for vn, kind, key, pose, name, label in B.fp_frame_list():
    rows[label] = (y+12, vn, name)
    y += B.VIEWS[vn]['h']*2+22
colw = B.VIEW_W*2+6


def ce_tile(label):
    y0, vn, _ = rows[label]
    return audit.crop((10, y0, 10+B.VIEW_W*2, y0+B.VIEWS[vn]['h']*2))


def nes_tile(label, phase):
    y0, vn, _ = rows[label]
    return audit.crop((10+colw*(1+phase), y0, 10+colw*(1+phase)+B.VIEW_W*2, y0+B.VIEWS[vn]['h']*2))


def old_tile(name):
    p = OLD/f'{name}_1x.png'
    if not p.exists():
        return None
    im = Image.open(p).convert('RGB')
    return im.resize((im.width*2, im.height*2), Image.Resampling.NEAREST)


def sheet(items, path, title):
    items = [it for it in items if not FILTER or FILTER in it[0]]
    if not items:
        return
    path = OUTDIR/Path(path).name
    Z = 2   # tiles are 2x already -> 4x
    tiles = []
    for label, cols, note in items:
        ims = [im if im is not None else Image.new('RGB', cols[0][1].size, (40, 40, 40)) for _, im in cols]
        w = sum(im.width*Z+8 for im in ims)
        h = max(im.height for im in ims)*Z+16
        row = Image.new('RGB', (w, h), (24, 24, 24))
        d = ImageDraw.Draw(row)
        x = 0
        for (cap, _), im in zip(cols, ims):
            d.text((x, 0), cap, fill=(230, 230, 230))
            row.paste(im.resize((im.width*Z, im.height*Z), Image.Resampling.NEAREST), (x, 14))
            x += im.width*Z+8
        d.text((0, h-12), note, fill=(255, 220, 120))
        tiles.append(row)
    W = max(t.width for t in tiles)
    out = Image.new('RGB', (W+8, sum(t.height+6 for t in tiles)+24), (24, 24, 24))
    d = ImageDraw.Draw(out)
    d.text((8, 4), title, fill=(255, 255, 255))
    y = 24
    for t in tiles:
        out.paste(t, (8, y))
        y += t.height+6
    out.save(path)
    print('wrote', path, out.size)


m = json.load(open(ROOT/'build/work/sprites_manifest.json'))
mo = json.load(open(OLD/'sprites_manifest.json'))
byk = {B.WEAPONS[w['id']]['key']: w for w in m['weapons']}
byko = {B.WEAPONS[w['id']]['key']: w for w in mo['weapons']}
items = []
fire_items = []
for vn, kind, key, pose, name, label in B.fp_frame_list():
    if kind == 'weapon' and pose in ('fire', 'fire2'):
        f = byk[key]['views'][vn]['frames'][pose]
        nA, nB = f['flicker']
        a = np.asarray(nes_tile(label, 0)).astype(np.float64)
        b = np.asarray(nes_tile(label, 1)).astype(np.float64)
        blend = Image.fromarray(((a+b)/2).astype(np.uint8))
        fire_items.append((label, [('CE', ce_tile(label)), ('old NES', old_tile(name)), ('new phase A', nes_tile(label, 0)), ('new phase B', nes_tile(label, 1)), ('50/50 blend', blend)],
                           f'{label} ({vn}): {f["sprites"]} sprites = {f["sprites"]-nA-nB} solid + {nA} A + {nB} B; dropped fx {f["dropped"]["fx"]}'))
        continue
    if kind == 'weapon' and pose == 'alt' or kind == 'melee':
        p = 'melee' if kind == 'melee' else 'alt'
        fs = (byk[key].get('fov_scale') or {}).get(p, 1.0)
        kn = byk[key]['views'][vn]['scale_per_pose'].get(p)
        ko = byko[key]['views'][vn]['scale_per_pose'].get(p)
        if fs == 1.0 and kn == ko:
            continue
        items.append((label, [('CE (re-framed camera)', ce_tile(label)), ('old NES', old_tile(name)), ('new NES', nes_tile(label, 0))],
                      f'{label} ({vn}): camera x{fs:.2f} wider; NES scale {ko} -> {kn} (on screen vs CE true size: {kn/fs:.2f})'))
    if kind == 'grenade':
        g = [g for g in m['grenades'] if g['key'] == key][0]
        fs = (g.get('fov_scale') or {}).get(pose, 1.0)
        if fs != 1.0:
            items.append((label, [('CE (re-framed camera)', ce_tile(label)), ('old NES', old_tile(name)), ('new NES', nes_tile(label, 0))], f'{label} ({vn}): camera x{fs:.2f} wider'))
sheet(items, B.PREV/'reframe_before_after.png', 'transient poses re-framed to show the whole weapon: CE (new virtual camera) | previous NES | new NES, 4x')
sheet(fire_items, B.PREV/'fire_before_after.png', 'fire frames: CE | previous NES | new phase A | new phase B | 50/50 blend (60 Hz), 4x')
