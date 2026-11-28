"""CTF full-match Mesen regression. Only sanitized state outcomes are printed.

Fixtures use the loaded Classic collision grid (main) or independently queried
local source slabs (native); they relocate stands, not walls. This is a contact
regression, NOT proof that a shipped flag stand is exploitable on all maps.
"""
import argparse
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import shutil
import struct
import subprocess
import sys
import time

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools'))
import run_game_test as game


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def native_fixture(root, build, output, stress_output=None):
    sys.path.insert(0, str(root / 'tools'))
    spec = importlib.util.spec_from_file_location('objective_source_reference', root / 'tools/source_solid_reference.py')
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    source = mod.SourceSolids(build)
    eye = source.metadata['eye_height']
    # Actual native source slabs, not the Classic grid, decide wall/open cases.
    found = {}
    for y in range(1, 63):
        for x in range(1, 63):
            tx, ty = x*256+128, y*256+128
            for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1), (1, 1), (-1, -1)):
                ax, ay = tx+dx*256, ty+dy*256
                for _, floor in source.intervals(ax, ay):
                    if floor >= 254-eye or source.occupied(ax, ay, floor+eye):
                        continue
                    if source.occupied(tx, ty, floor+eye):
                        continue
                    blocked = source.segment((ax, ay, floor+eye), (tx, ty, floor+eye))
                    # Same standing floor at both ends; don't invent a storey.
                    if not any(hi == floor for _, hi in source.intervals(tx, ty)):
                        continue
                    found.setdefault(blocked, (ax, ay, floor, x, y))
                    if len(found) == 2:
                        output.write_bytes(b''.join(struct.pack('<HHBBB', *found[k]) for k in (1, 0)))
                        if stress_output is not None:
                            # Keep the EXACT existing blocked fixture and floor.
                            # Eight distinct Q8.8 poses within the same 1/8 cell;
                            # independently require source blockage at every pose.
                            bx, by, bz, ex, ey = found[1]
                            poses = [(bx+i, by, bz, ex, ey) for i in range(8)]
                            for px, py, pz, _, _ in poses:
                                assert px//32 == bx//32 and py//32 == by//32
                                assert any(hi == pz for _, hi in source.intervals(px, py))
                                assert not source.occupied(px, py, pz+eye)
                                assert source.segment((px, py, pz+eye), (ex*256+128, ey*256+128, pz+eye))
                            stress_output.write_bytes(b''.join(struct.pack('<HHBBB', *p) for p in poses))
                        return
    raise RuntimeError('No source-proven native wall/open fixture; coverage missing')


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--renderer', choices=('main', 'native'), required=True)
    ap.add_argument('--project-root', type=Path)
    ap.add_argument('--build-dir', type=Path)
    ap.add_argument('--contact-perf', action='store_true', help='extra source-held native stress/query diagnostic')
    args = ap.parse_args(argv)
    if args.contact_perf and args.renderer != 'native':
        ap.error('--contact-perf requires --renderer native')
    root = args.project_root.resolve() if args.project_root else (ROOT if args.renderer == 'main' else ROOT / 'native')
    build = args.build_dir.resolve() if args.build_dir else root / ('build/base-lod-architectural-v2-fit-game' if args.renderer == 'main' else 'build/terrain-game')
    rom = build / ('haloce_base_lod_architectural_v2_fit.nes' if args.renderer == 'main' else 'haloce_terrain.nes')
    debug = build / 'haloce.dbg'
    manifest = json.loads(rom.with_suffix('.build.json').read_text())
    hashes = dict(rom_sha256=sha(rom), debug_sha256=sha(debug))
    if manifest.get('quick') or any(manifest.get(k) != v for k, v in hashes.items()):
        raise RuntimeError('Fresh full build/debug binding required')
    names = '''near_cell start_match init_humans init_bots mode_tick gm_type gm_teams gm_sec gm_over
        gm_limit gm_time a_flags a_hp a_sh a_xl a_xh a_yl a_yh a_team a_carry a_score
        flag_st flag_x flag_y flag_car flag_tmr flag_pos team_score map_id'''.split()
    if args.renderer == 'native':
        names += ['a_floor']
    text = debug.read_text()
    syms = {}
    for name in names:
        m = re.search(r'sym\t[^\n]*name="'+name+r'",[^\n]*val=0x([0-9A-F]+)', text)
        if not m:
            raise RuntimeError('Missing debug symbol '+name)
        syms[name] = int(m[1], 16)
    for name in ('ctf_contact', 'objective_contact'):
        m = re.search(r'sym\t[^\n]*name="'+name+r'",[^\n]*val=0x([0-9A-F]+)', text)
        if m:
            syms[name] = int(m[1], 16)
    if args.renderer == 'native':
        # Bind exec counters to PRG offsets, not ambiguous banked CPU addresses.
        # ld65 debug ooffs includes the 16-byte iNES header; Mesen PRG does not.
        query_offsets = {}
        audit = {}
        for name in ('terrain_los_points', 'tc_point'):
            m = re.search(r'sym\t([^\n]*name="'+name+r'",[^\n]*val=0x[0-9A-F]+[^\n]*)', text)
            if not m:
                raise RuntimeError('Missing query symbol '+name)
            fields = dict(re.findall(r'(\w+)=([^,\n]+)', m[1]))
            seg = re.search(r'seg\t([^\n]*\bid='+fields['seg']+r',[^\n]*)', text)
            if not seg:
                raise RuntimeError('Missing query segment '+name)
            sf = dict(re.findall(r'(\w+)=([^,\n]+)', seg[1]))
            address, start = int(fields['val'], 0), int(sf['start'], 0)
            offset = int(sf['ooffs'], 0) + address - start - 16
            assert offset >= 0
            query_offsets[name] = offset
            audit[name] = dict(segment=sf['name'].strip('"'), address=address, prg_offset=offset)
        link = {}
        for record in re.findall(r'^seg\t([^\n]+)', text, re.MULTILINE):
            fields = dict(re.findall(r'(\w+)=([^,\n]+)', record))
            name = fields['name'].strip('"')
            if name in ('ZEROPAGE', 'BSS', 'WBSS', 'BANK00', 'BANK01', 'CODE'):
                link[name] = {k: int(fields[k], 0) for k in ('start', 'size')}
        assert link['WBSS']['size'] <= 1280, 'WBSS exceeds existing reservation'
        audit = dict(query_binding=audit, link_segments=link,
                     rom_bytes=rom.stat().st_size, world_source_sha256=sha(root / 'src/game/world.s'))
        print('Contact audit: '+json.dumps(audit, sort_keys=True), flush=True)
    runtime = root / 'tools-local/mesen-objective'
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
    # Never overwrite a failed run/control when rebuilding or rerunning.
    out = build / 'objective-test' / str(time.time_ns())
    out.mkdir(parents=True, exist_ok=False)
    print('Objective evidence: '+str(out.relative_to(root)), flush=True)
    if args.renderer == 'native':
        native_fixture(root, build, out / 'cases.bin', out / 'stress.bin' if args.contact_perf else None)
    steps = game.FRONT + game.JOIN_SOLO + [(10, 'A', None), (game.W, '', None)] * 3 + [(10, 'T', None)]
    frame, events = 0, []
    for delay, buttons, _ in steps:
        frame += delay
        if buttons:
            events.append(f'{frame}-{frame+2}:{buttons}')
            frame += 3
    env = dict(os.environ, OBJ_OUT=out.as_posix(), OBJ_RENDERER=args.renderer,
               OBJ_SYMS=';'.join(f'{k}={v}' for k, v in syms.items()), OBJ_SCRIPT=';'.join(events))
    # Explicitly clear optional modes inherited from the invoking environment.
    env.pop('OBJ_LEGACY', None)
    env.pop('OBJ_PERF', None)
    env.pop('OBJ_QUERIES', None)
    if args.contact_perf:
        env['OBJ_PERF'] = '1'
    if args.renderer == 'native':
        env['OBJ_QUERIES'] = ';'.join(f'{k}={v}' for k, v in query_offsets.items())
        (out / 'query-binding.json').write_text(json.dumps(audit, indent=2)+'\n')
    (out / 'result.json').unlink(missing_ok=True)
    proc = subprocess.run([str(runtime / 'Mesen.exe'), '--testRunner',
        str(ROOT / 'tools/test_objective_fairness.lua'), str(rom), '--timeout=120'],
        env=env, timeout=150, capture_output=True)
    (out / 'runtime.stdout.log').write_bytes(proc.stdout)
    (out / 'runtime.stderr.log').write_bytes(proc.stderr)
    if not (out / 'result.json').exists():
        # This script emits only test diagnostics, never geometry/media dumps.
        print(proc.stdout.decode('utf-8', errors='replace')[-4000:])
        print(proc.stderr.decode('utf-8', errors='replace')[-4000:])
        if (out / 'perf-error.txt').exists():
            print((out / 'perf-error.txt').read_text()[-4000:])
        raise RuntimeError('Mesen produced no objective result; exit='+str(proc.returncode))
    result = json.loads((out / 'result.json').read_text())
    result.update(hashes, renderer=args.renderer)
    (out / 'result.json').write_text(json.dumps(result, indent=2)+'\n')
    print(json.dumps(result, sort_keys=True))
    assert proc.returncode == 0 and result['failures'] == 0, 'CTF contact regression'
    assert result['checks'] == 18, 'incomplete two-team contact/lifecycle coverage'
    assert result['eight_actor_probe']['passed'], 'eight-actor blocked-contact probe'
    if args.contact_perf:
        for name in ('eight_actor_probe', 'distinct_actor_probe'):
            probe = result[name]
            assert probe['passed'] and probe['calls'] == 8 and probe['actor_mask'] == 255
            assert probe['los_calls'] > 0 and probe['point_calls'] > 0, 'missing actual native query execution'
        # No speed acceptance threshold: this is bounded diagnostic evidence,
        # not a full tick or a distinct-pose worst-case qualification.
    # A/B control: execute the unchanged original 6502 near_cell routine at
    # the CTF call boundary, not a Python/Lua reimplementation or golden output.
    # This pins the same ROM/debug/gameplay fixture, but is explicitly an
    # instrumented legacy-behaviour control, not an original-ROM hash claim.
    if 'ctf_contact' in syms:
        env['OBJ_LEGACY'] = '1'
        (out / 'result.json').unlink(missing_ok=True)
        legacy = subprocess.run([str(runtime / 'Mesen.exe'), '--testRunner',
            str(ROOT / 'tools/test_objective_fairness.lua'), str(rom), '--timeout=120'],
            env=env, timeout=150, capture_output=True)
        (out / 'legacy.stdout.log').write_bytes(legacy.stdout)
        (out / 'legacy.stderr.log').write_bytes(legacy.stderr)
        control = json.loads((out / 'result.json').read_text())
        control.update(hashes, renderer=args.renderer, control='original_6502_near_cell')
        (out / 'legacy-result.json').write_text(json.dumps(control, indent=2)+'\n')
        (out / 'result.json').write_text(json.dumps(result, indent=2)+'\n')
        print(json.dumps(control, sort_keys=True))
        assert legacy.returncode != 0 and control['checks'] == 18 and control['failures'] == 6
        assert all((not r['passed']) == r['case'].startswith('wall_')
                   for r in control['outcomes']), 'legacy control is not wall-specific'


if __name__ == '__main__':
    main()
