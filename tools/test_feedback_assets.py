"""Inspect linked ROM fuel colors and flame silhouettes independently of the baker."""
from pathlib import Path
import argparse, hashlib, json, re, site, sys
sys.dont_write_bytecode = True
sys.path.append(site.getusersitepackages())
sys.path.insert(0, str(Path(__file__).resolve().parent / 'assets'))
import numpy as np
from PIL import Image
import nes


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--rom', type=Path, required=True)
    args = ap.parse_args()
    rom = args.rom.resolve(); data = rom.read_bytes()
    debug = (rom.parent / 'haloce.dbg').read_text()
    manifest = json.loads(rom.with_suffix('.build.json').read_text())
    digest = hashlib.sha256(data).hexdigest()
    assert not manifest['quick'] and manifest['rom_sha256'] == digest
    assert manifest['debug_sha256'] == hashlib.sha256((rom.parent/'haloce.dbg').read_bytes()).hexdigest()
    segments = {}
    for line in debug.splitlines():
        if not line.startswith('seg\t'): continue
        fields = dict(re.findall(r'(\w+)=("[^"\n]*"|[^,\n]+)', line))
        if 'ooffs' in fields: segments[fields['id']] = fields

    def symbol(name):
        match = re.search(r'^sym\s+[^\n]*name="' + name + r'",[^\n]*val=0x([0-9A-F]+)(?:,seg=(\d+))?', debug, re.M)
        assert match, name
        address, segment = match.groups()
        return int(address, 16), segment

    def at(name):
        address, segment = symbol(name); part = segments[segment]
        return int(part['ooffs'], 0) + address - int(part['start'], 0)

    def meta(name):
        pos = at(name); n = data[pos]
        assert 0 < n <= 16, name
        return [tuple(data[pos+1+i*4:pos+5+i*4]) for i in range(n)]

    chr_start = 16 + data[4] * 16384
    fx_page = symbol('FX_PAGE')[0]
    out = rom.parent / 'feedback-assets'; out.mkdir(exist_ok=True)
    results = []
    for name in ('proj_fuel_rod', 'fuel_explosion_0', 'fuel_explosion_1', 'fuel_explosion_2',
                 'proj_flame', 'proj_flame_1', 'proj_flame_2'):
        canvas = np.zeros((96, 96, 3), dtype=np.uint8)
        colors = set(); opaque = set()
        for dy, tile, attr, dx in reversed(meta(name)):
            assert tile & 1 and tile >= 193, (name, tile)
            pos = chr_start + fx_page * 1024 + ((tile & 254) % 64) * 16
            cell = np.vstack((nes.decode_tile(data[pos:pos+16]), nes.decode_tile(data[pos+16:pos+32])))
            if attr & 64: cell = cell[:, ::-1]
            if attr & 128: cell = cell[::-1]
            palette = [15,15,39,25] if attr & 3 == 1 else [15,15,22,39]
            if name.startswith(('proj_fuel', 'fuel_explosion')):
                assert attr & 3 == 1 and not np.any(cell == 2), (name, 'fuel must use green SP1 ink')
            for y, x in zip(*np.nonzero(cell)):
                py = 48 + (dy if dy < 128 else dy-256) + int(y)
                px = 48 + (dx if dx < 128 else dx-256) + int(x)
                assert 0 <= px < 96 and 0 <= py < 96
                color = palette[int(cell[y,x])]
                canvas[py,px] = nes.NES[color]; colors.add(color); opaque.add((px,py))
        assert len(opaque) > 5, name
        if name.startswith(('proj_fuel', 'fuel_explosion')): assert 25 in colors and 22 not in colors
        if name.startswith('proj_flame'):
            assert 39 in colors
            width = max(x for x,y in opaque)-min(x for x,y in opaque)+1
            height = max(y for x,y in opaque)-min(y for x,y in opaque)+1
            assert height > width, (name, 'flame tongues must remain upright')
        Image.fromarray(canvas).resize((384,384), Image.Resampling.NEAREST).save(out/(name+'.png'))
        results.append(dict(label=name, pixels=len(opaque), palette_colors=sorted(colors)))
    for table, rows in (('weapon_palettes',10), ('grenade_palettes',2), ('objective_palettes',2)):
        pos = at(table)
        assert all(data[pos+8*i+7] == 25 for i in range(rows)), 'green fuel shade changed with a held item'
    report = dict(rom_sha256=digest, pass_linked_assets=True, checks=results)
    (out/'result.json').write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps(report))


if __name__ == '__main__': main()
