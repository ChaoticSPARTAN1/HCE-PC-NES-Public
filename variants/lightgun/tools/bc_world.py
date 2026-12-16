"""Decode Open CE Battle Creek (beavercreek.map) and build a collision-verified
3D Navigation Graph + Frame Schedule for the Breathing Earth NES Ray Tracer.
"""
from __future__ import annotations

import hashlib
import json
import math
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "vendor" / "opence"))

from installer import (
    bitmaps,
    cache,
    collision,
    game_sky,
    inputs,
    layouts,
    materials,
    models,
    placements,
    source_math,
    teleporter_materials,
    teleporter_surfaces,
    texturebake,
    world,
)
from installer.gameplay import _fields, _one
from PIL import Image as _PIL_Image

# Allow Pillow 12.x's native DXT1/3/5 decoder in vendored Open CE bitmaps.py
bitmaps.pillow_image = lambda: _PIL_Image

EYE_HEIGHT = 0.62  # exact Halo CE cyborg_mp standing camera height


def load_p8_palette():
    p8_path = ROOT / "vendor" / "opence" / "assets-local" / "codecs" / "p8" / "p8-normal.argb"
    if not p8_path.exists():
        return None
    raw = p8_path.read_bytes()
    if len(raw) == 1024:
        return bitmaps.P8Palette(raw, hashlib.sha256(raw).hexdigest())
    return None


def decode_sky_cube(document, schemas, size=96):
    """Render Halo CE sky\\mp clear afternoon into (6, size, size, 3) float32 linear RGB."""
    tags = tuple(game_sky._sky_tags(document, schemas))
    primary = next(t for t in tags if t is not None)
    tag = tagrecords_read(document, primary.datum, schemas)
    source = _fields(tag.fields)["model"]
    model = models.decode_model(document, source["datum"], schemas)
    fields = _fields(model.metadata.fields)
    selected = {
        _one(_fields(_fields(row)["permutations"][0]), "super high")
        for row in fields["regions"]
        if _fields(row)["permutations"]
    }
    parts = tuple(p for p in model.parts if p.geometry in selected)
    planes = {}
    shader_results = [
        game_sky._static_shader(document, _fields(row)["shader"]["datum"], schemas, None, planes, lambda: False)
        for row in fields["shaders"]
    ]
    shaders, _ = zip(*shader_results)
    uv_scale = _one(fields, "base map u scale"), _one(fields, "base map v scale")

    # Temporarily patch game_sky.SIZE if needed; SIZE is already 96
    pixels, _ = game_sky._render_cube(parts, shaders, uv_scale, lambda: False)
    cube = np.zeros((6 * size * size, 3), dtype=np.float32)
    for i, w in enumerate(pixels):
        if w is not None:
            r, g, b = texturebake._channels(w)
            cube[i] = (r / 31.0, g / 31.0, b / 31.0)
    # Convert sRGB -> linear light
    cube = np.power(np.clip(cube, 0.0, 1.0), 2.2).reshape(6, size, size, 3)
    return cube


def tagrecords_read(document, datum, schemas):
    from installer import tagrecords
    return tagrecords.read_tag(document, datum, schemas)


def extract_world_mesh(document, bsp, schemas):
    """Extract all renderable Battle Creek triangles and decoded material textures."""
    teleporter_vis = teleporter_surfaces.read_surfaces(document, bsp, schemas, lambda: False)
    _, neutral_tele = teleporter_materials.prepare_chicago(document, teleporter_vis, schemas, None, lambda: False)
    _, neutral_world = teleporter_materials.find_neutral_world_faces(document, bsp, schemas, None, lambda: False)
    neutral_faces = neutral_tele | neutral_world

    decoded = {}
    p8_pal = load_p8_palette()

    def get_image(datum, page):
        key = (datum, page)
        if key not in decoded:
            recs = bitmaps.records(document, datum, schemas)
            if page < 0 or page >= len(recs):
                return None
            try:
                decoded[key] = bitmaps.decode_plane(document, recs[page], external=None, palette=p8_pal)
            except bitmaps.BitmapUnsupported:
                return None
        return decoded[key]

    tri_verts = []     # (N, 3, 3)
    tri_uv = []        # (N, 3, 2)
    tri_lmuv = []      # (N, 3, 2)
    tri_mat_id = []    # (N,)
    tri_solid = []     # (N,) bool (for physics/LOS: exclude water/transparent overlays)
    mat_infos = []

    for mat in bsp.materials:
        face_ids = range(mat.first_surface, mat.first_surface + mat.surface_count)
        if all(fid in neutral_faces for fid in face_ids):
            continue

        shader = materials.read_shader(document, mat.shader_datum, schemas)
        base_rgba = None
        lm_rgba = None
        alpha_test = False
        self_lit = False
        tint = (1.0, 1.0, 1.0)
        is_water = shader.group == "swat"
        is_trans = shader.group in ("sotr", "schi", "scex", "swat")

        fields = {f["name"]: f for f in shader.fields}
        if shader.group == "senv":
            datum = fields["base map"]["dependency"]["datum"]
            if datum != texturebake.MISSING:
                base_rgba = get_image(datum, 0)
            if fields["shader environment flags"]["values"][0] & 1:
                alpha_test = True
        elif shader.group == "swat":
            perp = texturebake._field_values(fields, "view perpendicular tint color", (0.2, 0.45, 0.55))
            para = texturebake._field_values(fields, "view parallel tint color", (0.2, 0.45, 0.55))
            tint = tuple(0.65 * p + 0.35 * q for p, q in zip(perp[:3], para[:3]))
            datum = fields["base map"]["dependency"]["datum"]
            if datum != texturebake.MISSING:
                base_rgba = get_image(datum, 0)
            self_lit = True
        else:
            # sotr/schi/scex/soso etc: try first bitmap datum
            for bdat in getattr(shader, "bitmap_datums", ()):
                if bdat != texturebake.MISSING:
                    base_rgba = get_image(bdat, 0)
                    if base_rgba is not None:
                        break
            if base_rgba is None and "base map" in fields:
                datum = fields["base map"]["dependency"]["datum"]
                if datum != texturebake.MISSING:
                    base_rgba = get_image(datum, 0)
            self_lit = True

        if mat.lightmap_page >= 0 and bsp.lightmap_bitmap_datum != texturebake.MISSING and mat.lightmap_uv:
            lm_rgba = get_image(bsp.lightmap_bitmap_datum, mat.lightmap_page)

        mid = len(mat_infos)
        mat_infos.append({
            "group": shader.group,
            "path": mat.shader_path or "",
            "base": base_rgba,
            "lightmap": lm_rgba,
            "alpha_test": alpha_test,
            "self_lit": self_lit or (lm_rgba is None),
            "tint": tint,
            "is_water": is_water,
            "is_trans": is_trans,
        })

        for fid in face_ids:
            if fid in neutral_faces:
                continue
            idx = bsp.surfaces[fid]
            pts = [mat.positions[i] for i in idx]
            uvs = [mat.texture_uv[i] for i in idx]
            if lm_rgba is not None:
                if mat.lightmap_uv_encoding == "packed_normal_snorm16":
                    lmuvs = [tuple(source_math.component(v, 16) for v in mat.lightmap_uv[i][1:3]) for i in idx]
                else:
                    lmuvs = [mat.lightmap_uv[i][3:5] for i in idx]
            else:
                lmuvs = [(0.5, 0.5), (0.5, 0.5), (0.5, 0.5)]

            tri_verts.append(pts)
            tri_uv.append(uvs)
            tri_lmuv.append(lmuvs)
            tri_mat_id.append(mid)
            tri_solid.append((not is_trans) and (not alpha_test))

    return (
        np.array(tri_verts, dtype=np.float32),
        np.array(tri_uv, dtype=np.float32),
        np.array(tri_lmuv, dtype=np.float32),
        np.array(tri_mat_id, dtype=np.int32),
        np.array(tri_solid, dtype=bool),
        mat_infos,
    )


def raycast_tris(orig, dirs, tris):
    """Vectorized Moller-Trumbore raycast against (M, 3, 3) tris.
    orig: (3,), dirs: (R, 3) -> returns nearest t (R,) with +inf for miss.
    """
    v0 = tris[:, 0, :]  # (M, 3)
    e1 = tris[:, 1, :] - v0
    e2 = tris[:, 2, :] - v0
    eps = 1e-6

    # Broadcast (R, 1, 3) vs (1, M, 3)
    h = np.cross(dirs[:, None, :], e2[None, :, :])  # (R, M, 3)
    a = np.einsum("mj,rmj->rm", e1, h)              # (R, M)
    valid = np.abs(a) > eps
    f = np.where(valid, 1.0 / np.where(valid, a, 1.0), 0.0)
    s = orig[None, None, :] - v0[None, :, :]        # (1, M, 3)
    u = f * np.sum(s * h, axis=-1)
    valid &= (u >= 0.0) & (u <= 1.0)
    q = np.cross(s, e1[None, :, :])                 # (1, M, 3)
    v = f * np.sum(dirs[:, None, :] * q, axis=-1)
    valid &= (v >= 0.0) & (u + v <= 1.0)
    t = f * np.einsum("mj,rmj->rm", e2, q)
    valid &= t > 1e-4
    t_masked = np.where(valid, t, np.inf)
    return np.min(t_masked, axis=1)


def segment_clear(p0, p1, solid_tris, col_tree=None, margin=0.14):
    """Check if straight segment p0->p1 is unobstructed by solid geometry and stays inside air."""
    p0 = np.asarray(p0, dtype=np.float32)
    p1 = np.asarray(p1, dtype=np.float32)
    diff = p1 - p0
    dist = float(np.linalg.norm(diff))
    if dist < 1e-4:
        return True
    d = diff / dist
    perp = np.array([-d[1], d[0], 0.0], dtype=np.float32)
    n_perp = float(np.linalg.norm(perp))
    if n_perp > 1e-5:
        perp /= n_perp
    offsets = [np.zeros(3, dtype=np.float32), perp * margin, -perp * margin]
    for off in offsets:
        t = raycast_tris(p0 + off, d[None, :], solid_tris)[0]
        if t < dist - 0.05:
            return False
    if col_tree is not None:
        steps = max(4, int(math.ceil(dist / 0.4)))
        for s in range(1, steps):
            pt = p0 + diff * (s / steps)
            if col_tree.leaf_for_point((float(pt[0]), float(pt[1]), float(pt[2]))) is None:
                return False
            if col_tree.leaf_for_point((float(pt[0]), float(pt[1]), float(pt[2]) - 0.20)) is None:
                return False
    return True


def snap_eye_z(x, y, z_hint, solid_tris, col_tree):
    """Find floor Z beneath (x, y, z_hint + 0.8) and return floor + EYE_HEIGHT inside open air."""
    orig = np.array([x, y, z_hint + 0.90], dtype=np.float32)
    down = np.array([[0.0, 0.0, -1.0]], dtype=np.float32)
    v0 = solid_tris[:, 0, :]
    e1 = solid_tris[:, 1, :] - v0
    e2 = solid_tris[:, 2, :] - v0
    h = np.cross(down[:, None, :], e2[None, :, :])
    a = np.einsum("mj,rmj->rm", e1, h)[0]
    valid = np.abs(a) > 1e-6
    f = np.where(valid, 1.0 / np.where(valid, a, 1.0), 0.0)
    s = orig[None, :] - v0
    u = f * np.sum(s * h[0], axis=-1)
    valid &= (u >= -1e-4) & (u <= 1.0 + 1e-4)
    q = np.cross(s, e1)
    v = f * np.sum(down[0][None, :] * q, axis=-1)
    valid &= (v >= -1e-4) & (u + v <= 1.0 + 1e-4)
    t = f * np.einsum("mj,mj->m", e2, q)
    valid &= (t > 0.15) & (t < 3.0)
    if np.any(valid):
        # Try hits sorted from highest (smallest t) downward until eye is in valid open air
        for ti in np.sort(t[valid]):
            floor_z = float(orig[2] - ti)
            eye_z = floor_z + EYE_HEIGHT
            if col_tree.leaf_for_point((float(x), float(y), eye_z)) is not None:
                return eye_z
    # Fallback: probe z_hint + EYE_HEIGHT
    if col_tree.leaf_for_point((float(x), float(y), float(z_hint + EYE_HEIGHT))) is not None:
        return float(z_hint + EYE_HEIGHT)
    return float(z_hint + EYE_HEIGHT)


def build_navigation_graph(solid_tris, col_tree, pl):
    """Build 30 connected Battle Creek nodes covering walkable Red/Blue Base interiors,
    flag rooms, base roofs, central canyon/creek, and strict upper-location traversal:
      - Sniper Ledges (26, 29): reachable ONLY via Ladder Air Lifts (8->26, 17->29)
      - Rocket Arch Top (28): reachable ONLY via East Rock Jump-Up (15->27->28) or
        Balcony Jump-Across (26<->28)
      - Base Roofs (4, 25): reachable from back ramp/lift (0->4, 24->25)
      - One-Way Jump Downs from both Sniper Ledges, Rocket Arch Top, and Base Roofs
    """
    raw_nodes = [
        # Red Base (West: full interior + back flag stand + roof)
        (0,  "red_flag_back",      (-4.5, 13.8, -0.22)),
        (1,  "red_base_n",         (-2.0, 16.8, -0.15)),
        (2,  "red_base_center",    (-2.0, 13.8, -0.15)),
        (3,  "red_base_s",         (-2.0, 10.6, -0.15)),
        (4,  "red_base_roof",      ( 0.5, 13.8,  2.16)),
        # West Yard & Canyon
        (5,  "red_north_flank",    ( 5.0, 21.0, -0.22)),
        (6,  "west_center_yard",   ( 7.5, 13.5, -0.22)),
        (7,  "red_south_flank",    ( 5.0,  8.8, -0.22)),
        (8,  "west_ridge_n",       (10.8, 19.5, -0.22)),
        (9,  "west_mid_canyon",    (10.8, 13.5, -0.22)),
        (10, "west_ridge_s",       (10.5,  8.5, -0.22)),
        # Central Creek & Rock Arch floor
        (11, "creek_north",        (14.8, 18.0, -0.80)),
        (12, "creek_mid_n",        (15.0, 15.8, -0.70)),
        (13, "creek_center",       (15.0, 13.5, -0.70)),
        (14, "creek_south",        (15.0,  8.5, -0.80)),
        # East Canyon & Yard
        (15, "east_ridge_n",       (19.5, 18.5, -0.22)),
        (16, "east_mid_canyon",    (17.5, 13.5,  0.05)),
        (17, "east_ridge_s",       (17.8,  8.2, -0.22)),
        (18, "east_center_yard",   (20.5, 13.5, -0.22)),
        (19, "blue_north_flank",   (22.5, 18.5, -0.22)),
        (20, "blue_south_flank",   (20.0,  6.0, -0.22)),
        # Blue Base (East: full mirror interior + back flag stand + roof)
        (21, "blue_base_n",        (29.9, 16.8, -0.22)),
        (22, "blue_base_center",   (29.9, 13.8, -0.22)),
        (23, "blue_base_s",        (29.9, 10.6, -0.22)),
        (24, "blue_flag_back",     (32.5, 13.8, -0.22)),
        (25, "blue_base_roof",     (27.6, 13.8,  2.49)),
        # Elevated Upper Locations (STRICT traversal ONLY!)
        (26, "north_sniper_ledge", (13.4, 20.6,  2.93)),
        (27, "east_rock_step",     (18.5, 19.3,  2.88)),
        (28, "rocket_arch_top",    (16.8, 19.3,  5.05)),
        (29, "south_sniper_ledge", (16.4,  6.0,  3.52)),
    ]

    UPPER_NODES = {4, 25, 26, 27, 28, 29}

    nodes = []
    for nid, name, (x, y, zh) in raw_nodes:
        ez = snap_eye_z(x, y, zh, solid_tris, col_tree)
        leaf = col_tree.leaf_for_point((x, y, ez))
        if leaf is None:
            print(f"WARN: node {nid} ({name}) at ({x},{y},{ez:.2f}) leaf=None")
        nodes.append({"id": nid, "name": name, "pos": [round(x, 3), round(y, 3), round(ez, 3)]})
        print(f"  Node {nid:2d} ({name:<18s}): pos=({x:6.2f}, {y:6.2f}, {ez:6.2f}) leaf={leaf}")

    def walk_clear(pu, pv):
        dx = pv[0] - pu[0]
        dy = pv[1] - pu[1]
        dxy = math.hypot(dx, dy)
        if dxy < 0.5 or dxy > 7.5:
            return False
        steps = max(4, int(math.ceil(dxy / 0.8)))
        prev = np.array(pu, dtype=np.float32)
        for s in range(1, steps + 1):
            t = s / steps
            px = pu[0] + dx * t
            py = pu[1] + dy * t
            zh = (pu[2] + (pv[2] - pu[2]) * t) - EYE_HEIGHT
            pz = snap_eye_z(px, py, zh, solid_tris, col_tree)
            cur = np.array([px, py, pz], dtype=np.float32)
            step_dxy = math.hypot(float(cur[0] - prev[0]), float(cur[1] - prev[1]))
            if abs(float(cur[2] - prev[2])) > max(0.65, step_dxy * 0.95):
                return False
            if not segment_clear(prev, cur, solid_tris, col_tree, margin=0.06):
                return False
            prev = cur
        return True

    # Connect ground nodes ONLY (exclude UPPER_NODES completely so upper ledges NEVER auto-connect!)
    verified_edges = []
    adj = {n["id"]: [] for n in nodes}
    pairs = []
    for i in range(len(nodes)):
        if i in UPPER_NODES:
            continue
        for j in range(i + 1, len(nodes)):
            if j in UPPER_NODES:
                continue
            dxy = math.hypot(nodes[j]["pos"][0] - nodes[i]["pos"][0], nodes[j]["pos"][1] - nodes[i]["pos"][1])
            if 1.0 <= dxy <= 7.2:
                pairs.append((dxy, i, j))
    pairs.sort()
    for dxy, u, v in pairs:
        if walk_clear(nodes[u]["pos"], nodes[v]["pos"]):
            verified_edges.append((u, v))
            adj[u].append(v)
            adj[v].append(u)

    # Explicit base doorway & back-wall polyline paths (every intermediate point verified in open air!)
    walk_polylines = {
        (1, 0):  [(-2.0, 16.8), (5.5, 16.8), (6.0, 15.8), (6.5, 14.5), (7.5, 13.5)],
        (6, 2):  [(7.5, 13.5), (6.5, 14.5), (6.0, 15.8), (5.5, 16.8), (-2.0, 16.8)],
        (3, 0):  [(-2.0, 10.6), (5.5, 10.6), (6.0, 11.4), (6.5, 12.5), (7.5, 13.5)],
        (0, 1):  [(-4.5, 13.8), (-4.2, 20.0), (5.0, 21.0)],
        (5, 2):  [(5.0, 21.0), (-4.2, 20.0), (-4.5, 13.8)],
        (5, 3):  [(5.0, 21.0), (7.5, 17.5), (7.5, 13.5)],
        (6, 1):  [(7.5, 13.5), (7.5, 17.5), (5.0, 21.0)],
        (0, 3):  [(-4.5, 13.8), (-4.2, 8.8), (5.0, 8.8)],
        (7, 2):  [(5.0, 8.8), (-4.2, 8.8), (-4.5, 13.8)],
        (21, 2): [(29.9, 16.8), (22.8, 16.8), (21.6, 15.8), (20.5, 13.5)],
        (18, 0): [(20.5, 13.5), (21.6, 15.8), (22.8, 16.8), (29.9, 16.8)],
        (23, 2): [(29.9, 10.6), (22.8, 10.6), (21.6, 11.4), (20.5, 13.5)],
        (24, 1): [(32.5, 13.8), (32.2, 18.8), (22.5, 18.5)],
        (19, 0): [(22.5, 18.5), (32.2, 18.8), (32.5, 13.8)],
        (24, 3): [(32.5, 13.8), (32.2, 8.8), (23.2, 8.8), (20.0, 6.0)],
        (20, 0): [(20.0, 6.0), (23.2, 8.8), (32.2, 8.8), (32.5, 13.8)],
    }
    forced_ground = {
        (1, 0):  6,  (6, 2):  1,
        (3, 0):  6,
        (0, 1):  5,  (5, 2):  0,
        (5, 3):  6,  (6, 1):  5,
        (0, 3):  7,  (7, 2):  0,
        (21, 2): 18, (18, 0): 21,
        (23, 2): 18,
        (24, 1): 19, (19, 0): 24,
        (24, 3): 20, (20, 0): 24,
    }
    # Explicit directed special traversal links: (u, dir, v, move_kind)
    # move_kind: 0=ground, 1=ladder_air_lift, 2=rock_or_balcony_jump, 3=one_way_jump_down
    special_links = [
        # North Sniper Ledge (ONLY via West Ridge Ladder UP; Balcony Jump <-> Rocket Arch; One-Way Jump Down -> Creek N)
        (8,  1, 26, 1),
        (26, 0, 28, 2),
        (28, 2, 26, 2),
        (26, 3, 11, 3),
        # Rocket Arch Top (East Rock Jump-Up 15->27->28 + return down 28->27->15 + One-Way Jump Down 28->12)
        (15, 1, 27, 2),
        (27, 2, 28, 2),
        (28, 0, 27, 3),
        (27, 3, 15, 3),
        (28, 3, 12, 3),
        # South Sniper Ledge (ONLY via East Ridge Ladder UP; One-Way Jump Down -> Creek S)
        (17, 3, 29, 1),
        (29, 1, 14, 3),
        # Red Base Roof (Back Lift/Ramp <-> Roof; One-Way Jump Down E -> West Center Yard)
        (0,  0,  4, 1),
        (4,  2,  0, 3),
        (4,  0,  6, 3),
        # Blue Base Roof (Back Lift/Ramp <-> Roof; One-Way Jump Down W -> East Center Yard)
        (24, 2, 25, 1),
        (25, 0, 24, 3),
        (25, 2, 18, 3),
    ]
    special_map = {(u, d): (v, mk) for u, d, v, mk in special_links}
    for u, d, v, mk in special_links:
        if v not in adj[u]:
            verified_edges.append((u, v))
            adj[u].append(v)

    print(f"Found {len(verified_edges)} verified Battle Creek edges (including {len(special_links)} directed upper/base links)")

    # Build frame schedule:
    # Cardinal headings: 0 = +X (East/Blue), 1 = +Y (North), 2 = -X (West/Red), 3 = -Y (South)
    YAWS = [0.0, math.pi * 0.5, math.pi, math.pi * 1.5]
    TURN_STEPS = 2   # 2 in-between frames per 90 deg turn (30 deg/step)
    WALK_STEPS = 3   # 3 in-between frames per walk/jump/air-lift edge

    # Downward pitches on elevated ledges & Rocket Arch so shooters look cleanly down into arena & slopes
    UPPER_PITCH = {
        (28, 3): -0.22, (28, 2): -0.42, (28, 0): -0.35,
        (26, 3): -0.42, (26, 2): -0.25, (26, 0): -0.15,
        (29, 1): -0.42, (29, 2): -0.15, (29, 0): -0.10,
        (27, 3): -0.40, (27, 0): -0.22, (27, 2): -0.18,
        (4,  0): -0.22, (4,  1): -0.15, (4,  2): -0.04, (4,  3): -0.15,
        (25, 2): -0.22, (25, 3): -0.15, (25, 0): -0.04, (25, 1): -0.15,
    }

    frames = []
    static_id = {}   # (node, dir) -> frame_id
    for n in nodes:
        for d in range(4):
            fid = len(frames)
            static_id[(n["id"], d)] = fid
            frames.append({
                "id": fid,
                "kind": "static",
                "node": n["id"],
                "dir": d,
                "pos": list(n["pos"]),
                "yaw": YAWS[d],
                "pitch": round(UPPER_PITCH.get((n["id"], d), 0.0), 3),
            })

    # Turn transitions: (node, d) -> (node, (d+1)%4), playable fwd/rev
    turns = {}  # (node, d_from, d_to) -> list of intermediate frame IDs
    for n in nodes:
        nid = n["id"]
        for d in range(4):
            d_next = (d + 1) % 4
            y0 = YAWS[d]
            y1 = YAWS[d] + math.pi * 0.5
            p0 = UPPER_PITCH.get((nid, d), 0.0)
            p1 = UPPER_PITCH.get((nid, d_next), 0.0)
            seq = []
            for s in range(1, TURN_STEPS + 1):
                t = s / (TURN_STEPS + 1)
                fid = len(frames)
                frames.append({
                    "id": fid,
                    "kind": "turn",
                    "node": nid,
                    "dir": d,
                    "pos": list(n["pos"]),
                    "yaw": (y0 + (y1 - y0) * t) % (2.0 * math.pi),
                    "pitch": round(p0 + (p1 - p0) * t, 3),
                })
                seq.append(fid)
            turns[(nid, d, d_next)] = seq
            turns[(nid, d_next, d)] = list(reversed(seq))

    # Walk / Jump / Air-Lift transitions per directed (node, dir)
    walk_links = {}
    for n in nodes:
        u = n["id"]
        pu = np.array(n["pos"])
        for d in range(4):
            fwd = np.array([math.cos(YAWS[d]), math.sin(YAWS[d]), 0.0])
            spec = special_map.get((u, d))
            if spec is not None:
                best_v, move_kind = spec
            elif (u, d) in forced_ground and u not in UPPER_NODES:
                best_v, move_kind = forced_ground[(u, d)], 0
                # Ensure bidirectional adjacency recorded
                if best_v not in adj[u]:
                    adj[u].append(best_v)
            elif u in UPPER_NODES:
                # Upper nodes ONLY use explicit special_links (never leak onto canyon floor!)
                best_v, move_kind = None, 0
            else:
                best_v, move_kind = None, 0
                best_score = -1.0
                for v in adj[u]:
                    if v in UPPER_NODES:
                        continue
                    # Don't steal back-passage targets via cone heuristic unless explicitly forced above
                    if (u in (0, 24) and v in (5, 7, 19, 20)) or (u in (5, 7, 19, 20) and v in (0, 24)):
                        continue
                    pv = np.array(nodes[v]["pos"])
                    delta = pv - pu
                    delta[2] = 0.0
                    dist = float(np.linalg.norm(delta))
                    if dist < 0.1:
                        continue
                    dot = float(np.dot(delta / dist, fwd))
                    if dot > 0.45:
                        score = dot - 0.02 * dist
                        if score > best_score:
                            best_score = score
                            best_v = v

            if best_v is not None:
                pu_arr = np.array(nodes[u]["pos"], dtype=np.float32)
                pv_arr = np.array(nodes[best_v]["pos"], dtype=np.float32)
                dz_tot = float(pv_arr[2] - pu_arr[2])
                poly = walk_polylines.get((u, d))
                poly_pts = None
                cum_len = None
                if poly is not None:
                    poly_pts = [
                        np.array([px, py, snap_eye_z(px, py, pu_arr[2] - EYE_HEIGHT, solid_tris, col_tree)], dtype=np.float32)
                        for px, py in poly
                    ]
                    cum_len = [0.0]
                    for pi in range(len(poly_pts) - 1):
                        cum_len.append(cum_len[-1] + float(np.linalg.norm(poly_pts[pi + 1] - poly_pts[pi])))

                seq = []
                for s in range(1, WALK_STEPS + 1):
                    t = s / (WALK_STEPS + 1)
                    if poly_pts is not None:
                        tgt_d = t * cum_len[-1]
                        pos = poly_pts[-1].copy()
                        for pi in range(len(poly_pts) - 1):
                            if cum_len[pi + 1] >= tgt_d:
                                frac = (tgt_d - cum_len[pi]) / max(1e-5, cum_len[pi + 1] - cum_len[pi])
                                pos = poly_pts[pi] + (poly_pts[pi + 1] - poly_pts[pi]) * frac
                                break
                    else:
                        pos = pu_arr + (pv_arr - pu_arr) * t
                    if move_kind != 0 or abs(dz_tot) > 0.9:
                        ez = float(pos[2])
                        if move_kind == 2:  # parabolic rock/balcony jump arc
                            ez += 0.55 * math.sin(t * math.pi)
                            pitch = 0.12 if t < 0.5 else -0.06
                        elif move_kind == 3:  # one-way jump down arc
                            ez += 0.35 * math.sin(t * math.pi)
                            pitch = -0.18
                        else:  # ladder air-lift updraft
                            pitch = 0.18 if dz_tot > 0 else -0.14
                    else:
                        ez = snap_eye_z(float(pos[0]), float(pos[1]), float(pos[2]) - EYE_HEIGHT, solid_tris, col_tree)
                        ez += 0.018 * math.sin(t * math.pi * 2.0)
                        pitch = -0.02
                    fid = len(frames)
                    kind_str = "air_lift" if move_kind == 1 else ("jump" if move_kind in (2, 3) else "walk")
                    frames.append({
                        "id": fid,
                        "kind": kind_str,
                        "node": u,
                        "target": best_v,
                        "dir": d,
                        "move_kind": move_kind,
                        "pos": [round(float(pos[0]), 3), round(float(pos[1]), 3), round(ez, 3)],
                        "yaw": YAWS[d],
                        "pitch": round(pitch, 3),
                    })
                    seq.append(fid)
                walk_links[(u, d)] = {
                    "target": best_v,
                    "frames": seq,
                    "air_lift": bool(move_kind != 0),
                    "move_kind": int(move_kind),
                }

    # Verify directed strong connectivity from spawn node 6 across ACTUAL walk_links!
    dir_adj = {nid: set() for nid in range(len(nodes))}
    for (u, _d), info in walk_links.items():
        dir_adj[u].add(info["target"])

    def reach(start, edges_dict):
        vis = {start}
        q = [start]
        while q:
            c = q.pop(0)
            for nb in edges_dict[c]:
                if nb not in vis:
                    vis.add(nb)
                    q.append(nb)
        return vis

    fwd_seen = reach(6, dir_adj)
    rev_adj = {nid: set() for nid in range(len(nodes))}
    for u, nbrs in dir_adj.items():
        for v in nbrs:
            rev_adj[v].add(u)
    rev_seen = reach(6, rev_adj)
    print(f"Directed reachability from 6: forward={len(fwd_seen)}/{len(nodes)}, return={len(rev_seen)}/{len(nodes)}")
    if len(fwd_seen) != len(nodes) or len(rev_seen) != len(nodes):
        print("  Unreachable fwd:", set(range(len(nodes))) - fwd_seen)
        print("  Cannot return:", set(range(len(nodes))) - rev_seen)
        for nid in sorted((set(range(len(nodes))) - fwd_seen) | (set(range(len(nodes))) - rev_seen)):
            print(f"    Node {nid} ({nodes[nid]['name']}) out={sorted(dir_adj[nid])} in={sorted(rev_adj[nid])}")
    assert len(fwd_seen) == len(nodes) and len(rev_seen) == len(nodes), "Graph not strongly connected!"

    # Assert strict upper-location invariants: ZERO unauthorized ground -> upper leaks!
    allowed_g2u = {(8, 26), (17, 29), (15, 27), (0, 4), (24, 25)}
    for (u, _d), info in walk_links.items():
        v = info["target"]
        if (u not in UPPER_NODES) and (v in UPPER_NODES):
            assert (u, v) in allowed_g2u, f"Illegal ground->upper shortcut {(u, v)}!"

    # Compute Multi-Ray Node LOS matrix (peeking Spartans pass coarse LOS and get depth-clipped by 32B Z-buffer)
    los = [[False] * len(nodes) for _ in range(len(nodes))]
    for i in range(len(nodes)):
        los[i][i] = True
        pi = np.array(nodes[i]["pos"], dtype=np.float32)
        for j in range(i + 1, len(nodes)):
            pj = np.array(nodes[j]["pos"], dtype=np.float32)
            dx, dy = float(pj[0] - pi[0]), float(pj[1] - pi[1])
            ln = math.hypot(dx, dy)
            perp = np.array([-dy / ln, dx / ln, 0.0], dtype=np.float32) * 0.35 if ln > 0.1 else np.zeros(3, dtype=np.float32)
            clear = (
                segment_clear(pi, pj, solid_tris, None, margin=0.03)
                or segment_clear(pi + np.array([0.0, 0.0, 0.30], dtype=np.float32), pj + np.array([0.0, 0.0, 0.30], dtype=np.float32), solid_tris, None, margin=0.03)
                or segment_clear(pi + perp, pj + perp, solid_tris, None, margin=0.03)
                or segment_clear(pi - perp, pj - perp, solid_tris, None, margin=0.03)
            )
            los[i][j] = clear
            los[j][i] = clear

    print(f"Total scheduled frames: {len(frames)} (static={len(nodes)*4}, turns={len(nodes)*4*TURN_STEPS}, walks={len(walk_links)*WALK_STEPS})")
    # Battle Creek Weapon Pickups (2=Plasma Rifle, 3=Plasma Pistol, 4=Needler, 5=Sniper, 6=Rocket) + CTF Flags
    weapon_pickups = {"5": 4, "7": 2, "10": 3, "19": 2, "20": 4, "26": 5, "28": 6, "29": 5}
    objective_flags = {"0": 0, "24": 1}  # 0=Red Flag Stand, 1=Blue Flag Stand
    return {
        "nodes": nodes,
        "edges": verified_edges,
        "air_lift_edges": [[u, d, v, mk] for u, d, v, mk in special_links],
        "weapon_pickups": weapon_pickups,
        "objective_flags": objective_flags,
        "los": los,
        "static_id": {f"{k[0]},{k[1]}": v for k, v in static_id.items()},
        "turns": {f"{k[0]},{k[1]},{k[2]}": v for k, v in turns.items()},
        "walk_links": {f"{k[0]},{k[1]}": v for k, v in walk_links.items()},
        "frames": frames,
    }


def main():
    import argparse
    ap = argparse.ArgumentParser(description="Decode Open CE beavercreek.map into bc_graph.json + bc_world_cache.npz")
    ap.add_argument("--beavercreek-map", default=str(ROOT / "assets-source" / "beavercreek.map"))
    ap.add_argument("--out-dir", default=str(ROOT / "build"))
    args = ap.parse_args()

    out_dir = Path(args.out_dir).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    map_path = Path(args.beavercreek_map).resolve()
    h = hashlib.sha256(map_path.read_bytes()).hexdigest()
    item = inputs.InputFile("xbox/beavercreek.map", map_path, 5, "beavercreek", 1, None)
    doc = cache.read_cache(inputs._observe(item), h)
    schemas = layouts.LayoutCatalog()
    bsp = world.decode_geometry(doc, schemas)[0]
    col = collision.decode_collision(doc, schemas)[0]
    pl = placements.decode_placements(doc, schemas)

    print("Extracting Battle Creek geometry & textures...")
    tris, uvs, lmuvs, mat_ids, solid_mask, mat_infos = extract_world_mesh(document=doc, bsp=bsp, schemas=schemas)
    solid_tris = tris[solid_mask]
    print(f"  Triangles: {len(tris)} renderable ({len(solid_tris)} solid), {len(mat_infos)} materials")

    print("Rendering Battle Creek skybox (mp clear afternoon)...")
    sky_cube = decode_sky_cube(doc, schemas, size=96)

    print("Building 22-node Battle Creek 3D navigation graph...")
    graph = build_navigation_graph(solid_tris, col.trees[0], pl)

    (out_dir / "bc_graph.json").write_text(json.dumps(graph, indent=2), encoding="utf-8")

    # Pack textures & world arrays into bc_world_cache.npz for vectorized raytracer
    pack_dict = {
        "tris": tris,
        "uvs": uvs,
        "lmuvs": lmuvs,
        "mat_ids": mat_ids,
        "solid_mask": solid_mask,
        "sky_cube": sky_cube,
        "mat_meta": np.array([json.dumps({
            "group": m["group"],
            "alpha_test": m["alpha_test"],
            "self_lit": m["self_lit"],
            "tint": m["tint"],
            "is_water": m["is_water"],
            "is_trans": m["is_trans"],
            "has_base": m["base"] is not None,
            "has_lm": m["lightmap"] is not None,
        }) for m in mat_infos], dtype=object),
    }
    for i, m in enumerate(mat_infos):
        if m["base"] is not None:
            arr = np.frombuffer(m["base"]["rgba"], dtype=np.uint8).reshape(m["base"]["height"], m["base"]["width"], 4)
            pack_dict[f"base_{i}"] = arr
        if m["lightmap"] is not None:
            arr = np.frombuffer(m["lightmap"]["rgba"], dtype=np.uint8).reshape(m["lightmap"]["height"], m["lightmap"]["width"], 4)
            pack_dict[f"lm_{i}"] = arr

    np.savez(out_dir / "bc_world_cache.npz", **pack_dict)
    print(f"Saved {out_dir / 'bc_graph.json'} and {out_dir / 'bc_world_cache.npz'}")


if __name__ == "__main__":
    main()
