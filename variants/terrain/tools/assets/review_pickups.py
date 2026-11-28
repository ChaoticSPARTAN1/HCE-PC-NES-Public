"""pickup_art_before_after.png: old fallback renders (pass_detail snapshot) | API worker's art |
final (this build) for pickups 4, 8, 9, 15 at 4x, then all 17 final pickups (red / blue)."""
import pathlib
import sys
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import build_sprites as B
from PIL import Image, ImageDraw
ROOT = B.ROOT
OLD = ROOT/'build/work/review/pass_detail'
WORKER = ROOT.parent/'HaloCE-NES-api-worker/build/previews/sprites'
Z = 4


def tile(d, pid):
    p = d/f'pickup{pid:02d}_1x.png'
    if not p.exists():
        return Image.new('RGB', (32*Z, 32*Z), (40, 40, 40))
    im = Image.open(p).convert('RGB')
    return im.resize((im.width*Z, im.height*Z), Image.Resampling.NEAREST)


rows = []
for pid in (4, 8, 9, 15):
    label = [x[1] for x in B.PICKUPS if x[0] == pid][0]
    rows.append((f'{pid} {label}', [('old fallback render', tile(OLD, pid)), ("worker's art", tile(WORKER, pid)), ('final', tile(B.PREV, pid))]))
W = 3*(32*Z+10)+8
H = 30+len(rows)*(32*Z+24)
sheet = Image.new('RGB', (max(W, 9*(32*Z+6)+8), H+2*(32*Z+24)+30), (24, 24, 24))
d = ImageDraw.Draw(sheet)
d.text((8, 4), 'pickup art: old fallback box render | API worker patch | final (4x, red team palettes)', fill=(255, 255, 255))
y = 24
for name, cols in rows:
    d.text((8, y), name, fill=(220, 220, 220))
    for i, (cap, im) in enumerate(cols):
        x = 8+i*(32*Z+10)
        d.text((x, y+12), cap, fill=(200, 200, 200))
        sheet.paste(im, (x, y+24))
    y += 32*Z+24+10
d.text((8, y), 'all 17 pickups, final', fill=(220, 220, 220))
y += 14
for pid in range(17):
    x = 8+(pid % 9)*(32*Z+6)
    yy = y+(pid//9)*(32*Z+6)
    sheet.paste(tile(B.PREV, pid), (x, yy))
sheet = sheet.crop((0, 0, sheet.width, y+2*(32*Z+6)+8))
sheet.save(B.PREV/'pickup_art_before_after.png')
print('wrote', B.PREV/'pickup_art_before_after.png', sheet.size)
