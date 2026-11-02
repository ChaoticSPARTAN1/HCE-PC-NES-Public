"""Build every UI / HUD asset of HaloCE-NES deterministically.

Inputs (private, from the user's own caches via tools/assets/extract_ui.py):
  private/ui-src/bitmaps/*.png, private/ui-src/strings.json
Outputs:
  assets/gen/chr_ui.bin      CHR pages 8.. (menu BG banks, UI sprites, map previews, gametype icons)
  assets/gen/chr_hud.bin     CHR pages 4-7 (in-game HUD BG bank)
  src/ui/hud_tiles.inc       HUD tile equates + HUD palette
  src/gen/ui/ui_gen.inc      equates shared by the menu code (CHR pages, record layout, tiles)
  src/gen/ui/ui_b04.inc      BANK04 data (option pages, value strings, built-in gametypes, map list)
  src/gen/ui/ui_b06.inc      BANK06 data (CE captions / descriptions, wrapped for the NES screen)
  src/gen/ui/ui_b07.inc      BANK07 data (background nametables, preview / icon sprite records)
  build/previews/ui/*.png    art previews + HUD mock-ups

Run: python tools/assets/build_ui.py   (no retail cache access; numpy + Pillow)
Everything is deterministic (fixed seeds, sorted iteration).
"""
import json
import math
import re
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parent))
import nes  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / 'private' / 'ui-src'
BMP = SRC / 'bitmaps'
GEN = ROOT / 'assets' / 'gen'
SGEN = ROOT / 'src' / 'gen' / 'ui'
PREV = ROOT / 'build' / 'previews' / 'ui'
NL = chr(10)
RGB = [((v >> 16) & 255, (v >> 8) & 255, v & 255) for v in nes.MESEN_RGB]

# ------------------------------------------------------------------ CHR page map
CHR_TITLE = 8       # 4 KB BG bank: title / main menu (logo + ring)
CHR_MENU = 12       # 4 KB BG bank: every other menu screen
CHR_SPR = 16        # 1 KB sprite page (R3): button icons
CHR_PREV = 17       # 19 x 1 KB sprite pages (R2): map previews
CHR_ICON = 36       # 5 x 1 KB sprite pages (R2): gametype icons
CHR_END = 41

# ------------------------------------------------------------------ palettes
# BG palettes of the menu screens (P0 normal text, P1 highlighted row, P2 body text/borders).
PAL_TEXT = [0x0F, 0x0F, 0x11, 0x21]
PAL_SEL = [0x0F, 0x01, 0x11, 0x30]
PAL_BODY = [0x0F, 0x0F, 0x11, 0x30]
PAL_SEL_MAIN = [0x0F, 0x0F, 0x11, 0x30]      # main menu: glow only, no bar
SPR_UI = [0x0F, 0x1A, 0x16, 0x30]             # SP3: green A, red B, white
# Engine HUD palette (system.s hud_pal): 1 = Halo HUD blue, 2 = dark blue, 3 = white.
HUD_PAL = [0x0F, 0x21, 0x11, 0x30]

# ------------------------------------------------------------------ fixed tile slots (menu banks)
T_BLANK, T_C1, T_C2, T_C3 = 0, 1, 2, 3
FRAME_NAMES = ['TL', 'T', 'TR', 'L', 'R', 'BL', 'B', 'BR', 'DIVL', 'DIV', 'DIVR',
               'ARROWL', 'ARROWR', 'SCRUP', 'SCRDN', 'CURSOR']
T_FRAME = {n: 4 + i for i, n in enumerate(FRAME_NAMES)}     # 4..19
SMALL_BASE = 32                                            # ASCII 32-95
BIG_CHARS = " ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789:-'.%/!?,+&_"
BIG_BASE = 96                                              # glyph g -> 96+2g (top), 97+2g
assert BIG_BASE + 2 * len(BIG_CHARS) <= 200
ART_FREE_FIXED = list(range(20, 32)) + list(range(BIG_BASE + 2 * len(BIG_CHARS), 256))

# ------------------------------------------------------------------ 5x7 font
FONT5_ROWS = {
    'A': (".###.", "#...#", "#...#", "#####", "#...#", "#...#", "#...#"),
    'B': ("####.", "#...#", "#...#", "####.", "#...#", "#...#", "####."),
    'C': (".####", "#....", "#....", "#....", "#....", "#....", ".####"),
    'D': ("####.", "#...#", "#...#", "#...#", "#...#", "#...#", "####."),
    'E': ("#####", "#....", "#....", "####.", "#....", "#....", "#####"),
    'F': ("#####", "#....", "#....", "####.", "#....", "#....", "#...."),
    'G': (".####", "#....", "#....", "#..##", "#...#", "#...#", ".####"),
    'H': ("#...#", "#...#", "#...#", "#####", "#...#", "#...#", "#...#"),
    'I': ("#####", "..#..", "..#..", "..#..", "..#..", "..#..", "#####"),
    'J': ("....#", "....#", "....#", "....#", "....#", "#...#", ".###."),
    'K': ("#...#", "#..#.", "#.#..", "##...", "#.#..", "#..#.", "#...#"),
    'L': ("#....", "#....", "#....", "#....", "#....", "#....", "#####"),
    'M': ("#...#", "##.##", "#.#.#", "#.#.#", "#...#", "#...#", "#...#"),
    'N': ("#...#", "##..#", "#.#.#", "#..##", "#...#", "#...#", "#...#"),
    'O': (".###.", "#...#", "#...#", "#...#", "#...#", "#...#", ".###."),
    'P': ("####.", "#...#", "#...#", "####.", "#....", "#....", "#...."),
    'Q': (".###.", "#...#", "#...#", "#...#", "#.#.#", "#..#.", ".##.#"),
    'R': ("####.", "#...#", "#...#", "####.", "#.#..", "#..#.", "#...#"),
    'S': (".####", "#....", "#....", ".###.", "....#", "....#", "####."),
    'T': ("#####", "..#..", "..#..", "..#..", "..#..", "..#..", "..#.."),
    'U': ("#...#", "#...#", "#...#", "#...#", "#...#", "#...#", ".###."),
    'V': ("#...#", "#...#", "#...#", "#...#", ".#.#.", ".#.#.", "..#.."),
    'W': ("#...#", "#...#", "#...#", "#.#.#", "#.#.#", "##.##", "#...#"),
    'X': ("#...#", "#...#", ".#.#.", "..#..", ".#.#.", "#...#", "#...#"),
    'Y': ("#...#", "#...#", ".#.#.", "..#..", "..#..", "..#..", "..#.."),
    'Z': ("#####", "....#", "...#.", "..#..", ".#...", "#....", "#####"),
    '0': (".###.", "#...#", "#..##", "#.#.#", "##..#", "#...#", ".###."),
    '1': ("..#..", ".##..", "..#..", "..#..", "..#..", "..#..", ".###."),
    '2': (".###.", "#...#", "....#", "...#.", "..#..", ".#...", "#####"),
    '3': ("####.", "....#", "....#", ".###.", "....#", "....#", "####."),
    '4': ("...#.", "..##.", ".#.#.", "#..#.", "#####", "...#.", "...#."),
    '5': ("#####", "#....", "####.", "....#", "....#", "#...#", ".###."),
    '6': (".###.", "#....", "#....", "####.", "#...#", "#...#", ".###."),
    '7': ("#####", "....#", "...#.", "..#..", ".#...", ".#...", ".#..."),
    '8': (".###.", "#...#", "#...#", ".###.", "#...#", "#...#", ".###."),
    '9': (".###.", "#...#", "#...#", ".####", "....#", "....#", ".###."),
    ' ': (".....",) * 7,
    '!': ("..#..", "..#..", "..#..", "..#..", "..#..", ".....", "..#.."),
    '"': (".#.#.", ".#.#.", ".....", ".....", ".....", ".....", "....."),
    '#': (".#.#.", "#####", ".#.#.", "#####", ".#.#.", ".....", "....."),
    '$': ("..#..", ".####", "#.#..", ".###.", "..#.#", "####.", "..#.."),
    '%': ("##..#", "##..#", "...#.", "..#..", ".#...", "#..##", "#..##"),
    '&': (".##..", "#..#.", ".##..", ".##.#", "#..#.", "#..#.", ".##.#"),
    "'": ("..#..", "..#..", ".#...", ".....", ".....", ".....", "....."),
    '(': ("...#.", "..#..", ".#...", ".#...", ".#...", "..#..", "...#."),
    ')': (".#...", "..#..", "...#.", "...#.", "...#.", "..#..", ".#..."),
    '*': (".....", "#.#.#", ".###.", "#####", ".###.", "#.#.#", "....."),
    '+': (".....", "..#..", "..#..", "#####", "..#..", "..#..", "....."),
    ',': (".....", ".....", ".....", ".....", ".....", "..#..", ".#..."),
    '-': (".....", ".....", ".....", "#####", ".....", ".....", "....."),
    '.': (".....", ".....", ".....", ".....", ".....", ".....", "..#.."),
    '/': ("....#", "....#", "...#.", "..#..", ".#...", "#....", "#...."),
    ':': (".....", "..#..", "..#..", ".....", "..#..", "..#..", "....."),
    ';': (".....", "..#..", "..#..", ".....", "..#..", "..#..", ".#..."),
    '<': ("....#", "...#.", "..#..", ".#...", "..#..", "...#.", "....#"),
    '=': (".....", ".....", "#####", ".....", "#####", ".....", "....."),
    '>': ("#....", ".#...", "..#..", "...#.", "..#..", ".#...", "#...."),
    '?': (".###.", "#...#", "....#", "...#.", "..#..", ".....", "..#.."),
    '@': (".###.", "#...#", "#.###", "#.#.#", "#.###", "#....", ".###."),
    '[': ("..##.", "..#..", "..#..", "..#..", "..#..", "..#..", "..##."),
    '\\': ("#....", "#....", ".#...", "..#..", "...#.", "....#", "....#"),
    ']': (".##..", "..#..", "..#..", "..#..", "..#..", "..#..", ".##.."),
    '^': ("..#..", ".#.#.", "#...#", ".....", ".....", ".....", "....."),
    '_': (".....", ".....", ".....", ".....", ".....", ".....", "#####"),
}
FONT5 = {k: ''.join(v) for k, v in FONT5_ROWS.items()}
for k, v in FONT5.items():
    assert len(v) == 35, (k, len(v))
CENTER_STEM = set("IT1Y!':.,;+()[]")


def glyph5(ch):
    s = FONT5[ch]
    return np.array([[1 if s[y * 5 + x] == '#' else 0 for x in range(5)] for y in range(7)], np.uint8)


def small_tile(ch, fg=3, sh=2, bg=1):
    """8x8: glyph at x1..5 y0..6, drop shadow +1/+1."""
    g = glyph5(ch)
    t = np.full((8, 8), bg, np.uint8)
    for y in range(7):
        for x in range(5):
            if g[y, x]:
                if t[y + 1, x + 2] != fg:
                    t[y + 1, x + 2] = sh
    for y in range(7):
        for x in range(5):
            if g[y, x]:
                t[y, x + 1] = fg
    return t


def big_cell(ch, fg=3, sh=2, bg=1):
    """8x16: 5x7 design widened to 7 px (stems doubled) and doubled vertically, drop shadow."""
    g = glyph5(ch)
    widths = [2, 1, 2, 1, 1] if ch in CENTER_STEM else [2, 1, 1, 1, 2]
    cols = []
    for x, w in enumerate(widths):
        cols += [x] * w
    wide = g[:, cols]                       # 7 x 7
    tall = np.repeat(wide, 2, axis=0)       # 14 x 7
    c = np.full((16, 8), bg, np.uint8)
    for y in range(14):
        for x in range(7):
            if tall[y, x] and x + 1 < 8:
                c[y + 2, x + 1] = sh
    for y in range(14):
        for x in range(7):
            if tall[y, x]:
                c[y + 1, x] = fg
    return c


# ------------------------------------------------------------------ frame tiles
def frame_tiles():
    T = {}

    def blank(v=0):
        return np.full((8, 8), v, np.uint8)
    t = blank(); t[3:5, :] = 2; t[5:, :] = 1; T['T'] = t
    t = blank(); t[3:5, :] = 2; t[:3, :] = 1; T['B'] = t
    t = blank(); t[:, 3:5] = 2; t[:, 5:] = 1; T['L'] = t
    t = blank(); t[:, 3:5] = 2; t[:, :3] = 1; T['R'] = t
    # rounded corner (radius ~4 px) top-left, others mirrored
    tl = blank()
    for y in range(8):
        for x in range(8):
            d = math.hypot(x - 7.5, y - 7.5)
            if 3.0 <= d <= 4.6 + 0.0 and x >= 3 and y >= 3:
                tl[y, x] = 2
            elif d < 3.0:
                tl[y, x] = 1
    tl[3:5, 6:] = 2
    tl[6:, 3:5] = 2
    T['TL'] = tl
    T['TR'] = tl[:, ::-1].copy()
    T['BL'] = tl[::-1, :].copy()
    T['BR'] = tl[::-1, ::-1].copy()
    t = blank(1); t[3:5, :] = 2; T['DIV'] = t
    t = blank(1); t[3:5, 3:] = 2; t[:, 3:5] = 2; t[:, :3] = 0; T['DIVL'] = t
    t = blank(1); t[3:5, :5] = 2; t[:, 3:5] = 2; t[:, 5:] = 0; T['DIVR'] = t
    al = blank(1)
    for y in range(7):
        w = 3 - abs(y - 3)
        al[y, 4 - w:5] = 3
    al[1:7, 5] = np.where(al[1:7, 4] == 3, 2, al[1:7, 5])
    T['ARROWL'] = al
    T['ARROWR'] = al[:, ::-1].copy()
    up = blank(1)
    for y in range(4):
        up[2 + y, 3 - y:4 + y + 1] = 3
    T['SCRUP'] = up
    T['SCRDN'] = up[::-1, :].copy()
    cu = blank(1)
    for y in range(7):
        w = 3 - abs(y - 3)
        cu[y, 2:3 + w] = 3
    T['CURSOR'] = cu
    return [T[n] for n in FRAME_NAMES]


# ------------------------------------------------------------------ helpers
def load(name):
    return Image.open(BMP / name).convert('RGBA')


def lab_img(rgb):
    return nes.srgb_to_lab(rgb.astype(np.float64))


def pal_rgb(p):
    return np.array([RGB[c] for c in p], np.float64)


def chr_bytes(tiles):
    out = bytearray()
    for t in tiles:
        out += nes.encode_tile(t)
    return bytes(out)


def render_nt(nt, attr, tiles, pals):
    """nametable preview: nt 30x32 tile ids, attr 15x16 palette ids, tiles dict id->8x8, pals 4x4."""
    img = np.zeros((240, 256, 3), np.uint8)
    for r in range(30):
        for c in range(32):
            p = pals[attr[r // 2, c // 2]]
            t = tiles.get(int(nt[r, c]))
            if t is None:
                continue
            img[r * 8:r * 8 + 8, c * 8:c * 8 + 8] = np.array([RGB[p[v]] for v in t.flatten()], np.uint8).reshape(8, 8, 3)
    return Image.fromarray(img)


def rle(data):
    """[n<0x80: n+1 literals] [0x80..0xFE: repeat next byte (n-0x7E) times] [0xFF end]"""
    out = bytearray()
    i = 0
    lit = bytearray()

    def flush():
        nonlocal lit
        while lit:
            chunk = lit[:128]
            out.append(len(chunk) - 1)
            out.extend(chunk)
            lit = lit[128:]
    while i < len(data):
        j = i
        while j < len(data) and data[j] == data[i] and j - i < 128:
            j += 1
        if j - i >= 3:
            flush()
            out.append(0x7E + (j - i))
            out.append(data[i])
            i = j
        else:
            lit.append(data[i])
            i += 1
    flush()
    out.append(0xFF)
    return bytes(out)


def unrle(b):
    out = bytearray()
    i = 0
    while b[i] != 0xFF:
        n = b[i]
        if n < 0x80:
            out += b[i + 1:i + 2 + n]
            i += 2 + n
        else:
            out += bytes([b[i + 1]]) * (n - 0x7E)
            i += 2
    return bytes(out)


def asm_bytes(data, per=16):
    lines = []
    for i in range(0, len(data), per):
        lines.append('        .byte ' + ','.join('$%02X' % b for b in data[i:i + per]))
    return '\n'.join(lines)


def asm_str(s):
    """ca65 string with quotes escaped as byte values"""
    parts = []
    cur = ''
    for ch in s:
        if ch == '"':
            if cur:
                parts.append('"%s"' % cur)
                cur = ''
            parts.append('$22')
        else:
            cur += ch
    if cur:
        parts.append('"%s"' % cur)
    return ','.join(parts) if parts else ''


# ------------------------------------------------------------------ space scene
def scene(seed=7, ring=True, logo=False):
    rng = np.random.RandomState(seed)
    H, W = 240, 256
    img = np.zeros((H, W, 3), np.float64)
    # galaxy band (top right, diagonal)
    gal = np.asarray(load('sky-galaxy-0.png').convert('RGB').resize((300, 75), Image.LANCZOS), np.float64)
    gim = Image.fromarray(gal.astype(np.uint8)).rotate(18, expand=True, resample=Image.BICUBIC)
    g = np.asarray(gim, np.float64) * 0.9
    gy, gx = -10, 40
    h, w = g.shape[:2]
    ys, xs = max(0, gy), max(0, gx)
    ye, xe = min(H, gy + h), min(W, gx + w)
    img[ys:ye, xs:xe] = np.maximum(img[ys:ye, xs:xe], g[ys - gy:ye - gy, xs - gx:xe - gx])
    # stars
    for _ in range(140):
        x, y = rng.randint(0, W), rng.randint(0, H)
        b = rng.choice([110, 170, 255], p=[.5, .3, .2])
        img[y, x] = np.maximum(img[y, x], [b, b, b])
    # planet Threshold (lower right)
    pl = np.asarray(load('planet-threshold-0.png').resize((150, 150), Image.LANCZOS), np.float64)
    px, py = 150, 150
    a = pl[..., 3:4] / 255
    sub = img[py:py + 150, px:px + 150]
    hh, ww = sub.shape[:2]
    img[py:py + hh, px:px + ww] = sub * (1 - a[:hh, :ww]) + pl[:hh, :ww, :3] * 0.9 * a[:hh, :ww]
    if ring:
        inner = np.asarray(load('ring-inner-0.png').convert('RGB'), np.float64)
        outer = np.asarray(load('ring-outer-0.png').convert('RGB'), np.float64)
        cx, cy, ra, rb = 120.0, 112.0, 200.0, 70.0
        ang = math.radians(-14)
        yy, xx = np.mgrid[0:H, 0:W].astype(np.float64)
        dx, dy = xx - cx, yy - cy
        u = dx * math.cos(ang) + dy * math.sin(ang)
        v = -dx * math.sin(ang) + dy * math.cos(ang)
        r = np.sqrt((u / ra) ** 2 + (v / rb) ** 2)
        th = np.arctan2(v / rb, u / ra)
        band = (r >= 1.0) & (r <= 1.085)
        t = (r - 1.0) / 0.085
        back = v < 0                       # far half: inner (habitable) surface visible
        ti = ((th / (2 * math.pi)) % 1.0 * inner.shape[1] * 3).astype(int) % inner.shape[1]
        tv = np.clip((t * (inner.shape[0] - 1)).astype(int), 0, inner.shape[0] - 1)
        col_in = inner[tv, ti] * 1.15
        to = ((th / (2 * math.pi)) % 1.0 * outer.shape[1] * 4).astype(int) % outer.shape[1]
        tov = np.clip((t * (outer.shape[0] - 1)).astype(int), 0, outer.shape[0] - 1)
        col_out = outer[tov, to] * 0.8 + np.array([10, 14, 24])
        col = np.where(back[..., None], col_in, col_out)
        # thin bright edge lines
        edge = band & ((t < 0.12) | (t > 0.88))
        col = np.where(edge[..., None], np.array([200, 220, 255.0]), col)
        # the front (near) half passes in front of the planet; the far half behind it
        img = np.where(band[..., None], col, img)
    return np.clip(img, 0, 255)


def paste_logo(img, x0, y0, width):
    lg = load('logo-0.png').crop((0, 0, 640, 252))
    s = width / 640
    lg = lg.resize((width, int(252 * s)), Image.LANCZOS)
    a = np.asarray(lg, np.float64)
    al = a[..., 3:4] / 255
    h, w = a.shape[:2]
    sub = img[y0:y0 + h, x0:x0 + w]
    img[y0:y0 + h, x0:x0 + w] = sub * (1 - al) + a[..., :3] * al
    return img


# ------------------------------------------------------------------ art -> BG tiles
def quant_block(lab, pal, dither):
    plab = nes.NES_LAB[pal]
    d = np.stack([nes.lab_dist(lab, p, 0.7) for p in plab], -1)
    order = np.argsort(d, -1)
    out = order[..., 0].copy()
    if dither:
        h, w = out.shape
        yy, xx = np.mgrid[0:h, 0:w]
        thr = nes.BAYER2[yy % 2, xx % 2]
        a, b = order[..., 0], order[..., 1]
        da = np.take_along_axis(d, a[..., None], -1)[..., 0]
        db = np.take_along_axis(d, b[..., None], -1)[..., 0]
        t = np.sqrt(da) / np.maximum(np.sqrt(da) + np.sqrt(db), 1e-6)
        out = np.where((t > 0.3) & (t * 1.4 > thr), b, a)
    return out.astype(np.uint8), float(np.take_along_axis(d, out[..., None].astype(int), -1).sum())


def best_free_pal(lab_blocks, fixed_pals, cand=None):
    """choose 3 colours (with black) minimising sum over blocks of min(fixed..., new)."""
    cand = cand or [u for u in nes.USABLE if u != 0x0F]
    pix = np.concatenate([b.reshape(-1, 3) for b in lab_blocks])
    owner = np.concatenate([np.full(b.shape[0] * b.shape[1], i) for i, b in enumerate(lab_blocks)])
    nb = len(lab_blocks)

    def cost_of(p):
        d = np.min(np.stack([nes.lab_dist(pix, nes.NES_LAB[c], 0.7) for c in p]), 0)
        return np.bincount(owner, d, minlength=nb)
    fixed_cost = np.min(np.stack([cost_of(p) for p in fixed_pals]), 0)
    dist = {c: nes.lab_dist(pix, nes.NES_LAB[c], 0.7) for c in cand + [0x0F]}
    pal = [0x0F, 0x00, 0x10, 0x30]
    best = None
    for _ in range(4):
        for slot in (1, 2, 3):
            for c in cand:
                if c in pal:
                    continue
                trial = pal[:]
                trial[slot] = c
                d = np.min(np.stack([dist[x] for x in trial]), 0)
                tot = np.minimum(fixed_cost, np.bincount(owner, d, minlength=nb)).sum()
                if best is None or tot < best:
                    best, pal = tot, trial
    return pal


def art_to_bank(img, block_pal, free_pals, fixed_tiles, free_slots, dither_blocks=None, budget=None, title='', protect=None):
    """img 240x256x3; block_pal 15x16: -1 = choose among free_pals, else fixed palette index;
    fixed_tiles {id: 8x8}; free_slots list of tile ids for art. Returns nt, attr, tiles dict."""
    lab = lab_img(img)
    pals = free_pals
    attr = np.zeros((15, 16), np.uint8)
    idx = np.zeros((240, 256), np.uint8)
    for br in range(15):
        for bc in range(16):
            blk = lab[br * 16:br * 16 + 16, bc * 16:bc * 16 + 16]
            choices = [block_pal[br, bc]] if block_pal[br, bc] >= 0 else [2, 3]
            best = None
            for pi in choices:
                q, e = quant_block(blk, pals[pi], dither_blocks is not None and dither_blocks[br, bc])
                if best is None or e < best[1]:
                    best = (q, e, pi)
            idx[br * 16:br * 16 + 16, bc * 16:bc * 16 + 16] = best[0]
            attr[br, bc] = best[2]
    # tiles
    cells = {}
    nt = np.zeros((30, 32), np.int32)
    keys = []
    for r in range(30):
        for c in range(32):
            t = idx[r * 8:r * 8 + 8, c * 8:c * 8 + 8]
            k = t.tobytes()
            if k not in cells:
                cells[k] = t.copy()
                keys.append(k)
            nt[r, c] = keys.index(k) if False else -1
    # map fixed tiles first (exact matches)
    fixed_by_key = {t.tobytes(): i for i, t in fixed_tiles.items()}
    uniq = [k for k in keys if k not in fixed_by_key]
    counts = {}
    for r in range(30):
        for c in range(32):
            k = idx[r * 8:r * 8 + 8, c * 8:c * 8 + 8].tobytes()
            counts[k] = counts.get(k, 0) + 1
    budget = min(budget or len(free_slots), len(free_slots))
    # greedy merge of rare tiles into their nearest neighbour until the budget fits
    reps = {k: k for k in uniq}
    arr = {k: np.frombuffer(k, np.uint8).reshape(8, 8) for k in keys}
    alive = sorted(uniq, key=lambda k: -counts[k])
    pool = alive[:]
    targets = [np.frombuffer(k, np.uint8) for k in fixed_by_key]
    keep = set()
    if protect is not None:
        for r in range(30):
            for c in range(32):
                if protect[r // 2, c // 2]:
                    keep.add(idx[r * 8:r * 8 + 8, c * 8:c * 8 + 8].tobytes())
    while len(pool) > budget:
        victim = min((k for k in pool if k not in keep), key=lambda k: counts[k])
        pool.remove(victim)
        v = arr[victim].astype(np.int16)
        cand = pool + list(fixed_by_key)
        dists = [(np.abs(arr[k].astype(np.int16) - v).sum() if k in arr else np.abs(np.frombuffer(k, np.uint8).reshape(8, 8).astype(np.int16) - v).sum(), k) for k in cand]
        dists.sort(key=lambda x: x[0])
        tgt = dists[0][1]
        for k, r_ in reps.items():
            if r_ == victim:
                reps[k] = tgt
        if tgt in counts:
            counts[tgt] += counts[victim]
    slot_of = dict(fixed_by_key)
    for i, k in enumerate(pool):
        slot_of[k] = free_slots[i]
    for r in range(30):
        for c in range(32):
            k = idx[r * 8:r * 8 + 8, c * 8:c * 8 + 8].tobytes()
            k = reps.get(k, k)
            nt[r, c] = slot_of[k]
    tiles = dict(fixed_tiles)
    for k in pool:
        tiles[slot_of[k]] = np.frombuffer(k, np.uint8).reshape(8, 8).copy()
    print(f'  {title}: {len(uniq)} unique art tiles -> {len(pool)} (budget {budget})')
    return nt, attr, tiles


def attr_bytes(attr):
    out = bytearray(64)
    for ar in range(8):
        for ac in range(8):
            v = 0
            for sub, (dr, dc) in enumerate(((0, 0), (0, 1), (1, 0), (1, 1))):
                r, c = ar * 2 + dr, ac * 2 + dc
                p = attr[r, c] if r < 15 else 0
                v |= p << (sub * 2)
            out[ar * 8 + ac] = v
    return out


# ------------------------------------------------------------------ fonts/frames as tile dicts
def base_tiles(big_needed=None, small_needed=None):
    t = {0: np.zeros((8, 8), np.uint8), 1: np.full((8, 8), 1, np.uint8),
         2: np.full((8, 8), 2, np.uint8), 3: np.full((8, 8), 3, np.uint8)}
    for i, ft in enumerate(frame_tiles()):
        t[4 + i] = ft
    for code in range(32, 96):
        if small_needed is None or chr(code) in small_needed:
            t[code] = small_tile(chr(code))
    for g, ch in enumerate(BIG_CHARS):
        if big_needed is not None and ch not in big_needed and ch != ' ':
            continue
        c = big_cell(ch)
        t[BIG_BASE + 2 * g] = c[:8]
        t[BIG_BASE + 2 * g + 1] = c[8:]
    return t


def bank_bytes(tiles):
    out = bytearray(4096)
    for i, t in tiles.items():
        out[i * 16:i * 16 + 16] = nes.encode_tile(t)
    return bytes(out)


# ------------------------------------------------------------------ title / menu banks
TITLE_SMALL = ["SELECT", "BACK"]
TITLE_BIG = "CAMPAIGN MULTIPLAYER SETTINGS GAME DEMOS PRESS START"


def ring_scene(seed, cx, cy, ra, rb, rot, thick, nstars=70, planet=None, dim=1.0):
    rng = np.random.RandomState(seed)
    H, W = 240, 256
    img = np.zeros((H, W, 3), np.float64)
    for _ in range(nstars):
        x, y = rng.randint(0, W), rng.randint(0, H)
        b = [150, 255][rng.randint(0, 2)]
        img[y, x] = [b, b, b]
    if planet:
        px, py, pr = planet
        pl = np.asarray(load('planet-threshold-0.png').resize((pr * 2, pr * 2), Image.LANCZOS), np.float64)
        a = pl[..., 3:4] / 255
        y0, x0 = py - pr, px - pr
        ys, xs = max(0, y0), max(0, x0)
        ye, xe = min(H, y0 + 2 * pr), min(W, x0 + 2 * pr)
        sub = pl[ys - y0:ye - y0, xs - x0:xe - x0]
        al = a[ys - y0:ye - y0, xs - x0:xe - x0]
        img[ys:ye, xs:xe] = img[ys:ye, xs:xe] * (1 - al) + sub[..., :3] * al
    inner = np.asarray(load('ring-inner-0.png').convert('L'), np.float64)
    ang = math.radians(rot)
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float64)
    dx, dy = xx - cx, yy - cy
    u = dx * math.cos(ang) + dy * math.sin(ang)
    v = -dx * math.sin(ang) + dy * math.cos(ang)
    r = np.sqrt((u / ra) ** 2 + (v / rb) ** 2)
    th = np.arctan2(v / rb, u / ra)
    band = (r >= 1.0) & (r <= 1.0 + thick)
    t = (r - 1.0) / thick
    tex = inner[np.clip((t * 127).astype(int), 0, 127), ((th / (2 * math.pi)) % 1.0 * 2047 * 2).astype(int) % 2048] / 255
    back = v < 0
    sky = np.array([40, 110, 230.0])[None, None] * (1 - tex[..., None]) + np.array([235, 245, 255.0]) * tex[..., None]
    metal = np.array([70, 80, 105.0])[None, None] + 40 * tex[..., None]
    col = np.where(back[..., None], sky, metal)
    edge = (t < 0.18) | (t > 0.82)
    col = np.where((band & edge)[..., None], np.where(back[..., None], np.array([120, 170, 255.0]), np.array([150, 160, 190.0])), col)
    img = np.where(band[..., None], col * dim, img)
    return np.clip(img, 0, 255)


def paste_logo_letters(img, cx, y0, width):
    lg = load('logo-0.png').crop((50, 90, 596, 176))
    s = width / lg.width
    lg = lg.resize((width, max(1, round(lg.height * s))), Image.LANCZOS)
    a = np.asarray(lg, np.float64)
    al = a[..., 3:4] / 255
    h, w = a.shape[:2]
    x0 = cx - w // 2
    img[y0:y0 + h, x0:x0 + w] = img[y0:y0 + h, x0:x0 + w] * (1 - al) + a[..., :3] * al
    return img, (x0, y0, w, h)


def build_title():
    needed = set(TITLE_BIG)
    fixed = base_tiles(needed, small_needed=set(''.join(TITLE_SMALL)) | {' '})
    free = [i for i in range(256) if i not in fixed]
    img = ring_scene(7, 128, 150, 230, 84, -10, 0.09, 70, planet=(214, 128, 40))
    img, (lx, ly, lw, lh) = paste_logo_letters(img, 128, 18, 192)
    block_pal = np.full((15, 16), -1, np.int16)
    protect = np.zeros((15, 16), bool)
    for br in range(ly // 16, (ly + lh + 15) // 16):
        for bc in range(lx // 16, (lx + lw + 15) // 16):
            block_pal[br, bc] = 2
            protect[br, bc] = True
    # menu items (rows 13-22, cols 4-17): text palette; keep the area dark
    img[96:192, 24:152] *= 0.0
    block_pal[6:12, 1:10] = 0
    pal2 = [0x0F, 0x01, 0x21, 0x30]
    lab = lab_img(img)
    free_blocks = [lab[r * 16:r * 16 + 16, c * 16:c * 16 + 16] for r in range(15) for c in range(16) if block_pal[r, c] < 0]
    pal3 = best_free_pal(free_blocks, [pal2])
    pals = [PAL_TEXT, PAL_SEL_MAIN, pal2, pal3]
    nt, attr, tiles = art_to_bank(img, block_pal, pals, fixed, free, title='title bank', protect=protect)
    return nt, attr, tiles, pals


def build_menu():
    fixed = base_tiles()
    free = [i for i in range(256) if i not in fixed]
    img = ring_scene(11, 128, 120, 250, 128, -8, 0.06, 90, dim=0.85)
    block_pal = np.full((15, 16), -1, np.int16)
    block_pal[1, :] = 0                       # header row (rows 2-3)
    block_pal[2:13, :] = 2                    # panels (covered at run time)
    block_pal[13, :] = 2                      # button legend row
    img[32:208, 8:248] = 0                    # panel interiors
    img[16:32] = np.where(img[16:32].max(-1, keepdims=True) > 200, img[16:32], 0)   # header: stars only
    lab = lab_img(img)
    free_blocks = [lab[r * 16:r * 16 + 16, c * 16:c * 16 + 16] for r in range(15) for c in range(16) if block_pal[r, c] < 0]
    pal3 = best_free_pal(free_blocks, [PAL_BODY])
    pals = [PAL_TEXT, PAL_SEL, PAL_BODY, pal3]
    nt, attr, tiles = art_to_bank(img, block_pal, pals, fixed, free, title='menu bank')
    return nt, attr, tiles, pals


# ------------------------------------------------------------------ sprite pictures (previews, icons)
def picture_record(rgba, name):
    """rgba 52x64 (h x w) -> (1 KB CHR page, 9 palette bytes, 32 cell palette ids ($FF empty))."""
    H, W = 64, 64
    canvas = np.zeros((H, W, 4), np.float64)
    h = rgba.shape[0]
    y0 = (H - h) // 2
    canvas[y0:y0 + h] = rgba
    rgb = canvas[..., :3]
    alpha = canvas[..., 3] > 127
    lab = lab_img(rgb)
    cells = []
    for c in range(32):
        cy, cx = (c // 8) * 16, (c % 8) * 8
        cells.append((lab[cy:cy + 16, cx:cx + 8].reshape(-1, 3), alpha[cy:cy + 16, cx:cx + 8].reshape(-1)))
    cand = [u for u in nes.USABLE if u != 0x0F]
    allpix = np.concatenate([c[0][c[1]] for c in cells]) if alpha.any() else np.zeros((1, 3))
    owner = np.concatenate([np.full(int(c[1].sum()), i) for i, c in enumerate(cells)])
    dist = {u: nes.lab_dist(allpix, nes.NES_LAB[u], 0.8) for u in cand + [0x0F]}
    blk = dist[0x0F]

    def pal_cost(p):
        d = np.minimum(blk, np.minimum(np.minimum(dist[p[0]], dist[p[1]]), dist[p[2]]))
        return np.bincount(owner, d, minlength=32)
    # seed palettes from luminance terciles of different hue groups
    pals = [[0x00, 0x10, 0x30], [0x01, 0x11, 0x21], [0x07, 0x17, 0x27]]
    best = np.min(np.stack([pal_cost(p) for p in pals]), 0).sum()
    for _ in range(3):
        improved = False
        for pi in range(3):
            for slot in range(3):
                for u in cand:
                    if u in pals[pi]:
                        continue
                    old = pals[pi][slot]
                    pals[pi][slot] = u
                    c = np.min(np.stack([pal_cost(p) for p in pals]), 0).sum()
                    if c < best - 1e-6:
                        best = c
                        improved = True
                    else:
                        pals[pi][slot] = old
        if not improved:
            break
    for p in pals:
        p.sort(key=lambda u: nes.NES_LAB[u][0])
    costs = np.stack([pal_cost(p) for p in pals])
    cellpal = costs.argmin(0)
    page = bytearray(1024)
    cp = []
    for c in range(32):
        cy, cx = (c // 8) * 16, (c % 8) * 8
        a = alpha[cy:cy + 16, cx:cx + 8]
        if not a.any():
            cp.append(0xFF)
            continue
        p = pals[cellpal[c]]
        full = [0x0F] + p
        q, _ = quant_block(lab[cy:cy + 16, cx:cx + 8], full, True)
        q = np.where(a, q, 0)
        page[c * 32:c * 32 + 16] = nes.encode_tile(q[:8])
        page[c * 32 + 16:c * 32 + 32] = nes.encode_tile(q[8:])
        cp.append(int(cellpal[c]))
    palbytes = [u for p in pals for u in p]
    return bytes(page), palbytes, cp


def render_picture(page, palbytes, cp):
    img = np.zeros((64, 64, 3), np.uint8)
    for c in range(32):
        if cp[c] == 0xFF:
            continue
        p = [0x0F] + palbytes[cp[c] * 3:cp[c] * 3 + 3]
        for half in range(2):
            t = nes.decode_tile(page[c * 32 + half * 16:c * 32 + half * 16 + 16])
            cy, cx = (c // 8) * 16 + half * 8, (c % 8) * 8
            img[cy:cy + 8, cx:cx + 8] = np.array([RGB[p[v]] for v in t.flatten()], np.uint8).reshape(8, 8, 3)
    return Image.fromarray(img)


# map id (contract order) -> source frame
XBOX_FRAME = {0: 0, 1: 1, 2: 2, 3: 3, 4: 4, 5: 5, 6: 6, 7: 7, 8: 8, 9: 11, 10: 9, 11: 10, 12: 12}
PC_FRAME = {13: 15, 14: 14, 15: 18, 16: 13, 17: 16, 18: 17}


def build_previews():
    pages, recs, shots = [], [], []
    for m in range(19):
        src = (f'mp-map-grafix-{XBOX_FRAME[m]}.png' if m in XBOX_FRAME else f'pc-mp-map-grafix-{PC_FRAME[m]}.png')
        im = load(src).crop((0, 0, 140, 114)).resize((64, 52), Image.LANCZOS)
        a = np.asarray(im, np.float64)
        a[..., 3] = 255
        page, pb, cp = picture_record(a, src)
        pages.append(page)
        recs.append((pb, cp))
        shots.append(render_picture(page, pb, cp))
    return pages, recs, shots


GT_FRAME = [2, 0, 3, 1, 4]          # engine type order Slayer, CTF, Oddball, KOTH, Race -> grafix frame


def build_icons():
    pages, recs, shots = [], [], []
    for t in range(5):
        im = load(f'game-type-grafix-{GT_FRAME[t]}.png').crop((0, 0, 140, 114)).resize((64, 52), Image.LANCZOS)
        a = np.asarray(im, np.float64)
        a[..., 3] = 255
        page, pb, cp = picture_record(a, 'icon')
        pages.append(page)
        recs.append((pb, cp))
        shots.append(render_picture(page, pb, cp))
    return pages, recs, shots


def build_ui_sprites():
    """R3 page: cell 0 A button, 1 B button, 2 START, 3 Y? (unused)"""
    page = bytearray(1024)

    def circle(fill, letter):
        c = np.zeros((16, 8), np.uint8)
        for y in range(8):
            for x in range(8):
                if math.hypot(x - 3.5, y - 3.5) <= 3.9:
                    c[y, x] = fill
        g = glyph5(letter)
        for y in range(7):
            for x in range(5):
                if g[y, x] and 0 <= y < 8:
                    c[y if y < 7 else 6, x + 1] = 3
        # squeeze letter into 6 rows: drop row 3 duplicate look acceptable
        return c

    def put(cell, arr):
        page[cell * 32:cell * 32 + 16] = nes.encode_tile(arr[:8])
        page[cell * 32 + 16:cell * 32 + 32] = nes.encode_tile(arr[8:])
    a = circle(1, 'A')
    b = circle(2, 'B')
    put(0, a)
    put(1, b)
    st = np.zeros((16, 8), np.uint8)
    st[1:7, 0:8] = 3
    st[2:6, 1:7] = 0
    put(2, st)
    return bytes(page)


# ------------------------------------------------------------------ HUD bank
def hud_bank():
    """returns (4 KB, equates list[(name, value)], tiles dict)"""
    T = {}
    eq = []

    def blank(v=0):
        return np.zeros((8, 8), np.uint8) + v

    def art(rows, mapping={'.': 0, '1': 1, '2': 2, '3': 3, '#': 3, '+': 2, '-': 1}):
        return np.array([[mapping[ch] for ch in r] for r in rows], np.uint8)
    T[0] = blank(); T[1] = blank(1); T[2] = blank(2); T[3] = blank(3)
    for code in range(32, 96):
        T[code] = small_tile(chr(code), fg=3, sh=1, bg=0)

    def set_(name, code, tile):
        assert code not in T, (name, code)
        T[code] = tile
        eq.append((name, code))
    # shield bar: frame c2 rows 1 and 6, fill rows 2-5 (c3 top half, c2 lower), empty c1
    def bar_fill(n, flash=False, style='shield'):
        t = blank()
        t[1, :] = 2
        t[6, :] = 2
        t[2:6, :] = 1
        if style == 'shield':
            t[2:4, :n] = 3
            t[4:6, :n] = 2 if not flash else 3
        elif style == 'battery':
            for x in range(n):
                t[2:6, x] = 3 if x % 2 == 0 else 2
        elif style == 'heat':
            for x in range(n):
                for y in range(2, 6):
                    t[y, x] = 3 if (x + y) % 3 == 0 else 2
        if flash:
            t[1, :] = 3
            t[6, :] = 3
        return t

    def cap(left, flash=False):
        t = blank()
        col = 3 if flash else 2
        t[1, 2:] = col
        t[6, 2:] = col
        t[1:7, 1] = col
        t[2:6, 2:] = 1
        t[0, :] = 0
        return t if left else t[:, ::-1].copy()
    set_('TILE_SHIELD_L', 4, cap(True))
    set_('TILE_SHIELD_R', 5, cap(False))
    for n in range(9):
        set_(f'TILE_SHIELD_{n}', 6 + n, bar_fill(n))
    set_('TILE_SHIELD_FL', 15, cap(True, True))
    set_('TILE_SHIELD_FR', 16, cap(False, True))
    for n in range(5):
        set_(f'TILE_SHIELD_F{n}', 17 + n, bar_fill(n, True))

    # health: two segments per tile (3 px wide, 1 px gap), CE segmented health
    def hp(nfull, crit=False):
        t = blank()
        for s in range(2):
            x0 = s * 4
            full = s < nfull
            col = 3 if crit and full else (2 if full else 1)
            t[2:6, x0:x0 + 3] = col
            if full and not crit:
                t[2, x0:x0 + 3] = 3
        return t
    hl = blank(); hl[1:7, 2] = 2; hl[1, 2:] = 2; hl[6, 2:] = 2; hl[1, :2] = 0; hl[6, :2] = 0
    hl = np.where(hl == 2, 2, 0).astype(np.uint8)
    hl[1, 3:] = 0; hl[6, 3:] = 0; hl[1, 2] = 2; hl[6, 2] = 2
    set_('TILE_HEALTH_L', 22, hl)
    set_('TILE_HEALTH_R', 23, hl[:, ::-1].copy())
    for n in range(3):
        set_(f'TILE_HEALTH_{n}', 24 + n, hp(n))
    set_('TILE_HEALTH_C0', 27, hp(0, True) * 0 + np.where(hp(0) == 1, 3, 0).astype(np.uint8))
    set_('TILE_HEALTH_C1', 28, hp(1, True))
    set_('TILE_ICON_SHIELD', 29, art(["...33...", "..33....", ".33.....", "333333..", "...333..", "...33...", "..33....", ".3......"]))
    set_('TILE_ICON_HEALTH', 30, art(["..2222..", "..2332..", "222332222"[:8], "23333332", "23333332", "22233222", "..2332..", "..2222.."]))
    set_('TILE_ICON_BATTERY', 31, art(["........", ".222222.", "23333332", "23333332", "23333333", "23333332", ".222222.", "........"]))

    # big ammo digits (8x16, CE italic segment style): code 96+2d (top), 97+2d (bottom)
    SEG = {0: 'abcdef', 1: 'bc', 2: 'abged', 3: 'abgcd', 4: 'fgbc', 5: 'afgcd', 6: 'afgedc', 7: 'abc', 8: 'abcdefg', 9: 'abcdfg'}

    def digit(d):
        c = np.zeros((16, 8), np.uint8)
        s = SEG[d]

        def h(y, x0, x1):
            c[y:y + 2, x0:x1] = 3
        def v(y0, y1, x):
            c[y0:y1, x:x + 2] = 3
        # italic: top half shifted right by 1
        if 'a' in s: h(1, 2, 7)
        if 'b' in s: v(2, 7, 6)
        if 'f' in s: v(2, 7, 1)
        if 'g' in s: h(7, 1, 7)
        if 'c' in s: v(9, 14, 5)
        if 'e' in s: v(9, 14, 0)
        if 'd' in s: h(14, 1, 6)
        # blue edge on the right/bottom of every lit pixel
        e = c.copy()
        for y in range(16):
            for x in range(8):
                if c[y, x] == 3:
                    if x + 1 < 8 and c[y, x + 1] == 0:
                        e[y, x + 1] = 1
        return e
    for d in range(10):
        dc = digit(d)
        set_(f'TILE_DIGIT_BIG_{d}', 96 + 2 * d, dc[:8])
        T[97 + 2 * d] = dc[8:]
        eq.append((f'TILE_DIGIT_BIG_{d}_LO', 97 + 2 * d))

    code = 116
    # magazine meters
    def ticks(n, per, draw_one):
        t = blank()
        w = 8 // per
        for i in range(per):
            draw_one(t, i * w, i < n)
        return t

    def ar_tick(t, x, full):
        t[2:7, x] = 3 if full else 1
        t[1, x + 1] = 3 if full else 1
        t[2:6, x + 1] = 2 if full else 0
    for n in range(5):
        set_(f'TILE_AR_{n}', code, ticks(n, 4, ar_tick)); code += 1

    def pistol_round(t, x, full):
        col = 3 if full else 1
        t[1, x + 1:x + 3] = col if full else 1
        t[2:7, x + 1:x + 3] = col
        t[1, x + 1] = 2 if full else 1
    for n in range(3):
        set_(f'TILE_PISTOL_{n}', code, ticks(n, 2, pistol_round)); code += 1
    sn_full = art(["...3....", "..333...", "..333...", "..323...", "..323...", "..333...", "..222...", "..222..."])
    set_('TILE_SNIPER_0', code, np.where(sn_full > 0, 1, 0).astype(np.uint8)); code += 1
    set_('TILE_SNIPER_1', code, sn_full); code += 1

    def shell(t, x, full):
        col = 3 if full else 1
        t[1:5, x + 1:x + 3] = 2 if full else 1
        t[5:7, x + 1:x + 3] = col
    for n in range(3):
        set_(f'TILE_SHOTGUN_{n}', code, ticks(n, 2, shell)); code += 1
    rk = art(["...3....", "..333...", "..323...", "..323...", "..323...", ".33333..", ".3.3.3..", "........"])
    set_('TILE_ROCKET_0', code, np.where(rk > 0, 1, 0).astype(np.uint8)); code += 1
    set_('TILE_ROCKET_1', code, rk); code += 1

    def needle(t, x, full):
        col = 3 if full else 1
        t[1, x + 1] = col
        t[2:5, x] = 2 if full else 1
        t[2:7, x + 1] = col
    for n in range(5):
        set_(f'TILE_NEEDLER_{n}', code, ticks(n, 4, needle)); code += 1

    def rod(t, x, full):
        col = 3 if full else 1
        t[1:7, x + 1:x + 3] = col
        t[3, x + 1:x + 3] = 2 if full else 1
    for n in range(3):
        set_(f'TILE_FUELROD_{n}', code, ticks(n, 2, rod)); code += 1
    for n in range(9):
        set_(f'TILE_BATTERY_{n}', code, bar_fill(n, style='battery')); code += 1
    for n in range(9):
        set_(f'TILE_HEAT_{n}', code, bar_fill(n, style='heat')); code += 1
    set_('TILE_FRAG', code, art(["...22...", "..2332..", ".233332.", ".233332.", ".233332.", ".233332.", "..2332..", "...22..."])); code += 1
    set_('TILE_PLASMA_GREN', code, art(["..2..2..", "...22...", ".233332.", "23333332", "23333332", ".233332.", "..2222..", "........"])); code += 1

    # weapon icons from the CE pickup-message icons (outline style)
    big_icons, small_icons = weapon_icons()
    WNAMES = ['AR', 'PISTOL', 'SNIPER', 'ROCKET', 'SHOTGUN', 'PPISTOL', 'PRIFLE', 'NEEDLER', 'FLAME', 'FUELROD']
    for w in range(10):
        ic = big_icons[w]
        base = code
        for r in range(2):
            for c in range(3):
                T[code] = ic[r * 8:r * 8 + 8, c * 8:c * 8 + 8].copy()
                code += 1
        eq.append((f'TILE_WICON_{WNAMES[w]}', base))
    eq.append(('TILE_WICON_BASE', eq[-10][1]))
    for w in range(10):
        ic = small_icons[w]
        base = code
        for c in range(2):
            T[code] = ic[:, c * 8:c * 8 + 8].copy()
            code += 1
        eq.append((f'TILE_WICON_SM_{WNAMES[w]}', base))
    eq.append(('TILE_WICON_SM_BASE', eq[-10][1]))
    # motion tracker (4x2 tiles, 32x16 flattened ring) + blips
    tr = np.zeros((16, 32), np.uint8)
    for y in range(16):
        for x in range(32):
            d = math.hypot((x - 15.5) / 15.5, (y - 15.5) / 15.0)
            if 0.88 <= d <= 1.0:
                tr[y, x] = 2
            elif d < 0.88:
                tr[y, x] = 1 if (x + y) % 2 == 0 and d > 0.55 else 0
            if abs(x - 15.5) < 1 and y > 9:
                tr[y, x] = 2
            if abs(y - 15) < 1 and 0.2 < abs(x - 15.5) / 15.5 < 0.88:
                tr[y, x] = 1
    tr[13:16, 15:17] = 3
    base = code
    for r in range(2):
        for c in range(4):
            T[code] = tr[r * 8:r * 8 + 8, c * 8:c * 8 + 8].copy()
            code += 1
    eq.append(('TILE_TRACKER', base))
    for q, (by, bx) in enumerate(((2, 2), (2, 5), (5, 2), (5, 5))):
        t = blank()
        t[by - 1:by + 1, bx - 1:bx + 1] = 3
        t[by - 1, bx - 1] = 2
        set_(f'TILE_BLIP_{q}', code, t); code += 1
    set_('TILE_FLAG', code, art([".3......", ".3333...", ".33333..", ".3333...", ".3......", ".3......", ".3......", "222....."])); code += 1
    set_('TILE_BALL', code, art(["..3333..", ".333333.", ".3..3.3.", ".333333.", "..3333..", "..3.3...", "..3333..", "........"])); code += 1
    set_('TILE_HILL', code, art(["3..3..3.", "33.3.33.", "3333333.", ".33333..", "..222...", ".22222..", "2222222.", "........"])); code += 1
    set_('TILE_RACE', code, art([".3......", ".3+3+3..", ".33+3+..", ".3+3+3..", ".3......", ".3......", ".3......", "222....."])); code += 1
    set_('TILE_TIMER', code, art(["..2222..", ".2.3..2.", "2..3...2", "2..333.2", "2......2", ".2....2.", "..2222..", "........"])); code += 1
    assert code <= 256, code
    for i in range(256):
        T.setdefault(i, blank())
    # the art above is drawn with 1 = dark, 2 = blue; the engine palette has 1 = Halo blue, 2 = dark
    swap = np.array([0, 2, 1, 3], np.uint8)
    for i in range(4, 256):
        T[i] = swap[T[i]]
    return bank_bytes(T), eq, T


def outline_icon(img_rgba, box, size):
    """CE outline weapon art -> NES icon: interior c1, outline/detail c3, edge c2."""
    w, h = size
    crop = img_rgba.crop(box)
    a = np.asarray(crop, np.float64)[..., 3] / 255 * (np.asarray(crop.convert('L'), np.float64) / 255)
    line = a > 0.2
    line = np.pad(line, 4)
    H, W = line.shape

    def morph(m, r, fn):
        out = m.copy()
        for dy in range(-r, r + 1):
            for dx in range(-r, r + 1):
                out = fn(out, np.roll(np.roll(m, dy, 0), dx, 1))
        return out
    closed = morph(line, 2, np.logical_or)
    ext = np.zeros_like(line)
    stack = [(y, x) for y in range(H) for x in (0, W - 1)] + [(y, x) for x in range(W) for y in (0, H - 1)]
    while stack:
        y, x = stack.pop()
        if 0 <= y < H and 0 <= x < W and not ext[y, x] and not closed[y, x]:
            ext[y, x] = True
            stack += [(y + 1, x), (y - 1, x), (y, x + 1), (y, x - 1)]
    inside = morph(~ext, 2, np.logical_and) | line
    inside = inside.astype(np.float64)
    s = min(w / W, h / H)
    nw, nh = max(1, round(W * s)), max(1, round(H * s))
    ins = np.asarray(Image.fromarray((inside * 255).astype(np.uint8)).resize((nw, nh), Image.BOX), np.float64) / 255
    lin = np.asarray(Image.fromarray((line * 255).astype(np.uint8)).resize((nw, nh), Image.BOX), np.float64) / 255
    out = np.zeros((h, w), np.uint8)
    oy, ox = (h - nh) // 2, (w - nw) // 2
    m = ins > 0.35
    sub = np.zeros((nh, nw), np.uint8)
    sub[m] = 2
    # silhouette edge -> bright
    for y in range(nh):
        for x in range(nw):
            if m[y, x]:
                edge = any(not (0 <= y + dy < nh and 0 <= x + dx < nw and m[y + dy, x + dx]) for dy, dx in ((1, 0), (-1, 0), (0, 1), (0, -1)))
                if edge:
                    sub[y, x] = 3
                elif lin[y, x] > 0.45:
                    sub[y, x] = 1
    out[oy:oy + nh, ox:ox + nw] = sub
    return out


FUELROD = ["........................",
           "........................",
           "..##################....",
           ".#++++++++++++++++++#...",
           "#+++++++++++++++++++##..",
           "#++++++++++++++++++++###",
           ".#+++++++++++++++++++#..",
           "..###########++++####...",
           "............#++#........",
           "...........#++#.........",
           "...........####.........",
           "........................",
           "........................",
           "........................",
           "........................",
           "........................"]


def weapon_icons():
    sheets = [load(f'mp-msg-icons-{i}.png') for i in range(4)]
    boxes = {0: (1, (1, 83, 81, 114)), 1: (0, (37, 1, 73, 39)), 2: (0, (1, 103, 121, 127)),
             3: (0, (1, 41, 99, 71)), 4: (2, (1, 93, 111, 116)), 5: (0, (75, 1, 121, 38)),
             6: (1, (37, 43, 101, 80)), 7: (2, (1, 1, 61, 55)), 8: (1, (1, 1, 94, 41))}
    big, small = [], []
    for w in range(10):
        if w in boxes:
            s, b = boxes[w]
            big.append(outline_icon(sheets[s], b, (24, 16)))
            small.append(outline_icon(sheets[s], b, (16, 8)))
        else:
            arr = np.array([[{'.': 0, '#': 3, '+': 2}[ch] for ch in r] for r in FUELROD], np.uint8)
            big.append(arr)
            sm = np.asarray(Image.fromarray((arr > 0).astype(np.uint8) * 255).resize((16, 8), Image.BOX), np.float64) > 100
            s2 = np.where(sm, 2, 0).astype(np.uint8)
            s2[0, :] = np.where(sm[0], 3, 0)
            small.append(s2)
    return big, small


# ------------------------------------------------------------------ text (CE strings)
STR = None


def S(tag, i):
    return STR[tag][i]


def clean(s):
    s = s.replace('\r\n', ' ').replace('\n', ' ').replace('’', "'").replace('�', "'")
    s = re.sub(r'\s+', ' ', s).strip().upper()
    s = s.replace('"', "'")
    return ''.join(ch if 32 <= ord(ch) < 96 else '?' for ch in s)


def wrap(s, width, maxlines=None, name=''):
    words = []
    for w in s.split(' '):
        while len(w) > width and '-' in w[:width]:      # break long hyphenated words
            cut = w[:width].rindex('-') + 1
            words.append(w[:cut])
            w = w[cut:]
        words.append(w)
    lines, cur = [], ''
    for w in words:
        if not cur:
            cur = w
        elif len(cur) + 1 + len(w) <= width:
            cur += ' ' + w
        else:
            lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    if maxlines and len(lines) > maxlines:
        print(f'  note: {name} wrapped to {len(lines)} lines, trimmed to {maxlines}')
        lines = lines[:maxlines]
        if not lines[-1].endswith('.'):
            lines[-1] = lines[-1][:width - 1].rstrip() + '.'
    for ln in lines:
        assert len(ln) <= width, ln
    return lines


def lines_bytes(lines):
    """text block: lines joined by $0A, terminated by 0"""
    return '\n'.join(lines)


SL = r'ui\shell\main_menu\settings_select\multiplayer_setup'
PO = SL + r'\player_options_edit'
IO = SL + r'\item_options_edit'
IN = SL + r'\indicator_options_edit'
PE = SL + r'\playlist_edit'
AC = r'ui\shell\main_menu\settings_select\player_setup\player_profile_edit\advanced_controls'

SCORES = {0: [5, 10, 15, 25, 50], 1: [1, 3, 5, 10, 15], 2: [1, 2, 5, 10, 15], 3: [1, 2, 5, 10, 15], 4: [1, 3, 5, 10, 15, 25]}
TIMES = [0, 5, 10, 15, 20, 30, 45, 60]

# variant record layout (bytes)
VREC = ['NAME'] * 12 + ['TYPE', 'TEAMS', 'SCORE', 'TIME', 'LIVES', 'HEALTH', 'SHIELDS', 'RESPAWN', 'GROWTH',
                        'INVIS', 'WEAPONS', 'INFGREN', 'EQUIP', 'OBJIND', 'RADAR', 'OPT1', 'OPT2', 'RSV']
V = {n: i for i, n in enumerate(VREC) if n != 'NAME'}
V['NAME'] = 0
VREC_SIZE = len(VREC)
P = {'NAME': 0, 'CONTROLS': 10, 'SENS': 11}
PREC_SIZE = 12


def yesno(tag_vals=None):
    return ['YES', 'NO']


def option_pages():
    """returns {page: [(kind, field, label, values, captions)]}; kind 0 variant, 1 profile, 2 action"""
    cs = lambda tag, idxs: [clean(S(tag, i)) for i in idxs]
    tl = [clean('There is no time limit; the game ends when the score is reached.')] + \
         [clean(f'The game ends after {t} minutes, even if nobody has reached the score.') for t in TIMES[1:]]
    tvals = ['NONE'] + [f'{t} MIN' for t in TIMES[1:]]
    pages = {}
    pages['SLAYER'] = [
        (0, 'SCORE', 'KILLS TO WIN:', [str(v) for v in SCORES[0]], cs(PE + r'\slayer_edit\cap_slayer', range(6, 11))),
        (0, 'TEAMS', 'TEAM PLAY:', ['YES', 'NO'], cs(PE + r'\slayer_edit\cap_slayer', [11, 12])),
        (0, 'OPT1', 'KILL IN ORDER:', ['YES', 'NO'], cs(PE + r'\slayer_edit\cap_slayer', [2, 3])),
        (0, 'TIME', 'TIME LIMIT:', tvals, tl)]
    pages['CTF'] = [
        (0, 'SCORE', 'CAPTURES TO WIN:', [str(v) for v in SCORES[1]], cs(PE + r'\ctf_edit\cap_ctf', range(12, 17))),
        (0, 'OPT1', 'ASSAULT:', ['YES', 'NO'], cs(PE + r'\ctf_edit\cap_ctf', [0, 1])),
        (0, 'OPT2', 'FLAG AT HOME TO SCORE:', ['YES', 'NO'], cs(PE + r'\ctf_edit\cap_ctf', [10, 11])),
        (0, 'TIME', 'TIME LIMIT:', tvals, tl)]
    pages['ODDBALL'] = [
        (0, 'SCORE', 'MINUTES TO WIN:', [str(v) for v in SCORES[2]], cs(PE + r'\oddball_edit\cap_oddball', range(32, 37))),
        (0, 'OPT1', 'BALL TYPE:', ['NORMAL', 'REVERSE TAG', 'JUGGERNAUT'], cs(PE + r'\oddball_edit\cap_oddball', [11, 12, 13])),
        (0, 'OPT2', 'SPEED WITH BALL:', ['NORMAL', 'SLOW', 'FAST'], cs(PE + r'\oddball_edit\cap_oddball', [8, 9, 10])),
        (0, 'TEAMS', 'TEAM PLAY:', ['YES', 'NO'], cs(PE + r'\oddball_edit\cap_oddball', [37, 38])),
        (0, 'TIME', 'TIME LIMIT:', tvals, tl)]
    pages['KOTH'] = [
        (0, 'SCORE', 'SCORE TO WIN:', ['1 MINUTE', '2 MINUTES', '5 MINUTES', '10 MINUTES', '15 MINUTES'], cs(PE + r'\koth_edit\cap_koth', range(2, 7))),
        (0, 'OPT1', 'MOVING HILL:', ['YES', 'NO'], cs(PE + r'\koth_edit\cap_koth', [0, 1])),
        (0, 'TEAMS', 'TEAM PLAY:', ['YES', 'NO'], cs(PE + r'\koth_edit\cap_koth', [7, 8])),
        (0, 'TIME', 'TIME LIMIT:', tvals, tl)]
    pages['RACE'] = [
        (0, 'SCORE', 'LAPS TO WIN:', [str(v) for v in SCORES[4]], cs(PE + r'\race_edit\cap_race', range(6, 12))),
        (0, 'OPT1', 'RACE TYPE:', ['NORMAL', 'ANY ORDER', 'RALLY'], cs(PE + r'\race_edit\cap_race', [3, 4, 5])),
        (0, 'TEAMS', 'TEAM PLAY:', ['YES', 'NO'], cs(PE + r'\race_edit\cap_race', [12, 13])),
        (0, 'TIME', 'TIME LIMIT:', tvals, tl)]
    pages['PLAYER'] = [
        (0, 'LIVES', 'NUMBER OF LIVES:', ['INFINITE', '1', '3', '5'], cs(PO + r'\cap_player_options', range(0, 4))),
        (0, 'HEALTH', 'MAXIMUM HEALTH:', ['50%', '100%', '150%', '200%', '300%', '400%'], cs(PO + r'\cap_player_options', range(4, 10))),
        (0, 'SHIELDS', 'SHIELDS:', ['YES', 'NO'], cs(PO + r'\cap_player_options', [10, 11])),
        (0, 'RESPAWN', 'RESPAWN TIME:', ['INSTANT', '5 SECONDS', '10 SECONDS', '15 SECONDS'], cs(PO + r'\cap_player_options', range(12, 16))),
        (0, 'GROWTH', 'RESPAWN GROWTH:', ['NONE', '5 SECONDS', '10 SECONDS', '15 SECONDS'], cs(PO + r'\cap_player_options', range(16, 20))),
        (0, 'INVIS', 'INVISIBLE PLAYERS:', ['YES', 'NO'], cs(PO + r'\cap_player_options', [22, 23]))]
    pages['ITEM'] = [
        (0, 'INFGREN', 'INFINITE GRENADES:', ['YES', 'NO'], cs(IO + r'\cap_item_options', [0, 1])),
        (0, 'WEAPONS', 'WEAPON SET:', ['NORMAL', 'PISTOLS', 'RIFLES', 'PLASMA', 'SNIPER', 'NO SNIPING', 'ROCKETS', 'SHOTGUNS', 'SHORT RANGE', 'HUMAN'],
         cs(IO + r'\cap_item_options', range(7, 17))),
        (0, 'EQUIP', 'STARTING EQUIPMENT:', ['CUSTOM', 'GENERIC'], cs(IO + r'\cap_item_options', [17, 18]))]
    pages['INDICATOR'] = [
        (0, 'OBJIND', 'OBJECTIVES:', ['MOTION TRACKER', 'NAV POINTS', 'NONE'], cs(IN + r'\cap_indicator_options', [0, 1, 2])),
        (0, 'RADAR', 'PLAYERS ON RADAR:', ['YES', 'NO'], cs(IN + r'\cap_indicator_options', [3, 4]))]
    pages['CONTROLLER'] = [
        (1, 'CONTROLS', 'BUTTON SETTINGS:', ['DEFAULT', 'SOUTHPAW'],
         [clean('The default button layout for this profile.'),
          clean('Southpaw: the alternate button layout for this profile (A and B swapped).')])]
    pages['ADVANCED'] = [
        (1, 'SENS', 'LOOK SENSITIVITY:', [str(v) for v in range(1, 11)], cs(AC + r'\cap_advanced_controller_strings', range(2, 12)))]
    for name, items in pages.items():
        for kind, field, label, vals, caps in items:
            assert len(caps) == len(vals), (name, label)
            for v in vals:
                assert len(label) + 1 + len(v) <= 28, (label, v)
    return pages


# name, type, teams(0 yes/1 no), score idx, fields...
def builtin_variants():
    D = dict(TIME=0, LIVES=0, HEALTH=1, SHIELDS=0, RESPAWN=0, GROWTH=0, INVIS=1, WEAPONS=0, INFGREN=1,
             EQUIP=0, OBJIND=0, RADAR=0, OPT1=1, OPT2=1, RSV=0)
    names = STR[r'ui\default_multiplayer_game_setting_names']
    spec = [  # (type, teams 0 yes / 1 no, score index, overrides)
        (0, 1, 2, {}), (0, 1, 3, {'EQUIP': 1}), (0, 1, 3, {'LIVES': 1}),
        (0, 1, 2, {'INVIS': 0, 'OPT1': 0, 'OBJIND': 1}), (0, 1, 1, {'LIVES': 3, 'GROWTH': 1}),
        (0, 1, 3, {'WEAPONS': 6, 'OBJIND': 2, 'RADAR': 1}), (0, 1, 2, {'WEAPONS': 4, 'GROWTH': 1}),
        (2, 1, 1, {'OPT1': 0, 'OPT2': 0}), (2, 1, 1, {'OPT1': 1, 'OPT2': 1}), (2, 1, 2, {'OPT1': 0, 'OPT2': 1}),
        (2, 1, 3, {'OPT1': 2, 'OPT2': 0}), (2, 1, 3, {'OPT1': 2, 'OPT2': 0, 'INVIS': 1}),
        (3, 1, 1, {}), (3, 1, 1, {'EQUIP': 1}), (3, 1, 1, {'OPT1': 0}),
        (4, 1, 1, {'OPT1': 0}), (4, 1, 4, {'OPT1': 2}),
        (1, 0, 1, {}), (1, 0, 1, {'OPT1': 0, 'LIVES': 3}), (1, 0, 1, {'HEALTH': 3}), (1, 0, 1, {'OPT2': 0, 'EQUIP': 1}),
        (4, 0, 1, {'OPT1': 0}), (4, 0, 2, {'OPT1': 2}), (2, 0, 1, {'RESPAWN': 2, 'OPT1': 0, 'OPT2': 0}),
        (3, 0, 1, {'RESPAWN': 2}), (0, 0, 4, {})]
    descs = STR[r'ui\shell\strings\game_variant_descriptions'][10:36]
    out = []
    for i, (t, teams, score, ov) in enumerate(spec):
        rec = dict(D)
        rec.update(ov)
        rec.update(TYPE=t, TEAMS=teams, SCORE=score)
        if t == 1:
            rec.setdefault('OPT1', 1)
        out.append((clean(names[i])[:12], rec, clean(descs[i])))
    return out


def vrec_bytes(name, rec):
    b = bytearray(VREC_SIZE)
    nb = name.encode('ascii')[:12]
    b[0:len(nb)] = nb
    for k, v in rec.items():
        b[V[k]] = v
    return bytes(b)


MAP_NAMES = ['BATTLE CREEK', 'SIDEWINDER', 'DAMNATION', 'RAT RACE', 'PRISONER', "HANG 'EM HIGH", 'CHILL OUT',
             'DERELICT', 'BOARDING ACTION', 'CHIRON TL-34', 'BLOOD GULCH', 'WIZARD', 'LONGEST',
             'DANGER CANYON', 'DEATH ISLAND', 'GEPHYROPHOBIA', 'ICE FIELDS', 'INFINITY', 'TIMBERLAND']
XBOX_DESC = {0: 0, 1: 1, 2: 2, 3: 3, 4: 4, 5: 5, 6: 6, 7: 7, 8: 8, 9: 11, 10: 9, 11: 10, 12: 12}
PC_DESC = {13: ('Twin bases in a desert gorge', '4-16'), 14: ('Beaches, caves and cliffs', '4-16'),
           15: ('One bridge over the abyss', '2-8'), 16: ('Bases on a frozen plain', '4-16'),
           17: ('Vast valley, towering bases', '8-16'), 18: ('Forest valley with a stream', '4-16')}


def map_desc_lines(m, width):
    if m in XBOX_DESC:
        # keep the CE line breaks; wrap only the lines that are too wide for the panel
        raw = S(r'ui\shell\main_menu\multiplayer_type_select\mp_map_select\map_data', XBOX_DESC[m])
        lines = []
        for part in raw.split(chr(13) + chr(10)):
            part = clean(part)
            lines += wrap(part, width) if part else ['']
        while lines and not lines[-1]:
            lines.pop()
        return lines
    tag, pl = PC_DESC[m]
    return wrap(clean(tag), width) + [''] + wrap(f'{pl} PLAYERS', width)


def text_tables():
    """long texts for BANK06: list of (label, [lines])"""
    out = []
    w = 28
    mp = r'ui\shell\main_menu\multiplayer_type_select\multiplayer_option_descriptions'
    mpd = [clean(S(mp, i)) for i in range(4)]
    mpd[1] = clean('Pit up to two people against each other on one TV, with up to six bots.')
    out += [(f'txt_mpdesc{i}', wrap(t, w, 3, 'mp desc')) for i, t in enumerate(mpd)]
    pe = r'ui\shell\main_menu\settings_select\player_setup\player_profile_edit\profile_edit_descriptions'
    ped = [clean(S(pe, i).split('\r\n\r\n')[0]) for i in (0, 1, 2, 4)]
    ped[1] = clean('Change the button functions for this profile.')   # CE: "button and thumbstick"
    out += [(f'txt_profdesc{i}', wrap(t, w, 3)) for i, t in enumerate(ped)]
    pl = PE + r'\playlist_edit_list_extended_dsc_text'
    pld = [clean(S(pl, i).split('\r\n\r\n')[0]) for i in range(6)]
    out += [(f'txt_editdesc{i}', wrap(t, w, 3)) for i, t in enumerate(pld)]
    gs = PE + r'\game_type_select\gametype_select_list_extended_dsc_text'
    # CE order CTF, KOTH, SLAYER, ODDBALL, RACE -> engine order
    ce = [clean(S(gs, i).split('\r\n\r\n')[0]) for i in range(5)]
    eng = [ce[2], ce[0], ce[3], ce[1], ce[4]]
    out += [(f'txt_typedesc{i}', wrap(t, 14, 6)) for i, t in enumerate(eng)]
    return out


# ------------------------------------------------------------------ main
def main():
    global STR
    STR = json.loads((SRC / 'strings.json').read_text(encoding='utf-8'))
    for d in (GEN, SGEN, PREV):
        d.mkdir(parents=True, exist_ok=True)

    print('title bank')
    t_nt, t_attr, t_tiles, t_pals = build_title()
    print('menu bank')
    m_nt, m_attr, m_tiles, m_pals = build_menu()
    render_nt(t_nt, t_attr, t_tiles, t_pals).save(PREV / 'bank_title_bg.png')
    render_nt(m_nt, m_attr, m_tiles, m_pals).save(PREV / 'bank_menu_bg.png')

    print('previews / icons')
    prev_pages, prev_recs, prev_shots = build_previews()
    icon_pages, icon_recs, icon_shots = build_icons()
    sheet = Image.new('RGB', (64 * 5 * 3 + 20, 64 * 5 * 3), (40, 0, 40))
    for i, s in enumerate(prev_shots + icon_shots):
        sheet.paste(s.resize((192, 192), Image.NEAREST), ((i % 5) * 196, (i // 5) * 196))
    sheet.save(PREV / 'map_previews_nes.png')

    chr_ui = bytearray()
    chr_ui += bank_bytes(t_tiles)
    chr_ui += bank_bytes(m_tiles)
    chr_ui += build_ui_sprites()
    for p in prev_pages:
        chr_ui += p
    for p in icon_pages:
        chr_ui += p
    assert len(chr_ui) == (CHR_END - 8) * 1024, len(chr_ui)
    (GEN / 'chr_ui.bin').write_bytes(bytes(chr_ui))

    print('hud bank')
    hud, hud_eq, hud_tiles = hud_bank()
    (GEN / 'chr_hud.bin').write_bytes(hud)
    write_hud_inc(hud_eq)
    hud_mockups(hud_tiles, dict(hud_eq))

    # ---------------- generated asm
    pages = option_pages()
    variants = builtin_variants()
    write_gen_inc(len(variants))
    write_b04(pages, variants, t_pals, m_pals)
    write_b06(pages, variants)
    write_b07(t_nt, t_attr, t_pals, m_nt, m_attr, m_pals, prev_recs, icon_recs)
    print('ok')


def write_hud_inc(eq):
    lines = ['; HaloCE-NES in-game HUD tiles (CHR pages 4-7). GENERATED by tools/assets/build_ui.py.',
             '; BG palette the art is designed for: [$0F, HUD_C1, HUD_C2, HUD_C3] (= system.s hud_pal):',
             ';   c1 = Halo HUD blue (frames, bars, icons), c2 = dark blue (empty segments, shadows),',
             ';   c3 = white (digits, highlights, text).',
             '; Tile 0 blank, 1-3 solid colours 1-3, ASCII 32-95 at their own codes (white on black, dark shadow).',
             '; Multi-tile pieces: big digits are 8x16 (TILE_DIGIT_BIG_n on the upper row, _LO below);',
             '; weapon icons are 3x2 tiles (base, base+1, base+2 / base+3, base+4, base+5), small ones 2x1;',
             '; the tracker is 4x2 (TILE_TRACKER+0..3 / +4..7). Meter tiles: TILE_<kind>_n = n units filled',
             '; (AR/needler 4 per tile, pistol/shotgun/fuel rod 2, sniper/rocket 1, bars 8 px).',
             '.ifndef HUD_TILES_INC', 'HUD_TILES_INC = 1', '',
             'HUD_C1 = $%02X' % HUD_PAL[1], 'HUD_C2 = $%02X' % HUD_PAL[2], 'HUD_C3 = $%02X' % HUD_PAL[3],
             'TILE_BLANK = 0', 'TILE_SOLID1 = 1', 'TILE_SOLID2 = 2', 'TILE_SOLID3 = 3']
    for n, v in eq:
        lines.append(f'{n} = {v}')
    lines += ['', '.endif', '']
    (ROOT / 'src' / 'ui' / 'hud_tiles.inc').write_text('\n'.join(lines))


def hud_mockups(T, E):
    view = scene(seed=3, ring=False)
    pal = [0x0F] + HUD_PAL[1:]

    def tile_img(code):
        t = T[code]
        return np.array([RGB[pal[v]] for v in t.flatten()], np.uint8).reshape(8, 8, 3)

    def put(img, r, c, code):
        img[r * 8:r * 8 + 8, c * 8:c * 8 + 8] = tile_img(code)

    def text(img, r, c, s):
        for i, ch in enumerate(s):
            put(img, r, c + i, ord(ch))

    def placeholder(img, r0, r1, c0=2, c1=30, tint=(1.0, 1.0, 1.0)):
        y0, y1 = r0 * 8, r1 * 8
        h = y1 - y0
        g = np.zeros((h, (c1 - c0) * 8, 3))
        for y in range(h):
            f = y / h
            sky = np.array([40, 70, 140]) * (1 - f) + np.array([80, 120, 170]) * f
            ground = np.array([60, 90, 40])
            g[y] = sky if y < h * 0.5 else ground * (0.6 + 0.4 * f)
        # walls
        for i in range(0, g.shape[1], 24):
            hh = int(h * (0.25 + 0.2 * math.sin(i * 0.15)))
            g[h // 2 - hh // 2:h // 2 + hh // 2, i:i + 20] = [150, 140, 120]
        g[h // 2 - 2:h // 2 + 2, g.shape[1] // 2 - 1:g.shape[1] // 2 + 1] = [255, 255, 255]
        img[y0:y1, c0 * 8:c1 * 8] = np.clip(g * np.array(tint), 0, 255).astype(np.uint8)

    def unit_row(img, r, c0, nfill, shield=True, width=8):
        put(img, r, c0, E['TILE_ICON_SHIELD'] if shield else E['TILE_ICON_HEALTH'])
        put(img, r, c0 + 1, E['TILE_SHIELD_L'] if shield else E['TILE_HEALTH_L'])
        for i in range(width):
            if shield:
                n = max(0, min(8, nfill - i * 8))
                put(img, r, c0 + 2 + i, E[f'TILE_SHIELD_{n}'])
            else:
                n = max(0, min(2, nfill - i * 2))
                put(img, r, c0 + 2 + i, E[f'TILE_HEALTH_{n}'])
        put(img, r, c0 + 2 + width, E['TILE_SHIELD_R'] if shield else E['TILE_HEALTH_R'])

    def big_digits(img, r, c, s):
        for i, ch in enumerate(s):
            if ch == ' ':
                continue
            d = int(ch)
            put(img, r, c + i, E[f'TILE_DIGIT_BIG_{d}'])
            put(img, r + 1, c + i, E[f'TILE_DIGIT_BIG_{d}_LO'])

    def weapon(img, r, c, name):
        b = E[f'TILE_WICON_{name}']
        for k in range(6):
            put(img, r + k // 3, c + k % 3, b + k)

    # ---- single view: rows 0-1 HUD, 2-25 view, 26-27 optional bottom HUD
    img = np.zeros((240, 256, 3), np.uint8)
    placeholder(img, 2, 26)
    unit_row(img, 0, 1, 52, True, 8)
    unit_row(img, 1, 1, 13, False, 8)
    put(img, 0, 13, E['TILE_FRAG']); text(img, 0, 14, '2')
    put(img, 1, 13, E['TILE_PLASMA_GREN']); text(img, 1, 14, '1')
    weapon(img, 0, 16, 'AR')
    big_digits(img, 0, 19, '47')
    for i in range(8):
        put(img, 0, 22 + i, E[f'TILE_AR_{max(0, min(4, 30 - i * 4))}'])
        put(img, 1, 22 + i, E[f'TILE_AR_{max(0, min(4, 17 - i * 4))}'])
    text(img, 1, 30, '')
    # bottom rows (optional): tracker, timer, team scores
    tb = E['TILE_TRACKER']
    for k in range(8):
        put(img, 26 + k // 4, 1 + k % 4, tb + k)
    put(img, 26, 2, E['TILE_BLIP_1'])
    put(img, 27, 13, E['TILE_TIMER']); text(img, 27, 14, '9:41')
    put(img, 26, 23, E['TILE_FLAG']); text(img, 26, 24, 'R  2')
    put(img, 27, 23, E['TILE_FLAG']); text(img, 27, 24, 'B  1')
    text(img, 26, 13, '120')
    Image.fromarray(img).resize((512, 480), Image.NEAREST).save(PREV / 'hud_mockup_single.png')

    # ---- split: P1 row 1 + row 14, view rows 2-13; P2 row 15, view rows 16-27
    img = np.zeros((240, 256, 3), np.uint8)
    placeholder(img, 2, 14)
    placeholder(img, 16, 28, tint=(1.0, 0.9, 0.9))

    def one_row(r, sh, hpn, wname, ammo, reserve):
        put(img, r, 1, E['TILE_ICON_SHIELD'])
        put(img, r, 2, E['TILE_SHIELD_L'])
        for i in range(5):
            put(img, r, 3 + i, E[f'TILE_SHIELD_{max(0, min(8, sh - i * 8))}'])
        put(img, r, 8, E['TILE_SHIELD_R'])
        put(img, r, 9, E['TILE_ICON_HEALTH'])
        for i in range(4):
            put(img, r, 10 + i, E[f'TILE_HEALTH_{max(0, min(2, hpn - i * 2))}'])
        b = E[f'TILE_WICON_SM_{wname}']
        put(img, r, 19, b); put(img, r, 20, b + 1)
        text(img, r, 22, ammo)
        text(img, r, 25, '/' + reserve)
    one_row(1, 40, 8, 'AR', '47', '120')
    # P1 second row (row 14): grenades + magazine + tracker strip
    put(img, 14, 1, E['TILE_FRAG']); text(img, 14, 2, '2')
    put(img, 14, 4, E['TILE_PLASMA_GREN']); text(img, 14, 5, '1')
    for i in range(8):
        put(img, 14, 19 + i, E[f'TILE_AR_{max(0, min(4, 47 - 30 - i * 4))}'])
    put(img, 14, 10, E['TILE_TIMER']); text(img, 14, 11, '9:41')
    one_row(15, 8, 3, 'SNIPER', ' 3', '8')
    for i in range(4):
        put(img, 15, 28 + i - 1, E[f'TILE_SNIPER_{1 if i < 3 else 0}'])
    Image.fromarray(img).resize((512, 480), Image.NEAREST).save(PREV / 'hud_mockup_split.png')

    # tile sheet
    sheet = np.zeros((16 * 9, 16 * 9, 3), np.uint8)
    for code in range(256):
        r, c = code // 16, code % 16
        sheet[r * 9:r * 9 + 8, c * 9:c * 9 + 8] = tile_img(code)
    Image.fromarray(sheet).resize((16 * 9 * 3, 16 * 9 * 3), Image.NEAREST).save(PREV / 'hud_tiles.png')


def write_gen_inc(nvariants):
    L = ['; GENERATED by tools/assets/build_ui.py -- menu equates.', '.ifndef UI_GEN_INC', 'UI_GEN_INC = 1',
         f'CHR_UI_TITLE = {CHR_TITLE}', f'CHR_UI_MENU = {CHR_MENU}', f'CHR_UI_SPR = {CHR_SPR}',
         f'CHR_UI_PREV = {CHR_PREV}', f'CHR_UI_ICON = {CHR_ICON}',
         f'BIG_BASE = {BIG_BASE}', f'SMALL_BASE = {SMALL_BASE}']
    L += ['T_BLANK = 0', 'T_C1 = 1', 'T_C2 = 2', 'T_C3 = 3']
    for n, v in T_FRAME.items():
        L.append(f'T_{n} = {v}')
    for n, v in V.items():
        L.append(f'V_{n} = {v}')
    L.append(f'VREC_SIZE = {VREC_SIZE}')
    for n, v in P.items():
        L.append(f'PR_{n} = {v}')
    L.append(f'PREC_SIZE = {PREC_SIZE}')
    L.append(f'NUM_BUILTIN = {nvariants}')
    for pi, name in enumerate(OPT_ORDER):
        L.append(f'OPG_{name} = {pi}')
    L.append(f'NUM_MAPS = {len(MAP_NAMES)}')
    L.append('SPR_A = %d' % nes.oam_tile(3, 0))
    L.append('SPR_B = %d' % nes.oam_tile(3, 1))
    L.append('SPR_START = %d' % nes.oam_tile(3, 2))
    L += ['.endif', '']
    (SGEN / 'ui_gen.inc').write_text('\n'.join(L))


OPT_ORDER = ['SLAYER', 'CTF', 'ODDBALL', 'KOTH', 'RACE', 'PLAYER', 'ITEM', 'INDICATOR', 'CONTROLLER', 'ADVANCED']


def write_b04(pages, variants, t_pals, m_pals):
    """code-bank data: ui_core_data.inc (every code bank), ui_vars.inc (every code bank), ui_opts.inc (BANK12)"""
    L = ['; GENERATED by tools/assets/build_ui.py -- palettes and font map (included in every UI code bank).', '']
    post = [PAL_TEXT, [0x0F, 0x0F, 0x06, 0x26], PAL_BODY, m_pals[3]]
    for name, pals in (('title', t_pals), ('menu', m_pals), ('post', post)):
        L.append(f'pal_{name}_bg:')
        L.append(asm_bytes(bytes(c for p in pals for c in p)))
    L.append('pal_spr3: .byte ' + ','.join('$%02X' % c for c in SPR_UI))
    m = []
    for code in range(32, 96):
        ch = chr(code)
        m.append(BIG_CHARS.index(ch) if ch in BIG_CHARS else BIG_CHARS.index('?'))
    L.append('big_glyph:')
    L.append(asm_bytes(bytes(m)))
    (SGEN / 'ui_core_data.inc').write_text(NL.join(L) + NL)

    L = ['; GENERATED by tools/assets/build_ui.py from ui.map strings (private): built-in gametypes, maps.', '']
    L.append('builtin_variants:')
    for name, rec, _ in variants:
        L.append(asm_bytes(vrec_bytes(name, rec), 32) + f'   ; {name}')
    for t in range(5):
        L.append(f'score_vals_{t}: .byte ' + ','.join(str(v) for v in SCORES[t]))
    L.append('time_vals: .byte ' + ','.join(str(v) for v in TIMES))
    L.append('map_name_tab: .word ' + ','.join(f'mapn_{i}' for i in range(len(MAP_NAMES))))
    for i, n in enumerate(MAP_NAMES):
        L.append(f'mapn_{i}: .byte {asm_str(n)},0')
    (SGEN / 'ui_vars.inc').write_text(NL.join(L) + NL)

    L = ['; GENERATED by tools/assets/build_ui.py from ui.map strings (private): option pages.', '',
         '; item record: kind (0 gametype, 1 profile), field offset, value count, caption base, label, values']
    capidx = 0
    vals_seen = {}
    vstr = []
    L.append('opt_pages:')
    L.append('        .word ' + ','.join(f'opg_{n.lower()}' for n in OPT_ORDER))
    for name in OPT_ORDER:
        items = pages[name]
        L.append(f'opg_{name.lower()}:')
        L.append(f'        .byte {len(items)}')
        for kind, field, label, vals, caps in items:
            key = tuple(vals)
            if key not in vals_seen:
                vals_seen[key] = f'ov_{len(vals_seen)}'
                vstr.append((vals_seen[key], vals))
            off = V[field] if kind == 0 else P[field]
            L.append(f'        .byte {kind}, {off}, {len(vals)}, {capidx}')
            L.append(f'        .word {asm_label(label)}, {vals_seen[key]}')
            capidx += len(vals)
    labels = sorted({lab for n in OPT_ORDER for (_, _, lab, _, _) in pages[n]})
    for lab in labels:
        L.append(f'{asm_label(lab)}: .byte {asm_str(lab)},0')
    for lab, vals in vstr:
        L.append(f'{lab}: .word ' + ','.join(f'{lab}_{i}' for i in range(len(vals))))
        for i, v in enumerate(vals):
            L.append(f'{lab}_{i}: .byte {asm_str(v)},0')
    (SGEN / 'ui_opts.inc').write_text(NL.join(L) + NL)


def asm_label(s):
    return 'ol_' + re.sub(r'[^A-Z0-9]', '_', s).strip('_').lower()


TEXT_BANKS = [6, 7]           # caption overflow continues in BANK07 (after the art)


def write_b06(pages, variants):
    """BANK06: descriptions + caption tables; captions (deduplicated) fill BANK06 then BANK15."""
    L = ['; GENERATED by tools/assets/build_ui.py from ui.map strings (private). Text blocks:',
         '; lines separated by $0A, terminated by 0. Captions may live in BANK06 or BANK15', '; (caption_bank).',
         '.segment "BANK06"']
    caps = []
    for name in OPT_ORDER:
        for kind, field, label, vals, cs in pages[name]:
            caps += [tuple(wrap(c, 28, 5, label)) for c in cs]
    uniq = []
    idx = []
    for c in caps:
        if c not in uniq:
            uniq.append(c)
        idx.append(uniq.index(c))
    L.append('caption_tab:')
    L.append('        .word ' + ','.join(f'cap_{i}' for i in idx))
    L.append('caption_bank:')
    L.append('        .byte ' + ','.join(f'<.bank(cap_{i})' for i in idx))
    L.append('vdesc_tab:')
    L.append('        .word ' + ','.join(f'vdesc_{i}' for i in range(len(variants))))
    for i, (_, _, d) in enumerate(variants):
        L.append(f'vdesc_{i}: .byte {text_asm(wrap(d, 14, 9, "variant"))}')
    L.append('mdesc_tab:')
    L.append('        .word ' + ','.join(f'mdesc_{i}' for i in range(len(MAP_NAMES))))
    for m in range(len(MAP_NAMES)):
        L.append(f'mdesc_{m}: .byte {text_asm(map_desc_lines(m, 11))}')
    for lab, lines in text_tables():
        L.append(f'{lab}: .byte {text_asm(lines)}')
    used = 2 * len(idx) + len(idx) + sum(len(x) for x in L[4:]) // 2     # rough estimate of what is above
    bank = 0
    room = 8000 - used
    for i, c in enumerate(uniq):
        size = sum(len(x) + 1 for x in c) + 1
        if size > room:
            bank += 1
            room = 8000
            L.append(f'.segment "BANK{TEXT_BANKS[bank]:02d}"')
        room -= size
        L.append(f'cap_{i}: .byte {text_asm(list(c))}')
    print(f'  captions: {len(caps)} ({len(uniq)} unique)')
    (SGEN / 'ui_b06.inc').write_text(NL.join(L) + NL)


def text_asm(lines):
    parts = []
    for i, ln in enumerate(lines):
        if i:
            parts.append('$0A')
        if ln:
            parts.append(asm_str(ln))
    parts.append('0')
    return ','.join(parts)


def write_b07(t_nt, t_attr, t_pals, m_nt, m_attr, m_pals, prev_recs, icon_recs):
    L = ['; GENERATED by tools/assets/build_ui.py (retail-derived art, private). BANK07 data.', '']
    for name, nt, attr, pals in (('title', t_nt, t_attr, t_pals), ('menu', m_nt, m_attr, m_pals)):
        raw = bytes(int(v) for v in nt.flatten()) + bytes(attr_bytes(attr))
        enc = rle(raw)
        assert unrle(enc) == raw
        L.append(f'nt_{name}:   ; {len(enc)} bytes RLE (1024 raw)')
        L.append(asm_bytes(enc))
    L.append('; sprite pictures: 9 palette bytes (SP0-SP2 colours 1-3) + 32 cell palettes ($FF = empty)')
    for name, recs in (('prev', prev_recs), ('icon', icon_recs)):
        L.append(f'{name}_tab: .word ' + ','.join(f'{name}_{i}' for i in range(len(recs))))
        for i, (pb, cp) in enumerate(recs):
            L.append(f'{name}_{i}:')
            L.append(asm_bytes(bytes(pb) + bytes(cp)))
    (SGEN / 'ui_b07.inc').write_text('\n'.join(L) + '\n')


if __name__ == '__main__':
    main()
