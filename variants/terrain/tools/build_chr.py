"""Assemble the 256 KB CHR-ROM image (build/chr.bin).

Page map (1 KB pages):
  0-3    chunky "combo" tiles for the 3D view (256 tiles, every 2x2 block of 4x4 px in 4 colours)
  4-7    HUD BG bank (font + HUD pieces); replaced by assets/gen/chr_hud.bin when present
  8-63   menu / UI banks: assets/gen/chr_ui.bin when present
  64-255 sprite pages: assets/gen/chr_sprites.bin when present (placeholder otherwise)
"""
import re
import pathlib
from PIL import Image, ImageDraw, ImageFont

ROOT = pathlib.Path(__file__).resolve().parents[1]
OUT = ROOT / "build" / "chr.bin"
GEN = ROOT / "assets" / "gen"

PAGE = 1024
SPRITE_BASE_PAGE = 64
RADIAL_PAGE = 247          # 2 pages: plates (R3), labels (R2); after the sprite pages
LOADING_SPR_LAST = 251     # loading-only copy of combo page 3, transparent dummy tile FF
                           # (was 236, inside the grown sprite block: it overwrote two of its pages)


def tile_bytes(pix):
    """pix: 8x8 list of colour indices 0-3 -> 16 bytes NES 2bpp."""
    lo = bytearray(8)
    hi = bytearray(8)
    for y in range(8):
        for x in range(8):
            c = pix[y][x]
            if c & 1:
                lo[y] |= 0x80 >> x
            if c & 2:
                hi[y] |= 0x80 >> x
    return bytes(lo + hi)


def zapper_bank():
    """Original 32x24 controller icon, eight 8x16 cells; menu SP3 colours."""
    image = Image.new('P', (32, 32), 0)
    draw = ImageDraw.Draw(image)
    # Long barrel, raised sights, muzzle, trigger guard, raked grip and cord.
    draw.polygon([(2, 5), (25, 5), (29, 8), (28, 13), (17, 13),
                  (16, 20), (11, 24), (7, 22), (10, 13), (2, 12)], fill=3)
    draw.polygon([(3, 7), (24, 7), (27, 9), (26, 11), (15, 11),
                  (13, 19), (10, 21), (9, 20), (12, 11), (3, 10)], fill=2)
    draw.rectangle((3, 8, 6, 10), fill=0)
    draw.rectangle((8, 5, 9, 7), fill=0)
    draw.rectangle((20, 3, 22, 5), fill=3)
    draw.rectangle((25, 7, 27, 9), fill=0)
    draw.line([(17, 13), (20, 13), (20, 17), (16, 17)], fill=3)
    draw.line([(17, 13), (18, 15)], fill=2)
    draw.line([(8, 22), (5, 26), (2, 26)], fill=3)
    draw.point((23, 9), fill=3)
    result = bytearray()
    for cy in range(2):
        for cx in range(4):
            for half in range(2):
                result += tile_bytes([[image.getpixel((cx * 8 + x, cy * 16 + half * 8 + y))
                                       for x in range(8)] for y in range(8)])
    preview = image.convert('RGB')
    colours = [(0, 0, 0), (30, 100, 38), (188, 58, 30), (235, 235, 235)]
    preview.putdata([colours[image.getpixel((x, y))] for y in range(32) for x in range(32)])
    target = ROOT / 'build/previews/controls/zapper.png'
    target.parent.mkdir(parents=True, exist_ok=True)
    preview.resize((256, 256), Image.Resampling.NEAREST).save(target)
    return bytes(result).ljust(PAGE, b'\0')


def combo_bank():
    out = bytearray()
    for t in range(256):
        tl, tr, bl, br = t & 3, (t >> 2) & 3, (t >> 4) & 3, (t >> 6) & 3
        pix = [[(tl if x < 4 else tr) if y < 4 else (bl if x < 4 else br) for x in range(8)] for y in range(8)]
        out += tile_bytes(pix)
    return out


def free_combo_codes():
    """Combo codes the renderer never emits: a 2-chunk column pair of (2,3)/(3,2)."""
    def bad(top, bot):
        return (top, bot) in ((2, 3), (3, 2))
    out = []
    for t in range(256):
        tl, tr, bl, br = t & 3, (t >> 2) & 3, (t >> 4) & 3, (t >> 6) & 3
        if bad(tl, bl) or bad(tr, br):
            out.append(t)
    return out


def tracker_tiles(size):
    """CE-style motion tracker disc, size x size px: dark disc (colour 0), ring and
    range rings (colour 2), forward wedge (colour 3), centre (colour 3)."""
    import math
    r = size / 2 - 0.5
    c = (size - 1) / 2
    pix = [[1] * size for _ in range(size)]
    for y in range(size):
        for x in range(size):
            d = math.hypot(x - c, y - c)
            if d <= r + 0.3:
                pix[y][x] = 0
                if d >= r - 1.2:
                    pix[y][x] = 2                       # outer ring
                elif abs(d - r * 0.5) < 0.5:
                    pix[y][x] = 2 if (x + y) % 2 else 0  # dotted inner ring
                # forward cone (up)
                if y < c and abs(x - c) < (c - y) * 0.45 and d < r - 1.5 and (x + y) % 2 == 0:
                    pix[y][x] = 3
    for dy in (-1, 0):
        for dx in (-1, 0):
            pix[int(c) + 1 + dy][int(c) + 1 + dx] = 3
    tiles = []
    for ty in range(size // 8):
        for tx in range(size // 8):
            tiles.append([[pix[ty * 8 + y][tx * 8 + x] for x in range(8)] for y in range(8)])
    return tiles


def ce_tracker(size):
    """Halo CE motion tracker, HUD palette: dark-blue disc (2), bright blue rim and
    dotted range ring (1), white centre marker (3); outside black (0).
    NES pixels display 8:7 (wider than tall), so the disc is drawn 7/8 as wide
    as it is tall to look round on a TV / an 8:7 display."""
    import math
    c = (size - 1) / 2
    r = size / 2 - 0.5
    pix = [[0] * size for _ in range(size)]
    for y in range(size):
        for x in range(size):
            d = math.hypot((x - c) * 8 / 7, y - c)
            if d > r + 0.25:
                continue
            v = 2
            if d >= r - 1.3:
                v = 1                                    # rim
            elif abs(d - r * 0.55) < 0.55 and (x + y) % 2 == 0:
                v = 1                                    # range ring
            elif (abs(x - c) < 0.6 or abs(y - c) < 0.6) and (x + y) % 2 == 0:
                v = 1                                    # cross hairs
            pix[y][x] = v
    ci = int(c)
    for dy, dx in ((-1, 0), (0, -1), (0, 0), (0, 1), (-1, 1), (0, 2)):
        pix[ci + dy][ci + dx] = 3                        # you: small chevron
    return pix


def placeholder_font_bank():
    """ASCII 32-95 at their own codes, colour 1 on 0. Tile 0 stays blank."""
    bank = bytearray(4096)
    font = ImageFont.load_default()
    for code in range(33, 96):
        img = Image.new("L", (8, 8), 0)
        d = ImageDraw.Draw(img)
        d.text((1, -2), chr(code), fill=255, font=font)
        pix = [[1 if img.getpixel((x, y)) > 100 else 0 for x in range(8)] for y in range(8)]
        bank[code * 16:(code + 1) * 16] = tile_bytes(pix)
    # 1-3: solid colour tiles (bars)
    for c in (1, 2, 3):
        bank[c * 16:(c + 1) * 16] = tile_bytes([[c] * 8 for _ in range(8)])
    return bank


def main():
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=pathlib.Path, default=OUT)
    parser.add_argument('--map-visuals', action='store_true')
    parser.add_argument('--overview', action='store_true')
    args = parser.parse_args()
    chr_ = bytearray(256 * PAGE)
    # All 256 combinations are used by loading maps. The obsolete background
    # tracker patch corrupted tiles on several maps; the live tracker has its
    # own art in the HUD bank below. Keep legacy indices for the unused helper.
    codes = free_combo_codes()[:25]
    chr_[0:4096] = combo_bank()
    inc = ["; Legacy unused background tracker indices; the active tracker uses HUD tiles.",
           "tracker32_tiles = " + str(codes[0]), ".define TRACKER32 " + ", ".join(map(str, codes[:16])),
           ".define TRACKER24 " + ", ".join(map(str, codes[16:25]))]
    (ROOT / "src" / "gen" / "tracker.inc").write_text(chr(10).join(inc) + chr(10))
    hud = GEN / "chr_hud.bin"
    chr_[4 * PAGE:8 * PAGE] = hud.read_bytes()[:4096].ljust(4096, b"\0") if hud.exists() else placeholder_font_bank()
    # CE motion tracker for the single-view band: a full 32x32 circle (4x4 tiles)
    # in HUD codes 239-246 (top half) and 33-40 (bottom half; unused ASCII
    # punctuation), and a 32x8 squashed copy for the split bands in 247-250.
    base = 4 * PAGE
    disc = ce_tracker(32)
    codes = list(range(239, 247)) + list(range(33, 41))
    for i, code in enumerate(codes):
        ty, tx = divmod(i, 4)
        tile = [[disc[ty * 8 + y][tx * 8 + x] for x in range(8)] for y in range(8)]
        chr_[base + code * 16: base + code * 16 + 16] = tile_bytes(tile)
    for i in range(4):
        tile = []
        for y in range(8):
            row = []
            for x in range(8):
                px = [disc[4 * y + k][i * 8 + x] for k in range(4)]
                row.append(3 if 3 in px else (1 if 1 in px else (2 if 2 in px else 0)))
            tile.append(row)
        chr_[base + (247 + i) * 16: base + (248 + i) * 16] = tile_bytes(tile)
    inc = ["; Generated by tools/build_chr.py: CE motion tracker circle (HUD bank), row-major 4x4"]
    inc += [f"TRK_C{i} = {c}" for i, c in enumerate(codes)]
    (ROOT / "src" / "gen" / "hudtrk.inc").write_text(chr(10).join(inc) + chr(10))
    ui = GEN / "chr_ui.bin"
    if ui.exists():
        data = ui.read_bytes()[:56 * PAGE]
        chr_[8 * PAGE:8 * PAGE + len(data)] = data
    spr = GEN / "chr_sprites.bin"
    if spr.exists():
        data = spr.read_bytes()[:192 * PAGE]
        chr_[SPRITE_BASE_PAGE * PAGE:SPRITE_BASE_PAGE * PAGE + len(data)] = data
    else:
        # placeholder sprite page: tile pair 0/1 = 8x16 block in colour 1..3
        blk = bytearray()
        for c in (1, 2, 3, 1):
            blk += tile_bytes([[c] * 8 for _ in range(8)])
        chr_[SPRITE_BASE_PAGE * PAGE:SPRITE_BASE_PAGE * PAGE + len(blk)] = blk
    # radial quick menu art (tools/assets/build_radial.py): plates, labels
    rad = GEN / "chr_radial.bin"
    inc = ROOT / "src" / "gen" / "sprites.inc"
    if inc.exists():
        m = re.search(r"SPRITE_CHR_PAGES\s*=\s*(\d+)", inc.read_text())
        if m:
            end = SPRITE_BASE_PAGE + int(m.group(1))
            assert RADIAL_PAGE >= end and RADIAL_PAGE + 2 <= 256,                 f"radial pages {RADIAL_PAGE}-{RADIAL_PAGE + 1} overlap the sprite pages {SPRITE_BASE_PAGE}-{end - 1}"
    if rad.exists():
        chr_[RADIAL_PAGE * PAGE:RADIAL_PAGE * PAGE + 2048] = rad.read_bytes()[:2048]
    # motion tracker blips: the FX page (R5, FX_PAGE in sprites.inc) cells 30/31
    # (8x16, tiles $FD/$FF in oam.s tracker_dots), which build_sprites.py keeps
    # free: 3x3 dot, colour 2 (enemy: SP2 red) and colour 3 (ally: SP3 gold)
    m = re.search(r"FX_PAGE\s*=\s*SPRITE_CHR_BASE\s*\+\s*(\d+)", inc.read_text()) if inc.exists() else None
    assert m, "sprites.inc has no FX_PAGE: can't place the tracker blips"
    fx = (SPRITE_BASE_PAGE + int(m.group(1))) * PAGE
    for cell in (30, 31):
        assert not any(chr_[fx + cell * 32:fx + cell * 32 + 32]), f"FX cell {cell} is in use: no room for the blips"

    for cell, col in ((30, 2), (31, 3)):
        top = [[0] * 8 for _ in range(8)]
        for y in range(3):
            for x in range(3):
                top[y][x] = col
        base = fx + cell * 32
        chr_[base:base + 16] = tile_bytes(top)
        chr_[base + 16:base + 32] = tile_bytes([[0] * 8 for _ in range(8)])
    chr_[249 * PAGE:250 * PAGE] = zapper_bank()
    # The PPU fetches tile FF for empty secondary-OAM entries. An opaque FF in
    # the combo sprite bank produces intermittent pixels at x=255. Keep the BG
    # combo bank intact; the loading sprite copy moves solid-3 FF to FE instead.
    loading = bytearray(chr_[3 * PAGE:4 * PAGE])
    loading[62 * 16:63 * 16] = tile_bytes([[3] * 8 for _ in range(8)])
    loading[63 * 16:64 * 16] = bytes(16)
    chr_[LOADING_SPR_LAST * PAGE:(LOADING_SPR_LAST + 1) * PAGE] = loading
    if args.overview:
        import math
        overview=bytearray(loading)
        for direction in range(10):
            mask=Image.new('1',(8,8));draw=ImageDraw.Draw(mask)
            if direction<8:
                a=direction*math.tau/8
                cx,cy=3.5,3.5;tx,ty=cx+3*math.cos(a),cy+3*math.sin(a)
                draw.rectangle((3,3,4,4),fill=1)
                draw.line((cx-2*math.cos(a),cy-2*math.sin(a),tx,ty),fill=1,width=1)
                for offset in (-2.4,2.4): draw.line((tx,ty,tx+2.5*math.cos(a+offset),ty+2.5*math.sin(a+offset)),fill=1)
            elif direction==8:
                draw.line((1,1,6,6),fill=1);draw.line((1,6,6,1),fill=1)
            else: draw.ellipse((2,2,5,5),fill=1)
            pix=[[0]*8 for _ in range(8)]
            for y in range(8):
                for x in range(8):
                    if mask.getpixel((x,y)): pix[y][x]=1
                    elif any(mask.getpixel((xx,yy)) for yy in range(max(0,y-1),min(8,y+2)) for xx in range(max(0,x-1),min(8,x+2))): pix[y][x]=2
            overview[direction*16:(direction+1)*16]=tile_bytes(pix)
        chr_[250*PAGE:251*PAGE]=overview
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_bytes(chr_)
    print("chr ok", len(chr_))


if __name__ == "__main__":
    main()
