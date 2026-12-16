"""Vectorized Open CE Battle Creek 2x2 Supersampled Linear-Light Renderer.

Reads `build/bc_world_cache.npz` and `build/bc_graph.json`, renders every
scheduled frame at 512x448 (2x2 supersampled -> 256x224 linear RGB) with
exact base textures, Halo radiosity lightmaps, creek water shader, and
sky\\mp clear afternoon cube map, plus 16-byte coarse depth-occlusion strips.
"""
from __future__ import annotations

import json
import math
import sys
import time
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

from aspect_config import NES_PAR, focal_lengths, scale_to_crt_43

ROOT = Path(__file__).resolve().parents[1]
W_OUT, H_OUT = 256, 224
SS = 2
W, H = W_OUT * SS, H_OUT * SS
HFOV_DEG = 70.0
NEAR = 0.08
FAR_CLIP = 64.0
ENABLE_SPLITSCREEN = False  # Disabled for 2-port NES Light Gun (Port 1 D-Pad + Port 2 Zapper); code retained
CUBE = ((2, -3, 1), (-2, -3, -1), (-1, -3, 2), (1, -3, -2), (2, 1, 3), (2, -1, -3))


def load_world_assets(npz_path: Path):
    data = np.load(npz_path, allow_pickle=True)
    tris = data["tris"].astype(np.float32)       # (M, 3, 3)
    uvs = data["uvs"].astype(np.float32)         # (M, 3, 2)
    lmuvs = data["lmuvs"].astype(np.float32)     # (M, 3, 2)
    mat_ids = data["mat_ids"].astype(np.int32)   # (M,)
    sky_cube = data["sky_cube"].astype(np.float32)  # (6, 96, 96, 3) linear RGB

    mats = []
    for i, raw in enumerate(data["mat_meta"]):
        m = json.loads(str(raw))
        base = data[f"base_{i}"] if f"base_{i}" in data else None
        lm = data[f"lm_{i}"] if f"lm_{i}" in data else None
        # Pre-convert RGBA uint8 -> float32 linear light
        if base is not None:
            bf = np.power(base.astype(np.float32) / 255.0, 2.2)
            bf[..., 3] = base[..., 3].astype(np.float32) / 255.0
            m["base_lin"] = bf
        else:
            m["base_lin"] = None
        if lm is not None:
            # Halo lightmaps encode lighting; slightly lift dark shadows for crisp NES dither readability
            lf = np.power(lm[..., :3].astype(np.float32) / 255.0, 2.0) * 1.15
            m["lm_lin"] = np.clip(lf, 0.0, 1.5)
        else:
            m["lm_lin"] = None
        mats.append(m)

    # Pre-split into opaque vs water/transparent
    is_trans = np.array([mats[mid]["is_trans"] for mid in mat_ids], dtype=bool)
    is_alpha_test = np.array([mats[mid]["alpha_test"] for mid in mat_ids], dtype=bool)
    opaque_idx = np.where(~is_trans & ~is_alpha_test)[0]
    alpha_idx = np.where(is_alpha_test)[0]
    water_idx = np.where(is_trans)[0]

    # Material semantic layers: 0=SKY, 1=ROCK, 2=GRASS, 3=STONE(Forerunner), 4=WATER
    TERRAIN_MATS = {0, 1, 2, 3, 4, 12, 17}
    for i, m in enumerate(mats):
        if m["is_water"]:
            m["layer"] = 4
        elif i in TERRAIN_MATS:
            m["layer"] = 1
        else:
            m["layer"] = 3

    # Triangle vertical normal |n.z| for grass slope discrimination (never put grass on sheer cliffs)
    v0, v1, v2 = tris[:, 0], tris[:, 1], tris[:, 2]
    nrm = np.cross(v1 - v0, v2 - v0)
    nlen = np.maximum(np.linalg.norm(nrm, axis=1, keepdims=True), 1e-6)
    tri_nz = np.abs(nrm[:, 2] / nlen[:, 0]).astype(np.float32)

    return tris, uvs, lmuvs, mat_ids, mats, sky_cube, opaque_idx, alpha_idx, water_idx, tri_nz


def sample_bilinear(tex: np.ndarray, u: np.ndarray, v: np.ndarray, clamp: bool) -> np.ndarray:
    """tex: (H, W, C), u/v: (N,) -> (N, C)."""
    th, tw = tex.shape[:2]
    x = u * tw - 0.5
    y = v * th - 0.5
    ix = np.floor(x).astype(np.int32)
    iy = np.floor(y).astype(np.int32)
    fx = (x - ix)[:, None]
    fy = (y - iy)[:, None]
    if clamp:
        x0 = np.clip(ix, 0, tw - 1)
        x1 = np.clip(ix + 1, 0, tw - 1)
        y0 = np.clip(iy, 0, th - 1)
        y1 = np.clip(iy + 1, 0, th - 1)
    else:
        x0 = ix % tw
        x1 = (ix + 1) % tw
        y0 = iy % th
        y1 = (iy + 1) % th
    c00 = tex[y0, x0]
    c10 = tex[y0, x1]
    c01 = tex[y1, x0]
    c11 = tex[y1, x1]
    return (c00 * (1.0 - fx) + c10 * fx) * (1.0 - fy) + (c01 * (1.0 - fx) + c11 * fx) * fy


def sample_sky(dirs: np.ndarray, sky_cube: np.ndarray) -> np.ndarray:
    """dirs: (N, 3) world rays -> (N, 3) linear RGB."""
    sz = sky_cube.shape[1]
    out = np.zeros((len(dirs), 3), dtype=np.float32)

    def pick(v, axis):
        return v[:, axis - 1] if axis > 0 else -v[:, -axis - 1]

    best_score = np.full(len(dirs), -1e9, dtype=np.float32)
    best_face = np.zeros(len(dirs), dtype=np.int32)
    face_coords = []
    for f, axes in enumerate(CUBE):
        cx = pick(dirs, axes[0])
        cy = pick(dirs, axes[1])
        cz = pick(dirs, axes[2])
        face_coords.append((cx, cy, cz))
        valid = (cz > 1e-5) & (cz >= np.abs(cx) - 1e-5) & (cz >= np.abs(cy) - 1e-5)
        better = valid & (cz > best_score)
        best_score = np.where(better, cz, best_score)
        best_face = np.where(better, f, best_face)

    for f in range(6):
        mask = best_face == f
        if not np.any(mask):
            continue
        cx, cy, cz = face_coords[f]
        u = (cx[mask] / cz[mask] + 1.0) * 0.5
        v = (cy[mask] / cz[mask] + 1.0) * 0.5
        out[mask] = sample_bilinear(sky_cube[f], u, v, clamp=True)
    return out


def clip_poly_near(verts, near=NEAR):
    """Clip polygon list of 7-tuples (x, y, z, u, v, lu, lv) against z >= near."""
    out = []
    prev = verts[-1]
    dp = prev[2] - near
    for cur in verts:
        dc = cur[2] - near
        if (dp < 0.0) != (dc < 0.0):
            t = dp / (dp - dc)
            out.append(prev + (cur - prev) * t)
        if dc >= 0.0:
            out.append(cur)
        prev, dp = cur, dc
    return out


def rasterize_subset(
    tri_indices,
    tris_cam,
    uvs,
    lmuvs,
    fx,
    fy,
    cx,
    cy,
    zbuf,
    tri_buf,
    bu_buf,
    bv_buf,
    *,
    alpha_mats=None,
    mat_ids=None,
    mats=None,
    out_w: int = W,
    out_h: int = H,
):
    """Rasterize selected triangles into zbuf/tri_buf/bary buffers."""
    # Coarse reject: all 3 vertices behind near plane or outside screen bounds
    tc = tris_cam[tri_indices]  # (K, 3, 3)
    in_front = np.any(tc[:, :, 2] > NEAR, axis=1)
    active = tri_indices[in_front]
    tc = tc[in_front]

    # Quick frustum reject for triangles strictly in front of near plane
    all_in_front = np.all(tc[:, :, 2] >= NEAR, axis=1)
    # Process all_in_front fast, and clip the handful straddling near plane
    straddle = active[~all_in_front]
    clean = active[all_in_front]
    tc_clean = tc[all_in_front]

    if len(clean):
        iz = 1.0 / tc_clean[:, :, 2]
        sx = cx + tc_clean[:, :, 0] * iz * fx
        sy = cy - tc_clean[:, :, 1] * iz * fy  # +Y_cam is up -> -Y screen
        xmin = np.floor(np.min(sx, axis=1)).astype(np.int32)
        xmax = np.ceil(np.max(sx, axis=1)).astype(np.int32)
        ymin = np.floor(np.min(sy, axis=1)).astype(np.int32)
        ymax = np.ceil(np.max(sy, axis=1)).astype(np.int32)
        vis = (xmax > 0) & (xmin < out_w) & (ymax > 0) & (ymin < out_h)
        clean = clean[vis]
        sx, sy, iz = sx[vis], sy[vis], iz[vis]
        xmin = np.maximum(0, xmin[vis])
        xmax = np.minimum(out_w, xmax[vis])
        ymin = np.maximum(0, ymin[vis])
        ymax = np.minimum(out_h, ymax[vis])
    else:
        sx = sy = iz = xmin = xmax = ymin = ymax = np.empty(0)

    def draw_tri(tid, x0, y0, z0_inv, x1, y1, z1_inv, x2, y2, z2_inv, bx0, bx1, by0, by1, w1_uv, w2_uv, w3_uv):
        area = (x1 - x0) * (y2 - y0) - (y1 - y0) * (x2 - x0)
        if abs(area) < 1e-4:
            return
        inv_area = 1.0 / area
        xs = np.arange(bx0, bx1, dtype=np.float32) + 0.5
        ys = np.arange(by0, by1, dtype=np.float32) + 0.5
        dx = xs[None, :] - x0
        dy = ys[:, None] - y0
        l1 = (dx * (y2 - y0) - dy * (x2 - x0)) * inv_area
        l2 = ((x1 - x0) * dy - (y1 - y0) * dx) * inv_area
        l0 = 1.0 - l1 - l2
        inside = (l0 >= -1e-5) & (l1 >= -1e-5) & (l2 >= -1e-5)
        if not np.any(inside):
            return
        iz_pix = l0 * z0_inv + l1 * z1_inv + l2 * z2_inv
        z_pix = 1.0 / np.maximum(iz_pix, 1e-6)
        zb_sub = zbuf[by0:by1, bx0:bx1]
        closer = inside & (z_pix < zb_sub) & (z_pix > NEAR)
        if not np.any(closer):
            return

        # Perspective-correct barycentrics in original triangle
        w0 = l0 * z0_inv
        w1 = l1 * z1_inv
        w2 = l2 * z2_inv
        wsum = np.maximum(w0 + w1 + w2, 1e-8)
        b0 = (w0 * w1_uv[0] + w1 * w2_uv[0] + w2 * w3_uv[0]) / wsum
        b1 = (w0 * w1_uv[1] + w1 * w2_uv[1] + w2 * w3_uv[1]) / wsum

        if alpha_mats is not None:
            mid = mat_ids[tid]
            m = mats[mid]
            if m["base_lin"] is not None:
                tu = uvs[tid, 0, 0] + b0 * (uvs[tid, 1, 0] - uvs[tid, 0, 0]) + b1 * (uvs[tid, 2, 0] - uvs[tid, 0, 0])
                tv = uvs[tid, 0, 1] + b0 * (uvs[tid, 1, 1] - uvs[tid, 0, 1]) + b1 * (uvs[tid, 2, 1] - uvs[tid, 0, 1])
                rgba = sample_bilinear(m["base_lin"], tu[closer], tv[closer], clamp=False)
                if m["alpha_test"]:
                    keep = rgba[:, 3] >= 0.5
                    if not np.any(keep):
                        return
                    ys_c, xs_c = np.where(closer)
                    ys_c, xs_c = ys_c[keep], xs_c[keep]
                    zb_sub[ys_c, xs_c] = z_pix[ys_c, xs_c]
                    tri_buf[by0:by1, bx0:bx1][ys_c, xs_c] = tid
                    bu_buf[by0:by1, bx0:bx1][ys_c, xs_c] = b0[ys_c, xs_c]
                    bv_buf[by0:by1, bx0:bx1][ys_c, xs_c] = b1[ys_c, xs_c]
                    return

        zb_sub[closer] = z_pix[closer]
        tri_buf[by0:by1, bx0:bx1][closer] = tid
        bu_buf[by0:by1, bx0:bx1][closer] = b0[closer]
        bv_buf[by0:by1, bx0:bx1][closer] = b1[closer]

    for i in range(len(clean)):
        tid = int(clean[i])
        draw_tri(
            tid,
            float(sx[i, 0]), float(sy[i, 0]), float(iz[i, 0]),
            float(sx[i, 1]), float(sy[i, 1]), float(iz[i, 1]),
            float(sx[i, 2]), float(sy[i, 2]), float(iz[i, 2]),
            int(xmin[i]), int(xmax[i]), int(ymin[i]), int(ymax[i]),
            (0.0, 0.0), (1.0, 0.0), (0.0, 1.0),
        )

    for tid_np in straddle:
        tid = int(tid_np)
        p = tris_cam[tid]
        # Attach original triangle barycentrics (b0, b1) to each vertex
        poly = [
            np.array([p[0, 0], p[0, 1], p[0, 2], 0.0, 0.0], dtype=np.float32),
            np.array([p[1, 0], p[1, 1], p[1, 2], 1.0, 0.0], dtype=np.float32),
            np.array([p[2, 0], p[2, 1], p[2, 2], 0.0, 1.0], dtype=np.float32),
        ]
        clipped = clip_poly_near(poly, NEAR)
        if len(clipped) < 3:
            continue
        pts = np.stack(clipped, axis=0)
        iz_c = 1.0 / pts[:, 2]
        sx_c = cx + pts[:, 0] * iz_c * fx
        sy_c = cy - pts[:, 1] * iz_c * fy
        for k in range(1, len(clipped) - 1):
            bx0 = max(0, int(math.floor(min(sx_c[0], sx_c[k], sx_c[k + 1]))))
            bx1 = min(out_w, int(math.ceil(max(sx_c[0], sx_c[k], sx_c[k + 1]))))
            by0 = max(0, int(math.floor(min(sy_c[0], sy_c[k], sy_c[k + 1]))))
            by1 = min(out_h, int(math.ceil(max(sy_c[0], sy_c[k], sy_c[k + 1]))))
            if bx1 <= bx0 or by1 <= by0:
                continue
            draw_tri(
                tid,
                float(sx_c[0]), float(sy_c[0]), float(iz_c[0]),
                float(sx_c[k]), float(sy_c[k]), float(iz_c[k]),
                float(sx_c[k + 1]), float(sy_c[k + 1]), float(iz_c[k + 1]),
                bx0, bx1, by0, by1,
                (float(pts[0, 3]), float(pts[0, 4])),
                (float(pts[k, 3]), float(pts[k, 4])),
                (float(pts[k + 1, 3]), float(pts[k + 1, 4])),
            )


def render_frame(
    cam_pos,
    yaw,
    pitch,
    tris,
    uvs,
    lmuvs,
    mat_ids,
    mats,
    sky_cube,
    opaque_idx,
    alpha_idx,
    water_idx,
    tri_nz=None,
    *,
    mode: str = "1p",
    out_w: int = W_OUT,
    out_h: int = H_OUT,
):
    rw, rh = out_w * SS, out_h * SS
    cp = np.array(cam_pos, dtype=np.float32)
    cy_v, sy_v = math.cos(yaw), math.sin(yaw)
    cp_v, sp_v = math.cos(pitch), math.sin(pitch)
    fwd = np.array([cy_v * cp_v, sy_v * cp_v, sp_v], dtype=np.float32)
    right = np.array([sy_v, -cy_v, 0.0], dtype=np.float32)
    up = np.cross(right, fwd)

    # Transform all vertices to camera space: (X=right, Y=up, Z=fwd)
    rel = tris - cp[None, None, :]
    cam_x = np.einsum("ijk,k->ij", rel, right)
    cam_y = np.einsum("ijk,k->ij", rel, up)
    cam_z = np.einsum("ijk,k->ij", rel, fwd)
    tris_cam = np.stack([cam_x, cam_y, cam_z], axis=-1)

    # True NES 4:3 CRT Pixel Aspect Ratio (PAR = 7/6 -> exact 70 deg HFOV x 55.41 deg VFOV on 1P,
    # or exact Hor+ 91.34 deg HFOV x 42.0 deg VFOV on 2P horizontal split-screen)
    fx, fy, _, _ = focal_lengths(mode, rw, rh)
    cx, cy = rw * 0.5, rh * 0.5

    zbuf = np.full((rh, rw), FAR_CLIP, dtype=np.float32)
    tri_buf = np.full((rh, rw), -1, dtype=np.int32)
    bu_buf = np.zeros((rh, rw), dtype=np.float32)
    bv_buf = np.zeros((rh, rw), dtype=np.float32)

    rasterize_subset(
        opaque_idx, tris_cam, uvs, lmuvs, fx, fy, cx, cy, zbuf, tri_buf, bu_buf, bv_buf,
        out_w=rw, out_h=rh,
    )
    if len(alpha_idx):
        rasterize_subset(
            alpha_idx, tris_cam, uvs, lmuvs, fx, fy, cx, cy, zbuf, tri_buf, bu_buf, bv_buf,
            alpha_mats=True, mat_ids=mat_ids, mats=mats, out_w=rw, out_h=rh,
        )

    # Shade opaque + alpha-test surface pixels & record raytraced layer IDs (0=SKY,1=ROCK,2=GRASS,3=STONE,4=WATER)
    img_lin = np.zeros((rh, rw, 3), dtype=np.float32)
    layer_buf = np.zeros((rh, rw), dtype=np.uint8)
    sky_mask = tri_buf < 0
    if np.any(sky_mask):
        sy_idx, sx_idx = np.where(sky_mask)
        rx = (sx_idx + 0.5 - cx) / fx
        ry = (cy - (sy_idx + 0.5)) / fy
        dirs = rx[:, None] * right[None, :] + ry[:, None] * up[None, :] + fwd[None, :]
        dirs /= np.linalg.norm(dirs, axis=1, keepdims=True)
        img_lin[sy_idx, sx_idx] = sample_sky(dirs, sky_cube)

    hit_mask = ~sky_mask
    if np.any(hit_mask):
        hy, hx = np.where(hit_mask)
        tids = tri_buf[hy, hx]
        b0 = bu_buf[hy, hx]
        b1 = bv_buf[hy, hx]
        mids = mat_ids[tids]
        for mid in np.unique(mids):
            sel = mids == mid
            st = tids[sel]
            sb0 = b0[sel]
            sb1 = b1[sel]
            m = mats[int(mid)]
            tu = uvs[st, 0, 0] + sb0 * (uvs[st, 1, 0] - uvs[st, 0, 0]) + sb1 * (uvs[st, 2, 0] - uvs[st, 0, 0])
            tv = uvs[st, 0, 1] + sb0 * (uvs[st, 1, 1] - uvs[st, 0, 1]) + sb1 * (uvs[st, 2, 1] - uvs[st, 0, 1])
            if m["base_lin"] is not None:
                base_col = sample_bilinear(m["base_lin"], tu, tv, clamp=False)[:, :3]
            else:
                base_col = np.full((len(st), 3), 0.35, dtype=np.float32)
            col = base_col
            if m["lm_lin"] is not None and not m["self_lit"]:
                lu = lmuvs[st, 0, 0] + sb0 * (lmuvs[st, 1, 0] - lmuvs[st, 0, 0]) + sb1 * (lmuvs[st, 2, 0] - lmuvs[st, 0, 0])
                lv = lmuvs[st, 0, 1] + sb0 * (lmuvs[st, 1, 1] - lmuvs[st, 0, 1]) + sb1 * (lmuvs[st, 2, 1] - lmuvs[st, 0, 1])
                lm_col = sample_bilinear(m["lm_lin"], lu, lv, clamp=True)
                col = base_col * lm_col
            img_lin[hy[sel], hx[sel]] = col

            lay = np.full(len(st), m.get("layer", 1), dtype=np.uint8)
            if lay[0] == 1:
                # Upgrade sloped terrain floor pixels with authentic green grass/moss dominance to LAYER_GRASS (2)
                gentle = (tri_nz[st] > 0.48) if tri_nz is not None else np.ones(len(st), dtype=bool)
                # Exclude rock arch upper mass (int(mid) == 4) from grass classification
                if int(mid) == 4:
                    gentle = np.zeros(len(st), dtype=bool)
                is_gr = gentle & (base_col[:, 1] > base_col[:, 0] * 0.94) & (base_col[:, 1] > base_col[:, 2] * 1.18) & (base_col[:, 1] > 0.04)
                lay[is_gr] = 2
            layer_buf[hy[sel], hx[sel]] = lay

    # Optional water overlay pass with sky reflection Fresnel + riverbed refraction
    if len(water_idx):
        wz = zbuf.copy()
        wtri = np.full((rh, rw), -1, dtype=np.int32)
        wbu = np.zeros((rh, rw), dtype=np.float32)
        wbv = np.zeros((rh, rw), dtype=np.float32)
        rasterize_subset(
            water_idx, tris_cam, uvs, lmuvs, fx, fy, cx, cy, wz, wtri, wbu, wbv,
            out_w=rw, out_h=rh,
        )
        wmask = wtri >= 0
        if np.any(wmask):
            wy, wx = np.where(wmask)
            wtids = wtri[wy, wx]
            wb0, wb1 = wbu[wy, wx], wbv[wy, wx]
            w_mid = int(mat_ids[wtids[0]])
            wtint = np.array(mats[w_mid]["tint"], dtype=np.float32)
            if mats[w_mid]["base_lin"] is not None:
                tu = uvs[wtids, 0, 0] + wb0 * (uvs[wtids, 1, 0] - uvs[wtids, 0, 0]) + wb1 * (uvs[wtids, 2, 0] - uvs[wtids, 0, 0])
                tv = uvs[wtids, 0, 1] + wb0 * (uvs[wtids, 1, 1] - uvs[wtids, 0, 1]) + wb1 * (uvs[wtids, 2, 1] - uvs[wtids, 0, 1])
                wcol = sample_bilinear(mats[w_mid]["base_lin"], tu, tv, clamp=False)[:, :3] * wtint[None, :]
            else:
                wcol = np.broadcast_to(wtint, (len(wtids), 3))
            # Planar water sky reflection ray
            rx_w = (wx + 0.5 - cx) / fx
            ry_w = (cy - (wy + 0.5)) / fy
            wdirs = rx_w[:, None] * right[None, :] + ry_w[:, None] * up[None, :] + fwd[None, :]
            wdirs /= np.linalg.norm(wdirs, axis=1, keepdims=True)
            rdirs = wdirs.copy()
            rdirs[:, 2] = np.abs(rdirs[:, 2]) + 0.08
            rdirs /= np.linalg.norm(rdirs, axis=1, keepdims=True)
            refl_col = sample_sky(rdirs, sky_cube)
            fres = np.clip(0.16 + 0.24 * (1.0 - np.abs(wdirs[:, 2])) ** 2, 0.16, 0.36)[:, None]
            surf_col = wcol * (1.0 - fres) + refl_col * fres
            img_lin[wy, wx] = img_lin[wy, wx] * 0.44 + surf_col * 0.56
            layer_buf[wy, wx] = 4

    # Edge-aware raytraced depth Ambient Occlusion (crevice shading without haloing sky edges)
    if out_w == W_OUT and out_h == H_OUT and np.any(hit_mask):
        z_pad = np.pad(zbuf, ((12, 12), (12, 12)), mode="edge")
        h_pad = np.pad(hit_mask, ((12, 12), (12, 12)), mode="edge")
        occ_sum = np.zeros((rh, rw), dtype=np.float32)
        occ_w = np.zeros((rh, rw), dtype=np.float32)
        for rad in (4, 11):
            for dy, dx in ((-rad, 0), (rad, 0), (0, -rad), (0, rad), (-rad, -rad), (-rad, rad), (rad, -rad), (rad, rad)):
                y0, x0 = 12 + dy, 12 + dx
                zn = z_pad[y0:y0 + rh, x0:x0 + rw]
                hn = h_pad[y0:y0 + rh, x0:x0 + rw]
                dz = zbuf - zn  # positive when neighbor is closer (occluding)
                same_obj = hn & hit_mask & (np.abs(dz) < 1.65)
                occ = np.clip(dz * 0.42, 0.0, 1.0)
                occ_sum += np.where(same_obj, occ, 0.0)
                occ_w += np.where(same_obj, 1.0, 0.0)
        ao = 1.0 - 0.32 * (occ_sum / np.maximum(occ_w, 1.0))
        img_lin[hit_mask] *= ao[hit_mask, None]

        # Subtle atmospheric depth haze (separates near Forerunner structures, mid arch, far cliffs)
        haze_t = np.clip((zbuf - 18.0) / 36.0, 0.0, 1.0)
        haze_t = (haze_t * haze_t * (3.0 - 2.0 * haze_t)) * 0.075
        sky_haze = np.array([0.16, 0.30, 0.58], dtype=np.float32)
        hz_m = hit_mask & (layer_buf != 3)  # preserve crisp Forerunner concrete contrast
        img_lin[hz_m] = img_lin[hz_m] * (1.0 - haze_t[hz_m, None]) + sky_haze[None, :] * haze_t[hz_m, None]

    # Downsample 2x2 SS -> (out_h, out_w, 3) linear RGB and exact representative layer IDs
    lin_out = img_lin.reshape(out_h, SS, out_w, SS, 3).mean(axis=(1, 3))
    z_out = zbuf.reshape(out_h, SS, out_w, SS).min(axis=(1, 3))

    if out_w != W_OUT or out_h != H_OUT:
        return lin_out, z_out

    l_sub = layer_buf.reshape(out_h, SS, out_w, SS).transpose(0, 2, 1, 3).reshape(out_h, out_w, SS * SS)
    # Pick mode per 2x2 subpixel cell cleanly
    l_cnts = np.stack([np.sum(l_sub == k, axis=2) for k in range(5)], axis=0)
    layer_out = np.argmax(l_cnts, axis=0).astype(np.uint8)

    # Extract 32-byte 2D coarse depth grid (16 cols x 2 vertical bands: top y=32..104, bot y=104..148)
    # Excludes foreground shoe-floor y>=148; quantized in quarter-meter (0.25m) units: 0.25m..63.75m
    band_top = z_out[32:104, :].reshape(72, 16, 16)
    band_bot = z_out[104:148, :].reshape(44, 16, 16)
    d_top = np.clip(np.round(np.percentile(band_top, 50, axis=(0, 2)) * 4.0), 1, 255).astype(np.uint8)
    d_bot = np.clip(np.round(np.percentile(band_bot, 55, axis=(0, 2)) * 4.0), 1, 255).astype(np.uint8)
    depth_strip = np.concatenate([d_top, d_bot])
    return lin_out, depth_strip, layer_out


def floor_eye_z(x: float, y: float, z_hint: float, tris: np.ndarray, solid_mask: np.ndarray) -> float:
    """Exact vertical raycast onto solid Battle Creek geometry to get authentic standing EYE_HEIGHT z."""
    st = tris[solid_mask]  # (K, 3, 3)
    # Quick XY bounding filter
    xmin = np.min(st[:, :, 0], axis=1)
    xmax = np.max(st[:, :, 0], axis=1)
    ymin = np.min(st[:, :, 1], axis=1)
    ymax = np.max(st[:, :, 1], axis=1)
    cand = st[(xmin <= x) & (xmax >= x) & (ymin <= y) & (ymax >= y)]
    best_z = z_hint - 0.62
    best_dist = 1e9
    for v0, v1, v2 in cand:
        # 2D barycentric in XY
        d0x, d0y = v1[0] - v0[0], v1[1] - v0[1]
        d1x, d1y = v2[0] - v0[0], v2[1] - v0[1]
        den = d0x * d1y - d0y * d1x
        if abs(den) < 1e-6:
            continue
        px, py = x - v0[0], y - v0[1]
        u = (px * d1y - py * d1x) / den
        v = (d0x * py - d0y * px) / den
        if u >= -1e-4 and v >= -1e-4 and (u + v) <= 1.0001:
            gz = float(v0[2] + u * (v1[2] - v0[2]) + v * (v2[2] - v0[2]))
            if abs(gz - (z_hint - 0.62)) < 1.2 and gz < (z_hint + 0.35):
                d = abs(gz - (z_hint - 0.62))
                if d < best_dist:
                    best_dist = d
                    best_z = gz
    return best_z + 0.62


def _eval_spline_path(waypoints, t: float):
    """Smooth piecewise cosine-eased path interpolation across (t_norm, x, y, yaw_offset, z_hint)."""
    t = max(0.0, min(1.0, t))
    for i in range(len(waypoints) - 1):
        t0, x0, y0, o0, zh0 = waypoints[i]
        t1, x1, y1, o1, zh1 = waypoints[i + 1]
        if t <= t1 or i == len(waypoints) - 2:
            u = 0.0 if t1 <= t0 else (t - t0) / (t1 - t0)
            s = 0.5 - 0.5 * math.cos(math.pi * max(0.0, min(1.0, u)))
            return (
                x0 + (x1 - x0) * s,
                y0 + (y1 - y0) * s,
                o0 + (o1 - o0) * s,
                zh0 + (zh1 - zh0) * s,
            )
    w = waypoints[-1]
    return w[1], w[2], w[3], w[4]


def render_splitscreen_battle_sequence(build: Path | None = None, n_keyframes: int = 150):
    """Render synchronized 150-keyframe 3D Battle Creek 2P Split-Screen duel (256x112 @ Hor+ 8:3,
    saving BOTH linear RGB AND exact per-pixel Z-buffers for true 3D opponent occlusion!)."""
    t0 = time.time()
    build = build or (ROOT / "build")
    world_data = np.load(build / "bc_world_cache.npz", allow_pickle=True)
    solid_mask = world_data["solid_mask"].astype(bool)
    tris, uvs, lmuvs, mat_ids, mats, sky_cube, opaque_idx, alpha_idx, water_idx, tri_nz = load_world_assets(
        build / "bc_world_cache.npz"
    )

    # Collision-verified Battle Creek canyon paths across the creek & around central rock cover
    # (t_norm, x, y, look_yaw_offset_rad, z_hint)
    p1_wps = [
        (0.00, 18.8, 12.2,  0.00, 0.42),
        (0.28, 15.8, 13.8, -0.05, 0.05),
        (0.55, 14.6, 15.6,  0.04, -0.04),
        (0.80, 12.6, 14.8,  0.00, 0.14),
        (1.00, 11.8, 13.2, -0.02, 0.25),
    ]
    p2_wps = [
        (0.00,  8.6, 14.6,  0.00, 0.40),
        (0.32, 10.2, 13.6,  0.03, 0.36),
        (0.56,  9.2, 16.4,  0.08, 0.42),  # Smoothly ducks laterally behind west cover while recharging!
        (0.82, 10.6, 12.8, -0.04, 0.34),  # Steps back out around rock for counter-sniper duel!
        (1.00, 10.2, 13.8,  0.00, 0.36),
    ]

    p1_lin = np.zeros((n_keyframes, 112, 256, 3), dtype=np.float16)
    p1_zbuf = np.zeros((n_keyframes, 112, 256), dtype=np.float16)
    p2_lin = np.zeros((n_keyframes, 112, 256, 3), dtype=np.float16)
    p2_zbuf = np.zeros((n_keyframes, 112, 256), dtype=np.float16)
    p1_pos = np.zeros((n_keyframes, 3), dtype=np.float32)
    p2_pos = np.zeros((n_keyframes, 3), dtype=np.float32)
    p1_yaw = np.zeros(n_keyframes, dtype=np.float32)
    p2_yaw = np.zeros(n_keyframes, dtype=np.float32)

    print(f"Rendering {n_keyframes}-keyframe 3D Battle Creek 2P Split-Screen Battle (256x112 x2 + Z-buffers)...")
    for i in range(n_keyframes):
        t = i / float(max(1, n_keyframes - 1))
        x1, y1, o1, zh1 = _eval_spline_path(p1_wps, t)
        x2, y2, o2, zh2 = _eval_spline_path(p2_wps, t)
        z1 = floor_eye_z(x1, y1, zh1, tris, solid_mask)
        z2 = floor_eye_z(x2, y2, zh2, tris, solid_mask)

        # Smooth natural aiming toward opponent (with subtle realistic tracking offset)
        y1_aim = math.atan2(y2 - y1, x2 - x1) + o1
        y2_aim = math.atan2(y1 - y2, x1 - x2) + o2

        p1_pos[i] = (x1, y1, z1)
        p2_pos[i] = (x2, y2, z2)
        p1_yaw[i] = y1_aim
        p2_yaw[i] = y2_aim

        l1, zb1 = render_frame(
            p1_pos[i], y1_aim, 0.0,
            tris, uvs, lmuvs, mat_ids, mats, sky_cube, opaque_idx, alpha_idx, water_idx,
            mode="2p_hsplit", out_w=256, out_h=112,
        )
        l2, zb2 = render_frame(
            p2_pos[i], y2_aim, 0.0,
            tris, uvs, lmuvs, mat_ids, mats, sky_cube, opaque_idx, alpha_idx, water_idx,
            mode="2p_hsplit", out_w=256, out_h=112,
        )
        p1_lin[i] = np.clip(l1, 0.0, 1.5).astype(np.float16)
        p1_zbuf[i] = np.clip(zb1, 0.0, 64.0).astype(np.float16)
        p2_lin[i] = np.clip(l2, 0.0, 1.5).astype(np.float16)
        p2_zbuf[i] = np.clip(zb2, 0.0, 64.0).astype(np.float16)
        if (i + 1) % 30 == 0 or (i + 1) == n_keyframes:
            dt = time.time() - t0
            print(f"  [{i+1:3d}/{n_keyframes}] {dt:.1f}s ({(i+1)/dt:.1f} pairs/s)", flush=True)

    np.savez(
        build / "bc_split2p_battle.npz",
        p1_lin=p1_lin, p1_zbuf=p1_zbuf,
        p2_lin=p2_lin, p2_zbuf=p2_zbuf,
        p1_pos=p1_pos, p1_yaw=p1_yaw,
        p2_pos=p2_pos, p2_yaw=p2_yaw,
    )
    print(f"Saved 150-keyframe 3D split-screen battle + Z-buffers -> {build / 'bc_split2p_battle.npz'}")


def main():
    if "--split2p-only" in sys.argv:
        render_splitscreen_battle_sequence(n_keyframes=150)
        return
    build = ROOT / "build"
    graph = json.loads((build / "bc_graph.json").read_text(encoding="utf-8"))
    tris, uvs, lmuvs, mat_ids, mats, sky_cube, opaque_idx, alpha_idx, water_idx, tri_nz = load_world_assets(
        build / "bc_world_cache.npz"
    )
    frames_meta = graph["frames"]
    n_frames = len(frames_meta)
    print(f"Rendering {n_frames} Battle Creek frames (512x448 SS -> 256x224 linear RGB + AO + Layers)...")
    t0 = time.time()

    frames_lin = np.zeros((n_frames, H_OUT, W_OUT, 3), dtype=np.float16)
    depth_strips = np.zeros((n_frames, 32), dtype=np.uint8)
    layer_ids = np.zeros((n_frames, H_OUT, W_OUT), dtype=np.uint8)

    for i, fm in enumerate(frames_meta):
        lin, strip, lay = render_frame(
            fm["pos"], fm["yaw"], fm.get("pitch", 0.0),
            tris, uvs, lmuvs, mat_ids, mats, sky_cube, opaque_idx, alpha_idx, water_idx,
            tri_nz=tri_nz,
        )
        frames_lin[i] = np.clip(lin, 0.0, 1.5).astype(np.float16)
        depth_strips[i] = strip
        layer_ids[i] = lay
        if (i + 1) % 50 == 0 or (i + 1) == n_frames:
            dt = time.time() - t0
            print(f"  [{i+1:3d}/{n_frames}] {dt:.1f}s ({(i+1)/dt:.1f} fps)", flush=True)

    np.save(build / "bc_frames_linear.npy", frames_lin)
    np.save(build / "bc_depth_strips.npy", depth_strips)
    np.save(build / "bc_layer_ids.npy", layer_ids)

    # Save 8-view contact sheet + mobile JPEG for visual verification
    prev_dir = build / "preview"
    mob_dir = prev_dir / "mobile"
    art_mob = mob_dir
    for d in (prev_dir, mob_dir, art_mob):
        d.mkdir(parents=True, exist_ok=True)
    # Pick 8 diverse static views across Battle Creek
    picks = [0, 4, 16, 20, 32, 40, 52, 80]
    picks = [p for p in picks if p < n_frames]
    sheet = Image.new("RGB", (W_OUT * 4, H_OUT * 2))
    draw = ImageDraw.Draw(sheet)
    for k, fid in enumerate(picks[:8]):
        lin = np.clip(frames_lin[fid].astype(np.float32), 0.0, 1.0)
        srgb = (np.power(lin, 1.0 / 2.2) * 255.0).round().astype(np.uint8)
        im = Image.fromarray(srgb)
        gx, gy = (k % 4) * W_OUT, (k // 4) * H_OUT
        sheet.paste(im, (gx, gy))
        fm = frames_meta[fid]
        draw.text((gx + 6, gy + 6), f"F{fid} N{fm['node']} d={fm['dir']}", fill=(255, 255, 120))
    out_png = prev_dir / "raytraced_samples.png"
    sheet.save(out_png)
    sheet.save(mob_dir / "01_raytraced_battle_creek.jpg", "JPEG", quality=92, progressive=False, subsampling=0)
    sheet.save(art_mob / "01_raytraced_battle_creek.jpg", "JPEG", quality=92, progressive=False, subsampling=0)
    print(f"Saved {out_png} + bc_frames_linear.npy + bc_layer_ids.npy")
    if ENABLE_SPLITSCREEN or "--split2p" in sys.argv:
        render_splitscreen_battle_sequence(build)


if __name__ == "__main__":
    main()
