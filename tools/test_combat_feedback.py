"""Real 6502 shot/throw -> area damage -> displayed FX and DMC regression.

Controlled clear-grid placement isolates feedback from map traversal. No art is
exported: diagnostics contain only counts, bounds, palette values and timings.
Both solo and split are required; physical appearance/listening remain open.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import site
import subprocess
import sys

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools'))
import run_game_test as game
from test_zapper import require_full_build


def compare_pixels(out, split):
    # Screenshots remain local; only counts/coordinates enter diagnostics.
    sys.path.append(site.getusersitepackages())
    sys.path.insert(0, str(ROOT / 'tools/assets'))
    from PIL import Image
    from nes import MESEN_RGB

    rows = [json.loads(line) for line in (out / 'measurements.jsonl').read_text().splitlines()]
    captures = [row for row in rows if 'pixel_capture_case' in row]
    seen, results = set(), []
    for row in captures:
        key = (row['pixel_capture_case'], row['player'], row['kind'])
        assert key not in seen, f'duplicate pixel capture {key}'
        seen.add(key)
        assert row['oracle'] == 'linked-ROM' and row['points'], f'no independent pixels {key}'
        image = Image.open(out / row['image']).convert('RGB')
        different = 0
        for x, y, colour in row['points']:
            rgb = MESEN_RGB[colour & 63]
            different += image.getpixel((x, y)) != ((rgb >> 16) & 255, (rgb >> 8) & 255, rgb & 255)
        results.append(dict(case=key[0], player=key[1], kind=key[2],
                            compared=len(row['points']), different=different,
                            on_victim_pixels=row['on_victim_pixels']))
    required = {(case, player, kind) for case in range(16)
                for player in range(2 if split else 1) for kind in ('blast', 'spark')}
    summary = dict(captures=len(captures), compared=sum(row['compared'] for row in results),
                   different=sum(row['different'] for row in results),
                   missing=sorted(required - seen), results=results,
                   off_victim=[r for r in results if r['kind'] == 'spark' and not r['on_victim_pixels']])
    (out / 'pixel-comparison.json').write_text(json.dumps(summary, indent=2) + '\n')
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--rom', type=Path, required=True)
    args = parser.parse_args()
    rom = args.rom.resolve()
    require_full_build(rom)
    debug = (rom.parent / 'haloce.dbg').read_text()
    names = '''start_match init_bots map_id mode game_tick do_weapons proj_update
        a_flags a_hp a_sh a_hurt a_team a_xl a_xh a_yl a_yh a_ang a_angf
        a_w0 a_w1 a_mag0 a_res0 a_cool a_reload a_wpose a_charge a_carry a_zoom
        a_walk a_flash a_inp a_turn a_strafe a_frag a_plas a_gsel a_needles
        aw_on rad_on gm_over gm_teams splash_at damage dmg_amt dmg_src dmg_flags a_shdelay p_type p_owner p_tgt p_life p_xl p_xh
        p_yl p_yh p_vx p_vy it_id it_tmr view_one oam_begin oam_end oam_next_view
        oam_ptr oam_i oam_page flip_count ov_cam draw_ent tracker_dots ptr1 ax ay zap_actor
        muzzle_flash_world explosion_table actor_frame_table actor_heights
        ACTOR_SIZE_COUNT FX_PAGE ACTOR_PAGE start_dmc audio_bank_map
        RES_DMC_BANK RES_DMC_ADDR RES_DMC_LEN RES_DMC_RATE
        DMC_FRAG_EXPL DMC_PLASMA_EXPL DMC_NEEDLER_EXPL'''.split()
    syms = {}
    for name in names:
        match = re.search(r'sym\t[^\n]*name="' + name + r'",[^\n]*val=0x([0-9A-F]+)', debug)
        if not match:
            raise RuntimeError('Missing symbol ' + name)
        syms[name] = int(match[1], 16)
    # Independent source oracle: ROM offsets from the linker, never the
    # installed PPU pattern/palette RAM under test. Only offsets are passed.
    def linked(name):
        match = re.search(r'sym\t[^\n]*name="' + name +
                          r'",[^\n]*val=0x([0-9A-F]+),seg=(\d+)', debug)
        assert match, 'missing linked symbol ' + name
        address, segment = match.groups()
        start, offset = re.search(r'^seg\tid=' + segment +
            r',[^\n]*start=0x([0-9A-F]+),[^\n]*ooffs=(\d+)', debug, re.M).groups()
        return int(offset) + int(address, 16) - int(start, 16), int(start, 16), int(offset)

    syms['ROM_PALETTE'] = linked('sprite_palettes')[0]
    _, syms['ROM_SPRITE_START'], syms['ROM_SPRITE_OFFSET'] = linked('muzzle_flash_world')
    # emit is shared source in three banks: select the OAM module's instance.
    draw_line = next(line for line in debug.splitlines() if line.startswith('sym\t')
                     and 'name="draw_ent"' in line and 'val=' in line)
    scope = re.search(r'(?:^|,)scope=(\d+)', draw_line)[1]
    emit_line = next(line for line in debug.splitlines() if line.startswith('sym\t')
                     and 'name="emit"' in line and f',scope={scope},' in line and 'val=' in line)
    syms['emit'] = int(re.search(r'val=0x([0-9A-F]+)', emit_line)[1], 16)
    runtime = ROOT / 'tools-local/mesen-combat-feedback'
    runtime.mkdir(parents=True, exist_ok=True)
    source = ROOT / 'tools-local/mesen'
    for path in source.iterdir():
        if path.suffix.lower() in ('.exe', '.dll', '.txt') and not (runtime / path.name).exists():
            shutil.copy2(path, runtime / path.name)
    settings = json.loads((source / 'settings.json').read_text(encoding='utf-8-sig'))
    settings.setdefault('Nes', {}).update(Port1={'Type': 'NesController'},
        Port2={'Type': 'NesController'}, EnablePpuOamRowCorruption=True,
        EnableOamDecay=True, EnablePpuSpriteEvalBug=True)
    (runtime / 'settings.json').write_text(json.dumps(settings))
    results = []
    for split in (False, True):
        (runtime / 'Saves' / rom.with_suffix('.sav').name).unlink(missing_ok=True)
        steps = game.FRONT + (game.JOIN_SPLIT if split else game.JOIN_SOLO)
        steps += [(10, 'A', None), (game.W, '', None)] * 3 + [(10, 'T', None)]
        frame, events = 0, []
        for delay, buttons, _ in steps:
            frame += delay
            if buttons:
                events.append(f'{frame}-{frame+2}:{buttons}')
                frame += 3
        out = ROOT / 'build/previews/combat-feedback' / rom.stem / ('split' if split else 'solo')
        out.mkdir(parents=True, exist_ok=True)
        for name in ('result.json', 'failures.log', 'measurements.jsonl'):
            (out / name).unlink(missing_ok=True)
        env = dict(os.environ, FEEDBACK_OUT=out.as_posix(), FEEDBACK_ROM=rom.as_posix(),
            FEEDBACK_START=str(frame + 300), FEEDBACK_SPLIT=str(int(split)),
            FEEDBACK_SCRIPT=';'.join(events),
            FEEDBACK_SYMS=';'.join(f'{k}={v}' for k, v in syms.items()))
        subprocess.run([str(runtime / 'Mesen.exe'), '--testRunner',
            str(ROOT / 'tools/test_combat_feedback.lua'), str(rom), '--timeout=180'],
            env=env, check=True, timeout=200)
        data = json.loads((out / 'result.json').read_text())
        data['rom_sha256'] = hashlib.sha256(rom.read_bytes()).hexdigest()
        pixel_result = compare_pixels(out, split)
        data['pixels'] = pixel_result
        data['validation_passed'] = (data['failures'] == 0 and data['cases'] == 16
                                     and pixel_result['different'] == 0 and not pixel_result['missing']
                                     and not pixel_result['off_victim'])
        (out / 'result.json').write_text(json.dumps(data, indent=2) + '\n')
        mode = 'split' if split else 'solo'
        print(f'{mode}: cases={data["cases"]} failures={data["failures"]} '
              f'passed={data["validation_passed"]} rom_sha256={data["rom_sha256"]}')
        print(f'  screenshot pixels: compared={pixel_result["compared"]} '
              f'different={pixel_result["different"]} missing={pixel_result["missing"]}')
        print(f'  on-victim source-art overlap failures: {pixel_result["off_victim"]}')
        for result in pixel_result['results']:
            if result['kind'] == 'spark':
                print(f'  displayed spark: {result}')
        # Keep full traces local; stdout is deliberately bounded per case.
        for line in (out / 'measurements.jsonl').read_text().splitlines():
            row = json.loads(line)
            if 'spark_attempt_case' in row and row['spark_attempt_case'] in (0, 1, 14, 15):
                print(f'  spark attempt: {row}')
            if 'spark_scanline_case' in row and row['eligible_pixels'] == 0:
                print(f'  spark scanline: {row}')
            if 'blast_cells' in row:
                print(f'  case{row["case"]} P{row["player"]}: '
                      f'damage={row["damage"]} audio={row["audio_starts"]} '
                      f'blast={row["blast_width"]}x{row["blast_height"]} '
                      f'eligible_pixels={row["eligible_blast_pixels"]}/'
                      f'{row["eligible_spark_pixels"]}')
        failure_log = out / 'failures.log'
        if failure_log.exists():
            lines = failure_log.read_text().splitlines()
            print('\n'.join(lines[:12]))
            if len(lines) > 12:
                print(f'  ({len(lines) - 12} more failure diagnostics in {failure_log})')
        print(f'  Full diagnostics: {out}')
        results.append(data)
    assert all(data['validation_passed'] for data in results), 'See combat-feedback failures.log'


if __name__ == '__main__':
    main()
