#!/usr/bin/env python3
"""Step 7.3 (V3): Record full Battle Creek Slayer (1P vs 3 Bots) NES Zapper demo in Mesen
with full 2A03 APU (Pulse 1/2, Triangle, Noise) + 1-bit ROM DMC audio synthesis,
append a 10s 60 FPS 2-Player Horizontal Split-Screen Multiplayer Battle showcase
(256x112 x 2 @ 7:6 PAR -> 896x672 exact 4:3 CRT), and export mobile-compatible
H.264/AAC MP4 + baseline 896x672 JPEGs (demo_01..08, 05, 06).
"""
import array
import json
import math
import os
import re
import shutil
import subprocess
import sys
import wave
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from aspect_config import focal_lengths, scale_to_crt_43
import bc_quantize as bcq
import bc_sprites as bcs

ROOT = Path(__file__).resolve().parents[1]
MESEN = ROOT / "tools-local" / "mesen"
ROM = ROOT / "build" / "battle_creek_nes.nes"
LABELS = ROOT / "build" / "battle_creek_labels.txt"
DATA_DIR = ROOT / "build" / "data"
BLENDER_DIR = ROOT / "build" / "blender_renders"
WORK = ROOT / "build" / "demo_work"
MOB_DIR = ROOT / "build" / "preview" / "mobile"
ART_MOB = MOB_DIR
OUT_MP4 = ROOT / "build" / "battle_creek_slayer_demo.mp4"

NTSC_CPU = 1789773.0
FPS = 60.0988
ENABLE_SPLITSCREEN = False
SAMPLE_RATE = 44100

NOISE_PERIOD = [4, 8, 16, 32, 64, 96, 128, 160, 202, 254, 380, 508, 762, 1016, 2034, 4068]
DMC_PERIODS  = [428, 380, 340, 320, 286, 254, 226, 214, 190, 160, 142, 128, 106, 84, 72, 54]
LEN_COUNTER_TABLE = [
    10, 254, 20, 2, 40, 4, 80, 6, 160, 8, 60, 10, 14, 12, 26, 14,
    12, 16, 24, 18, 48, 20, 96, 22, 192, 24, 72, 26, 16, 28, 32, 30,
]

# Dynamic authentic Open CE ROM DPCM SFX table loaded from build/data/audio_tables.json
SFX_TABLES = json.loads((DATA_DIR / "audio_tables.json").read_text(encoding="utf-8"))


def synthesize_nes_audio(writes, total_frames: int, rom_bytes: bytes) -> array.array:
    """Reconstruct cycle-accurate 2A03 Pulse 1 + Pulse 2 + Triangle + Noise + ROM 1-bit DMC WAV."""
    by_frame = {}
    for frame, addr, val in writes:
        by_frame.setdefault(frame, []).append((addr, val))

    reg = [0] * 24
    reg[0] = reg[4] = reg[12] = 0x30
    cur_dmc_bank = 115
    dmc_level = 64
    dmc_active = False
    dmc_byte_ptr = 0
    dmc_rem_bytes = 0
    dmc_bit_idx = 0
    dmc_cur_byte = 0
    dmc_phase = 0.0

    p1_phase = p2_phase = tri_phase = n_acc = 0.0
    p1_len = p2_len = tri_len = n_len = 0
    lfsr, n_out = 1, 0
    hp_prev_in = 0.0
    hp_prev_out = 0.0
    lp_level = 0.0

    out = array.array("h")
    done_samples = 0

    for frame in range(1, total_frames + 1):
        for addr, val in by_frame.get(frame, []):
            if addr == 0x5116:
                cur_dmc_bank = val & 0x7F
            elif 0x4000 <= addr <= 0x4015:
                r = addr - 0x4000
                reg[r] = val
                if addr == 0x4003:
                    p1_phase = 0.0
                    p1_len = LEN_COUNTER_TABLE[(val >> 3) & 31]
                elif addr == 0x4007:
                    p2_phase = 0.0
                    p2_len = LEN_COUNTER_TABLE[(val >> 3) & 31]
                elif addr == 0x400B:
                    tri_len = LEN_COUNTER_TABLE[(val >> 3) & 31]
                elif addr == 0x400F:
                    n_len = LEN_COUNTER_TABLE[(val >> 3) & 31]
                elif addr == 0x4011:
                    dmc_level = val & 0x7F
                elif addr == 0x4015:
                    if (val & 0x01) == 0:
                        p1_len = 0
                    if (val & 0x02) == 0:
                        p2_len = 0
                    if (val & 0x04) == 0:
                        tri_len = 0
                    if (val & 0x08) == 0:
                        n_len = 0
                    if (val & 0x10) == 0:
                        dmc_active = False
                        dmc_rem_bytes = 0
                    elif not dmc_active:
                        dmc_byte_ptr = 16 + cur_dmc_bank * 8192 + reg[0x12] * 64
                        dmc_rem_bytes = reg[0x13] * 16 + 1
                        dmc_bit_idx = 0
                        dmc_cur_byte = rom_bytes[dmc_byte_ptr] if dmc_byte_ptr < len(rom_bytes) else 0xAA
                        dmc_active = True

        # Hardware 120 Hz length-counter clocking (~2 ticks/frame when halt bit is 0)
        if p1_len > 0 and (reg[0] & 0x20) == 0:
            p1_len = max(0, p1_len - 2)
        if p2_len > 0 and (reg[4] & 0x20) == 0:
            p2_len = max(0, p2_len - 2)
        if tri_len > 0 and (reg[8] & 0x80) == 0:
            tri_len = max(0, tri_len - 2)
        if n_len > 0 and (reg[12] & 0x20) == 0:
            n_len = max(0, n_len - 2)

        want_samples = int(round(frame * SAMPLE_RATE / FPS))

        p1_per = reg[2] | ((reg[3] & 7) << 8)
        p1_cv = (reg[0] & 0x10) != 0
        p1_on = (p1_per >= 8) and ((reg[0] & 15) > 0) and (p1_len > 0 or (reg[0] & 0x20) != 0)
        p1_vol = ((reg[0] & 15) / 15.0) if (p1_on and p1_cv) else ((min(15, max(1, p1_len)) / 15.0) if p1_on else 0.0)
        p1_duty = (0.125, 0.25, 0.5, 0.75)[(reg[0] >> 6) & 3]
        p1_step = NTSC_CPU / (16.0 * (p1_per + 1)) / SAMPLE_RATE

        p2_per = reg[6] | ((reg[7] & 7) << 8)
        p2_cv = (reg[4] & 0x10) != 0
        p2_on = (p2_per >= 8) and ((reg[4] & 15) > 0) and (p2_len > 0 or (reg[4] & 0x20) != 0)
        p2_vol = ((reg[4] & 15) / 15.0) if (p2_on and p2_cv) else ((min(15, max(1, p2_len)) / 15.0) if p2_on else 0.0)
        p2_duty = (0.125, 0.25, 0.5, 0.75)[(reg[4] >> 6) & 3]
        p2_step = NTSC_CPU / (16.0 * (p2_per + 1)) / SAMPLE_RATE

        tri_per = reg[10] | ((reg[11] & 7) << 8)
        tri_on = ((reg[8] & 0x7F) > 0) and (tri_per >= 4) and (tri_len > 0 or (reg[8] & 0x80) != 0)
        tri_step = (NTSC_CPU / (32.0 * (tri_per + 1)) / SAMPLE_RATE) if tri_on else 0.0

        n_on = ((reg[12] & 15) > 0) and (n_len > 0 or (reg[12] & 0x20) != 0)
        n_vol = ((reg[12] & 15) / 15.0) if n_on else 0.0
        n_step = NTSC_CPU / NOISE_PERIOD[reg[14] & 15] / SAMPLE_RATE
        tap = 6 if (reg[14] & 0x80) else 1

        dmc_rate = NTSC_CPU / DMC_PERIODS[reg[0x10] & 15]
        dmc_step = dmc_rate / SAMPLE_RATE

        while done_samples < want_samples:
            p1_phase = (p1_phase + p1_step) % 1.0
            p2_phase = (p2_phase + p2_step) % 1.0
            if tri_step > 0.0:
                tri_phase = (tri_phase + tri_step) % 1.0

            n_acc += n_step
            tot, cnt = 0, 0
            while n_acc >= 1.0:
                n_acc -= 1.0
                lfsr = (lfsr >> 1) | (((lfsr ^ (lfsr >> tap)) & 1) << 14)
                n_out = 1 - (lfsr & 1)
                tot += n_out
                cnt += 1
            noise_s = (tot / cnt) if cnt else n_out

            if dmc_active:
                dmc_phase += dmc_step
                while dmc_phase >= 1.0 and dmc_active:
                    dmc_phase -= 1.0
                    bit = (dmc_cur_byte >> dmc_bit_idx) & 1
                    if bit:
                        if dmc_level <= 125:
                            dmc_level += 2
                    else:
                        if dmc_level >= 2:
                            dmc_level -= 2
                    dmc_bit_idx += 1
                    if dmc_bit_idx >= 8:
                        dmc_bit_idx = 0
                        dmc_rem_bytes -= 1
                        if dmc_rem_bytes <= 0:
                            dmc_active = False
                        else:
                            dmc_byte_ptr += 1
                            dmc_cur_byte = rom_bytes[dmc_byte_ptr] if dmc_byte_ptr < len(rom_bytes) else 0xAA

            s_p1 = 0.16 * p1_vol * (1.0 if p1_phase < p1_duty else -1.0)
            s_p2 = 0.16 * p2_vol * (1.0 if p2_phase < p2_duty else -1.0)
            s_tr = 0.22 * (abs(tri_phase * 4.0 - 2.0) - 1.0 if tri_step > 0.0 else 0.0)
            s_nz = 0.22 * n_vol * (noise_s * 2.0 - 1.0)
            s_dmc = 0.58 * ((dmc_level - 64.0) / 64.0)

            raw = s_p1 + s_p2 + s_tr + s_nz + s_dmc
            hp = 0.996 * (hp_prev_out + raw - hp_prev_in)
            hp_prev_in = raw
            hp_prev_out = hp
            lp_level += (hp - lp_level) * 0.62

            out.append(int(max(-1.0, min(1.0, lp_level)) * 28000))
            done_samples += 1

    return out


def quantize_split2p_viewports_oklab(frames_lin: np.ndarray, luts):
    """Quantize (N, 112, 256, 3) split-screen viewports into strict 60Hz NES PAL_A / PAL_B frames
    with bc_quantize OKLab semantic gating (zero green bleed on sandstone/rock arch).
    """
    flin = bcq.lift_exposure(frames_lin)
    N, H, W, _ = flin.shape
    R_T, C_T = H // 8, W // 8  # 14 x 32 tiles
    ln = luts[0][0].shape[0]
    bayer_full = np.tile(bcq.BAYER_4X4, (H // 4, W // 4))
    w_ok = np.array([1.0, 1.6, 1.6], dtype=np.float32)
    row_grid = np.arange(R_T, dtype=np.int32)[None, :, None]

    tgt_lab_1 = bcq.linear_to_oklab(flin) * w_ok
    tgt_lab_2 = bcq.linear_to_oklab(flin.reshape(N, H // 2, 2, W // 2, 2, 3).mean(axis=(2, 4))) * w_ok
    tgt_lab_4 = bcq.linear_to_oklab(flin.reshape(N, H // 4, 4, W // 4, 4, 3).mean(axis=(2, 4))) * w_ok
    tile_mean_lab = bcq.linear_to_oklab(flin.reshape(N, R_T, 8, C_T, 8, 3).mean(axis=(2, 4)))
    a_m, b_m = tile_mean_lab[..., 1], tile_mean_lab[..., 2]
    C_m = np.hypot(a_m, b_m)

    q_idx = np.clip((flin * (ln - 1) + 0.5).astype(np.int32), 0, ln - 1)
    cand_cidx = np.zeros((4, N, H, W), dtype=np.uint8)
    tile_errs = np.zeros((4, N, R_T, C_T), dtype=np.float32)
    for k in range(4):
        li, lj, laq = luts[k]
        cidx = np.where(laq[q_idx[..., 0], q_idx[..., 1], q_idx[..., 2]] > bayer_full[None, :, :],
                        lj[q_idx[..., 0], q_idx[..., 1], q_idx[..., 2]],
                        li[q_idx[..., 0], q_idx[..., 1], q_idx[..., 2]])
        cand_cidx[k] = cidx
        rec = bcq.PAL_BLEND_LIN[k][cidx]
        e4 = np.sum((bcq.linear_to_oklab(rec.reshape(N, H // 4, 4, W // 4, 4, 3).mean(axis=(2, 4))) * w_ok - tgt_lab_4) ** 2, axis=3).reshape(N, R_T, 2, C_T, 2).mean(axis=(2, 4))
        e2 = np.sum((bcq.linear_to_oklab(rec.reshape(N, H // 2, 2, W // 2, 2, 3).mean(axis=(2, 4))) * w_ok - tgt_lab_2) ** 2, axis=3).reshape(N, R_T, 4, C_T, 4).mean(axis=(2, 4))
        e1 = np.sum((bcq.linear_to_oklab(rec) * w_ok - tgt_lab_1) ** 2, axis=3).reshape(N, R_T, 8, C_T, 8).mean(axis=(2, 4))
        tile_errs[k] = 0.80 * e4 + 0.25 * e2 + 0.15 * e1

    # Hard Rock Arch / Sandstone / Concrete semantic gates (matched to 14-row Hor+ viewport)
    tile_errs[1] = np.where(a_m > -0.008, tile_errs[1] + 0.08, tile_errs[1])
    upper_non_grass = (row_grid < 6) & ~((a_m < -0.016) & (b_m > 0.035))
    tile_errs[1] = np.where(upper_non_grass, tile_errs[1] + 1.00, tile_errs[1])
    warm_rock = (a_m > -0.006) & (b_m > 0.038) & (C_m > 0.040)
    tile_errs[0] = np.where(warm_rock, tile_errs[0] - 0.004, tile_errs[0])
    tile_errs[3] = np.where(warm_rock, tile_errs[3] + 0.012, tile_errs[3])
    is_concrete = (C_m < 0.036) & (np.abs(a_m) < 0.006) & (b_m > -0.02)
    tile_errs[3] = np.where(is_concrete, tile_errs[3] - 0.005, tile_errs[3])
    tile_errs[1] = np.where(is_concrete, tile_errs[1] + 0.015, tile_errs[1])

    best_pal = np.argmin(tile_errs, axis=0)  # (N, R_T, C_T)
    tp_px = np.repeat(np.repeat(best_pal, 8, axis=1), 8, axis=2)  # (N, H, W)
    cidx_best = np.take_along_axis(cand_cidx, tp_px[None, :, :, :], axis=0)[0]

    pal_a_rgb = bcq.NES_SRGB[bcq.PAL_A]  # (4, 4, 3)
    pal_b_rgb = bcq.NES_SRGB[bcq.PAL_B]  # (4, 4, 3)
    out_a = pal_a_rgb[tp_px, cidx_best]
    out_b = pal_b_rgb[tp_px, cidx_best]
    return out_a, out_b


def recolor_spartan_to_team(rgba: np.ndarray, team: str) -> np.ndarray:
    """Shift olive armor (keeping gold visor & held 3P Assault Rifle intact!) to Red or Blue Team."""
    if team == "red":
        return bcs.recolor_spartan_to_red_team(rgba)
    out = rgba.copy()
    r, g, b, a = [out[:, :, i].astype(np.float32) for i in range(4)]
    m = a >= 80
    lum = 0.299 * r + 0.587 * g + 0.114 * b
    mx = np.maximum(np.maximum(r, g), b)
    mn = np.minimum(np.minimum(r, g), b)
    sat = np.where(mx > 1.0, (mx - mn) / np.maximum(mx, 1.0), 0.0)
    is_armor = m & (g > b * 1.12) & (g > r * 1.04) & (g > 35)
    is_visor = m & (r > b * 1.35) & (r > 110) & (g > 70)
    out[is_armor, 0] = np.clip(lum[is_armor] * 0.24, 0, 75).astype(np.uint8)
    out[is_armor, 1] = np.clip(lum[is_armor] * 0.62 + 10.0, 0, 155).astype(np.uint8)
    out[is_armor, 2] = np.clip(lum[is_armor] * 1.50 + 28.0, 0, 255).astype(np.uint8)
    out[is_visor, 0] = np.clip(lum[is_visor] * 1.35 + 45.0, 0, 255).astype(np.uint8)
    out[is_visor, 1] = np.clip(lum[is_visor] * 0.95 + 20.0, 0, 220).astype(np.uint8)
    out[is_visor, 2] = np.clip(lum[is_visor] * 0.28, 0, 60).astype(np.uint8)
    neutral = m & (~is_armor) & (~is_visor) & (sat < 0.22)
    out[neutral, 0] = np.clip(lum[neutral] * 0.85, 0, 180).astype(np.uint8)
    out[neutral, 1] = np.clip(lum[neutral] * 0.85, 0, 180).astype(np.uint8)
    out[neutral, 2] = np.clip(lum[neutral] * 0.88, 0, 185).astype(np.uint8)
    return out


def quantize_dual_pal3(rgb: np.ndarray, alpha_mask: np.ndarray, pal_a_ids, pal_b_ids, lut_info=None, y0: int = 0, x0: int = 0):
    """Quantize an RGBA layer strictly into alternating NES pal_a / pal_b RGBs using linear-light Bayer dither."""
    if lut_info is None:
        p_lin, _, _ = bcs.blend_pal_pair(pal_a_ids, pal_b_ids)
        lut = bcs.build_pal3_lut(p_lin)
    else:
        lut = lut_info
    li, lj, laq = lut
    ln = li.shape[0]
    h, w = alpha_mask.shape
    rgb_f = rgb.astype(np.float32)
    mean_c = rgb_f.mean(axis=2, keepdims=True)
    rgb_f = np.clip(mean_c + (rgb_f - mean_c) * 1.18, 0.0, 255.0)
    lin = bcq.srgb_to_linear(rgb_f.astype(np.uint8))
    lin = np.clip(lin * 1.18 + 0.004, 0.0, 1.0)
    q = np.clip((lin * (ln - 1) + 0.5).astype(np.int32), 0, ln - 1)
    by = (np.arange(h)[:, None] + y0) & 3
    bx = (np.arange(w)[None, :] + x0) & 3
    b4 = bcq.BAYER_4X4[by, bx]
    ci = np.where(laq[q[..., 0], q[..., 1], q[..., 2]] > b4,
                  lj[q[..., 0], q[..., 1], q[..., 2]],
                  li[q[..., 0], q[..., 1], q[..., 2]])
    pal_a_rgb = np.array([bcs.NES_RGB[c] for c in pal_a_ids[1:4]], dtype=np.uint8)
    pal_b_rgb = np.array([bcs.NES_RGB[c] for c in pal_b_ids[1:4]], dtype=np.uint8)
    return pal_a_rgb[ci], pal_b_rgb[ci]


def quantize_weapon_2p_strict(rgba: np.ndarray, wkey: str):
    """Quantize a 256x112 2P Blender weapon strictly to its dynamic NES WPN_PALS (SP1 + SP3, 60Hz A/B)."""
    h, w = rgba.shape[:2]
    mask = rgba[:, :, 3] >= 72
    rgb = rgba[:, :, :3]
    wp = bcs.WPN_PALS[wkey]
    p1_lin, _, _ = bcs.blend_pal_pair(wp["sp1_a"], wp["sp1_b"])
    p3_lin, _, _ = bcs.blend_pal_pair(wp["sp3_a"], wp["sp3_b"])
    lut1 = bcs.build_pal3_lut(p1_lin)
    lut3 = bcs.build_pal3_lut(p3_lin)

    rgb_a1, rgb_b1 = quantize_dual_pal3(rgb, mask, wp["sp1_a"], wp["sp1_b"], lut1)
    rgb_a3, rgb_b3 = quantize_dual_pal3(rgb, mask, wp["sp3_a"], wp["sp3_b"], lut3)

    # Pick SP3 where its NES accent (AR cyan LCD, Plasma orange/cyan, Sniper emerald scope) matches closer
    lin_src = bcq.srgb_to_linear(rgb)
    lin_m1 = 0.5 * (bcq.srgb_to_linear(rgb_a1) + bcq.srgb_to_linear(rgb_b1))
    lin_m3 = 0.5 * (bcq.srgb_to_linear(rgb_a3) + bcq.srgb_to_linear(rgb_b3))
    r_c, g_c, b_c = rgb[:, :, 0].astype(np.int32), rgb[:, :, 1].astype(np.int32), rgb[:, :, 2].astype(np.int32)
    is_accent = ((b_c > r_c + 24) & (g_c > 80)) | ((r_c > b_c + 40) & (g_c > 70)) | ((g_c > r_c + 28) & (g_c > b_c + 28))
    err1 = np.sum((lin_src - lin_m1) ** 2, axis=2)
    err3 = np.sum((lin_src - lin_m3) ** 2, axis=2)
    use_p3 = is_accent | (err3 * 1.15 < err1)

    out_a = np.where(use_p3[:, :, None], rgb_a3, rgb_a1)
    out_b = np.where(use_p3[:, :, None], rgb_b3, rgb_b1)
    return out_a, out_b, mask


def generate_split2p_segment(start_frame: int, n_split_frames: int, work_dir: Path, rom_bytes: bytes):
    """Render 450 frames (7.5s @ 60 FPS) of TRUE 3D Z-Buffered 2P Horizontal Split-Screen Battle (8:3 Hor+)."""
    sp_npz = np.load(ROOT / "build" / "bc_split2p_battle.npz")
    p1_lin = sp_npz["p1_lin"]
    p2_lin = sp_npz["p2_lin"]
    p1_zbuf = sp_npz["p1_zbuf"].astype(np.float32)
    p2_zbuf = sp_npz["p2_zbuf"].astype(np.float32)
    p1_pos = sp_npz["p1_pos"].astype(np.float32)
    p2_pos = sp_npz["p2_pos"].astype(np.float32)
    p1_yaw = sp_npz["p1_yaw"].astype(np.float32)
    p2_yaw = sp_npz["p2_yaw"].astype(np.float32)
    n_kf = p1_lin.shape[0]  # 150 synchronized 3D keyframes

    print("  Quantizing 150x2 3D split-screen world keyframes via OKLab semantic NES palettes...")
    luts = [bcq.build_palette_lut(bcq.PAL_BLEND_LIN[k], lut_n=28) for k in range(4)]
    p1_bg_a, p1_bg_b = quantize_split2p_viewports_oklab(p1_lin, luts)
    p2_bg_a, p2_bg_b = quantize_split2p_viewports_oklab(p2_lin, luts)

    fx_2p, fy_2p, _, _ = focal_lengths("2p_hsplit", 256, 112)

    # Quantize 2P split-screen weapons strictly into WPN_PALS NES 60Hz palettes
    wpn_2p_cache = {}
    for wkey, fname in (("assault_rifle", "assault_rifle_2p.png"), ("plasma_rifle", "plasma_rifle_2p.png"), ("sniper_rifle", "sniper_rifle_2p.png")):
        raw = np.array(Image.open(BLENDER_DIR / "split2p" / fname).convert("RGBA"))
        wa, wb, wm = quantize_weapon_2p_strict(raw, wkey)
        ys, xs = np.where(wm & (np.arange(112)[:, None] < 92))
        top_y = int(ys.min()) if len(ys) else 48
        band = np.where(wm & (np.arange(112)[:, None] <= top_y + 12))[1]
        mx = int(band.min()) + 4 if len(band) else 160
        wpn_2p_cache[wkey] = (wa, wb, wm, mx, top_y + 6)

    # Prebuild NES dual-palette LUTs for Red Team, Blue Team, and 32X Fresnel Cyan
    RED_A, RED_B = bcs.SP0_A, bcs.SP0_B
    BLUE_A, BLUE_B = [0x0F, 0x01, 0x11, 0x21], [0x0F, 0x2D, 0x12, 0x31]
    FRES_A, FRES_B = [0x0F, 0x11, 0x1C, 0x30], [0x0F, 0x1C, 0x2C, 0x30]
    lut_red = bcs.build_pal3_lut(bcs.blend_pal_pair(RED_A, RED_B)[0])
    lut_blue = bcs.build_pal3_lut(bcs.blend_pal_pair(BLUE_A, BLUE_B)[0])

    # Load all 4 action poses x 8 viewing angles (32 poses) per team
    sp_cache = {}
    for p_i in (0, 1, 2, 3):
        for a_i in range(8):
            raw = np.array(Image.open(BLENDER_DIR / "spartan" / f"spartan_p{p_i}_a{a_i}.png").convert("RGBA"))
            for team in ("red", "blue"):
                rec = recolor_spartan_to_team(raw, team)
                m = rec[:, :, 3] >= 80
                ys, xs = np.where(m)
                crop = rec[ys.min():ys.max() + 1, xs.min():xs.max() + 1]
                sp_cache[(team, p_i, a_i)] = crop

    def draw_nes_flash(canvas, mx, my, wkey, is_b: bool, big: bool = True):
        pal_ids = bcs.WPN_PALS[wkey]["fl_b" if is_b else "fl_a"]
        c1, c2, c3 = [bcs.NES_RGB[c] for c in pal_ids[1:4]]
        rad = 10 if big else 7
        for dy in range(-rad, rad + 1):
            for dx in range(-rad, rad + 1):
                py, px = my + dy, mx + dx
                if 0 <= py < canvas.shape[0] and 0 <= px < canvas.shape[1]:
                    r = (dx * dx + dy * dy) ** 0.5
                    ang = math.atan2(dy, dx)
                    eff = r / (rad * (0.55 + 0.45 * math.cos(5 * ang) ** 2) + 1e-3)
                    if eff < 0.45:
                        canvas[py, px] = c3
                    elif eff < 0.80:
                        canvas[py, px] = c2
                    elif eff < 1.0:
                        canvas[py, px] = c1

    def draw_nes_reticle(canvas, cx, cy, kind: str, is_b: bool):
        c_ring = bcs.NES_RGB[0x2C if is_b else 0x1C]
        c_core = bcs.NES_RGB[0x30]
        for dy in range(-7, 8):
            for dx in range(-7, 8):
                py, px = cy + dy, cx + dx
                if not (0 <= py < canvas.shape[0] and 0 <= px < canvas.shape[1]):
                    continue
                r = (dx * dx + dy * dy) ** 0.5
                if kind == "sniper":
                    if r <= 1.6 or (6.0 <= r <= 7.2) or (abs(dx) <= 0.6 and abs(dy) <= 5.6) or (abs(dy) <= 0.6 and abs(dx) <= 5.6):
                        canvas[py, px] = c_core
                    elif r <= 7.2:
                        canvas[py, px] = c_ring
                else:
                    if r <= 1.8 or (5.4 <= r <= 7.2 and (abs(dx) > 1.5 or abs(dy) > 1.5)):
                        canvas[py, px] = c_core
                    elif r <= 7.2:
                        canvas[py, px] = c_ring

    def render_spartan_3d_zbuf(canvas, cam_pos, cam_yaw, opp_pos, opp_yaw, zbuf, team, pose_i, fres_mode, wipe_y, is_b):
        cp = cam_pos.astype(np.float32)
        cy_v, sy_v = math.cos(float(cam_yaw)), math.sin(float(cam_yaw))
        fwd = np.array([cy_v, sy_v, 0.0], dtype=np.float32)
        right = np.array([sy_v, -cy_v, 0.0], dtype=np.float32)
        rel = opp_pos - cp
        x_cam = float(np.dot(rel, right))
        z_cam = float(np.dot(rel, fwd))
        if z_cam <= 0.65:
            return None
        sx = 128.0 + (x_cam / z_cam) * fx_2p
        # Feet stand at opp_pos[2] - 1.55m (matching bc_raytracer floor_eye_z eye height!)
        dy_feet = float(opp_pos[2] - 1.55 - cp[2])
        sy_feet = 56.0 - (dy_feet / z_cam) * fy_2p
        h_px = max(12, min(98, int(round(fy_2p * (1.85 / z_cam)))))

        # Relative viewing angle around Spartan -> 0..7
        to_cam = math.atan2(float(cp[1] - opp_pos[1]), float(cp[0] - opp_pos[0]))
        ang8 = int(round(((to_cam - float(opp_yaw)) % (2.0 * math.pi)) / (math.pi / 4.0))) % 8
        crop = sp_cache[(team, pose_i, ang8)]
        sh_src, sw_src = crop.shape[:2]
        # Exact 7:6 CRT pixel aspect compensation so 3D Spartan keeps natural proportions on 896x672 4:3 CRT
        w_px = max(6, int(round(h_px * (sw_src / float(sh_src)) * (6.0 / 7.0))))

        scaled = np.array(Image.fromarray(crop).resize((w_px, h_px), Image.Resampling.BILINEAR))
        mask = scaled[:, :, 3] >= 80
        ox = int(round(sx - w_px * 0.5))
        oy = int(round(sy_feet - h_px))
        y0, y1 = max(0, oy), min(canvas.shape[0], oy + h_px)
        x0, x1 = max(0, ox), min(canvas.shape[1], ox + w_px)
        if y0 >= y1 or x0 >= x1:
            return int(round(sx)), int(round(sy_feet - h_px * 0.55))

        sub_rgb = scaled[y0 - oy:y1 - oy, x0 - ox:x1 - ox, :3]
        sub_m = mask[y0 - oy:y1 - oy, x0 - ox:x1 - ox]
        z_ok = sub_m & (z_cam < (zbuf[y0:y1, x0:x1] + 0.18))
        if not np.any(z_ok):
            return None

        pal_a, pal_b, lut = (RED_A, RED_B, lut_red) if team == "red" else (BLUE_A, BLUE_B, lut_blue)
        qa, qb = quantize_dual_pal3(sub_rgb, sub_m, pal_a, pal_b, lut, y0=y0, x0=x0)
        q_vis = qb if is_b else qa

        if fres_mode != "normal":
            yy, xx = np.mgrid[y0 - oy:y1 - oy, x0 - ox:x1 - ox]
            rim = np.zeros_like(sub_m)
            rim[0, :] = sub_m[0, :]
            rim[-1, :] = sub_m[-1, :]
            rim[:, 0] = sub_m[:, 0]
            rim[:, -1] = sub_m[:, -1]
            rim[1:, :] |= sub_m[1:, :] & (~sub_m[:-1, :])
            rim[:-1, :] |= sub_m[:-1, :] & (~sub_m[1:, :])
            rim[:, 1:] |= sub_m[:, 1:] & (~sub_m[:, :-1])
            rim[:, :-1] |= sub_m[:, :-1] & (~sub_m[:, 1:])
            rel_y = (h_px - 1 - yy) / max(1.0, float(h_px - 1))
            noise = (((xx * 73) ^ (yy * 137) ^ ((xx + yy) * 41)) + 0x5A) & 255
            fc_hi = bcs.NES_RGB[0x30]
            fc_mid = bcs.NES_RGB[0x2C if is_b else 0x1C]
            if fres_mode == "fresnel":
                fm = sub_m & (rim | ((noise & 7) <= 1))
                q_vis[fm] = np.where(rim[fm][:, None], fc_hi, fc_mid)
            elif fres_mode == "recharge":
                band = np.abs(rel_y - wipe_y) <= 0.22
                fm = sub_m & band & (rim | ((noise & 3) <= 1))
                q_vis[fm] = np.where(rim[fm][:, None], fc_hi, fc_mid)

        canvas[y0:y1, x0:x1][z_ok] = q_vis[z_ok]
        return int(round(sx)), int(round(sy_feet - h_px * 0.55))

    sfx_writes = []

    def push_dmc(f_abs: int, sfx_key: str):
        e = SFX_TABLES[sfx_key]
        sfx_writes.append((f_abs, 0x4015, 0x0F))
        sfx_writes.append((f_abs, 0x5116, int(e["bank"])))
        sfx_writes.append((f_abs, 0x4010, int(e["rate"])))
        sfx_writes.append((f_abs, 0x4012, int(e["addr"])))
        sfx_writes.append((f_abs, 0x4013, int(e["len"])))
        sfx_writes.append((f_abs, 0x4015, 0x1F))

    push_dmc(start_frame + 12, "SFX_SLAYER")

    peak_frame_pair = None
    for fi in range(n_split_frames):
        abs_f = start_frame + fi + 1
        kf = min(n_kf - 1, fi // 3)
        is_b = (fi % 2) == 1

        # ---- P1 TOP VIEWPORT (Blue Spartan: MA5B AR -> Plasma Rifle hunting Red Spartan across 3D Battle Creek) ----
        v1 = (p1_bg_b[kf] if is_b else p1_bg_a[kf]).copy()
        red_fres = "fresnel" if (50 <= fi <= 165 or 280 <= fi <= 390) else ("recharge" if 175 <= fi <= 270 else "normal")
        rwipe = (fi - 175) / 95.0 if 175 <= fi <= 270 else 0.5
        p1_pose = 3 if (50 <= fi <= 165) else ((fi // 6) % 3)
        opp1 = render_spartan_3d_zbuf(v1, p1_pos[kf], p1_yaw[kf], p2_pos[kf], p2_yaw[kf], p1_zbuf[kf], "red", p1_pose, red_fres, rwipe, is_b)

        p1_aim_x, p1_aim_y = opp1 if opp1 else (128, 52)
        p1_aim_x = max(24, min(232, p1_aim_x))
        p1_aim_y = max(20, min(92, p1_aim_y))
        use_plasma = fi >= 275
        wkey1 = "plasma_rifle" if use_plasma else "assault_rifle"
        wa1, wb1, wm1, mx1, my1 = wpn_2p_cache[wkey1]
        w_rgb1 = wb1 if is_b else wa1
        p1_fire = (55 <= fi <= 155 and (fi % 7 < 3)) or (295 <= fi <= 395 and (fi % 8 < 3))
        dx1 = int(round((p1_aim_x - 128) * 0.10))
        dy1 = 2 if p1_fire else 0

        if fi == 180:
            push_dmc(abs_f, "SFX_SHIELD_RECHG")
        if p1_fire:
            draw_nes_flash(v1, mx1 + dx1, my1 + dy1, wkey1, is_b, big=(fi % 2 == 0))
            if (not use_plasma and fi % 7 == 0) or (use_plasma and fi % 8 == 0):
                push_dmc(abs_f, "SFX_PLASMA_FIRE" if use_plasma else "SFX_AR_FIRE")
            if fi in (70, 120, 310, 360):
                push_dmc(abs_f + 2, "SFX_SHIELD_HIT")
        # Composite quantized weapon over flash & world
        wy0, wy1 = max(0, dy1), min(112, 112 + dy1)
        wx0, wx1 = max(0, dx1), min(256, 256 + dx1)
        sub_m1 = wm1[wy0 - dy1:wy1 - dy1, wx0 - dx1:wx1 - dx1]
        v1[wy0:wy1, wx0:wx1][sub_m1] = w_rgb1[wy0 - dy1:wy1 - dy1, wx0 - dx1:wx1 - dx1][sub_m1]
        draw_nes_reticle(v1, p1_aim_x, p1_aim_y, "ar", is_b)

        # ---- P2 BOTTOM VIEWPORT (Red Spartan w/ S2 AM Sniper Rifle scoping Blue Spartan in real-time Z-buffer) ----
        v2 = (p2_bg_b[kf] if is_b else p2_bg_a[kf]).copy()
        blue_fres = "fresnel" if (90 <= fi <= 135 or 330 <= fi <= 385) else ("recharge" if 150 <= fi <= 245 else "normal")
        bwipe = (fi - 150) / 95.0 if 150 <= fi <= 245 else 0.5
        opp2 = render_spartan_3d_zbuf(v2, p2_pos[kf], p2_yaw[kf], p1_pos[kf], p1_yaw[kf], p2_zbuf[kf], "blue", (fi // 7) % 3, blue_fres, bwipe, is_b)

        p2_aim_x, p2_aim_y = opp2 if opp2 else (128, 52)
        p2_aim_x = max(24, min(232, p2_aim_x))
        p2_aim_y = max(20, min(92, p2_aim_y))
        wa2, wb2, wm2, mx2, my2 = wpn_2p_cache["sniper_rifle"]
        w_rgb2 = wb2 if is_b else wa2
        p2_fire = (90 <= fi <= 98) or (330 <= fi <= 338)
        dx2 = int(round((p2_aim_x - 128) * 0.10))
        dy2 = 3 if p2_fire else 0

        if fi in (90, 330):
            push_dmc(abs_f, "SFX_SNIPER_FIRE")
            push_dmc(abs_f + 3, "SFX_SHIELD_POP")
        if p2_fire:
            draw_nes_flash(v2, mx2 + dx2, my2 + dy2, "sniper_rifle", is_b, big=True)
        wy0, wy1 = max(0, dy2), min(112, 112 + dy2)
        wx0, wx1 = max(0, dx2), min(256, 256 + dx2)
        sub_m2 = wm2[wy0 - dy2:wy1 - dy2, wx0 - dx2:wx1 - dx2]
        v2[wy0:wy1, wx0:wx1][sub_m2] = w_rgb2[wy0 - dy2:wy1 - dy2, wx0 - dx2:wx1 - dx2][sub_m2]
        draw_nes_reticle(v2, p2_aim_x, p2_aim_y, "sniper", is_b)

        # Combine into 256x224 stacked split-screen frame with NES-palette divider & clean HUD badges
        full = np.zeros((224, 256, 3), dtype=np.uint8)
        full[0:111, :] = v1[0:111, :]
        full[111:113, :] = bcs.NES_RGB[0x30]
        full[113:224, :] = v2[1:112, :]

        im = Image.fromarray(full)
        d = ImageDraw.Draw(im)
        c_cyan = bcs.NES_RGB[0x2C if is_b else 0x1C]
        c_white = bcs.NES_RGB[0x30]
        c_red = bcs.NES_RGB[0x27 if is_b else 0x16]
        d.text((8, 6), "P1 BLUE (8:3 HOR+)", fill=c_cyan)
        d.text((8, 118), "P2 RED  (8:3 HOR+)", fill=c_red)
        for sb in range(5):
            d.rectangle([206 + sb * 8, 6, 212 + sb * 8, 12], fill=c_cyan, outline=c_white)
            rcol = c_red if fi >= 330 else c_cyan
            d.rectangle([206 + sb * 8, 118, 212 + sb * 8, 124], fill=rcol, outline=c_white)

        out_p = work_dir / f"f{abs_f:05d}.png"
        im.save(out_p)
        if fi == 110:
            peak_frame_pair = (abs_f - 1, abs_f)

    return sfx_writes, peak_frame_pair


def save_crt_blended_jpeg(frame_idx: int, n_total: int, work_dir: Path, dst_mob: Path, dst_art: Path, fname: str):
    """Crop active 256x224 frame, average 2 consecutive 60Hz frames for dual-palette CRT persistence, & scale to 896x672 4:3."""
    k0 = max(1, min(n_total - 1, int(frame_idx)))
    p0 = work_dir / f"f{k0:05d}.png"
    p1 = work_dir / f"f{k0 + 1:05d}.png"
    a0 = np.array(Image.open(p0).convert("RGB"), dtype=np.float32)[:224, :256]
    if p1.exists():
        a1 = np.array(Image.open(p1).convert("RGB"), dtype=np.float32)[:224, :256]
        blend = np.round(0.5 * (a0 + a1)).astype(np.uint8)
    else:
        blend = a0.astype(np.uint8)
    im43 = scale_to_crt_43(Image.fromarray(blend), Image.Resampling.NEAREST)
    assert im43.size == (896, 672), f"Expected 896x672 output, got {im43.size}"
    im43.save(dst_mob / fname, format="JPEG", quality=92, progressive=False, optimize=True)
    im43.save(dst_art / fname, format="JPEG", quality=92, progressive=False, optimize=True)


def main():
    assert ROM.exists() and LABELS.exists(), "Build ROM first via tools/build.py"
    shutil.rmtree(WORK, ignore_errors=True)
    WORK.mkdir(parents=True, exist_ok=True)
    MOB_DIR.mkdir(parents=True, exist_ok=True)
    ART_MOB.mkdir(parents=True, exist_ok=True)

    labels = LABELS.read_text(encoding="utf-8")
    want = [
        "game_state", "cur_node", "cur_dir", "bot_node", "bot_vis",
        "bot_sx", "bot_sy", "bot_lod", "bot_ai_state", "score_p", "score_e",
        "aim_x", "aim_y", "zap_valid", "hit_flash_bot", "wpn_id",
        "bot_shield", "bot_sh_delay", "wpn_jump_timer", "wpn_melee_timer",
        "wpn_gren_timer", "gren_active", "proj_active", "bot_needles",
        "player_hp", "flash_timer", "blast_timer", "tracer_timer", "target_locked", "bot_vis_spr_cnt",
        "wpn_mag", "wpn_reload_timer", "pp_charge", "pp_overheat", "bots_node", "bots_ai_state",
    ]
    syms = {}
    for name in want:
        m = re.search(r"al ([0-9A-F]+) \." + name + r"\b", labels)
        assert m, f"Missing symbol: {name}"
        syms[name] = int(m.group(1), 16)

    (MESEN / "settings.json").write_text(
        json.dumps(
            {
                "Debug": {"ScriptWindow": {"AllowIoOsAccess": True}},
                "Nes": {
                    "Port1": {"Type": "NesController"},
                    "Port2": {"Type": "NesZapper"},
                    "RamPowerOnState": "Random",
                },
            }
        ),
        encoding="utf-8",
    )

    env = dict(
        os.environ,
        D_OUT=WORK.as_posix(),
        D_SYMS=";".join(f"{k}={v}" for k, v in syms.items()),
    )
    print("Recording Battle Creek Slayer (1P vs 3 Bots) gameplay in Mesen...")
    res = subprocess.run(
        [
            str(MESEN / "Mesen.exe"),
            "--testRunner",
            (ROOT / "tools" / "record_demo.lua").as_posix(),
            ROM.as_posix(),
            "--timeout=360",
        ],
        env=env,
        capture_output=True,
        text=True,
        timeout=420,
    )
    print("Mesen exit:", res.returncode)
    if res.stdout:
        print(res.stdout.strip())
    if res.stderr:
        print(res.stderr.strip())
    assert res.returncode == 0, "Demo recording failed in Mesen"

    frame_files = sorted(WORK.glob("f*.png"))
    n_mesen = len(frame_files)
    writes = [tuple(map(int, line.split())) for line in (WORK / "apu.txt").read_text().splitlines() if line.strip()]
    print(f"Captured {n_mesen} live Mesen frames ({n_mesen/FPS:.1f}s @ {FPS:.2f} FPS), {len(writes)} APU/DMC writes")
    assert n_mesen >= 1800, f"Too few frames recorded: {n_mesen}"

    rom_bytes = ROM.read_bytes()
    if ENABLE_SPLITSCREEN or ("--enable-splitscreen" in sys.argv):
        # Optional ~7.5s (450 frames) 2-Player True 3D Z-Buffered Horizontal Split-Screen Battle chapter
        n_split = 450
        print(f"Compositing {n_split}-frame 3D Z-buffered 2P Split-Screen Battle chapter (896x672 4:3 CRT)...")
        split_writes, peak_2p = generate_split2p_segment(n_mesen, n_split, WORK, rom_bytes)
        writes.extend(split_writes)
        total_frames = n_mesen + n_split
    else:
        peak_2p = None
        total_frames = n_mesen

    samples = synthesize_nes_audio(writes, total_frames, rom_bytes)
    wav_arr = np.frombuffer(samples, dtype=np.int16).astype(np.float32) / 32768.0
    wav_rms = float(np.sqrt(np.mean(wav_arr ** 2)))
    print(f"Synthesized 44.1 kHz WAV ({total_frames/FPS:.1f}s): {len(samples)} samples, RMS={wav_rms:.4f}")
    assert wav_rms > 0.02, f"Synthesized audio appears silent! RMS={wav_rms:.4f}"

    wav_path = WORK / "sound.wav"
    with wave.open(str(wav_path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SAMPLE_RATE)
        w.writeframes(samples.tobytes())

    # Encode strictly mobile-compatible 896x672 (exact 4:3 CRT!) H.264 Main@4.0 yuv420p + stereo AAC + faststart MP4!
    print(f"Encoding mobile-compatible 896x672 4:3 CRT MP4 -> {OUT_MP4}...")
    subprocess.check_call([
        "ffmpeg", "-y", "-loglevel", "error",
        "-framerate", f"{FPS}",
        "-start_number", "1",
        "-i", str(WORK / "f%05d.png"),
        "-i", str(wav_path),
        "-vf", "crop=256:224:0:0,scale=896:672:flags=neighbor",
        "-c:v", "libx264", "-profile:v", "main", "-level", "4.0",
        "-crf", "20", "-pix_fmt", "yuv420p", "-movflags", "+faststart",
        "-c:a", "aac", "-b:a", "192k", "-ar", "44100", "-ac", "2",
        "-shortest", str(OUT_MP4),
    ])
    mp4_mb = OUT_MP4.stat().st_size / (1024 * 1024)
    print(f"Created {OUT_MP4} ({mp4_mb:.2f} MB)")

    markers = json.loads((WORK / "markers.json").read_text(encoding="utf-8"))
    pick_keys = [
        markers["title"],
        markers["ar_aim"],
        markers["action_grenade"],
        markers["shield_fresnel"],
        markers["needler_combat"],
        markers["airlift_sniper"],
        markers["rocket_arch"],
        peak_2p[0] if peak_2p else markers.get("base_roof", max(1, n_mesen - 60)),
    ]
    for k, fi in enumerate(pick_keys, start=1):
        save_crt_blended_jpeg(fi, total_frames, WORK, MOB_DIR, ART_MOB, f"demo_{k:02d}.jpg")

    # Update 05/06 Mesen live stills at exact 896x672 4:3 CRT + copy MP4 + all JPEGs to artifact mobile/
    for src_name, dst_name in (
        ("mesen_menu_title.png", "05_mesen_title_live.jpg"),
        ("mesen_gameplay_check.png", "06_mesen_gameplay_duel.jpg"),
    ):
        sp = ROOT / "build" / "preview" / src_name
        if sp.exists():
            im = scale_to_crt_43(Image.open(sp).convert("RGB").crop((0, 0, 256, 224)), Image.Resampling.NEAREST)
            assert im.size == (896, 672), f"Expected 896x672, got {im.size}"
            im.save(MOB_DIR / dst_name, format="JPEG", quality=92, progressive=False, optimize=True)
            im.save(ART_MOB / dst_name, format="JPEG", quality=92, progressive=False, optimize=True)

    shutil.copy2(OUT_MP4, ART_MOB / "battle_creek_slayer_demo.mp4")

    if ART_MOB.resolve() != MOB_DIR.resolve():
        for p in list(MOB_DIR.glob("0*.jpg")) + list(MOB_DIR.glob("wip_*.jpg")):
            shutil.copy2(p, ART_MOB / p.name)

    print(f"Exported 896x672 mobile JPEGs and MP4 to {MOB_DIR} and {ART_MOB}")


if __name__ == "__main__":
    main()
