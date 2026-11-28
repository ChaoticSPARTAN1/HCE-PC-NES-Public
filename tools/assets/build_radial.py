"""Radial quick menu (hold SELECT) sprite art: Halo-blue octagonal plates with
action glyphs and short labels, after the HaloSNES radial design (v25).

Output:
  assets/gen/chr_radial.bin   2 KB = 2 sprite CHR pages (8x16 cells, 32 per page)
    page 0: plates (2 cells each, 16x16) + pointer dot
    page 1: labels in a 3x5 font, 2 characters per 8 px cell
  src/gen/radial.inc          cell / page equates and label tables (ca65)
  build/previews/radial/radial_cells.png  4x preview

Colours: 0 transparent, 1 rim, 2 plate, 3 glyph. The engine draws the same
tiles with SP0 (normal: navy plate, blue rim, pale glyph) or SP1 (pointed:
bright plate, dark glyph).
"""
import math
import pathlib
import sys

from PIL import Image, ImageDraw

ROOT = pathlib.Path(__file__).resolve().parents[2]
OUT = ROOT / "assets" / "gen" / "chr_radial.bin"
INC = ROOT / "src" / "gen" / "radial.inc"
PREV = ROOT / "build" / "previews" / "radial"

# wedge order: clockwise from up (N, NE, E, SE, S, SW, W, NW)
WEDGES = [("ZOOM", "zoom"), ("FRAG", "frag"), ("NEXT GUN", "next"), ("PLASMA", "plasma"),
          ("PICK UP", "pickup"), ("RELOAD", "reload"), ("PREV GUN", "prev"), ("ALL GUNS", "all")]


def tile_bytes(pix):
    lo, hi = bytearray(8), bytearray(8)
    for y in range(8):
        for x in range(8):
            c = pix[y][x]
            if c & 1:
                lo[y] |= 0x80 >> x
            if c & 2:
                hi[y] |= 0x80 >> x
    return bytes(lo + hi)


def cell_bytes(img16):
    """8x16 indexed list (16 rows x 8) -> 32 bytes (top tile, bottom tile)."""
    return tile_bytes(img16[:8]) + tile_bytes(img16[8:16])


def plate(glyph):
    """16x16 plate: octagon rim (1), plate (2), glyph (3) drawn at 4x then reduced."""
    S = 4
    big = Image.new("L", (16 * S, 16 * S), 0)
    d = ImageDraw.Draw(big)
    c, r = 8 * S - 0.5, 7.6 * S
    oct_ = [(c + r * math.cos(math.radians(22.5 + 45 * k)), c + r * math.sin(math.radians(22.5 + 45 * k)))
            for k in range(8)]
    d.polygon(oct_, fill=1)
    r2 = r - 1.3 * S
    inner = [(c + r2 * math.cos(math.radians(22.5 + 45 * k)), c + r2 * math.sin(math.radians(22.5 + 45 * k)))
             for k in range(8)]
    d.polygon(inner, fill=2)
    g = ImageDraw.Draw(big)
    W = 3                                                   # glyph colour index
    m = 8 * S

    def L(*pts, w=1.6):
        g.line([(m + x * S, m + y * S) for x, y in pts], fill=W, width=int(w * S))

    if glyph == "zoom":                                     # scope ring + cross hairs
        g.ellipse((m - 4.6 * S, m - 4.6 * S, m + 4.6 * S, m + 4.6 * S), outline=W, width=int(1.5 * S))
        L((0, -4.5), (0, -1.8)); L((0, 1.8), (0, 4.5)); L((-4.5, 0), (-1.8, 0)); L((1.8, 0), (4.5, 0))
    elif glyph == "frag":                                   # frag: oval body, top fuse
        g.ellipse((m - 3.3 * S, m - 2.4 * S, m + 3.3 * S, m + 4.8 * S), fill=W)
        g.rectangle((m - 1.2 * S, m - 4.6 * S, m + 1.4 * S, m - 2.2 * S), fill=W)
        L((1.4, -4.0), (4.0, -2.4), w=1.2)
        g.line([(m - 3.3 * S, m + 1.3 * S), (m + 3.3 * S, m + 1.3 * S)], fill=2, width=int(0.9 * S))
    elif glyph == "plasma":                                 # plasma: core + 4 spikes
        g.ellipse((m - 2.6 * S, m - 2.6 * S, m + 2.6 * S, m + 2.6 * S), fill=W)
        L((0, -5), (0, -3)); L((0, 3), (0, 5)); L((-5, 0), (-3, 0)); L((3, 0), (5, 0))
        L((-3.6, -3.6), (-2.4, -2.4), w=1.2); L((3.6, 3.6), (2.4, 2.4), w=1.2)
    elif glyph == "reload":                                 # magazine + circular arrow
        g.arc((m - 4.6 * S, m - 4.6 * S, m + 4.6 * S, m + 4.6 * S), 200, 520, fill=W, width=int(1.5 * S))
        g.polygon([(m + 0.2 * S, m - 6.0 * S), (m + 3.2 * S, m - 4.3 * S), (m + 0.2 * S, m - 2.5 * S)], fill=W)
        g.rectangle((m - 1.1 * S, m - 1.6 * S, m + 1.1 * S, m + 2.2 * S), fill=W)
    elif glyph == "pickup":                                 # down arrow onto a bar
        L((0, -4.8), (0, 0.6), w=1.8)
        g.polygon([(m - 3.2 * S, m - 0.4 * S), (m + 3.2 * S, m - 0.4 * S), (m, m + 2.8 * S)], fill=W)
        L((-4.2, 4.4), (4.2, 4.4), w=1.4)
    elif glyph == "prev":                                   # left arrow + gun stub
        g.polygon([(m - 5.0 * S, m - 1.0 * S), (m - 1.6 * S, m - 4.0 * S), (m - 1.6 * S, m + 2.0 * S)], fill=W)
        g.rectangle((m - 1.6 * S, m - 2.2 * S, m + 4.6 * S, m + 0.2 * S), fill=W)
        g.rectangle((m + 1.0 * S, m + 0.2 * S, m + 2.8 * S, m + 3.6 * S), fill=W)
    elif glyph == "next":                                   # gun stub + right arrow (mirror of prev)
        g.polygon([(m + 5.0 * S, m - 1.0 * S), (m + 1.6 * S, m - 4.0 * S), (m + 1.6 * S, m + 2.0 * S)], fill=W)
        g.rectangle((m - 4.6 * S, m - 2.2 * S, m + 1.6 * S, m + 0.2 * S), fill=W)
        g.rectangle((m - 2.8 * S, m + 0.2 * S, m - 1.0 * S, m + 3.6 * S), fill=W)
    elif glyph == "all":                                    # three stacked gun stubs + a plus
        for y in (-4.2, -0.6, 3.0):
            g.rectangle((m - 5.0 * S, m + y * S, m + 1.4 * S, m + (y + 1.8) * S), fill=W)
        L((3.6, -3.0), (3.6, 1.8), w=1.4); L((1.2, -0.6), (6.0, -0.6), w=1.4)
    elif glyph == "pause":                                  # two bars
        g.rectangle((m - 3.4 * S, m - 4.0 * S, m - 1.0 * S, m + 4.0 * S), fill=W)
        g.rectangle((m + 1.0 * S, m - 4.0 * S, m + 3.4 * S, m + 4.0 * S), fill=W)
    # reduce: majority with glyph priority (thin strokes survive)
    pix = []
    for y in range(16):
        row = []
        for x in range(16):
            vals = [big.getpixel((x * S + i, y * S + j)) for j in range(S) for i in range(S)]
            n3 = vals.count(3)
            if n3 >= 5:
                v = 3
            else:
                v = max(set(vals), key=vals.count)
                if v == 3:
                    v = 2
            row.append(v)
        pix.append(row)
    return pix


# 3x5 font, 4 px pitch (2 characters per 8 px cell)
FONT = {
    "A": ["010", "101", "111", "101", "101"], "B": ["110", "101", "110", "101", "110"],
    "C": ["011", "100", "100", "100", "011"], "D": ["110", "101", "101", "101", "110"],
    "E": ["111", "100", "110", "100", "111"], "F": ["111", "100", "110", "100", "100"],
    "G": ["011", "100", "101", "101", "011"], "H": ["101", "101", "111", "101", "101"],
    "I": ["111", "010", "010", "010", "111"], "K": ["101", "101", "110", "101", "101"],
    "L": ["100", "100", "100", "100", "111"], "M": ["101", "111", "111", "101", "101"],
    "N": ["110", "101", "101", "101", "101"], "X": ["101", "101", "010", "101", "101"], "O": ["010", "101", "101", "101", "010"],
    "P": ["110", "101", "110", "100", "100"], "R": ["110", "101", "110", "101", "101"],
    "S": ["011", "100", "010", "001", "110"], "U": ["101", "101", "101", "101", "011"],
    "V": ["101", "101", "101", "101", "010"], "Z": ["111", "001", "010", "100", "111"],
    "W": ["101", "101", "111", "111", "101"], "T": ["111", "010", "010", "010", "010"],
    " ": ["000"] * 5,
}


def label_cells(text):
    """Text -> list of 8x16 cells: glyphs in colour 3 with a colour-1 drop shadow,
    on rows 5-11 of the cell (so a label line is 16 px tall, text centred)."""
    w = 4 * len(text)
    ncell = (w + 7) // 8
    canvas = [[0] * (ncell * 8) for _ in range(16)]
    for i, ch in enumerate(text):
        g = FONT[ch]
        for y in range(5):
            for x in range(3):
                if g[y][x] == "1":
                    X, Y = 4 * i + x, 5 + y
                    canvas[Y][X] = 3
    for y in range(15, -1, -1):                              # shadow (down-right)
        for x in range(ncell * 8 - 1, -1, -1):
            if canvas[y][x] == 0 and y > 0 and x > 0 and canvas[y - 1][x - 1] == 3:
                canvas[y][x] = 1
    return [[row[c * 8:(c + 1) * 8] for row in canvas] for c in range(ncell)], w


def main():
    page0 = bytearray(1024)
    page1 = bytearray(1024)
    inc = ["; Generated by tools/assets/build_radial.py -- do not edit.",
           "; Radial quick menu: wedge order N, NE, E, SE, S, SW, W, NW (clockwise from up).",
           "RADIAL_WEDGES = 8",
           "RADIAL_PLATES_PAGE = 247     ; absolute CHR page (tools/build_chr.py), mapped to R3",
           "RADIAL_LABELS_PAGE = 248     ; mapped to R2"]
    plates, labs, labw, labn = [], [], [], []
    cell0 = 0
    preview = Image.new("RGB", (16 * 8 + 8, 16 * 2 + 40), (40, 40, 40))
    pal = [(0, 0, 0), (60, 140, 255), (10, 30, 90), (200, 240, 255)]
    pp = preview.load()
    for k, (name, glyph) in enumerate(WEDGES):
        if glyph is None:
            plates.append(255)
            continue
        pix = plate(glyph)
        left = [row[:8] for row in pix]
        right = [row[8:] for row in pix]
        page0[cell0 * 32:cell0 * 32 + 32] = cell_bytes(left)
        page0[(cell0 + 1) * 32:(cell0 + 2) * 32] = cell_bytes(right)
        plates.append(cell0)
        for y in range(16):
            for x in range(16):
                pp[k * 16 + x, y] = pal[pix[y][x]]
        cell0 += 2
    # pointer dot (3x3, colour 3 with colour-1 ring), cell after the plates
    dot = [[0] * 8 for _ in range(16)]
    for y in range(5):
        for x in range(5):
            if (x in (0, 4) or y in (0, 4)) and not (x in (0, 4) and y in (0, 4)):
                dot[y][x] = 1
            elif 0 < x < 4 and 0 < y < 4:
                dot[y][x] = 3
    page0[cell0 * 32:cell0 * 32 + 32] = cell_bytes(dot)
    dot_cell = cell0
    assert cell0 < 32
    c1 = 0
    for k, (name, glyph) in enumerate(WEDGES):
        if name is None:
            labs.append(255), labw.append(0), labn.append(0)
            continue
        cells, w = label_cells(name)
        labs.append(c1)
        labw.append(w)
        labn.append(len(cells))
        for i, c in enumerate(cells):
            page1[(c1 + i) * 32:(c1 + i + 1) * 32] = cell_bytes(c)
            for y in range(16):
                for x in range(8):
                    if (c1 + i) * 8 + x < preview.width:
                        pp[(c1 + i) * 8 + x, 20 + y] = pal[c[y][x]]
        c1 += len(cells)
    if '--overview' in sys.argv:
        cells,w=label_cells('START MAP')
        inc += [f'RADIAL_MAP_LABEL = {c1}',f'RADIAL_MAP_CELLS = {len(cells)}',f'RADIAL_MAP_WIDTH = {w}']
        for i,c in enumerate(cells): page1[(c1+i)*32:(c1+i+1)*32]=cell_bytes(c)
        c1+=len(cells)
    assert c1 <= 32, c1
    OUT.write_bytes(bytes(page0 + page1))
    inc += [f"RADIAL_DOT = {dot_cell}",
            "; per wedge: plate cell (first of 2; $FF = no wedge), label first cell, label cells, label width px",
            "radial_plate_cells  = " + str(plates).replace(" ", ""),
            ".define RADIAL_PLATE " + ", ".join(map(str, plates)),
            ".define RADIAL_LAB " + ", ".join(map(str, labs)),
            ".define RADIAL_LABN " + ", ".join(map(str, labn)),
            ".define RADIAL_LABW " + ", ".join(map(str, labw))]
    inc = [l for l in inc if not l.startswith("radial_plate_cells")]
    INC.write_text("\n".join(inc) + "\n")
    PREV.mkdir(parents=True, exist_ok=True)
    preview.resize((preview.width * 4, preview.height * 4), Image.NEAREST).save(PREV / "radial_cells.png")
    print("radial ok", cell0 + 1, "plate cells,", c1, "label cells")


if __name__ == "__main__":
    main()
