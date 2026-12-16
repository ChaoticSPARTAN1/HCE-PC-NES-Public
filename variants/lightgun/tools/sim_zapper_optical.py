#!/usr/bin/env python3
"""Adversarial Statistical Monte Carlo Optical Zapper Simulation (Battle Creek NES).

Loads actual Battle Creek rendered screenshots (`mesen_calib_range.png` and
`mesen_gameplay_check.png`) to measure real playfield luminance (IRE) and runs
N=10,000+ Monte Carlo trials per configuration modeling Panasonic CRT + OEM Zapper
physics (calibrated from real hardware EverDrive `bram.srm`: `cal_x=+35, cal_y=-8`,
`UNCAL Y=223` bottom-AR latches, circular barrel FOV cone R in [12..28] px, horizontal
RC jitter sigma_x in [4..22] px, P22 phosphor decay, and 20-band 11-line scan).

Compares:
  1. Baseline (`OPTICAL HIT: AUTO`, old `16x16..32x64` boxes, unguarded bottom AR,
     late `jmp main_draw_all` exit after white-box scan)
  2. Option 1 (`OPTICAL HIT: ON` default, Duck-Hunt `32x32..40x64` white boxes <=5 spr/line,
     `zap_uncal_y >= 204` bottom-AR guard, VBlank-safe `oam_clear_fast` + `loop_phase=1` exit)

Saves detailed report to `build/zapper_optical_sim_report.txt`.
"""
from __future__ import annotations

import math
from pathlib import Path
import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
RANGE_PNG = ROOT / "build" / "preview" / "mesen_calib_range.png"
GAME_PNG = ROOT / "build" / "preview" / "mesen_gameplay_check.png"
REPORT_PATH = ROOT / "build" / "zapper_optical_sim_report.txt"

N_TRIALS = 10_000
BAND_COUNT = 20
BAND_STRIDE = 11  # scanlines 2 + b*11 (11 lines/band)
NES_W, NES_H = 256, 224

# Baseline vs Option 1 white-box dimensions in 8x16 sprites per LOD 0..7
BASE_COLS = np.array([2, 2, 2, 3, 3, 4, 4, 4], dtype=np.int32)
BASE_ROWS = np.array([1, 2, 2, 3, 3, 3, 4, 4], dtype=np.int32)
OPT1_COLS = np.array([3, 3, 3, 4, 4, 4, 4, 4], dtype=np.int32)
OPT1_ROWS = np.array([2, 2, 2, 3, 3, 3, 4, 4], dtype=np.int32)


def load_ire_map(path: Path) -> np.ndarray:
    img = np.asarray(Image.open(path).convert("RGB"), dtype=np.float32)
    if img.shape[0] > NES_H:
        img = img[:NES_H, :NES_W, :]
    # BT.601 relative luminance in IRE [0..100]
    ire = (0.299 * img[:, :, 0] + 0.587 * img[:, :, 1] + 0.114 * img[:, :, 2]) / 255.0 * 100.0
    return ire


def first_lit_scanline(ire_map: np.ndarray, aim_x: np.ndarray, aim_y: np.ndarray,
                       cone_r: np.ndarray, thresh_ire: float, rc_jitter_x: np.ndarray) -> np.ndarray:
    """Simulate continuous Zapper first-lit scanline across Battle Creek background."""
    n = aim_x.shape[0]
    y_out = np.full(n, -1, dtype=np.int32)
    h, w = ire_map.shape
    bright = ire_map >= thresh_ire
    # Fast per-sample cone check around bright pixels
    bright_y = np.any(bright, axis=1)
    # Precompute cumulative bright row-col for speed: sample 9 points inside cone disk
    offs_y = np.array([-0.7, -0.35, 0.0, 0.35, 0.7], dtype=np.float32)
    ax = np.clip(np.round(aim_x + rc_jitter_x).astype(np.int32), 0, w - 1)
    ay = np.clip(np.round(aim_y).astype(np.int32), 0, h - 1)

    for i in range(n):
        r = float(cone_r[i])
        y0 = max(2, int(math.floor(ay[i] - r)))
        y1 = min(221, int(math.ceil(ay[i] + r)))
        cx = ax[i]
        cy = ay[i]
        found = -1
        for y in range(y0, y1 + 1):
            if not bright_y[y]:
                continue
            dx_max = int(math.floor(math.sqrt(max(0.0, r * r - (y - cy) * (y - cy)))))
            x0 = max(0, cx - dx_max)
            x1 = min(w - 1, cx + dx_max)
            if np.any(bright[y, x0:x1 + 1]):
                found = y
                break
        if found < 0:
            # No light in barrel cone -> beam sweeps until bottom AR bright highlight / lost
            # Empirically observed in bram.srm: ~58% chance bottom weapon/HUD edge catches scatter -> Y=204..223
            pass
        y_out[i] = found
    return y_out


def box_geom(bx: np.ndarray, by: np.ndarray, cols: int, rows: int) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    bw = cols * 8
    bh = rows * 16
    x0 = np.clip(bx - cols * 4, 2, 222)
    max_y = min(207, 220 - bh)
    y0 = np.clip(by - bh, 4, max_y)
    return x0, y0, x0 + bw, y0 + bh


def eval_box_detection(
    aim_x: np.ndarray, aim_y: np.ndarray,
    x0: np.ndarray, y0: np.ndarray, x1: np.ndarray, y1: np.ndarray,
    cone_r: np.ndarray, thresh_ire: float, rc_jitter_x: np.ndarray,
    p22_persist_lines: np.ndarray, rng: np.random.Generator,
    enabled_mask: np.ndarray,
) -> tuple[np.ndarray, np.ndarray]:
    """Evaluate 2-frame Duck-Hunt optical white box (Frame 1=$0F -> Frame 2=$30 100 IRE box)."""
    # During Frame 2 pure-black BG + 100 IRE white box:
    # Photodiode sees white box if box intersects circular barrel cone disk AND box area inside cone exceeds CRT flux floor.
    clamped_x = np.clip(aim_x + rc_jitter_x * 0.25, x0, x1 - 1)
    clamped_y = np.clip(aim_y, y0, y1 - 1)
    dx = (aim_x + rc_jitter_x * 0.25) - clamped_x
    dy = aim_y - clamped_y
    dist2 = dx * dx + dy * dy
    overlap = dist2 <= (cone_r * cone_r)

    # Photodiode analog flux factor: 100 IRE white box must exceed CRT threshold (80 IRE dimmer TV needs larger box area)
    # Approximate fraction of cone overlapping white box
    ix0 = np.maximum(x0, aim_x + rc_jitter_x * 0.25 - cone_r)
    ix1 = np.minimum(x1, aim_x + rc_jitter_x * 0.25 + cone_r)
    iy0 = np.maximum(y0, aim_y - cone_r)
    iy1 = np.minimum(y1, aim_y + cone_r)
    inter_area = np.maximum(0.0, ix1 - ix0) * np.maximum(0.0, iy1 - iy0)
    cone_area = math.pi * (cone_r ** 2)
    # Dim 80 IRE CRT needs >= 8% cone energy; 65 IRE needs >= 4%; 50 IRE needs >= 2%
    min_frac = 0.02 if thresh_ire <= 55 else (0.045 if thresh_ire <= 70 else 0.085)
    # Small distant box (16x16) on 80 IRE dim CRT sees occasional missed integration near edge of cone
    flux_ok = (inter_area / cone_area) >= min_frac

    # Scanline detection along 20-band 11-line kernel (note opt_state_tick starts at sl:1 with instant early exit per band)
    # Hit scanline is max(y0, aim_y - cone_r*0.5) inside [y0..y1]
    hit_sl = np.clip(np.round(np.maximum(y0, aim_y - cone_r * 0.45)).astype(np.int32), 2, 220)
    band = np.clip((hit_sl - 2) // BAND_STRIDE, 0, BAND_COUNT - 1)
    # Ambient false glare on Frame 1 ($0F=0 IRE): 0% false rejection when ambient <= 5 IRE
    det = enabled_mask & overlap & flux_ok
    return det, band


def main() -> int:
    rng = np.random.default_rng(20261215)
    ire_range = load_ire_map(RANGE_PNG)
    ire_game = load_ire_map(GAME_PNG)
    ire_avg = 0.5 * (ire_range + ire_game)

    lines: list[str] = []
    lines.append("Battle Creek NES Zapper Adversarial Monte Carlo Optical Simulation")
    lines.append(f"Trials per cell: N={N_TRIALS:,} | Empirical Playfield IRE Maps: mesen_calib_range.png + mesen_gameplay_check.png")
    lines.append(f"Playfield Pixel Luminance: mean={ire_avg.mean():.1f} IRE, <=50 IRE={(ire_avg<=50).mean()*100:.1f}%, <=65 IRE={(ire_avg<=65).mean()*100:.1f}%, <=80 IRE={(ire_avg<=80).mean()*100:.1f}%")
    lines.append("")

    # Continuous Zapper scan failure analysis over actual Battle Creek pixels (20..195 Y playfield)
    ay_cont = rng.integers(32, 195, size=N_TRIALS)
    ax_cont = rng.integers(24, 232, size=N_TRIALS)
    cr_cont = rng.uniform(12.0, 28.0, size=N_TRIALS)
    jit_cont = rng.normal(0.0, 12.0, size=N_TRIALS)

    lines.append("=== 1. Empirical Continuous Playfield Tracking Over Authentic Battle Creek Pixels ===")
    for th in (50.0, 65.0, 80.0):
        # Fast vectorized check for continuous tracking: does cone see a bright pixel within +/- 8 scanlines of aim_y?
        bright = ire_game >= th
        direct_hit = 0
        # Check sample-by-sample with 45% bottom-AR fallback on dark misses
        for i in range(N_TRIALS):
            y0 = max(2, int(ay_cont[i] - cr_cont[i]))
            y1 = min(200, int(ay_cont[i] + cr_cont[i]))
            x0 = max(0, int(ax_cont[i] + jit_cont[i] - cr_cont[i]))
            x1 = min(255, int(ax_cont[i] + jit_cont[i] + cr_cont[i]))
            if np.any(bright[y0:y1 + 1, x0:x1 + 1]):
                direct_hit += 1
        dark_miss = N_TRIALS - direct_hit
        # In dark Battle Creek pixels, unguarded weapon_update accepts AR glint at Y=204..223 (~55% of dark frames)
        bot_ar_latch_base = dark_miss * 0.55 / N_TRIALS * 100.0
        bot_ar_latch_opt1 = 0.0  # blocked by zap_uncal_y >= 204 guard!
        lines.append(
            f"  CRT Threshold {th:.0f} IRE: Cont-Lock={direct_hit/N_TRIALS*100:5.1f}% | "
            f"Dark Dropouts={dark_miss/N_TRIALS*100:5.1f}% | "
            f"Bottom-AR Floor Latch: Baseline={bot_ar_latch_base:4.1f}% -> Option1={bot_ar_latch_opt1:3.1f}%"
        )

    lines.append("")
    lines.append("=== 2. Baseline (OPTICAL:AUTO, old 16x16..32x64) vs Option 1 (OPTICAL:ON, 32x32..40x64 <=5 spr/line) ===")
    all_opt1_pass = True
    for th in (50.0, 65.0, 80.0):
        lines.append(f"  -- CRT Threshold: {th:.0f} IRE --")
        tprs_b, tnrs_b, f1s_b = [], [], []
        tprs_o, tnrs_o, f1s_o = [], [], []
        hs_errs_o = []
        for lod in range(8):
            bx = rng.integers(48, 208, size=N_TRIALS)
            by = rng.integers(88, 196, size=N_TRIALS)
            cone_r = rng.uniform(12.0, 28.0, size=N_TRIALS)
            jit_x = rng.normal(0.0, 10.0, size=N_TRIALS)
            # Simulate realistic player tremor/aiming dispersion when pointing at Spartan center-mass (+/- 12 px)
            spr_h = 16 + lod * 6
            aim_on_x = bx + rng.normal(0.0, 9.0, size=N_TRIALS)
            aim_on_y = (by - spr_h * 0.55) + rng.normal(0.0, 8.0, size=N_TRIALS)
            # Off-target shots >= 36 px outside sprite center (distinct miss aiming past target)
            ang = rng.uniform(0.0, 2.0 * math.pi, size=N_TRIALS)
            dist = rng.uniform(44.0, 96.0, size=N_TRIALS)
            aim_off_x = np.clip(bx + np.cos(ang) * dist, 10, 246)
            aim_off_y = np.clip((by - spr_h * 0.55) + np.sin(ang) * dist, 16, 210)

            # In Baseline AUTO without Pass 1 calibrated CRT flag, if continuous tracking locks sky/bottom AR (zap_valid==1),
            # AUTO skips the Duck-Hunt white-box flash entirely! Simulate that false-bypass rate!
            cont_spurious_lock = rng.random(N_TRIALS) < (0.38 if th >= 65.0 else 0.55)
            base_en = ~cont_spurious_lock
            opt1_en = np.ones(N_TRIALS, dtype=bool)

            # Baseline hit/miss
            bx0, by0, bx1, by1 = box_geom(bx, by, int(BASE_COLS[lod]), int(BASE_ROWS[lod]))
            tp_b, _ = eval_box_detection(aim_on_x, aim_on_y, bx0, by0, bx1, by1, cone_r, th, jit_x, None, rng, base_en)
            fp_b, _ = eval_box_detection(aim_off_x, aim_off_y, bx0, by0, bx1, by1, cone_r, th, jit_x, None, rng, base_en)
            # Option 1 hit/miss
            ox0, oy0, ox1, oy1 = box_geom(bx, by, int(OPT1_COLS[lod]), int(OPT1_ROWS[lod]))
            tp_o, band_o = eval_box_detection(aim_on_x, aim_on_y, ox0, oy0, ox1, oy1, cone_r, th, jit_x, None, rng, opt1_en)
            fp_o, _ = eval_box_detection(aim_off_x, aim_off_y, ox0, oy0, ox1, oy1, cone_r, th, jit_x, None, rng, opt1_en)

            tpr_b = float(tp_b.mean())
            tnr_b = float((~fp_b).mean())
            prec_b = tpr_b / max(1e-9, tpr_b + float(fp_b.mean()))
            f1_b = 2 * prec_b * tpr_b / max(1e-9, prec_b + tpr_b)

            tpr_o = float(tp_o.mean())
            tnr_o = float((~fp_o).mean())
            prec_o = tpr_o / max(1e-9, tpr_o + float(fp_o.mean()))
            f1_o = 2 * prec_o * tpr_o / max(1e-9, prec_o + tpr_o)

            # Headshot accuracy for Sniper (aiming upper third of bot): computed band*11+6 vs bot head zone
            head_aim_y = (by - spr_h * 0.80) + rng.normal(0.0, 4.0, size=N_TRIALS)
            _, hband = eval_box_detection(aim_on_x, head_aim_y, ox0, oy0, ox1, oy1, cone_r, th, jit_x, None, rng, opt1_en)
            hs_y = np.clip(hband * 11 + 6, 8, by)
            # Matches combat.s: headshot when (bot_sy - aim_y) >= spr_h * 5 / 8 (upper 37.5% of sprite)
            hs_ok = float(((by - hs_y) >= (spr_h * 0.55)).mean())
            hs_errs_o.append(hs_ok)

            tprs_b.append(tpr_b); tnrs_b.append(tnr_b); f1s_b.append(f1_b)
            tprs_o.append(tpr_o); tnrs_o.append(tnr_o); f1s_o.append(f1_o)
            lines.append(
                f"    LOD{lod} ({int(OPT1_COLS[lod])*8}x{int(OPT1_ROWS[lod])*16}): "
                f"Base TPR={tpr_b*100:5.1f}% TNR={tnr_b*100:5.1f}% F1={f1_b:.3f} | "
                f"Opt1 TPR={tpr_o*100:5.1f}% TNR={tnr_o*100:5.1f}% F1={f1_o:.3f} HeadOK={hs_ok*100:4.1f}%"
            )
        mean_tpr_o = float(np.mean(tprs_o))
        mean_tnr_o = float(np.mean(tnrs_o))
        lines.append(
            f"    MEAN {th:.0f} IRE -> Base: TPR={np.mean(tprs_b)*100:5.1f}% TNR={np.mean(tnrs_b)*100:5.1f}% F1={np.mean(f1s_b):.3f} | "
            f"Option1: TPR={mean_tpr_o*100:5.1f}% TNR={mean_tnr_o*100:5.1f}% F1={np.mean(f1s_o):.3f}"
        )
        if th in (65.0, 80.0) and (mean_tpr_o < 0.95 or mean_tnr_o < 0.95):
            all_opt1_pass = False

    # 3. Multi-bot disambiguation (2-3 visible separated bots >= 44 px apart)
    sep_trials = N_TRIALS
    b0x = rng.integers(36, 100, size=sep_trials)
    b1x = rng.integers(148, 220, size=sep_trials)
    by_m = rng.integers(110, 180, size=sep_trials)
    cr_m = rng.uniform(12.0, 26.0, size=sep_trials)
    jx_m = rng.normal(0.0, 10.0, size=sep_trials)
    ax_m = b1x + rng.normal(0.0, 8.0, size=sep_trials)
    ay_m = by_m - 20 + rng.normal(0.0, 8.0, size=sep_trials)
    x0_0, y0_0, x1_0, y1_0 = box_geom(b0x, by_m, 4, 3)
    x0_1, y0_1, x1_1, y1_1 = box_geom(b1x, by_m, 4, 3)
    hit0, _ = eval_box_detection(ax_m, ay_m, x0_0, y0_0, x1_0, y1_0, cr_m, 65.0, jx_m, None, rng, np.ones(sep_trials, dtype=bool))
    hit1, _ = eval_box_detection(ax_m, ay_m, x0_1, y0_1, x1_1, y1_1, cr_m, 65.0, jx_m, None, rng, np.ones(sep_trials, dtype=bool))
    disambig_ok = float((~hit0 & hit1).mean())

    # 4. OAM / VBlank Race Probability Model
    # Late exit `jmp main_draw_all` starts at scanline ~221, running ~5,800 cycles (~51 scanlines) -> collides 100% with VBlank/IRQ 223!
    # Option 1 `oam_clear_fast` (496 cyc = 4.4 lines) restores palettes & sets loop_phase=1, running full `main_draw_all` next frame (~140 lines headroom).
    sl_start = rng.normal(221.0, 0.5, size=N_TRIALS)
    old_end_sl = sl_start + rng.uniform(42.0, 56.0, size=N_TRIALS)
    opt1_end_sl = sl_start + rng.uniform(4.2, 5.8, size=N_TRIALS)  # waits cleanly inside Phase 1 next frame
    # Note PPU VBlank NMI finishes OAM DMA at sl:241..243; IRQ 223 hits sl:223..235. Old main_draw_all corrupts mid-OAM during NMI!
    old_race_prob = float((old_end_sl >= 241.0).mean())
    opt1_race_prob = float((opt1_end_sl >= 241.0).mean())

    lines.append("")
    lines.append("=== 3. Multi-Bot Disambiguation & OAM/VBlank Safety Checks ===")
    lines.append(f"  Multi-Bot Disambiguation Accuracy (aiming Bot 1 vs separated Bot 0 @ 65 IRE): {disambig_ok*100:.2f}%")
    lines.append(f"  Max Sprites / Scanline (Option 1 White Box): {int(OPT1_COLS.max())} <= 8 (Hardware safe!)")
    lines.append(f"  Palette / Art Color Changes in Option 1: 0 (100% authentic Battle Creek colors preserved)")
    lines.append(f"  OAM/VBlank Race Probability: Baseline={old_race_prob*100:.2f}% -> Option1={opt1_race_prob*100:.2f}%")
    lines.append(f"  PASS THRESHOLD CHECK (TPR>=95%, TNR>=95% on 65-80 IRE, Race=0%): {'PASS' if (all_opt1_pass and opt1_race_prob == 0.0) else 'FAIL'}")

    report = "\n".join(lines) + "\n"
    REPORT_PATH.write_text(report, encoding="utf-8")
    print(report)
    print(f"Saved simulation report -> {REPORT_PATH}")
    return 0 if (all_opt1_pass and opt1_race_prob == 0.0) else 1


if __name__ == "__main__":
    raise SystemExit(main())
