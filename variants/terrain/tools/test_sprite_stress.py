"""Stress OAM ownership across upload handoffs and crowded moving views.

Copied from reviewed reference-main/test_sprite_stress.py (main 7c1a66e).
The allocator replay supplies legal before/after IRQ ownership observations; it
never patches code or changes simulation/interrupt timing. The rest of the run
checks real queued/uploading/displayed pages for writes with hardware PPU options.
"""
import sys
sys.dont_write_bytecode = True
from pathlib import Path
import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools'))
import run_game_test as game
from test_zapper import require_full_build


def run(rom, split):
    dbg = (rom.parent / 'haloce.dbg').read_text()
    names = '''start_match map_id init_bots mode nmi pick_oam_page oam_pages oam_pg oam_begin
        oam_page job_ready job_oam up_active up_oam irq_budget flip_count
        view_one ov_cam oam_end oam_ptr oam_i a_flags a_hp a_sh a_w0 a_flash
        a_wpose a_reload a_charge a_cool a_carry a_walk a_zoom rad_on
        a_xl a_xh a_yl a_yh a_ang a_angf a_team p_type p_xl p_xh p_yl p_yh
        p_life p_tgt it_id it_tmr it_x it_y corpse_age corpse_owner'''.split()
    syms = {n: int(re.search(r'sym\t[^\n]*name="' + n + r'",[^\n]*val=0x([0-9A-F]+)', dbg)[1], 16)
            for n in names}
    runtime = ROOT / 'tools-local/mesen-sprite-stress'
    runtime.mkdir(exist_ok=True)
    source = ROOT / 'tools-local/mesen'
    for p in source.iterdir():
        if p.suffix.lower() in ('.exe', '.dll', '.txt') and not (runtime / p.name).exists():
            shutil.copy2(p, runtime / p.name)
    config = json.loads((source / 'settings.json').read_text(encoding='utf-8-sig'))
    config.setdefault('Nes', {}).update(
        Port1={'Type': 'NesController'}, Port2={'Type': 'NesController'},
        EnablePpuOamRowCorruption=True, EnableOamDecay=True, EnablePpuSpriteEvalBug=True)
    (runtime / 'settings.json').write_text(json.dumps(config))
    (runtime / 'Saves' / rom.with_suffix('.sav').name).unlink(missing_ok=True)
    steps = (game.FRONT + (game.JOIN_SPLIT if split else game.JOIN_SOLO)
             + [(10, 'A', None), (game.W, '', None)] * 3 + [(10, 'T', None)])
    frame, events = 0, []
    for delay, buttons, _ in steps:
        frame += delay
        if buttons:
            events.append(f'{frame}-{frame+2}:{buttons}')
            frame += 3
    out = ROOT / 'build/previews/sprite-stress' / rom.stem / ('split' if split else 'solo')
    out.mkdir(parents=True, exist_ok=True)
    for name in ('result.json', 'failures.log'):
        (out / name).unlink(missing_ok=True)
    env = dict(os.environ, SPRITE_OUT=out.as_posix(), SPRITE_START=str(frame + 300),
               SPRITE_SPLIT=str(int(split)), SPRITE_SCRIPT=';'.join(events),
               SPRITE_SYMS=';'.join(f'{k}={v}' for k, v in syms.items()))
    subprocess.run([str(runtime / 'Mesen.exe'), '--testRunner',
                    str(ROOT / 'tools/test_sprite_stress.lua'), str(rom), '--timeout=90'],
                   env=env, check=True, timeout=110)
    result = json.loads((out / 'result.json').read_text())
    result.update(rom_sha256=hashlib.sha256(rom.read_bytes()).hexdigest(), split=split)
    (out / 'result.json').write_text(json.dumps(result, indent=2) + '\n')
    print(result, flush=True)
    if result['failures']:
        print((out / 'failures.log').read_text(), flush=True)
    assert result['failures'] == 0
    assert result['handoff_cases'] == 9 and result['replayed_flips'] == 9
    assert result['views'] >= 160 and result['flips'] >= 80
    assert result['protected_writes'] == 0 and result['dma_bytes'] > 100000
    assert result['deferred_reads'] > 100 and result['crowded_views'] >= 160
    assert result['weapon_states'] == 10 * 3 * (2 if split else 1)
    assert result['contended_pages'] >= 100 and result['world_cells'] > 160
    assert result['isolation_probes'] == 1 and result['interrupt_read_bypasses'] > 0


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--rom', type=Path, default=ROOT / 'build/haloce.nes')
    ap.add_argument('--split', action='store_true', help='run only split (default: both modes)')
    args = ap.parse_args()
    rom = args.rom.resolve()
    require_full_build(rom)
    for split in ([True] if args.split else [False, True]):
        run(rom, split)


if __name__ == '__main__':
    main()
