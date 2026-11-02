"""Map CPU addresses to the nearest preceding label: python tools/pc2sym.py 837E E7C5"""
import re, sys, pathlib
dbg = (pathlib.Path(__file__).resolve().parents[1] / "build" / "haloce.dbg").read_text()
segs = {int(m.group(1)): (m.group(2), int(m.group(3), 16), int(m.group(4), 16))
        for m in re.finditer(r'seg\tid=(\d+),name="([^"]+)",start=0x([0-9A-F]+),size=0x([0-9A-F]+)', dbg)}
syms = []
for m in re.finditer(r'sym\tid=\d+,name="([^"]+)",[^\n]*?val=0x([0-9A-F]+),seg=(\d+)', dbg):
    syms.append((int(m.group(2), 16), m.group(1), int(m.group(3))))
bank = sys.argv[sys.argv.index("--seg") + 1] if "--seg" in sys.argv else None
for a in [x for x in sys.argv[1:] if x != "--seg" and x != bank]:
    pc = int(a, 16)
    cands = [s for s in syms if s[0] <= pc and segs[s[2]][1] <= pc < segs[s[2]][1] + segs[s[2]][2]
             and (bank is None or segs[s[2]][0] == bank)]
    if pc < 0xA000 or pc >= 0xE000:
        cands = [s for s in cands if segs[s[2]][0] in ("CODE", "RODATA", "MATHTAB", "FIXED", "AUDIOCODE", "UIFIXED")]
    best = max(cands, key=lambda s: s[0]) if cands else None
    print(a, best[1] if best else "?", hex(best[0]) if best else "", segs[best[2]][0] if best else "")
