#!/usr/bin/env python3
"""Render the Classic 2001 OG Xbox Halo CE 3D Orbital Halo Ring Looping Backdrop (24 frames)
in Blender 5.2 using authentic Xbox ui.map textures extracted by install_xbox.py:
  - halo_outer_ring.png (scenery\\halo\\bitmaps\\halo outer ring) — gunmetal hull domes & greebles
  - halo_inner_ring.png (scenery\\halo\\bitmaps\\halo inner ring) — oceans, continents & clouds
  - galaxy.png          (sky\\sky_x10\\bitmaps\\galaxy)           — cyan-teal Milky Way nebula
  - stars_ui.png        (sky\\space\\bitmaps\\stars)             — starfield backdrop
  - threshold_ui.png    (sky\\planets\\threshold space)          — shadowed gas giant arc
Outputs build/menu_ring/ring_00.png .. ring_23.png (256x224 @ 7:6 PAR).
"""
import math
import os
import sys
import time

import bpy
from mathutils import Vector
import numpy as np

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)

from aspect_config import NES_PAR_DEN, NES_PAR_NUM  # noqa: E402

ROOT = os.path.dirname(SCRIPT_DIR)
MENU_DIR = os.path.join(ROOT, "build", "menu_ring")
TEX_DIR = os.path.join(MENU_DIR, "textures")
os.makedirs(MENU_DIR, exist_ok=True)


def tex_path(primary: str, fallback: str) -> str:
    p = os.path.join(TEX_DIR, primary)
    return p if os.path.exists(p) else os.path.join(TEX_DIR, fallback)


def clear_scene():
    bpy.ops.wm.read_factory_settings(use_empty=True)


def make_strip_material(name: str, img_path: str):
    """Lush blue-ocean, emerald-continent, white-cloud inner Halo surface matching OG Xbox UI."""
    mat = bpy.data.materials.new(name=name)
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.inputs["Roughness"].default_value = 0.52
    bsdf.inputs["Metallic"].default_value = 0.05

    tex = nt.nodes.new("ShaderNodeTexImage")
    tex.image = bpy.data.images.load(img_path)

    # Boost saturation & contrast slightly so green land, cobalt oceans, and clouds pop on NES
    bc = nt.nodes.new("ShaderNodeBrightContrast")
    bc.inputs["Bright"].default_value = 0.06
    bc.inputs["Contrast"].default_value = 0.24

    nt.links.new(tex.outputs["Color"], bc.inputs["Color"])
    nt.links.new(bc.outputs["Color"], bsdf.inputs["Base Color"])
    bsdf.inputs["Emission Strength"].default_value = 0.92
    nt.links.new(bc.outputs["Color"], bsdf.inputs["Emission Color"])
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    return mat


def make_hull_material(name: str, img_path: str):
    """Authentic dark gunmetal Forerunner superstructure outer hull (halo outer ring bitmap)."""
    mat = bpy.data.materials.new(name=name)
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.inputs["Metallic"].default_value = 0.65
    bsdf.inputs["Roughness"].default_value = 0.36

    if os.path.exists(img_path):
        tex = nt.nodes.new("ShaderNodeTexImage")
        tex.image = bpy.data.images.load(img_path)
        tint = nt.nodes.new("ShaderNodeMix")
        tint.data_type = "RGBA"
        tint.blend_type = "MULTIPLY"
        tint.inputs["Factor"].default_value = 1.0
        # Cool steel-slate tint matching OG Xbox outer ring metal plates & domes
        tint.inputs["B"].default_value = (0.76, 0.88, 0.96, 1.0)
        nt.links.new(tex.outputs["Color"], tint.inputs["A"])
        nt.links.new(tint.outputs["Result"], bsdf.inputs["Base Color"])
        bsdf.inputs["Emission Strength"].default_value = 0.38
        nt.links.new(tint.outputs["Result"], bsdf.inputs["Emission Color"])
    else:
        bsdf.inputs["Base Color"].default_value = (0.28, 0.44, 0.68, 1.0)
        bsdf.inputs["Emission Color"].default_value = (0.08, 0.22, 0.48, 1.0)
        bsdf.inputs["Emission Strength"].default_value = 0.36

    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    return mat


def make_billboard_material(name: str, img_path: str, emit: float = 0.55):
    mat = bpy.data.materials.new(name=name)
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.inputs["Roughness"].default_value = 1.0

    tex = nt.nodes.new("ShaderNodeTexImage")
    tex.image = bpy.data.images.load(img_path)

    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.color_ramp.elements[0].position = 0.48
    ramp.color_ramp.elements[0].color = (0, 0, 0, 1)
    ramp.color_ramp.elements[1].position = 0.56
    ramp.color_ramp.elements[1].color = (1, 1, 1, 1)

    nt.links.new(tex.outputs["Alpha"], ramp.inputs["Fac"])
    nt.links.new(ramp.outputs["Color"], bsdf.inputs["Alpha"])
    nt.links.new(tex.outputs["Color"], bsdf.inputs["Base Color"])
    bsdf.inputs["Emission Strength"].default_value = emit
    nt.links.new(tex.outputs["Color"], bsdf.inputs["Emission Color"])
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    return mat


def build_halo_ring_mesh(radius: float = 22.0, width: float = 5.4, thickness: float = 0.72, segs: int = 144):
    """Build beveled 3D Halo ring band with seamless UVs on BOTH inner Earth & outer hull walls."""
    mesh = bpy.data.meshes.new("HaloRingMesh")
    hw = width * 0.5
    bw = width * 0.54
    prof = [
        (0.0, -hw),        # 0: inner landscape left
        (0.0, +hw),        # 1: inner landscape right
        (0.12, +bw),       # 2: rim wall right
        (thickness, +bw),  # 3: outer hull right
        (thickness, -bw),  # 4: outer hull left
        (0.12, -bw),       # 5: rim wall left
    ]
    n_p = len(prof)
    verts = []
    for i in range(segs + 1):
        ang = 2.0 * math.pi * (i / float(segs))
        ca, sa = math.cos(ang), math.sin(ang)
        for dr, dz in prof:
            rr = radius + dr
            verts.append((rr * ca, rr * sa, dz))

    # Material 0 = inner Earth band (p_i==0), Material 1 = outer hull panels & bevels (p_i in 1..5)
    faces = []
    mat_idx = []
    face_uvs = []
    u_reps_inner = 8.0
    u_reps_outer = 16.0
    for i in range(segs):
        row0 = i * n_p
        row1 = (i + 1) * n_p
        u0_in = (i / float(segs)) * u_reps_inner
        u1_in = ((i + 1) / float(segs)) * u_reps_inner
        u0_out = (i / float(segs)) * u_reps_outer
        u1_out = ((i + 1) / float(segs)) * u_reps_outer
        for p_i in range(n_p):
            p_n = (p_i + 1) % n_p
            v00 = row0 + p_i
            v01 = row0 + p_n
            v11 = row1 + p_n
            v10 = row1 + p_i
            faces.append((v00, v01, v11, v10))
            if p_i == 0:
                mat_idx.append(0)
                face_uvs.append([(u0_in, 0.04), (u0_in, 0.96), (u1_in, 0.96), (u1_in, 0.04)])
            elif p_i == 3:
                # Full outer metallic hull plate with domes (halo_outer_ring.png)
                mat_idx.append(1)
                face_uvs.append([(u0_out, 0.04), (u0_out, 0.96), (u1_out, 0.96), (u1_out, 0.04)])
            else:
                mat_idx.append(1)
                face_uvs.append([(u0_out, 0.01), (u0_out, 0.14), (u1_out, 0.14), (u1_out, 0.01)])

    mesh.from_pydata(verts, [], faces)
    uv_layer = mesh.uv_layers.new(name="UVMap")
    for poly in mesh.polygons:
        poly.use_smooth = True
        poly.material_index = mat_idx[poly.index]
        for k, li in enumerate(poly.loop_indices):
            uv_layer.data[li].uv = face_uvs[poly.index][k]
    mesh.update()
    return mesh


def setup_starfield_world(scene, stars_path: str):
    """Deep black cosmos with crisp ui.map stars (galaxy nebula rendered cleanly on an orbital plane)."""
    world = bpy.data.worlds.new("HaloSpaceWorld")
    scene.world = world
    world.use_nodes = True
    nt = world.node_tree
    nt.nodes.clear()

    out = nt.nodes.new("ShaderNodeOutputWorld")
    bg = nt.nodes.new("ShaderNodeBackground")
    bg.inputs["Strength"].default_value = 0.95

    tex_coord = nt.nodes.new("ShaderNodeTexCoord")
    map_s = nt.nodes.new("ShaderNodeMapping")
    map_s.inputs["Scale"].default_value = (14.0, 14.0, 14.0)
    env_s = nt.nodes.new("ShaderNodeTexEnvironment")
    env_s.image = bpy.data.images.load(stars_path)
    env_s.interpolation = "Linear"

    nt.links.new(tex_coord.outputs["Generated"], map_s.inputs["Vector"])
    nt.links.new(map_s.outputs["Vector"], env_s.inputs["Vector"])
    nt.links.new(env_s.outputs["Color"], bg.inputs["Color"])
    nt.links.new(bg.outputs["Background"], out.inputs["Surface"])


def make_galaxy_material(name: str, img_path: str):
    mat = bpy.data.materials.new(name=name)
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    add_sh = nt.nodes.new("ShaderNodeAddShader")
    transp = nt.nodes.new("ShaderNodeBsdfTransparent")
    emit = nt.nodes.new("ShaderNodeEmission")
    emit.inputs["Strength"].default_value = 0.78

    tex = nt.nodes.new("ShaderNodeTexImage")
    tex.image = bpy.data.images.load(img_path)
    tex.extension = "CLIP"

    nt.links.new(tex.outputs["Color"], emit.inputs["Color"])
    nt.links.new(transp.outputs["BSDF"], add_sh.inputs[0])
    nt.links.new(emit.outputs["Emission"], add_sh.inputs[1])
    nt.links.new(add_sh.outputs["Shader"], out.inputs["Surface"])
    return mat


def main():
    t0 = time.time()
    test_single = "--test-single" in sys.argv
    inner_tex = tex_path("halo_inner_ring.png", "ring_seamless.png")
    outer_tex = tex_path("halo_outer_ring.png", "halo_outer_ring.png")
    stars_tex = tex_path("stars_ui.png", "stars.png")
    galaxy_tex = tex_path("galaxy.png", "galaxy.png")
    thresh_tex = tex_path("threshold_ui.png", "threshold.png")

    clear_scene()
    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = 8
    scene.cycles.use_adaptive_sampling = True
    scene.cycles.max_bounces = 2
    scene.cycles.transparent_max_bounces = 4
    scene.cycles.use_denoising = False

    scene.render.resolution_x = 256
    scene.render.resolution_y = 224
    scene.render.resolution_percentage = 100
    scene.render.pixel_aspect_x = float(NES_PAR_NUM)
    scene.render.pixel_aspect_y = float(NES_PAR_DEN)
    scene.render.film_transparent = False
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGB"
    scene.view_settings.view_transform = "Standard"
    scene.view_settings.look = "None"
    scene.view_settings.exposure = 0.0

    setup_starfield_world(scene, stars_tex)

    # 1. Monumental 2001 OG Xbox Halo Ring:
    #    Camera sits outside near the foreground arc: massive outer metallic hull on left/bottom,
    #    peeking across into the glowing Earth/Ocean inner band rising up the right!
    ring_mesh = build_halo_ring_mesh(radius=18.0, width=7.2, thickness=0.78, segs=144)
    ring_mesh.materials.append(make_strip_material("HaloRingInner", inner_tex))
    ring_mesh.materials.append(make_hull_material("HaloRingHull", outer_tex))

    ring_pivot = bpy.data.objects.new("HaloRingPivot", None)
    scene.collection.objects.link(ring_pivot)
    ring_obj = bpy.data.objects.new("HaloRing", ring_mesh)
    scene.collection.objects.link(ring_obj)
    ring_obj.parent = ring_pivot

    # Mirrored OG Xbox diagonal sweep: massive close outer hull on left/center -> bottom bend ->
    # inner Earth terrain climbing almost vertically up the right side!
    base_loc = Vector((0.8, 22.8, 13.6))
    base_rot = (math.radians(72.0), math.radians(58.0), math.radians(32.0))
    ring_pivot.location = base_loc
    ring_pivot.rotation_euler = base_rot

    # 2. Glowing Cyan Milky Way Nebula quad in upper-right behind Ring + shadowed Threshold bottom-left
    if os.path.exists(galaxy_tex):
        bpy.ops.mesh.primitive_plane_add(size=1.0, location=(24.0, 92.0, 34.0))
        gal_obj = bpy.context.active_object
        gal_obj.name = "GalaxyBackdrop"
        gal_obj.scale = (88.0, 26.0, 1.0)
        gal_obj.rotation_euler = (math.radians(90.0), 0.0, math.radians(-22.0))
        gal_obj.data.materials.append(make_galaxy_material("GalaxyMat", galaxy_tex))

    bpy.ops.mesh.primitive_plane_add(size=36.0, location=(-21.0, 62.0, -17.5))
    thresh_obj = bpy.context.active_object
    thresh_obj.name = "Threshold"
    thresh_obj.rotation_euler = (math.radians(90.0), 0.0, math.radians(-16.0))
    thresh_obj.data.materials.append(
        make_billboard_material("ThresholdMat", thresh_tex, emit=0.22)
    )

    # 3. Oblique Sunlight illuminating outer hull greebles & inner continents
    sun_data = bpy.data.lights.new("HaloSun", type="SUN")
    sun_data.energy = 5.0
    sun_data.color = (0.96, 0.98, 1.0)
    sun_obj = bpy.data.objects.new("HaloSun", sun_data)
    sun_obj.rotation_euler = (math.radians(42.0), math.radians(-32.0), math.radians(-58.0))
    scene.collection.objects.link(sun_obj)

    fill_data = bpy.data.lights.new("ThresholdFill", type="SUN")
    fill_data.energy = 1.6
    fill_data.color = (0.38, 0.68, 1.0)
    fill_obj = bpy.data.objects.new("ThresholdFill", fill_data)
    fill_obj.rotation_euler = (math.radians(-25.0), math.radians(45.0), math.radians(130.0))
    scene.collection.objects.link(fill_obj)

    cam_data = bpy.data.cameras.new("MenuCam")
    cam_data.lens = 24.0
    cam_data.sensor_fit = "HORIZONTAL"
    cam_data.clip_end = 500.0
    cam_obj = bpy.data.objects.new("MenuCam", cam_data)
    scene.collection.objects.link(cam_obj)
    scene.camera = cam_obj

    n_frames = 24
    indices = [0, 8, 16] if test_single else list(range(n_frames))
    for fi in indices:
        ang = 2.0 * math.pi * (fi / float(n_frames))
        # Exact 1/4 revolution (= 2 inner / 4 outer seamless UV repeats -> 0.0s seam on loop!)
        ring_obj.rotation_euler = (0.0, 0.0, ang / 4.0)

        # Smooth OG Xbox orbital roll sway returning seamlessly every 24 frames
        ring_pivot.rotation_euler = (
            base_rot[0] + math.radians(7.0) * math.sin(ang),
            base_rot[1] + math.radians(13.0) * math.sin(ang),
            base_rot[2] + math.radians(10.0) * math.cos(ang),
        )

        cam_pos = Vector((math.sin(ang) * 0.70, 0.0, math.cos(ang) * 0.35))
        cam_obj.location = cam_pos
        target = Vector((0.0, 22.0, 0.0))
        direction = (target - cam_pos).normalized()
        cam_obj.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()

        out_png = os.path.join(MENU_DIR, f"ring_{fi:02d}.png")
        scene.render.filepath = out_png
        bpy.ops.render.render(write_still=True)

    print(f"Rendered {len(indices)} OG Xbox 3D Halo Ring loop frames into {MENU_DIR} in {time.time() - t0:.1f}s")


if __name__ == "__main__":
    main()
