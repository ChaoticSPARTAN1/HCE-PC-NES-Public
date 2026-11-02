"""NES sprite helpers: 2C02 palette, colour metric, palette search, quantising,
8x16 cell layout/dedupe and CHR (2bpp planar) encoding/decoding."""
import numpy as np

# Mesen's default NES (2C02) palette, index $00-$3F.
MESEN_RGB = [
    0x666666, 0x002A88, 0x1412A7, 0x3B00A4, 0x5C007E, 0x6E0040, 0x6C0600, 0x561D00,
    0x333500, 0x0B4800, 0x005200, 0x004F08, 0x00404D, 0x000000, 0x000000, 0x000000,
    0xADADAD, 0x155FD9, 0x4240FF, 0x7527FE, 0xA01ACC, 0xB71E7B, 0xB53120, 0x994E00,
    0x6B6D00, 0x388700, 0x0C9300, 0x008F32, 0x007C8D, 0x000000, 0x000000, 0x000000,
    0xFFFEFF, 0x64B0FF, 0x9290FF, 0xC676FF, 0xF36AFF, 0xFE6ECC, 0xFE8170, 0xEA9E22,
    0xBCBE00, 0x88D800, 0x5CE430, 0x45E082, 0x48CDDE, 0x4F4F4F, 0x000000, 0x000000,
    0xFFFEFF, 0xC0DFFF, 0xD3D2FF, 0xE8C8FF, 0xFBC2FF, 0xFEC4EA, 0xFECCC5, 0xF7D8A5,
    0xE4E594, 0xCFEF96, 0xBDF4AB, 0xB3F3CC, 0xB5EBF2, 0xB8B8B8, 0x000000, 0x000000,
]
NES = np.array([((v >> 16) & 255, (v >> 8) & 255, v & 255) for v in MESEN_RGB], dtype=np.float64)
# Usable, de-duplicated entries ($0D blacker-than-black and the $xE/$xF/$1D mirrors of
# black, and $20 (= $30) are excluded; $0F is the canonical black).
USABLE = [i for i in range(64) if (i & 15) <= 12 and i != 0x20] + [0x0F, 0x2D, 0x3D]


def srgb_to_lab(rgb):
    c = np.asarray(rgb, dtype=np.float64)/255
    c = np.where(c <= .04045, c/12.92, ((c+.055)/1.055)**2.4)
    m = np.array([[.4124, .3576, .1805], [.2126, .7152, .0722], [.0193, .1192, .9505]])
    xyz = c@m.T/np.array([.9505, 1., 1.089])
    f = np.where(xyz > .008856, np.cbrt(xyz), 7.787*xyz+16/116)
    return np.stack((116*f[..., 1]-16, 500*(f[..., 0]-f[..., 1]), 200*(f[..., 1]-f[..., 2])), axis=-1)


NES_LAB = srgb_to_lab(NES)


def lab_dist(a, b, chroma=1.0):
    d = a-b
    return d[..., 0]**2+chroma*(d[..., 1]**2+d[..., 2]**2)


# ---------------------------------------------------------------- palettes

def optimise_palettes(cells, npal=2, fixed=None, seed_pals=None, iters=8, chroma=1.0):
    """cells: list of (lab Nx3, weight N) pixel sets, one per 8x16 cell.
    Each cell is rendered with the best of `npal` 3-colour palettes.
    Returns list of palettes (lists of 3 NES indices)."""
    labs = np.concatenate([c[0] for c in cells])
    wts = np.concatenate([c[1] for c in cells])
    owner = np.concatenate([np.full(len(c[0]), i) for i, c in enumerate(cells)])
    ncell = len(cells)
    D = np.stack([lab_dist(labs, NES_LAB[u], chroma) for u in USABLE], axis=1)*wts[:, None]  # N x U
    uidx = {u: i for i, u in enumerate(USABLE)}

    def pal_cost(pal):
        m = D[:, [uidx[c] for c in pal]].min(axis=1)
        return np.bincount(owner, m, minlength=ncell)

    def total(pals):
        return np.min(np.stack([pal_cost(p) for p in pals]), axis=0).sum()

    if seed_pals is None:
        # greedy seed: k-means-ish on luminance bands
        order = np.argsort(labs[:, 0])
        seed_pals = []
        for k in range(npal):
            pal = []
            for q in (.08, .5, .9):
                v = labs[order[int(q*(len(order)-1))]]
                cand = [u for u in USABLE if u not in pal]
                pal.append(min(cand, key=lambda u: lab_dist(v, NES_LAB[u])))
            seed_pals.append(pal)
    pals = [list(p) for p in seed_pals]
    best = total(pals)
    for _ in range(iters):
        improved = False
        for pi in range(npal):
            for slot in range(3):
                if fixed and (pi, slot) in fixed:
                    pals[pi][slot] = fixed[(pi, slot)]
                    continue
                for u in USABLE:
                    if u in pals[pi]:
                        continue
                    old = pals[pi][slot]
                    pals[pi][slot] = u
                    c = total(pals)
                    if c < best-1e-6:
                        best = c
                        improved = True
                    else:
                        pals[pi][slot] = old
        if not improved:
            break
    for p in pals:
        p.sort(key=lambda u: NES_LAB[u][0])  # dark -> light (black, when fixed, stays first)
    return pals, best


# ---------------------------------------------------------------- quantise

BAYER2 = np.array([[0, 2], [3, 1]])/4.0+1/8
BAYER4 = np.array([[0, 8, 2, 10], [12, 4, 14, 6], [3, 11, 1, 9], [15, 7, 13, 5]])/16.0+1/32


def quantise_cell(rgb, alpha, pal, dither=0.0, lock=None, origin=(0, 0), chroma=1.0):
    """rgb HxWx3 (0-255), alpha HxW bool, pal 3 NES indices -> (index image 0..3, error).
    dither: 0 = nearest; >0 = ordered dither between the two nearest colours when the
    pixel lies between them (band width `dither`, 0..0.5). lock: HxW of forced indices (1-3) or 0."""
    lab = srgb_to_lab(rgb)
    plab = NES_LAB[pal]
    d = np.stack([lab_dist(lab, p, chroma) for p in plab], axis=-1)
    order = np.argsort(d, axis=-1)
    a, b = order[..., 0], order[..., 1]
    out = a+1
    if dither > 0:
        pa = np.take_along_axis(plab[None, None].repeat(lab.shape[0], 0).repeat(lab.shape[1], 1), a[..., None, None].repeat(3, -1), 2)[..., 0, :]
        pb = np.take_along_axis(plab[None, None].repeat(lab.shape[0], 0).repeat(lab.shape[1], 1), b[..., None, None].repeat(3, -1), 2)[..., 0, :]
        seg = pb-pa
        t = np.einsum('ijk,ijk->ij', lab-pa, seg)/np.maximum(np.einsum('ijk,ijk->ij', seg, seg), 1e-9)
        h, w = alpha.shape
        yy, xx = np.mgrid[0:h, 0:w]
        thr = BAYER2[(yy+origin[1]) % 2, (xx+origin[0]) % 2]
        # map t in [0.5-dither, 0.5+dither]... only mix when the pixel is genuinely in-between
        mix = (t > .5-dither) & (t < .5+dither) & (np.abs(pa[..., 0]-pb[..., 0]) < 45)
        tt = (t-(.5-dither))/(2*dither)
        use_b = mix & (tt > thr)
        out = np.where(use_b, b+1, out)
    if lock is not None:
        out = np.where(lock > 0, lock, out)
    out = np.where(alpha, out, 0)
    err = float(np.where(alpha, np.take_along_axis(d, (np.maximum(out, 1)-1)[..., None], -1)[..., 0], 0).sum())
    return out.astype(np.uint8), err


# ---------------------------------------------------------------- CHR

def encode_tile(idx8):
    """8x8 array of 0..3 -> 16 bytes (plane 0 then plane 1)"""
    out = bytearray(16)
    for y in range(8):
        lo = hi = 0
        for x in range(8):
            v = int(idx8[y, x])
            lo |= (v & 1) << (7-x)
            hi |= ((v >> 1) & 1) << (7-x)
        out[y] = lo
        out[y+8] = hi
    return bytes(out)


def decode_tile(b):
    t = np.zeros((8, 8), dtype=np.uint8)
    for y in range(8):
        for x in range(8):
            t[y, x] = ((b[y] >> (7-x)) & 1) | (((b[y+8] >> (7-x)) & 1) << 1)
    return t


def encode_cell(cell16):
    return encode_tile(cell16[:8])+encode_tile(cell16[8:])


def cell_key(c):
    return c.tobytes()


class CellBank:
    """Deduplicating store of 8x16 index cells (with H/V flip matching)."""

    def __init__(self, capacity):
        self.capacity = capacity
        self.cells = []
        self.lookup = {}

    def add(self, cell):
        """returns (cell number, attr flip bits)"""
        for flip, img in ((0, cell), (0x40, cell[:, ::-1]), (0x80, cell[::-1, :]), (0xC0, cell[::-1, ::-1])):
            k = cell_key(img)
            if k in self.lookup:
                return self.lookup[k], flip
        n = len(self.cells)
        self.cells.append(cell.copy())
        self.lookup[cell_key(cell)] = n
        return n, 0

    def chr(self, pages=1):
        data = bytearray()
        for c in self.cells:
            data += encode_cell(c)
        assert len(self.cells) <= self.capacity, (len(self.cells), self.capacity)
        data += bytes(1024*pages-len(data))
        return bytes(data)


def oam_tile(bank_reg, cell):
    """OAM tile byte for cell `cell` of the 1 KB bank in MMC3 register R`bank_reg` (2..5)"""
    return (((bank_reg-2)*64+cell*2) | 1) & 0xFF


def tile_to_chr_offset(tile):
    """$1000-table 8x8 tile index (0..255 within $1000-$1FFF) for an 8x16 OAM tile byte"""
    return tile & 0xFE


def structured_palettes(cells, chroma=1.0, grey=(0x00, 0x2D, 0x10, 0x3D, 0x30), extra_pairs=None, hue_bias=None):
    """Exhaustive search over NES-style ramps: SP_a = black + two greys, SP_b = black + a dark
    hue (rows $0x/$1x) + a light hue (rows $2x/$3x). Each cell uses the better palette.
    Returns ([pal_a, pal_b], cost, ranking list)."""
    labs = np.concatenate([c[0] for c in cells])
    wts = np.concatenate([c[1] for c in cells])
    owner = np.concatenate([np.full(len(c[0]), i) for i, c in enumerate(cells)])
    n = len(cells)
    D = {u: lab_dist(labs, NES_LAB[u], chroma)*wts for u in USABLE}

    def cost(pal):
        return np.bincount(owner, np.minimum(np.minimum(D[pal[0]], D[pal[1]]), D[pal[2]]), minlength=n)
    greys = [(0x0F, a, b) for i, a in enumerate(grey) for b in grey[i+1:] if NES_LAB[b][0] > NES_LAB[a][0]+15]
    darks = [u for u in USABLE if 0x01 <= u <= 0x1C and (u & 15) <= 12 and (u & 15) != 0]
    lights = [u for u in USABLE if 0x21 <= u <= 0x3C and (u & 15) <= 12 and (u & 15) != 0]
    hues = [(0x0F, a, b) for a in darks for b in lights] + list(extra_pairs or [])
    gc = {g: cost(g) for g in greys}
    hc = {h: cost(h) for h in hues}
    rank = []
    for g, cg in gc.items():
        for h, ch in hc.items():
            rank.append((float(np.minimum(cg, ch*(1 if hue_bias is None else hue_bias)).sum()), g, h))
    rank.sort()
    _, g, h = rank[0]
    return [list(g), list(h)], rank[0][0], rank[:10]
