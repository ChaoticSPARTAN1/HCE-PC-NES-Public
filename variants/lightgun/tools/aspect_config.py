"""Canonical NTSC NES 4:3 CRT & 2-Player Split-Screen Aspect Ratio / FOV Geometry.

NTSC NES PPU outputs 256x224 active pixels displayed at 4:3 CRT Display Aspect Ratio
(Pixel Aspect Ratio PAR = 7/6 = 1.1667, within 2% of hardware 8:7).
All 1P world raytracing, 1P Blender weapon rendering, 2P split-screen projections,
and mobile/MP4 CRT outputs share these exact constants so 3D circles, spheres,
and Halo CE first-person weapons keep authentic proportions with zero stretching.
"""
from __future__ import annotations

import math

NES_W = 256
NES_H = 224

# Exact 4:3 CRT Pixel Aspect Ratio on 256x224 (256 * 7/6 / 224 = 4/3)
NES_PAR_NUM = 7
NES_PAR_DEN = 6
NES_PAR = NES_PAR_NUM / NES_PAR_DEN  # 1.1666666666666667

# Mobile / MP4 exact 4:3 CRT output dimensions (3x vertical, 3.5x horizontal = 896x672)
OUT_43_W = 896
OUT_43_H = 672

# 1P Full-Screen (256x224 @ 4:3 DAR): Halo CE 70.0 deg Horizontal FOV
HFOV_1P_DEG = 70.0
VFOV_1P_DEG = math.degrees(2.0 * math.atan(math.tan(math.radians(HFOV_1P_DEG * 0.5)) * (3.0 / 4.0)))  # 55.4129 deg

# 2P Horizontal Split-Screen (256x112 per viewport @ 8:3 DAR): Halo CE Hor+ framing
SPLIT_W = 256
SPLIT_H = 112
VFOV_2P_DEG = 42.0
HFOV_2P_DEG = math.degrees(2.0 * math.atan(math.tan(math.radians(VFOV_2P_DEG * 0.5)) * (8.0 / 3.0)))  # 91.3446 deg


def focal_lengths(mode: str, width: int, height: int) -> tuple[float, float, float, float]:
    """Return (fx, fy, hfov_deg, vfov_deg) in raster pixel units accounting for NES PAR = 7/6.
    Note: physical vertical-to-horizontal pixel scale requires fy = fx * PAR so world circles remain round on 4:3 CRT.
    """
    if mode == "1p":
        fx = (width * 0.5) / math.tan(math.radians(HFOV_1P_DEG * 0.5))
        fy = fx * NES_PAR
        return fx, fy, HFOV_1P_DEG, VFOV_1P_DEG
    if mode == "2p_hsplit":
        fy = (height * 0.5) / math.tan(math.radians(VFOV_2P_DEG * 0.5))
        fx = fy / NES_PAR
        return fx, fy, HFOV_2P_DEG, VFOV_2P_DEG
    raise ValueError(f"Unknown aspect mode: {mode!r}")


def blender_camera_setup(scene, cam_obj, mode: str = "1p") -> None:
    """Configure Blender render resolution, pixel aspect (7:6), and lens/FOV for exact Halo CE 4:3 CRT parity."""
    scene.render.pixel_aspect_x = float(NES_PAR_NUM)
    scene.render.pixel_aspect_y = float(NES_PAR_DEN)
    cam_obj.data.clip_start = 0.005

    if mode == "1p":
        scene.render.resolution_x = NES_W
        scene.render.resolution_y = NES_H
        cam_obj.data.sensor_fit = "VERTICAL"
        cam_obj.data.angle_y = math.radians(VFOV_1P_DEG)
    elif mode == "2p_hsplit":
        scene.render.resolution_x = SPLIT_W
        scene.render.resolution_y = SPLIT_H
        cam_obj.data.sensor_fit = "VERTICAL"
        cam_obj.data.angle_y = math.radians(VFOV_2P_DEG)
    else:
        raise ValueError(f"Unknown aspect mode: {mode!r}")


def scale_to_crt_43(pil_img, resample=None):
    """Resize a raw 256x224 (or N*256 x M*224) image to crisp 4:3 CRT pixels (896x672 or proportional)."""
    from PIL import Image
    if resample is None:
        resample = Image.Resampling.NEAREST
    w, h = pil_img.size
    target_w = int(round(h * (4.0 / 3.0)))
    # Preserve clean integer multiples if standard 256x224
    if w == NES_W and h == NES_H:
        return pil_img.resize((OUT_43_W, OUT_43_H), resample)
    return pil_img.resize((target_w, h), resample)
