"""Real-Mesen inventory access regression; ROM-derived ID-only pickup oracle.

Configuration is supplied at the ordinary apply_cfg entry, before it runs;
no inventory, aw_on/aw_all, weapon ID or ammunition writes are permitted by this
harness. Select and radial actions use controller input. Death is a fixture.
All evidence stays local; output contains only IDs, counts and hashes.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools'))
import run_game_test as game


def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--renderer', required=True, choices=('main', 'native'))
    ap.add_argument('--project-root', type=Path, help='Explicit standalone project root')
    ap.add_argument('--build-dir', type=Path, help='Exact build directory under test')
    ap.add_argument('--split', action='store_true')
    ap.add_argument('--smoke', action='store_true', help='diagnostic three-mode first-map run; NOT full acceptance')
    args = ap.parse_args()
    root = args.project_root.resolve() if args.project_root else (ROOT if args.renderer == 'main' else ROOT / 'native')
    build = args.build_dir.resolve() if args.build_dir else root / ('build/base-lod-architectural-v2-fit-game' if args.renderer == 'main' else 'build/terrain-game')
    rom = build / ('haloce_base_lod_architectural_v2_fit.nes' if args.renderer == 'main' else 'haloce_terrain.nes')
    debug = build / 'haloce.dbg'
    binding = dict(rom_sha256=sha(rom), debug_sha256=sha(debug))
    manifest = json.loads(rom.with_suffix('.build.json').read_text())
    assert not manifest.get('quick') and all(manifest.get(k) == v for k, v in binding.items()), 'Fresh full ROM/debug binding required'
    text, data = debug.read_text(), rom.read_bytes()

    def symbol(name):
        m = re.search(r'^sym\t([^\n]*name="' + name + r'",[^\n]*val=0x[0-9A-F]+[^\n]*)', text, re.M)
        if not m:
            raise RuntimeError('Missing symbol ' + name)
        return dict(re.findall(r'(\w+)=([^,\n]+)', m[1]))

    def offset(name):
        s = symbol(name)
        seg = re.search(r'^seg\t([^\n]*\bid=' + s['seg'] + r',[^\n]*)', text, re.M)
        f = dict(re.findall(r'(\w+)=([^,\n]+)', seg[1]))
        return int(f['ooffs'], 0) + int(s['val'], 0) - int(f['start'], 0)

    # Decode original packed map headers directly, independently of aw_fill and
    # the runtime's truncated/reordered 42-slot pickup table. Never export poses.
    oracle = []
    for i in range(19):
        p = offset(f'map_hdr_{i:02d}')
        assert data[p] == i
        p += 21
        p += 1 + data[p]  # styles
        p += 1 + 4 * data[p]  # spawns
        n = data[p]
        ids = [data[p + 3 + 4*j] for j in range(n)]
        physical = ([v for v in ids if v < 15 and v not in (10, 11)] +
                    [v for v in ids if v in (10, 11)])[:42]
        oracle.append(dict(map=i, weapons=sorted(set(v for v in ids if v < 10)),
                           source_items=n, physical=physical))
    # Independent raw-data oracle: do not import the generator or infer initial
    # rounds from max reserve. Fail closed if raw extraction is unavailable.
    raw = root / 'build/work/weapon_stats.json'
    weapons = json.loads(raw.read_text())['weapons']
    order = ('assault_rifle', 'pistol', 'sniper_rifle', 'rocket_launcher', 'shotgun',
             'plasma_pistol', 'plasma_rifle', 'needler', 'flamethrower', 'fuel_rod')
    starts = []
    for name in order:
        blocks = weapons[name]['magazines']
        if not blocks or blocks[0]['rounds loaded maximum'] == 0:
            starts.append((100, 0))
        else:
            b = blocks[0]
            initial, capacity, loaded = (b[k] for k in ('rounds total initial',
                'rounds reserved maximum', 'rounds loaded maximum'))
            assert all(type(v) is int and v >= 0 for v in (initial, capacity, loaded))
            assert loaded <= 255
            in_hand = min(initial, loaded)
            starts.append((in_hand, min(initial-in_hand, capacity, 255)))
    for name, values in [('wp_startmag', [v[0] for v in starts]),
                         ('wp_startres', [v[1] for v in starts])]:
        assert list(data[offset(name):offset(name)+10]) == values, 'Compiled initial ammo mismatch'
    generated = (build / 'weapon_modes.inc').read_text()
    assert sha(raw) in generated, 'Starting-ammo source binding mismatch'
    # Depletion bound uses the compiled, source-generated cadence/reload tables.
    # Allow every bounded physical AR pickup to replenish once during the hold;
    # the fixture fails (rather than editing items) if sustained pickup prevents empty.
    mag = data[offset('wp_mag')]
    delay = data[offset('wp_delay')]
    reload_ticks = data[offset('wp_reload')]
    max_rounds = sum(starts[0]) + sum(v == 0 for v in oracle[0]['physical']) * 255
    depletion_ticks = max_rounds * (delay + 1) + ((max_rounds + mag - 1)//mag) * (reload_ticks + 1)
    target = 3 if args.smoke else 57
    players = 2 if args.split else 1
    # Per case: spawn + respawn per human, 20 taps + two radial actions,
    # four video frames per logic tick, plus menu transitions. Wall cap stays
    # below the owner command's 900 seconds; failures retain partial diagnostics.
    frame_budget = target * (players * 2 * (20*18 + 2*34) * 4 + 1500) + depletion_ticks * 4
    binding['ammo_source_sha256'] = sha(raw)
    out = build / 'weapon-cycle-test' / str(time.time_ns())
    out.mkdir(parents=True)
    (out / 'oracle.json').write_text(json.dumps(oracle, indent=2)+'\n')
    print('Cycle evidence: ' + str(out.relative_to(root)), flush=True)
    print('Battle Creek decoded weapon IDs: ' + str(oracle[0]['weapons']), flush=True)
    names = '''apply_cfg game_tick cur_bank_a000 cfg_map cfg_allwpn cfg_bots cfg_weapons cfg_time_limit cfg_score_limit
        cfg_humans a_flags a_hp a_sh a_w0 a_mag0 a_res0 a_w1 a_mag1 a_res1 a_reload a_charge a_wpose a_cool
        a_resp gm_over map_id item_n it_id aw_tot aw_all cfg_type aw_fill take_item taken'''.split()
    syms = {n: int(symbol(n)['val'], 0) for n in names}
    # Native terrain setup lives in BANK00, unlike MAIN's fixed setup called
    # with BANK01 mapped. Derive switchable setup bank from the linked symbol;
    # never treat a CPU address as a globally unique callback location.
    syms['apply_bank'] = ((offset('apply_cfg')-16)//8192
                          if 0xA000 <= syms['apply_cfg'] < 0xC000 else 1)
    # Banked CPU addresses alias unrelated PRG code. Lua must check the actual
    # mapped logic bank as well as gameplay mode before using either callback.
    # Inventory symbols are read-only, except the documented death fixture.
    runtime = root / 'tools-local/mesen-cycle'
    runtime.mkdir(parents=True, exist_ok=True)
    original = root / 'tools-local/mesen'
    for p in original.iterdir():
        if p.suffix.lower() in ('.exe', '.dll', '.txt'):
            shutil.copy2(p, runtime / p.name)
    config = json.loads((original / 'settings.json').read_text(encoding='utf-8-sig'))
    config.setdefault('Nes', {}).update(Port1={'Type': 'NesController'}, Port2={'Type': 'NesController'},
        EnablePpuOamRowCorruption=True, EnableOamDecay=True, EnablePpuSpriteEvalBug=True)
    (runtime / 'settings.json').write_text(json.dumps(config))
    (runtime / 'Saves' / rom.with_suffix('.sav').name).unlink(missing_ok=True)
    steps = game.FRONT + (game.JOIN_SPLIT if args.split else game.JOIN_SOLO) + [(10, 'A', None), (game.W, '', None)]*3 + [(10, 'T', None)]
    frame, events = 0, []
    for delay, buttons, _ in steps:
        frame += delay
        if buttons:
            events.append(f'{frame}-{frame+2}:{buttons}')
            frame += 3
    env = dict(os.environ, CYCLE_OUT=out.as_posix(), CYCLE_SPLIT=str(int(args.split)),
        CYCLE_TARGET=str(target), CYCLE_FRAME_BUDGET=str(frame_budget),
        CYCLE_DEPLETION=str(depletion_ticks), CYCLE_AMMO=';'.join(f'{m},{r}' for m,r in starts),
        CYCLE_SYMS=';'.join(f'{k}={v}' for k, v in syms.items()), CYCLE_SCRIPT=';'.join(events),
        CYCLE_ORACLE=';'.join(','.join(map(str, o['weapons'])) for o in oracle),
        CYCLE_PHYSICAL=';'.join(','.join(map(str, o['physical'])) for o in oracle))
    try:
        proc = subprocess.run([str(runtime / 'Mesen.exe'), '--testRunner', str(ROOT / 'tools/test_weapon_cycle.lua'),
                               str(rom), '--timeout=820'], env=env, timeout=850, capture_output=True)
        (out / 'runtime.stdout.log').write_bytes(proc.stdout)
        (out / 'runtime.stderr.log').write_bytes(proc.stderr)
    except subprocess.TimeoutExpired as exc:
        (out / 'runtime.stdout.log').write_bytes(exc.stdout or b'')
        (out / 'runtime.stderr.log').write_bytes(exc.stderr or b'')
        raise RuntimeError('Cycle runtime timeout; retained logs') from None
    result_file = out / 'result.json'
    if not result_file.exists():
        # Runtime diagnostics only; no images, poses or retail data.
        print(proc.stdout.decode('utf-8', errors='replace')[-3000:])
        print(proc.stderr.decode('utf-8', errors='replace')[-3000:])
        trace = out / 'trace.txt'
        if trace.exists():
            print(trace.read_text()[-3000:])
        raise RuntimeError('Missing cycle result; runtime exit='+str(proc.returncode)+'; retained logs')
    result = json.loads(result_file.read_text())
    from collections import Counter
    categories = Counter(re.sub(r'\d+', '#', line.split(': ', 1)[-1].strip())
                         for line in (out / 'trace.txt').read_text().splitlines())
    result['failure_categories'] = dict(categories)
    result['failure_samples'] = (out / 'trace.txt').read_text().splitlines()[:12]
    result.update(binding)
    result['smoke'] = args.smoke
    (out / 'result.json').write_text(json.dumps(result, indent=2)+'\n')
    print(json.dumps(result, sort_keys=True), flush=True)
    assert proc.returncode == 0 and result['failures'] == 0 and result['matches'] == target, 'Inventory cycle regression'


if __name__ == '__main__':
    main()
