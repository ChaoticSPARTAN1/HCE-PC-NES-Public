"""Build build/haloce.nes: generate tables/CHR, assemble every .s under src/, link."""
import pathlib
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
BIN = ROOT / "tools-local" / "cc65-src" / "bin"
OBJ = ROOT / "build" / "obj"
OUT = ROOT / "build" / ("haloce_quick.nes" if "--quick" in sys.argv else "haloce.nes")


def run(cmd):
    r = subprocess.run([str(c) for c in cmd], capture_output=True, text=True)
    if r.returncode:
        sys.stdout.write(r.stdout + r.stderr)
        raise SystemExit(f"failed: {' '.join(map(str, cmd))}")
    if r.stderr.strip():
        sys.stdout.write(r.stderr)


def sources():
    srcs = sorted((ROOT / "src").rglob("*.s"))
    audio_real = (ROOT / "src" / "audio" / "driver.s").exists() and "--stub-audio" not in sys.argv
    out = []
    for s in srcs:
        rel = s.relative_to(ROOT / "src").as_posix()
        if rel == "audio_stub.s" and audio_real:
            continue
        if rel.startswith("audio/") and not audio_real:
            continue
        if rel.startswith("audio/test") or rel.startswith("tests/"):
            continue
        if rel == "gen/audio/audio_data.s" and audio_real:
            out.append(s)
            continue
        if rel.startswith("gen/") and rel not in ("gen/tables.s", "gen/gtables.s", "gen/mapscale.s") and "--assets" not in sys.argv:
            continue
        if rel.startswith("ui/") and "--no-ui" in sys.argv:
            continue
        if "/" in rel and rel.split("/")[0] not in ("core", "engine", "game", "gen", "audio", "ui"):
            continue
        out.append(s)
    spr = ROOT / "src" / "gen" / "sprites.s"
    if spr.exists():
        # world sprites stay in BANK02 with oam.s; first-person frames are too big
        # for it: single-view ones go to BANK15, split-view ones to BANK32 (fpdraw.inc)
        import re
        head, chunks, cur = [], [], None
        for line in spr.read_text().split(chr(10)):
            m = re.match(r"^([A-Za-z_][A-Za-z0-9_]*):", line)
            if m:
                cur = [m.group(1), [line]]
                chunks.append(cur)
            elif cur:
                cur[1].append(line)
            else:
                head.append(line)
        fp = re.compile(r"^(wpn_|wpns_|mel_|mels_|gren_|grens_|obj_|objs_|weapon_frame|weapon_cells|weapon_r3|"
                        r"weapon_alt|weapon_flick|melee_|grenade_frame|grenade_cells|grenade_r3|grenade_flick|"
                        r"objective_frame|objective_cells|objective_r3|objective_flick)")
        split = re.compile(r"^(wpns_|mels_|grens_|objs_)|_split$")
        # tables the code reads that an older sprites.s may lack: safe stand-ins
        # (normal reticle; no body + gun composites, so bodies and drops draw apart)
        names = {n for n, _ in chunks}
        if "reticle_red_table" not in names and "reticle_table" in names:
            rt = next(l for n, l in chunks if n == "reticle_table")
            chunks.append(["reticle_red_table", [".export reticle_red_table",
                           "reticle_red_table:"] + [l for l in rt[1:] if l.strip().startswith(".word")]])
            print("sprites.s: no reticle_red_table yet - normal reticle stands in")
        if "body_gun_table" not in names:
            chunks.append(["body_gun_table", [".export body_gun_table", "body_gun_table:",
                           "    .word 0, 0, 0, 0, 0, 0, 0, 0, 0, 0"]])
            print("sprites.s: no body_gun_table yet - bodies and their guns draw apart")
        parts = {"BANK02": [], "BANK15": [], "BANK32": []}
        for name, lines in chunks:
            seg = "BANK02" if not fp.match(name) else ("BANK32" if split.search(name) else "BANK15")
            parts[seg] += lines
        for seg, lines in parts.items():
            text = chr(10).join(head).replace('.segment "RODATA"', f'.segment "{seg}"') + chr(10) + chr(10).join(lines) + chr(10)
            f = ROOT / "build" / f"sprites_{seg.lower()}.s"
            f.write_text(text)
            out.append(f)
    if (ROOT / "src" / "gen" / "maps.s").exists():
        subprocess.run([sys.executable, str(ROOT / "tools" / "bank_maps.py")], check=True)
        out.append(ROOT / "build" / "maps_banked.s")
        if (ROOT / "src" / "gen" / "nav.s").exists() and "--no-nav" not in sys.argv:
            out.append(ROOT / "build" / "nav_banked.s")
    return out


def main():
    subprocess.run([sys.executable, str(ROOT / "tools" / "gen_tables.py")], check=True)
    subprocess.run([sys.executable, str(ROOT / "tools" / "assets" / "build_radial.py")], check=True)
    subprocess.run([sys.executable, str(ROOT / "tools" / "build_chr.py")], check=True)
    OBJ.mkdir(parents=True, exist_ok=True)
    objs = []
    for s in sources():
        rel = s.relative_to(ROOT / "src") if ROOT / "src" in s.parents else s.relative_to(ROOT)
        o = OBJ / (rel.as_posix().replace("/", "_") + ".o")
        run([BIN / "ca65.exe", "-g", "-I", ROOT / "src", "-I", ROOT / "src" / "core",
             "-I", ROOT / "src" / "audio", "-I", ROOT / "src" / "gen" / "audio", "-I", ROOT / "src" / "gen",
             "-D", "SPRITE_CHR_BASE=64",
             *(["-D", "QUICKSTART"] if "--quick" in sys.argv else []),
             *(["-D", "HAVE_NAV"] if (ROOT / "src" / "gen" / "nav.s").exists() and "--no-nav" not in sys.argv else []),
             "--bin-include-dir", ROOT / "src" / "gen" / "audio",
             "--bin-include-dir", ROOT / "build", "-o", o, s])
        objs.append(o)
    run([BIN / "ld65.exe", "-C", ROOT / "cfg" / "haloce.cfg", "-o", OUT,
         "-m", ROOT / "build" / "haloce.map", "--dbgfile", ROOT / "build" / "haloce.dbg", *objs])
    print("built", OUT, OUT.stat().st_size)


if __name__ == "__main__":
    main()
