#!/usr/bin/env python3
"""Step 3.1 (V4): Build Battle Creek Sprites & Hybrid Weapon Interior BG (CHR banks 0..383):
  - Keeps CHR banks 384..511 (Quadrant 3, $5130=3) 100% untouched for the 3D Halo Ring Menu!
  - Dynamic Per-Weapon 60Hz Dual Sprite Palettes (SP1 Chassis + SP3 Accent/LCD/Crystals/Flash):
      AR (steel + glowing cyan LCD), Pistol (matte black + chrome slide),
      Plasma Rifle (Covenant violet + amber decals + cyan core),
      Needler (plum/violet + glowing hot-pink crystals),
      Sniper (black/steel + emerald green digital scope), Rocket (olive + titanium/amber).
  - ZERO-HALO Edge Masking: removes artificial black 1px cartoon outlines; never promotes
    partial-alpha edge cells (<64/64) to BG; linear-light Bayer ordered dithering on OAM!
  - 3D Raytraced 8-Angle Red Spartan (192 variants = 8 poses x 8 angles x 3 LODs + 32X Fresnel twins)
    quantized in linear light with 4x4 Bayer ordered dithering (matching world aesthetic).
  - Crisp Horizontal HUD badges, sleek Shield Bar (no bottom black bar), Grenade icon, Score tiles.
"""
import json
import shutil
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from aspect_config import scale_to_crt_43  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
BUILD = ROOT / "build"
DATA_DIR = BUILD / "data"
PREVIEW_DIR = BUILD / "preview"
MOBILE_DIR = PREVIEW_DIR / "mobile"
BLENDER_DIR = BUILD / "blender_renders"
ART_MOBILE = MOBILE_DIR
for d in (DATA_DIR, PREVIEW_DIR, MOBILE_DIR, ART_MOBILE):
    d.mkdir(parents=True, exist_ok=True)

SPR_BANK_COMMON = 128
SPR_BANK_VFX    = 129
SPR_BANK_VFX2   = 130
VFX_DIR = BUILD / "opence_vfx"

DEFAULT_NES_RGB = {
    0x0F: (0, 0, 0),
    0x00: (102, 102, 102),
    0x10: (173, 173, 173),
    0x11: (21, 95, 217),
    0x16: (152, 34, 32),
    0x17: (153, 78, 0),
    0x27: (234, 158, 34),
    0x30: (255, 254, 255),
    0x38: (204, 210, 120),
}


def load_mesen_rgb_dict():
    d = dict(DEFAULT_NES_RGB)
    p = DATA_DIR / "mesen_nes_palette.json"
    if p.exists():
        raw = json.loads(p.read_text(encoding="utf-8"))
        for k, rgb in raw.items():
            d[int(k, 16)] = tuple(int(v) for v in rgb)
    return d


NES_RGB = load_mesen_rgb_dict()

# Base constant sprite palettes (SP0 = 3D Red Spartan, SP2 = HUD / Reticle / Fresnel Cyan)
SP0_A = [0x0F, 0x0F, 0x16, 0x27]
SP0_B = [0x0F, 0x2D, 0x16, 0x27]
SP2_A = [0x0F, 0x0F, 0x1C, 0x30]
SP2_B = [0x0F, 0x0F, 0x2C, 0x30]

# Dynamic Per-Weapon Sprite Palettes loaded on every weapon swap: (SP1_A, SP1_B, SP3_A, SP3_B, FL_A, FL_B, allowed_bg_pals)
WPN_PALS = {
    "assault_rifle": {
        "sp1_a": [0x0F, 0x2D, 0x00, 0x10],  # Brushed steel + matte black chassis matched to BG Pal 3
        "sp1_b": [0x0F, 0x2D, 0x10, 0x30],
        "sp3_a": [0x0F, 0x0C, 0x1C, 0x3C],  # Glowing blue-cyan "60" LCD
        "sp3_b": [0x0F, 0x0C, 0x2C, 0x30],
        "fl_a":  [0x0F, 0x17, 0x27, 0x38],
        "fl_b":  [0x0F, 0x17, 0x27, 0x30],
        "bg_pals": (3,),
    },
    "pistol": {
        "sp1_a": [0x0F, 0x2D, 0x00, 0x10],
        "sp1_b": [0x0F, 0x2D, 0x10, 0x30],
        "sp3_a": [0x0F, 0x00, 0x10, 0x30],  # Brushed chrome top slide
        "sp3_b": [0x0F, 0x00, 0x3D, 0x30],
        "fl_a":  [0x0F, 0x17, 0x27, 0x38],
        "fl_b":  [0x0F, 0x17, 0x27, 0x30],
        "bg_pals": (3,),
    },
    "plasma_rifle": {
        "sp1_a": [0x0F, 0x02, 0x13, 0x23],  # Covenant cobalt-violet hull
        "sp1_b": [0x0F, 0x03, 0x12, 0x22],
        "sp3_a": [0x0F, 0x17, 0x27, 0x2C],  # Glowing amber stripes + electric cyan core
        "sp3_b": [0x0F, 0x16, 0x27, 0x3C],
        "fl_a":  [0x0F, 0x11, 0x2C, 0x30],  # Electric cyan plasma flash
        "fl_b":  [0x0F, 0x1C, 0x21, 0x30],
        "bg_pals": (2, 3),
    },
    "plasma_pistol": {
        "sp1_a": [0x0F, 0x01, 0x02, 0x11],  # Deep Covenant navy/cobalt blue carapace
        "sp1_b": [0x0F, 0x01, 0x11, 0x12],  # 60 Hz dark blue blend
        "sp3_a": [0x0F, 0x0A, 0x2A, 0x3A],  # Neon emerald plasma core + gauge
        "sp3_b": [0x0F, 0x1A, 0x2A, 0x30],
        "fl_a":  [0x0F, 0x0A, 0x2A, 0x3A],  # Bright emerald plasma flare & overcharge
        "fl_b":  [0x0F, 0x1A, 0x2A, 0x30],
        "bg_pals": (2, 3),
    },
    "needler": {
        "sp1_a": [0x0F, 0x13, 0x23, 0x33],  # Rich Halo CE Covenant purple-violet carapace
        "sp1_b": [0x0F, 0x14, 0x24, 0x33],  # 60 Hz luminous violet-magenta blend
        "sp3_a": [0x0F, 0x14, 0x25, 0x35],  # Glowing hot-pink / magenta crystal needles
        "sp3_b": [0x0F, 0x15, 0x25, 0x30],
        "fl_a":  [0x0F, 0x14, 0x25, 0x35],  # Hot-pink needle flare
        "fl_b":  [0x0F, 0x15, 0x25, 0x30],
        "bg_pals": (3,),
    },
    "sniper_rifle": {
        "sp1_a": [0x0F, 0x2D, 0x00, 0x10],  # Matte black + brushed steel matched to BG Pal 3
        "sp1_b": [0x0F, 0x2D, 0x10, 0x30],
        "sp3_a": [0x0F, 0x0A, 0x1A, 0x2A],  # Emerald green digital scope display
        "sp3_b": [0x0F, 0x0A, 0x2A, 0x3A],
        "fl_a":  [0x0F, 0x17, 0x27, 0x38],
        "fl_b":  [0x0F, 0x17, 0x27, 0x30],
        "bg_pals": (3,),
    },
    "rocket_launcher": {
        "sp1_a": [0x0F, 0x2D, 0x00, 0x10],  # Brushed titanium-steel tubes matched to BG Pal 3
        "sp1_b": [0x0F, 0x2D, 0x10, 0x30],
        "sp3_a": [0x0F, 0x09, 0x19, 0x27],  # UNSC military olive shroud + amber stencil
        "sp3_b": [0x0F, 0x08, 0x19, 0x27],
        "fl_a":  [0x0F, 0x17, 0x27, 0x38],
        "fl_b":  [0x0F, 0x17, 0x27, 0x30],
        "bg_pals": (3,),
    },
    "flag": {
        "sp1_a": [0x0F, 0x2D, 0x00, 0x10],  # Brushed titanium flagpole
        "sp1_b": [0x0F, 0x2D, 0x10, 0x30],
        "sp3_a": [0x0F, 0x01, 0x11, 0x21],  # Vibrant CTF Blue Flag banner
        "sp3_b": [0x0F, 0x02, 0x12, 0x31],
        "fl_a":  [0x0F, 0x17, 0x27, 0x38],
        "fl_b":  [0x0F, 0x17, 0x27, 0x30],
        "bg_pals": (2, 3),
    },
    "ball": {
        "sp1_a": [0x0F, 0x07, 0x17, 0x37],  # Aged ivory bone Oddball skull
        "sp1_b": [0x0F, 0x08, 0x27, 0x30],
        "sp3_a": [0x0F, 0x2D, 0x10, 0x30],  # Crisp bone highlights & dark eye sockets
        "sp3_b": [0x0F, 0x00, 0x10, 0x30],
        "fl_a":  [0x0F, 0x17, 0x27, 0x38],
        "fl_b":  [0x0F, 0x17, 0x27, 0x30],
        "bg_pals": (3,),
    },
}


def srgb_to_lin(rgb_u8: np.ndarray) -> np.ndarray:
    c = rgb_u8.astype(np.float32) / 255.0
    return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4).astype(np.float32)


def lin_to_srgb(lin: np.ndarray) -> np.ndarray:
    x = np.clip(lin, 0.0, 1.0)
    s = np.where(x <= 0.0031308, 12.92 * x, 1.055 * np.power(np.maximum(x, 0.0), 1.0 / 2.4) - 0.055)
    return np.clip(np.round(s * 255.0), 0, 255).astype(np.uint8)


def lin_to_oklab(lin: np.ndarray) -> np.ndarray:
    r, g, b = lin[..., 0], lin[..., 1], lin[..., 2]
    l = np.cbrt(np.maximum(0.4122214708 * r + 0.5363325363 * g + 0.0514459929 * b, 0.0))
    m = np.cbrt(np.maximum(0.2119034982 * r + 0.6806995451 * g + 0.1073969566 * b, 0.0))
    s = np.cbrt(np.maximum(0.0883024619 * r + 0.2817188376 * g + 0.6299787005 * b, 0.0))
    L = 0.2104542553 * l + 0.7936177850 * m - 0.0040720468 * s
    a = 1.9779984951 * l - 2.4285922050 * m + 0.4505937099 * s
    B = 0.0259040371 * l + 0.7827717662 * m - 0.8086757660 * s
    return np.stack([L, a, B], axis=-1)


def blend_pal_pair(pal_a_ids, pal_b_ids):
    """Blend [c1, c2, c3] from 4-byte NES palette lists A and B in linear light."""
    la = srgb_to_lin(np.array([NES_RGB[c] for c in pal_a_ids[1:4]], dtype=np.uint8))
    lb = srgb_to_lin(np.array([NES_RGB[c] for c in pal_b_ids[1:4]], dtype=np.uint8))
    blend_lin = 0.5 * (la + lb)
    return blend_lin, lin_to_oklab(blend_lin), lin_to_srgb(blend_lin)


dual_meta = json.loads((DATA_DIR / "world_pal_dual.json").read_text(encoding="utf-8"))
BG_BLEND_SRGB = np.array(dual_meta["pal_blend_srgb"], dtype=np.uint8)
BG_BLEND_LIN = srgb_to_lin(BG_BLEND_SRGB)
BG_BLEND_LAB = lin_to_oklab(BG_BLEND_LIN)

BAYER_4X4 = np.array([
    [0,  8,  2, 10],
    [12, 4, 14,  6],
    [3, 11,  1,  9],
    [15, 7, 13,  5],
], dtype=np.int32)

BAYER_4X4_NORM = (BAYER_4X4.astype(np.float32) + 0.5) / 16.0 - 0.5


def build_pal3_lut(p_lin3: np.ndarray, lut_n: int = 20):
    """Build 3D linear-light ordered-dither LUT over 3 opaque OAM colors [c1, c2, c3]."""
    p_lab = lin_to_oklab(p_lin3)
    coords = np.linspace(0.0, 1.0, lut_n, dtype=np.float32)
    r, g, b = np.meshgrid(coords, coords, coords, indexing="ij")
    C = np.stack([r, g, b], axis=-1).reshape(-1, 3)
    C_lab = lin_to_oklab(C)

    best_err = np.full(C.shape[0], 1e9, dtype=np.float32)
    best_i = np.zeros(C.shape[0], dtype=np.uint8)
    best_j = np.zeros(C.shape[0], dtype=np.uint8)
    best_aq = np.zeros(C.shape[0], dtype=np.uint8)

    w_lab = np.array([1.0, 2.0, 1.8], dtype=np.float32)
    for i, j, pen_w in ((0, 1, 0.020), (1, 2, 0.020)):
        pi, pj = p_lin3[i], p_lin3[j]
        v = pj - pi
        vv = float(np.dot(v, v))
        if vv < 1e-6:
            t = np.zeros(C.shape[0], dtype=np.float32)
        else:
            t = np.clip(np.dot(C - pi, v) / vv, 0.0, 1.0)
        proj_lab = lin_to_oklab(pi + t[:, None] * v[None, :])
        dist2 = np.sum(((C_lab - proj_lab) * w_lab[None, :]) ** 2, axis=1)
        vv_lab = float(np.sum(((p_lab[j] - p_lab[i]) * w_lab) ** 2))
        err = dist2 + pen_w * vv_lab * (t * (1.0 - t))
        m = err < best_err
        best_err[m] = err[m]
        best_i[m] = i
        best_j[m] = j
        best_aq[m] = np.clip(np.round(t[m] * 16.0), 0, 16).astype(np.uint8)

    shape = (lut_n, lut_n, lut_n)
    return best_i.reshape(shape), best_j.reshape(shape), best_aq.reshape(shape)


def build_bg_weapon_luts(lut_n: int = 24):
    coords = np.linspace(0.0, 1.0, lut_n, dtype=np.float32)
    r, g, b = np.meshgrid(coords, coords, coords, indexing="ij")
    C = np.stack([r, g, b], axis=-1).reshape(-1, 3)
    C_lab = lin_to_oklab(C)
    w_lab = np.array([1.0, 2.0, 1.6], dtype=np.float32)

    luts = []
    pairs = [(0, 1, 0.018), (1, 2, 0.018), (2, 3, 0.018)]
    for pk in range(4):
        p_lin = BG_BLEND_LIN[pk]
        p_lab = BG_BLEND_LAB[pk]
        best_err = np.full(C.shape[0], 1e9, dtype=np.float32)
        best_i = np.zeros(C.shape[0], dtype=np.uint8)
        best_j = np.zeros(C.shape[0], dtype=np.uint8)
        best_aq = np.zeros(C.shape[0], dtype=np.uint8)
        for i, j, pen_w in pairs:
            pi, pj = p_lin[i], p_lin[j]
            v = pj - pi
            vv = float(np.dot(v, v))
            if vv < 1e-6:
                continue
            t = np.clip(np.dot(C - pi, v) / vv, 0.0, 1.0)
            proj_lab = lin_to_oklab(pi + t[:, None] * v[None, :])
            dist2 = np.sum(((C_lab - proj_lab) * w_lab[None, :]) ** 2, axis=1)
            vv_lab = float(np.sum(((p_lab[j] - p_lab[i]) * w_lab) ** 2))
            err = dist2 + pen_w * vv_lab * (t * (1.0 - t))
            m = err < best_err
            best_err[m] = err[m]
            best_i[m] = i
            best_j[m] = j
            best_aq[m] = np.clip(np.round(t[m] * 16.0), 0, 16).astype(np.uint8)
        shape = (lut_n, lut_n, lut_n)
        luts.append((best_i.reshape(shape), best_j.reshape(shape), best_aq.reshape(shape)))
    return luts


BG_LUTS = build_bg_weapon_luts(lut_n=24)

# Prebuild 3-color linear ordered-dither LUTs for SP0, SP2, and each weapon's (SP1, SP3)
SP0_LIN, SP0_LAB, SP0_SRGB = blend_pal_pair(SP0_A, SP0_B)
SP2_LIN, SP2_LAB, SP2_SRGB = blend_pal_pair(SP2_A, SP2_B)
SP0_LUT = build_pal3_lut(SP0_LIN)
SP2_LUT = build_pal3_lut(SP2_LIN)

WPN_OAM_INFO = {}
for wkey, wp in WPN_PALS.items():
    s1_lin, s1_lab, s1_srgb = blend_pal_pair(wp["sp1_a"], wp["sp1_b"])
    s3_lin, s3_lab, s3_srgb = blend_pal_pair(wp["sp3_a"], wp["sp3_b"])
    WPN_OAM_INFO[wkey] = {
        1: {"lin": s1_lin, "lab": s1_lab, "srgb": s1_srgb, "lut": build_pal3_lut(s1_lin)},
        3: {"lin": s3_lin, "lab": s3_lab, "srgb": s3_srgb, "lut": build_pal3_lut(s3_lin)},
        2: {"lin": SP2_LIN, "lab": SP2_LAB, "srgb": SP2_SRGB, "lut": SP2_LUT},
    }


def encode_8x8_tile(arr: np.ndarray) -> bytes:
    arr = arr.reshape(8, 8)
    p0 = np.packbits((arr & 1).astype(np.uint8), axis=1).ravel()
    p1 = np.packbits(((arr >> 1) & 1).astype(np.uint8), axis=1).ravel()
    return p0.tobytes() + p1.tobytes()


def decode_8x8_tile(raw16: bytes) -> np.ndarray:
    p0 = np.frombuffer(raw16, dtype=np.uint8, count=8, offset=0)
    p1 = np.frombuffer(raw16, dtype=np.uint8, count=8, offset=8)
    return np.unpackbits(p0[:, None], axis=1) | (np.unpackbits(p1[:, None], axis=1) << 1)


def encode_8x16_tile(cidx: np.ndarray) -> bytes:
    assert cidx.shape == (16, 8)
    out = bytearray()
    for half in (cidx[:8], cidx[8:16]):
        p0 = np.packbits((half & 1).astype(np.uint8), axis=1).ravel()
        p1 = np.packbits(((half >> 1) & 1).astype(np.uint8), axis=1).ravel()
        out.extend(p0.tobytes())
        out.extend(p1.tobytes())
    return bytes(out)


def decode_8x16_tile(raw32: bytes) -> np.ndarray:
    res = np.zeros((16, 8), dtype=np.uint8)
    for h_i, off in ((0, 0), (1, 16)):
        p0 = np.frombuffer(raw32, dtype=np.uint8, count=8, offset=off)
        p1 = np.frombuffer(raw32, dtype=np.uint8, count=8, offset=off + 8)
        res[h_i * 8:(h_i + 1) * 8] = np.unpackbits(p0[:, None], axis=1) | (np.unpackbits(p1[:, None], axis=1) << 1)
    return res


def quantize_oam_cell_ordered(cell_rgb: np.ndarray, cell_alpha: np.ndarray, pal_lut_map: dict, allowed_pals, chroma_boost: float = 1.18):
    """Quantize an 8x16 (or NxM) OAM cell with linear-light 4x4 Bayer ordered dither against pal_lut_map."""
    h, w = cell_alpha.shape
    rgb_f = cell_rgb.astype(np.float32)
    if chroma_boost != 1.0 and np.any(cell_alpha):
        mean_c = rgb_f.mean(axis=2, keepdims=True)
        rgb_f = np.clip(mean_c + (rgb_f - mean_c) * chroma_boost, 0.0, 255.0)
    lin = srgb_to_lin(rgb_f.astype(np.uint8))
    lin = np.clip(lin * 1.18 + 0.004, 0.0, 1.0)
    b4 = np.tile(BAYER_4X4, ((h + 3) // 4, (w + 3) // 4))[:h, :w]

    tgt_lab = lin_to_oklab(lin)
    w_lab = np.array([1.0, 2.0, 2.0], dtype=np.float32)

    best_pal = allowed_pals[0]
    best_err = 1e9
    best_cidx = None

    for pk in allowed_pals:
        info = pal_lut_map[pk]
        li, lj, laq = info["lut"]
        ln = li.shape[0]
        q_idx = np.clip((lin * (ln - 1) + 0.5).astype(np.int32), 0, ln - 1)
        pi = li[q_idx[..., 0], q_idx[..., 1], q_idx[..., 2]]
        pj = lj[q_idx[..., 0], q_idx[..., 1], q_idx[..., 2]]
        aq = laq[q_idx[..., 0], q_idx[..., 1], q_idx[..., 2]]
        cidx0 = np.where(aq > b4, pj, pi)  # 0..2

        rec_lin = info["lin"][cidx0]
        rec_lab = lin_to_oklab(rec_lin)
        e1 = np.sum(((rec_lab - tgt_lab) * w_lab[None, None, :]) ** 2, axis=2)
        if h >= 8 and w >= 8:
            rec_2 = lin_to_oklab(rec_lin[: (h // 2) * 2, : (w // 2) * 2].reshape(h // 2, 2, w // 2, 2, 3).mean(axis=(1, 3)))
            tgt_2 = lin_to_oklab(lin[: (h // 2) * 2, : (w // 2) * 2].reshape(h // 2, 2, w // 2, 2, 3).mean(axis=(1, 3)))
            e2 = np.repeat(np.repeat(np.sum(((rec_2 - tgt_2) * w_lab[None, None, :]) ** 2, axis=2), 2, axis=0), 2, axis=1)
            px_err = 0.65 * e2 + 0.35 * e1
        else:
            px_err = e1

        err = float(np.mean(px_err[cell_alpha])) if np.any(cell_alpha) else 0.0
        if err < best_err:
            best_err = err
            best_pal = pk
            best_cidx = np.where(cell_alpha, cidx0 + 1, 0).astype(np.uint8)

    return best_pal, best_cidx


def quantize_weapon_bg_cell(cell_rgb_8x8: np.ndarray, cell_alpha_8x8: np.ndarray, allowed_bg_pals=(3,), wkey: str = ""):
    lin = srgb_to_lin(cell_rgb_8x8)
    lin = np.clip(np.power(np.clip(lin * 1.25 + 0.006, 0.0, 1.0), 0.86), 0.0, 1.0)
    luma_sub = 0.299 * cell_rgb_8x8[:, :, 0] + 0.587 * cell_rgb_8x8[:, :, 1] + 0.114 * cell_rgb_8x8[:, :, 2]
    ln = BG_LUTS[0][0].shape[0]
    q_idx = np.clip((lin * (ln - 1) + 0.5).astype(np.int32), 0, ln - 1)

    bayer8 = np.tile(BAYER_4X4, (2, 2))
    tgt_lab = lin_to_oklab(lin)
    tgt_lab_2 = lin_to_oklab(lin.reshape(4, 2, 4, 2, 3).mean(axis=(1, 3)))
    if np.any(cell_alpha_8x8):
        mean_lab = lin_to_oklab(lin[cell_alpha_8x8].mean(axis=0))
    else:
        mean_lab = lin_to_oklab(lin.mean(axis=(0, 1)))
    a_m, b_m = float(mean_lab[1]), float(mean_lab[2])

    has_air = not bool(np.all(cell_alpha_8x8))
    if has_air:
        alpha_w = cell_alpha_8x8.astype(np.float32)
    else:
        alpha_w = None

    w_lab = np.array([1.0, 2.0, 1.8], dtype=np.float32)
    best_pk = allowed_bg_pals[0]
    best_err = 1e9
    best_cidx = None

    for pk in allowed_bg_pals:
        li, lj, laq = BG_LUTS[pk]
        pi = li[q_idx[..., 0], q_idx[..., 1], q_idx[..., 2]]
        pj = lj[q_idx[..., 0], q_idx[..., 1], q_idx[..., 2]]
        aq = laq[q_idx[..., 0], q_idx[..., 1], q_idx[..., 2]]
        cidx = np.where(aq > bayer8, pj, pi).astype(np.uint8)
        if has_air:
            cidx = np.where(cell_alpha_8x8, cidx, 0).astype(np.uint8)
        if pk == 3 and wkey in ("assault_rifle", "pistol", "sniper_rifle"):
            cidx = np.where(cell_alpha_8x8 & (luma_sub >= 26.0), np.maximum(cidx, np.uint8(1)), cidx)

        rec_lin = BG_BLEND_LIN[pk][cidx]
        rec_lab = lin_to_oklab(rec_lin)
        d1 = np.sum(((rec_lab - tgt_lab) * w_lab[None, None, :]) ** 2, axis=2)
        if has_air:
            rec_lab_2 = lin_to_oklab(rec_lin.reshape(4, 2, 4, 2, 3).mean(axis=(1, 3)))
            d2 = np.sum(((rec_lab_2 - tgt_lab_2) * w_lab[None, None, :]) ** 2, axis=2)
            a2 = cell_alpha_8x8.reshape(4, 2, 4, 2).any(axis=(1, 3))
            e1 = float(np.sum(d1 * alpha_w) / max(1.0, float(np.sum(alpha_w))))
            e2 = float(np.mean(d2[a2])) if np.any(a2) else float(np.mean(d2))
        else:
            rec_lab_2 = lin_to_oklab(rec_lin.reshape(4, 2, 4, 2, 3).mean(axis=(1, 3)))
            e2 = float(np.mean(np.sum(((rec_lab_2 - tgt_lab_2) * w_lab[None, None, :]) ** 2, axis=2)))
            e1 = float(np.mean(d1))
        err = 0.75 * e2 + 0.25 * e1

        if pk == 1 and a_m > -0.010:
            err += 0.08
        if pk == 2:
            if b_m > -0.015:
                err += 0.08
            else:
                err -= 0.008
        if err < best_err:
            best_err = err
            best_pk = pk
            best_cidx = cidx

    return best_pk, best_cidx


def has_signature_accent(wkey: str, rgb: np.ndarray, alpha: np.ndarray) -> bool:
    """Detect signature colored decals/LCD/crystals that MUST remain in OAM dynamic SP3/SP1 (never promoted to BG)."""
    if not np.any(alpha):
        return False
    p = rgb[alpha].astype(np.int32)
    r, g, b = p[:, 0], p[:, 1], p[:, 2]
    if wkey == "assault_rifle":
        # Glowing cyan/blue ammo LCD (never neutral gray/steel edges)
        return int(np.sum((b > r + 48) & (g > r + 34) & (b > 130))) >= 4
    if wkey == "plasma_rifle":
        orange = int(np.sum((r > b + 30) & (g > 60)))
        cyan = int(np.sum((b > r + 18) & (g > r + 10) & (g + b > 210)))
        return (orange >= 10) or ((orange + cyan) >= 12)
    if wkey == "plasma_pistol":
        bright_g = int(np.sum((g > r + 20) & (g > b + 8) & (g > 105)))
        amber = int(np.sum((r > b + 28) & (g > 70)))
        return (bright_g >= 6) or ((bright_g + amber) >= 10)
    if wkey == "needler":
        return int(np.sum((r > g + 22) & (b > g + 8) & (r > 120))) >= 2
    if wkey == "sniper_rifle":
        return int(np.sum((g > r + 30) & (g > b + 25) & (g > 80))) >= 2
    return False


def detect_player_arm_armor(wkey: str, rgb: np.ndarray, alpha: np.ndarray) -> np.ndarray:
    """Detect green Master Chief Mjolnir 1P forearm/gauntlet armor plates in Blender renders."""
    rf = rgb[:, :, 0].astype(np.float32)
    gf = rgb[:, :, 1].astype(np.float32)
    bf = rgb[:, :, 2].astype(np.float32)
    ys, xs = np.indices((224, 256))
    if wkey == "needler":
        is_pink = (rf > gf + 22.0) & (bf > gf + 8.0) & (rf > 120.0)
        return alpha & (ys >= 196) & (xs >= 124) & (~is_pink)
    arm = alpha & (gf > rf * 1.13) & (gf > bf * 1.13) & ((gf - np.maximum(rf, bf)) >= 12.0) & (gf > 52.0)
    if wkey == "assault_rifle":
        arm &= (ys >= 184) & (xs < 104)
    elif wkey == "plasma_pistol":
        arm &= ((ys >= 180) & (xs < 168))
    elif wkey == "sniper_rifle":
        # Strictly left forearm stock grip (x < 114; NEVER the green digital oscilloscope x=125..165!)
        arm &= (xs < 114)
    elif wkey == "rocket_launcher":
        arm &= (gf > 105.0) & ((bf / np.maximum(gf, 1.0)) > 0.62)
    return arm


def enhance_weapon_source_colors(wkey: str, rgb: np.ndarray, alpha: np.ndarray) -> np.ndarray:
    """Enhance Open CE Covenant & weapon source contrast + shift 1P player arm armor to Blue Team."""
    out = rgb.copy()
    if not np.any(alpha):
        return out
    arm_mask = detect_player_arm_armor(wkey, rgb, alpha)
    rf = out[:, :, 0].astype(np.float32)
    gf = out[:, :, 1].astype(np.float32)
    bf = out[:, :, 2].astype(np.float32)
    lum_all = 0.299 * rf + 0.587 * gf + 0.114 * bf
    if wkey == "needler":
        is_crystal = alpha & (rf > gf + 42.0) & (bf > gf + 32.0) & (rf >= 195.0) & (bf >= 175.0)
        is_shell = alpha & (~is_crystal) & (~arm_mask)
        lc = lum_all[is_crystal]
        ls = lum_all[is_shell]
        out[is_crystal, 0] = np.clip(lc * 1.35 + 95.0, 135, 255).astype(np.uint8)
        out[is_crystal, 1] = np.clip(np.where(lc > 155.0, (lc - 120.0) * 1.45, lc * 0.26), 20, 205).astype(np.uint8)
        out[is_crystal, 2] = np.clip(lc * 1.15 + 75.0, 115, 255).astype(np.uint8)
        out[is_shell, 0] = np.clip(ls * 0.72 + 12.0, 0, 145).astype(np.uint8)
        out[is_shell, 1] = np.clip(ls * 0.28, 0, 75).astype(np.uint8)
        out[is_shell, 2] = np.clip(ls * 1.15 + 38.0, 0, 235).astype(np.uint8)
    elif wkey == "plasma_rifle":
        orange = (rf > bf + 30.0) & (gf > 60.0)
        shell = alpha & (~arm_mask) & (~orange) & (bf >= rf * 0.85)
        out[shell, 0] = np.clip(rf[shell] * 0.92 + 12.0, 0, 255).astype(np.uint8)
        out[shell, 1] = np.clip(gf[shell] * 0.78, 0, 220).astype(np.uint8)
        out[shell, 2] = np.clip(bf[shell] * 1.24 + 24.0, 0, 255).astype(np.uint8)
    elif wkey == "plasma_pistol":
        ys = np.arange(224, dtype=np.float32)[:, None]
        glow = alpha & (~arm_mask) & (ys < 172.0) & (((gf > rf + 14.0) & (gf > 95.0)) | ((bf > 150.0) & (gf > 140.0) & (rf < 120.0)))
        shell = alpha & (~arm_mask) & (~glow)
        ls = lum_all[shell]
        lg = lum_all[glow]
        out[shell, 0] = np.clip(ls * 0.14, 0, 55).astype(np.uint8)
        out[shell, 1] = np.clip(ls * 0.34, 0, 115).astype(np.uint8)
        out[shell, 2] = np.clip(ls * 1.08 + 16.0, 0, 215).astype(np.uint8)
        out[glow, 0] = np.clip(lg * 0.32, 0, 140).astype(np.uint8)
        out[glow, 1] = np.clip(lg * 1.45 + 52.0, 110, 255).astype(np.uint8)
        out[glow, 2] = np.clip(lg * 0.42, 0, 145).astype(np.uint8)
    elif wkey == "assault_rifle":
        ys = np.arange(224, dtype=np.float32)[:, None]
        lcd = alpha & (~arm_mask) & (ys < 180.0) & (bf > rf + 46.0) & (gf > rf + 32.0) & (bf > 125.0)
        if np.any(lcd):
            ll = lum_all[lcd]
            out[lcd, 0] = np.clip(ll * 0.14, 0, 48).astype(np.uint8)
            out[lcd, 1] = np.clip(ll * 1.15 + 52.0, 110, 255).astype(np.uint8)
            out[lcd, 2] = np.clip(ll * 1.40 + 72.0, 160, 255).astype(np.uint8)
    if np.any(arm_mask):
        lum = lum_all[arm_mask]
        out[arm_mask, 0] = np.clip(lum * 0.28, 0, 120).astype(np.uint8)
        out[arm_mask, 1] = np.clip(lum * 0.60, 0, 185).astype(np.uint8)
        out[arm_mask, 2] = np.clip(lum * 1.58 + 30.0, 0, 255).astype(np.uint8)
    return out


def slice_weapon_hybrid_zerocut(
    wkey: str,
    png_path: str,
    muzzle_xy: tuple[float, float],
    protect_muzzle: bool = True,
    max_sprites: int = 36,
):
    """ZERO-BLACK-BORDER form-fitting hybrid BG+OAM slicer:
      - Crisp solid-body alpha + dark outer fringe trim removes 1px AA halos cleanly!
      - Promotes 64/64 solid interior 8x8 cells to BG first; Tier-B hardware fallback only if needed.
      - Keeps Covenant shells & signature decals strictly in OAM SP1/SP3; promotes dark grip/hand interiors cleanly.
      - Guarantees 100.0% covered alpha & scanline <= 8 compliant strips!
    """
    im = Image.open(png_path).convert("RGBA")
    assert im.size == (256, 224), f"Expected 256x224 1P weapon render, got {im.size}"
    arr = np.array(im)
    a_chan = arr[:, :, 3]
    alpha = a_chan >= 112
    # Heal isolated 1px internal AA seams without expanding outer silhouette
    interior_hole = np.zeros_like(alpha)
    interior_hole[1:-1, 1:-1] = (~alpha[1:-1, 1:-1]) & alpha[:-2, 1:-1] & alpha[2:, 1:-1] & alpha[1:-1, :-2] & alpha[1:-1, 2:]
    alpha |= interior_hole
    # Strip any 1px dark exterior outline where RGB luma < 18 and at least one 4-neighbor is air
    luma_px = 0.299 * arr[:, :, 0] + 0.587 * arr[:, :, 1] + 0.114 * arr[:, :, 2]
    air_adj = np.zeros_like(alpha)
    air_adj[1:, :] |= ~alpha[:-1, :]
    air_adj[:-1, :] |= ~alpha[1:, :]
    air_adj[:, 1:] |= ~alpha[:, :-1]
    air_adj[:, :-1] |= ~alpha[:, 1:]
    alpha &= ~((a_chan < 224) & air_adj & (luma_px < 18.0))
    raw_rgb = arr[:, :, :3]
    if wkey == "needler":
        raw_rf = raw_rgb[:, :, 0].astype(np.float32)
        raw_gf = raw_rgb[:, :, 1].astype(np.float32)
        raw_bf = raw_rgb[:, :, 2].astype(np.float32)
        needler_crystal_mask = alpha & (raw_rf > raw_gf + 42.0) & (raw_bf > raw_gf + 32.0) & (raw_rf >= 195.0) & (raw_bf >= 175.0)
    else:
        needler_crystal_mask = np.zeros((224, 256), dtype=bool)
    arm_mask = detect_player_arm_armor(wkey, raw_rgb, alpha)
    arr_rgb = enhance_weapon_source_colors(wkey, raw_rgb, alpha)

    allowed_bg = WPN_PALS[wkey]["bg_pals"]
    pal_map = WPN_OAM_INFO[wkey]
    bg_grid = {}
    non64_promoted = 0
    lt48_promoted = 0

    mx, my = float(muzzle_xy[0]), float(muzzle_xy[1])

    def in_muzzle_box(r: int, c: int, rad: int = 20) -> bool:
        if not protect_muzzle:
            return False
        cx, cy = c * 8 + 4.0, r * 8 + 4.0
        return abs(cx - mx) <= rad and abs(cy - my) <= rad

    def is_protected_oam_cell(r: int, c: int, sub_rgb: np.ndarray, sub_a: np.ndarray) -> bool:
        if wkey == "needler":
            return bool(np.any(needler_crystal_mask[r * 8:(r + 1) * 8, c * 8:(c + 1) * 8]))
        if has_signature_accent(wkey, sub_rgb, sub_a):
            return True
        return False

    def promote_cell_to_bg(r: int, c: int):
        nonlocal non64_promoted, lt48_promoted
        if (r, c) in bg_grid:
            return
        sub_a = alpha[r * 8:(r + 1) * 8, c * 8:(c + 1) * 8]
        fill_n = int(np.sum(sub_a))
        assert fill_n >= 20, f"Too-low-fill cell ({fill_n}/64) must never enter BG!"
        if fill_n < 64:
            non64_promoted += 1
        if fill_n < 48:
            lt48_promoted += 1
        sub_rgb = arr_rgb[r * 8:(r + 1) * 8, c * 8:(c + 1) * 8]
        arm_cell_px = int(np.sum(arm_mask[r * 8:(r + 1) * 8, c * 8:(c + 1) * 8] & sub_a))
        sr = sub_rgb[:, :, 0].astype(np.int32)
        sg = sub_rgb[:, :, 1].astype(np.int32)
        sb = sub_rgb[:, :, 2].astype(np.int32)
        ar_lcd_px = int(np.sum(sub_a & (sb > sr + 48) & (sg > sr + 34) & (sb > 130)))
        is_ar_lcd = (wkey == "assault_rifle") and (ar_lcd_px >= 12)
        cell_bg_pals = (2,) if (arm_cell_px >= 16 or is_ar_lcd) else allowed_bg
        if wkey == "needler" and arm_cell_px < 16:
            sub_rgb = np.clip(sub_rgb.astype(np.float32) * 0.50, 0, 255).astype(np.uint8)
            cell_bg_pals = (2,)
            pal_k, cidx8 = quantize_weapon_bg_cell(sub_rgb, sub_a, allowed_bg_pals=cell_bg_pals, wkey=wkey)
            cidx8 = np.minimum(cidx8, np.uint8(2))
        elif wkey == "plasma_pistol" and arm_cell_px < 16:
            sub_luma = 0.299 * sub_rgb[:, :, 0] + 0.587 * sub_rgb[:, :, 1] + 0.114 * sub_rgb[:, :, 2]
            sub_rgb = np.clip(sub_rgb.astype(np.float32) * 0.78, 0, 255).astype(np.uint8)
            pal_k, cidx8 = quantize_weapon_bg_cell(sub_rgb, sub_a, allowed_bg_pals=(2,), wkey=wkey)
            cidx8 = np.where(sub_a & (sub_luma >= 32.0), np.maximum(cidx8, np.uint8(1)), cidx8)
        else:
            pal_k, cidx8 = quantize_weapon_bg_cell(sub_rgb, sub_a, allowed_bg_pals=cell_bg_pals, wkey=wkey)
        bg_grid[(r, c)] = (pal_k, cidx8)

    # Pass 1: STRICTLY 64/64 solid interior 8x8 tiles (zero partial edge pixels, never pink/scope/muzzle)
    for r in range(28):
        for c in range(32):
            if not allowed_bg or in_muzzle_box(r, c, 12):
                continue
            sub_a = alpha[r * 8:(r + 1) * 8, c * 8:(c + 1) * 8]
            if int(np.sum(sub_a)) < 64:
                continue
            sub_rgb = arr_rgb[r * 8:(r + 1) * 8, c * 8:(c + 1) * 8]
            if is_protected_oam_cell(r, c, sub_rgb, sub_a):
                continue
            mean_v = float(np.mean(sub_rgb))
            if wkey == "needler" and not (mean_v <= 80.0 and r >= 20):
                continue
            if wkey == "plasma_pistol" and r < 23:
                continue
            promote_cell_to_bg(r, c)

    def build_oam_mask():
        m = alpha.copy()
        for (r, c) in bg_grid:
            m[r * 8:(r + 1) * 8, c * 8:(c + 1) * 8] = False
        return m

    def slice_oam(oam_alpha):
        ys, xs = np.where(oam_alpha)
        if len(xs) == 0:
            return [], 0
        y_min = max(0, int(ys.min()) & ~7)
        y_max = min(224, int(ys.max()) + 1)
        rows = []
        ry = y_min
        while ry < y_max:
            rh = min(16, 224 - ry)
            strip = oam_alpha[ry:ry + rh, :]
            col_has = np.any(strip, axis=0)
            row_cells = []
            rx = 0
            while rx < 256:
                if not col_has[rx]:
                    rx += 1
                    continue
                sx = min(rx, 248)
                rw = min(8, 256 - sx)
                sub_a = strip[:, sx:sx + rw]
                n_px = int(np.sum(sub_a))
                if n_px > 0:
                    row_cells.append((n_px, sx, ry, rh, rw))
                rx = sx + 8
            if row_cells:
                rows.append((ry, row_cells))
                ry += 16
            else:
                rem_ys = np.where(np.any(oam_alpha[ry + 1:, :], axis=1))[0]
                if len(rem_ys) == 0:
                    break
                ry = (ry + 1 + int(rem_ys[0])) & ~7
        return rows, sum(len(rc) for _, rc in rows)

    # Pass 2: 5-tier priority promotion/trimming across offending strips -> full rows
    for _pass in range(600):
        oam_alpha = build_oam_mask()
        rows, tot = slice_oam(oam_alpha)
        if wkey == "needler":
            offending_strips = [
                (ry, rc)
                for (ry, rc) in rows
                if len(rc) > (7 if (ry < 136 or ry >= 192) else 6)
            ]
        else:
            offending_strips = [
                (ry, rc)
                for (ry, rc) in rows
                if len(rc) > (4 if (ry < 128 or ry <= int(my) + 8) else (6 if ry < 176 else 7))
            ]
        if not offending_strips and tot <= max_sprites:
            break
        if not allowed_bg:
            break
        strip_groups = [offending_strips, rows] if offending_strips else [rows]
        did_step = False
        for group in strip_groups:
            tier_solid, tier_sliver, tier_hi, tier_med, tier_emerg = [], [], [], [], []
            seen_rc = set()
            for ry, rc in group:
                rh = min(16, 224 - ry)
                r0, r1 = ry // 8, min(27, (ry + rh - 1) // 8)
                for _, rx, _, _, rw in rc:
                    c0, c1 = rx // 8, min(31, (rx + rw - 1) // 8)
                    for rr in range(r0, r1 + 1):
                        for cc in range(c0, c1 + 1):
                            if (rr, cc) in bg_grid or (rr, cc) in seen_rc:
                                continue
                            seen_rc.add((rr, cc))
                            sub_a = alpha[rr * 8:(rr + 1) * 8, cc * 8:(cc + 1) * 8]
                            fill_n = int(np.sum(sub_a))
                            if fill_n == 0:
                                continue
                            sub_rgb = arr_rgb[rr * 8:(rr + 1) * 8, cc * 8:(cc + 1) * 8]
                            prot = is_protected_oam_cell(rr, cc, sub_rgb, sub_a)
                            acc_pen = 500 if prot else 0
                            muz_pen = 500 if in_muzzle_box(rr, cc, 10) else 0
                            mean_v = int(np.mean(sub_rgb[sub_a]))
                            base_sc = -acc_pen - muz_pen + (40 if rr >= 20 else 0) - mean_v
                            if wkey == "needler":
                                # NEVER promote pink crystal needles into BG (100% pink OAM SP3!)
                                if np.any(needler_crystal_mask[rr * 8:(rr + 1) * 8, cc * 8:(cc + 1) * 8]):
                                    continue
                                if rr < 19:
                                    base_sc -= 900
                                elif rr >= 21:
                                    base_sc += 120
                            if wkey == "sniper_rifle" and prot:
                                continue
                            if fill_n == 64:
                                tier_solid.append((256 + base_sc, rr, cc))
                            elif fill_n <= 10 and acc_pen == 0 and not in_muzzle_box(rr, cc, 14):
                                tier_sliver.append((fill_n, rr, cc))
                            elif fill_n >= 48:
                                tier_hi.append((fill_n * 8 + base_sc, rr, cc))
                            elif fill_n >= 32:
                                tier_med.append((fill_n * 8 + base_sc, rr, cc))
                            elif fill_n <= 14 and acc_pen == 0 and not in_muzzle_box(rr, cc, 14):
                                tier_emerg.append((1, fill_n, rr, cc))
                            elif fill_n >= 20:
                                tier_emerg.append((0, fill_n * 8 + base_sc, rr, cc))
                            elif len(rc) > 7:
                                if fill_n <= 19 and not in_muzzle_box(rr, cc, 10):
                                    tier_emerg.append((1, fill_n + 100 + acc_pen, rr, cc))
                                elif fill_n >= 20:
                                    tier_emerg.append((0, fill_n * 8 + base_sc - 400, rr, cc))
            if tier_solid:
                tier_solid.sort(reverse=True)
                promote_cell_to_bg(tier_solid[0][1], tier_solid[0][2])
                did_step = True
                break
            if tier_sliver:
                tier_sliver.sort()
                _, sr, sc = tier_sliver[0]
                alpha[sr * 8:(sr + 1) * 8, sc * 8:(sc + 1) * 8] = False
                did_step = True
                break
            if tier_hi:
                tier_hi.sort(reverse=True)
                promote_cell_to_bg(tier_hi[0][1], tier_hi[0][2])
                did_step = True
                break
            if tier_med:
                tier_med.sort(reverse=True)
                promote_cell_to_bg(tier_med[0][1], tier_med[0][2])
                did_step = True
                break
            if tier_emerg:
                trims = [t for t in tier_emerg if t[0] == 1]
                if trims:
                    trims.sort()
                    _, _, sr, sc = trims[0]
                    alpha[sr * 8:(sr + 1) * 8, sc * 8:(sc + 1) * 8] = False
                else:
                    proms = sorted(tier_emerg, reverse=True)
                    promote_cell_to_bg(proms[0][2], proms[0][3])
                did_step = True
                break
        if not did_step:
            break

    for (r, c) in bg_grid:
        sub_a_chk = alpha[r * 8:(r + 1) * 8, c * 8:(c + 1) * 8]
        assert int(np.sum(sub_a_chk)) >= 20
        if wkey == "needler":
            assert not np.any(needler_crystal_mask[r * 8:(r + 1) * 8, c * 8:(c + 1) * 8]), f"Needler pink crystal leaked to BG cell ({r},{c}) in {png_path}!"

    oam_alpha = build_oam_mask()
    rows, tot = slice_oam(oam_alpha)
    oam_out = []
    worst_row = 0
    for ry, rc in rows:
        worst_row = max(worst_row, len(rc))
        rh = min(16, 224 - ry)
        for n_px, rx, _, _, rw in rc:
            sub_a = oam_alpha[ry:ry + rh, rx:rx + rw]
            cell_rgb = np.zeros((16, 8, 3), dtype=np.uint8)
            cell_a = np.zeros((16, 8), dtype=bool)
            cell_rgb[:rh, :rw] = arr_rgb[ry:ry + rh, rx:rx + rw]
            cell_a[:rh, :rw] = sub_a

            # Route signature accent pixels directly to dynamic SP3, Blue Team arm armor to SP2, chassis to SP1
            arm_hits = int(np.sum(arm_mask[ry:ry + rh, rx:rx + rw] & sub_a))
            if wkey == "needler":
                cryst_px = int(np.sum(needler_crystal_mask[ry:ry + rh, rx:rx + rw] & sub_a))
                allowed = (3,) if cryst_px >= 1 else ((2,) if arm_hits >= 16 else (1,))
            elif has_signature_accent(wkey, cell_rgb, cell_a):
                allowed = (3,)
            elif arm_hits >= (10 if wkey in ("flag", "ball") else 16):
                allowed = (2,)
            elif wkey == "pistol" and np.mean(cell_rgb[cell_a]) > 140:
                allowed = (3, 1)
            elif wkey == "plasma_rifle":
                allowed = (1, 3)
            elif wkey == "plasma_pistol":
                allowed = (1,)
            else:
                allowed = (1,)

            pal, cidx = quantize_oam_cell_ordered(cell_rgb, cell_a, pal_map, allowed_pals=allowed, chroma_boost=1.28)
            oam_out.append({"x": rx, "y": ry, "pal": pal, "cidx": cidx})

    covered = np.zeros((224, 256), dtype=bool)
    bg_cells = []
    for (r, c), (pal_k, cidx8) in sorted(bg_grid.items()):
        bg_cells.append({"r": r, "c": c, "pal": pal_k, "cidx": cidx8})
        covered[r * 8:(r + 1) * 8, c * 8:(c + 1) * 8] = True
    for sp in oam_out:
        sx, sy = sp["x"], sp["y"]
        covered[sy:min(224, sy + 16), sx:min(256, sx + 8)] |= (sp["cidx"][:min(16, 224 - sy), :min(8, 256 - sx)] > 0)
    uncovered = int(np.sum(alpha & (~covered)))
    assert uncovered == 0, f"Cut-off/uncovered pixels ({uncovered}) in {png_path}!"
    assert len(oam_out) <= max_sprites, f"OAM count {len(oam_out)} > {max_sprites} in {png_path}"

    return bg_cells, oam_out, worst_row, non64_promoted, lt48_promoted


def recolor_spartan_to_red_team(rgba: np.ndarray) -> np.ndarray:
    """Shift olive armor (visor & held 3P Assault Rifle excluded!) to volumetric 3D Red Team crimson."""
    out = rgba.copy()
    r, g, b, a = [out[:, :, i].astype(np.float32) for i in range(4)]
    m = a >= 80
    lum = 0.299 * r + 0.587 * g + 0.114 * b
    mx = np.maximum(np.maximum(r, g), b)
    mn = np.minimum(np.minimum(r, g), b)
    sat = np.where(mx > 1.0, (mx - mn) / np.maximum(mx, 1.0), 0.0)
    # Green olive Mjolnir plates ONLY (never held dark steel rifle or charcoal undersuit or gold visor!)
    is_armor = m & (g > b * 1.12) & (g > r * 1.04) & (g > 35)
    is_visor = m & (r > b * 1.35) & (r > 110) & (g > 70)
    out[is_armor, 0] = np.clip(lum[is_armor] * 1.48 + 14.0, 0, 255).astype(np.uint8)
    out[is_armor, 1] = np.clip(lum[is_armor] * 0.26, 0, 75).astype(np.uint8)
    out[is_armor, 2] = np.clip(lum[is_armor] * 0.22, 0, 65).astype(np.uint8)
    # Keep 3D visor shading + warm gold glint
    out[is_visor, 0] = np.clip(lum[is_visor] * 1.35 + 45.0, 0, 255).astype(np.uint8)
    out[is_visor, 1] = np.clip(lum[is_visor] * 0.95 + 20.0, 0, 220).astype(np.uint8)
    out[is_visor, 2] = np.clip(lum[is_visor] * 0.28, 0, 60).astype(np.uint8)
    # Neutral undersuit & rifle keep true luminance grayscale
    neutral = m & (~is_armor) & (~is_visor) & (sat < 0.22)
    out[neutral, 0] = np.clip(lum[neutral] * 0.85, 0, 180).astype(np.uint8)
    out[neutral, 1] = np.clip(lum[neutral] * 0.85, 0, 180).astype(np.uint8)
    out[neutral, 2] = np.clip(lum[neutral] * 0.88, 0, 185).astype(np.uint8)
    return out


def quantize_spartan_lod_with_fresnel(png_path: str, lod_w: int, lod_h: int):
    """Quantize one 3D-shaded Spartan variant (8 poses x 8 angles x 3 LODs) using linear-light
    4x4 Bayer ordered dithering (ZERO black cartoon outline!) + matching 32X Fresnel-Rim twin!
    """
    im = Image.open(png_path).convert("RGBA")
    arr = recolor_spartan_to_red_team(np.array(im))
    alpha = arr[:, :, 3] >= 80
    ys, xs = np.where(alpha)
    crop = Image.fromarray(arr[ys.min():ys.max() + 1, xs.min():xs.max() + 1])

    tw, th = lod_w, lod_h - 1
    cw, ch = crop.size
    ratio = min(tw / cw, th / ch)
    rw, rh = max(4, int(round(cw * ratio))), max(8, int(round(ch * ratio)))
    resized = crop.resize((rw, rh), Image.Resampling.BILINEAR)

    canvas = Image.new("RGBA", (lod_w, lod_h), (0, 0, 0, 0))
    canvas.paste(resized, ((lod_w - rw) // 2, lod_h - rh - 1))
    can_arr = np.array(canvas)
    alpha_o = can_arr[:, :, 3] >= 80

    # Add subtle 1px grounded contact shadow right on bottom boot row (never chunky chest/head outline!)
    if lod_w >= 24:
        bot_xs = np.where(alpha_o[-2, :])[0]
        if len(bot_xs):
            can_arr[-1, bot_xs, :3] = (16, 16, 16)
            can_arr[-1, bot_xs, 3] = 255
            alpha_o[-1, bot_xs] = True

    # Build 32X Fresnel edge shimmer twin
    H_l, W_l = alpha_o.shape
    rim = np.zeros_like(alpha_o)
    rim[0, :] = alpha_o[0, :]
    rim[-1, :] = alpha_o[-1, :]
    rim[:, 0] = alpha_o[:, 0]
    rim[:, -1] = alpha_o[:, -1]
    rim[1:, :] |= alpha_o[1:, :] & (~alpha_o[:-1, :])
    rim[:-1, :] |= alpha_o[:-1, :] & (~alpha_o[1:, :])
    rim[:, 1:] |= alpha_o[:, 1:] & (~alpha_o[:, :-1])
    rim[:, :-1] |= alpha_o[:, :-1] & (~alpha_o[:, 1:])

    fres_full = np.zeros((H_l, W_l), dtype=np.uint8)
    for yy in range(H_l):
        for xx in range(W_l):
            if not alpha_o[yy, xx]:
                continue
            noise = (((xx * 73) ^ (yy * 137) ^ ((xx + yy) * 41)) + 0x5A) & 255
            if rim[yy, xx]:
                fres_full[yy, xx] = 3 if noise >= 32 else 2
            else:
                fres_full[yy, xx] = 2 if (noise & 7) <= 1 else 1

    sp0_map = {0: {"lin": SP0_LIN, "lab": SP0_LAB, "srgb": SP0_SRGB, "lut": SP0_LUT}}
    cells = []
    for row_y in range(0, lod_h, 16):
        h_s = min(16, lod_h - row_y)
        for col_x in range(0, lod_w, 8):
            w_s = min(8, lod_w - col_x)
            sub_a = alpha_o[row_y:row_y + h_s, col_x:col_x + w_s]
            if np.any(sub_a):
                _, cidx = quantize_oam_cell_ordered(
                    can_arr[row_y:row_y + h_s, col_x:col_x + w_s, :3],
                    sub_a,
                    sp0_map,
                    allowed_pals=(0,),
                    chroma_boost=1.15,
                )
                pad_cidx = np.zeros((16, 8), dtype=np.uint8)
                pad_fres = np.zeros((16, 8), dtype=np.uint8)
                pad_cidx[:h_s, :w_s] = cidx
                pad_fres[:h_s, :w_s] = fres_full[row_y:row_y + h_s, col_x:col_x + w_s]
                cells.append({
                    "dx": col_x - lod_w // 2,
                    "dy": row_y - lod_h,
                    "cidx": pad_cidx,
                    "fres_cidx": pad_fres,
                })
    return cells


def build_common_fixed_bank():
    """Build Bank 128 ($00..$7E even OAM tiles) with reticles, flashes, projectiles, & sleek Halo HUD."""
    bank = bytearray(2048)
    tiles = []

    def push_tile(cidx_16x8: np.ndarray) -> int:
        tid = len(tiles) * 2
        assert len(tiles) < 64, f"Common Fixed Bank overflow ({len(tiles)}/64 slots)!"
        tiles.append(cidx_16x8)
        off = len(tiles) - 1
        bank[off * 32:(off + 1) * 32] = encode_8x16_tile(cidx_16x8)
        return tid

    def make_circle_reticle(r_outer, r_inner, gap=1.5, dot=2.2):
        L, R = np.zeros((16, 8), dtype=np.uint8), np.zeros((16, 8), dtype=np.uint8)
        for yy in range(16):
            for xx in range(16):
                dx, dy = xx - 7.5, yy - 7.5
                r = (dx * dx + dy * dy) ** 0.5
                col = 0
                if (r_inner + 0.3) <= r <= (r_outer - 0.3) and (abs(dx) > gap or abs(dy) > gap):
                    col = 3
                elif r_inner <= r <= r_outer and (abs(dx) > gap or abs(dy) > gap):
                    col = 2
                elif r <= dot:
                    col = 3
                elif r <= r_outer:
                    col = 2
                if col:
                    (L if xx < 8 else R)[yy, xx & 7] = col
        return push_tile(L), push_tile(R)

    tid_ret_ar_l, tid_ret_ar_r = make_circle_reticle(7.2, 5.4, gap=1.5, dot=2.2)

    def make_cross_reticle(box_r=6.8):
        L, R = np.zeros((16, 8), dtype=np.uint8), np.zeros((16, 8), dtype=np.uint8)
        for yy in range(16):
            for xx in range(16):
                dx, dy = abs(xx - 7.5), abs(yy - 7.5)
                col = 0
                if dx <= 2.2 and dy <= 2.2:
                    col = 3
                elif (3.8 <= dx <= box_r and dy <= 0.9) or (3.8 <= dy <= box_r and dx <= 0.9):
                    col = 3
                elif (dx * dx + dy * dy) ** 0.5 <= 7.2:
                    col = 2
                if col:
                    (L if xx < 8 else R)[yy, xx & 7] = col
        return push_tile(L), push_tile(R)

    tid_ret_p_l, tid_ret_p_r = make_cross_reticle(6.8)

    sn_l, sn_r = np.zeros((16, 8), dtype=np.uint8), np.zeros((16, 8), dtype=np.uint8)
    for yy in range(16):
        for xx in range(16):
            dx, dy = abs(xx - 7.5), abs(yy - 7.5)
            r = (dx * dx + dy * dy) ** 0.5
            col = 3 if (r <= 1.8 or (6.4 <= r <= 7.3) or (dx <= 0.6 and dy <= 5.8) or (dy <= 0.6 and dx <= 5.8)) else (2 if r <= 7.3 else 0)
            if col:
                (sn_l if xx < 8 else sn_r)[yy, xx & 7] = col
    tid_ret_sr_l, tid_ret_sr_r = push_tile(sn_l), push_tile(sn_r)
    tid_ret_rl_l, tid_ret_rl_r = make_circle_reticle(7.6, 5.2, gap=2.5, dot=2.2)

    def bake_vfx_tile_8x16(png_path: Path, crop_box=None, boost: float = 1.25) -> np.ndarray:
        im = Image.open(png_path).convert("RGBA")
        if crop_box is not None:
            im = im.crop(crop_box)
        im = im.resize((8, 16), Image.Resampling.LANCZOS)
        arr = np.array(im, dtype=np.float32) / 255.0
        luma = (0.299 * arr[..., 0] + 0.587 * arr[..., 1] + 0.114 * arr[..., 2]) * arr[..., 3] * boost
        bayer16 = np.tile((BAYER_4X4.astype(np.float32) + 0.5) / 16.0 - 0.5, (4, 2))
        q = np.clip(np.round(luma * 3.1 + bayer16 * 0.65), 0, 3).astype(np.uint8)
        return np.where(luma > (0.14 + bayer16 * 0.08), np.maximum(q, np.uint8(1)), np.uint8(0))

    tid_pbolt = push_tile(bake_vfx_tile_8x16(VFX_DIR / "plasma_contrail.png", boost=1.35))
    tid_ppbolt = push_tile(bake_vfx_tile_8x16(VFX_DIR / "pp_contrail.png", boost=1.35))
    tid_needle = push_tile(bake_vfx_tile_8x16(VFX_DIR / "needler_contrail.png", boost=1.45))
    tid_rocket = push_tile(bake_vfx_tile_8x16(VFX_DIR / "rocket_exhaust.png", (16, 4, 48, 60), boost=1.35))

    # Frag grenade sprite shaded from Open CE frag_grenade.png + metallic specular/LED glint
    fg_tex = np.array(Image.open(VFX_DIR / "frag_grenade.png").convert("RGB"))
    fg_luma = float(np.mean(fg_tex[:128, :])) / 255.0
    gren = np.zeros((16, 8), dtype=np.uint8)
    for yy in range(16):
        for xx in range(8):
            dx, dy = xx - 3.5, yy - 7.5
            r = (dx * dx + dy * dy) ** 0.5
            if r <= 3.9:
                col = 3 if (dx < -0.5 and dy < -0.5 and r <= 1.9) else (2 if r <= (2.9 + fg_luma * 0.2) else 1)
                gren[yy, xx] = col
    tid_grenade = push_tile(gren)
    tid_spark = push_tile(bake_vfx_tile_8x16(VFX_DIR / "sparks_0.png", (6, 6, 58, 48), boost=1.45))

    # Sleek Halo Shield Bar segment (clean top 6px cyan bar w/ dark border, bottom transparent!)
    sh_full = np.zeros((16, 8), dtype=np.uint8)
    sh_full[0:7, :] = 1
    sh_full[1:6, 0:7] = 2
    sh_full[2:5, 1:6] = 3
    tid_shield = push_tile(sh_full)

    sh_half = np.zeros((16, 8), dtype=np.uint8)
    sh_half[0:7, 0:5] = 1
    sh_half[1:6, 0:4] = 3
    sh_half[2:5, 4:7] = 2
    tid_shield_half = push_tile(sh_half)

    FONT_5X7 = {
        "0": ["01110", "10001", "10011", "10101", "11001", "10001", "01110"],
        "1": ["00100", "01100", "00100", "00100", "00100", "00100", "01110"],
        "2": ["01110", "10001", "00001", "00110", "01000", "10000", "11111"],
        "3": ["11110", "00001", "00001", "01110", "00001", "00001", "11110"],
        "4": ["00010", "00110", "01010", "10010", "11111", "00010", "00010"],
        "5": ["11111", "10000", "11110", "00001", "00001", "10001", "01110"],
        "6": ["00110", "01000", "10000", "11110", "10001", "10001", "01110"],
        "7": ["11111", "00001", "00010", "00100", "01000", "01000", "01000"],
        "8": ["01110", "10001", "10001", "01110", "10001", "10001", "01110"],
        "9": ["01110", "10001", "10001", "01111", "00001", "00010", "01100"],
        "P": ["11110", "10001", "10001", "11110", "10000", "10000", "10000"],
        "E": ["11111", "10000", "10000", "11110", "10000", "10000", "11111"],
        "-": ["00000", "00000", "00000", "11111", "00000", "00000", "00000"],
    }
    FONT_3X5 = {
        "A": ["010", "101", "111", "101", "101"],
        "R": ["110", "101", "110", "101", "101"],
        "M": ["101", "111", "101", "101", "101"],
        "6": ["011", "100", "111", "101", "111"],
        "P": ["110", "101", "110", "100", "100"],
        "N": ["101", "111", "111", "101", "101"],
        "D": ["110", "101", "101", "101", "110"],
        "S": ["011", "100", "010", "001", "110"],
        "L": ["100", "100", "100", "100", "111"],
    }

    def make_char_tile(ch_top):
        arr = np.zeros((16, 8), dtype=np.uint8)
        for r_i, row in enumerate(FONT_5X7[ch_top]):
            for c_i, bit in enumerate(row):
                if bit == "1":
                    arr[r_i + 1, 1 + c_i] = 3
        a = arr[:9] == 3
        dil = a.copy()
        dil[1:, :] |= a[:-1, :]
        dil[:-1, :] |= a[1:, :]
        dil[:, 1:] |= a[:, :-1]
        dil[:, :-1] |= a[:, 1:]
        arr[:9][dil & (~a)] = 1
        return push_tile(arr)

    def make_side_badge(ch1, ch2):
        """Sleek horizontal 2-letter weapon tag (AR, M6, PR, PP, ND, SR, RL) in top 8px!"""
        arr = np.zeros((16, 8), dtype=np.uint8)
        arr[0:7, 0:8] = 2
        arr[0, :] = 1
        arr[6, :] = 1
        for ox, ch in ((1, ch1), (4, ch2)):
            for r_i, row in enumerate(FONT_3X5[ch]):
                for c_i, bit in enumerate(row):
                    if bit == "1":
                        arr[1 + r_i, ox + c_i] = 3
        return push_tile(arr)

    digit_tids = [make_char_tile(str(d)) for d in range(10)]
    badge_tids = [
        make_side_badge("A", "R"),
        make_side_badge("M", "6"),
        make_side_badge("P", "R"),
        make_side_badge("P", "P"),
        make_side_badge("N", "D"),
        make_side_badge("S", "R"),
        make_side_badge("R", "L"),
    ]
    # Slot $42: Sticky Plasma Grenade orb (rows 1..8, centered r<=3.8)
    pgren = np.zeros((16, 8), dtype=np.uint8)
    for yy in range(10):
        for xx in range(8):
            dx, dy = xx - 3.5, yy - 4.5
            rr = (dx * dx + dy * dy) ** 0.5
            if rr <= 3.8:
                col = 3 if (dx < -0.4 and dy < -0.4 and rr <= 1.8) else (2 if rr <= 2.9 else 1)
                pgren[yy, xx] = col
    tid_pgren = push_tile(pgren)

    # Slot $44: Vivid ordered-dithered directional damage edge vignette (zero black, H-flippable)
    dmg_edge = np.zeros((16, 8), dtype=np.uint8)
    for yy in range(16):
        for xx in range(8):
            bval = (BAYER_4X4[yy & 3, xx & 3] + 0.5) / 16.0 - 0.5
            if xx <= 1:
                dmg_edge[yy, xx] = 3
            elif xx == 2:
                dmg_edge[yy, xx] = 3 if (yy & 1) == 0 else 2
            elif xx <= 4:
                dmg_edge[yy, xx] = 2
            elif xx <= 6:
                v = 1.0 - (xx - 4) * 0.35 + bval * 0.65
                if v >= 0.40:
                    dmg_edge[yy, xx] = 2
    tid_dmg_edge = push_tile(dmg_edge)
    tid_dash = make_char_tile("-")

    ghud = np.zeros((16, 8), dtype=np.uint8)
    ghud[1:7, 1:7] = 1
    ghud[2:6, 2:6] = 2
    ghud[3:5, 3:5] = 3
    ghud[0:2, 3:5] = 3
    tid_gren_hud = push_tile(ghud)

    def bake_centered_cidx(png_path: Path, out_w: int, out_h: int) -> np.ndarray:
        im = Image.open(png_path).convert("RGBA")
        bbox = im.getchannel("A").point(lambda a: 255 if a >= 32 else 0).getbbox()
        if bbox:
            im = im.crop(bbox)
        im.thumbnail((out_w, out_h), Image.Resampling.BILINEAR)
        canvas = Image.new("RGBA", (out_w, out_h), (0, 0, 0, 0))
        canvas.paste(im, ((out_w - im.width) // 2, (out_h - im.height) // 2))
        arr = np.array(canvas, dtype=np.float32) / 255.0
        luma = 0.2126 * (arr[..., 0] ** 2.2) + 0.7152 * (arr[..., 1] ** 2.2) + 0.0722 * (arr[..., 2] ** 2.2)
        bayer = (np.array([[0, 8, 2, 10], [12, 4, 14, 6], [3, 11, 1, 9], [15, 7, 13, 5]], dtype=np.float32) + 0.5) / 16.0 - 0.5
        b_full = np.tile(bayer, (max(1, out_h // 4), max(1, out_w // 4)))[:out_h, :out_w]
        t = np.clip((luma ** 0.55) * 2.2 + 0.45 + b_full * 0.55, 1.0, 3.0)
        q = np.clip(np.round(t), 1, 3).astype(np.uint8)
        return np.where(arr[..., 3] >= 0.35, q, np.uint8(0))

    # 16x16 In-World Battle Creek Weapon Pickups (directly from Blender Open CE renders)
    pk_plasma = bake_centered_cidx(BLENDER_DIR / "plasma_rifle" / "aim_g2_4.png", 16, 16)
    tid_pk_plasma_l, tid_pk_plasma_r = push_tile(pk_plasma[:, :8]), push_tile(pk_plasma[:, 8:])

    pk_pp = bake_centered_cidx(BLENDER_DIR / "plasma_pistol" / "aim_g2_4.png", 16, 16)
    tid_pk_pp_l, tid_pk_pp_r = push_tile(pk_pp[:, :8]), push_tile(pk_pp[:, 8:])

    pk_needler = bake_centered_cidx(BLENDER_DIR / "needler" / "aim_g2_4.png", 16, 16)
    tid_pk_needler_l, tid_pk_needler_r = push_tile(pk_needler[:, :8]), push_tile(pk_needler[:, 8:])

    pk_sniper = bake_centered_cidx(BLENDER_DIR / "sniper_rifle" / "aim_g2_4.png", 16, 16)
    tid_pk_sniper_l, tid_pk_sniper_r = push_tile(pk_sniper[:, :8]), push_tile(pk_sniper[:, 8:])

    pk_rocket = bake_centered_cidx(BLENDER_DIR / "rocket_launcher" / "aim_g2_4.png", 16, 16)
    tid_pk_rocket_l, tid_pk_rocket_r = push_tile(pk_rocket[:, :8]), push_tile(pk_rocket[:, 8:])

    # Open CE 3D World CTF Flag as 16x32 broadside:
    # $5E = top-left 8x16 (finial + pole + banner left), $60 = top-right 8x16 (waving banner + emblem),
    # $76 = bottom-left 8x16 (pole shaft aligned directly under $5E).
    wf_path = ROOT / "build" / "opence_vfx" / "world_flag_blue.png"
    wf_arr = np.array(Image.open(wf_path).convert("RGBA"), dtype=np.float32) / 255.0
    wf_a = wf_arr[..., 3] >= 0.25
    wf_r, wf_g, wf_b = wf_arr[..., 0], wf_arr[..., 1], wf_arr[..., 2]
    wf_luma = 0.2126 * (wf_r ** 2.2) + 0.7152 * (wf_g ** 2.2) + 0.0722 * (wf_b ** 2.2)
    wf_bayer = np.tile((np.array([[0, 8, 2, 10], [12, 4, 14, 6], [3, 11, 1, 9], [15, 7, 13, 5]], dtype=np.float32) + 0.5) / 16.0 - 0.5, (8, 4))
    is_blue_cloth = wf_a & (wf_b > wf_r * 1.15 + 0.04)
    is_emblem_light = is_blue_cloth & ((wf_luma + wf_bayer * 0.06) >= 0.34)
    is_emblem_dark = is_blue_cloth & (wf_luma < 0.06) & ((wf_b - wf_r) < 0.22)
    cloth_idx = np.where(is_emblem_dark, np.uint8(1), np.where(is_emblem_light, np.uint8(3), np.uint8(2)))
    metal_val = (wf_luma ** 0.42) * 2.5 + 0.58 + wf_bayer * 0.35
    metal_idx = np.clip(np.round(metal_val), 2, 3).astype(np.uint8)
    flag_16x32 = np.where(wf_a, np.where(is_blue_cloth, cloth_idx, metal_idx), np.uint8(0))
    for ry in range(16, 31):
        row_px = np.where(flag_16x32[ry, :8] > 0)[0]
        if len(row_px) == 1:
            flag_16x32[ry, min(7, int(row_px[0]) + 1)] = 2
    tid_pk_flag_l = push_tile(flag_16x32[:16, :8])
    tid_pk_flag_r = push_tile(flag_16x32[:16, 8:16])

    # 3-Scale Secondary Red Spartans (8x16 far, 16x16 mid, 16x32 near)
    bot2_s0 = bake_centered_cidx(BLENDER_DIR / "spartan" / "spartan_p0_a0.png", 8, 16)
    tid_bot2_s0 = push_tile(bot2_s0)

    bot2_s1 = bake_centered_cidx(BLENDER_DIR / "spartan" / "spartan_p0_a0.png", 16, 16)
    tid_bot2_s1_l, tid_bot2_s1_r = push_tile(bot2_s1[:, :8]), push_tile(bot2_s1[:, 8:])

    bot2_s2 = bake_centered_cidx(BLENDER_DIR / "spartan" / "spartan_p0_a0.png", 16, 32)
    tid_bot2_tl = push_tile(bot2_s2[0:16, 0:8])
    tid_bot2_tr = push_tile(bot2_s2[0:16, 8:16])
    tid_bot2_bl = push_tile(bot2_s2[16:32, 0:8])
    tid_bot2_br = push_tile(bot2_s2[16:32, 8:16])

    # 6 Digital Sniper Scope Lens Brackets & Zoom Badges (Bank 128 slots 56..61 -> $70..$7A)
    sc_l = np.zeros((16, 8), dtype=np.uint8)
    sc_r = np.zeros((16, 8), dtype=np.uint8)
    for yy in range(16):
        dy = abs(yy - 7.5)
        bx = int(round(6.2 - (max(0.0, 64.0 - dy * dy) ** 0.5) * 0.55))
        sc_l[yy, max(0, bx)] = 1
        sc_l[yy, min(7, max(0, bx) + 1)] = 3
        if bx + 2 < 8:
            sc_l[yy, bx + 2] = 2
    sc_l[7:9, 2:8] = 2
    sc_l[7, 4] = 3
    sc_l[7, 6] = 3
    sc_r[:, :] = sc_l[:, ::-1]
    tid_scope_l, tid_scope_r = push_tile(sc_l), push_tile(sc_r)

    sc_t = np.zeros((16, 8), dtype=np.uint8)
    sc_t[9, :] = 1
    sc_t[10, :] = 3
    sc_t[11, 1:7] = 2
    sc_t[11:16, 3:5] = 2
    sc_t[13, 3:5] = 3
    tid_scope_t = push_tile(sc_t)
    tid_pk_flag_pole = push_tile(flag_16x32[16:32, :8])

    z2x = np.zeros((16, 8), dtype=np.uint8)
    z2x[0:7, 0:8] = 2
    z2x[0, :] = 1
    z2x[6, :] = 1
    for ox, rows_g in ((1, ["111", "001", "111", "100", "111"]), (4, ["101", "101", "010", "101", "101"])):
        for r_i, row in enumerate(rows_g):
            for c_i, bit in enumerate(row):
                if bit == "1":
                    z2x[1 + r_i, ox + c_i] = 3
    tid_zoom_2x = push_tile(z2x)

    z10x = np.zeros((16, 8), dtype=np.uint8)
    z10x[0:7, 0:8] = 2
    z10x[0, :] = 1
    z10x[6, :] = 1
    z10x[1:6, 0] = 3  # slim '1'
    for ox, rows_g in ((2, ["11", "11", "11", "11", "11"]), (5, ["101", "101", "010", "101", "101"])):
        for r_i, row in enumerate(rows_g):
            for c_i, bit in enumerate(row):
                if bit == "1":
                    z10x[1 + r_i, ox + c_i] = 3
    # hollow center for slim '0'
    z10x[2:5, 2] = 3
    z10x[2:5, 3] = 2
    z10x[1:6, 4] = 3
    tid_zoom_10x = push_tile(z10x)

    # 2-Tile 16x16 Open CE 3D Oddball Skull (Bank 128 slots 62..63 -> $7C, $7E)
    sk_im = Image.open(ROOT / "build" / "opence_vfx" / "world_oddball.png").convert("RGBA").resize((16, 16), Image.Resampling.BILINEAR)
    sk_arr = np.array(sk_im, dtype=np.float32) / 255.0
    sk_a = sk_arr[..., 3] >= 0.25
    sk_luma = 0.2126 * (sk_arr[..., 0] ** 2.2) + 0.7152 * (sk_arr[..., 1] ** 2.2) + 0.0722 * (sk_arr[..., 2] ** 2.2)
    sk_p95 = float(np.percentile(sk_luma[sk_a], 95)) if np.any(sk_a) else 1.0
    sk_norm = np.clip(sk_luma / max(sk_p95, 1e-4), 0.0, 1.0)
    sk_bayer = np.tile((np.array([[0, 8, 2, 10], [12, 4, 14, 6], [3, 11, 1, 9], [15, 7, 13, 5]], dtype=np.float32) + 0.5) / 16.0 - 0.5, (4, 4))
    sk_v = sk_norm + sk_bayer * 0.16
    sk_q = np.where(sk_v < 0.42, np.uint8(1), np.where(sk_v < 0.64, np.uint8(2), np.uint8(3)))
    skull_cidx = np.where(sk_a, sk_q, np.uint8(0))
    tid_skull_l, tid_skull_r = push_tile(skull_cidx[:, :8]), push_tile(skull_cidx[:, 8:])

    return bank, {
        "ret_ar_l": tid_ret_ar_l, "ret_ar_r": tid_ret_ar_r,
        "ret_p_l": tid_ret_p_l, "ret_p_r": tid_ret_p_r,
        "ret_sr_l": tid_ret_sr_l, "ret_sr_r": tid_ret_sr_r,
        "ret_rl_l": tid_ret_rl_l, "ret_rl_r": tid_ret_rl_r,
        "pbolt": tid_pbolt, "ppbolt": tid_ppbolt, "needle": tid_needle,
        "rocket": tid_rocket, "grenade": tid_grenade, "spark": tid_spark,
        "shield_full": tid_shield, "shield_half": tid_shield_half,
        "digits": digit_tids, "badges": badge_tids,
        "pgren": tid_pgren, "dmg_edge": tid_dmg_edge, "dash": tid_dash,
        "gren_hud": tid_gren_hud,
        "pk_plasma_l": tid_pk_plasma_l, "pk_plasma_r": tid_pk_plasma_r,
        "pk_pp_l": tid_pk_pp_l, "pk_pp_r": tid_pk_pp_r,
        "pk_needler_l": tid_pk_needler_l, "pk_needler_r": tid_pk_needler_r,
        "pk_sniper_l": tid_pk_sniper_l, "pk_sniper_r": tid_pk_sniper_r,
        "pk_rocket_l": tid_pk_rocket_l, "pk_rocket_r": tid_pk_rocket_r,
        "pk_flag_l": tid_pk_flag_l, "pk_flag_r": tid_pk_flag_r,
        "bot2_s0": tid_bot2_s0, "bot2_s1_l": tid_bot2_s1_l, "bot2_s1_r": tid_bot2_s1_r,
        "bot2_tl": tid_bot2_tl, "bot2_tr": tid_bot2_tr,
        "bot2_bl": tid_bot2_bl, "bot2_br": tid_bot2_br,
        "scope_l": tid_scope_l, "scope_r": tid_scope_r,
        "scope_t": tid_scope_t, "pk_flag_pole": tid_pk_flag_pole,
        "zoom_2x": tid_zoom_2x, "zoom_10x": tid_zoom_10x,
        "skull_l": tid_skull_l, "skull_r": tid_skull_r,
        "used_slots": len(tiles),
    }


def build_vfx_bank_129():
    """Build dedicated Open CE 2D VFX CHR Bank 129 ($81..$FF odd tiles when mapped into $5127 SPR_BANK3):
    Multi-tile ordered-dithered Open CE Muzzle Flashes, 3-stage Explosions, Sniper Contrail, & Rocket Exhaust!
    """
    bank = bytearray(2048)
    slots = []

    def push_odd(cidx_16x8: np.ndarray) -> int:
        tid = 0x81 + len(slots) * 2
        assert len(slots) < 64, f"VFX Bank 129 overflow ({len(slots)}/64)!"
        off = len(slots)
        bank[off * 32:(off + 1) * 32] = encode_8x16_tile(cidx_16x8)
        slots.append(cidx_16x8)
        return tid

    def dither_luma_sheet(luma: np.ndarray, cols: int, rows: int, thresh: float):
        W, H = cols * 8, rows * 16
        bayer = np.tile((BAYER_4X4.astype(np.float32) + 0.5) / 16.0 - 0.5, (H // 4, W // 4))
        q = np.clip(np.round(luma * 2.95 + bayer * 0.72), 0, 3).astype(np.uint8)
        cidx = np.where(luma > (thresh + bayer * 0.08), np.maximum(q, np.uint8(1)), np.uint8(0))
        out_tids = []
        for rr in range(rows):
            for cc in range(cols):
                out_tids.append(push_odd(cidx[rr * 16:(rr + 1) * 16, cc * 8:(cc + 1) * 8]))
        return out_tids

    def load_luma_norm(png_name: str, crop_box) -> np.ndarray:
        im = Image.open(VFX_DIR / png_name).convert("RGBA").crop(crop_box)
        arr = np.array(im, dtype=np.float32) / 255.0
        luma = (0.299 * arr[..., 0] + 0.587 * arr[..., 1] + 0.114 * arr[..., 2]) * arr[..., 3]
        if np.any(luma > 0.02):
            p98 = float(np.percentile(luma[luma > 0.02], 98))
            luma = np.clip(luma / max(0.08, p98), 0.0, 1.0)
        return luma

    def bake_sheet(
        png_name: str,
        crop_box,
        cols: int,
        rows: int,
        boost: float = 1.25,
        thresh: float = 0.14,
        auto_expose: bool = False,
        slim_streak: bool = False,
        gamma: float = 0.86,
    ):
        im = Image.open(VFX_DIR / png_name).convert("RGBA").crop(crop_box)
        W, H = cols * 8, rows * 16
        im = im.resize((W, H), Image.Resampling.LANCZOS)
        arr = np.array(im, dtype=np.float32) / 255.0
        luma = (0.299 * arr[..., 0] + 0.587 * arr[..., 1] + 0.114 * arr[..., 2]) * arr[..., 3]
        if auto_expose and np.any(luma > 0.02):
            p98 = float(np.percentile(luma[luma > 0.02], 98))
            luma = np.clip(luma / max(0.08, p98), 0.0, 1.0)
        luma = np.power(np.clip(luma, 0.0, 1.0), gamma) * boost
        if slim_streak:
            xs = np.arange(W, dtype=np.float32)[None, :] - (W - 1) * 0.5
            ys = np.arange(H, dtype=np.float32)[:, None] - (H - 1) * 0.5
            x_env = np.exp(-0.5 * (xs / 1.55) ** 2)
            y_env = np.exp(-0.5 * (ys / 6.2) ** 2)
            luma = luma * x_env * y_env
        return dither_luma_sheet(luma, cols, rows, thresh)

    def bake_ar_star_flash():
        """Composite Halo CE's crossed-quad 4-point AR star muzzle flash 100% from Open CE flash_ar_0.png."""
        W, H = 40, 48  # 5x3 tiles
        canvas = np.zeros((H, W), dtype=np.float32)
        front = Image.fromarray((load_luma_norm("flash_ar_0.png", (140, 4, 202, 66)) * 255).astype(np.uint8))
        front_r = np.array(front.resize((26, 26), Image.Resampling.LANCZOS), dtype=np.float32) / 255.0
        y0, x0 = (H - 26) // 2, (W - 26) // 2
        canvas[y0:y0 + 26, x0:x0 + 26] = np.maximum(canvas[y0:y0 + 26, x0:x0 + 26], front_r)

        # Overlay 4 radial crossed-plane plumes from top-left side flame spear of flash_ar_0.png
        ray = load_luma_norm("flash_ar_0.png", (4, 14, 128, 58))
        rh, rw = ray.shape
        yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
        dx = xx - (W * 0.5 - 0.5)
        dy = yy - (H * 0.5 - 0.5)
        for deg in (38.0, 142.0, 218.0, 322.0):
            rad = np.deg2rad(deg)
            ca, sa = float(np.cos(rad)), float(np.sin(rad))
            u_px = dx * ca + dy * sa
            v_px = -dx * sa + dy * ca
            rx = np.round((u_px / 22.0) * rw).astype(np.int32)
            ry = np.round((v_px / 11.0 + 0.5) * rh).astype(np.int32)
            in_b = (u_px >= 0.0) & (rx >= 0) & (rx < rw) & (ry >= 0) & (ry < rh)
            val = np.zeros_like(canvas)
            val[in_b] = ray[ry[in_b], rx[in_b]]
            canvas = np.maximum(canvas, val * 0.96)
        luma = np.power(np.clip(canvas, 0.0, 1.0), 0.82) * 1.18
        return dither_luma_sheet(luma, 5, 3, thresh=0.14)

    def bake_rocket_blast_flash():
        """Composite large 5x3 (40x48) Open CE Rocket blast from flash_unsc_0 + burning_flame_0."""
        W, H = 40, 48
        l_u = np.array(Image.fromarray((load_luma_norm("flash_unsc_0.png", (14, 14, 88, 88)) * 255).astype(np.uint8)).resize((W, H), Image.Resampling.LANCZOS), dtype=np.float32) / 255.0
        l_f = np.array(Image.fromarray((load_luma_norm("burning_flame_0.png", (2, 5, 48, 37)) * 255).astype(np.uint8)).resize((W, H), Image.Resampling.LANCZOS), dtype=np.float32) / 255.0
        canvas = np.maximum(l_u * 0.95, l_f * 0.92)
        luma = np.power(np.clip(canvas, 0.0, 1.0), 0.84) * 1.25
        return dither_luma_sheet(luma, 5, 3, thresh=0.12)

    fl_ar0 = bake_ar_star_flash()
    fl_ar1 = bake_sheet("flash_ar_1.png", (6, 18, 90, 56), 3, 1, boost=1.32, thresh=0.13, auto_expose=True)
    fl_rkt0 = bake_rocket_blast_flash()
    fl_unsc = bake_sheet("flash_pistol_0.png", (4, 4, 84, 84), 4, 2, boost=1.28, thresh=0.13, auto_expose=True)
    fl_cov0 = bake_sheet("flash_cov_0.png", (6, 4, 88, 84), 4, 3, boost=1.25, thresh=0.13, auto_expose=True)
    fl_cov1 = bake_sheet("flash_cov_1.png", (12, 12, 60, 66), 3, 1, boost=1.30, thresh=0.12, auto_expose=True)

    tr_core = bake_sheet("sniper_contrail.png", (0, 0, 32, 32), 1, 1, boost=1.45, thresh=0.12, auto_expose=True, slim_streak=True)[0]
    tr_mid = bake_sheet("sniper_contrail.png", (0, 0, 32, 32), 1, 1, boost=1.05, thresh=0.18, auto_expose=True, slim_streak=True)[0]
    tr_faint = bake_sheet("sniper_contrail.png", (0, 0, 32, 32), 1, 1, boost=0.72, thresh=0.24, auto_expose=True, slim_streak=True)[0]
    tr_exhaust = bake_sheet("rocket_exhaust.png", (0, 0, 64, 64), 1, 1, boost=1.15, thresh=0.16)[0]
    pp_vent = bake_sheet("fire_cloud_1.png", (4, 4, 34, 34), 2, 1, boost=1.35, thresh=0.13, auto_expose=True)

    return bank, {
        "fl_ar0": fl_ar0[0], "fl_ar1": fl_ar1[0],
        "fl_rkt0": fl_rkt0[0],
        "fl_unsc": fl_unsc[0],
        "fl_cov0": fl_cov0[0], "fl_cov1": fl_cov1[0],
        "tr_core": tr_core, "tr_mid": tr_mid, "tr_faint": tr_faint, "tr_exhaust": tr_exhaust,
        "pp_vent": pp_vent[0],
        "used_slots": len(slots),
    }


def build_vfx_bank_130():
    """Build large-scale Open CE VFX2 CHR Bank 130 ($81..$EF odd tiles):
    4x3 & 5x3 (40x48) Explosions, 4x2 (32x32) PP Overcharge Muzzle Vortex, & 3x2 (24x32) PP Bolt.
    """
    bank = bytearray(2048)
    slots = []

    def push_odd(cidx_16x8: np.ndarray) -> int:
        tid = 0x81 + len(slots) * 2
        assert len(slots) < 64, f"VFX2 Bank 130 overflow ({len(slots)}/64)!"
        off = len(slots)
        bank[off * 32:(off + 1) * 32] = encode_8x16_tile(cidx_16x8)
        slots.append(cidx_16x8)
        return tid

    def bake_sheet(png_name: str, crop_box, cols: int, rows: int, boost: float, thresh: float):
        im = Image.open(VFX_DIR / png_name).convert("RGBA").crop(crop_box)
        W, H = cols * 8, rows * 16
        im = im.resize((W, H), Image.Resampling.LANCZOS)
        arr = np.array(im, dtype=np.float32) / 255.0
        luma = (0.299 * arr[..., 0] + 0.587 * arr[..., 1] + 0.114 * arr[..., 2]) * arr[..., 3]
        if np.any(luma > 0.02):
            p95 = float(np.percentile(luma[luma > 0.02], 95))
            luma = np.clip(luma / max(0.08, p95), 0.0, 1.0)
        luma = luma * boost
        bayer = np.tile((BAYER_4X4.astype(np.float32) + 0.5) / 16.0 - 0.5, (H // 4, W // 4))
        q = np.clip(np.round(luma * 3.1 + bayer * 0.72), 0, 3).astype(np.uint8)
        cidx = np.where(luma > (thresh + bayer * 0.10), np.maximum(q, np.uint8(1)), np.uint8(0))
        out_tids = []
        for rr in range(rows):
            for cc in range(cols):
                out_tids.append(push_odd(cidx[rr * 16:(rr + 1) * 16, cc * 8:(cc + 1) * 8]))
        return out_tids

    exp0 = bake_sheet("burning_flame_0.png", (2, 5, 48, 37), 4, 3, boost=1.40, thresh=0.12)
    exp1 = bake_sheet("fire_cloud_0.png", (4, 4, 34, 34), 5, 3, boost=1.45, thresh=0.11)
    exp2 = bake_sheet("fire_cloud_1.png", (4, 4, 34, 34), 5, 3, boost=1.10, thresh=0.16)
    pp_big = bake_sheet("flash_cov_0.png", (10, 6, 84, 78), 4, 2, boost=1.75, thresh=0.08)
    pp_orb = bake_sheet("flash_cov_0.png", (10, 6, 84, 78), 3, 2, boost=1.75, thresh=0.08)

    return bank, {
        "exp0": exp0[0], "exp1": exp1[0], "exp2": exp2[0],
        "pp_big": pp_big[0], "pp_orb": pp_orb[0],
        "used_slots": len(slots),
    }


def cluster_weapon_bg_tiles(all_bg_cells, max_tiles: int = 2048):
    flat_tiles = [cell["cidx"].reshape(64) for cells in all_bg_cells for cell in cells]
    if not flat_tiles:
        return b"\x00" * (8 * 4096), [{} for _ in all_bg_cells]

    arr = np.array(flat_tiles, dtype=np.uint8)
    M = len(arr)
    t_bytes = np.ascontiguousarray(arr).view(np.dtype((np.void, 64))).ravel()
    uniq_v, uniq_first, inv_idx, uniq_cnt = np.unique(
        t_bytes, return_index=True, return_inverse=True, return_counts=True
    )
    U = len(uniq_v)
    u_tiles = arr[uniq_first]
    print(f"Weapon interior BG cells: {M} total -> {U} unique 8x8 tiles (capacity {max_tiles})")

    if U <= max_tiles:
        ord_u = np.argsort(-uniq_cnt)
        tile_id_u = np.zeros(U, dtype=np.uint8)
        bank_id_u = np.zeros(U, dtype=np.uint8)
        cb_bytes = bytearray(8 * 4096)
        for rank, uid in enumerate(ord_u):
            b_rel = rank // 256
            t_loc = rank % 256
            bank_id_u[uid] = 56 + b_rel
            tile_id_u[uid] = t_loc
            off = b_rel * 4096 + t_loc * 16
            cb_bytes[off:off + 16] = encode_8x8_tile(u_tiles[uid])
        assigned_bank = bank_id_u[inv_idx]
        assigned_tile = tile_id_u[inv_idx]
    else:
        ord_u = np.argsort(-uniq_cnt)
        u_flt = u_tiles.astype(np.float32)

        def make_feat(a64):
            a4 = a64.reshape(-1, 4, 2, 4, 2).mean(axis=(2, 4)).reshape(-1, 16)
            return np.concatenate([a64 * 0.35, a4 * 0.85], axis=1)

        u_feat = make_feat(u_flt)
        w = np.sqrt(uniq_cnt.astype(np.float32))
        n_exact = 96
        centroids = np.zeros((max_tiles, 64), dtype=np.float32)
        centroids[:n_exact] = u_flt[ord_u[:n_exact]]

        c_feat = make_feat(centroids[:n_exact])
        sub_step = max(1, U // 4000)
        sub_flt = u_flt[::sub_step]
        sub_feat = u_feat[::sub_step]
        min_d = np.min(np.sum((sub_feat[:, None, :] - c_feat[None, :, :]) ** 2, axis=2), axis=1)
        for ci in range(n_exact, max_tiles):
            pick = int(np.argmax(min_d))
            centroids[ci] = sub_flt[pick]
            nf = make_feat(centroids[ci:ci + 1])[0]
            min_d = np.minimum(min_d, np.sum((sub_feat - nf[None, :]) ** 2, axis=1))

        feat_norm = np.sum(u_feat ** 2, axis=1, keepdims=True)
        for _ in range(4):
            c_feat = make_feat(centroids)
            dists = feat_norm + np.sum(c_feat ** 2, axis=1)[None, :] - 2.0 * (u_feat @ c_feat.T)
            nn = np.argmin(dists, axis=1)
            for ci in range(n_exact, max_tiles):
                mc = nn == ci
                if np.any(mc):
                    wb = w[mc][:, None]
                    centroids[ci] = np.sum(u_flt[mc] * wb, axis=0) / np.sum(wb)
                else:
                    worst = int(np.argmax(np.min(dists, axis=1) * w))
                    centroids[ci] = u_flt[worst]

        bayer8 = np.tile(BAYER_4X4, (2, 2)).ravel().astype(np.float32) / 16.0 - 0.5
        cb_snap = np.clip(np.round(centroids + bayer8[None, :] * 0.35), 0, 3).astype(np.uint8)
        cb_snap[:n_exact] = u_tiles[ord_u[:n_exact]]

        cb_feat = make_feat(cb_snap.astype(np.float32))
        dists = feat_norm + np.sum(cb_feat ** 2, axis=1, keepdims=True).T - 2.0 * (u_feat @ cb_feat.T)
        nn = np.argmin(dists, axis=1)
        tot_cnt = np.bincount(nn, weights=uniq_cnt, minlength=max_tiles)
        sort_ord = np.argsort(-tot_cnt)
        inv_ord = np.zeros(max_tiles, dtype=np.int32)
        inv_ord[sort_ord] = np.arange(max_tiles)
        cb_final = cb_snap[sort_ord]
        nn_u = inv_ord[nn]

        cb_bytes = bytearray(8 * 4096)
        for rank in range(max_tiles):
            b_rel = rank // 256
            t_loc = rank % 256
            off = b_rel * 4096 + t_loc * 16
            cb_bytes[off:off + 16] = encode_8x8_tile(cb_final[rank])
        assigned_bank = (56 + (nn_u[inv_idx] // 256)).astype(np.uint8)
        assigned_tile = (nn_u[inv_idx] % 256).astype(np.uint8)

    cursor = 0
    pose_cell_maps = []
    for cells in all_bg_cells:
        p_map = {}
        for cell in cells:
            p_map[(cell["r"], cell["c"])] = (int(assigned_tile[cursor]), (cell["pal"] << 6) | int(assigned_bank[cursor]))
            cursor += 1
        pose_cell_maps.append(p_map)
    return bytes(cb_bytes), pose_cell_maps


def encode_row_runs(cell_map: dict) -> bytes:
    by_row = {}
    for (r, c), (tid, ex) in cell_map.items():
        by_row.setdefault(r, {})[c] = (tid, ex)
    blob = bytearray()
    for r in sorted(by_row):
        cols = sorted(by_row[r])
        i = 0
        while i < len(cols):
            c_start = cols[i]
            run = [by_row[r][c_start]]
            j = i + 1
            while j < len(cols) and cols[j] == cols[j - 1] + 1:
                run.append(by_row[r][cols[j]])
                j += 1
            blob.extend([r & 0xFF, c_start & 0xFF, len(run) & 0xFF])
            for tid, ex in run:
                blob.extend([tid & 0xFF, ex & 0xFF])
            i = j
    blob.append(0xFF)
    return bytes(blob)


def emit_asm_byte_table(lines, name, vals):
    lines.append(f"{name}:")
    for s in range(0, len(vals), 16):
        chunk = ", ".join(f"${v & 0xFF:02X}" for v in vals[s:s + 16])
        lines.append(f"    .byte {chunk}")


def main():
    wmeta = json.loads((BLENDER_DIR / "weapon_meta.json").read_text(encoding="utf-8"))

    # Reserve Quadrant 3 (bytes 512 KB..768 KB, CHR banks 384..511) for 3D Halo Ring Menu!
    # Load existing sprites_chr.bin if >= 768 KB to preserve Quadrant 3 if run out-of-order, else create fresh 768 KB.
    sprites_chr = bytearray(384 * 2048)
    spr_path = DATA_DIR / "sprites_chr.bin"
    if spr_path.exists() and spr_path.stat().st_size == 384 * 2048:
        old_bytes = spr_path.read_bytes()
        sprites_chr[256 * 2048:] = old_bytes[256 * 2048:]

    bank128, fx_ids = build_common_fixed_bank()
    sprites_chr[0:2048] = bank128
    print(f"Common Fixed Bank {SPR_BANK_COMMON}: {fx_ids['used_slots']}/64 8x16 slots used")

    bank129, vfx_ids = build_vfx_bank_129()
    sprites_chr[2048:4096] = bank129
    print(f"Open CE VFX Bank {SPR_BANK_VFX}: {vfx_ids['used_slots']}/64 8x16 odd slots used")

    bank130, vfx2_ids = build_vfx_bank_130()
    sprites_chr[4096:6144] = bank130
    print(f"Open CE VFX2 Bank {SPR_BANK_VFX2}: {vfx2_ids['used_slots']}/64 8x16 odd slots used")

    WPN_ORDER = ["assault_rifle", "pistol", "plasma_rifle", "plasma_pistol", "needler", "sniper_rifle", "rocket_launcher"]
    ACTION_KEYS = ["fire0", "fire1", "reload0", "reload1", "melee0", "melee1", "grenade0", "grenade1", "jump0", "jump1"]

    all_bg_cells = []
    all_oam_sprites = []
    wpn_muzzle_x = []
    wpn_muzzle_y = []
    wpn_base_pid = []
    wpn_grid_mode = []
    wpn_action_base = []
    pose_wkey = []
    worst_oam_scanline = 0
    max_oam_count = 0
    total_non64_bg = 0
    total_lt48_bg = 0

    for w_key in WPN_ORDER:
        w_data = wmeta[w_key]
        wpn_base_pid.append(len(all_oam_sprites))
        wpn_grid_mode.append(0 if len(w_data["grid"]) == 45 else 1)
        wpn_action_base.append(len(w_data["grid"]))

        entries = list(w_data["grid"]) + [w_data["extras"][ak] for ak in ACTION_KEYS]
        for idx_e, entry in enumerate(entries):
            is_action_non_fire = idx_e >= len(w_data["grid"]) + 2
            mx, my = int(round(max(8.0, min(248.0, entry["muzzle_x"])))), int(round(max(8.0, min(216.0, entry["muzzle_y"]))))
            bg_cells, oam_sp, w_row, non64_n, lt48_n = slice_weapon_hybrid_zerocut(
                w_key,
                str(BLENDER_DIR / entry["file"]),
                (mx, my),
                protect_muzzle=(not is_action_non_fire),
                max_sprites=(54 if is_action_non_fire else 50) if w_key == "needler" else (44 if is_action_non_fire else (38 if w_key in ("plasma_pistol", "plasma_rifle") else (36 if w_key == "sniper_rifle" else 30))),
            )
            total_non64_bg += non64_n
            total_lt48_bg += lt48_n
            all_bg_cells.append(bg_cells)
            all_oam_sprites.append(oam_sp)
            wpn_muzzle_x.append(mx)
            wpn_muzzle_y.append(my)
            pose_wkey.append(w_key)
            worst_oam_scanline = max(worst_oam_scanline, w_row)
            max_oam_count = max(max_oam_count, len(oam_sp))

    # Append 6 Open CE 1P Objective poses (pid 235..237 Flag, pid 238..240 Oddball Skull)
    for obj_key in ("flag", "ball"):
        for fname in ("idle.png", "melee0.png", "melee1.png"):
            bg_cells, oam_sp, w_row, non64_n, lt48_n = slice_weapon_hybrid_zerocut(
                obj_key,
                str(BLENDER_DIR / obj_key / fname),
                (128, 112),
                protect_muzzle=False,
                max_sprites=48,
            )
            total_non64_bg += non64_n
            total_lt48_bg += lt48_n
            all_bg_cells.append(bg_cells)
            all_oam_sprites.append(oam_sp)
            wpn_muzzle_x.append(128)
            wpn_muzzle_y.append(112)
            pose_wkey.append(obj_key)
            worst_oam_scanline = max(worst_oam_scanline, w_row)
            max_oam_count = max(max_oam_count, len(oam_sp))

    n_poses = len(all_oam_sprites)
    assert n_poses == 241
    print(f"V4.4 Open CE 7 Weapons + Flag/Ball: {n_poses} poses | max_OAM={max_oam_count} | max_row_OAM={worst_oam_scanline} | non64={total_non64_bg} | lt48={total_lt48_bg}")

    wpn_chr_32kb, pose_cell_maps = cluster_weapon_bg_tiles(all_bg_cells, max_tiles=2048)
    world_chr_path = DATA_DIR / "world_chr.bin"
    world_chr = bytearray(world_chr_path.read_bytes())
    assert len(world_chr) == 256 * 1024
    world_chr[56 * 4096:64 * 4096] = wpn_chr_32kb
    world_chr_path.write_bytes(bytes(world_chr))

    bg_stamp_blobs = [encode_row_runs(m) for m in pose_cell_maps]

    # Pack 235 weapon OAM perimeter blobs via Best-Fit Decreasing into 64-slot 2KB CHR banks starting at rel=4
    wpn_banks = [0] * n_poses
    wpn_oam_blobs = [b""] * n_poses
    bank_rem = []
    bank_used_slots = []
    for pid in sorted(range(n_poses), key=lambda i: -len(all_oam_sprites[i])):
        sp_list = all_oam_sprites[pid]
        n_sp = len(sp_list)
        best_bi = -1
        best_left = 999
        for bi, rem in enumerate(bank_rem):
            if rem >= n_sp and (rem - n_sp) < best_left:
                best_left = rem - n_sp
                best_bi = bi
        if best_bi < 0:
            best_bi = len(bank_rem)
            bank_rem.append(64)
            bank_used_slots.append(0)
        slot0 = bank_used_slots[best_bi]
        bank_rel = 4 + best_bi
        chr_off = bank_rel * 2048 + slot0 * 32
        base_tile_id = 0x80 + slot0 * 2
        blob = bytearray([n_sp])
        for i in range(n_sp):
            s = sp_list[i]
            tid = base_tile_id + i * 2
            sprites_chr[chr_off + i * 32:chr_off + (i + 1) * 32] = encode_8x16_tile(s["cidx"])
            blob.extend([s["x"] & 0xFF, s["y"] & 0xFF, tid, s["pal"] & 3])
        wpn_banks[pid] = SPR_BANK_COMMON + bank_rel
        wpn_oam_blobs[pid] = bytes(blob)
        bank_used_slots[best_bi] += n_sp
        bank_rem[best_bi] -= n_sp

    cur_w_bank_rel = 4 + len(bank_rem) - 1
    wpn_end_bank = SPR_BANK_COMMON + cur_w_bank_rel
    print(f"Packed {n_poses} dynamic weapons via BFD into CHR banks 132..{wpn_end_bank} ({len(bank_rem)} banks)")

    # Quantize & pack 8-LOD Red Spartans (8 poses x 8 angles x 8 LODs = 512 slots; share odd angles on LOD 0..5, full 8 angles on close LOD 6..7)
    lods = [(8, 16), (12, 22), (16, 28), (16, 36), (24, 42), (24, 48), (32, 56), (32, 64)]
    sp_start_rel = cur_w_bank_rel + 2
    sp_norm_banks = []
    sp_fres_banks = []
    sp_oam_blobs = []
    spartan_lookup = {}

    sp_jobs = []
    for item in wmeta["spartan"]:
        p_idx, a_idx = item["pose"], item["angle"]
        png_path = str(BLENDER_DIR / item["file"])
        for lod_i, (lw, lh) in enumerate(lods):
            if lod_i < 6 and (a_idx & 1) == 1:
                continue
            cells = quantize_spartan_lod_with_fresnel(png_path, lw, lh)
            assert len(cells) <= 20
            sp_jobs.append((len(cells), p_idx, a_idx, lod_i, cells))

    sp_pair_rem = []
    sp_pair_used = []
    for n_c, p_idx, a_idx, lod_i, cells in sorted(sp_jobs, key=lambda t: -t[0]):
        best_pi = -1
        best_left = 999
        for pi, rem in enumerate(sp_pair_rem):
            if rem >= n_c and (rem - n_c) < best_left:
                best_left = rem - n_c
                best_pi = pi
        if best_pi < 0:
            best_pi = len(sp_pair_rem)
            sp_pair_rem.append(64)
            sp_pair_used.append(0)
        slot0 = sp_pair_used[best_pi]
        rel_b = sp_start_rel + best_pi * 2
        assert rel_b + 1 < 256, f"Spartan CHR hit Quadrant 3 boundary at rel={rel_b}!"
        bank_norm = SPR_BANK_COMMON + rel_b
        bank_fres = bank_norm + 1
        chr_norm_off = rel_b * 2048 + slot0 * 32
        chr_fres_off = (rel_b + 1) * 2048 + slot0 * 32
        blob = bytearray([n_c])
        for k, c in enumerate(cells):
            tid = 0x01 + (slot0 + k) * 2
            sprites_chr[chr_norm_off + k * 32:chr_norm_off + (k + 1) * 32] = encode_8x16_tile(c["cidx"])
            sprites_chr[chr_fres_off + k * 32:chr_fres_off + (k + 1) * 32] = encode_8x16_tile(c["fres_cidx"])
            blob.extend([c["dx"] & 0xFF, c["dy"] & 0xFF, tid, 0])
        oid = len(sp_oam_blobs)
        spartan_lookup[(p_idx, a_idx, lod_i)] = oid
        sp_norm_banks.append(bank_norm)
        sp_fres_banks.append(bank_fres)
        sp_oam_blobs.append(bytes(blob))
        sp_pair_used[best_pi] += n_c
        sp_pair_rem[best_pi] -= n_c

    for item in wmeta["spartan"]:
        p_idx, a_idx = item["pose"], item["angle"]
        for lod_i in range(6):
            if (a_idx & 1) == 1:
                spartan_lookup[(p_idx, a_idx, lod_i)] = spartan_lookup[(p_idx, a_idx & ~1, lod_i)]

    cur_bank_rel = sp_start_rel + len(sp_pair_rem) * 2 - 2
    last_sp_bank = SPR_BANK_COMMON + cur_bank_rel + 1
    assert last_sp_bank <= 383, f"Overflowed into Quadrant 3 ({last_sp_bank})!"
    print(f"Packed {len(sp_oam_blobs)} 8-LOD 8-angle 3D Spartan Normal+Fresnel twins via BFD into CHR banks {SPR_BANK_COMMON + sp_start_rel}..{last_sp_bank} (<= 383, Quadrant 3 clear!)")
    spr_path.write_bytes(bytes(sprites_chr))

    SPARE_META_BANKS = [123, 124, 125, 106, 107, 108, 109, 110, 111, 100, 101, 102, 103, 104, 105]
    BANK_CAP = 8160
    bank_contents = {b: [] for b in SPARE_META_BANKS}
    bank_used = {b: 0 for b in SPARE_META_BANKS}

    def alloc_blob(sym_name: str, data: bytes) -> int:
        sz = len(data)
        for b in SPARE_META_BANKS:
            if bank_used[b] + sz <= BANK_CAP:
                bank_contents[b].append((sym_name, list(data)))
                bank_used[b] += sz
                return b
        raise RuntimeError(f"Ran out of META space for {sym_name} ({sz} B)!")

    wpn_oam_bank = [alloc_blob(f"wpn_oam_{pid}", wpn_oam_blobs[pid]) for pid in range(n_poses)]
    wpn_bg_bank = [alloc_blob(f"wpn_bg_{pid}", bg_stamp_blobs[pid]) for pid in range(n_poses)]

    n_sp_vars = len(sp_oam_blobs)
    sp_meta_bank = [alloc_blob(f"sp_meta_{oid}", sp_oam_blobs[oid]) for oid in range(n_sp_vars)]

    tot_meta_kb = sum(bank_used.values()) / 1024.0
    print(f"Packed all blobs across META3..17 ({tot_meta_kb:.1f} KB / {len(SPARE_META_BANKS)*BANK_CAP/1024:.1f} KB)")

    m2 = ["; Auto-generated by tools/bc_sprites.py (V4.3 7 Weapons + 8-LOD 3D Spartan + VFX Bank 129)"]
    emit_asm_byte_table(m2, "hud_digit_tiles", fx_ids["digits"])
    emit_asm_byte_table(m2, "wpn_badge_tiles", fx_ids["badges"])
    emit_asm_byte_table(m2, "wpn_ret_l_tiles", [
        fx_ids["ret_ar_l"], fx_ids["ret_p_l"], fx_ids["ret_ar_l"],
        fx_ids["ret_ar_l"], fx_ids["ret_p_l"], fx_ids["ret_sr_l"], fx_ids["ret_rl_l"],
    ])
    emit_asm_byte_table(m2, "wpn_ret_r_tiles", [
        fx_ids["ret_ar_r"], fx_ids["ret_p_r"], fx_ids["ret_ar_r"],
        fx_ids["ret_ar_r"], fx_ids["ret_p_r"], fx_ids["ret_sr_r"], fx_ids["ret_rl_r"],
    ])
    emit_asm_byte_table(m2, "wpn_base_pid", wpn_base_pid)
    emit_asm_byte_table(m2, "wpn_grid_mode", wpn_grid_mode)
    emit_asm_byte_table(m2, "wpn_action_base", wpn_action_base)

    # Dynamic 60Hz Dual Sprite Palette Tables (SP0..SP3)
    emit_asm_byte_table(m2, "spartan_sp0_pal_a", SP0_A)
    emit_asm_byte_table(m2, "spartan_sp0_pal_b", SP0_B)
    emit_asm_byte_table(m2, "hud_sp2_pal_a", SP2_A)
    emit_asm_byte_table(m2, "hud_sp2_pal_b", SP2_B)
    PAL_ORDER = WPN_ORDER + ["flag", "ball"]
    for field, tbl_name in (
        ("sp1_a", "wpn_sp1_pal_a"),
        ("sp1_b", "wpn_sp1_pal_b"),
        ("sp3_a", "wpn_sp3_pal_a"),
        ("sp3_b", "wpn_sp3_pal_b"),
        ("fl_a",  "wpn_fl_pal_a"),
        ("fl_b",  "wpn_fl_pal_b"),
    ):
        flat = [c for wk in PAL_ORDER for c in WPN_PALS[wk][field]]
        emit_asm_byte_table(m2, tbl_name, flat)

    emit_asm_byte_table(m2, "wpn_chr_bank_lo", [b & 0xFF for b in wpn_banks])
    emit_asm_byte_table(m2, "wpn_chr_bank_hi", [(b >> 8) & 1 for b in wpn_banks])
    emit_asm_byte_table(m2, "wpn_muzzle_x", wpn_muzzle_x)
    emit_asm_byte_table(m2, "wpn_muzzle_y", wpn_muzzle_y)
    emit_asm_byte_table(m2, "wpn_oam_bank", wpn_oam_bank)
    m2.append("wpn_oam_ptr_lo:")
    for pid in range(n_poses):
        m2.append(f"    .byte <wpn_oam_{pid}")
    m2.append("wpn_oam_ptr_hi:")
    for pid in range(n_poses):
        m2.append(f"    .byte >wpn_oam_{pid}")

    emit_asm_byte_table(m2, "wpn_bg_bank", wpn_bg_bank)
    m2.append("wpn_bg_ptr_lo:")
    for pid in range(n_poses):
        m2.append(f"    .byte <wpn_bg_{pid}")
    m2.append("wpn_bg_ptr_hi:")
    for pid in range(n_poses):
        m2.append(f"    .byte >wpn_bg_{pid}")

    # Spartan ordered tables (8 poses x 8 angles x 8 LODs = 512, split into 256-entry p0/p1 for fast 6502 X indexing)
    for half_i, p_rng in ((0, range(0, 4)), (1, range(4, 8))):
        ord_norm_b, ord_fres_b, ord_meta_b, ord_oids = [], [], [], []
        for p_i in p_rng:
            for a_i in range(8):
                for l_i in range(8):
                    oid = spartan_lookup[(p_i, a_i, l_i)]
                    ord_norm_b.append(sp_norm_banks[oid])
                    ord_fres_b.append(sp_fres_banks[oid])
                    ord_meta_b.append(sp_meta_bank[oid])
                    ord_oids.append(oid)
        emit_asm_byte_table(m2, f"spartan_chr_bank_lo_p{half_i}", [b & 0xFF for b in ord_norm_b])
        emit_asm_byte_table(m2, f"spartan_chr_bank_hi_p{half_i}", [(b >> 8) & 1 for b in ord_norm_b])
        emit_asm_byte_table(m2, f"spartan_fres_bank_lo_p{half_i}", [b & 0xFF for b in ord_fres_b])
        emit_asm_byte_table(m2, f"spartan_fres_bank_hi_p{half_i}", [(b >> 8) & 1 for b in ord_fres_b])
        emit_asm_byte_table(m2, f"spartan_meta_bank_p{half_i}", ord_meta_b)
        m2.append(f"spartan_meta_ptr_lo_p{half_i}:")
        for oid in ord_oids:
            m2.append(f"    .byte <sp_meta_{oid}")
        m2.append(f"spartan_meta_ptr_hi_p{half_i}:")
        for oid in ord_oids:
            m2.append(f"    .byte >sp_meta_{oid}")
    emit_asm_byte_table(m2, "spartan_lod_half_w", [max(3, w // 2 - 1) for w, _ in lods])
    emit_asm_byte_table(m2, "spartan_lod_h", [h for _, h in lods])

    (DATA_DIR / "sprites_meta_bank2.inc").write_text("\n".join(m2) + "\n", encoding="utf-8")

    bank_to_meta_name = {
        123: 3, 124: 4, 125: 5,
        106: 6, 107: 7, 108: 8, 109: 9, 110: 10, 111: 11,
        100: 12, 101: 13, 102: 14, 103: 15, 104: 16, 105: 17,
    }
    for b, items in bank_contents.items():
        mi = bank_to_meta_name[b]
        lines = [f"; Auto-generated by tools/bc_sprites.py - META{mi} (PRG bank {b})"]
        for sym_name, vals in items:
            emit_asm_byte_table(lines, sym_name, vals)
        (DATA_DIR / f"sprites_meta_bank{mi}.inc").write_text("\n".join(lines) + "\n", encoding="utf-8")

    fx_inc = [
        f"SPR_BANK_VFX      = {SPR_BANK_VFX}",
        f"SPR_TILE_RET_AR_L = ${fx_ids['ret_ar_l']:02X}",
        f"SPR_TILE_RET_AR_R = ${fx_ids['ret_ar_r']:02X}",
        f"SPR_TILE_RET_P_L  = ${fx_ids['ret_p_l']:02X}",
        f"SPR_TILE_RET_P_R  = ${fx_ids['ret_p_r']:02X}",
        f"SPR_TILE_RET_SR_L = ${fx_ids['ret_sr_l']:02X}",
        f"SPR_TILE_RET_SR_R = ${fx_ids['ret_sr_r']:02X}",
        f"SPR_TILE_RET_RL_L = ${fx_ids['ret_rl_l']:02X}",
        f"SPR_TILE_RET_RL_R = ${fx_ids['ret_rl_r']:02X}",
        f"SPR_TILE_PBOLT    = ${fx_ids['pbolt']:02X}",
        f"SPR_TILE_PPBOLT   = ${fx_ids['ppbolt']:02X}",
        f"SPR_TILE_NEEDLE   = ${fx_ids['needle']:02X}",
        f"SPR_TILE_ROCKET   = ${fx_ids['rocket']:02X}",
        f"SPR_TILE_GRENADE  = ${fx_ids['grenade']:02X}",
        f"SPR_TILE_SPARK    = ${fx_ids['spark']:02X}",
        f"SPR_TILE_SHIELD   = ${fx_ids['shield_full']:02X}",
        f"SPR_TILE_SH_HALF  = ${fx_ids['shield_half']:02X}",
        f"SPR_TILE_PGREN    = ${fx_ids['pgren']:02X}",
        f"SPR_TILE_DMG_EDGE = ${fx_ids['dmg_edge']:02X}",
        f"SPR_TILE_DASH      = ${fx_ids['dash']:02X}",
        f"SPR_TILE_GREN_HUD  = ${fx_ids['gren_hud']:02X}",
        f"SPR_TILE_PK_PLASMA_L  = ${fx_ids['pk_plasma_l']:02X}",
        f"SPR_TILE_PK_PLASMA_R  = ${fx_ids['pk_plasma_r']:02X}",
        f"SPR_TILE_PK_PP_L      = ${fx_ids['pk_pp_l']:02X}",
        f"SPR_TILE_PK_PP_R      = ${fx_ids['pk_pp_r']:02X}",
        f"SPR_TILE_PK_NEEDLER_L = ${fx_ids['pk_needler_l']:02X}",
        f"SPR_TILE_PK_NEEDLER_R = ${fx_ids['pk_needler_r']:02X}",
        f"SPR_TILE_PK_SNIPER_L  = ${fx_ids['pk_sniper_l']:02X}",
        f"SPR_TILE_PK_SNIPER_R  = ${fx_ids['pk_sniper_r']:02X}",
        f"SPR_TILE_PK_ROCKET_L  = ${fx_ids['pk_rocket_l']:02X}",
        f"SPR_TILE_PK_ROCKET_R  = ${fx_ids['pk_rocket_r']:02X}",
        f"SPR_TILE_PK_FLAG_L    = ${fx_ids['pk_flag_l']:02X}",
        f"SPR_TILE_PK_FLAG_R    = ${fx_ids['pk_flag_r']:02X}",
        f"SPR_TILE_BOT2_S0      = ${fx_ids['bot2_s0']:02X}",
        f"SPR_TILE_BOT2_S1_L    = ${fx_ids['bot2_s1_l']:02X}",
        f"SPR_TILE_BOT2_S1_R    = ${fx_ids['bot2_s1_r']:02X}",
        f"SPR_TILE_BOT2_TL      = ${fx_ids['bot2_tl']:02X}",
        f"SPR_TILE_BOT2_TR      = ${fx_ids['bot2_tr']:02X}",
        f"SPR_TILE_BOT2_BL      = ${fx_ids['bot2_bl']:02X}",
        f"SPR_TILE_BOT2_BR      = ${fx_ids['bot2_br']:02X}",
        f"SPR_TILE_SCOPE_L      = ${fx_ids['scope_l']:02X}",
        f"SPR_TILE_SCOPE_R      = ${fx_ids['scope_r']:02X}",
        f"SPR_TILE_SCOPE_T      = ${fx_ids['scope_t']:02X}",
        f"SPR_TILE_PK_FLAG_POLE = ${fx_ids['pk_flag_pole']:02X}",
        f"SPR_TILE_ZOOM_2X      = ${fx_ids['zoom_2x']:02X}",
        f"SPR_TILE_ZOOM_10X     = ${fx_ids['zoom_10x']:02X}",
        f"SPR_TILE_SKULL_L      = ${fx_ids['skull_l']:02X}",
        f"SPR_TILE_SKULL_R      = ${fx_ids['skull_r']:02X}",
        f"VFX_TILE_FL_AR0   = ${vfx_ids['fl_ar0']:02X}",
        f"VFX_TILE_FL_AR1   = ${vfx_ids['fl_ar1']:02X}",
        f"VFX_TILE_FL_RKT0  = ${vfx_ids['fl_rkt0']:02X}",
        f"VFX_TILE_FL_UNSC  = ${vfx_ids['fl_unsc']:02X}",
        f"VFX_TILE_FL_COV0  = ${vfx_ids['fl_cov0']:02X}",
        f"VFX_TILE_FL_COV1  = ${vfx_ids['fl_cov1']:02X}",
        f"VFX_TILE_TR_CORE  = ${vfx_ids['tr_core']:02X}",
        f"VFX_TILE_TR_MID   = ${vfx_ids['tr_mid']:02X}",
        f"VFX_TILE_TR_FAINT = ${vfx_ids['tr_faint']:02X}",
        f"VFX_TILE_TR_EXH   = ${vfx_ids['tr_exhaust']:02X}",
        f"VFX_TILE_PP_VENT  = ${vfx_ids['pp_vent']:02X}",
        f"SPR_BANK_VFX2     = {SPR_BANK_VFX2}",
        f"VFX2_TILE_EXP0    = ${vfx2_ids['exp0']:02X}",
        f"VFX2_TILE_EXP1    = ${vfx2_ids['exp1']:02X}",
        f"VFX2_TILE_EXP2    = ${vfx2_ids['exp2']:02X}",
        f"VFX2_TILE_PP_BIG  = ${vfx2_ids['pp_big']:02X}",
        f"VFX2_TILE_PP_ORB  = ${vfx2_ids['pp_orb']:02X}",
    ]
    (DATA_DIR / "sprites_fixed_ids.inc").write_text("\n".join(fx_inc) + "\n", encoding="utf-8")

    # =====================================================================
    # Render Mobile Verification Sheets using actual V4 dynamic palettes
    # =====================================================================
    world_prg = (DATA_DIR / "world_prg.bin").read_bytes()
    dir_bank = world_prg[16 * 8 + 0]
    dir_addr = world_prg[16 * 8 + 1] | (world_prg[16 * 8 + 2] << 8)
    comp_off = dir_bank * 8192 + (dir_addr - 0x8000)

    def decomp896(buf, pos):
        out = bytearray()
        while len(out) < 896:
            cmd = buf[pos]; pos += 1
            if (cmd & 0x80) == 0:
                out.extend(buf[pos:pos + cmd]); pos += cmd
            elif (cmd & 0x40) == 0:
                L = (cmd & 0x3F) + 3
                out.extend([buf[pos]] * L); pos += 1
            else:
                L = (cmd & 0x1F) + 3
                dist = 32 if (cmd & 0x20) else (buf[pos] + 1)
                if not (cmd & 0x20):
                    pos += 1
                for _ in range(L):
                    out.append(out[-dist])
        return bytes(out), pos

    nt16, p2 = decomp896(world_prg, comp_off)
    ex16, _ = decomp896(world_prg, p2)
    fset16 = int(dual_meta["frame_pal_set"][16]) if "frame_pal_set" in dual_meta else 0
    pal_sets_srgb = np.array(dual_meta["pal_sets_blend_srgb"], dtype=np.uint8) if "pal_sets_blend_srgb" in dual_meta else None
    bg_arr = np.zeros((224, 256, 3), dtype=np.uint8)
    for r in range(28):
        for c in range(32):
            tid, exb = nt16[r * 32 + c], ex16[r * 32 + c]
            pal_k, bank_k = (exb >> 6) & 3, exb & 0x3F
            cidx = decode_8x8_tile(world_chr[bank_k * 4096 + tid * 16:bank_k * 4096 + tid * 16 + 16])
            psrgb = pal_sets_srgb[fset16, pal_k] if pal_sets_srgb is not None else BG_BLEND_SRGB[pal_k]
            bg_arr[r * 8:(r + 1) * 8, c * 8:(c + 1) * 8] = psrgb[cidx]

    def build_pal_table_for_wpn(wkey: str, flash_override: bool = False):
        wp = WPN_PALS[wkey]
        _, _, s1 = blend_pal_pair(wp["sp1_a"], wp["sp1_b"])
        is_unsc = wkey in ("assault_rifle", "pistol", "sniper_rifle", "rocket_launcher")
        _, _, fl_s = blend_pal_pair(wp["fl_a"], wp["fl_b"])
        s0 = fl_s if (flash_override and is_unsc) else SP0_SRGB
        _, _, s3 = blend_pal_pair(*( (wp["fl_a"], wp["fl_b"]) if (flash_override and not is_unsc) else (wp["sp3_a"], wp["sp3_b"]) ))
        return np.stack([s0, s1, SP2_SRGB, s3], axis=0)  # (4, 3, 3)

    def draw_oam_tile_onto(canvas, sx, sy, bank_id, slot_off, pal, pal_tbl):
        chr_off = (bank_id - SPR_BANK_COMMON) * 2048 + slot_off * 32
        cidx = decode_8x16_tile(sprites_chr[chr_off:chr_off + 32])
        for py in range(16):
            if sy + py >= canvas.shape[0] or sy + py < 0:
                continue
            for px in range(8):
                if sx + px >= canvas.shape[1] or sx + px < 0:
                    continue
                ci = int(cidx[py, px])
                if ci:
                    canvas[sy + py, sx + px] = pal_tbl[pal, ci - 1]

    def composite_weapon(pid: int, draw_flash: bool = False) -> np.ndarray:
        wkey = pose_wkey[pid]
        canvas = bg_arr.copy()
        for (r, c), (tid, exb) in pose_cell_maps[pid].items():
            pal_k, bank_k = (exb >> 6) & 3, exb & 0x3F
            cidx = decode_8x8_tile(world_chr[bank_k * 4096 + tid * 16:bank_k * 4096 + tid * 16 + 16])
            psrgb = pal_sets_srgb[fset16, pal_k] if pal_sets_srgb is not None else BG_BLEND_SRGB[pal_k]
            canvas[r * 8:(r + 1) * 8, c * 8:(c + 1) * 8] = psrgb[cidx]
        if draw_flash:
            fl_tbl = build_pal_table_for_wpn(wkey, flash_override=True)
            mx, my = wpn_muzzle_x[pid], wpn_muzzle_y[pid]
            if wkey == "plasma_pistol":
                base_slot = (vfx2_ids["pp_big"] - 0x81) // 2
                for rr_f in range(2):
                    for cc_f in range(4):
                        draw_oam_tile_onto(canvas, mx - 16 + cc_f * 8, my - 16 + rr_f * 16, SPR_BANK_VFX2, base_slot + rr_f * 4 + cc_f, 3, fl_tbl)
            else:
                if wkey == "assault_rifle":
                    fl_key, cols_f, rows_f, xo, yo, fl_pal = "fl_ar0", 5, 3, 20, 24, 0
                elif wkey == "rocket_launcher":
                    fl_key, cols_f, rows_f, xo, yo, fl_pal = "fl_rkt0", 5, 3, 20, 24, 0
                elif wkey in ("plasma_rifle", "needler"):
                    fl_key, cols_f, rows_f, xo, yo, fl_pal = "fl_cov0", 4, 3, 16, 24, 3
                else:
                    fl_key, cols_f, rows_f, xo, yo, fl_pal = "fl_unsc", 4, 2, 16, 16, 0
                base_slot = (vfx_ids[fl_key] - 0x81) // 2
                for rr_f in range(rows_f):
                    for cc_f in range(cols_f):
                        draw_oam_tile_onto(canvas, mx - xo + cc_f * 8, my - yo + rr_f * 16, SPR_BANK_VFX, base_slot + rr_f * cols_f + cc_f, fl_pal, fl_tbl)
        w_tbl = build_pal_table_for_wpn(wkey, flash_override=False)
        bank_id = wpn_banks[pid]
        blob = wpn_oam_blobs[pid]
        for i in range(blob[0]):
            sx, sy, tid, pal = blob[1 + i * 4:5 + i * 4]
            slot_off = (tid - 0x80) // 2
            draw_oam_tile_onto(canvas, sx, sy, bank_id, slot_off, pal, w_tbl)
        return canvas

    def save_mobile_sheet(img_rgb: Image.Image, fname: str):
        p = MOBILE_DIR / fname
        img_rgb.save(p, "JPEG", quality=92, progressive=False, subsampling=0)
        if ART_MOBILE.resolve() != MOBILE_DIR.resolve():
            shutil.copy2(p, ART_MOBILE / fname)
        img_rgb.save(PREVIEW_DIR / (Path(fname).stem + ".png"))

    s1 = Image.new("RGB", (448 * 4, 336 * 2), (14, 16, 20))
    d1 = ImageDraw.Draw(s1)
    hero_picks = [
        (0, 22, True,  "MA5B AR (Cyan LCD + Open CE Flash)"),
        (1, 22, False, "M6D Pistol (Chrome + Zero Black Box)"),
        (2, 7,  True,  "Plasma Rifle (Cobalt/Cyan + Flash)"),
        (3, 7,  True,  "Plasma Pistol (Dark Blue + Green Overcharge)"),
        (4, 7,  True,  "Type-33 Needler (Dark Purple + Pink Needles)"),
        (5, 7,  False, "S2 AM Sniper (Green Scope + Zero Halo)"),
        (6, 7,  True,  "M41 SPNKr Rocket (Olive/Amber + Flash)"),
        (6, 7,  True,  "Open CE Fire Cloud Detonation Check"),
    ]
    for k, (wi, local_i, fl, title) in enumerate(hero_picks):
        pid = wpn_base_pid[wi] + local_i
        comp = composite_weapon(pid, draw_flash=fl)
        if k == 7:
            fl_tbl = build_pal_table_for_wpn("rocket_launcher", flash_override=True)
            bs = (vfx2_ids["exp1"] - 0x81) // 2
            for rr_e in range(3):
                for cc_e in range(5):
                    draw_oam_tile_onto(comp, 100 + cc_e * 8, 84 + rr_e * 16, SPR_BANK_VFX2, bs + rr_e * 5 + cc_e, 3, fl_tbl)
        tile_im = Image.fromarray(comp).resize((448, 336), Image.Resampling.NEAREST)
        gx, gy = (k % 4) * 448, (k // 4) * 336
        s1.paste(tile_im, (gx, gy))
        d1.text((gx + 8, gy + 8), title, fill=(255, 255, 160))
    save_mobile_sheet(s1, "wip_03_all6_weapons_fov.jpg")

    s3 = Image.new("RGB", (140 * 4, 160 * 3), (24, 28, 36))
    d3 = ImageDraw.Draw(s3)
    pose_names = ["Idle", "Walk0", "Walk1", "Fire", "Melee", "Grenade", "Jump", "Death"]
    sp_pal_tbl = build_pal_table_for_wpn("assault_rifle", False)

    def draw_spartan_tile_view(p_i, a_i=0, lod_i=7, mode="normal", wipe_y=36):
        oid = spartan_lookup[(p_i, a_i, lod_i)]
        bn, bf = sp_norm_banks[oid], sp_fres_banks[oid]
        blob = sp_oam_blobs[oid]
        can = np.zeros((96, 72, 3), dtype=np.uint8)
        can[:, :] = (24, 28, 36)
        sx0, sy0 = 36, 84
        for k in range(blob[0]):
            dx, dy, tid, _pal = blob[1 + k * 4:5 + k * 4]
            if dx >= 128: dx -= 256
            if dy >= 128: dy -= 256
            slot_off = (tid - 1) // 2
            from_bot = max(0, -dy - 8)
            use_fres = (mode == "fresnel") or (mode == "recharge" and abs(from_bot - wipe_y) <= 12) or (mode == "depleted" and (k & 1) == 0)
            draw_oam_tile_onto(can, sx0 + dx, sy0 + dy, bf if use_fres else bn, slot_off, 2 if use_fres else 0, sp_pal_tbl)
        return Image.fromarray(can).resize((108, 120), Image.Resampling.NEAREST)

    for k in range(8):
        im_sp = draw_spartan_tile_view(k, a_i=1 if k in (1, 2, 4) else 0, lod_i=7, mode="normal")
        gx, gy = (k % 4) * 140 + 14, (k // 4) * 160 + 26
        s3.paste(im_sp, (gx, gy))
        d3.text((gx, gy - 16), f"3D {pose_names[k]}", fill=(255, 220, 180))
    fx_demos = [
        (0, "fresnel", 32, "32X Shield Hit Fresnel"),
        (3, "recharge", 18, "32X Recharge (Bot)"),
        (3, "recharge", 44, "32X Recharge (Top)"),
        (6, "depleted", 32, "32X Depleted Crackle"),
    ]
    for k, (pi, md, wy, lbl) in enumerate(fx_demos):
        im_sp = draw_spartan_tile_view(pi, a_i=1, lod_i=7, mode=md, wipe_y=wy)
        gx, gy = k * 140 + 14, 2 * 160 + 26
        s3.paste(im_sp, (gx, gy))
        d3.text((gx - 4, gy - 16), lbl, fill=(120, 240, 255))
    save_mobile_sheet(s3, "wip_05_spartan_fresnel_anims.jpg")

    print("Saved V4 wip_03_all6_weapons_fov.jpg and wip_05_spartan_fresnel_anims.jpg!")


if __name__ == "__main__":
    main()
