"""Rewrite out-of-range 6502 branches in a ca65 source file.

Usage: python tools/fixbranch.py src/game/logic.s
Assembles the file, and for every "Range error" on a branch line replaces
    bXX target
with
    bINV :+
    jmp target
:
Repeats until it assembles cleanly (or nothing else can be fixed).
"""
import pathlib
import re
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
CA65 = ROOT / "tools-local" / "cc65-src" / "bin" / "ca65.exe"
INV = {"bcc": "bcs", "bcs": "bcc", "beq": "bne", "bne": "beq",
       "bmi": "bpl", "bpl": "bmi", "bvc": "bvs", "bvs": "bvc"}


def assemble(path):
    r = subprocess.run([str(CA65), "-I", str(ROOT / "src"), "-I", str(ROOT / "src" / "core"),
                        "-I", str(ROOT / "src" / "audio"), "-I", str(ROOT / "src" / "gen" / "audio"),
                        "-I", str(ROOT / "src" / "gen"), "-D", "SPRITE_CHR_BASE=64",
                        "-o", "NUL", str(path)], capture_output=True, text=True)
    return r.stdout + r.stderr


def main():
    path = pathlib.Path(sys.argv[1])
    for _ in range(20):
        out = assemble(path)
        bad = sorted({int(m.group(1)) for m in re.finditer(re.escape(path.name) + r":(\d+): Error: Range error", out)})
        if not bad:
            print("ok" if "Error" not in out else out)
            return
        lines = path.read_text().split("\n")
        fixed = 0
        for ln in reversed(bad):
            line = lines[ln - 1]
            m = re.match(r"^(\s*(?:@?\w+:)?\s*)(b(?:cc|cs|eq|ne|mi|pl|vc|vs))\s+(\S+)\s*(;.*)?$", line)
            if not m:
                continue
            label_part, op, target = m.group(1), m.group(2), m.group(3)
            indent = " " * 8
            new = [f"{label_part}{INV[op]} :+".rstrip() if label_part.strip() else f"{indent}{INV[op]} :+",
                   f"{indent}jmp {target}", ":"]
            lines[ln - 1:ln] = new
            fixed += 1
        path.write_text("\n".join(lines))
        if not fixed:
            print(out)
            return
    print(assemble(path))


if __name__ == "__main__":
    main()
