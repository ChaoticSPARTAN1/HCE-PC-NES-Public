"""Check map palettes/restoration and loading stability across real transitions.

The first transition deliberately leaves Blood Gulch for Hang Em High. Exercise
all maps in both display modes without duplicating or relaxing the existing
map-display harness's palette, CHR, IRQ and background-stability assertions.
Only local build artifacts are produced by that harness.
"""
import argparse
import json
from pathlib import Path
import subprocess
import sys

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--rom', type=Path,
                        default=ROOT/'build/base-lod-fit-game/haloce_base_lod_fit.nes')
    args = parser.parse_args()
    # Split the sequence into short runs to retain the harness's strict timeout.
    # Repeat the brown-to-grey transition after other maps to catch stale state.
    sequences = ('10,5,0,1,2,3,4', '10,5,6,7,8,9,11', '10,5,12,13,14,15,16,17,18')
    for split in (False, True):
        for maps in sequences:
            command = [sys.executable, str(ROOT/'tools/test_map_display.py'),
                       '--rom', str(args.rom.resolve()), '--maps', maps, '--no-bots']
            if split:
                command.append('--split')
            subprocess.run(command, check=True, cwd=ROOT)
            result_path = (ROOT/'build/previews/map-display'/
                           (maps.replace(',', '-')+('-split' if split else '')+'-no-bots')/
                           'result.json')
            result = json.loads(result_path.read_text())
            assert result['validation_passed']
            # Independent identity fixture: do not derive this expectation from
            # map_config, or a config change to brown would validate itself.
            neutral_hang_em_high = [0x0F, 0x21, 0x10, 0x00,
                                   0x0F, 0x00, 0x10, 0x00,
                                   0x0F, 0x21, 0x20, 0x10,
                                   0x0F, 0x00, 0x20, 0x10]
            for row in result['maps']:
                if row['map'] == 5:
                    assert row['palette'] == neutral_hang_em_high, (
                        'Hang Em High must keep neutral stone/metal under blue sky')
    print('Map palette regression passed: all 19 maps, solo/split; '
          'Blood Gulch -> Hang Em High repeated in each run; loading stability checked.')


if __name__ == '__main__':
    main()
