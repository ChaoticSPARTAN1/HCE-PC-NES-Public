#!/usr/bin/env python3
"""Extract genuine Open CE VFX bitmaps and Plasma Pistol FP model/textures directly from
assets-source/beavercreek.map for NES 4x4 Bayer dithering and Blender 5.2 FP rendering.
"""
import argparse
import hashlib
import sys
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "vendor" / "opence"))

from installer import bitmaps, cache, gameplay, inputs, layouts, models  # noqa: E402

bitmaps.pillow_image = lambda: Image


def main():
    ap = argparse.ArgumentParser(description="Extract Open CE VFX bitmaps & Plasma Pistol FP model from beavercreek.map")
    ap.add_argument("--beavercreek-map", default=str(ROOT / "assets-source" / "beavercreek.map"))
    ap.add_argument("--build-dir", default=str(ROOT / "build"))
    args = ap.parse_args()

    map_path = Path(args.beavercreek_map).resolve()
    build_dir = Path(args.build_dir).resolve()
    h = hashlib.sha256(map_path.read_bytes()).hexdigest()
    item = inputs.InputFile("xbox/beavercreek.map", map_path, 5, "beavercreek", 1, None)
    doc = cache.read_cache(inputs._observe(item), h)
    schemas = layouts.LayoutCatalog()

    p8_path = ROOT / "vendor" / "opence" / "assets-local" / "codecs" / "p8" / "p8-normal.argb"
    p8_pal = bitmaps.P8Palette(p8_path.read_bytes(), hashlib.sha256(p8_path.read_bytes()).hexdigest())

    vfx_dir = build_dir / "opence_vfx"
    vfx_dir.mkdir(parents=True, exist_ok=True)

    def save_bitm_planes(tag_path: str, out_names: list[str]):
        t = next(x for x in doc.tags if x.group == "bitm" and x.path == tag_path)
        recs = bitmaps.records(doc, t.datum, schemas)
        for idx, name in enumerate(out_names):
            rec = recs[min(idx, len(recs) - 1)]
            dec = bitmaps.decode_plane(doc, rec, external=None, palette=p8_pal)
            im = Image.frombytes("RGBA", (dec["width"], dec["height"]), dec["rgba"])
            out_p = vfx_dir / name
            im.save(out_p)
            print(f"Saved {tag_path} [{idx}] ({dec['width']}x{dec['height']}) -> {out_p.name}")

    VFX_BITMS = [
        (r"effects\particles\flash\bitmaps\flash h ar fp",           ["flash_ar_0.png", "flash_ar_1.png"]),
        (r"effects\particles\flash\bitmaps\flash h pistol",          ["flash_pistol_0.png"]),
        (r"effects\particles\flash\bitmaps\flash h generic muzzle",  ["flash_unsc_0.png"]),
        (r"effects\particles\energy\bitmaps\flash c generic muzzle", ["flash_cov_0.png", "flash_cov_1.png"]),
        (r"effects\particles\flash\bitmaps\fire cloud",              ["fire_cloud_0.png", "fire_cloud_1.png"]),
        (r"effects\particles\flash\bitmaps\burning flame",           ["burning_flame_0.png"]),
        (r"effects\particles\flash\bitmaps\sparks",                  ["sparks_0.png"]),
        (r"weapons\sniper rifle\bitmaps\sniper contrail",            ["sniper_contrail.png"]),
        (r"weapons\rocket launcher\bitmaps\exhaust contrail",        ["rocket_exhaust.png"]),
        (r"weapons\plasma rifle\bitmaps\plasma rifle contrail",      ["plasma_contrail.png"]),
        (r"weapons\needler\bitmaps\needler contrail",                ["needler_contrail.png"]),
        (r"weapons\plasma pistol\bitmaps\pistol charged contrail",   ["pp_contrail.png"]),
        (r"weapons\frag grenade\bitmaps\frag grenade",               ["frag_grenade.png"]),
        (r"weapons\plasma pistol\bitmaps\plasma pistol",             ["plasma_pistol.png"]),
        (r"weapons\plasma pistol\bitmaps\pp display",                ["pp_display.png"]),
    ]
    for tag_path, names in VFX_BITMS:
        save_bitm_planes(tag_path, names)

    # Export Open CE Plasma Pistol FP model parts (shaders 0/1 shell, shader 2 luminous core, shader 3 gauge)
    pp_tag = next(x for x in doc.tags if x.group == "mode" and x.path == r"weapons\plasma pistol\fp\fp")
    m = models.decode_model(doc, pp_tag.datum, schemas, lambda: False)
    mf = gameplay._fields(m.metadata.fields)
    us = float(gameplay._one(mf, "base map u scale") or 1.0)
    vs = float(gameplay._one(mf, "base map v scale") or 1.0)

    def write_part_obj(part_indices, out_name: str):
        lines = [f"# Open CE Plasma Pistol FP parts {part_indices}"]
        v_off = 1
        pts_all = []
        for pi in part_indices:
            pt = m.parts[pi]
            for px, py, pz in pt.positions:
                lines.append(f"v {px:.6f} {py:.6f} {pz:.6f}")
                pts_all.append((px, py, pz))
            for u, v in pt.texture_uv:
                lines.append(f"vt {u * us:.6f} {1.0 - v * vs:.6f}")
            for a, b, c in pt.triangles():
                if a == b or b == c or a == c:
                    continue
                ia, ib, ic = v_off + a, v_off + b, v_off + c
                lines.append(f"f {ia}/{ia} {ib}/{ib} {ic}/{ic}")
            v_off += len(pt.positions)
        (vfx_dir / out_name).write_text("\n".join(lines) + "\n", encoding="utf-8")
        xs = [p[0] for p in pts_all]
        ys = [p[1] for p in pts_all]
        zs = [p[2] for p in pts_all]
        print(f"Exported {out_name} ({v_off-1} verts): X=[{min(xs):.3f},{max(xs):.3f}] Y=[{min(ys):.3f},{max(ys):.3f}] Z=[{min(zs):.3f},{max(zs):.3f}]")

    write_part_obj([0, 1], "fp_pp_shell.obj")
    write_part_obj([2], "fp_pp_luminous.obj")
    write_part_obj([3], "fp_pp_gauge.obj")


if __name__ == "__main__":
    main()
