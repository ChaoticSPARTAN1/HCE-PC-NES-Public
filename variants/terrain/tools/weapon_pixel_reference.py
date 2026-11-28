"""Compare stable Mesen pictures with linked weapon CHR and sprite palettes.

Actual displayed OAM supplies cell positions. Expected opaque pixels come from
the ROM, independently of the display blanking/IRQ code under test. This fixture
uses the default Mesen palette, no bots, and every idle/fire/fire2 walking phase.
It does not establish visibility in arbitrary crowded scenes or physical hardware.
"""
import functools
import hashlib
import json
from pathlib import Path
import re
import site
import sys

sys.dont_write_bytecode = True
sys.path.append(site.getusersitepackages())
sys.path.insert(0, str(Path(__file__).resolve().parent/'assets'))
import numpy as np
from PIL import Image
import nes


def compare(rom, out, split=False, map_id=0):
    data = rom.read_bytes()
    debug = (rom.parent/'haloce.dbg').read_text(encoding='utf-8')

    def constant(name):
        match = re.search(r'sym\t[^\n]*name="'+name+r'",[^\n]*val=0x([0-9A-F]+)', debug)
        assert match, 'missing symbol '+name
        return int(match[1], 16)

    def linked(name):
        match = re.search(r'sym\t[^\n]*name="'+name+r'",[^\n]*val=0x([0-9A-F]+),seg=(\d+)', debug)
        assert match, 'missing linked symbol '+name
        address, segment = match.groups()
        start, offset = re.search(r'^seg\tid='+segment+r',[^\n]*start=0x([0-9A-F]+),[^\n]*ooffs=(\d+)',
                                 debug, re.M).groups()
        return int(offset)+int(address, 16)-int(start, 16), int(start, 16), int(offset)

    suffix = '_split' if split else ''
    table, segment_start, segment_offset = linked('weapon_frame_table'+suffix)
    pages = linked('weapon_frame_pages'+suffix)[0]
    palettes = linked('weapon_palettes')[0]
    global_palette = linked('sprite_palettes')[0]
    chr_start = 16+data[4]*16384
    sprite_base = constant('SPRITE_CHR_BASE')
    rgb = nes.NES.astype(np.uint8)

    @functools.lru_cache(None)
    def cell(page, tile):
        address = chr_start+page*1024+(tile & 62)*16
        return np.concatenate([nes.decode_tile(data[address:address+16]),
                               nes.decode_tile(data[address+16:address+32])], axis=0)

    records = [json.loads(line) for line in (out/'pixels.jsonl').read_text().splitlines()]
    assert len(records) == 960 and {r['index'] for r in records} == set(range(960))
    results = []
    total_pixels = total_different = metadata_mismatches = 0
    for record in records:
        index = record['index']
        assert (record['weapon'], record['pose'], record['walk']) == (index//96, index//32 % 3, index % 32)
        assert [p['player'] for p in record['players']] == list(range(2 if split else 1))
        actual = np.asarray(Image.open(out/f'case-{index:03d}.png').convert('RGB'))
        expected = np.zeros_like(actual)
        claimed = np.zeros(actual.shape[:2], dtype=bool)
        frame_index = record['weapon']*4+(3 if record['pose'] == 2 else record['pose'])
        frame_pointer = int.from_bytes(data[table+frame_index*2:table+frame_index*2+2], 'little')
        frame = segment_offset+frame_pointer-segment_start
        count = data[frame]
        page = sprite_base+data[pages+frame_index]
        palette = list(data[global_palette:global_palette+16])
        palette[:8] = data[palettes+record['weapon']*8:palettes+record['weapon']*8+8]
        for player in record['players']:
            assert player['count'] == count
            for n in range(count):
                y, tile, attr, x = record['oam'][player['first']+n]
                y += 1  # NES OAM stores the first displayed row minus one.
                _, intended_tile, intended_attr, _ = data[frame+1+n*4:frame+5+n*4]
                if tile != intended_tile or attr & 0xE3 != intended_attr & 0xE3:
                    metadata_mismatches += 1
                slot = tile//64
                source_page = page+slot if slot < 2 else constant('ACTOR_PAGE' if slot == 2 else 'FX_PAGE')
                pixels = cell(source_page, tile)
                if attr & 128:
                    pixels = pixels[::-1]
                if attr & 64:
                    pixels = pixels[:, ::-1]
                assert 0 <= x and x+8 <= actual.shape[1] and 0 <= y and y+16 <= actual.shape[0]
                available = (pixels != 0) & ~claimed[y:y+16, x:x+8]
                colours = rgb[np.asarray(palette[(attr & 3)*4:(attr & 3)*4+4])[pixels]]
                expected[y:y+16, x:x+8][available] = colours[available]
                claimed[y:y+16, x:x+8] |= pixels != 0
        different = claimed & np.any(actual != expected, axis=2)
        compared, lost = int(claimed.sum()), int(different.sum())
        total_pixels += compared
        total_different += lost
        if lost:
            yy, xx = np.where(different)
            rows, counts = np.unique(yy, return_counts=True)
            results.append(dict(index=index, weapon=record['weapon'], pose=record['pose'], walk=record['walk'],
                compared_pixels=compared, different_pixels=lost,
                bounds=[int(xx.min()), int(yy.min()), int(xx.max()), int(yy.max())],
                rows={str(int(y)): int(n) for y, n in zip(rows, counts)}))
    summary = dict(rom_sha256=hashlib.sha256(data).hexdigest(), split=split, cases=len(records),
        player_poses=len(records)*(2 if split else 1), opaque_gun_pixels_compared=total_pixels,
        different_pixels=total_different, metadata_mismatches=metadata_mismatches,
        mismatched_cases=results,
        scope='Stable displayed screenshots vs linked CHR/palettes at actual OAM coordinates; '
              f'zero-bot map {map_id}; ten weapons idle/fire/fire2 and 32 walking phases')
    (out/'pixel-comparison.json').write_text(json.dumps(summary, indent=2)+'\n')
    return summary
