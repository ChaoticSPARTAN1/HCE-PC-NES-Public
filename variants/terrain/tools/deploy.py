"""Copy a dev build to the test devices, keeping the previous build in a backups folder.

usage: python tools/deploy.py "what this build adds" [--rom build/haloce.nes]

Targets come from tools/deploy.local.json (untracked; copy tools/deploy.example.json):
{"pocket": "<SD>/Assets/nes/common/HaloCE-NES/HaloCE-NES-dev-20261022.nes", ...}.
A target whose drive is missing is skipped and recorded as NOT DEPLOYED.

The file names never change, so each device keeps its battery save (profiles,
lobby settings) from build to build. Before a copy, the build already there
moves to backups/HaloCE-NES-devNN.nes (NN = the dev number from the last receipt).
Every copy is read back and its sha256 checked. The receipt goes to
docs/evidence/deploy-<date>-devNN.json.
"""
import datetime
import hashlib
import json
import pathlib
import shutil
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
EVID = ROOT / "docs" / "evidence"
LOCAL = ROOT / "tools" / "deploy.local.json"
if not LOCAL.exists():
    sys.exit("tools/deploy.local.json missing: copy tools/deploy.example.json and set the SD paths")
TARGETS = {k: pathlib.Path(v) for k, v in json.loads(LOCAL.read_text()).items()}


def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def last_dev():
    n = 0
    for f in EVID.glob("*-dev*.json"):
        tail = f.stem.split("-dev")[-1]
        if tail.isdigit():
            n = max(n, int(tail))
    return n


def main():
    args = sys.argv[1:]
    rom = ROOT / "build" / "haloce.nes"
    if "--rom" in args:
        i = args.index("--rom")
        rom = ROOT / args[i + 1]
        del args[i:i + 2]
    note = " ".join(args) or "dev build"
    prev, dev = last_dev(), last_dev() + 1
    digest = sha(rom)
    receipt = {"date": datetime.date.today().isoformat(), "dev": dev, "rom": rom.relative_to(ROOT).as_posix(),
               "sha256": digest, "size": rom.stat().st_size, "note": note, "targets": {}}
    for name, dst in TARGETS.items():
        if not dst.anchor or not pathlib.Path(dst.anchor).exists():
            receipt["targets"][name] = {"file": dst.as_posix(), "status": "NOT DEPLOYED (drive not present)"}
            print(f"{name}: {dst.anchor} not present - skipped")
            continue
        dst.parent.mkdir(parents=True, exist_ok=True)
        entry = {"file": dst.as_posix()}
        if dst.exists():
            if sha(dst) == digest:
                entry["backup"] = "none (same build already there)"
            else:
                bdir = dst.parent / "backups"
                bdir.mkdir(exist_ok=True)
                bak = bdir / f"HaloCE-NES-dev{prev:02d}.nes"
                if bak.exists():
                    bak = bdir / f"HaloCE-NES-dev{prev:02d}-{sha(dst)[:8]}.nes"
                shutil.copy2(dst, bak)
                entry["backup"] = bak.as_posix()
        shutil.copyfile(rom, dst)
        ok = sha(dst) == digest
        entry["status"] = "deployed, sha256 verified" if ok else "COPY MISMATCH"
        receipt["targets"][name] = entry
        print(f"{name}: {entry['status']} -> {dst}" + (f" (previous kept as {entry['backup']})" if "backup" in entry else ""))
    out = EVID / f"deploy-{receipt['date'].replace('-', '')}-dev{dev}.json"
    out.write_text(json.dumps(receipt, indent=1) + "\n")
    print("receipt", out.relative_to(ROOT).as_posix(), "dev", dev, digest[:12])


if __name__ == "__main__":
    main()
