"""Pack per-map regions of generated data into 8 KB $A000 banks.

Maps:  src/gen/maps.s  regions `.segment "MAPS"` -> build/maps_banked.s + `map_banks`
Nav:   src/gen/nav.s   regions `.segment "NAV"`  -> build/nav_banked.s  + `nav_banks`
Each region becomes `.segment "BANKnn"` (first fit), and a table of one bank
number per map id (from the `<prefix>_hdr_NN:` labels) is appended to RODATA.
"""
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
TAKEN = {32, 47}  # PRG banks used elsewhere: 32 split-view sprites (tools/build.py), 47 UI loading screen (src/ui/screens_d.s)
BANK_SIZE = 0x2000
JOBS = [
    # source, segment, header label prefix, first bank, last bank, output, table
    ("src/gen/maps.s", "MAPS", "map_hdr_", 8, 11, "build/maps_banked.s", "map_banks"),
    ("src/gen/nav.s", "NAV", "nav_hdr_", 16, 47, "build/nav_banked.s", "nav_banks"),  # bank 32: split-view sprites
]


def region_size(text):
    size = 0
    for line in text.splitlines():
        line = line.split(";")[0].strip()
        if line.startswith(".byte"):
            for part in re.findall(r'"[^"]*"|[^,]+', line[5:]):
                part = part.strip()
                if part:
                    size += len(part) - 2 if part.startswith('"') else 1
        elif line.startswith(".word"):
            size += 2 * len([p for p in line[5:].split(",") if p.strip()])
        elif line.startswith(".res"):
            size += int(line[4:].split(",")[0].strip(), 0)
    return size


def pack(src, seg, prefix, first, last, out, table, *, reserved=()):
    src = ROOT / src
    if not src.exists():
        return None
    text = src.read_text()
    chunks = text.split(f'.segment "{seg}"')
    head, regions = chunks[0], chunks[1:]
    ids = [b for b in range(first, last + 1) if b not in TAKEN and b not in reserved]
    banks, parts, owner = [], [head], {}
    for reg in regions:
        size = region_size(reg)
        for i, used in enumerate(banks):
            if used + size <= BANK_SIZE:
                b = i
                break
        else:
            banks.append(0)
            b = len(banks) - 1
        if b >= len(ids):
            raise SystemExit(f"{seg}: out of banks ({first}-{last})")
        banks[b] += size
        for m in re.findall(rf"^{prefix}(\d+):", reg, re.M):
            owner[int(m)] = ids[b]
        parts.append(f'.segment "BANK{ids[b]:02d}"' + reg)
    parts.append(f'\n.segment "RODATA"\n.export {table}\n{table}:\n')
    parts.append("    .byte " + ", ".join(str(owner[i]) for i in sorted(owner)) + "\n")
    (ROOT / out).write_text("".join(parts))
    print(f"{seg} packed:", ", ".join(f"bank {ids[i]}: {u} B" for i, u in enumerate(banks)))
    return ROOT / out


def main():
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output-dir', type=pathlib.Path, default=ROOT / 'build')
    parser.add_argument('--map-visuals', action='store_true')
    args = parser.parse_args()
    args.output_dir.mkdir(parents=True, exist_ok=True)
    for job in JOBS:
        values = list(job)
        values[5] = args.output_dir / pathlib.Path(values[5]).name
        pack(*values, reserved=range(35, 47) if args.map_visuals else ())


if __name__ == "__main__":
    main()
