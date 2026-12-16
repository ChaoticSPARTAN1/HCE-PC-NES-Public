#!/usr/bin/env python3
"""Step 2 (V2 ExGrafix): Quantize Battle Creek linear RGB frames to MMC5 ExGrafix ($5104=$01)
using 4 isoluminant 60 Hz dual-palette pairs, OKLab semantic color placement (zero green bleed
on rock arches/cliffs), scanline-coherent ordered dithering, 56 x 4KB palette-grouped
CHR banks (224 KB), and dual 896-byte DP RLE+LZ77 compression.
"""
import json
import os
import time
import shutil
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
BUILD = ROOT / "build"
DATA_DIR = BUILD / "data"
PREVIEW_DIR = BUILD / "preview"
MOBILE_DIR = PREVIEW_DIR / "mobile"
ART_MOBILE = MOBILE_DIR
for d in (DATA_DIR, PREVIEW_DIR, MOBILE_DIR, ART_MOBILE):
    d.mkdir(parents=True, exist_ok=True)

# Fallback canonical 2C02 NES palette (overridden by build/data/mesen_nes_palette.json if present)
DEFAULT_NES_SRGB = np.array([
    (84, 84, 84), (0, 30, 116), (8, 16, 144), (48, 0, 136),
    (68, 0, 100), (92, 0, 48), (84, 4, 0), (60, 24, 0),
    (32, 42, 0), (8, 58, 0), (0, 64, 0), (0, 60, 0),
    (0, 50, 60), (0, 0, 0), (0, 0, 0), (0, 0, 0),
    (152, 150, 152), (8, 76, 196), (48, 50, 236), (92, 30, 228),
    (136, 20, 176), (160, 20, 100), (152, 34, 32), (120, 60, 0),
    (84, 90, 0), (40, 114, 0), (8, 124, 0), (0, 118, 40),
    (0, 102, 120), (0, 0, 0), (0, 0, 0), (0, 0, 0),
    (236, 238, 236), (76, 154, 236), (120, 124, 236), (176, 98, 236),
    (228, 84, 236), (236, 88, 180), (236, 106, 100), (212, 136, 32),
    (160, 170, 0), (116, 196, 0), (76, 208, 32), (56, 204, 108),
    (56, 180, 204), (60, 60, 60), (0, 0, 0), (0, 0, 0),
    (236, 238, 236), (168, 204, 236), (188, 188, 236), (212, 178, 236),
    (236, 174, 236), (236, 174, 212), (236, 180, 176), (228, 196, 144),
    (204, 210, 120), (180, 222, 120), (168, 226, 144), (152, 226, 180),
    (160, 214, 228), (160, 162, 160), (0, 0, 0), (0, 0, 0),
], dtype=np.uint8)


def load_mesen_srgb() -> np.ndarray:
    pal = DEFAULT_NES_SRGB.copy()
    cal_path = DATA_DIR / "mesen_nes_palette.json"
    if cal_path.exists():
        raw = json.loads(cal_path.read_text(encoding="utf-8"))
        for k, rgb in raw.items():
            cid = int(k, 16)
            if 0 <= cid < 64:
                pal[cid] = np.array(rgb, dtype=np.uint8)
        print(f"Loaded exact Mesen 2C02 RGB calibration from {cal_path}")
    return pal


NES_SRGB = load_mesen_srgb()

# Curated Isoluminant 60 Hz Per-Scene Dual-Palette Sets (4 sets x 4 palettes x 4 bytes)
# Set 0: OUTDOOR_VALLEY (Sandstone Rock Arch, Olive Grass, Sky/Water, Forerunner Stone)
# Set 1: OUTDOOR_SKYLINE (Sandstone, HYBRID Sky+Cliff [0F, 07/08, 21, 31], Sky/Water, Stone)
# Set 2: INTERIOR_COOL (Warm Trim, Cool Forerunner Slate [0F, 01/02, 0C, 11/12], Glow, Stone)
# Set 3: INTERIOR_MOSS (Warm Trim, Mossy Stone [0F, 09/08, 19/18, 28], Steel Accent, Stone)
PAL_SETS_A = np.array([
    [
        [0x0F, 0x07, 0x17, 0x27],
        [0x0F, 0x09, 0x19, 0x28],
        [0x0F, 0x11, 0x21, 0x31],
        [0x0F, 0x2D, 0x10, 0x30],
    ],
    [
        [0x0F, 0x07, 0x17, 0x27],
        [0x0F, 0x07, 0x21, 0x31],  # Hybrid Sky+Cliff: Black + Cliff Shadow + Sky Blue + Cloud White-Blue
        [0x0F, 0x11, 0x21, 0x31],
        [0x0F, 0x2D, 0x10, 0x30],
    ],
    [
        [0x0F, 0x07, 0x17, 0x27],
        [0x0F, 0x01, 0x0C, 0x11],  # Cool Forerunner Interior Slate-Indigo Steel
        [0x0F, 0x11, 0x21, 0x31],
        [0x0F, 0x2D, 0x10, 0x30],
    ],
    [
        [0x0F, 0x07, 0x17, 0x27],
        [0x0F, 0x09, 0x19, 0x28],  # Interior Mossy Stone
        [0x0F, 0x11, 0x21, 0x31],
        [0x0F, 0x2D, 0x10, 0x30],
    ],
], dtype=np.uint8)

PAL_SETS_B = np.array([
    [
        [0x0F, 0x08, 0x18, 0x27],
        [0x0F, 0x08, 0x18, 0x28],
        [0x0F, 0x11, 0x21, 0x31],
        [0x0F, 0x2D, 0x3D, 0x30],
    ],
    [
        [0x0F, 0x08, 0x18, 0x27],
        [0x0F, 0x08, 0x21, 0x31],
        [0x0F, 0x11, 0x21, 0x31],
        [0x0F, 0x2D, 0x3D, 0x30],
    ],
    [
        [0x0F, 0x08, 0x18, 0x27],
        [0x0F, 0x02, 0x0C, 0x12],
        [0x0F, 0x11, 0x21, 0x31],
        [0x0F, 0x2D, 0x3D, 0x30],
    ],
    [
        [0x0F, 0x08, 0x18, 0x27],
        [0x0F, 0x08, 0x18, 0x28],
        [0x0F, 0x11, 0x21, 0x31],
        [0x0F, 0x2D, 0x3D, 0x30],
    ],
], dtype=np.uint8)

PAL_A = PAL_SETS_A[0]
PAL_B = PAL_SETS_B[0]

BAYER_4X4 = np.array([
    [0,  8,  2, 10],
    [12, 4, 14,  6],
    [3, 11,  1,  9],
    [15, 7, 13,  5],
], dtype=np.int32)


def srgb_to_linear(u8_rgb: np.ndarray) -> np.ndarray:
    c = u8_rgb.astype(np.float32) / 255.0
    return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4).astype(np.float32)


def linear_to_srgb(lin: np.ndarray) -> np.ndarray:
    x = np.clip(lin, 0.0, 1.0)
    s = np.where(x <= 0.0031308, 12.92 * x, 1.055 * np.power(np.maximum(x, 0.0), 1.0 / 2.4) - 0.055)
    return np.clip(np.round(s * 255.0), 0, 255).astype(np.uint8)


def linear_to_oklab(lin: np.ndarray) -> np.ndarray:
    r, g, b = lin[..., 0], lin[..., 1], lin[..., 2]
    l = np.cbrt(np.maximum(0.4122214708 * r + 0.5363325363 * g + 0.0514459929 * b, 0.0))
    m = np.cbrt(np.maximum(0.2119034982 * r + 0.6806995451 * g + 0.1073969566 * b, 0.0))
    s = np.cbrt(np.maximum(0.0883024619 * r + 0.2817188376 * g + 0.6299787005 * b, 0.0))
    L = 0.2104542553 * l + 0.7936177850 * m - 0.0040720468 * s
    a = 1.9779984951 * l - 2.4285922050 * m + 0.4505937099 * s
    B = 0.0259040371 * l + 0.7827717662 * m - 0.8086757660 * s
    return np.stack([L, a, B], axis=-1)


NES_LINEAR = srgb_to_linear(NES_SRGB)
PAL_SETS_BLEND_LIN = 0.5 * (NES_LINEAR[PAL_SETS_A] + NES_LINEAR[PAL_SETS_B])  # (4, 4, 4, 3)
PAL_SETS_BLEND_SRGB = linear_to_srgb(PAL_SETS_BLEND_LIN)                       # (4, 4, 4, 3)
PAL_BLEND_LIN = PAL_SETS_BLEND_LIN[0]
PAL_BLEND_SRGB = PAL_SETS_BLEND_SRGB[0]
PAL_BLEND_OKLAB = linear_to_oklab(PAL_BLEND_LIN)


def lift_exposure(lin: np.ndarray, layer_ids: np.ndarray | None = None) -> np.ndarray:
    """Shadow-preserving exposure lift + dark-interior auto-exposure + soft stone gamma
    so concrete roofs dither smoothly and interiors keep rich architectural detail.
    """
    arr = np.clip(lin.astype(np.float32), 0.0, 1.0)
    out = np.empty_like(arr)
    for i in range(arr.shape[0]):
        f = arr[i]
        p92 = float(np.percentile(f, 92))
        if p92 < 0.055:
            raw_g = float(np.clip(0.115 / max(p92, 0.012), 1.48, 3.4))
            g = 0.55 * raw_g + 0.45 * 1.48 if p92 > 0.032 else raw_g
        else:
            g = 1.42
        lifted = np.clip(f * g + 0.004, 0.0, 1.0)
        if layer_ids is not None:
            # Soften harsh highlights on Forerunner stone (layer 3) so $2D/$10/$3D reads clean without $30 dots
            st = layer_ids[i] == 3
            if np.any(st):
                lifted[st] = np.clip(lifted[st] * 0.88 + 0.008, 0.0, 1.0)
        out[i] = lifted
    return out


def build_palette_lut(p_lin: np.ndarray, lut_n: int = 28, pairs=None, w_lab=(1.0, 2.2, 1.6)):
    """Build 3D linear-light ordered-dither LUT over allowed index pairs in a 4-color palette."""
    p_lab = linear_to_oklab(p_lin)  # (4, 3)
    coords = np.linspace(0.0, 1.0, lut_n, dtype=np.float32)
    r, g, b = np.meshgrid(coords, coords, coords, indexing="ij")
    C = np.stack([r, g, b], axis=-1).reshape(-1, 3)
    C_lab = linear_to_oklab(C)

    best_err = np.full(C.shape[0], 1e9, dtype=np.float32)
    best_i = np.zeros(C.shape[0], dtype=np.uint8)
    best_j = np.zeros(C.shape[0], dtype=np.uint8)
    best_aq = np.zeros(C.shape[0], dtype=np.uint8)

    w_arr = np.array(w_lab, dtype=np.float32)
    if pairs is None:
        pairs = [(0, 1, 0.018), (1, 2, 0.018), (2, 3, 0.018)]
    for i, j, pen_w in pairs:
        pi, pj = p_lin[i], p_lin[j]
        v = pj - pi
        vv = float(np.dot(v, v))
        if vv < 1e-6:
            # Single-color degenerate pair
            dl = (C_lab - p_lab[i][None, :]) * w_arr[None, :]
            err = np.sum(dl ** 2, axis=1)
            mask = err < best_err
            best_err[mask] = err[mask]
            best_i[mask] = i
            best_j[mask] = i
            best_aq[mask] = 0
            continue
        t = np.clip(np.dot(C - pi, v) / vv, 0.0, 1.0)
        proj = pi + t[:, None] * v[None, :]
        proj_lab = linear_to_oklab(proj)
        dl = (C_lab - proj_lab) * w_arr[None, :]
        dist2 = np.sum(dl ** 2, axis=1)
        vv_lab = float(np.sum(((p_lab[j] - p_lab[i]) * w_arr) ** 2))
        err = dist2 + pen_w * vv_lab * (t * (1.0 - t))
        mask = err < best_err
        best_err[mask] = err[mask]
        best_i[mask] = i
        best_j[mask] = j
        best_aq[mask] = np.clip(np.round(t[mask] * 16.0), 0, 16).astype(np.uint8)

    shape = (lut_n, lut_n, lut_n)
    return best_i.reshape(shape), best_j.reshape(shape), best_aq.reshape(shape)


def assign_frame_pal_sets(layer_ids: np.ndarray) -> np.ndarray:
    """Assign each frame to one of the 4 curated scene palette sets from raytraced layer coverage."""
    N = layer_ids.shape[0]
    sky_f = np.mean(layer_ids == 0, axis=(1, 2))
    grass_f = np.mean(layer_ids == 2, axis=(1, 2))
    stone_f = np.mean(layer_ids == 3, axis=(1, 2))

    fset = np.zeros(N, dtype=np.uint8)
    for i in range(N):
        if sky_f[i] >= 0.025 and grass_f[i] < 0.025:
            fset[i] = 1  # OUTDOOR_SKYLINE with Sky+Cliff Hybrid Pal 1
        elif sky_f[i] < 0.015 and stone_f[i] >= 0.35:
            fset[i] = 3 if grass_f[i] >= 0.04 else 2  # INTERIOR_MOSS vs INTERIOR_COOL
        else:
            fset[i] = 0  # OUTDOOR_VALLEY
    cnts = np.bincount(fset, minlength=4)
    print(f"Per-scene Palette Set assignment (0=Valley:{cnts[0]}, 1=SkylineHybrid:{cnts[1]}, 2=InteriorCool:{cnts[2]}, 3=InteriorMoss:{cnts[3]})")
    return fset


def select_semantic_tile_palettes(frames_lin: np.ndarray, layer_ids: np.ndarray, frame_pal_set: np.ndarray):
    """Dither all N frames using their assigned scene palette set + raytraced-layer-locked
    8x8 tile palette rules (ZERO brown roofs, ZERO green rock arches, 1px Sky+Cliff seams!).
    """
    N = frames_lin.shape[0]
    bayer_full = np.tile(BAYER_4X4, (224 // 4, 256 // 4))  # (224, 256)

    # Prebuild LUTs for each of the 4 sets
    set_luts = {}
    for s in range(4):
        luts_s = []
        for k in range(4):
            if s == 1 and k == 1:
                # Hybrid Sky+Cliff palette [0F, 07/08, 21, 31]:
                # Separate sub-LUTs for Sky {2,3} and Cliff/Rock {0,1} -> ZERO cross-dithering!
                lut_sky = build_palette_lut(PAL_SETS_BLEND_LIN[s, k], lut_n=28, pairs=[(2, 3, 0.014)])
                lut_rock = build_palette_lut(PAL_SETS_BLEND_LIN[s, k], lut_n=28, pairs=[(0, 1, 0.018)])
                luts_s.append((lut_rock, lut_sky))
            elif k == 3:
                luts_s.append(build_palette_lut(PAL_SETS_BLEND_LIN[s, k], lut_n=28, pairs=[(0, 1, 0.016), (1, 2, 0.018), (2, 3, 0.032)]))
            else:
                luts_s.append(build_palette_lut(PAL_SETS_BLEND_LIN[s, k], lut_n=28))
        set_luts[s] = luts_s

    ln = set_luts[0][0][0].shape[0]
    all_tile_idx = np.zeros((N, 28, 32, 8, 8), dtype=np.uint8)
    all_tile_pal = np.zeros((N, 28, 32), dtype=np.uint8)
    w_ok = np.array([1.0, 1.7, 1.6], dtype=np.float32)

    for sid in range(4):
        idx_list = np.where(frame_pal_set == sid)[0]
        if len(idx_list) == 0:
            continue
        p_blend_lin = PAL_SETS_BLEND_LIN[sid]  # (4, 4, 3)

        for st in range(0, len(idx_list), 40):
            batch_fids = idx_list[st:st + 40]
            B = len(batch_fids)
            flin = frames_lin[batch_fids].astype(np.float32)
            flay = layer_ids[batch_fids]  # (B, 224, 256)

            px_lab = linear_to_oklab(flin)
            tgt_lab_1 = px_lab * w_ok[None, None, None, :]
            tgt_lab_2 = linear_to_oklab(flin.reshape(B, 112, 2, 128, 2, 3).mean(axis=(2, 4))) * w_ok
            tgt_lab_4 = linear_to_oklab(flin.reshape(B, 56, 4, 64, 4, 3).mean(axis=(2, 4))) * w_ok

            lay_tiles = flay.reshape(B, 28, 8, 32, 8)
            f_sky = np.mean(lay_tiles == 0, axis=(2, 4))
            f_rock = np.mean(lay_tiles == 1, axis=(2, 4))
            f_grass = np.mean(lay_tiles == 2, axis=(2, 4))
            f_stone = np.mean(lay_tiles == 3, axis=(2, 4))
            f_water = np.mean(lay_tiles == 4, axis=(2, 4))

            q_idx = np.clip((flin * (ln - 1) + 0.5).astype(np.int32), 0, ln - 1)
            cand_cidx = np.zeros((4, B, 224, 256), dtype=np.uint8)
            tile_errs = np.zeros((4, B, 28, 32), dtype=np.float32)

            for k in range(4):
                if sid == 1 and k == 1:
                    lut_r, lut_s = set_luts[sid][k]
                    ri, rj, raq = lut_r
                    si, sj, saq = lut_s
                    cr = np.where(raq[q_idx[..., 0], q_idx[..., 1], q_idx[..., 2]] > bayer_full[None, :, :],
                                  rj[q_idx[..., 0], q_idx[..., 1], q_idx[..., 2]],
                                  ri[q_idx[..., 0], q_idx[..., 1], q_idx[..., 2]])
                    cs = np.where(saq[q_idx[..., 0], q_idx[..., 1], q_idx[..., 2]] > bayer_full[None, :, :],
                                  sj[q_idx[..., 0], q_idx[..., 1], q_idx[..., 2]],
                                  si[q_idx[..., 0], q_idx[..., 1], q_idx[..., 2]])
                    # Sub-tile silhouette mask: Sky=2..3, Non-Sky (Cliff/Stone)=0..1 (1px-exact horizon!)
                    cidx = np.where(flay == 0, cs, cr)
                else:
                    li, lj, laq = set_luts[sid][k]
                    pi = li[q_idx[..., 0], q_idx[..., 1], q_idx[..., 2]]
                    pj = lj[q_idx[..., 0], q_idx[..., 1], q_idx[..., 2]]
                    aq = laq[q_idx[..., 0], q_idx[..., 1], q_idx[..., 2]]
                    cidx = np.where(aq > bayer_full[None, :, :], pj, pi)
                    if k == 2:
                        sky_bright = (flay == 0) & (px_lab[..., 0] > 0.25)
                        cidx = np.where(sky_bright, np.maximum(cidx, np.uint8(1)), cidx)
                cand_cidx[k] = cidx

                rec = p_blend_lin[k][cidx]
                rec_lab_4 = linear_to_oklab(rec.reshape(B, 56, 4, 64, 4, 3).mean(axis=(2, 4))) * w_ok
                rec_lab_2 = linear_to_oklab(rec.reshape(B, 112, 2, 128, 2, 3).mean(axis=(2, 4))) * w_ok
                rec_lab_1 = linear_to_oklab(rec) * w_ok
                e4 = np.sum((rec_lab_4 - tgt_lab_4) ** 2, axis=3).reshape(B, 28, 2, 32, 2).mean(axis=(2, 4))
                e2 = np.sum((rec_lab_2 - tgt_lab_2) ** 2, axis=3).reshape(B, 28, 4, 32, 4).mean(axis=(2, 4))
                e1 = np.sum((rec_lab_1 - tgt_lab_1) ** 2, axis=3).reshape(B, 28, 8, 32, 8).mean(axis=(2, 4))
                tile_errs[k] = 0.72 * e4 + 0.18 * e2 + 0.10 * e1

            # --- Strict Raytraced-Layer Locks (Eliminates Brown Roofs, Green Rocks & Stray Cyan Blocks) ---
            # 1) Pure Water / Sky / Cool Interior Window Lock for Pal 2:
            if sid == 2:
                allow_p2 = (f_sky >= 0.10) | (f_water >= 0.15) | ((px_lab.reshape(B, 28, 8, 32, 8, 3).mean(axis=(2, 4))[..., 2] < -0.025) & (f_stone >= 0.25))
            else:
                allow_p2 = (f_sky >= 0.10) | (f_water >= 0.18)
            tile_errs[2] = np.where(allow_p2, tile_errs[2], tile_errs[2] + 0.85)
            # Boost sky & water tiles strongly into Pal 2 when pure sky/water
            pure_sw = ((f_sky + f_water) >= 0.85)
            tile_errs[2] = np.where(pure_sw, tile_errs[2] - 0.10, tile_errs[2])

            # 2) Hybrid Sky+Cliff Seam Lock on Set 1 (1px-exact diagonal silhouettes):
            if sid == 1:
                is_hyb = (f_sky >= 0.05) & ((f_rock + f_stone + f_grass) >= 0.05) & (f_water < 0.20)
                tile_errs[1] = np.where(is_hyb, tile_errs[1] - 0.45, tile_errs[1] + 0.90)
                tile_errs[0] = np.where(is_hyb, tile_errs[0] + 0.50, tile_errs[0])
                tile_errs[2] = np.where(is_hyb, tile_errs[2] + 0.50, tile_errs[2])
                tile_errs[3] = np.where(is_hyb, tile_errs[3] + 0.50, tile_errs[3])
            elif sid in (0, 3):
                # Grass Lock on Sets 0 & 3: strictly meadow grass, ZERO green bleed on cliffs/arches/stone!
                allow_grass = (f_grass >= 0.24) & (f_stone < 0.45) & (f_rock < 0.68) & (f_sky < 0.12)
                tile_errs[1] = np.where(allow_grass, tile_errs[1] - 0.012, tile_errs[1] + 1.25)
                tile_errs[3] = np.where(f_grass >= 0.35, tile_errs[3] + 0.06, tile_errs[3])
            elif sid == 2:
                # Cool Forerunner Interior Slate on Set 2
                tile_errs[1] = np.where(f_stone >= 0.35, tile_errs[1] - 0.004, tile_errs[1] + 0.50)

            # 3) Forerunner Stone Lock (NEVER Brown Pal 0 on roofs, walkways, parapets, walls, or bridges!):
            is_stone_dom = (f_stone >= 0.48) & (f_sky < 0.12) & (f_water < 0.18)
            tile_errs[0] = np.where(is_stone_dom, tile_errs[0] + 0.90, tile_errs[0])
            if sid != 2:
                tile_errs[3] = np.where(is_stone_dom, tile_errs[3] - 0.025, tile_errs[3])

            # 4) Canyon Sandstone Rock / Arch Lock (NEVER Grey Pal 3 on cliffs or boulders!):
            is_rock_dom = (f_rock >= 0.52) & (f_stone < 0.32) & (f_grass < 0.26) & (f_sky < 0.10) & (f_water < 0.18)
            tile_errs[0] = np.where(is_rock_dom, tile_errs[0] - 0.020, tile_errs[0])
            tile_errs[3] = np.where(is_rock_dom, tile_errs[3] + 0.45, tile_errs[3])

            # 5) Valley Sky+Cliff Silhouette Sub-Tile Masking (Set 0):
            # When a Set-0 tile sits directly on a Sky-vs-Cliff edge, use Pal 2 blue sky + $0F dark cliff rim!
            if sid == 0:
                v_seam = (f_sky >= 0.12) & (f_rock >= 0.10) & (f_stone < 0.25)
                tile_errs[2] = np.where(v_seam & (f_sky >= 0.32), tile_errs[2] - 0.04, tile_errs[2])
                # Mask non-sky rock pixels in Pal 2 seam tiles to index 0 ($0F black/shadow rim, zero blue blotches on rock)
                seam_px_mask = np.repeat(np.repeat(v_seam, 8, axis=1), 8, axis=2) & (flay != 0)
                cand_cidx[2] = np.where(seam_px_mask, np.uint8(0), cand_cidx[2])

            best_pal = np.argmin(tile_errs, axis=0).astype(np.uint8)

            # Single-pass neighbor coherence respecting hard stone/rock/hybrid locks
            pad = np.pad(best_pal, ((0, 0), (1, 1), (1, 1)), mode="edge")
            counts = np.zeros((4, B, 28, 32), dtype=np.int32)
            for dr in (-1, 0, 1):
                for dc in (-1, 0, 1):
                    if dr == 0 and dc == 0:
                        continue
                    nb = pad[:, 1 + dr : 29 + dr, 1 + dc : 33 + dc]
                    for pk in range(4):
                        counts[pk] += (nb == pk)
            maj_pal = np.argmax(counts, axis=0).astype(np.uint8)
            maj_cnt = np.max(counts, axis=0)
            min_err = np.take_along_axis(tile_errs, best_pal[None, ...], axis=0)[0]
            maj_err = np.take_along_axis(tile_errs, maj_pal[None, ...], axis=0)[0]
            can_smooth = (maj_cnt >= 6) & (maj_err <= 1.35 * np.maximum(min_err, 0.008)) & (f_sky < 0.15) & (~is_stone_dom) & (~is_rock_dom)
            if sid in (0, 3):
                can_smooth &= ~((maj_pal == 1) & (~allow_grass))
            best_pal = np.where(can_smooth, maj_pal, best_pal)

            all_tile_pal[batch_fids] = best_pal
            tp_px = np.repeat(np.repeat(best_pal, 8, axis=1), 8, axis=2)
            chosen = np.take_along_axis(cand_cidx, tp_px[None, :, :, :], axis=0)[0]
            all_tile_idx[batch_fids] = chosen.reshape(B, 28, 8, 32, 8).transpose(0, 1, 3, 2, 4)

    return all_tile_idx, all_tile_pal


def encode_nes_tile_pair(indices_8x8: np.ndarray) -> bytes:
    arr = indices_8x8.reshape(8, 8)
    plane0 = np.packbits((arr & 1).astype(np.uint8), axis=1).ravel()
    plane1 = np.packbits(((arr >> 1) & 1).astype(np.uint8), axis=1).ravel()
    return plane0.tobytes() + plane1.tobytes()


def cluster_exgrafix_56_banks(
    all_tile_idx: np.ndarray,   # (N, 28, 32, 8, 8) uint8
    all_tile_pal: np.ndarray,   # (N, 28, 32) uint8
    frame_pal_set: np.ndarray | None = None,  # (N,) uint8
    total_banks: int = 56,
    seed: int = 42,
):
    """Allocate `total_banks` 4KB CHR banks across the 4 palettes proportionally to tile usage,
    cluster using OKLab perceptual vectors (preserving sharp Hybrid Sky+Cliff edges with medoid snapping
    for Pal 1), and build 256-tile codebooks per bank. Returns (world_chr_256kb, frame_nt, frame_exram).
    """
    N = all_tile_idx.shape[0]
    flat_tiles = all_tile_idx.reshape(N * 896, 64)
    flat_pals = all_tile_pal.reshape(N * 896)
    if frame_pal_set is None:
        flat_sets = np.zeros(N * 896, dtype=np.uint8)
    else:
        flat_sets = np.repeat(frame_pal_set, 896).astype(np.uint8)

    pal_counts = np.bincount(flat_pals, minlength=4)
    banks_per_pal = np.full(4, max(4, total_banks // 8), dtype=np.int32)
    rem = total_banks - int(banks_per_pal.sum())
    shares = (pal_counts / np.maximum(pal_counts.sum(), 1)) * rem
    extra = np.floor(shares).astype(np.int32)
    banks_per_pal += extra
    leftover = total_banks - int(banks_per_pal.sum())
    if leftover > 0:
        frac_order = np.argsort(-(shares - extra))
        for idx in frac_order[:leftover]:
            banks_per_pal[idx] += 1

    print(f"ExGrafix {total_banks}-bank allocation per palette:")
    for pk in range(4):
        print(f"  Pal {pk}: {pal_counts[pk]:6d} tiles -> {banks_per_pal[pk]:2d} CHR banks ({banks_per_pal[pk]*256:4d} slots)")

    world_chr = bytearray()
    out_tile_id = np.zeros(N * 896, dtype=np.uint8)
    out_bank_id = np.zeros(N * 896, dtype=np.uint8)
    pal_sets_oklab = linear_to_oklab(PAL_SETS_BLEND_LIN)  # (4, 4, 4, 3)

    bank_cursor = 0
    bayer_8 = np.tile(BAYER_4X4, (2, 2)).ravel().astype(np.float32) / 16.0 - 0.5  # (64,)

    for pk in range(4):
        B_pk = int(banks_per_pal[pk])
        mask_pk = np.where(flat_pals == pk)[0]
        if len(mask_pk) == 0:
            world_chr.extend(b"\x00" * (B_pk * 4096))
            bank_cursor += B_pk
            continue
        t_pk = flat_tiles[mask_pk]
        s_pk = flat_sets[mask_pk]

        t_bytes = np.ascontiguousarray(t_pk).view(np.dtype((np.void, 64))).ravel()
        uniq_v, uniq_first, inv_idx, uniq_cnt = np.unique(
            t_bytes, return_index=True, return_inverse=True, return_counts=True
        )
        U = len(uniq_v)
        u_tiles = t_pk[uniq_first]
        u_sets = s_pk[uniq_first]
        u_flt = u_tiles.astype(np.float32)
        u_weights = np.sqrt(uniq_cnt.astype(np.float32))

        if U <= B_pk * 256:
            ord_u = np.argsort(-uniq_cnt)
            bank_id_u = np.zeros(U, dtype=np.uint8)
            tile_id_u = np.zeros(U, dtype=np.uint8)
            for rank, uid in enumerate(ord_u):
                bank_id_u[uid] = bank_cursor + (rank // 256)
                tile_id_u[uid] = rank % 256
            for b_local in range(B_pk):
                slice_ranks = ord_u[b_local * 256 : (b_local + 1) * 256]
                for idx_r in slice_ranks:
                    world_chr.extend(encode_nes_tile_pair(u_tiles[idx_r]))
                for _ in range(256 - len(slice_ranks)):
                    world_chr.extend(b"\x00" * 16)
            out_bank_id[mask_pk] = bank_id_u[inv_idx]
            out_tile_id[mask_pk] = tile_id_u[inv_idx]
            print(f"    Pal {pk}: LOSSLESS ({U} unique <= {B_pk*256} slots)")
        else:
            # Perceptual OKLab representation so hybrid & curved edge tiles preserve exact silhouettes!
            use_medoid_oklab = (pk == 1)
            if use_medoid_oklab:
                u_lab = pal_sets_oklab[u_sets[:, None], pk, u_tiles]  # (U, 64, 3)
                u_lab_flat = u_lab.reshape(U, 192).astype(np.float32)
                u_q4 = u_lab.reshape(U, 4, 2, 4, 2, 3).mean(axis=(2, 4)).reshape(U, 48).astype(np.float32)
                u_feat = np.concatenate([u_lab_flat * 0.45, u_q4 * 0.90], axis=1)
            else:
                u_q4 = u_flt.reshape(U, 4, 2, 4, 2).mean(axis=(2, 4)).reshape(U, 16)
                u_feat = np.concatenate([u_flt * 0.35, u_q4 * 0.85], axis=1)

            top_order = np.argsort(-uniq_cnt)
            is_top_primary = np.zeros(U, dtype=bool)
            is_top_primary[top_order[:min(224, U)]] = True

            qdim = u_q4.shape[1]
            m_centers = np.zeros((B_pk, qdim), dtype=np.float32)
            pool = u_q4[~is_top_primary] if U > 320 else u_q4
            m_centers[0] = pool[0]
            md2 = np.sum((pool - m_centers[0]) ** 2, axis=1)
            for bi in range(1, B_pk):
                pk_i = int(np.argmax(md2))
                m_centers[bi] = pool[pk_i]
                md2 = np.minimum(md2, np.sum((pool - m_centers[bi]) ** 2, axis=1))
            for _ in range(5):
                d_b = (
                    np.sum(u_q4 ** 2, axis=1, keepdims=True)
                    + np.sum(m_centers ** 2, axis=1)[None, :]
                    - 2.0 * (u_q4 @ m_centers.T)
                )
                ubucket = np.argmin(d_b, axis=1)
                ubucket[is_top_primary] = 0
                for bi in range(B_pk):
                    mb = ubucket == bi
                    if np.any(mb):
                        m_centers[bi] = u_q4[mb].mean(axis=0)

            def make_feat(arr64):
                a4 = arr64.reshape(-1, 4, 2, 4, 2).mean(axis=(2, 4)).reshape(-1, 16)
                return np.concatenate([arr64 * 0.35, a4 * 0.85], axis=1)

            bank_id_u = np.zeros(U, dtype=np.uint8)
            tile_id_u = np.zeros(U, dtype=np.uint8)

            for bi in range(B_pk):
                u_in = np.where(ubucket == bi)[0]
                if len(u_in) == 0:
                    world_chr.extend(b"\x00" * 4096)
                    continue
                if len(u_in) <= 256:
                    ord_b = u_in[np.argsort(-uniq_cnt[u_in])]
                    cb = np.zeros((256, 64), dtype=np.uint8)
                    cb[:len(ord_b)] = u_tiles[ord_b]
                    for ti, uid in enumerate(ord_b):
                        bank_id_u[uid] = bank_cursor + bi
                        tile_id_u[uid] = ti
                    for tid in range(256):
                        world_chr.extend(encode_nes_tile_pair(cb[tid]))
                    continue

                cnt_b = uniq_cnt[u_in]
                ord_b = u_in[np.argsort(-cnt_b)]
                flt_b = u_flt[u_in]
                feat_b = u_feat[u_in]
                w_b = u_weights[u_in]

                n_exact_keep = min(224, len(u_in)) if bi == 0 else 48
                if use_medoid_oklab:
                    # Medoid k-means in perceptual OKLab space (keeps crisp 1px Sky+Cliff boundaries intact!)
                    c_feat = np.zeros((256, feat_b.shape[1]), dtype=np.float32)
                    c_tiles = np.zeros((256, 64), dtype=np.uint8)
                    top_local = np.argsort(-cnt_b)
                    c_feat[:n_exact_keep] = feat_b[top_local[:n_exact_keep]]
                    c_tiles[:n_exact_keep] = u_tiles[u_in[top_local[:n_exact_keep]]]

                    sub_step = max(1, len(u_in) // 3000)
                    sub_feat = feat_b[::sub_step]
                    sub_t = u_tiles[u_in[::sub_step]]
                    min_d = np.min(np.sum((sub_feat[:, None, :] - c_feat[:n_exact_keep][None, :, :]) ** 2, axis=2), axis=1)
                    for ci in range(n_exact_keep, 256):
                        pick = int(np.argmax(min_d))
                        c_feat[ci] = sub_feat[pick]
                        c_tiles[ci] = sub_t[pick]
                        min_d = np.minimum(min_d, np.sum((sub_feat - c_feat[ci][None, :]) ** 2, axis=1))

                    feat_norm = np.sum(feat_b ** 2, axis=1, keepdims=True)
                    for _ in range(4):
                        dists = feat_norm + np.sum(c_feat ** 2, axis=1)[None, :] - 2.0 * (feat_b @ c_feat.T)
                        nn = np.argmin(dists, axis=1)
                        for ci in range(n_exact_keep, 256):
                            mc = nn == ci
                            if np.any(mc):
                                wb = w_b[mc][:, None]
                                mean_f = np.sum(feat_b[mc] * wb, axis=0) / np.sum(wb)
                                c_feat[ci] = mean_f
                            else:
                                worst = int(np.argmax(np.min(dists, axis=1) * w_b))
                                c_feat[ci] = feat_b[worst]
                                c_tiles[ci] = u_tiles[u_in[worst]]

                    # Snap each learned cluster center to exact nearest real tile (medoid)
                    dists = feat_norm + np.sum(c_feat ** 2, axis=1)[None, :] - 2.0 * (feat_b @ c_feat.T)
                    nn = np.argmin(dists, axis=1)
                    cb_snap = np.zeros((256, 64), dtype=np.uint8)
                    cb_snap[:n_exact_keep] = c_tiles[:n_exact_keep]
                    cb_f_snap = np.zeros_like(c_feat)
                    cb_f_snap[:n_exact_keep] = c_feat[:n_exact_keep]
                    for ci in range(n_exact_keep, 256):
                        mc = nn == ci
                        if np.any(mc):
                            best_m = np.where(mc)[0][int(np.argmin(dists[mc, ci]))]
                            cb_snap[ci] = u_tiles[u_in[best_m]]
                            cb_f_snap[ci] = feat_b[best_m]
                        else:
                            cb_snap[ci] = c_tiles[ci]
                            cb_f_snap[ci] = c_feat[ci]
                    dists2 = feat_norm + np.sum(cb_f_snap ** 2, axis=1)[None, :] - 2.0 * (feat_b @ cb_f_snap.T)
                    nn = np.argmin(dists2, axis=1).astype(np.uint8)
                else:
                    centroids = np.zeros((256, 64), dtype=np.float32)
                    centroids[:n_exact_keep] = u_flt[ord_b[:n_exact_keep]]

                    c_feat = make_feat(centroids[:n_exact_keep])
                    sub_step = max(1, len(u_in) // 3000)
                    sub_flt = flt_b[::sub_step]
                    sub_feat = feat_b[::sub_step]
                    min_d = np.min(
                        np.sum((sub_feat[:, None, :] - c_feat[None, :, :]) ** 2, axis=2),
                        axis=1,
                    )
                    for ci in range(n_exact_keep, 256):
                        pick = int(np.argmax(min_d))
                        centroids[ci] = sub_flt[pick]
                        nf = make_feat(centroids[ci:ci + 1])[0]
                        min_d = np.minimum(min_d, np.sum((sub_feat - nf[None, :]) ** 2, axis=1))

                    feat_norm = np.sum(feat_b ** 2, axis=1, keepdims=True)
                    for _ in range(5):
                        c_feat = make_feat(centroids)
                        dists = feat_norm + np.sum(c_feat ** 2, axis=1)[None, :] - 2.0 * (feat_b @ c_feat.T)
                        nn = np.argmin(dists, axis=1)
                        for ci in range(n_exact_keep, 256):
                            mc = nn == ci
                            if np.any(mc):
                                wb = w_b[mc][:, None]
                                centroids[ci] = np.sum(flt_b[mc] * wb, axis=0) / np.sum(wb)
                            else:
                                worst = int(np.argmax(np.min(dists, axis=1) * w_b))
                                centroids[ci] = flt_b[worst]

                    cb_snap = np.clip(np.round(centroids + bayer_8[None, :] * 0.25), 0, 3).astype(np.uint8)
                    cb_snap[:n_exact_keep] = u_tiles[ord_b[:n_exact_keep]]
                    cb_feat = make_feat(cb_snap.astype(np.float32))
                    dists = feat_norm + np.sum(cb_feat ** 2, axis=1, keepdims=True).T - 2.0 * (feat_b @ cb_feat.T)
                    nn = np.argmin(dists, axis=1).astype(np.uint8)

                tot_counts = np.bincount(nn, weights=cnt_b, minlength=256)
                sort_ord = np.argsort(-tot_counts)
                inv_ord = np.zeros(256, dtype=np.uint8)
                inv_ord[sort_ord] = np.arange(256, dtype=np.uint8)
                cb_final = cb_snap[sort_ord]
                nn_final = inv_ord[nn]

                bank_id_u[u_in] = bank_cursor + bi
                tile_id_u[u_in] = nn_final
                for tid in range(256):
                    world_chr.extend(encode_nes_tile_pair(cb_final[tid]))

            out_bank_id[mask_pk] = bank_id_u[inv_idx]
            out_tile_id[mask_pk] = tile_id_u[inv_idx]
            print(f"    Pal {pk}: {U} unique tiles clustered across {B_pk} banks ({bank_cursor}..{bank_cursor+B_pk-1})")

        bank_cursor += B_pk

    assert bank_cursor == total_banks
    assert len(world_chr) == total_banks * 4096
    # Reserve 8 x 4KB banks (56..63, 32 KB) for Step 3 weapon BG interior tiles
    world_chr.extend(b"\x00" * ((64 - total_banks) * 4096))
    assert len(world_chr) == 256 * 1024

    frame_nt = out_tile_id.reshape(N, 28, 32)
    frame_exram = (((all_tile_pal & 3) << 6) | (out_bank_id.reshape(N, 28, 32) & 0x3F)).astype(np.uint8)
    return bytes(world_chr), frame_nt, frame_exram


def compress_rle_lz(data: bytes) -> bytes:
    """Optimal DP encoder matching src/engine/decompress.s for arbitrary block length."""
    n = len(data)
    INF = 10**9
    dp = [INF] * (n + 1)
    choice = [None] * (n + 1)
    dp[n] = 0

    trigrams = {}
    for pos in range(n - 2):
        key = (data[pos], data[pos + 1], data[pos + 2])
        trigrams.setdefault(key, []).append(pos)

    for i in range(n - 1, -1, -1):
        max_lit = min(127, n - i)
        best_lit_c = INF
        best_lit_l = 1
        for L in range(1, max_lit + 1):
            c = 1 + L + dp[i + L]
            if c < best_lit_c:
                best_lit_c = c
                best_lit_l = L
        if best_lit_c < dp[i]:
            dp[i] = best_lit_c
            choice[i] = ("LIT", best_lit_l)

        b0 = data[i]
        r = 1
        max_r = min(66, n - i)
        while r < max_r and data[i + r] == b0:
            r += 1
        if r >= 3:
            for L in range(3, r + 1):
                c = 2 + dp[i + L]
                if c < dp[i]:
                    dp[i] = c
                    choice[i] = ("RLE", L, b0)

        if i >= 32:
            max_m = min(34, n - i)
            m = 0
            while m < max_m and data[i + m] == data[i - 32 + m]:
                m += 1
            if m >= 3:
                for L in range(3, m + 1):
                    c = 1 + dp[i + L]
                    if c < dp[i]:
                        dp[i] = c
                        choice[i] = ("LZ32", L)

        if i + 2 < n:
            max_m = min(34, n - i)
            min_src = max(0, i - 256)
            for src in trigrams.get((data[i], data[i + 1], data[i + 2]), ()):
                if src >= i:
                    break
                if src < min_src:
                    continue
                d = i - src
                m = 3
                while m < max_m and data[i + m] == data[src + m]:
                    m += 1
                for L in range(3, m + 1):
                    c = 2 + dp[i + L]
                    if c < dp[i]:
                        dp[i] = c
                        choice[i] = ("LZ", L, d - 1)

    out = bytearray()
    i = 0
    while i < n:
        ch = choice[i]
        kind = ch[0]
        if kind == "LIT":
            L = ch[1]
            out.append(L)
            out.extend(data[i:i + L])
            i += L
        elif kind == "RLE":
            L, val = ch[1], ch[2]
            out.append(0x80 | (L - 3))
            out.append(val)
            i += L
        elif kind == "LZ32":
            L = ch[1]
            out.append(0xE0 | (L - 3))
            i += L
        elif kind == "LZ":
            L, dm1 = ch[1], ch[2]
            out.append(0xC0 | (L - 3))
            out.append(dm1)
            i += L
    return bytes(out)


def decompress_rle_lz_verify(comp: bytes, target_len: int = 896) -> tuple[bytes, int]:
    out = bytearray()
    p = 0
    while len(out) < target_len:
        cmd = comp[p]
        p += 1
        if (cmd & 0x80) == 0:
            L = cmd
            out.extend(comp[p:p + L])
            p += L
        elif (cmd & 0x40) == 0:
            L = (cmd & 0x3F) + 3
            val = comp[p]
            p += 1
            out.extend([val] * L)
        else:
            L = (cmd & 0x1F) + 3
            if cmd & 0x20:
                dist = 32
            else:
                dist = comp[p] + 1
                p += 1
            for _ in range(L):
                out.append(out[-dist])
    assert len(out) == target_len
    return bytes(out), p


def q8(val: float) -> int:
    return max(-32768, min(32767, int(round(val * 256.0))))


def emit_asm_byte_table(lines, name, vals):
    lines.append(f"{name}:")
    for s in range(0, len(vals), 16):
        chunk = ", ".join(f"${v & 0xFF:02X}" for v in vals[s:s + 16])
        lines.append(f"    .byte {chunk}")


def emit_asm_u16_split(lines, name, vals):
    emit_asm_byte_table(lines, f"{name}_lo", [v & 0xFF for v in vals])
    emit_asm_byte_table(lines, f"{name}_hi", [(v >> 8) & 0xFF for v in vals])


def main():
    t0 = time.time()
    print("Loading bc_graph.json, bc_frames_linear.npy, bc_depth_strips.npy, bc_layer_ids.npy...")
    graph = json.loads((BUILD / "bc_graph.json").read_text(encoding="utf-8"))
    layer_ids = np.load(BUILD / "bc_layer_ids.npy")
    frames_lin = lift_exposure(np.load(BUILD / "bc_frames_linear.npy"), layer_ids=layer_ids)
    depth_strips = np.load(BUILD / "bc_depth_strips.npy")
    N = frames_lin.shape[0]
    assert N == len(graph["frames"]) and N <= 768

    frame_pal_set = assign_frame_pal_sets(layer_ids)

    dual_meta = {
        "pal_a": PAL_A.tolist(),
        "pal_b": PAL_B.tolist(),
        "pal_blend_srgb": PAL_BLEND_SRGB.tolist(),
        "pal_sets_a": PAL_SETS_A.tolist(),
        "pal_sets_b": PAL_SETS_B.tolist(),
        "pal_sets_blend_srgb": PAL_SETS_BLEND_SRGB.tolist(),
        "frame_pal_set": frame_pal_set.tolist(),
    }
    (DATA_DIR / "world_pal_dual.json").write_text(json.dumps(dual_meta, indent=2), encoding="utf-8")

    # 1. Quantize using per-scene dual palettes + raytraced-layer silhouette locks
    print("Building per-scene OKLab LUTs & dithering with raytraced layer locks...")
    all_tile_idx, all_tile_pal = select_semantic_tile_palettes(frames_lin, layer_ids, frame_pal_set)
    print(f"Semantic ExGrafix dithering done in {time.time() - t0:.1f}s")

    # Audit zero-green grass rule on Battle Creek Rock Arch views!
    arch_checks = [
        ("Yard E Rock Arch", int(graph["static_id"]["6,0"]), slice(2, 8), slice(11, 23)),
        ("Canyon E Rock Arch", int(graph["static_id"]["9,0"]), slice(1, 10), slice(14, 26)),
    ]
    for label, fid, rs, cs in arch_checks:
        if frame_pal_set[fid] in (0, 3):
            pbox = all_tile_pal[fid, rs, cs]
            n_green = int(np.sum(pbox == 1))
            print(f"  Audit {label} (Set {frame_pal_set[fid]}): {n_green} green tiles (Pal 1) out of {pbox.size}")
            assert n_green == 0, f"Found {n_green} green tiles on {label}!"

    # 2. Cluster into up to 56 x 4KB ExGrafix CHR banks (0..55), auto-stepping down if PRG_WORLD > 85 banks
    world_chr = frame_nt = frame_exram = comp_frames = world_prg = None
    max_bank_used = 999
    for try_banks in (56, 52, 48, 44):
        print(f"Clustering into {try_banks} x 4KB ExGrafix CHR banks (+ {56-try_banks} free + 8 weapon banks)...")
        w_chr, f_nt, f_ex = cluster_exgrafix_56_banks(all_tile_idx, all_tile_pal, frame_pal_set=frame_pal_set, total_banks=try_banks)
        c_frames = []
        sizes = []
        for i in range(N):
            nt_raw = f_nt[i].reshape(896).tobytes()
            ex_raw = f_ex[i].reshape(896).tobytes()
            c_nt = compress_rle_lz(nt_raw)
            c_ex = compress_rle_lz(ex_raw)
            c = c_nt + c_ex
            dec_nt, p1 = decompress_rle_lz_verify(c, 896)
            dec_ex, p2 = decompress_rle_lz_verify(c[p1:], 896)
            assert dec_nt == nt_raw and dec_ex == ex_raw and p1 + p2 == len(c), f"Round-trip mismatch frame {i}"
            c_frames.append(c)
            sizes.append(len(c))
        print(
            f"  Compressed ExGrafix sizes ({try_banks} banks): min={min(sizes)} B, "
            f"avg={sum(sizes)/len(sizes):.1f} B, max={max(sizes)} B, total={sum(sizes)/1024:.1f} KB"
        )
        w_prg = bytearray(100 * 8192)
        bank_used = [0] * 100
        order_desc = sorted(range(N), key=lambda idx: -len(c_frames[idx]))
        mb_used = 1
        fit_ok = True
        for i in order_desc:
            c = c_frames[i]
            clen = len(c)
            placed_bank = -1
            for b in range(1, 86):
                if bank_used[b] + clen <= 8192:
                    placed_bank = b
                    break
            if placed_bank == -1:
                fit_ok = False
                break
            cur_off = bank_used[placed_bank]
            base = placed_bank * 8192 + cur_off
            w_prg[base:base + clen] = c
            bank_used[placed_bank] += clen
            mb_used = max(mb_used, placed_bank)
            src_addr = 0x8000 + cur_off
            dir_off = i * 8
            w_prg[dir_off + 0] = placed_bank
            w_prg[dir_off + 1] = src_addr & 0xFF
            w_prg[dir_off + 2] = (src_addr >> 8) & 0xFF
            w_prg[dir_off + 7] = int(graph["frames"][i]["node"])
        if fit_ok:
            world_chr, frame_nt, frame_exram = w_chr, f_nt, f_ex
            comp_frames, world_prg, max_bank_used = c_frames, w_prg, mb_used
            used_prg_kb = (sum(bank_used[1:]) + 8192 + 1023) // 1024
            print(f"  PRG_WORLD frame stream packed into banks 0..{max_bank_used} ({used_prg_kb} KB / 688 KB frame area)")
            break
    assert world_prg is not None, "Could not fit compressed frames into PRG_WORLD banks 1..85!"

    world_depth = bytearray(3 * 8192)
    world_depth[:N * 32] = depth_strips.reshape(N * 32).tobytes()

    (DATA_DIR / "world_chr.bin").write_bytes(world_chr)
    (DATA_DIR / "world_prg.bin").write_bytes(bytes(world_prg))
    (DATA_DIR / "world_depth.bin").write_bytes(bytes(world_depth))
    (DATA_DIR / "world_pal.bin").write_bytes(PAL_A.tobytes())

    # 5. Export world_meta0.inc and world_meta1.inc
    n_nodes = len(graph["nodes"])
    assert n_nodes == 30
    node_x = [q8(n["pos"][0]) for n in graph["nodes"]]
    node_y = [q8(n["pos"][1]) for n in graph["nodes"]]
    node_z = [q8(n["pos"][2]) for n in graph["nodes"]]
    static_tbl = [0] * (n_nodes * 4)
    walk_target = [0xFF] * (n_nodes * 4)
    walk_is_lift = [0] * (n_nodes * 4)
    walk_f = [[0] * (n_nodes * 4) for _ in range(3)]
    turn_cw_f = [[0] * (n_nodes * 4) for _ in range(2)]
    turn_ccw_f = [[0] * (n_nodes * 4) for _ in range(2)]

    for nd in range(n_nodes):
        for d in range(4):
            idx = nd * 4 + d
            static_tbl[idx] = int(graph["static_id"][f"{nd},{d}"])
            wl = graph["walk_links"].get(f"{nd},{d}")
            if wl is not None:
                walk_target[idx] = int(wl["target"])
                walk_is_lift[idx] = int(wl.get("move_kind", 1 if wl.get("air_lift") else 0))
                for s in range(3):
                    walk_f[s][idx] = int(wl["frames"][s])
            cw_list = graph["turns"][f"{nd},{d},{(d + 1) & 3}"]
            ccw_list = graph["turns"][f"{nd},{d},{(d + 3) & 3}"]
            for s in range(2):
                turn_cw_f[s][idx] = int(cw_list[s])
                turn_ccw_f[s][idx] = int(ccw_list[s])

    node_pickup_wpn = [0xFF] * n_nodes
    for k_nd, wid in graph.get("weapon_pickups", {}).items():
        node_pickup_wpn[int(k_nd)] = int(wid)
    node_is_airlift = [0] * n_nodes
    for edge_row in graph.get("air_lift_edges", []):
        node_is_airlift[int(edge_row[0])] = 1
        node_is_airlift[int(edge_row[2])] = 1

    # In-world 3D pickup & objective flag objects for depth-sorted sprite rendering
    wpn_to_pktype = {2: 0, 3: 1, 4: 2, 5: 3, 6: 4}  # Plasma Rifle, Plasma Pistol, Needler, Sniper, Rocket
    pk_nodes, pk_types = [], []
    for k_nd, wid in sorted(graph.get("weapon_pickups", {}).items(), key=lambda kv: int(kv[0])):
        pk_nodes.append(int(k_nd))
        pk_types.append(wpn_to_pktype[int(wid)])
    for k_nd, flg_t in sorted(graph.get("objective_flags", {}).items(), key=lambda kv: int(kv[0])):
        pk_nodes.append(int(k_nd))
        pk_types.append(5 + int(flg_t))  # 5=Red Flag, 6=Blue Flag
    # Static world grenade pickups (slots 10..11): Node 9 Frag Grenade (8), Node 12 Sticky Plasma (9)
    pk_nodes.extend([9, 12])
    pk_types.extend([8, 9])

    los_matrix = [0] * (n_nodes * 32)
    for r in range(n_nodes):
        for c in range(n_nodes):
            los_matrix[r * 32 + c] = 1 if graph["los"][r][c] else 0

    cam_x = [q8(fr["pos"][0]) for fr in graph["frames"]]
    cam_y = [q8(fr["pos"][1]) for fr in graph["frames"]]
    cam_z = [q8(fr["pos"][2]) for fr in graph["frames"]]
    cam_yaw_bam = [int(round((fr["yaw"] % (2.0 * np.pi)) / (2.0 * np.pi) * 256.0)) & 0xFF for fr in graph["frames"]]
    cam_pdown = [min(150, max(0, int(round(175.0 * float(np.tan(max(0.0, -float(fr.get("pitch", 0.0))))))))) for fr in graph["frames"]]

    m0 = ["; Auto-generated by tools/bc_quantize.py (V4.4 Per-Scene Dual Palettes + Hybrid Boundaries)"]
    emit_asm_byte_table(m0, "world_bg_pal_sets_a", PAL_SETS_A.ravel().tolist())
    emit_asm_byte_table(m0, "world_bg_pal_sets_b", PAL_SETS_B.ravel().tolist())
    m0.append("world_bg_pal_a = world_bg_pal_sets_a")
    m0.append("world_bg_pal_b = world_bg_pal_sets_b")
    m0.append("world_bg_palette = world_bg_pal_sets_a")
    m0.append(".ifndef PICKUP_OBJ_COUNT")
    m0.append(f"PICKUP_OBJ_COUNT = {len(pk_nodes)}")
    m0.append(".endif")
    emit_asm_byte_table(m0, "pickup_obj_node", pk_nodes)
    emit_asm_byte_table(m0, "pickup_obj_type", pk_types)
    emit_asm_u16_split(m0, "node_pos_x", node_x)
    emit_asm_u16_split(m0, "node_pos_y", node_y)
    emit_asm_u16_split(m0, "node_pos_z", node_z)
    emit_asm_u16_split(m0, "static_frame", static_tbl)
    emit_asm_byte_table(m0, "walk_target_tbl", walk_target)
    emit_asm_byte_table(m0, "walk_is_lift", walk_is_lift)
    emit_asm_byte_table(m0, "node_pickup_wpn", node_pickup_wpn)
    emit_asm_byte_table(m0, "node_is_airlift", node_is_airlift)
    for s in range(3):
        emit_asm_u16_split(m0, f"walk_f{s}", walk_f[s])
    for s in range(2):
        emit_asm_u16_split(m0, f"turn_cw_f{s}", turn_cw_f[s])
    for s in range(2):
        emit_asm_u16_split(m0, f"turn_ccw_f{s}", turn_ccw_f[s])
    emit_asm_byte_table(m0, "los_matrix", los_matrix)
    emit_asm_byte_table(m0, "frame_cam_yaw", cam_yaw_bam)
    (DATA_DIR / "world_meta0.inc").write_text("\n".join(m0) + "\n", encoding="utf-8")

    m1 = ["; Auto-generated by tools/bc_quantize.py - Camera coordinates & palette sets per frame"]
    emit_asm_u16_split(m1, "frame_cam_x", cam_x)
    emit_asm_u16_split(m1, "frame_cam_y", cam_y)
    emit_asm_u16_split(m1, "frame_cam_z", cam_z)
    emit_asm_byte_table(m1, "frame_pal_set", frame_pal_set.tolist())
    emit_asm_byte_table(m1, "frame_cam_pdown", cam_pdown)
    (DATA_DIR / "world_meta1.inc").write_text("\n".join(m1) + "\n", encoding="utf-8")

    # 6. Render 8-view blended ExGrafix contact sheet + save mobile baseline JPEGs
    sample_fids = [
        int(graph["static_id"]["0,0"]),
        int(graph["static_id"]["1,0"]),
        int(graph["static_id"]["4,0"]),
        int(graph["static_id"]["6,0"]),
        int(graph["static_id"]["8,0"]),
        int(graph["static_id"]["10,0"]),
        int(graph["static_id"]["13,0"]),
        int(graph["static_id"]["22,2"]),
    ]
    sheet = Image.new("RGB", (256 * 4, 224 * 2))
    draw = ImageDraw.Draw(sheet)

    def decode_2bpp_tile(offset):
        p0 = np.frombuffer(world_chr, dtype=np.uint8, count=8, offset=offset)
        p1 = np.frombuffer(world_chr, dtype=np.uint8, count=8, offset=offset + 8)
        return np.unpackbits(p0[:, None], axis=1) | (np.unpackbits(p1[:, None], axis=1) << 1)

    psnr_list = []
    for idx_s, fid in enumerate(sample_fids):
        img_arr = np.zeros((224, 256, 3), dtype=np.uint8)
        nt = frame_nt[fid]
        ex = frame_exram[fid]
        sid = int(frame_pal_set[fid])
        for r in range(28):
            for c in range(32):
                tid = int(nt[r, c])
                exb = int(ex[r, c])
                pal_k = (exb >> 6) & 3
                bank_k = exb & 0x3F
                t_cidx = decode_2bpp_tile(bank_k * 4096 + tid * 16)
                img_arr[r * 8:(r + 1) * 8, c * 8:(c + 1) * 8] = PAL_SETS_BLEND_SRGB[sid, pal_k][t_cidx]

        rec_lin = srgb_to_linear(img_arr)
        mse = float(np.mean((rec_lin - frames_lin[fid].astype(np.float32)) ** 2))
        psnr_list.append(-10.0 * np.log10(max(mse, 1e-9)))

        x0 = (idx_s % 4) * 256
        y0 = (idx_s // 4) * 224
        sheet.paste(Image.fromarray(img_arr), (x0, y0))
        info = graph["frames"][fid]
        draw.text(
            (x0 + 6, y0 + 6),
            f"F{fid} N{info['node']} S{sid} {len(comp_frames[fid])}B",
            fill=(255, 255, 140),
        )

    print(f"  Reconstructed 8-view linear PSNR mean = {sum(psnr_list)/len(psnr_list):.2f} dB")
    out_png = PREVIEW_DIR / "dithered_nes_samples.png"
    sheet.save(out_png)
    for jpg_name in ("wip_02_exgrafix_battle_creek.jpg", "02_nes_dithered_battle_creek.jpg"):
        p_m = MOBILE_DIR / jpg_name
        sheet.save(p_m, "JPEG", quality=92, progressive=False, subsampling=0)
        if ART_MOBILE.resolve() != MOBILE_DIR.resolve():
            shutil.copy2(p_m, ART_MOBILE / jpg_name)

    print(f"Saved {out_png} + mobile JPEGs in {time.time() - t0:.1f}s")


if __name__ == "__main__":
    main()
