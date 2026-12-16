#!/usr/bin/env python3
"""Step 7: Assemble and link the complete Battle Creek NES MMC5 cartridge ROM
using staged cc65 (ca65 + ld65) and verify exact 1,572,880-byte NES 2.0 size.
"""
import argparse
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CA65 = os.path.join(ROOT, "tools-local", "cc65", "bin", "ca65.exe")
LD65 = os.path.join(ROOT, "tools-local", "cc65", "bin", "ld65.exe")
CFG  = os.path.join(ROOT, "cfg", "mmc5.cfg")
OBJ_DIR = os.path.join(ROOT, "build", "obj")
OUT_NES = os.path.join(ROOT, "build", "battle_creek_nes.nes")
MAP_TXT = os.path.join(ROOT, "build", "battle_creek_nes.map")
LBL_TXT = os.path.join(ROOT, "build", "battle_creek_labels.txt")
os.makedirs(OBJ_DIR, exist_ok=True)

SOURCES = [
    r"src\engine\header.s",
    r"src\engine\mmc5.s",
    r"src\engine\wram_sled.s",
    r"src\engine\nmi.s",
    r"src\engine\decompress.s",
    r"src\zapper\zapper.s",
    r"src\audio\apu.s",
    r"src\game\world_nav.s",
    r"src\game\menu.s",
    r"src\game\weapon.s",
    r"src\game\bot_ai.s",
    r"src\game\combat.s",
    r"src\game\calib.s",
    r"src\game\hud.s",
    r"src\engine\main.s",
    r"src\engine\data_banks.s",
]

EXPECTED_ROM_BYTES = 16 + 1024 * 1024 + 1024 * 1024  # 2,097,168 bytes exact


def main():
    ap = argparse.ArgumentParser(description="Assemble and link Battle Creek NES MMC5 ROM")
    ap.add_argument("--out", default=OUT_NES, help="Output .nes path (default: build/battle_creek_nes.nes)")
    args = ap.parse_args()
    out_nes = os.path.abspath(args.out)
    os.makedirs(os.path.dirname(out_nes), exist_ok=True)
    objs = []
    for rel in SOURCES:
        src = os.path.join(ROOT, rel)
        base = os.path.splitext(os.path.basename(rel))[0]
        obj = os.path.join(OBJ_DIR, f"{base}.o")
        cmd = [CA65, "-g", "-I", os.path.join(ROOT, "src", "engine"), "-I", os.path.join(ROOT, "src", "game"), "-o", obj, src]
        res = subprocess.run(cmd, capture_output=True, text=True)
        if res.returncode != 0:
            print(f"ca65 FAILED on {rel}:\n{res.stdout}\n{res.stderr}")
            sys.exit(1)
        objs.append(obj)

    cmd_ld = [LD65, "-C", CFG, "-m", MAP_TXT, "-Ln", LBL_TXT, "-o", out_nes] + objs
    res_ld = subprocess.run(cmd_ld, capture_output=True, text=True)
    if res_ld.returncode != 0:
        print(f"ld65 FAILED:\n{res_ld.stdout}\n{res_ld.stderr}")
        sys.exit(1)

    sz = os.path.getsize(out_nes)
    assert sz == EXPECTED_ROM_BYTES, f"ROM size {sz} != expected {EXPECTED_ROM_BYTES}!"
    print(f"Successfully built {out_nes} ({sz:,} bytes exact NES 2.0 MMC5)!")

    # Summarize CODE / GAMECODE / META usage from map file
    if os.path.exists(MAP_TXT):
        txt = open(MAP_TXT).read()
        for line in txt.splitlines():
            if any(k in line for k in ("CODE ", "CODE2 ", "GAMECODE ", "RODATA ", "META", "ZEROPAGE ", "RAM_BSS ")):
                if "Size=" in line:
                    print(" ", line.strip())


if __name__ == "__main__":
    main()
