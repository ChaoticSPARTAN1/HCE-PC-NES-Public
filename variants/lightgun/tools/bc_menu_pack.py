#!/usr/bin/env python3
"""Step 3.2 (V5): Quantize 24-frame 3D Halo Ring loop + Xbox Halo Menu UI into
Standard MMC5 2KB CHR Mode ($5104=$02, $5129/$512B, $5130=$01, scanline 63 split):
  - World CHR (`world_chr.bin`, 0..256KB) & Sprites (`128..327`) stay 100% untouched.
  - CHR 2KB Bank 384 ($180, Top UI $5129 rows 0..7): Black $00, Font+Bevels $01..$31,
      merged 18x3 HALO + 18x2 NES LIGHT GUN tiles in $32..$7F.
  - CHR 2KB Bank 385 ($181, Bottom UI $5129 rows 8..27): identical $00..$31 +
      78 shared bottom Halo Ring tiles in $32..$7F.
  - CHR 2KB Banks 386..409 ($182..$199, Top Ring $512B rows 0..7): $80..$FF per frame.
  - CHR 2KB Banks 410..433 ($19A..$1B1, Bottom Ring $512B rows 8..27): $80..$FF per frame.
  - 64-byte standard NES 16x16 attribute tables packed in Pass 1 (with 832 zero bytes).
  - Compressed Ring frames packed into PRG_WORLD banks 79..81 (FIDs 768..791).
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

import bc_quantize as bcq  # noqa: E402
from aspect_config import scale_to_crt_43  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
BUILD = ROOT / "build"
DATA_DIR = BUILD / "data"
MENU_DIR = BUILD / "menu_ring"
PREVIEW_DIR = BUILD / "preview"
MOBILE_DIR = PREVIEW_DIR / "mobile"
ART_MOBILE = MOBILE_DIR

# Classic 2001 Original Xbox Halo CE Menu 60Hz Dual Palettes
MENU_PAL_A = np.array([
    [0x0F, 0x01, 0x0C, 0x00],  # Pal 0: Deep navy backdrop + visibly greyed-out unavailable options ($00 dark grey)
    [0x0F, 0x01, 0x1C, 0x30],  # Pal 1: Menu box backdrop & crisp white active text
    [0x0F, 0x11, 0x21, 0x30],  # Pal 2: HALO logo / active highlight bar
    [0x0F, 0x11, 0x1A, 0x31],  # Pal 3: Hybrid Ocean+Earth+Cloud inner Halo Ring (1px seams inside 16x16 blocks)
], dtype=np.uint8)

MENU_PAL_B = np.array([
    [0x0F, 0x0C, 0x01, 0x00],  # Isoluminant greyed-out options ($00 steady grey) on midnight navy backdrop
    [0x0F, 0x0C, 0x11, 0x3C],
    [0x0F, 0x12, 0x2C, 0x30],
    [0x0F, 0x11, 0x19, 0x31],  # Isoluminant green continents + steady cobalt ocean $11 & rim highlight $31
], dtype=np.uint8)

MENU_SPR_A = np.array([
    [0x0F, 0x0F, 0x11, 0x30],
    [0x0F, 0x0C, 0x1C, 0x30],
    [0x0F, 0x11, 0x2C, 0x30],
    [0x0F, 0x0F, 0x00, 0x10],
], dtype=np.uint8)

MENU_SPR_B = np.array([
    [0x0F, 0x0F, 0x1C, 0x30],
    [0x0F, 0x0F, 0x21, 0x30],
    [0x0F, 0x1C, 0x31, 0x30],
    [0x0F, 0x2D, 0x00, 0x30],
], dtype=np.uint8)

FONT_8X8 = {
    " ": ["00000000"] * 8,
    "-": ["00000000", "00000000", "00000000", "01111100", "00000000", "00000000", "00000000", "00000000"],
    ":": ["00000000", "00110000", "00110000", "00000000", "00110000", "00110000", "00000000", "00000000"],
    ".": ["00000000", "00000000", "00000000", "00000000", "00000000", "00110000", "00110000", "00000000"],
    "0": ["01111100", "11000110", "11001110", "11010110", "11100110", "11000110", "01111100", "00000000"],
    "1": ["00011000", "00111000", "00011000", "00011000", "00011000", "00011000", "01111110", "00000000"],
    "2": ["01111100", "11000110", "00000110", "00111100", "01100000", "11000000", "11111110", "00000000"],
    "3": ["01111100", "11000110", "00000110", "00111100", "00000110", "11000110", "01111100", "00000000"],
    "4": ["00001100", "00011100", "00111100", "01101100", "11111110", "00001100", "00001100", "00000000"],
    "5": ["11111110", "11000000", "11111100", "00000110", "00000110", "11000110", "01111100", "00000000"],
    "6": ["00111100", "01100000", "11000000", "11111100", "11000110", "11000110", "01111100", "00000000"],
    "7": ["11111110", "11000110", "00001100", "00011000", "00110000", "00110000", "00110000", "00000000"],
    "8": ["01111100", "11000110", "11000110", "01111100", "11000110", "11000110", "01111100", "00000000"],
    "9": ["01111100", "11000110", "11000110", "01111110", "00000110", "00001100", "01111000", "00000000"],
    "A": ["00111000", "01101100", "11000110", "11000110", "11111110", "11000110", "11000110", "00000000"],
    "B": ["11111100", "11000110", "11000110", "11111100", "11000110", "11000110", "11111100", "00000000"],
    "C": ["01111100", "11000110", "11000000", "11000000", "11000000", "11000110", "01111100", "00000000"],
    "D": ["11111000", "11001100", "11000110", "11000110", "11000110", "11001100", "11111000", "00000000"],
    "E": ["11111110", "11000000", "11000000", "11111100", "11000000", "11000000", "11111110", "00000000"],
    "F": ["11111110", "11000000", "11000000", "11111100", "11000000", "11000000", "11000000", "00000000"],
    "G": ["01111100", "11000110", "11000000", "11011110", "11000110", "11000110", "01111100", "00000000"],
    "H": ["11000110", "11000110", "11000110", "11111110", "11000110", "11000110", "11000110", "00000000"],
    "I": ["01111100", "00110000", "00110000", "00110000", "00110000", "00110000", "01111100", "00000000"],
    "K": ["11000110", "11001100", "11011000", "11110000", "11011000", "11001100", "11000110", "00000000"],
    "L": ["11000000", "11000000", "11000000", "11000000", "11000000", "11000000", "11111110", "00000000"],
    "M": ["11000110", "11101110", "11111110", "11010110", "11000110", "11000110", "11000110", "00000000"],
    "N": ["11000110", "11100110", "11110110", "11011110", "11001110", "11000110", "11000110", "00000000"],
    "O": ["01111100", "11000110", "11000110", "11000110", "11000110", "11000110", "01111100", "00000000"],
    "P": ["11111100", "11000110", "11000110", "11111100", "11000000", "11000000", "11000000", "00000000"],
    "R": ["11111100", "11000110", "11000110", "11111100", "11011000", "11001100", "11000110", "00000000"],
    "S": ["01111100", "11000110", "11000000", "01111100", "00000110", "11000110", "01111100", "00000000"],
    "T": ["11111110", "00110000", "00110000", "00110000", "00110000", "00110000", "00110000", "00000000"],
    "U": ["11000110", "11000110", "11000110", "11000110", "11000110", "11000110", "01111100", "00000000"],
    "V": ["11000110", "11000110", "11000110", "11000110", "01101100", "00111000", "00010000", "00000000"],
    "W": ["11000110", "11000110", "11000110", "11010110", "11111110", "11101110", "11000110", "00000000"],
    "X": ["11000110", "01101100", "00111000", "00111000", "01101100", "11000110", "11000110", "00000000"],
    "Y": ["11000110", "11000110", "01101100", "00111000", "00111000", "00111000", "00111000", "00000000"],
    "Z": ["11111110", "00001100", "00011000", "00110000", "01100000", "11000000", "11111110", "00000000"],
    "(": ["00001100", "00011000", "00110000", "00110000", "00110000", "00011000", "00001100", "00000000"],
    ")": ["00110000", "00011000", "00001100", "00001100", "00001100", "00011000", "00110000", "00000000"],
}

FONT_ORDER = " ABCDEFGHIKLMNOPRSTUVWXYZ0123456789-:.()"
CHAR_TO_TID = {ch: idx for idx, ch in enumerate(FONT_ORDER)}


def build_ui_base_and_top_bank():
    """Build 50 common UI tiles ($00..$31) + up to 78 HALO/NLG tiles ($32..$7F)
    into one 2KB bank (Bank 384 = $180, Top UI). Returns (bank384_bytes, ui_50_bytes, ui_meta)."""
    ui_tiles = []
    for ch in FONT_ORDER:
        if ch == " ":
            ui_tiles.append(np.zeros((8, 8), dtype=np.uint8))
            continue
        arr = np.full((8, 8), 1, dtype=np.uint8)
        for r_i, row in enumerate(FONT_8X8[ch]):
            for c_i, bit in enumerate(row):
                if bit == "1":
                    arr[r_i, c_i] = 3
                    if r_i + 1 < 8 and arr[r_i + 1, c_i] == 1:
                        arr[r_i + 1, c_i] = 2
        ui_tiles.append(arr)

    cur_t = np.full((8, 8), 1, dtype=np.uint8)
    for r_i, bits in enumerate(["01000000", "01100000", "01110000", "01111000", "01110000", "01100000", "01000000", "00000000"]):
        for c_i, b in enumerate(bits):
            if b == "1":
                cur_t[r_i, c_i] = 3
    tid_cursor = len(ui_tiles)
    ui_tiles.append(cur_t)

    bar_top = np.full((8, 8), 1, dtype=np.uint8)
    bar_top[3, :] = 2
    bar_top[4, :] = 3
    tid_hline = len(ui_tiles)
    ui_tiles.append(bar_top)

    tid_panel = len(ui_tiles)
    ui_tiles.append(np.full((8, 8), 1, dtype=np.uint8))

    box_t = np.full((8, 8), 1, dtype=np.uint8)
    box_t[0:4, :] = 0
    box_t[4, :] = 2
    box_t[5, :] = 3
    tid_box_t = len(ui_tiles)
    ui_tiles.append(box_t)
    tid_box_b = len(ui_tiles)
    ui_tiles.append(box_t[::-1, :])

    box_l = np.full((8, 8), 1, dtype=np.uint8)
    box_l[:, 0:4] = 0
    box_l[:, 4] = 2
    box_l[:, 5] = 3
    tid_box_l = len(ui_tiles)
    ui_tiles.append(box_l)
    tid_box_r = len(ui_tiles)
    ui_tiles.append(box_l[:, ::-1])

    box_tl = np.full((8, 8), 1, dtype=np.uint8)
    for y_i in range(8):
        for x_i in range(8):
            s = x_i + y_i
            if s < 11:
                box_tl[y_i, x_i] = 0
            elif s == 11:
                box_tl[y_i, x_i] = 2
            elif s == 12:
                box_tl[y_i, x_i] = 3
            else:
                box_tl[y_i, x_i] = 1
    tid_box_tl = len(ui_tiles)
    ui_tiles.append(box_tl)
    tid_box_tr = len(ui_tiles)
    ui_tiles.append(box_tl[:, ::-1])
    tid_box_bl = len(ui_tiles)
    ui_tiles.append(box_tl[::-1, :])
    tid_box_br = len(ui_tiles)
    ui_tiles.append(box_tl[::-1, ::-1])
    assert len(ui_tiles) == 51, f"Expected 51 common UI tiles ($00..$32), got {len(ui_tiles)}"

    # Quantize Official 2001 Bungie HALO Logo (from Xbox ui.map) into 24x3 tiles (192x24, <= 77 slots, 0 lossy merges!)
    logo_path = MENU_DIR / "textures" / "halo_logo_official.png"
    assert logo_path.is_file(), f"Missing official HALO logo texture: {logo_path} (run install_xbox.py first)"
    raw_logo = Image.open(logo_path).convert("RGBA")
    raw_rgba = np.array(raw_logo)
    ys_l, xs_l = np.where(raw_rgba[:, :, 3] >= 160)
    assert len(xs_l) > 0, f"Empty alpha in {logo_path}"
    x0 = max(0, int(xs_l.min()) - 4)
    x1 = min(raw_logo.width, int(xs_l.max()) + 5)
    y0 = max(0, int(ys_l.min()) - 2)
    y1 = min(raw_logo.height, int(ys_l.max()) + 3)
    cropped = raw_logo.crop((x0, y0, x1, y1))
    cw, ch = cropped.size
    scale = min(192.0 / cw, 24.0 / ch)
    nw = max(1, min(192, int(round(cw * scale))))
    nh = max(1, min(24, int(round(ch * scale))))
    resized = cropped.resize((nw, nh), Image.Resampling.LANCZOS)
    canvas = Image.new("RGBA", (192, 24), (0, 0, 0, 0))
    canvas.paste(resized, ((192 - nw) // 2, (24 - nh) // 2), resized)
    c_rgba = np.array(canvas, dtype=np.float32)
    c_a = c_rgba[:, :, 3]
    c_lum = (0.299 * c_rgba[:, :, 0] + 0.587 * c_rgba[:, :, 1] + 0.114 * c_rgba[:, :, 2]) / 255.0
    bayer2 = np.array([[0.0, 2.0], [3.0, 1.0]], dtype=np.float32) / 4.0 - 0.5
    b2 = np.tile(bayer2, (12, 96))
    v = c_lum + b2 * 0.24
    logo_cidx = np.zeros((24, 192), dtype=np.uint8)
    op = c_a >= 90.0
    logo_cidx[op] = np.where(v[op] < 0.34, 1, np.where(v[op] < 0.72, 2, 3)).astype(np.uint8)

    raw_slots = []
    for tr in range(3):
        for tc in range(24):
            raw_slots.append(("L", logo_cidx[tr * 8:(tr + 1) * 8, tc * 8:(tc + 1) * 8]))

    uniq_gfx = []
    gfx_map = {}
    slot_uid = []
    for _, t in raw_slots:
        if not np.any(t):
            slot_uid.append(-1)
            continue
        k = t.tobytes()
        if k not in gfx_map:
            gfx_map[k] = len(uniq_gfx)
            uniq_gfx.append(t.copy())
        slot_uid.append(gfx_map[k])

    max_gfx = 128 - len(ui_tiles)  # 78
    remap = list(range(len(uniq_gfx)))
    active_ids = list(range(len(uniq_gfx)))
    active_vecs = [uniq_gfx[i].astype(np.float32).ravel() for i in active_ids]
    while len(active_ids) > max_gfx:
        best_d = 1e18
        best_ij = (0, 1)
        n_a = len(active_ids)
        for i in range(n_a):
            for j in range(i + 1, n_a):
                d = float(np.sum((active_vecs[i] - active_vecs[j]) ** 2))
                if d < best_d:
                    best_d = d
                    best_ij = (i, j)
        i, j = best_ij
        keep_id, drop_id = active_ids[i], active_ids[j]
        for idx, r in enumerate(remap):
            if r == drop_id:
                remap[idx] = keep_id
        del active_ids[j]
        del active_vecs[j]

    final_id_to_tid = {}
    all_bank384_tiles = list(ui_tiles)
    for aid in active_ids:
        final_id_to_tid[aid] = len(all_bank384_tiles)
        all_bank384_tiles.append(uniq_gfx[aid])
    assert len(all_bank384_tiles) <= 128

    final_tids = [0 if u < 0 else final_id_to_tid[remap[u]] for u in slot_uid]
    logo_tids = final_tids[:72]
    nlg_tids = [0]

    bank384 = bytearray(2048)
    for tid, tile in enumerate(all_bank384_tiles):
        bank384[tid * 16:(tid + 1) * 16] = bcq.encode_nes_tile_pair(tile)
    ui50_bytes = bytes(bank384[:len(ui_tiles) * 16])

    print(
        f"Packed Top UI Bank 384 ($180): {len(ui_tiles)} common + {len(all_bank384_tiles)-len(ui_tiles)} "
        f"HALO/NLG (merged from {len(uniq_gfx)} -> {len(all_bank384_tiles)}/128 tiles)"
    )
    return bytes(bank384), ui50_bytes, {
        "tid_cursor": tid_cursor,
        "tid_hline": tid_hline,
        "tid_panel": tid_panel,
        "tid_box_tl": tid_box_tl,
        "tid_box_tr": tid_box_tr,
        "tid_box_bl": tid_box_bl,
        "tid_box_br": tid_box_br,
        "tid_box_t": tid_box_t,
        "tid_box_b": tid_box_b,
        "tid_box_l": tid_box_l,
        "tid_box_r": tid_box_r,
        "logo_tids": logo_tids,
        "nlg_tids": nlg_tids,
    }


def quantize_band_to_slots(vecs_u8: np.ndarray, centroids_u8: np.ndarray) -> np.ndarray:
    """Nearest-neighbor index [0..len(centroids_u8)-1] under weighted pixel-index L2."""
    u = vecs_u8.astype(np.float32)
    c = centroids_u8.astype(np.float32)
    d = np.sum(u ** 2, axis=1, keepdims=True) + np.sum(c ** 2, axis=1)[None, :] - 2.0 * (u @ c.T)
    return np.argmin(d, axis=1)


def main():
    world_prg = bytearray((DATA_DIR / "world_prg.bin").read_bytes())
    spr_path = DATA_DIR / "sprites_chr.bin"
    sprites_chr = bytearray(spr_path.read_bytes())
    assert len(sprites_chr) == 384 * 2048

    graph = json.loads((BUILD / "bc_graph.json").read_text(encoding="utf-8"))
    n_world = len(graph["frames"])
    MENU_RING_FIRST = max(768, ((n_world + 15) // 16) * 16)
    MENU_RING_COUNT = 24
    assert MENU_RING_FIRST + MENU_RING_COUNT <= 1024

    # Menu Ring PRG frames live in PRG_WORLD banks 86..87 (Battle Creek uses 0..85, bank 88 = CODE2, banks 89..99 = Halo theme!)
    world_prg[86 * 8192:88 * 8192] = b"\xFF" * (2 * 8192)

    # Load 24 Blender ring PNGs -> linear light
    ring_lin = np.zeros((MENU_RING_COUNT, 224, 256, 3), dtype=np.float32)
    for i in range(MENU_RING_COUNT):
        im = Image.open(MENU_DIR / f"ring_{i:02d}.png").convert("RGB")
        assert im.size == (256, 224)
        arr = np.array(im).astype(np.float32) / 255.0
        ring_lin[i] = np.power(arr, 2.2)

    def build_hybrid_earth_lut(p_lin: np.ndarray, lut_n: int = 28):
        """Hybrid LUT for Pal 3 [0=void, 1=ocean $11, 2=land $1A/$19, 3=cloud/rim $31]
        allowing (0,1),(1,3),(0,2),(2,3) transitions without cross-dithering blue/green.
        """
        p_lab = bcq.linear_to_oklab(p_lin)
        coords = np.linspace(0.0, 1.0, lut_n, dtype=np.float32)
        r, g, b = np.meshgrid(coords, coords, coords, indexing="ij")
        C = np.stack([r, g, b], axis=-1).reshape(-1, 3)
        C_lab = bcq.linear_to_oklab(C)
        best_err = np.full(C.shape[0], 1e9, dtype=np.float32)
        best_i = np.zeros(C.shape[0], dtype=np.uint8)
        best_j = np.zeros(C.shape[0], dtype=np.uint8)
        best_aq = np.zeros(C.shape[0], dtype=np.uint8)
        w_lab = np.array([1.0, 2.2, 1.8], dtype=np.float32)
        for i, j, pen_w in ((0, 1, 0.016), (1, 3, 0.016), (0, 2, 0.016), (2, 3, 0.016)):
            pi, pj = p_lin[i], p_lin[j]
            v = pj - pi
            vv = float(np.dot(v, v))
            if vv < 1e-6:
                continue
            t = np.clip(np.dot(C - pi, v) / vv, 0.0, 1.0)
            proj_lab = bcq.linear_to_oklab(pi + t[:, None] * v[None, :])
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

    menu_pal_blend_lin = 0.5 * (bcq.NES_LINEAR[MENU_PAL_A] + bcq.NES_LINEAR[MENU_PAL_B])
    menu_pal_blend_srgb = bcq.linear_to_srgb(menu_pal_blend_lin)

    luts = {
        0: bcq.build_palette_lut(menu_pal_blend_lin[0], lut_n=28),
        3: build_hybrid_earth_lut(menu_pal_blend_lin[3], lut_n=28),
    }
    bayer_full = np.tile(bcq.BAYER_4X4, (224 // 4, 256 // 4))
    w_ok = np.array([1.0, 1.8, 1.8], dtype=np.float32)

    ln = luts[0][0].shape[0]
    q_idx = np.clip((ring_lin * (ln - 1) + 0.5).astype(np.int32), 0, ln - 1)
    tgt_lab_2 = bcq.linear_to_oklab(ring_lin.reshape(MENU_RING_COUNT, 112, 2, 128, 2, 3).mean(axis=(2, 4))) * w_ok
    tgt_lab_1 = bcq.linear_to_oklab(ring_lin) * w_ok

    cand_cidx = {}
    blk_errs = {}
    for k in (0, 3):
        li, lj, laq = luts[k]
        pi = li[q_idx[..., 0], q_idx[..., 1], q_idx[..., 2]]
        pj = lj[q_idx[..., 0], q_idx[..., 1], q_idx[..., 2]]
        aq = laq[q_idx[..., 0], q_idx[..., 1], q_idx[..., 2]]
        cidx = np.where(aq > bayer_full[None, :, :], pj, pi)
        is_void = np.max(ring_lin, axis=3) < 0.025
        cidx = np.where(is_void, 0, cidx)
        cand_cidx[k] = cidx
        rec = menu_pal_blend_lin[k][cidx]
        e2 = np.sum((bcq.linear_to_oklab(rec.reshape(MENU_RING_COUNT, 112, 2, 128, 2, 3).mean(axis=(2, 4))) * w_ok - tgt_lab_2) ** 2, axis=3).reshape(MENU_RING_COUNT, 14, 8, 16, 8).mean(axis=(2, 4))
        e1 = np.sum((bcq.linear_to_oklab(rec) * w_ok - tgt_lab_1) ** 2, axis=3).reshape(MENU_RING_COUNT, 14, 16, 16, 16).mean(axis=(2, 4))
        blk_errs[k] = 0.72 * e2 + 0.28 * e1

    # 16x16 NES Attribute Block palette selection:
    # Pal 0 = Cobalt Space / Threshold / Basis moon; Pal 3 = Hybrid Ocean+Earth+Cloud Halo Ring!
    r_ch, g_ch, b_ch = ring_lin[..., 0], ring_lin[..., 1], ring_lin[..., 2]
    max_ch = np.maximum(np.maximum(r_ch, g_ch), b_ch)
    earth_px = (max_ch > 0.04) & (g_ch > b_ch * 1.06) & (g_ch >= r_ch * 0.96)
    earth_frac = earth_px.reshape(MENU_RING_COUNT, 14, 16, 16, 16).mean(axis=(2, 4))
    use_earth = (earth_frac >= 0.07) & (blk_errs[3] < blk_errs[0] * 1.45)

    blk_pal = np.where(use_earth, np.uint8(3), np.uint8(0))
    px_earth = np.repeat(np.repeat(use_earth, 16, axis=1), 16, axis=2)
    chosen = np.where(px_earth, cand_cidx[3], cand_cidx[0])
    all_tile_idx = chosen.reshape(MENU_RING_COUNT, 28, 8, 32, 8).transpose(0, 1, 3, 2, 4)  # (24, 28, 32, 8, 8)

    # Pack 14x16 block palettes into standard 64-byte NES attribute tables per frame
    attr_64 = np.zeros((MENU_RING_COUNT, 64), dtype=np.uint8)
    for br in range(14):
        ar = br // 2
        qrow = (br & 1) * 2
        for bc in range(16):
            ac = bc // 2
            qcol = bc & 1
            shift = (qrow | qcol) * 2
            attr_64[:, ar * 8 + ac] |= (blk_pal[:, br, bc] & 3) << shift

    # Build Menu CHR Banks 384..433 ($180..$1B1, sprites_chr indices 256..305)
    sprites_chr[256 * 2048:384 * 2048] = b"\x00" * (128 * 2048)
    bank384, ui50_bytes, ui_meta = build_ui_base_and_top_bank()

    def write_chr_bank(abs_bank: int, blob_2kb: bytes):
        idx = abs_bank - 128
        assert 256 <= idx < 384 and len(blob_2kb) == 2048
        sprites_chr[idx * 2048:(idx + 1) * 2048] = blob_2kb

    write_chr_bank(384, bank384)

    frame_nt = np.zeros((MENU_RING_COUNT, 28, 32), dtype=np.uint8)
    top_banks = [bytearray(2048) for _ in range(MENU_RING_COUNT)]
    bot_banks = [bytearray(2048) for _ in range(MENU_RING_COUNT)]

    # Top Ring (rows 0..7): per-frame unique non-zero tiles into Banks 386..409 ($80..$FF, 128 slots)
    max_top_u = 0
    for f in range(MENU_RING_COUNT):
        band = all_tile_idx[f, 0:8, :, :, :].reshape(8 * 32, 64)
        nz_mask = np.any(band, axis=1)
        nz_idx = np.where(nz_mask)[0]
        if len(nz_idx) == 0:
            continue
        t_nz = band[nz_idx]
        t_bytes = np.ascontiguousarray(t_nz).view(np.dtype((np.void, 64))).ravel()
        _, u_first, inv, u_cnt = np.unique(t_bytes, return_index=True, return_inverse=True, return_counts=True)
        u_tiles = t_nz[u_first]
        max_top_u = max(max_top_u, len(u_tiles))
        if len(u_tiles) <= 128:
            cb = u_tiles
            tid_map = inv
        else:
            ord_u = np.argsort(-u_cnt)
            cb = u_tiles[ord_u[:128]]
            tid_map = quantize_band_to_slots(u_tiles, cb)[inv]
        for s_i, tile in enumerate(cb):
            top_banks[f][s_i * 16:(s_i + 1) * 16] = bcq.encode_nes_tile_pair(tile)
        nt_flat = np.zeros(8 * 32, dtype=np.uint8)
        nt_flat[nz_idx] = 128 + tid_map.astype(np.uint8)
        frame_nt[f, 0:8, :] = nt_flat.reshape(8, 32)
        write_chr_bank(386 + f, bytes(top_banks[f]))

    # Bottom Ring (rows 8..27): shared UI/ring tiles in Bank 385 + 128 per-frame ($80..$FF in 410..433)
    n_common = len(ui50_bytes) // 16
    n_bot_shared = 128 - n_common
    bot_all = all_tile_idx[:, 8:28, :, :, :].reshape(MENU_RING_COUNT * 20 * 32, 64)
    bot_nz_mask = np.any(bot_all, axis=1)
    bot_nz = bot_all[bot_nz_mask]
    bot_bytes = np.ascontiguousarray(bot_nz).view(np.dtype((np.void, 64))).ravel()
    b_uniq_v, b_first, _, b_cnt = np.unique(bot_bytes, return_index=True, return_inverse=True, return_counts=True)
    b_ord = np.argsort(-b_cnt)
    shared_78 = bot_nz[b_first][b_ord[:n_bot_shared]]
    shared_map = {shared_78[i].tobytes(): n_common + i for i in range(len(shared_78))}

    bank385 = bytearray(2048)
    bank385[:len(ui50_bytes)] = ui50_bytes
    for i, tile in enumerate(shared_78):
        bank385[(n_common + i) * 16:(n_common + i + 1) * 16] = bcq.encode_nes_tile_pair(tile)
    write_chr_bank(385, bytes(bank385))

    max_bot_u = 0
    for f in range(MENU_RING_COUNT):
        band = all_tile_idx[f, 8:28, :, :, :].reshape(20 * 32, 64)
        nt_flat = np.zeros(20 * 32, dtype=np.uint8)
        rem_idx = []
        rem_tiles = []
        for pos in range(20 * 32):
            tile = band[pos]
            if not np.any(tile):
                continue
            kb = tile.tobytes()
            if kb in shared_map:
                nt_flat[pos] = shared_map[kb]
            else:
                rem_idx.append(pos)
                rem_tiles.append(tile)
        if rem_tiles:
            t_nz = np.array(rem_tiles, dtype=np.uint8)
            t_bytes = np.ascontiguousarray(t_nz).view(np.dtype((np.void, 64))).ravel()
            _, u_first, inv, u_cnt = np.unique(t_bytes, return_index=True, return_inverse=True, return_counts=True)
            u_tiles = t_nz[u_first]
            max_bot_u = max(max_bot_u, len(u_tiles))
            if len(u_tiles) <= 128:
                cb = u_tiles
                tid_map = inv
            else:
                ord_u = np.argsort(-u_cnt)
                cb = u_tiles[ord_u[:128]]
                tid_map = quantize_band_to_slots(u_tiles, cb)[inv]
            for s_i, tile in enumerate(cb):
                bot_banks[f][s_i * 16:(s_i + 1) * 16] = bcq.encode_nes_tile_pair(tile)
            nt_flat[np.array(rem_idx, dtype=np.int32)] = 128 + tid_map.astype(np.uint8)
        frame_nt[f, 8:28, :] = nt_flat.reshape(20, 32)
        write_chr_bank(410 + f, bytes(bot_banks[f]))

    print(
        f"Menu 2KB CHR packed into 384..433 (50 banks): max top unique={max_top_u}/128, "
        f"bottom unique beyond 78 shared={max_bot_u}/128"
    )
    spr_path.write_bytes(bytes(sprites_chr))

    # Compress all 24 Ring frames -> PRG_WORLD banks 86..87 (FIDs 768..791)
    comp_blobs = []
    zeros_832 = bytes(832)
    for i in range(MENU_RING_COUNT):
        pass1 = attr_64[i].tobytes() + zeros_832
        c = bcq.compress_rle_lz(frame_nt[i].reshape(896).tobytes()) + bcq.compress_rle_lz(pass1)
        comp_blobs.append(c)

    cur_b = 86
    cur_off = 0
    for i, c in enumerate(comp_blobs):
        if cur_off + len(c) > 8192:
            cur_b += 1
            cur_off = 0
        assert cur_b <= 87, f"Menu Ring frames overflowed PRG_WORLD banks 86..87 at frame {i}!"
        world_prg[cur_b * 8192 + cur_off:cur_b * 8192 + cur_off + len(c)] = c
        src_addr = 0x8000 + cur_off
        fid = MENU_RING_FIRST + i
        dir_off = fid * 8
        world_prg[dir_off + 0] = cur_b
        world_prg[dir_off + 1] = src_addr & 0xFF
        world_prg[dir_off + 2] = (src_addr >> 8) & 0xFF
        world_prg[dir_off + 3:dir_off + 8] = b"\x00\x00\x00\x00\x00"
        cur_off += len(c)

    (DATA_DIR / "world_prg.bin").write_bytes(bytes(world_prg))
    tot_ring_kb = sum(len(c) for c in comp_blobs) / 1024.0
    print(f"Packed {MENU_RING_COUNT} 3D Halo Ring frames ({tot_ring_kb:.1f} KB) into PRG_WORLD banks 86..{cur_b} (FIDs {MENU_RING_FIRST}..{MENU_RING_FIRST+MENU_RING_COUNT-1})")

    id_lines = [
        "; Auto-generated by tools/bc_menu_pack.py (Standard MMC5 2KB CHR Mode)",
        f"MENU_TILE_CUR    = ${ui_meta['tid_cursor']:02X}",
        f"MENU_TILE_HLINE  = ${ui_meta['tid_hline']:02X}",
        f"MENU_TILE_PANEL  = ${ui_meta['tid_panel']:02X}",
        f"MENU_TILE_BOX_TL = ${ui_meta['tid_box_tl']:02X}",
        f"MENU_TILE_BOX_TR = ${ui_meta['tid_box_tr']:02X}",
        f"MENU_TILE_BOX_BL = ${ui_meta['tid_box_bl']:02X}",
        f"MENU_TILE_BOX_BR = ${ui_meta['tid_box_br']:02X}",
        f"MENU_TILE_BOX_T  = ${ui_meta['tid_box_t']:02X}",
        f"MENU_TILE_BOX_B  = ${ui_meta['tid_box_b']:02X}",
        f"MENU_TILE_BOX_L  = ${ui_meta['tid_box_l']:02X}",
        f"MENU_TILE_BOX_R  = ${ui_meta['tid_box_r']:02X}",
        "MENU_TOP_UI_LO   = $80",
        "MENU_BOT_UI_LO   = $81",
        "MENU_TOP_RING_LO = $82",
        "MENU_BOT_RING_LO = $9A",
    ]
    (DATA_DIR / "menu_tile_ids.inc").write_text("\n".join(id_lines) + "\n", encoding="utf-8")

    lines = [
        "; Auto-generated by tools/bc_menu_pack.py (Classic 2001 Xbox Halo Menu + 3D Ring Meta)",
        f"MENU_RING_FIRST = {MENU_RING_FIRST}",
        f"MENU_RING_COUNT = {MENU_RING_COUNT}",
    ] + id_lines[1:]
    bcq.emit_asm_byte_table(lines, "menu_bg_pal_a", MENU_PAL_A.ravel().tolist())
    bcq.emit_asm_byte_table(lines, "menu_bg_pal_b", MENU_PAL_B.ravel().tolist())
    bcq.emit_asm_byte_table(lines, "menu_spr_pal_a", MENU_SPR_A.ravel().tolist())
    bcq.emit_asm_byte_table(lines, "menu_spr_pal_b", MENU_SPR_B.ravel().tolist())
    bcq.emit_asm_byte_table(lines, "menu_logo_tids", ui_meta["logo_tids"])
    bcq.emit_asm_byte_table(lines, "menu_nlg_tids", ui_meta["nlg_tids"])
    ascii_tbl = [ui_meta["tid_panel"] if c == 32 else CHAR_TO_TID.get(chr(c), 0) for c in range(32, 96)]
    bcq.emit_asm_byte_table(lines, "menu_ascii_tids", ascii_tbl)
    (DATA_DIR / "menu_meta.inc").write_text("\n".join(lines) + "\n", encoding="utf-8")

    # Export wip_07_menu_ring_exgrafix.jpg showing hardware-decoded 2KB+16x16 Ring + 16x16-aligned Menu
    def decode_chr(bank_blob: bytes, tid: int) -> np.ndarray:
        raw16 = bank_blob[tid * 16:tid * 16 + 16]
        p0 = np.frombuffer(raw16, dtype=np.uint8, count=8, offset=0)
        p1 = np.frombuffer(raw16, dtype=np.uint8, count=8, offset=8)
        return np.unpackbits(p0[:, None], axis=1) | (np.unpackbits(p1[:, None], axis=1) << 1)

    sheet = Image.new("RGB", (256 * 2, 224 * 2), (0, 0, 0))
    for k, fi in enumerate((0, 6, 12, 18)):
        nt = frame_nt[fi].copy()
        at = attr_64[fi].copy()

        def set_cell(rr: int, cc: int, tid: int, pal_u: int):
            nt[rr, cc] = tid
            ai = (rr // 4) * 8 + (cc // 4)
            sh = ((rr & 2) | ((cc >> 1) & 1)) * 2
            at[ai] = (int(at[ai]) & ~(3 << sh)) | ((pal_u & 3) << sh)

        def draw_str(rr: int, c0: int, s: str, pal_u: int):
            for ci, ch in enumerate(s):
                tid = ui_meta["tid_cursor"] if ch == ">" else (ui_meta["tid_panel"] if ch == " " else CHAR_TO_TID.get(ch, 0))
                set_cell(rr, c0 + ci, tid, pal_u)

        if k in (1, 2, 3):
            for tr in range(3):
                for tc in range(24):
                    tid = ui_meta["logo_tids"][tr * 24 + tc]
                    if tid != 0:
                        set_cell(0 + tr, 4 + tc, tid, 2)
            draw_str(3, 7, "  COMBAT EVOLVED  ", 2)
            draw_str(4, 7, "- NES LIGHT GUN -", 2)
            # Chamfered Xbox Blue Box at exact 16x16 aligned cols 4..23, rows 8..21 (ZERO row 6 bleed!)
            set_cell(8, 4, ui_meta["tid_box_tl"], 2)
            set_cell(8, 23, ui_meta["tid_box_tr"], 2)
            set_cell(21, 4, ui_meta["tid_box_bl"], 1)
            set_cell(21, 23, ui_meta["tid_box_br"], 1)
            for cc in range(5, 23):
                set_cell(21, cc, ui_meta["tid_box_b"], 1)
                set_cell(9, cc, ui_meta["tid_hline"], 2)
            for rr in range(9, 21):
                set_cell(rr, 4, ui_meta["tid_box_l"], 2 if rr == 9 else 1)
                set_cell(rr, 23, ui_meta["tid_box_r"], 2 if rr == 9 else 1)
                if rr != 9:
                    for cc in range(5, 23):
                        set_cell(rr, cc, ui_meta["tid_panel"], 1)
            hdr = "MAIN MENU         " if k == 1 else ("MULTIPLAYER       " if k == 2 else "SELECT LEVEL      ")
            draw_str(8, 5, hdr, 2)
            menu_rows = (
                [("CAMPAIGN", 0, False), ("MULTIPLAYER", 2, True), ("SETTINGS", 1, False), ("PROFILES", 0, False), ("CREDITS", 0, False)]
                if k == 1 else
                [("1P VS 3 BOTS", 2, True), ("SPLIT SCREEN", 0, False), ("SYSTEM LINK", 0, False), ("EDIT GAMETYPES", 0, False)]
                if k == 2 else
                [("BATTLE CREEK", 2, True), ("BLOOD GULCH", 0, False), ("HANG EM HIGH", 0, False), ("CHIRON TL-34", 0, False), ("DAMNATION", 0, False)]
            )
            for mi, (label, pal_u, sel) in enumerate(menu_rows):
                rr = 10 + mi * 2
                draw_str(rr, 5, ">" if sel else " ", 2 if sel else 1)
                draw_str(rr, 6, f"{label:<16s}"[:16], pal_u)

        img_arr = np.zeros((224, 256, 3), dtype=np.uint8)
        for rr in range(28):
            ui_bk = bank384 if rr < 8 else bank385
            ring_bk = top_banks[fi] if rr < 8 else bot_banks[fi]
            for cc in range(32):
                tid = int(nt[rr, cc])
                ai = (rr // 4) * 8 + (cc // 4)
                sh = ((rr & 2) | ((cc >> 1) & 1)) * 2
                pal_k = (int(at[ai]) >> sh) & 3
                if tid < 128:
                    cidx = decode_chr(ui_bk, tid)
                else:
                    cidx = decode_chr(ring_bk, tid - 128)
                img_arr[rr * 8:(rr + 1) * 8, cc * 8:(cc + 1) * 8] = menu_pal_blend_srgb[pal_k][cidx]
        sheet.paste(Image.fromarray(img_arr), ((k % 2) * 256, (k // 2) * 224))

    sheet_43 = sheet.resize((896, 672), Image.Resampling.NEAREST)
    p_m = MOBILE_DIR / "wip_07_menu_ring_exgrafix.jpg"
    sheet_43.save(p_m, "JPEG", quality=92, progressive=False, subsampling=0)
    if ART_MOBILE.resolve() != MOBILE_DIR.resolve():
        shutil.copy2(p_m, ART_MOBILE / "wip_07_menu_ring_exgrafix.jpg")
    print(f"Saved {p_m} + Standard 2KB Menu assets!")


if __name__ == "__main__":
    main()
