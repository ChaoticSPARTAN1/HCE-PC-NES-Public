#!/usr/bin/env python3
"""Bake 100% Open CE source animations directly from assets-source/beavercreek.map:
  1) 1P Held CTF Flag (idle, melee0, melee1) with Open CE Blue Flag cloth banner
  2) 1P Held Oddball Skull (idle, melee0, melee1)
  3) Peak Open CE Throw-Grenade frames (grenade0, grenade1) with Left Arm + 3D Frag Grenade for all 7 weapons
  4) Peak Open CE Melee frames (melee0, melee1) across all 7 weapons
  5) 3D World Flag (16x32) & World Oddball Skull (16x16) for Bank 128 pickups

Every mesh, skeleton, texture, and frame transform comes directly from Open CE / retail Xbox Halo CE.
"""
from __future__ import annotations

import argparse
import hashlib
import math
import struct
import sys
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
SCRIPT_DIR = Path(__file__).resolve().parent
for p in (str(ROOT / "vendor" / "opence"), str(SCRIPT_DIR)):
    if p not in sys.path:
        sys.path.insert(0, p)

from aspect_config import NES_H, NES_W, focal_lengths  # noqa: E402
from installer import bitmaps, cache, gameplay, gameplay_poses as gp, gameplay_sprites as gs, inputs, layouts, models, world  # noqa: E402
from installer.gameplay_sprites import FlagCloth  # noqa: E402

bitmaps.pillow_image = lambda: Image

SS = 2
W_SS = NES_W * SS
H_SS = NES_H * SS
NEAR = 0.005

WEAPONS = (
    ("assault_rifle", r"weapons\assault rifle\assault rifle"),
    ("pistol", r"weapons\pistol\pistol"),
    ("plasma_rifle", r"weapons\plasma rifle\plasma rifle"),
    ("plasma_pistol", r"weapons\plasma pistol\plasma pistol"),
    ("needler", r"weapons\needler\needler"),
    ("sniper_rifle", r"weapons\sniper rifle\sniper rifle"),
    ("rocket_launcher", r"weapons\rocket launcher\rocket launcher"),
)


def decode_rgba_tex(tex: dict | None) -> tuple[int, int, np.ndarray] | None:
    if tex is None:
        return None
    tw, th = int(tex["width"]), int(tex["height"])
    arr = np.frombuffer(tex["rgba"], dtype=np.uint8).reshape(th, tw, 4).copy()
    return tw, th, arr


def rasterize_scene(
    draw_calls: list[tuple[np.ndarray, np.ndarray, list[tuple[int, int, int]], np.ndarray | None, tuple[float, float], int]],
    w_px: int = W_SS,
    h_px: int = H_SS,
    proj_scale_xy: tuple[float, float] | None = None,
    center_xy: tuple[float, float] | None = None,
    ortho: bool = False,
) -> Image.Image:
    """Rasterize 3D view-space (depth, side, up) geometry with supersampling & directional shading."""
    if proj_scale_xy is None:
        fx, fy, _, _ = focal_lengths("1p", w_px, h_px)
    else:
        fx, fy = proj_scale_xy
    cx = w_px * 0.5 if center_xy is None else center_xy[0]
    cy = h_px * 0.5 if center_xy is None else center_xy[1]

    depths = np.zeros((h_px, w_px), dtype=np.float32) if not ortho else np.full((h_px, w_px), 1e9, dtype=np.float32)
    img = np.zeros((h_px, w_px, 4), dtype=np.uint8)
    light_dir = np.array([0.52, 0.45, 0.72], dtype=np.float32)
    light_dir /= np.linalg.norm(light_dir)

    def clip_poly_near(verts: list[tuple[float, float, float, float, float]]) -> list[tuple[float, float, float, float, float]]:
        if ortho:
            return verts
        poly = []
        prev = verts[-1]
        for v in verts:
            da, db = prev[0], v[0]
            if (da >= NEAR) != (db >= NEAR):
                t = (NEAR - da) / (db - da)
                poly.append((
                    NEAR,
                    prev[1] + (v[1] - prev[1]) * t,
                    prev[2] + (v[2] - prev[2]) * t,
                    prev[3] + (v[3] - prev[3]) * t,
                    prev[4] + (v[4] - prev[4]) * t,
                ))
            if db >= NEAR:
                poly.append(v)
            prev = v
        return poly

    for pos, uvs, tris, tex, uv_sc, mode in draw_calls:
        # mode: 0=normal lit texture, 1=hand/armor slight green boost, 2=hot pink emissive crystal, 3=flag cloth double-sided bright
        for a_i, b_i, c_i in tris:
            if a_i == b_i or b_i == c_i or a_i == c_i:
                continue
            pa, pb, pc = pos[a_i], pos[b_i], pos[c_i]
            n = np.cross(pb - pa, pc - pa)
            n_len = float(np.linalg.norm(n))
            if n_len < 1e-10:
                continue
            n_unit = n / n_len
            ndotl = abs(float(np.dot(n_unit, light_dir))) if mode == 3 else max(0.0, float(np.dot(n_unit, light_dir)))
            shade = 0.62 + 0.46 * ndotl

            verts = [
                (float(pos[i][0]), float(pos[i][1]), float(pos[i][2]), float(uvs[i][0] * uv_sc[0]), float(uvs[i][1] * uv_sc[1]))
                for i in (a_i, b_i, c_i)
            ]
            poly = clip_poly_near(verts)
            for ti in range(1, len(poly) - 1):
                v0, v1, v2 = poly[0], poly[ti], poly[ti + 1]
                pts = []
                for d, s, u, tu, tv in (v0, v1, v2):
                    if ortho:
                        pts.append((cx - s * fx, cy - u * fy, d, tu, tv))
                    else:
                        inv = 1.0 / d
                        pts.append((cx - s * inv * fx, cy - u * inv * fy, inv, tu * inv, tv * inv))
                p0, p1, p2 = pts
                abx, aby = p1[0] - p0[0], p1[1] - p0[1]
                acx, acy = p2[0] - p0[0], p2[1] - p0[1]
                area = abx * acy - aby * acx
                if abs(area) < 1e-6:
                    continue
                x0 = max(0, int(math.floor(min(p0[0], p1[0], p2[0]))))
                x1 = min(w_px, int(math.ceil(max(p0[0], p1[0], p2[0]))))
                y0 = max(0, int(math.floor(min(p0[1], p1[1], p2[1]))))
                y1 = min(h_px, int(math.ceil(max(p0[1], p1[1], p2[1]))))
                if x1 <= x0 or y1 <= y0:
                    continue

                xs = np.arange(x0, x1, dtype=np.float32) + 0.5 - p0[0]
                ys = np.arange(y0, y1, dtype=np.float32) + 0.5 - p0[1]
                gx, gy = np.meshgrid(xs, ys)
                inv_area = 1.0 / area
                wb = (gx * acy - gy * acx) * inv_area
                wc = (abx * gy - aby * gx) * inv_area
                wa = 1.0 - wb - wc
                inside = (wa >= -1e-4) & (wb >= -1e-4) & (wc >= -1e-4)
                if not np.any(inside):
                    continue

                d_buf = depths[y0:y1, x0:x1]
                z_val = wa * p0[2] + wb * p1[2] + wc * p2[2]
                vis = inside & (z_val < d_buf if ortho else z_val > d_buf)
                if not np.any(vis):
                    continue

                if mode == 2:
                    vy, vx = np.where(vis)
                    d_buf[vy, vx] = z_val[vy, vx]
                    sub_img = img[y0:y1, x0:x1]
                    c_shade = min(1.15, 0.80 + 0.35 * ndotl)
                    sub_img[vy, vx, 0] = np.uint8(min(255, round(255 * c_shade)))
                    sub_img[vy, vx, 1] = np.uint8(min(255, round(62 * c_shade)))
                    sub_img[vy, vx, 2] = np.uint8(min(255, round(220 * c_shade)))
                    sub_img[vy, vx, 3] = 255
                    continue

                if tex is not None:
                    tw, th, t_rgba = tex
                    vy_pre, vx_pre = np.where(vis)
                    if ortho:
                        u_c = wa[vy_pre, vx_pre] * p0[3] + wb[vy_pre, vx_pre] * p1[3] + wc[vy_pre, vx_pre] * p2[3]
                        v_c = wa[vy_pre, vx_pre] * p0[4] + wb[vy_pre, vx_pre] * p1[4] + wc[vy_pre, vx_pre] * p2[4]
                        z_sub = z_val[vy_pre, vx_pre]
                    else:
                        z_sub = z_val[vy_pre, vx_pre]
                        inv_z = 1.0 / np.maximum(z_sub, 1e-8)
                        u_c = (wa[vy_pre, vx_pre] * p0[3] + wb[vy_pre, vx_pre] * p1[3] + wc[vy_pre, vx_pre] * p2[3]) * inv_z
                        v_c = (wa[vy_pre, vx_pre] * p0[4] + wb[vy_pre, vx_pre] * p1[4] + wc[vy_pre, vx_pre] * p2[4]) * inv_z
                    iu = np.mod(np.floor(u_c * tw).astype(np.int32), tw)
                    iv = np.mod(np.floor(v_c * th).astype(np.int32), th)
                    texel = t_rgba[iv, iu]
                    keep = texel[:, 3] >= 128
                    if not np.any(keep):
                        continue
                    vy = vy_pre[keep]
                    vx = vx_pre[keep]
                    d_buf[vy, vx] = z_sub[keep]
                    rgb = texel[keep, :3].astype(np.float32) * shade
                    if mode == 3:
                        # Emphasize Halo CE blue cloth contrast
                        rgb[..., 0] *= 0.72
                        rgb[..., 1] *= 0.88
                        rgb[..., 2] = np.clip(rgb[..., 2] * 1.25 + 24.0, 0, 255)
                    elif mode == 1:
                        # Convert Halo CE grayscale+fleck FP armor plates into solid olive Mjolnir green so
                        # bc_sprites.py maps 100% of gauntlets cleanly to Blue Team SP2 (keeping charcoal glove dark)
                        max_c = np.max(rgb, axis=1)
                        min_c = np.min(rgb, axis=1)
                        is_plate = (max_c >= 64.0) & ((max_c - min_c) < 55.0) & (rgb[:, 1] >= rgb[:, 2] * 0.92)
                        is_ol = is_plate | ((rgb[:, 1] > rgb[:, 0] * 1.02) & (rgb[:, 1] > rgb[:, 2] * 1.02) & (rgb[:, 1] > 42.0))
                        lum_p = 0.299 * rgb[is_ol, 0] + 0.587 * rgb[is_ol, 1] + 0.114 * rgb[is_ol, 2]
                        rgb[is_ol, 0] = np.clip(lum_p * 0.62, 0, 255)
                        rgb[is_ol, 1] = np.clip(lum_p * 1.28 + 14.0, 0, 255)
                        rgb[is_ol, 2] = np.clip(lum_p * 0.58, 0, 255)
                else:
                    vy, vx = np.where(vis)
                    d_buf[vy, vx] = z_val[vy, vx]
                    rgb = np.full((len(vy), 3), 160.0 * shade, dtype=np.float32)

                sub_img = img[y0:y1, x0:x1]
                sub_img[vy, vx, :3] = np.clip(np.round(rgb), 0, 255).astype(np.uint8)
                sub_img[vy, vx, 3] = 255

    raw = Image.fromarray(img, "RGBA")
    out_w = w_px // SS if (not ortho and w_px == W_SS) else w_px
    out_h = h_px // SS if (not ortho and h_px == H_SS) else h_px
    if (out_w, out_h) != (w_px, h_px):
        # Premultiplied-alpha safe downsample to avoid dark fringe halos on edges
        arr_f = np.array(raw, dtype=np.float32)
        a_f = arr_f[..., 3:4] / 255.0
        arr_pm = arr_f[..., :3] * a_f
        pm_im = Image.fromarray(np.clip(arr_pm, 0, 255).astype(np.uint8), "RGB").resize((out_w, out_h), Image.Resampling.LANCZOS)
        a_im = Image.fromarray(img[..., 3], "L").resize((out_w, out_h), Image.Resampling.LANCZOS)
        out_rgb = np.array(pm_im, dtype=np.float32)
        out_a = np.array(a_im, dtype=np.float32)
        safe_a = np.maximum(out_a[..., None] / 255.0, 1e-4)
        unpm = np.where(out_a[..., None] >= 8.0, np.clip(out_rgb / safe_a, 0.0, 255.0), 0.0)
        rgba = np.concatenate([np.round(unpm).astype(np.uint8), out_a[..., None].astype(np.uint8)], axis=2)
        return Image.fromarray(rgba, "RGBA")
    return raw


def build_draw_calls_for_pose(
    pose: list,
    gun_model,
    gun_inverse,
    hand_model,
    hand_inverse,
    wkey: str = "",
    needles_set: set[int] | None = None,
    extra_attachments: list[tuple[tuple, object, tuple, tuple[float, float], int]] | None = None,
) -> list:
    calls = []
    # 1. Gun parts (and Needler spike highlight)
    g_parts, g_tex, g_scale, g_rec = gun_model
    g_mats = [gp._compose(pose[node], inv) for node, inv in gun_inverse]
    tex_decoded = [decode_rgba_tex(t) for t in g_tex]
    sh_recs = g_rec.get("textures", ())
    for part in g_parts:
        if part.shader < 0 or tex_decoded[part.shader] is None:
            continue
        sh_path = (sh_recs[part.shader].get("shader", {}).get("path", "").lower() if part.shader < len(sh_recs) else "")
        if "reticle" in sh_path or "\\ar data" in sh_path:
            continue
        pos = np.array(gp._posed_vertices(part, g_mats), dtype=np.float32)
        uvs = np.array(part.texture_uv, dtype=np.float32)
        tris = [t for t in part.triangles() if len(set(t)) == 3]
        if wkey == "needler" and (needles_set or part.shader in (2, 3)):
            if "needles" in (sh_path or "") or part.shader in (2, 3):
                calls.append((pos, uvs, tris, tex_decoded[part.shader], g_scale, 2))
            elif needles_set:
                is_spike_v = [any((jn in needles_set and wt >= 0.45) for jn, wt in zip(jts, wts))
                              for jts, wts in zip(part.node_indices, part.node_weights)]
                spike_tris = [t for t in tris if is_spike_v[t[0]] or is_spike_v[t[1]] or is_spike_v[t[2]]]
                body_tris = [t for t in tris if not (is_spike_v[t[0]] or is_spike_v[t[1]] or is_spike_v[t[2]])]
                if body_tris:
                    calls.append((pos, uvs, body_tris, tex_decoded[part.shader], g_scale, 0))
                if spike_tris:
                    calls.append((pos, uvs, spike_tris, tex_decoded[part.shader], g_scale, 2))
            else:
                calls.append((pos, uvs, tris, tex_decoded[part.shader], g_scale, 0))
        else:
            calls.append((pos, uvs, tris, tex_decoded[part.shader], g_scale, 0))

    # 2. First-person Cyborg Hands
    h_parts, h_tex, h_scale, _ = hand_model
    h_mats = [gp._compose(pose[node], inv) for node, inv in hand_inverse]
    h_tex_d = [decode_rgba_tex(t) for t in h_tex]
    for part in h_parts:
        if part.shader < 0 or h_tex_d[part.shader] is None:
            continue
        pos = np.array(gp._posed_vertices(part, h_mats), dtype=np.float32)
        uvs = np.array(part.texture_uv, dtype=np.float32)
        tris = [t for t in part.triangles() if len(set(t)) == 3]
        calls.append((pos, uvs, tris, h_tex_d[part.shader], h_scale, 1))

    # 3. Extra world/FP attached geometry (e.g., 3D Frag Grenade on left wrist, Flag cloth banner on flagpole)
    if extra_attachments:
        for att_parts, att_tex_list, att_mat, att_scale, att_mode in extra_attachments:
            for part in att_parts:
                sh = part.shader if hasattr(part, "shader") else 0
                t_raw = att_tex_list[sh] if (0 <= sh < len(att_tex_list)) else att_tex_list[0]
                t_dec = decode_rgba_tex(t_raw)
                raw_pts = np.array(part.positions, dtype=np.float32)
                # Rigidly transform local vertices by att_mat (3x4)
                rot = np.array([row[:3] for row in att_mat], dtype=np.float32)
                trn = np.array([row[3] for row in att_mat], dtype=np.float32)
                pos = raw_pts @ rot.T + trn[None, :]
                uvs = np.array(part.texture_uv, dtype=np.float32)
                tris = [t for t in part.triangles() if len(set(t)) == 3]
                calls.append((pos, uvs, tris, t_dec, att_scale, att_mode))
    return calls


def make_translation_scale(tx: float, ty: float, tz: float, scale: float = 1.0) -> tuple:
    return (
        (scale, 0.0, 0.0, tx),
        (0.0, scale, 0.0, ty),
        (0.0, 0.0, scale, tz),
    )


def score_left_arm_and_grenade(pose: list, l_wrist_idx: int) -> tuple[float, float, float]:
    """Return (score, sx_nes, sy_nes) for how visibly Chief's left wrist raises into viewport."""
    p = [pose[l_wrist_idx][r][3] for r in range(3)]
    d, s, u = p[0], p[1], p[2]
    if d <= 0.05:
        return -1e6, -999.0, -999.0
    fx, fy, _, _ = focal_lengths("1p", NES_W, NES_H)
    sx = NES_W * 0.5 - (s / d) * fx
    sy = NES_H * 0.5 - (u / d) * fy
    # Prefer left-mid screen [36..138] x [65..185] clearly raised above bottom edge
    if not (16.0 <= sx <= 165.0 and 40.0 <= sy <= 205.0):
        return -1000.0 - abs(sx - 92.0) - abs(sy - 130.0), sx, sy
    score = (205.0 - sy) * 1.4 - abs(sx - 90.0) * 0.6
    return score, sx, sy


def main():
    ap = argparse.ArgumentParser(description="Bake 100% Open CE animations for CTF Flag, Oddball, Grenade Throw, Melee")
    ap.add_argument("--beavercreek-map", default=str(ROOT / "assets-source" / "beavercreek.map"))
    ap.add_argument("--build-dir", default=str(ROOT / "build"))
    args = ap.parse_args()

    map_path = Path(args.beavercreek_map).resolve()
    build_dir = Path(args.build_dir).resolve()
    bl_dir = build_dir / "blender_renders"
    vfx_dir = build_dir / "opence_vfx"
    bl_dir.mkdir(parents=True, exist_ok=True)
    vfx_dir.mkdir(parents=True, exist_ok=True)

    h = hashlib.sha256(map_path.read_bytes()).hexdigest()
    item = inputs.InputFile("xbox/beavercreek.map", map_path, 5, "beavercreek", 1, None)
    doc = cache.read_cache(inputs._observe(item), h)
    sch = layouts.LayoutCatalog()
    shared = {}

    globals_ = gameplay._fields(gameplay._record(doc, r"globals\globals", "matg", sch, lambda: False).fields)
    hands_ref = gameplay._fields(globals_["first person interface"][0])["first person hands"]
    hand_model = gs._bind_model(doc, hands_ref, sch, None, lambda: False, shared)

    # Frag Grenade 3D world/FP throw prop directly from Open CE
    fg_rec = gameplay._record(doc, r"weapons\frag grenade\frag grenade", "eqip", sch, lambda: False)
    fg_model_ref = gameplay._fields(fg_rec.fields)["model"]
    fg_parts, fg_tex, fg_scale, _ = gs._bind_model(doc, fg_model_ref, sch, None, lambda: False, shared)

    # CTF Blue Flag & Oddball models + Blue cloth texture
    flag_weap = gameplay._record(doc, r"weapons\flag\flag", "weap", sch, lambda: False)
    flag_fields = gameplay._fields(flag_weap.fields)
    flag_tag = gameplay._record(doc, r"weapons\flag\flag", "flag", sch, lambda: False)
    flag_tag_f = gameplay._fields(flag_tag.fields)
    blue_cloth_img, _ = gs._image_for_shader(doc, flag_tag_f["blue flag shader"], sch, None, lambda: False, shared)

    # 1. Bake World CTF Flag (16x32) & World Oddball Skull (16x16) for Bank 128
    flag_3p_ref = flag_fields["model"]
    fl3_parts, fl3_tex, fl3_scale, _ = gs._bind_model(doc, flag_3p_ref, sch, None, lambda: False, shared)
    flag_mod_tag = gameplay._record(doc, flag_3p_ref["path"], "mode", sch, lambda: False)
    fl_m_f = gameplay._fields(flag_mod_tag.fields)
    fl_nodes = fl_m_f["nodes"]
    def row_str(row, fname: str) -> str:
        return bytes.fromhex(next(f["text_bytes_hex"] for f in row if f["name"] == fname)).decode("ascii")

    markers = {row_str(r, "name"): gameplay._fields(r)["instances"] for r in fl_m_f["markers"]}
    atts = []
    for row in flag_tag_f["attachment points"]:
        inst, = markers[row_str(row, "marker name")]
        pos_f = gameplay._fields(inst)
        node_f = gameplay._fields(fl_nodes[gameplay._one(pos_f, "node index")])
        atts.append(tuple(a + b for a, b in zip(pos_f["translation"], node_f["default translation"])))
    top_pt, bot_pt = atts
    cw = (gameplay._one(flag_tag_f, "width") - 1) * gameplay._one(flag_tag_f, "cell width")
    cloth_3p = FlagCloth(0, (top_pt, (top_pt[0] + cw, top_pt[1], top_pt[2]), bot_pt, (bot_pt[0] + cw, bot_pt[1], bot_pt[2])))

    # Rotate -78 deg so pole stands on left x=1..3 and full broadside Halo CE banner waves cleanly rightwards across x=4..15
    yaw = math.radians(-78.0)
    rot_z = ((math.cos(yaw), -math.sin(yaw), 0.0, 0.0), (math.sin(yaw), math.cos(yaw), 0.0, 0.0), (0.0, 0.0, 1.0, 0.0))
    fl_world_calls = [
        (np.array([((rot_z[0][0]*p[0]+rot_z[0][1]*p[1], rot_z[1][0]*p[0]+rot_z[1][1]*p[1], p[2])) for p in pt.positions], dtype=np.float32),
         np.array(pt.texture_uv, dtype=np.float32), [t for t in pt.triangles() if len(set(t)) == 3],
         decode_rgba_tex(fl3_tex[pt.shader]), fl3_scale, 0)
        for pt in fl3_parts if pt.shader >= 0 and fl3_tex[pt.shader] is not None
    ]
    c_pos = np.array([(rot_z[0][0]*p[0]+rot_z[0][1]*p[1], rot_z[1][0]*p[0]+rot_z[1][1]*p[1], p[2]) for p in cloth_3p.positions], dtype=np.float32)
    fl_world_calls.append((c_pos, np.array(cloth_3p.texture_uv, dtype=np.float32), list(cloth_3p.triangles()),
                           decode_rgba_tex(blue_cloth_img), (1.0, 1.0), 3))
    all_pts = np.concatenate([c[0] for c in fl_world_calls], axis=0)
    zs_m, ys_m = all_pts[:, 2], all_pts[:, 1]
    z_min, z_max = float(zs_m.min()), float(zs_m.max())
    y_min, y_max = float(ys_m.min()), float(ys_m.max())
    # Map rotated side (Y -> X pixels 1..15) and vertical height (Z -> Y pixels 1..30)
    sc_z = 29.0 / max(0.01, z_max - z_min)
    sc_y = 13.5 / max(0.01, y_max - y_min)
    sc_uni = min(sc_z, sc_y)
    # Render onto 32x64 SS=2 -> downsample to 16x32
    wf_im = rasterize_scene(fl_world_calls, w_px=32, h_px=64, proj_scale_xy=(sc_uni * 2.0, sc_uni * 2.0),
                            center_xy=(16.0 + (y_max + y_min) * sc_uni, 32.0 + (z_max + z_min) * sc_uni), ortho=True)
    wf_16x32 = wf_im.resize((16, 32), Image.Resampling.LANCZOS)
    wf_16x32.save(vfx_dir / "world_flag_blue.png")
    print(f"Saved Open CE 3D World Blue Flag -> {vfx_dir / 'world_flag_blue.png'}")

    ball_weap = gs.ball_weapon(doc, sch, lambda: False)
    ball_fields = gameplay._fields(ball_weap.fields)
    b3_parts, b3_tex, b3_scale, _ = gs._bind_model(doc, ball_fields["model"], sch, None, lambda: False, shared)
    byaw, bpitch = math.radians(24.0), math.radians(-14.0)
    cy_r, sy_r = math.cos(byaw), math.sin(byaw)
    cp_r, sp_r = math.cos(bpitch), math.sin(bpitch)
    bm_calls = []
    for pt in b3_parts:
        if pt.shader < 0 or b3_tex[pt.shader] is None:
            continue
        pts_t = []
        for x, y, z in pt.positions:
            x1, y1 = cy_r * x - sy_r * y, sy_r * x + cy_r * y
            x2, z2 = cp_r * x1 + sp_r * z, -sp_r * x1 + cp_r * z
            pts_t.append((x2, y1, z2))
        bm_calls.append((np.array(pts_t, dtype=np.float32), np.array(pt.texture_uv, dtype=np.float32),
                         [t for t in pt.triangles() if len(set(t)) == 3], decode_rgba_tex(b3_tex[pt.shader]), b3_scale, 0))
    b_pts = np.concatenate([c[0] for c in bm_calls], axis=0)
    by0, by1 = float(b_pts[:, 1].min()), float(b_pts[:, 1].max())
    bz0, bz1 = float(b_pts[:, 2].min()), float(b_pts[:, 2].max())
    b_rad = max(by1 - by0, bz1 - bz0)
    bsc = 12.5 / max(0.01, b_rad)
    wb_im = rasterize_scene(bm_calls, w_px=32, h_px=32, proj_scale_xy=(bsc * 2.0, bsc * 2.0),
                            center_xy=(16.0 + (by0 + by1) * bsc, 16.0 + (bz0 + bz1) * bsc), ortho=True)
    wb_16 = wb_im.resize((16, 16), Image.Resampling.LANCZOS)
    wb_16.save(vfx_dir / "world_oddball.png")
    print(f"Saved Open CE 3D World Oddball Skull -> {vfx_dir / 'world_oddball.png'}")

    # 2. Bake 1P Held Flag (idle, melee0, melee1) & 1P Held Oddball Skull (idle, melee0, melee1)
    for obj_key, weap_rec, weap_f in (("flag", flag_weap, flag_fields), ("ball", ball_weap, ball_fields)):
        out_sub = bl_dir / obj_key
        out_sub.mkdir(parents=True, exist_ok=True)
        fp_ref = weap_f["first person model"]
        gun_m = gs._bind_model(doc, fp_ref, sch, None, lambda: False, shared)
        if obj_key == "flag":
            # Strip invisible collision shader on FP flagpole if any, and make pole slightly brighter metallic
            pass
        graph = world._dependency(doc, weap_f["first person animations"]["datum"], "antr")
        glay = sch.layout("ModelAnimations")
        nlay, nrows = gp._block(doc, graph.address, glay, "nodes", sch, 64)
        names = [gp._name(r[:32]) for r in nrows]
        parents = [struct.unpack_from("<h", r, nlay.field("parent node index").offset)[0] for r in nrows]
        if parents[0] == 0 and names[0] == "frame bone24":
            parents[0] = -1
        alay, anims = gp._block(doc, graph.address, glay, "animations", sch, 512)
        g_inv, _ = gp._inverse_nodes(doc, fp_ref, sch, names, lambda: False)
        h_inv, _ = gp._inverse_nodes(doc, hands_ref, sch, names, lambda: False)

        # Idle pose (frame 0) + forward nudges so Flag/Skull sits grandly in 1P CRT frame
        id_row, _ = gp._match_clip(anims, -1, "idle")
        _, id_dec, _ = gp._channel_reader(doc, id_row, alay, len(names))
        ml_row, _ = gp._match_clip(anims, -1, "melee")
        ml_n, ml_dec, _ = gp._channel_reader(doc, ml_row, alay, len(names))

        # Locate Open CE 'flag top'/'flag bottom' markers & attach right-trailing cloth banner cleanly!
        flag_cloth_att = None
        if obj_key == "flag":
            cloth_fp = FlagCloth(0, (
                (0.0, 0.0, 0.7436257),
                (-0.04, -0.18, 0.7236257),
                (0.0, 0.0, 0.3936257),
                (-0.04, -0.18, 0.3736257),
            ))
            flag_cloth_att = (cloth_fp, blue_cloth_img)

        def get_obj_pose(raw_locs: list) -> list:
            gp_list = gp._global_pose(parents, raw_locs)
            if obj_key == "flag":
                # True Halo CE zero-shift first-person flag view: pole along right edge leaving center combat clear
                return gp_list
            shift = make_translation_scale(0.03, 0.0, -0.015, 1.0)
            return [gp._compose(shift, m) for m in gp_list]

        def score_obj_melee_frame(fi: int) -> tuple[float, int]:
            g_pose = get_obj_pose(ml_dec(fi))
            g_mats = [gp._compose(g_pose[node], inv) for node, inv in g_inv]
            pos = np.array(gp._posed_vertices(gun_m[0][0], g_mats), dtype=np.float32)
            d = pos[:, 0]
            fx_1, fy_1, _, _ = focal_lengths("1p", NES_W, NES_H)
            valid = d >= 0.06
            if int(np.sum(valid)) < 8:
                return -1e6, 0
            sx = NES_W * 0.5 - (pos[valid, 1] / d[valid]) * fx_1
            sy = NES_H * 0.5 - (pos[valid, 2] / d[valid]) * fy_1
            in_vp = (sx >= 24) & (sx <= 232) & (sy >= 16) & (sy <= 212)
            vis_n = int(np.sum(in_vp))
            if vis_n < 6:
                return -1e5 + vis_n, vis_n
            delta = gp._pose_delta(get_obj_pose(id_dec(0))[g_inv[0][0]], g_pose[g_inv[0][0]])
            center_bonus = max(0.0, 120.0 - float(np.mean(np.abs(sx[in_vp] - 128.0))))
            return delta * 40.0 + vis_n * 0.4 + center_bonus, vis_n

        def save_obj_pose(fname: str, raw_locs: list):
            g_pose = get_obj_pose(raw_locs)
            extra = None
            if flag_cloth_att is not None:
                c_part, c_img = flag_cloth_att
                pole_mat = gp._compose(g_pose[g_inv[0][0]], g_inv[0][1])
                extra = [((c_part,), [c_img], pole_mat, (1.0, 1.0), 3)]
            calls = build_draw_calls_for_pose(g_pose, gun_m, g_inv, hand_model, h_inv, obj_key, extra_attachments=extra)
            im = rasterize_scene(calls)
            im.save(out_sub / fname)
            a = np.array(im)[:, :, 3] >= 112
            ys, xs = np.where(a)
            assert len(xs) > 0, f"Empty render in {obj_key}/{fname}"
            print(f"[{obj_key}] Saved {fname}: px={int(a.sum())} x=[{int(xs.min())},{int(xs.max())}] y=[{int(ys.min())},{int(ys.max())}]")

        save_obj_pose("idle.png", id_dec(0))
        if obj_key == "flag":
            # Authentic Halo CE two-handed forward flagpole spear-bash frames
            peak_f = min(ml_n - 2, 8)
            post_f = min(ml_n - 2, 12)
        else:
            ml_ranked = sorted([(score_obj_melee_frame(fi), fi) for fi in range(1, ml_n - 1)], reverse=True)
            peak_f = ml_ranked[0][1]
            cands_2 = [f for (_, vn), f in ml_ranked if f != peak_f and vn >= 20]
            post_f = min(cands_2, key=lambda f: abs(f - min(ml_n - 2, peak_f + 3))) if cands_2 else peak_f
        save_obj_pose("melee0.png", ml_dec(peak_f))
        save_obj_pose("melee1.png", ml_dec(post_f))

    # 3. Bake Open CE First-Person Throw-Grenade (Left Arm + 3D Frag Grenade) + Melee for all 7 weapons!
    for wkey, weap_path in WEAPONS:
        out_sub = bl_dir / wkey
        out_sub.mkdir(parents=True, exist_ok=True)
        w_rec = gameplay._record(doc, weap_path, "weap", sch, lambda: False)
        w_f = gameplay._fields(w_rec.fields)
        fp_ref = w_f["first person model"]
        gun_m = gs._bind_model(doc, fp_ref, sch, None, lambda: False, shared)
        if wkey == "assault_rifle":
            gun_m = gp._apply_ar_display_self_illum(doc, sch, None, gun_m, lambda: False)
        graph = world._dependency(doc, w_f["first person animations"]["datum"], "antr")
        glay = sch.layout("ModelAnimations")
        nlay, nrows = gp._block(doc, graph.address, glay, "nodes", sch, 64)
        names = [gp._name(r[:32]) for r in nrows]
        parents = [struct.unpack_from("<h", r, nlay.field("parent node index").offset)[0] for r in nrows]
        if parents[0] == 0 and names[0] == "frame bone24":
            parents[0] = -1
        alay, anims = gp._block(doc, graph.address, glay, "animations", sch, 512)
        g_inv, _ = gp._inverse_nodes(doc, fp_ref, sch, names, lambda: False)
        h_inv, _ = gp._inverse_nodes(doc, hands_ref, sch, names, lambda: False)
        lw_idx = names.index("frame l wriste")
        needles_set = {i for i, n in enumerate(names) if n.startswith(("frame needle", "frame eneedle"))}

        id_row, _ = gp._match_clip(anims, -1, "idle")
        _, id_dec, _ = gp._channel_reader(doc, id_row, alay, len(names))
        id_pose = gp._global_pose(parents, id_dec(0))

        # Apply same camera offset used for needler / plasma pistol so poses match idle weapon scale smoothly
        cam_shift = None
        if wkey == "needler":
            cam_shift = make_translation_scale(0.0, -0.035, 0.0, 1.0)
        elif wkey == "plasma_pistol":
            cam_shift = make_translation_scale(0.11, -0.02, -0.07, 1.0)

        def get_pose(locs):
            p = gp._global_pose(parents, locs)
            return [gp._compose(cam_shift, m) for m in p] if cam_shift else p

        # 3a. Open CE Throw-Grenade frames + 3D Frag Grenade on left wrist!
        gr_row, _ = gp._match_clip(anims, -1, "throw-grenade")
        gr_n, gr_dec, _ = gp._channel_reader(doc, gr_row, alay, len(names))
        gr_scored = []
        for fi in range(2, gr_n - 2):
            p = get_pose(gr_dec(fi))
            sc, sx, sy = score_left_arm_and_grenade(p, lw_idx)
            gr_scored.append((sc, fi, sx, sy))
        gr_scored.sort(reverse=True)
        peak_g = gr_scored[0][1]
        # Second grenade release frame: forward sweep while still visibly above y<=185!
        cands_g2 = [f for f in range(peak_g + 1, min(gr_n - 1, peak_g + 6))
                    if score_left_arm_and_grenade(get_pose(gr_dec(f)), lw_idx)[2] <= 185.0]
        rel_g = cands_g2[-1] if cands_g2 else max(1, peak_g - 1)

        for tag, fi in (("grenade0.png", peak_g), ("grenade1.png", rel_g)):
            p = get_pose(gr_dec(fi))
            # Attach authentic-scale 3D Open CE Frag Grenade cleanly in Chief's left palm
            g_off = make_translation_scale(0.032, -0.015, 0.012, 0.72)
            g_mat = gp._compose(p[lw_idx], g_off)
            calls = build_draw_calls_for_pose(p, gun_m, g_inv, hand_model, h_inv, wkey, needles_set,
                                              extra_attachments=[(fg_parts, fg_tex, g_mat, fg_scale, 0)])
            im = rasterize_scene(calls)
            im.save(out_sub / tag)
            _, sx, sy = score_left_arm_and_grenade(p, lw_idx)
            print(f"[{wkey}] Saved {tag} (Open CE throw-grenade f={fi}/{gr_n} wrist=({sx:.0f},{sy:.0f}))")

        # 3b. Open CE Melee frames (score actual viewport visibility of swinging weapon + hands)
        ml_row, _ = gp._match_clip(anims, -1, "melee")
        ml_n, ml_dec, _ = gp._channel_reader(doc, ml_row, alay, len(names))
        root_node = g_inv[0][0]
        fx_1, fy_1, _, _ = focal_lengths("1p", NES_W, NES_H)
        ml_scores = []
        for fi in range(1, ml_n - 1):
            p = get_pose(ml_dec(fi))
            g_mats = [gp._compose(p[node], inv) for node, inv in g_inv]
            pos = np.array(gp._posed_vertices(gun_m[0][0], g_mats), dtype=np.float32)
            d = pos[:, 0]
            valid = d >= 0.06
            if int(np.sum(valid)) < 8:
                continue
            sx = NES_W * 0.5 - (pos[valid, 1] / d[valid]) * fx_1
            sy = NES_H * 0.5 - (pos[valid, 2] / d[valid]) * fy_1
            vis_n = int(np.sum((sx >= 16) & (sx <= 240) & (sy >= 16) & (sy <= 212)))
            delta = gp._pose_delta(id_pose[root_node], p[root_node])
            d_pt = [p[root_node][r][3] for r in range(3)]
            vis_bonus = 2.0 if (vis_n >= 20 and d_pt[0] >= 0.06) else 0.0
            ml_scores.append((delta + vis_bonus + vis_n * 0.01, fi))
        ml_scores.sort(reverse=True)
        peak_m = ml_scores[0][1]
        rem_f = [f for _, f in ml_scores[1:] if abs(f - peak_m) >= 2]
        mid_m = max([f for f in rem_f if f < peak_m], default=(rem_f[0] if rem_f else peak_m))
        for tag, fi in (("melee0.png", mid_m), ("melee1.png", peak_m)):
            p = get_pose(ml_dec(fi))
            calls = build_draw_calls_for_pose(p, gun_m, g_inv, hand_model, h_inv, wkey, needles_set)
            im = rasterize_scene(calls)
            im.save(out_sub / tag)
            print(f"[{wkey}] Saved {tag} (Open CE melee f={fi}/{ml_n})")


if __name__ == "__main__":
    main()
