#!/usr/bin/env python3
"""Step 5a (V3): Headless Blender 5.2 renderer at true NES 4:3 CRT PAR (7:6) & Halo CE 70 deg FOV for:
  - All 6 Battle Creek weapons (MA5B AR, M6D Pistol, Plasma Rifle, Needler, Sniper Rifle, Rocket Launcher)
    with full aim grids + all 10 action animations (fire0/1, reload0/1, melee0/1, grenade0/1, jump0/1),
  - All 8 3P Red Team Spartan poses x 4 cardinal angles (0 clipped border pixels guaranteed!),
  - 2-Player Horizontal Split-Screen (256x112, VFOV 42 deg, PAR 7:6) weapon framing renders.
"""
import json
import math
import os
import sys
import time

import bpy
from bpy_extras.object_utils import world_to_camera_view
from mathutils import Matrix, Vector
import numpy as np

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)

from aspect_config import NES_PAR_DEN, NES_PAR_NUM, blender_camera_setup

ROOT = os.path.dirname(SCRIPT_DIR)
BLENDER_SRC = os.path.join(ROOT, "assets-source", "blender")
OUT_DIR = os.path.join(ROOT, "build", "blender_renders")
SPARTAN_OUT = os.path.join(OUT_DIR, "spartan")
SPLIT_OUT = os.path.join(OUT_DIR, "split2p")
for d in (OUT_DIR, SPARTAN_OUT, SPLIT_OUT):
    os.makedirs(d, exist_ok=True)

GRID_W, GRID_H = 9, 5
AIM_TX = [28 + gx * 25 for gx in range(GRID_W)]  # 28 .. 228
AIM_TY = [28 + gy * 42 for gy in range(GRID_H)]  # 28 .. 196
FOLLOW_DOWN = 0.80


def setup_cycles_common(scene):
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = 4
    scene.cycles.use_adaptive_sampling = False
    scene.cycles.max_bounces = 0
    scene.cycles.diffuse_bounces = 0
    scene.cycles.glossy_bounces = 0
    scene.cycles.transmission_bounces = 0
    scene.cycles.transparent_max_bounces = 2
    scene.cycles.use_denoising = False

    scene.render.resolution_percentage = 100
    scene.render.pixel_aspect_x = float(NES_PAR_NUM)
    scene.render.pixel_aspect_y = float(NES_PAR_DEN)
    scene.render.film_transparent = True
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGBA"
    scene.render.image_settings.color_depth = "8"
    scene.view_settings.view_transform = "Standard"
    scene.view_settings.look = "None"
    scene.view_settings.exposure = -0.15


def ensure_studio_lighting(scene, is_spartan: bool = False):
    if scene.world is None:
        scene.world = bpy.data.worlds.new("StudioWorld")
    scene.world.use_nodes = True
    bg = scene.world.node_tree.nodes.get("Background")
    if bg:
        if is_spartan:
            bg.inputs[0].default_value = (0.38, 0.52, 0.78, 1.0)
            bg.inputs[1].default_value = 0.78
        else:
            bg.inputs[0].default_value = (0.44, 0.46, 0.50, 1.0)
            bg.inputs[1].default_value = 0.95

    if not any(o.type == "LIGHT" for o in bpy.data.objects):
        ldata = bpy.data.lights.new("KeySun", type="SUN")
        ldata.energy = 4.4 if is_spartan else 3.2
        ldata.color = (1.0, 0.94, 0.84) if is_spartan else (1.0, 1.0, 1.0)
        ldata.angle = math.radians(12.0 if is_spartan else 15.0)
        lobj = bpy.data.objects.new("KeySun", ldata)
        lobj.rotation_euler = (math.radians(46.0), math.radians(-26.0), math.radians(38.0))
        scene.collection.objects.link(lobj)

        rdata = bpy.data.lights.new("RimSun", type="SUN")
        rdata.energy = 1.45 if is_spartan else 1.25
        rdata.color = (0.45, 0.62, 0.92) if is_spartan else (0.96, 0.96, 0.98)
        robj = bpy.data.objects.new("RimSun", rdata)
        robj.rotation_euler = (math.radians(115.0), math.radians(28.0), math.radians(-140.0))
        scene.collection.objects.link(robj)


def hide_all_poses():
    for o in bpy.data.objects:
        if o.animation_data is not None:
            o.animation_data_clear()
        if o.type == "MESH" and o.name.startswith("Pose_"):
            o.hide_render = True
            o.hide_viewport = True


def find_weapon_anchors(obj, weapon_key: str = ""):
    """Estimate muzzle tip (+X max cluster, using upper barrel for shouldered launchers and
    lower nozzle for Needler) and rear wrist pivot.
    """
    vs = [obj.matrix_world @ v.co for v in obj.data.vertices]
    if weapon_key == "rocket_launcher":
        cand_vs = [v for v in vs if v.z > -0.04]
    elif weapon_key == "needler":
        # Target front barrel mouth beneath crystal hood (not upper crystal tips)
        zs_n = sorted(v.z for v in vs)
        z_mid = zs_n[int(len(zs_n) * 0.56)]
        cand_vs = [v for v in vs if v.z <= z_mid]
    else:
        cand_vs = vs
    if not cand_vs:
        cand_vs = vs
    xs_f = sorted(v.x for v in cand_vs)
    thresh_front = xs_f[int(len(xs_f) * 0.975)]
    front_vs = [v for v in cand_vs if v.x >= thresh_front]
    muzzle = sum(front_vs, Vector((0, 0, 0))) / max(1, len(front_vs))

    xs = sorted(v.x for v in vs)
    min_x, max_x = xs[0], xs[-1]
    span_x = max_x - min_x
    rear_vs = [v for v in vs if v.x <= min_x + span_x * 0.35] or vs
    pivot_x = min_x + span_x * 0.18
    pivot_y = sum(v.y for v in rear_vs) / len(rear_vs)
    pivot_z = sum(v.z for v in rear_vs) / len(rear_vs)
    return muzzle, Vector((pivot_x, pivot_y, pivot_z))


def pick_obj(prefix: str, frac: float = 0.5) -> str:
    cands = sorted(o.name for o in bpy.data.objects if o.type == "MESH" and o.name.startswith(prefix))
    if not cands:
        raise RuntimeError(f"No Blender mesh matching prefix {prefix!r}")
    return cands[min(len(cands) - 1, max(0, int(round(frac * (len(cands) - 1)))))]


def _style_needler_scene(scene):
    """Restyle Needler crystal needles to vibrant hot pink and frame authentic Halo CE FP proportions
    with Chief's armored hand clearly gripping the handle and all needles compactly in-frame.
    """
    pink_mat = bpy.data.materials.new("NeedlerPinkCrystal")
    pink_mat.use_nodes = True
    nt = pink_mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.inputs["Base Color"].default_value = (1.0, 0.16, 0.78, 1.0)
    bsdf.inputs["Metallic"].default_value = 0.15
    bsdf.inputs["Roughness"].default_value = 0.22
    bsdf.inputs["Emission Color"].default_value = (1.0, 0.24, 0.86, 1.0)
    bsdf.inputs["Emission Strength"].default_value = 1.9
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])

    # Frame authentic 1.0x Open CE FP proportions on the right side without shrinking crystal geometry
    cam = bpy.data.objects["SourceFirstPersonCamera"]
    cam_pos = cam.matrix_world.translation.copy()
    needler_shift = Matrix.Translation((0.0, -0.035, 0.0))
    for o in bpy.data.objects:
        if o.type == "MESH" and o.name.startswith("Pose_"):
            o.matrix_world = needler_shift @ o.matrix_world
            for si, sl in enumerate(o.material_slots):
                if sl.material and sl.material.name in ("weapon-shader-002", "weapon-shader-003"):
                    o.data.materials[si] = pink_mat

    # Soft lower-front fill light so Chief's gripping hand & under-barrel details read clearly (not crushed black)
    fill_data = bpy.data.lights.new("HandFill", type="POINT")
    fill_data.energy = 2.4
    fill_data.color = (0.95, 0.96, 1.0)
    fill_obj = bpy.data.objects.new("HandFill", fill_data)
    fill_obj.location = (cam_pos.x + 0.14, cam_pos.y - 0.18, cam_pos.z - 0.10)
    scene.collection.objects.link(fill_obj)


def render_weapon(cfg: dict):
    t0 = time.time()
    wkey = cfg["key"]
    blend_path = os.path.join(BLENDER_SRC, cfg["blend_dir"], "scene.blend")
    bpy.ops.wm.open_mainfile(filepath=blend_path)
    scene = bpy.context.scene
    setup_cycles_common(scene)
    if wkey == "needler":
        _style_needler_scene(scene)

    cam = bpy.data.objects["SourceFirstPersonCamera"]
    scene.camera = cam
    blender_camera_setup(scene, cam, mode="1p")

    w_out = os.path.join(OUT_DIR, wkey)
    os.makedirs(w_out, exist_ok=True)
    hide_all_poses()

    obj = bpy.data.objects[cfg["idle_obj"]]
    obj.hide_render = False
    obj.hide_viewport = False
    orig_mw = obj.matrix_world.copy()
    muzzle0, raw_grip = find_weapon_anchors(obj, wkey)
    grip0 = Vector((max(0.02, raw_grip.x), raw_grip.y, raw_grip.z))

    yaw_max = cfg.get("yaw_left", 16.0)
    yaw_right = cfg.get("yaw_right", 8.0)
    pitch_up_max = cfg.get("pitch_up", 14.0)
    pitch_dn_max = pitch_up_max * FOLLOW_DOWN

    gx_list = cfg["gx_list"]
    gy_list = cfg["gy_list"]

    grid_entries = []
    for gy in gy_list:
        for gx in gx_list:
            tx, ty = float(AIM_TX[gx]), float(AIM_TY[gy])
            nx = (gx - 4) / 4.0
            ny = (gy - 2) / 2.0

            # Keep forearm cleanly flush off-screen (avoid exposing open shoulder cuff)
            yaw_scale = yaw_max if nx <= 0.0 else yaw_right
            yaw_z = math.radians(-yaw_scale * nx)
            pitch_y = math.radians((pitch_up_max if ny <= 0.0 else pitch_dn_max) * ny)

            dx = 0.012 * abs(ny) + (0.014 * nx if nx > 0 else 0.0)
            dy = (-cfg.get("dy_scale", 0.020) * nx) if nx < 0 else (-0.012 * nx)
            dz = (-0.014 * ny) if ny < 0 else (0.005 * ny)
            shifted_grip = grip0 + Vector((dx, dy, dz))

            rot_mat = Matrix.Rotation(yaw_z, 4, "Z") @ Matrix.Rotation(pitch_y, 4, "Y")
            mat = Matrix.Translation(shifted_grip) @ rot_mat @ Matrix.Translation(-grip0) @ orig_mw
            obj.matrix_world = mat
            bpy.context.view_layer.update()

            muzzle_w = (mat @ orig_mw.inverted()) @ muzzle0
            co_ndc = world_to_camera_view(scene, cam, muzzle_w)
            mx = max(8.0, min(248.0, float(co_ndc.x * 256.0)))
            my = max(8.0, min(216.0, float((1.0 - co_ndc.y) * 224.0)))

            png_path = os.path.join(w_out, f"aim_g{gy}_{gx}.png")
            scene.render.filepath = png_path
            bpy.ops.render.render(write_still=True)
            grid_entries.append({
                "gx": gx, "gy": gy, "tx": tx, "ty": ty,
                "muzzle_x": round(mx, 2), "muzzle_y": round(my, 2),
                "file": f"{wkey}/aim_g{gy}_{gx}.png",
            })

    obj.matrix_world = orig_mw
    obj.hide_render = True
    obj.hide_viewport = True

    # Render all 10 authentic Open CE action poses: fire0/1, reload0/1, melee0/1, grenade0/1, jump0/1
    extras = {}
    for label, prefix, frac, dz_off in cfg["actions"]:
        eobj = bpy.data.objects[pick_obj(prefix, frac)]
        eobj_orig = eobj.matrix_world.copy()
        if abs(dz_off) > 1e-6:
            eobj.matrix_world = Matrix.Translation((0.0, 0.0, dz_off)) @ eobj_orig
        eobj.hide_render = False
        eobj.hide_viewport = False
        bpy.context.view_layer.update()

        emuz, _ = find_weapon_anchors(eobj, wkey)
        co_ndc = world_to_camera_view(scene, cam, emuz)
        mx = max(8.0, min(248.0, float(co_ndc.x * 256.0)))
        my = max(8.0, min(216.0, float((1.0 - co_ndc.y) * 224.0)))

        png_path = os.path.join(w_out, f"{label}.png")
        scene.render.filepath = png_path
        bpy.ops.render.render(write_still=True)

        eobj.matrix_world = eobj_orig
        eobj.hide_render = True
        eobj.hide_viewport = True
        extras[label] = {
            "muzzle_x": round(mx, 2),
            "muzzle_y": round(my, 2),
            "object": eobj.name,
            "file": f"{wkey}/{label}.png",
        }

    # Optional 2P horizontal split-screen preview (256x112, VFOV 42 deg, PAR 7:6)
    split_file = None
    if cfg.get("render_split2p", False):
        blender_camera_setup(scene, cam, mode="2p_hsplit")
        obj.matrix_world = orig_mw
        obj.hide_render = False
        obj.hide_viewport = False
        bpy.context.view_layer.update()
        sp_path = os.path.join(SPLIT_OUT, f"{wkey}_2p.png")
        scene.render.filepath = sp_path
        bpy.ops.render.render(write_still=True)
        obj.hide_render = True
        obj.hide_viewport = True
        split_file = f"split2p/{wkey}_2p.png"

    e_c = grid_entries[len(grid_entries) // 2]
    print(
        f"[{wkey}] Rendered {len(grid_entries)} aim + {len(extras)} action poses in {time.time() - t0:.1f}s | "
        f"center muzzle=({e_c['muzzle_x']},{e_c['muzzle_y']})"
    )
    return {
        "grid_shape": [len(gx_list), len(gy_list)],
        "gx_list": gx_list,
        "gy_list": gy_list,
        "grid": grid_entries,
        "extras": extras,
        "split2p": split_file,
    }


def load_spartan_3p_rifle(scene):
    """Load Open CE 3P MA5B Assault Rifle OBJ+PNG (exported from beavercreek.map) cleanly."""
    ar_obj_p = os.path.join(OUT_DIR, "spartan_ar_3p.obj")
    ar_tex_p = os.path.join(OUT_DIR, "spartan_ar_3p.png")
    if not os.path.exists(ar_obj_p):
        return None
    before = set(bpy.data.objects)
    bpy.ops.wm.obj_import(filepath=ar_obj_p, forward_axis="X", up_axis="Z")
    added = [o for o in bpy.data.objects if o not in before and o.type == "MESH"]
    if not added:
        return None
    ar_obj = added[0]
    ar_obj.name = "HeldAR3P"
    ar_obj.scale = (1.15, 1.15, 1.15)

    mat = bpy.data.materials.new("HeldAR3PMat")
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.inputs["Metallic"].default_value = 0.55
    bsdf.inputs["Roughness"].default_value = 0.38
    if os.path.exists(ar_tex_p):
        tex = nt.nodes.new("ShaderNodeTexImage")
        tex.image = bpy.data.images.load(ar_tex_p)
        nt.links.new(tex.outputs["Color"], bsdf.inputs["Base Color"])
    else:
        bsdf.inputs["Base Color"].default_value = (0.20, 0.22, 0.25, 1.0)
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    ar_obj.data.materials.clear()
    ar_obj.data.materials.append(mat)
    return ar_obj


def render_spartan_poses():
    """Render all 8 authentic 3P Red Spartan poses x 8 45-deg angles with held 3P Assault Rifle & 3D shading."""
    t0 = time.time()
    blend_path = os.path.join(BLENDER_SRC, "cyborg_mp", "scene.blend")
    bpy.ops.wm.open_mainfile(filepath=blend_path)
    scene = bpy.context.scene
    setup_cycles_common(scene)
    scene.render.resolution_x = 128
    scene.render.resolution_y = 128
    scene.cycles.samples = 6
    ensure_studio_lighting(scene, is_spartan=True)

    # Boost Spartan material metallic/specular contrast slightly so 3D armor plates pop under sunlight
    for mat in bpy.data.materials:
        if mat.use_nodes and mat.node_tree:
            for node in mat.node_tree.nodes:
                if node.type == "BSDF_PRINCIPLED":
                    node.inputs["Roughness"].default_value = min(0.42, node.inputs["Roughness"].default_value)
                    node.inputs["Specular IOR Level"].default_value = 0.62

    ar_obj = load_spartan_3p_rifle(scene)

    all_objs = {o.name for o in bpy.data.objects if o.type == "MESH"}

    def pick_sp_pose(prefix, frac):
        matches = sorted(n for n in all_objs if n.startswith(f"Pose_{prefix}_"))
        if not matches:
            raise RuntimeError(f"Missing Spartan pose prefix {prefix!r}")
        return matches[min(len(matches) - 1, max(0, int(round(frac * (len(matches) - 1)))))]

    poses = [
        ("idle", pick_sp_pose("stand-rifle-idle", 0.0)),
        ("walk0", pick_sp_pose("stand-rifle-move-front", 0.25)),
        ("walk1", pick_sp_pose("stand-rifle-move-front", 0.75)),
        ("fire", pick_sp_pose("stand-rifle-ar-fire-1", 0.0)),
        ("melee", pick_sp_pose("stand-rifle-ar-melee", 0.50)),
        ("grenade", pick_sp_pose("stand-rifle-throw-grenade", 0.55)),
        ("jump", pick_sp_pose("stand-rifle-airborne", 0.45)),
        ("death", pick_sp_pose("h-kill-front-gut", 0.65)),
    ]
    cams = [
        (0, "yaw000", "BillboardCam_00"),
        (1, "yaw045", "BillboardCam_01"),
        (2, "yaw090", "BillboardCam_02"),
        (3, "yaw135", "BillboardCam_03"),
        (4, "yaw180", "BillboardCam_04"),
        (5, "yaw225", "BillboardCam_05"),
        (6, "yaw270", "BillboardCam_06"),
        (7, "yaw315", "BillboardCam_07"),
    ]
    for _, _, cam_name in cams:
        cm = bpy.data.objects[cam_name]
        cm.data.sensor_fit = "VERTICAL"
        cm.data.lens = 27.0
        cm.data.clip_start = 0.05

    hide_all_poses()
    spartan_meta = []
    for p_idx, (p_name, obj_name) in enumerate(poses):
        sobj = bpy.data.objects[obj_name]
        sobj.hide_render = False
        sobj.hide_viewport = False

        if ar_obj is not None:
            if p_name == "death":
                ar_obj.hide_render = True
                ar_obj.hide_viewport = True
            else:
                ar_obj.hide_render = False
                ar_obj.hide_viewport = False
                # Place held AR cleanly between right grip & left support hand
                mw = sobj.matrix_world
                vs = [mw @ v.co for v in sobj.data.vertices]
                hand_vs = [v for v in vs if v.x > 0.13 and 0.34 < v.z < 0.56]
                if hand_vs:
                    hx = max(v.x for v in hand_vs) - 0.06
                    hy = sum(v.y for v in hand_vs) / len(hand_vs)
                    hz = sum(v.z for v in hand_vs) / len(hand_vs)
                else:
                    hx, hy, hz = 0.17, -0.05, 0.46
                if p_name == "melee":
                    ar_obj.location = (hx + 0.03, hy + 0.01, hz - 0.02)
                    ar_obj.rotation_euler = (math.radians(8.0), math.radians(-18.0), math.radians(15.0))
                elif p_name == "grenade":
                    ar_obj.location = (hx - 0.02, hy - 0.05, hz - 0.04)
                    ar_obj.rotation_euler = (math.radians(-10.0), math.radians(22.0), math.radians(-30.0))
                else:
                    ar_obj.location = (hx, hy - 0.01, hz - 0.01)
                    ar_obj.rotation_euler = (math.radians(5.0), math.radians(6.0), math.radians(-18.0))

        bpy.context.view_layer.update()
        for a_idx, a_name, cam_name in cams:
            scene.camera = bpy.data.objects[cam_name]
            png_path = os.path.join(SPARTAN_OUT, f"spartan_p{p_idx}_a{a_idx}.png")
            scene.render.filepath = png_path
            bpy.ops.render.render(write_still=True)

            b_img = bpy.data.images.load(png_path)
            pix = np.empty(128 * 128 * 4, dtype=np.float32)
            b_img.pixels.foreach_get(pix)
            bpy.data.images.remove(b_img)
            a_mask = pix.reshape(128, 128, 4)[:, :, 3] >= (72.0 / 255.0)
            border_hits = int(
                np.sum(a_mask[0, :]) + np.sum(a_mask[-1, :]) + np.sum(a_mask[:, 0]) + np.sum(a_mask[:, -1])
            )
            assert border_hits == 0, f"Spartan clip on {p_name}/{a_name} ({obj_name}): {border_hits} border pixels!"

            spartan_meta.append({
                "pose": p_idx, "pose_name": p_name,
                "angle": a_idx, "angle_name": a_name,
                "object": obj_name,
                "file": f"spartan/spartan_p{p_idx}_a{a_idx}.png",
            })
        sobj.hide_render = True
        sobj.hide_viewport = True

    print(f"[cyborg_mp] Rendered {len(spartan_meta)} 8-angle Spartan poses (0 border clips!) in {time.time() - t0:.1f}s")
    return spartan_meta


def render_plasma_pistol_from_opence(spec: dict):
    """Render authentic Open CE Plasma Pistol (beavercreek.map model + textures) held in
    Cyborg's FP hands (fp_pistol/scene.blend) at exact Halo CE 70 deg FOV & NES 7:6 PAR.
    """
    t0 = time.time()
    wkey = spec["key"]
    blend_path = os.path.join(BLENDER_SRC, "fp_pistol", "scene.blend")
    bpy.ops.wm.open_mainfile(filepath=blend_path)
    scene = bpy.context.scene
    setup_cycles_common(scene)
    ensure_studio_lighting(scene, is_spartan=False)

    cam = bpy.data.objects["SourceFirstPersonCamera"]
    scene.camera = cam
    blender_camera_setup(scene, cam, mode="1p")
    w_out = os.path.join(OUT_DIR, wkey)
    os.makedirs(w_out, exist_ok=True)
    hide_all_poses()

    vfx_dir = os.path.join(ROOT, "build", "opence_vfx")
    pp_tex = bpy.data.images.load(os.path.join(vfx_dir, "plasma_pistol.png"))
    pp_disp = bpy.data.images.load(os.path.join(vfx_dir, "pp_display.png"))

    # Neutralize any bluish scene lights already saved in fp_pistol/scene.blend
    for lo in bpy.data.objects:
        if lo.type == "LIGHT" and lo.data is not None:
            lo.data.color = (1.0, 0.98, 0.95)
            lo.data.energy = max(lo.data.energy, 3.0)

    def make_pp_mat(name: str, img, tint=(1.0, 1.0, 1.0), metallic=0.65, rough=0.35, emit=0.0, alpha_cutout=False):
        mat = bpy.data.materials.new(name)
        mat.use_nodes = True
        nt = mat.node_tree
        nt.nodes.clear()
        out = nt.nodes.new("ShaderNodeOutputMaterial")
        bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
        bsdf.inputs["Metallic"].default_value = metallic
        bsdf.inputs["Roughness"].default_value = rough
        tex = nt.nodes.new("ShaderNodeTexImage")
        tex.image = img
        mix = nt.nodes.new("ShaderNodeVectorMath")
        mix.operation = "MULTIPLY"
        mix.inputs[1].default_value = tint
        nt.links.new(tex.outputs["Color"], mix.inputs[0])
        nt.links.new(mix.outputs["Vector"], bsdf.inputs["Base Color"])
        if alpha_cutout:
            nt.links.new(tex.outputs["Alpha"], bsdf.inputs["Alpha"])
        if emit > 0.0:
            nt.links.new(tex.outputs["Color"], bsdf.inputs["Emission Color"])
            bsdf.inputs["Emission Strength"].default_value = emit
        nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
        return mat

    # Classic Halo CE Covenant navy-indigo Plasma Pistol shell + vibrant neon-emerald plasma core + gauge
    mat_shell = make_pp_mat("PP_Shell", pp_tex, tint=(0.32, 0.50, 1.48), metallic=0.72, rough=0.30, emit=0.12)
    mat_lum = make_pp_mat("PP_Lum", pp_tex, tint=(0.35, 2.00, 0.45), metallic=0.08, rough=0.18, emit=3.6)
    mat_gauge = make_pp_mat("PP_Gauge", pp_disp, tint=(0.40, 1.90, 0.70), metallic=0.05, rough=0.20, emit=2.6, alpha_cutout=True)

    def load_raw_obj(name: str, path: str, mat):
        vs, vts, faces = [], [], []
        with open(path, "r", encoding="utf-8") as f:
            for line in f:
                if line.startswith("v "):
                    _, x, y, z = line.split()[:4]
                    vs.append((float(x), float(y), float(z)))
                elif line.startswith("vt "):
                    _, u, v = line.split()[:3]
                    vts.append((float(u), float(v)))
                elif line.startswith("f "):
                    pts = line.split()[1:]
                    f_vi, f_ti = [], []
                    for pt in pts:
                        vi, ti = pt.split("/")[:2]
                        f_vi.append(int(vi) - 1)
                        f_ti.append(int(ti) - 1)
                    faces.append((f_vi, f_ti))
        mesh = bpy.data.meshes.new(name)
        mesh.from_pydata(vs, [], [fv for fv, _ in faces])
        uv_layer = mesh.uv_layers.new(name="UVMap")
        for poly, (_, f_ti) in zip(mesh.polygons, faces):
            for li, ti in zip(poly.loop_indices, f_ti):
                uv_layer.data[li].uv = vts[ti]
        mesh.materials.append(mat)
        obj = bpy.data.objects.new(name, mesh)
        scene.collection.objects.link(obj)
        return obj

    def build_pp_cluster(scale=1.06, offset=Vector((0.130, -0.020, -0.080)), rot=(math.radians(-4.0), math.radians(-2.0), math.radians(18.0))):
        parts = [
            load_raw_obj("PP_Shell", os.path.join(vfx_dir, "fp_pp_shell.obj"), mat_shell),
            load_raw_obj("PP_Lum", os.path.join(vfx_dir, "fp_pp_luminous.obj"), mat_lum),
            load_raw_obj("PP_Gauge", os.path.join(vfx_dir, "fp_pp_gauge.obj"), mat_gauge),
        ]
        m = Matrix.Translation(offset) @ Matrix.Rotation(rot[2], 4, "Z") @ Matrix.Rotation(rot[1], 4, "Y") @ Matrix.Rotation(rot[0], 4, "X") @ Matrix.Scale(scale, 4)
        for p in parts:
            p.matrix_world = m
        return parts

    def strip_pistol_gun(obj):
        # Hide Pistol polygons (mats 0,1,2) keeping Cyborg FP hands (mats 3,4) cleanly gripping PP handle
        me = obj.data
        for poly in me.polygons:
            if poly.material_index <= 2:
                for vi in poly.vertices:
                    me.vertices[vi].co = Vector((0.122, -0.018, -0.088))
        obj.matrix_world = Matrix.Translation((0.0, -0.010, +0.004)) @ obj.matrix_world

    obj = bpy.data.objects[spec["idle_obj"]]
    strip_pistol_gun(obj)
    pp_parts = build_pp_cluster()
    obj.hide_render = False
    obj.hide_viewport = False
    orig_mw = obj.matrix_world.copy()
    pp_orig = [p.matrix_world.copy() for p in pp_parts]

    muzzle0 = Vector((0.216, 0.012, -0.070))
    grip0 = Vector((0.118, -0.020, -0.082))
    yaw_max, yaw_right, pitch_up_max = 18.0, 11.0, 14.0
    pitch_dn_max = pitch_up_max * FOLLOW_DOWN

    grid_entries = []
    for gy in spec["gy_list"]:
        for gx in spec["gx_list"]:
            tx, ty = float(AIM_TX[gx]), float(AIM_TY[gy])
            nx, ny = (gx - 4) / 4.0, (gy - 2) / 2.0
            yaw_z = math.radians(-(yaw_max if nx <= 0.0 else yaw_right) * nx)
            pitch_y = math.radians((pitch_up_max if ny <= 0.0 else pitch_dn_max) * ny)
            dx = 0.012 * abs(ny) + (0.014 * nx if nx > 0 else 0.0)
            dy = (-0.022 * nx) if nx < 0 else (-0.012 * nx)
            dz = (-0.014 * ny) if ny < 0 else (0.005 * ny)
            rot_mat = Matrix.Rotation(yaw_z, 4, "Z") @ Matrix.Rotation(pitch_y, 4, "Y")
            delta_m = Matrix.Translation(grip0 + Vector((dx, dy, dz))) @ rot_mat @ Matrix.Translation(-grip0)
            obj.matrix_world = delta_m @ orig_mw
            for p, pm in zip(pp_parts, pp_orig):
                p.matrix_world = delta_m @ pm
            bpy.context.view_layer.update()
            co_ndc = world_to_camera_view(scene, cam, delta_m @ muzzle0)
            mx = max(8.0, min(248.0, float(co_ndc.x * 256.0)))
            my = max(8.0, min(216.0, float((1.0 - co_ndc.y) * 224.0)))
            scene.render.filepath = os.path.join(w_out, f"aim_g{gy}_{gx}.png")
            bpy.ops.render.render(write_still=True)
            grid_entries.append({
                "gx": gx, "gy": gy, "tx": tx, "ty": ty,
                "muzzle_x": round(mx, 2), "muzzle_y": round(my, 2),
                "file": f"{wkey}/aim_g{gy}_{gx}.png",
            })

    obj.matrix_world = orig_mw
    obj.hide_render = True
    obj.hide_viewport = True

    extras = {}
    action_deltas = {
        "fire0": (Vector((-0.008, 0.0, 0.006)), math.radians(-8.0)),
        "fire1": (Vector((-0.004, 0.0, 0.003)), math.radians(-4.0)),
        "reload0": (Vector((-0.006, 0.008, -0.008)), math.radians(10.0)),
        "reload1": (Vector((-0.010, 0.014, -0.014)), math.radians(16.0)),
        "melee0": (Vector((0.025, 0.015, 0.005)), math.radians(18.0)),
        "melee1": (Vector((0.048, 0.030, -0.012)), math.radians(28.0)),
        "grenade0": (Vector((0.0, 0.0, -0.018)), math.radians(10.0)),
        "grenade1": (Vector((0.0, 0.0, -0.026)), math.radians(14.0)),
        "jump0": (Vector((0.0, 0.0, -0.016)), math.radians(4.0)),
        "jump1": (Vector((0.0, 0.0, +0.012)), math.radians(-4.0)),
    }
    obj.hide_render = False
    obj.hide_viewport = False
    for label, _, _, _ in spec["actions"]:
        off_v, pitch_a = action_deltas[label]
        delta_m = Matrix.Translation(grip0 + off_v) @ Matrix.Rotation(pitch_a, 4, "Y") @ Matrix.Translation(-grip0)
        obj.matrix_world = delta_m @ orig_mw
        for p, pm in zip(pp_parts, pp_orig):
            p.matrix_world = delta_m @ pm
        bpy.context.view_layer.update()
        co_ndc = world_to_camera_view(scene, cam, delta_m @ muzzle0)
        mx = max(8.0, min(248.0, float(co_ndc.x * 256.0)))
        my = max(8.0, min(216.0, float((1.0 - co_ndc.y) * 224.0)))
        scene.render.filepath = os.path.join(w_out, f"{label}.png")
        bpy.ops.render.render(write_still=True)
        extras[label] = {
            "muzzle_x": round(mx, 2), "muzzle_y": round(my, 2),
            "object": "PlasmaPistol_OpenCE", "file": f"{wkey}/{label}.png",
        }

    obj.hide_render = True
    obj.hide_viewport = True
    for p in pp_parts:
        p.hide_render = True
    print(f"[{wkey}] Rendered {len(grid_entries)} aim + {len(extras)} action Open CE poses in {time.time() - t0:.1f}s")
    return {
        "grid_shape": [len(spec["gx_list"]), len(spec["gy_list"])],
        "gx_list": spec["gx_list"],
        "gy_list": spec["gy_list"],
        "grid": grid_entries,
        "extras": extras,
        "split2p": None,
    }


def render_split2p_only(cfg: dict):
    """Render ONLY the 2P horizontal split-screen weapon overlay (256x112 @ 42 deg VFOV, PAR 7:6)."""
    wkey = cfg["key"]
    blend_path = os.path.join(BLENDER_SRC, cfg["blend_dir"], "scene.blend")
    bpy.ops.wm.open_mainfile(filepath=blend_path)
    scene = bpy.context.scene
    setup_cycles_common(scene)
    cam = bpy.data.objects["SourceFirstPersonCamera"]
    scene.camera = cam
    hide_all_poses()
    obj = bpy.data.objects[cfg["idle_obj"]]
    obj.hide_render = False
    obj.hide_viewport = False
    blender_camera_setup(scene, cam, mode="2p_hsplit")
    bpy.context.view_layer.update()
    sp_path = os.path.join(SPLIT_OUT, f"{wkey}_2p.png")
    scene.render.filepath = sp_path
    bpy.ops.render.render(write_still=True)
    print(f"[{wkey}] Rendered 2P Hor+ overlay -> {sp_path}")
    return f"split2p/{wkey}_2p.png"


def main():
    t_all = time.time()
    ALL9 = list(range(9))
    ALL5 = list(range(5))
    G5 = [0, 2, 4, 6, 8]
    G3 = [0, 2, 4]

    WEAPON_SPECS = [
        {
            "key": "assault_rifle",
            "blend_dir": "fp_assault_rifle",
            "idle_obj": "Pose_first-person-idle_0000",
            "gx_list": ALL9, "gy_list": ALL5,
            "yaw_left": 16.0, "yaw_right": 8.0, "pitch_up": 14.0, "dy_scale": 0.022,
            "render_split2p": True,
            "actions": [
                ("fire0", "Pose_first-person-firing_", 0.25, 0.0),
                ("fire1", "Pose_first-person-firing_", 0.70, 0.0),
                ("reload0", "Pose_first-person-reload-full_", 0.35, 0.0),
                ("reload1", "Pose_first-person-reload-full_", 0.70, 0.0),
                ("melee0", "Pose_first-person-melee_", 0.15, 0.0),
                ("melee1", "Pose_first-person-melee_", 0.85, 0.0),
                ("grenade0", "Pose_first-person-throw-grenade_", 0.12, 0.0),
                ("grenade1", "Pose_first-person-throw-grenade_", 0.82, 0.0),
                ("jump0", "Pose_first-person-moving_", 0.25, -0.020),
                ("jump1", "Pose_first-person-ready_", 0.75, +0.014),
            ],
        },
        {
            "key": "pistol",
            "blend_dir": "fp_pistol",
            "idle_obj": "Pose_first-person-idle_0000",
            "gx_list": ALL9, "gy_list": ALL5,
            "yaw_left": 20.0, "yaw_right": 14.0, "pitch_up": 16.0, "dy_scale": 0.026,
            "render_split2p": True,
            "actions": [
                ("fire0", "Pose_first-person-fire-1_", 0.25, 0.0),
                ("fire1", "Pose_first-person-fire-1_", 0.75, 0.0),
                ("reload0", "Pose_first-person-reload-full_", 0.35, 0.0),
                ("reload1", "Pose_first-person-reload-full_", 0.72, 0.0),
                ("melee0", "Pose_first-person-melee_", 0.12, 0.0),
                ("melee1", "Pose_first-person-melee_", 0.82, 0.0),
                ("grenade0", "Pose_first-person-throw-grenade_", 0.12, 0.0),
                ("grenade1", "Pose_first-person-throw-grenade_", 0.80, 0.0),
                ("jump0", "Pose_first-person-moving_", 0.25, -0.020),
                ("jump1", "Pose_first-person-ready_", 0.75, +0.014),
            ],
        },
        {
            "key": "plasma_rifle",
            "blend_dir": "fp_plasma_rifle",
            "idle_obj": "Pose_first-person-idle_0000",
            "gx_list": G5, "gy_list": G3,
            "yaw_left": 18.0, "yaw_right": 10.0, "pitch_up": 14.0, "dy_scale": 0.022,
            "render_split2p": True,
            "actions": [
                ("fire0", "Pose_first-person-fire-1_", 0.25, 0.0),
                ("fire1", "Pose_first-person-fire-1_", 0.70, 0.0),
                ("reload0", "Pose_first-person-overheating_", 0.50, 0.0),
                ("reload1", "Pose_first-person-overheated_", 0.45, 0.0),
                ("melee0", "Pose_first-person-melee_", 0.22, 0.0),
                ("melee1", "Pose_first-person-melee_", 0.88, 0.0),
                ("grenade0", "Pose_first-person-throw-grenade_", 0.22, 0.0),
                ("grenade1", "Pose_first-person-throw-grenade_", 0.85, 0.0),
                ("jump0", "Pose_first-person-moving_", 0.25, -0.020),
                ("jump1", "Pose_first-person-ready_", 0.75, +0.014),
            ],
        },
        {
            "key": "needler",
            "blend_dir": "fp_needler",
            "idle_obj": "Pose_first-person-idle_0000",
            "gx_list": G5, "gy_list": G3,
            "yaw_left": 8.0, "yaw_right": 6.0, "pitch_up": 4.0, "dy_scale": 0.010,
            "render_split2p": False,
            "actions": [
                ("fire0", "Pose_first-person-fire-1_", 0.33, 0.0),
                ("fire1", "Pose_first-person-fire-1_", 0.80, 0.0),
                ("reload0", "Pose_first-person-reload-full_", 0.35, 0.0),
                ("reload1", "Pose_first-person-reload-full_", 0.70, 0.0),
                ("melee0", "Pose_first-person-melee_", 0.18, 0.0),
                ("melee1", "Pose_first-person-melee_", 0.28, 0.0),
                ("grenade0", "Pose_first-person-throw-grenade_", 0.65, 0.0),
                ("grenade1", "Pose_first-person-throw-grenade_", 0.88, 0.0),
                ("jump0", "Pose_first-person-moving_", 0.25, -0.016),
                ("jump1", "Pose_first-person-moving_", 0.65, +0.012),
            ],
        },
        {
            "key": "sniper_rifle",
            "blend_dir": "fp_sniper_rifle",
            "idle_obj": "Pose_first-person-idle_0000",
            "gx_list": G5, "gy_list": G3,
            "yaw_left": 15.0, "yaw_right": 7.0, "pitch_up": 12.0, "dy_scale": 0.018,
            "render_split2p": True,
            "actions": [
                ("fire0", "Pose_first-person-fire-1_", 0.25, 0.0),
                ("fire1", "Pose_first-person-fire-1_", 0.70, 0.0),
                ("reload0", "Pose_first-person-reload-full_", 0.35, 0.0),
                ("reload1", "Pose_first-person-reload-full_", 0.72, 0.0),
                ("melee0", "Pose_first-person-melee_", 0.22, 0.0),
                ("melee1", "Pose_first-person-melee_", 0.82, 0.0),
                ("grenade0", "Pose_first-person-throw-grenade_", 0.12, 0.0),
                ("grenade1", "Pose_first-person-throw-grenade_", 0.85, 0.0),
                ("jump0", "Pose_first-person-moving_", 0.25, -0.020),
                ("jump1", "Pose_first-person-ready_", 0.75, +0.014),
            ],
        },
        {
            "key": "rocket_launcher",
            "blend_dir": "fp_rocket_launcher",
            "idle_obj": "Pose_first-person-idle_0000",
            "gx_list": G5, "gy_list": G3,
            "yaw_left": 14.0, "yaw_right": 6.5, "pitch_up": 11.0, "dy_scale": 0.016,
            "render_split2p": True,
            "actions": [
                ("fire0", "Pose_first-person-fire-1_", 0.25, 0.0),
                ("fire1", "Pose_first-person-fire-1_", 0.70, 0.0),
                ("reload0", "Pose_first-person-reload-full_", 0.35, 0.0),
                ("reload1", "Pose_first-person-reload-full_", 0.72, 0.0),
                ("melee0", "Pose_first-person-melee_", 0.10, 0.0),
                ("melee1", "Pose_first-person-melee_", 0.45, 0.0),
                ("grenade0", "Pose_first-person-throw-grenade_", 0.12, 0.0),
                ("grenade1", "Pose_first-person-throw-grenade_", 0.80, 0.0),
                ("jump0", "Pose_first-person-moving_", 0.25, -0.020),
                ("jump1", "Pose_first-person-ready_", 0.75, +0.014),
            ],
        },
    ]

    spartan_and_split_only = "--spartan-and-split-only" in sys.argv
    pp_only = "--plasma-pistol-only" in sys.argv
    fix_pp_needler = "--fix-pp-needler" in sys.argv
    test_center_only = "--test-center-pp-needler" in sys.argv
    meta_path = os.path.join(OUT_DIR, "weapon_meta.json")
    pp_spec = {
        "key": "plasma_pistol",
        "idle_obj": "Pose_first-person-idle_0000",
        "gx_list": [4] if test_center_only else G5,
        "gy_list": [2] if test_center_only else G3,
        "actions": [] if test_center_only else [(ak, "", 0.0, 0.0) for ak in ("fire0","fire1","reload0","reload1","melee0","melee1","grenade0","grenade1","jump0","jump1")],
    }
    if test_center_only:
        for spec in WEAPON_SPECS:
            if spec["key"] == "needler":
                s_c = dict(spec, gx_list=[4], gy_list=[2], actions=[])
                render_weapon(s_c)
        render_plasma_pistol_from_opence(pp_spec)
        return
    if fix_pp_needler and os.path.exists(meta_path):
        with open(meta_path, "r", encoding="utf-8") as f:
            meta_out = json.load(f)
        for spec in WEAPON_SPECS:
            if spec["key"] == "needler":
                meta_out["needler"] = render_weapon(spec)
        meta_out["plasma_pistol"] = render_plasma_pistol_from_opence(pp_spec)
    elif pp_only and os.path.exists(meta_path):
        with open(meta_path, "r", encoding="utf-8") as f:
            meta_out = json.load(f)
        meta_out["plasma_pistol"] = render_plasma_pistol_from_opence(pp_spec)
    elif spartan_and_split_only and os.path.exists(meta_path):
        with open(meta_path, "r", encoding="utf-8") as f:
            meta_out = json.load(f)
        for spec in WEAPON_SPECS:
            if spec.get("render_split2p", False):
                meta_out[spec["key"]]["split2p"] = render_split2p_only(spec)
        meta_out["spartan"] = render_spartan_poses()
    else:
        meta_out = {}
        for spec in WEAPON_SPECS:
            meta_out[spec["key"]] = render_weapon(spec)
        meta_out["plasma_pistol"] = render_plasma_pistol_from_opence(pp_spec)
        meta_out["spartan"] = render_spartan_poses()

    with open(meta_path, "w", encoding="utf-8") as f:
        json.dump(meta_out, f, indent=2)
    print(f"Done V4 Blender renders in {time.time() - t_all:.1f}s -> {meta_path}")


if __name__ == "__main__":
    main()
