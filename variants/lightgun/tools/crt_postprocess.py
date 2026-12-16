#!/usr/bin/env python3
"""Photorealistic Sony Trinitron PVM / NTSC CRT post-process shader for Battle Creek NES.

Processes the raw 60.10 FPS montage frames (256x224 progressive captures containing
60Hz dual-palette temporal color-blending pairs) in linear light through:
  Stage A: Cut-aware 60Hz temporal fusion + P22 phosphor decay persistence
  Stage B: NTSC / PVM YIQ horizontal analog luma & chroma bandwidth filtering
  Stage C: Zero-moire curved-tube analytical Gaussian scanlines with beam spot bloom
  Stage D: Subtle Trinitron RGB aperture grille + edge-only convergence micro-shift
  Stage E: Multi-scale optical phosphor bloom + CRT glass halation glow bleed
  Stage F: Curved bezel glass reflection, P22 phosphor saturation, vignette & sRGB encode

Outputs a 1440x1080 (exact 4:3 HD) 60.10 FPS H.264/AAC MP4 ready for mobile & desktop.
"""
from __future__ import annotations

import argparse
import concurrent.futures
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from record_demo import FPS  # noqa: E402

ROOT = SCRIPT_DIR.parent
DEFAULT_IN_DIR = ROOT / "build" / "montage_work" / "final_cut"
DEFAULT_AUDIO = DEFAULT_IN_DIR / "montage_sound.wav"
DEFAULT_OUT_MP4 = ROOT / "build" / "battle_creek_action_montage_crt.mp4"
DEFAULT_PREVIEW_DIR = ROOT / "build" / "preview" / "crt_preview"
ART_MOB = ROOT / "build" / "preview" / "mobile"
MONTAGE_WORK = ROOT / "build" / "montage_work"

CLIPS = ("clip_01_slayer", "clip_02_sniper_rocket", "clip_03_ctf", "clip_04_oddball")
NES_W = 256
NES_H = 224
H_UPSAMPLE_W = 512
OUT_W = 1440
OUT_H = 1080

# Exact 8-bit sRGB -> linear light LUT (gamma 2.2)
_SRGB_TO_LIN_LUT = np.power(np.arange(256, dtype=np.float32) / 255.0, 2.2).astype(np.float32)

# Fast 4096-entry linear -> sRGB LUT for Stage F (12-bit quantized linear lookup)
_LIN_TO_SRGB_LUT_N = 4096
_LIN_TO_SRGB_LUT = np.clip(
    np.power(np.linspace(0.0, 1.0, _LIN_TO_SRGB_LUT_N, dtype=np.float32), 1.0 / 2.2) * 255.0 + 0.5,
    0.0,
    255.0,
).astype(np.uint8)

# Pre-cached CRT geometry maps inside each worker process
_WORKER_GEO: dict[str, np.ndarray] = {}


def discover_cuts_and_stills() -> tuple[set[int], dict[str, int]]:
    """Replicate record_montage.py's exact odd-start slicing to locate cuts and still frames."""
    cut_frames: set[int] = {1}
    stills_out: dict[str, int] = {}
    out_idx = 0

    for cid in CLIPS:
        ev_path = MONTAGE_WORK / cid / "events.json"
        if not ev_path.exists():
            continue
        ev = json.loads(ev_path.read_text(encoding="utf-8"))
        tot_f = int(ev["total_frames"])
        clip_stills = ev.get("stills", {})

        for sg in ev.get("segments", []):
            s_f = max(1, int(sg["s"]))
            e_f = min(tot_f, int(sg["e"]))
            if e_f <= s_f:
                continue
            if (s_f % 2) == 0 and s_f + 1 < e_f:
                s_f += 1

            cut_frames.add(out_idx + 1)
            for lbl, kf in clip_stills.items():
                kfi = int(kf)
                if s_f <= kfi <= e_f:
                    mapped = out_idx + (kfi - s_f) + 1
                    stills_out.setdefault(lbl, mapped)
                    stills_out[f"{cid}:{lbl}"] = mapped

            out_idx += (e_f - s_f + 1)

    return cut_frames, stills_out


def build_crt_geometry() -> dict[str, np.ndarray]:
    """Precompute curved Trinitron CRT geometry, scanline lookup, bezel mask & aperture grille."""
    margin_x = 24.0
    margin_y = 18.0
    half_w = 0.5 * OUT_W - margin_x
    half_h = 0.5 * OUT_H - margin_y

    xs = (np.arange(OUT_W, dtype=np.float32) + 0.5 - 0.5 * OUT_W) / half_w
    ys = (np.arange(OUT_H, dtype=np.float32) + 0.5 - 0.5 * OUT_H) / half_h
    nx, ny = np.meshgrid(xs, ys)

    # Gentle Sony PVM / Trinitron barrel curvature
    r2 = nx * nx + ny * ny
    cx = nx * (1.0 + 0.030 * r2)
    cy = ny * (1.0 + 0.042 * r2)
    u = 0.5 * (cx + 1.0)
    v = 0.5 * (cy + 1.0)

    # Smooth rounded-rectangle SDF for CRT tube glass mask + soft outer bezel bounce ring
    corner_r = 0.06
    ax = np.abs(cx) - (1.0 - corner_r)
    ay = np.abs(cy) - (1.0 - corner_r)
    outside = np.hypot(np.maximum(ax, 0.0), np.maximum(ay, 0.0))
    inside = np.minimum(np.maximum(ax, ay), 0.0)
    sdf = outside + inside - corner_r

    # Smooth ~3px anti-aliased edge at sdf == 0
    tube_mask = np.clip(0.5 - sdf * 220.0, 0.0, 1.0).astype(np.float32)
    bezel_ring = (
        np.clip((sdf + 0.002) * 180.0, 0.0, 1.0)
        * np.clip(1.0 - np.maximum(sdf, 0.0) * 70.0, 0.0, 1.0)
        * (1.0 - tube_mask)
    ).astype(np.float32)

    # Subtle natural CRT glass vignette
    cr2 = np.clip(cx * cx + cy * cy, 0.0, 2.0)
    vignette = np.clip(1.0 - 0.13 * np.power(cr2, 1.35), 0.72, 1.0).astype(np.float32)

    # Analytical scanline mapping (0..223) with zero moire
    y_src = v * float(NES_H) - 0.5
    i0 = np.clip(np.floor(y_src), 0.0, float(NES_H - 1)).astype(np.float32)
    i1 = np.clip(i0 + 1.0, 0.0, float(NES_H - 1)).astype(np.float32)
    dy0 = (y_src - i0).astype(np.float32)
    dy1 = (1.0 - dy0).astype(np.float32)
    map_x = (u * float(H_UPSAMPLE_W) - 0.5).astype(np.float32)

    # Edge-only RGB convergence micro-shift (zero at center, <= 0.65 output px at outer corners)
    dx_conv = np.clip(0.65 * nx * r2, -0.95, 0.95).astype(np.float32)

    # Sony Trinitron RGB aperture grille phosphor triad (normalized to mean 1.0)
    col_mod = np.arange(OUT_W, dtype=np.int32) % 3
    triad_1d = np.full((OUT_W, 3), -0.5, dtype=np.float32)
    triad_1d[col_mod == 0, 0] = 1.0
    triad_1d[col_mod == 1, 1] = 1.0
    triad_1d[col_mod == 2, 2] = 1.0
    # Signed delta around 1.0 so bright bloom smoothly fades out grille strength
    grille_delta = np.broadcast_to(triad_1d[None, :, :], (OUT_H, OUT_W, 3)).copy()

    return {
        "map_x": map_x,
        "i0": i0,
        "i1": i1,
        "dy0": dy0,
        "dy1": dy1,
        "dx_conv": dx_conv,
        "tube_mask": tube_mask,
        "bezel_ring": bezel_ring,
        "vignette": vignette,
        "grille_delta": grille_delta,
    }


def _init_worker() -> None:
    global _WORKER_GEO
    cv2.setNumThreads(1)
    _WORKER_GEO = build_crt_geometry()


def _ntsc_horizontal_filter(lin_224x256: np.ndarray) -> np.ndarray:
    """Stage B: Upsample 256->512 horizontally and apply NTSC/PVM YIQ analog bandwidth filtering."""
    up = cv2.resize(lin_224x256, (H_UPSAMPLE_W, NES_H), interpolation=cv2.INTER_CUBIC)
    r = up[:, :, 0]
    g = up[:, :, 1]
    b = up[:, :, 2]

    # RGB -> NTSC YIQ
    y = 0.299 * r + 0.587 * g + 0.114 * b
    i_ch = 0.5959 * r - 0.2746 * g - 0.3213 * b
    q_ch = 0.2115 * r - 0.5227 * g + 0.3112 * b

    # 1D horizontal analog bandwidth filtering (zero vertical blur across scanlines)
    y_blur = cv2.GaussianBlur(y, (9, 1), sigmaX=1.18, sigmaY=0, borderType=cv2.BORDER_REPLICATE)
    y_wide = cv2.GaussianBlur(y_blur, (13, 1), sigmaX=1.8, sigmaY=0, borderType=cv2.BORDER_REPLICATE)
    y_f = y_blur + 0.06 * (y_blur - y_wide)

    i_f = cv2.GaussianBlur(i_ch, (15, 1), sigmaX=2.20, sigmaY=0, borderType=cv2.BORDER_REPLICATE)
    q_f = cv2.GaussianBlur(q_ch, (21, 1), sigmaX=3.20, sigmaY=0, borderType=cv2.BORDER_REPLICATE)

    # NTSC YIQ -> RGB (clip >= 0 before scanline synthesis)
    out = np.empty_like(up)
    out[:, :, 0] = y_f + 0.9563 * i_f + 0.6210 * q_f
    out[:, :, 1] = y_f - 0.2721 * i_f - 0.6474 * q_f
    out[:, :, 2] = y_f - 1.1070 * i_f + 1.7046 * q_f
    np.maximum(out, 0.0, out=out)
    return out


def render_crt_frame(lin_224x256: np.ndarray, geo: dict[str, np.ndarray] | None = None) -> np.ndarray:
    """Apply Stages B..F in RGB float32 linear light and return (1080, 1440, 3) uint8 RGB."""
    if geo is None:
        geo = _WORKER_GEO

    h_buf = _ntsc_horizontal_filter(lin_224x256)

    map_x = geo["map_x"]
    i0 = geo["i0"]
    i1 = geo["i1"]
    dy0 = geo["dy0"]
    dy1 = geo["dy1"]

    # Stage C: Sample neighboring scanlines and synthesize blooming Gaussian electron beams
    c0 = cv2.remap(h_buf, map_x, i0, cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT)
    c1 = cv2.remap(h_buf, map_x, i1, cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT)

    l0 = 0.2126 * c0[:, :, 0] + 0.7152 * c0[:, :, 1] + 0.0722 * c0[:, :, 2]
    l1 = 0.2126 * c1[:, :, 0] + 0.7152 * c1[:, :, 1] + 0.0722 * c1[:, :, 2]
    np.clip(l0, 0.0, 1.0, out=l0)
    np.clip(l1, 0.0, 1.0, out=l1)

    sig0 = 0.28 + 0.185 * np.sqrt(l0)
    sig1 = 0.28 + 0.185 * np.sqrt(l1)
    w0 = np.exp(-0.5 * np.square(dy0 / sig0))
    w1 = np.exp(-0.5 * np.square(dy1 / sig1))

    beam = (c0 * w0[:, :, None] + c1 * w1[:, :, None]) * 1.36

    # Stage D: Edge-only RGB convergence micro-shift (sub-pixel linear mix at screen corners)
    dx = geo["dx_conv"]
    pos = np.maximum(dx, 0.0)
    neg = np.maximum(-dx, 0.0)
    keep = 1.0 - np.abs(dx)

    r_ch = beam[:, :, 0]
    r_shifted = keep * r_ch
    r_shifted[:, 1:] += pos[:, 1:] * r_ch[:, :-1]
    r_shifted[:, :-1] += neg[:, :-1] * r_ch[:, 1:]

    b_ch = beam[:, :, 2]
    b_shifted = keep * b_ch
    b_shifted[:, :-1] += pos[:, :-1] * b_ch[:, 1:]
    b_shifted[:, 1:] += neg[:, 1:] * b_ch[:, :-1]

    beam[:, :, 0] = r_shifted
    beam[:, :, 2] = b_shifted

    # Subtle Trinitron RGB aperture grille, tapering on bright highlights so glow blooms smoothly
    beam_lum = 0.2126 * beam[:, :, 0] + 0.7152 * beam[:, :, 1] + 0.0722 * beam[:, :, 2]
    grille_strength = (0.11 * (1.0 - 0.72 * np.clip(beam_lum, 0.0, 1.0)))[:, :, None]
    beam = beam * (1.0 + grille_strength * geo["grille_delta"])

    # Stage E: Multi-scale optical phosphor bloom + CRT glass halation glow bleed
    emit = np.maximum(0.0, beam - 0.16) + 0.05 * beam

    emit_half = cv2.resize(emit, (OUT_W // 2, OUT_H // 2), interpolation=cv2.INTER_AREA)
    bloom_half = cv2.GaussianBlur(emit_half, (0, 0), sigmaX=2.6, sigmaY=2.6, borderType=cv2.BORDER_REPLICATE)
    bloom_tight = cv2.resize(bloom_half, (OUT_W, OUT_H), interpolation=cv2.INTER_LINEAR)

    emit_quarter = cv2.resize(emit_half, (OUT_W // 4, OUT_H // 4), interpolation=cv2.INTER_AREA)
    hal_quarter = cv2.GaussianBlur(emit_quarter, (0, 0), sigmaX=9.0, sigmaY=9.0, borderType=cv2.BORDER_REPLICATE)
    halation_wide = cv2.resize(hal_quarter, (OUT_W, OUT_H), interpolation=cv2.INTER_LINEAR)

    glowed = beam + 0.32 * bloom_tight + 0.24 * halation_wide

    # Soft phosphor highlight shoulder roll-off preserving hue saturation on bright emitters
    img = glowed / (1.0 + 0.16 * np.maximum(glowed - 0.75, 0.0))

    # Stage F: P22 phosphor saturation, vignette, tube glass mask & inner bezel glow
    lum_f = (0.2126 * img[:, :, 0] + 0.7152 * img[:, :, 1] + 0.0722 * img[:, :, 2])[:, :, None]
    img = lum_f + 1.09 * (img - lum_f)
    np.maximum(img, 0.0, out=img)

    mask = geo["tube_mask"][:, :, None]
    vig = geo["vignette"][:, :, None]
    bezel = geo["bezel_ring"][:, :, None]

    # Deep obsidian PVM bezel glass surround + subtle inner bezel phosphor bounce
    surround = np.array([0.0009, 0.0010, 0.0014], dtype=np.float32) * (1.0 - mask)
    bezel_bounce = 0.14 * halation_wide * bezel
    img = img * (vig * mask) + surround + bezel_bounce

    # Fast linear -> sRGB encode via 4096-entry LUT
    np.clip(img, 0.0, 1.0, out=img)
    idx = (img * (_LIN_TO_SRGB_LUT_N - 1) + 0.5).astype(np.int32)
    return _LIN_TO_SRGB_LUT[idx]


def _worker_render_bgr(lin_224x256: np.ndarray) -> bytes:
    """Render one frame to packed bgr24 bytes ready for ffmpeg rawvideo pipe."""
    rgb = render_crt_frame(lin_224x256)
    return rgb[:, :, ::-1].tobytes()


def iter_stage_a_frames(
    in_dir: Path,
    frame_indices: list[int],
    cut_frames: set[int],
):
    """Stream cut-aware Stage A 60Hz temporal fusion + P22 phosphor decay in linear RGB."""
    decay = np.array([0.13, 0.14, 0.09], dtype=np.float32)
    one_minus_decay = (1.0 - decay).astype(np.float32)
    prev_lin: np.ndarray | None = None
    phos_lin: np.ndarray | None = None

    for idx in frame_indices:
        path = in_dir / f"f{idx:05d}.png"
        bgr = cv2.imread(str(path), cv2.IMREAD_COLOR)
        if bgr is None:
            raise FileNotFoundError(f"Missing frame: {path}")
        rgb_u8 = bgr[:NES_H, :NES_W, ::-1]
        lin = _SRGB_TO_LIN_LUT[rgb_u8]

        is_cut = (prev_lin is None) or (idx in cut_frames)
        if not is_cut:
            mad = float(np.mean(np.abs(lin - prev_lin)))
            if mad >= 0.18:
                is_cut = True

        if is_cut:
            fused = lin
            phos_lin = lin.copy()
        else:
            fused = 0.50 * lin + 0.50 * prev_lin
            phos_lin = np.maximum(fused, fused * one_minus_decay + phos_lin * decay)

        prev_lin = lin
        yield idx, np.clip(phos_lin, 0.0, 1.0)


def save_preview_suite(
    in_dir: Path,
    preview_dir: Path,
    art_mob_dir: Path,
    cut_frames: set[int],
    stills_map: dict[str, int],
) -> None:
    """Render 6 showcase frames + raw-vs-CRT comparison JPEG for visual calibration."""
    preview_dir.mkdir(parents=True, exist_ok=True)
    art_mob_dir.mkdir(parents=True, exist_ok=True)
    geo = build_crt_geometry()

    wanted = [
        ("crt_01_menu_main", ["menu_main"], 150),
        ("crt_02_world_pickups", ["world_pickups"], 298),
        ("crt_03_sticky_plasma_blast", ["sticky_plasma_blast"], 1214),
        ("crt_04_needler_fire", ["needler_fire"], 2410),
        ("crt_05_sniper_2x", ["sniper_2x", "sniper_noscope"], 2920),
        ("crt_06_ctf_flag_capture", ["ctf_flag_capture", "ctf_flag_melee_kill", "oddball_melee_kill"], 4400),
    ]

    targets: list[tuple[str, int]] = []
    for out_name, keys, fallback in wanted:
        chosen = fallback
        for k in keys:
            if k in stills_map:
                chosen = stills_map[k]
                break
        targets.append((out_name, chosen))

    # Build minimal frame list covering a 10-frame warm-up before each target so P22 phosphor settles cleanly
    target_indices = {idx: name for name, idx in targets}
    needed_indices_set: set[int] = set()
    for _, idx in targets:
        for d in range(max(1, idx - 10), idx + 1):
            needed_indices_set.add(d)
    needed_indices = sorted(needed_indices_set)

    # Add synthetic cut reset whenever our sparse window jumps
    sparse_cuts = set(cut_frames)
    for p, c in zip(needed_indices, needed_indices[1:]):
        if c != p + 1:
            sparse_cuts.add(c)

    rendered_rgb: dict[str, np.ndarray] = {}
    for idx, lin_a in iter_stage_a_frames(in_dir, needed_indices, sparse_cuts):
        if idx in target_indices:
            name = target_indices[idx]
            crt_rgb = render_crt_frame(lin_a, geo)
            rendered_rgb[name] = crt_rgb
            im = Image.fromarray(crt_rgb)
            im.save(preview_dir / f"{name}.jpg", format="JPEG", quality=93, progressive=False, optimize=True)
            im.save(art_mob_dir / f"{name}.jpg", format="JPEG", quality=93, progressive=False, optimize=True)
            print(f"  Saved CRT preview {name}.jpg (frame #{idx})")

    # Build split-screen comparison JPEG (Left: Raw Nearest-Neighbor 1440x1080 | Right: Sony PVM CRT)
    comp_idx = dict(targets)["crt_03_sticky_plasma_blast"]
    raw_bgr = cv2.imread(str(in_dir / f"f{comp_idx:05d}.png"), cv2.IMREAD_COLOR)[:NES_H, :NES_W]
    raw_up = cv2.resize(raw_bgr[:, :, ::-1], (OUT_W, OUT_H), interpolation=cv2.INTER_NEAREST)
    pvm_rgb = rendered_rgb["crt_03_sticky_plasma_blast"]

    split = raw_up.copy()
    mid = OUT_W // 2
    split[:, mid:] = pvm_rgb[:, mid:]
    split[:, mid - 2:mid + 2] = np.array([255, 255, 255], dtype=np.uint8)

    comp_im = Image.fromarray(split)
    d = ImageDraw.Draw(comp_im)
    fnt = ImageFont.load_default()
    d.rectangle([16, 16, 300, 40], fill=(0, 0, 0))
    d.text((24, 22), "RAW 60Hz NES FRAME (NEAREST)", fill=(255, 220, 120), font=fnt)
    d.rectangle([OUT_W - 350, 16, OUT_W - 16, 40], fill=(0, 0, 0))
    d.text((OUT_W - 340, 22), "PVM CRT SHADER (FUSED + YIQ + BLOOM)", fill=(140, 235, 255), font=fnt)

    comp_im.save(preview_dir / "crt_compare_raw_vs_pvm.jpg", format="JPEG", quality=93, progressive=False, optimize=True)
    comp_im.save(art_mob_dir / "crt_compare_raw_vs_pvm.jpg", format="JPEG", quality=93, progressive=False, optimize=True)
    print(f"  Saved split comparison crt_compare_raw_vs_pvm.jpg (frame #{comp_idx})")


def render_full_video(
    in_dir: Path,
    audio_path: Path,
    out_mp4: Path,
    cut_frames: set[int],
    workers: int,
    fps: float,
) -> None:
    """Stream Stage A frames through ProcessPoolExecutor into ffmpeg H.264/AAC pipe."""
    assert audio_path.exists(), f"Missing montage audio: {audio_path}"
    frame_files = sorted(in_dir.glob("f*.png"))
    total_frames = len(frame_files)
    assert total_frames > 0, f"No frames found in {in_dir}"

    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    ffmpeg_cmd = [
        "ffmpeg", "-y", "-loglevel", "error",
        "-f", "rawvideo",
        "-pix_fmt", "bgr24",
        "-s", f"{OUT_W}x{OUT_H}",
        "-r", f"{fps:.6f}",
        "-i", "-",
        "-i", str(audio_path),
        "-c:v", "libx264",
        "-preset", "medium",
        "-profile:v", "high",
        "-level", "4.2",
        "-crf", "18",
        "-pix_fmt", "yuv420p",
        "-movflags", "+faststart",
        "-c:a", "aac",
        "-b:a", "192k",
        "-ar", "44100",
        "-ac", "2",
        "-shortest",
        str(out_mp4),
    ]

    indices = list(range(1, total_frames + 1))
    batch_size = max(workers * 4, 64)
    t0 = time.perf_counter()
    done = 0

    proc = subprocess.Popen(ffmpeg_cmd, stdin=subprocess.PIPE)
    assert proc.stdin is not None

    try:
        with concurrent.futures.ProcessPoolExecutor(max_workers=workers, initializer=_init_worker) as pool:
            batch: list[np.ndarray] = []
            for _, lin_a in iter_stage_a_frames(in_dir, indices, cut_frames):
                batch.append(lin_a)
                if len(batch) >= batch_size:
                    for bgr_bytes in pool.map(_worker_render_bgr, batch):
                        proc.stdin.write(bgr_bytes)
                    done += len(batch)
                    batch.clear()
                    elapsed = time.perf_counter() - t0
                    rate = done / max(elapsed, 1e-6)
                    eta = (total_frames - done) / max(rate, 1e-6)
                    print(f"  Rendered {done}/{total_frames} frames ({rate:.1f} fps, ETA {eta:.1f}s)", flush=True)

            if batch:
                for bgr_bytes in pool.map(_worker_render_bgr, batch):
                    proc.stdin.write(bgr_bytes)
                done += len(batch)
                batch.clear()
    finally:
        proc.stdin.close()
        rc = proc.wait()

    if rc != 0:
        raise RuntimeError(f"ffmpeg failed with exit code {rc}")

    elapsed = time.perf_counter() - t0
    size_mb = out_mp4.stat().st_size / (1024 * 1024)
    print(f"Finished {done} CRT frames in {elapsed:.1f}s ({done / max(elapsed, 1e-6):.1f} fps) -> {out_mp4} ({size_mb:.2f} MB)")


def main() -> None:
    parser = argparse.ArgumentParser(description="Sony PVM / NTSC CRT post-processor for Battle Creek NES")
    parser.add_argument("--input-dir", type=Path, default=DEFAULT_IN_DIR)
    parser.add_argument("--audio", type=Path, default=DEFAULT_AUDIO)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUT_MP4)
    parser.add_argument("--preview-dir", type=Path, default=DEFAULT_PREVIEW_DIR)
    parser.add_argument("--preview-only", action="store_true")
    parser.add_argument("--workers", type=int, default=min(14, max(4, (os.cpu_count() or 8) // 2)))
    parser.add_argument("--fps", type=float, default=FPS)
    args = parser.parse_args()

    assert args.input_dir.exists(), f"Input frame directory missing: {args.input_dir}"
    cut_frames, stills_map = discover_cuts_and_stills()
    print(f"Discovered {len(cut_frames)} cut boundaries and {len(stills_map)} still mappings.")

    save_preview_suite(args.input_dir, args.preview_dir, ART_MOB, cut_frames, stills_map)
    if args.preview_only:
        return

    render_full_video(args.input_dir, args.audio, args.output, cut_frames, args.workers, args.fps)
    ART_MOB.mkdir(parents=True, exist_ok=True)
    shutil.copy2(args.output, ART_MOB / args.output.name)
    print(f"Copied CRT MP4 to {ART_MOB / args.output.name}")


if __name__ == "__main__":
    main()
