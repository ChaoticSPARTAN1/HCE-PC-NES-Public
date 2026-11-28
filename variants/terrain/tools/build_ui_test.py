"""Build build/ui_test.nes: the menu front end on its own (core system + audio + src/ui + src/tests/ui_test.s).

usage: python tools/build_ui_test.py [--no-art]   (--no-art skips tools/assets/build_ui.py)
Writes build/ui_test.nes, .map, .dbg and .labels (Mesen) and prints the UI segment sizes.
"""
import pathlib
import re
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
BIN = ROOT / "tools-local" / "cc65-src" / "bin"
OBJ = ROOT / "build" / "ui-obj"
OUT = ROOT / "build" / "ui_test.nes"

SOURCES = ["src/core/system.s", "src/core/zp.s", "src/audio/driver.s", "src/gen/audio/audio_data.s",
           "src/chr.s", "src/ui/ui_fixed.s", "src/ui/frontend.s", "src/ui/screens_b.s", "src/ui/screens_c.s", "src/ui/data06.s", "src/ui/data07.s",
           "src/tests/ui_test.s"]


def run(cmd):
    r = subprocess.run([str(c) for c in cmd], capture_output=True, text=True)
    if r.returncode:
        sys.stdout.write(r.stdout + r.stderr)
        raise SystemExit("failed: " + " ".join(map(str, cmd)))
    if r.stderr.strip():
        sys.stdout.write(r.stderr)


def main():
    if "--no-art" not in sys.argv:
        subprocess.run([sys.executable, str(ROOT / "tools" / "assets" / "build_ui.py")], check=True)
    subprocess.run([sys.executable, str(ROOT / "tools" / "build_chr.py")], check=True)
    OBJ.mkdir(parents=True, exist_ok=True)
    objs = []
    for s in SOURCES:
        o = OBJ / (s.replace("/", "_") + ".o")
        run([BIN / "ca65.exe", "-g", "-I", ROOT / "src", "-I", ROOT / "src" / "core",
             "-I", ROOT / "src" / "audio", "-I", ROOT / "src" / "gen" / "audio",
             "--bin-include-dir", ROOT / "src" / "gen" / "audio",
             "--bin-include-dir", ROOT / "build", "-o", o, ROOT / s])
        objs.append(o)
    mapf = ROOT / "build" / "ui_test.map"
    run([BIN / "ld65.exe", "-C", ROOT / "cfg" / "haloce.cfg", "-o", OUT, "-m", mapf,
         "--dbgfile", ROOT / "build" / "ui_test.dbg", "-Ln", ROOT / "build" / "ui_test.labels", *objs])
    text = mapf.read_text()
    for seg in ("BANK04", "BANK05", "BANK06", "BANK07", "BANK12", "BANK15", "UIFIXED", "BSS2"):
        m = re.search(r"^%s\s+([0-9A-F]+)\s+([0-9A-F]+)\s+([0-9A-F]+)" % seg, text, re.M)
        if m:
            print(f"{seg}: {int(m.group(3), 16)} bytes")
    print("built", OUT)


if __name__ == "__main__":
    main()
