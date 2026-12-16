"""Assemble, link, and run the Step 2 MMC5 + 4-band + Zapper verification harness."""
import json
import os
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CC65 = ROOT / "tools-local" / "cc65" / "bin"
MESEN = ROOT / "tools-local" / "mesen"
BUILD = ROOT / "build" / "harness"
SOURCES = [
    "src/engine/header.s",
    "src/engine/mmc5.s",
    "src/engine/wram_sled.s",
    "src/engine/nmi.s",
    "src/engine/decompress.s",
    "src/zapper/zapper.s",
    "src/test_harness_main.s",
]


def main():
    obj_dir = BUILD / "obj"
    obj_dir.mkdir(parents=True, exist_ok=True)
    objs = []
    for src in SOURCES:
        src_p = ROOT / src
        obj_p = obj_dir / (src_p.stem + ".o")
        subprocess.check_call(
            [
                str(CC65 / "ca65.exe"),
                "-g",
                "-I",
                str(ROOT / "src" / "engine"),
                "-o",
                str(obj_p),
                str(src_p),
            ]
        )
        objs.append(str(obj_p))

    rom = BUILD / "harness.nes"
    labels_p = BUILD / "labels.txt"
    subprocess.check_call(
        [
            str(CC65 / "ld65.exe"),
            "-C",
            str(ROOT / "cfg" / "mmc5.cfg"),
            "-o",
            str(rom),
            "-Ln",
            str(labels_p),
            *objs,
        ]
    )
    print(f"Built {rom} ({rom.stat().st_size} bytes)")
    assert rom.stat().st_size == 1572880, f"Unexpected ROM size: {rom.stat().st_size}"

    labels = labels_p.read_text(encoding="utf-8")
    want = ["zap_valid", "zap_x", "zap_y", "zap_raw_x", "zap_raw_y", "zap_present", "zap_k_band", "nt_show_bit", "frame_lo", "stream_state", "pal_dirty", "zap_k_phase", "zap_k_idx", "zap_k_rem", "load_frame_compressed", "zap_band_kernel"]
    syms = {}
    for name in want:
        m = re.search(r"al ([0-9A-F]+) \." + name + r"\b", labels)
        assert m, f"Missing symbol {name}"
        syms[name] = int(m.group(1), 16)

    (MESEN / "settings.json").write_text(
        json.dumps(
            {
                "Debug": {"ScriptWindow": {"AllowIoOsAccess": True}},
                "Nes": {
                    "Port1": {"Type": "NesController"},
                    "Port2": {"Type": "NesZapper"},
                    "RamPowerOnState": "Random",
                },
            }
        ),
        encoding="utf-8",
    )

    env = dict(
        os.environ,
        H_OUT=BUILD.as_posix(),
        H_SYMS=";".join(f"{k}={v}" for k, v in syms.items()),
    )
    res = subprocess.run(
        [
            str(MESEN / "Mesen.exe"),
            "--testRunner",
            (ROOT / "tools" / "test_mmc5_harness.lua").as_posix(),
            rom.as_posix(),
            "--timeout=60",
        ],
        env=env,
        capture_output=True,
        text=True,
        timeout=90,
    )
    print("Mesen exit:", res.returncode)
    if res.stdout:
        print(res.stdout.strip())
    if res.stderr:
        print(res.stderr.strip())
    assert res.returncode == 0, "MMC5 harness failed in Mesen"


if __name__ == "__main__":
    main()
