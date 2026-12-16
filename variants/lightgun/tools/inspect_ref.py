"""Capture reference frames from breathing-earth.nes using Mesen --testRunner."""
import json
import os
import shutil
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MESEN = ROOT / "tools-local" / "mesen"
ROM = ROOT / "breathing-earth.nes"
OUT = ROOT / "build" / "ref"
LUA = ROOT / "tools" / "inspect_ref.lua"


def main():
    shutil.rmtree(OUT, ignore_errors=True)
    OUT.mkdir(parents=True, exist_ok=True)
    (MESEN / "settings.json").write_text(
        json.dumps(
            {
                "Debug": {"ScriptWindow": {"AllowIoOsAccess": True}},
                "Nes": {"Port1": {"Type": "NesController"}},
            }
        ),
        encoding="utf-8",
    )
    env = dict(os.environ, REF_OUT=OUT.as_posix())
    res = subprocess.run(
        [
            str(MESEN / "Mesen.exe"),
            "--testRunner",
            LUA.as_posix(),
            ROM.as_posix(),
            "--timeout=120",
        ],
        env=env,
        capture_output=True,
        text=True,
        timeout=150,
    )
    print("Mesen exit code:", res.returncode)
    if res.stdout:
        print("STDOUT:", res.stdout.strip())
    if res.stderr:
        print("STDERR:", res.stderr.strip())
    pngs = sorted(OUT.glob("f*.png"))
    print(f"Captured {len(pngs)} frames into {OUT}")


if __name__ == "__main__":
    main()
