"""Print hex addresses of symbols from build/haloce.dbg.

python tools/sym.py name1 name2 ...         -> ADDR,ADDR,...
python tools/sym.py --bank name1 name2 ...  -> ADDR@BANK,... (BANK = R7 bank of $A000 code, else -)
"""
import pathlib
import re
import sys

dbg = (pathlib.Path(__file__).resolve().parents[1] / "build" / "haloce.dbg").read_text()
segs = {m.group(1): m.group(2) for m in re.finditer(r'seg\tid=(\d+),name="([^"]+)"', dbg)}
want_bank = "--bank" in sys.argv
out = []
for name in [a for a in sys.argv[1:] if a != "--bank"]:
    m = re.search(r'sym\tid=\d+,name="%s",[^\n]*?val=0x([0-9A-F]+),seg=(\d+)' % re.escape(name), dbg)
    if not m:
        out.append("??")
        continue
    addr = m.group(1)
    if want_bank:
        seg = segs.get(m.group(2), "")
        addr += "@" + (str(int(seg[4:])) if seg.startswith("BANK") else "-")
    out.append(addr)
print(",".join(out))
