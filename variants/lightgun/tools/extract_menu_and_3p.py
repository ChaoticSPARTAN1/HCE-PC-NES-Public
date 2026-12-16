#!/usr/bin/env python3
"""Extract authentic Open CE textures (Halo Ring, Threshold, Basis, Stars) and
the 3P MA5B Assault Rifle model + texture directly from assets-source/beavercreek.map
for Blender 5.2 rendering.
"""
import argparse
import hashlib
import sys
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "vendor" / "opence"))

from installer import bitmaps, cache, gameplay, inputs, layouts, materials, models, tagrecords  # noqa: E402

bitmaps.pillow_image = lambda: Image


def main():
    ap = argparse.ArgumentParser(description="Extract Halo Ring textures & 3P Assault Rifle from beavercreek.map")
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

    tex_dir = build_dir / "menu_ring" / "textures"
    tex_dir.mkdir(parents=True, exist_ok=True)

    def save_bitm(tag_path: str, out_path: Path):
        t = next(x for x in doc.tags if x.group == "bitm" and x.path == tag_path)
        rec = bitmaps.records(doc, t.datum, schemas)[0]
        dec = bitmaps.decode_plane(doc, rec, external=None, palette=p8_pal)
        im = Image.frombytes("RGBA", (dec["width"], dec["height"]), dec["rgba"])
        im.save(out_path)
        print(f"Saved {tag_path} ({dec['width']}x{dec['height']}) -> {out_path}")

    save_bitm(r"sky\ring\ring clear afternoon", tex_dir / "ring.png")
    save_bitm(r"sky\planets\threshold clear afternoon", tex_dir / "threshold.png")
    save_bitm(r"sky\planets\basis clear afternoon", tex_dir / "basis.png")
    save_bitm(r"sky\clear afternoon\bitmaps\stars", tex_dir / "stars.png")

    # Export 3P MA5B Assault Rifle (geometries super-high body parts only, skip flat decal/flash cards)
    ar_tag = next(x for x in doc.tags if x.group == "mode" and x.path == r"weapons\assault rifle\assault rifle")
    m = models.decode_model(doc, ar_tag.datum, schemas, lambda: False)
    mf = gameplay._fields(m.metadata.fields)
    us = float(gameplay._one(mf, "base map u scale") or 1.0)
    vs = float(gameplay._one(mf, "base map v scale") or 1.0)
    sel = {
        gameplay._one(gameplay._fields(gameplay._fields(r)["permutations"][0]), "super high")
        for r in mf["regions"]
    }

    # Check actual shaders for parts 0..1
    sh_rows = mf["shaders"]
    ar_tex_out = build_dir / "blender_renders" / "spartan_ar_3p.png"
    ar_obj_out = build_dir / "blender_renders" / "spartan_ar_3p.obj"
    ar_tex_out.parent.mkdir(parents=True, exist_ok=True)
    # Use assault rifle_fp texture if referenced by shader 1/2, else card texture
    chosen_bitm = r"weapons\assault rifle\fp\bitmaps\assault rifle_fp"
    for si in (1, 2):
        sref = gameplay._fields(sh_rows[si])["shader"]
        st = tagrecords.read_tag(doc, sref["datum"], schemas, lambda: False)
        sf = {f["name"]: f for f in st.fields}
        if "base map" in sf and sf["base map"]["dependency"]["path"]:
            print(f"AR shader {si} base map: {sf['base map']['dependency']['path']}")
            if si == 1:
                chosen_bitm = sf["base map"]["dependency"]["path"]
    save_bitm(chosen_bitm, ar_tex_out)

    # Export OBJ with vertices, UVs, and normals for body parts (parts 0 and 1, excluding decal quads)
    obj_lines = ["# Open CE 3P Assault Rifle exported from beavercreek.map"]
    v_off = 1
    xs_all = []
    for pi, pt in enumerate(m.parts):
        if pt.geometry not in sel or len(pt.positions) < 20:
            continue
        for px, py, pz in pt.positions:
            obj_lines.append(f"v {px:.6f} {py:.6f} {pz:.6f}")
            xs_all.append((px, py, pz))
        for u, v in pt.texture_uv:
            obj_lines.append(f"vt {u * us:.6f} {1.0 - v * vs:.6f}")
        for a, b, c in pt.triangles():
            if a == b or b == c or a == c:
                continue
            ia, ib, ic = v_off + a, v_off + b, v_off + c
            obj_lines.append(f"f {ia}/{ia} {ib}/{ib} {ic}/{ic}")
        v_off += len(pt.positions)

    ar_obj_out.write_text("\n".join(obj_lines) + "\n", encoding="utf-8")
    xs = [p[0] for p in xs_all]
    ys = [p[1] for p in xs_all]
    zs = [p[2] for p in xs_all]
    print(
        f"Exported 3P Assault Rifle ({v_off-1} verts): "
        f"X=[{min(xs):.3f},{max(xs):.3f}] Y=[{min(ys):.3f},{max(ys):.3f}] Z=[{min(zs):.3f},{max(zs):.3f}]"
    )


if __name__ == "__main__":
    main()
