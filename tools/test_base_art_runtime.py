"""Explicit neutral-v2 Classic build + source/linked/actual-6502 qualification.

No default-ROM passes are used. Derived media/logs stay in build/, not receipts.
Native ROM integration and human/hardware review are separate outstanding gates.
"""
import sys
sys.dont_write_bytecode = True
import argparse
import ast
import copy
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import site
sys.path.append(site.getusersitepackages())

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'tools'))
sys.path.insert(0, str(ROOT/'tools/assets'))
import numpy as np
from bake_base_lod import bake, architectural_luminance
from pack_base_lod import capture_directory, validate_capture, PALETTE_CODES
import nes

OUT = ROOT/'build/previews/base-art-runtime-v2'


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def sanitized(value):
    """Redact paths BEFORE JSON escaping (Windows backslashes otherwise evade it)."""
    if isinstance(value, str):
        return value.replace(str(ROOT),'<ROOT>').replace(ROOT.as_posix(),'<ROOT>').replace(str(Path.home()),'<HOME>')
    if isinstance(value, dict):
        return {k:sanitized(v) for k,v in value.items()}
    if isinstance(value, list):
        return [sanitized(v) for v in value]
    return value


def baseline_snapshot():
    """Read only: never create/rebake the canonical legacy caches or builds."""
    result = {}
    for name in ('base-lod', 'base-lod-fit', 'base-lod-game', 'base-lod-fit-game'):
        folder = ROOT/'build'/name
        for path in sorted(folder.rglob('*')):
            if path.is_file():
                result[path.relative_to(ROOT).as_posix()] = sha(path)
    return result


def negative_contracts():
    """Source-free mutations: no missing media can disguise a style/cache failure."""
    assert str(ROOT) not in json.dumps(sanitized({'command':[str(ROOT/'build/art')]}))
    assert sanitized(str(ROOT/'build/art')).startswith('<ROOT>')
    data = bytes(64512)
    m = dict(format=2, map='bloodgulch', profile_version=1, tone_version=2,
        width=48, height=24, angles=32, distances=[8,12,24], palette_pair=[16,45],
        transparent_code=1, black_code=0, depth_fraction_bits=4, minimum_distance=6.,
        samples_per_axis=1, fitted_projection=True, colour_bytes=288,
        column_depth_bytes=48, bytes=64512, world_span=16., world_height=8.,
        clip_policy='reject', edge_touched_views=0,
        payload_sha256=hashlib.sha256(data).hexdigest(),
        views=[dict(team='blue' if i<96 else 'red', distance=[8,12,24][i%96//32],
                    direction=i%32, offset=i*336, bytes=336) for i in range(192)])
    validate_capture(m, data, True)
    from bake_base_lod import ARCHITECTURAL
    candidate = dict(m, capture_style='architectural', style_version=2,
        runtime_palette_codes=PALETTE_CODES, fixed_exposure=ARCHITECTURAL['bloodgulch'],
        preview_palette_mode='shared-neutral-concrete')
    validate_capture(candidate, data, True, 'architectural')
    cases = [(m, data, True, 'architectural'), (candidate, data, True, 'legacy')]
    for key, value in dict(style_version=1, runtime_palette_codes=[15,15,45,16],
            palette_pair=[45,16], profile_version=2, angles=8, tone_version=3,
            fitted_projection=False, transparent_code=0, distances=[8,24,12],
            edge_touched_views=1, payload_sha256='0'*64).items():
        changed = copy.deepcopy(candidate); changed[key] = value
        cases.append((changed, data, True, 'architectural'))
    changed = copy.deepcopy(candidate); changed['views'][191]['direction'] = 30
    cases.append((changed, data, True, 'architectural'))
    cases.append((candidate, data[:-1]+b'\x01', True, 'architectural'))
    for args in cases:
        try:
            validate_capture(*args)
        except ValueError:
            pass
        else:
            raise AssertionError('stale/mismatched capture was accepted')
    from pack_base_lod import pack
    for name in ('base-lod','base-lod-fit','base-lod-game','base-lod-fit-game'):
        try:
            pack(ROOT/'build'/name, True, 'architectural')
        except ValueError:
            pass
        else:
            raise AssertionError('candidate pack accepted a legacy destination')
    assert capture_directory(True) != capture_directory(True, 'architectural')
    assert capture_directory(False, 'architectural') != capture_directory(True, 'architectural')
    return dict(stale_style_version_palette_format_order_hash_rejections=len(cases),
                reserved_destination_rejections=4)


def source_and_pack_checks(build):
    """Rebake all 192 correct-style frames, compare every code/depth and fit field."""
    source = capture_directory(True, 'architectural')
    candidate = json.loads((source/'base-views.json').read_text())
    data = (source/'base-views.bin').read_bytes()
    validate_capture(candidate, data, True, 'architectural')
    from visual_source import Scene
    from base_visual_profiles import source_structures
    from test_base_art_readability import check_rays, digest_parts
    scene = Scene('bloodgulch'); scene_digest = digest_parts(scene.parts)
    profile, structures = source_structures(scene)
    captures = {}
    def before(item, codes, lit):
        captures[(item['team'], item['distance'], item['direction'])] = dict(item)
    legacy = bake(OUT/'reference-legacy-fit', 32, fit_projection=True, capture_observer=before)
    def after(item, codes, lit):
        old = captures.pop((item['team'], item['distance'], item['direction']))
        for field in ('camera','capture_span','capture_vertical_offset','capture_row_offset','depth'):
            assert item[field] == old[field], field
        for field in ('rgba','coverage','source_depth'):
            np.testing.assert_array_equal(item[field], old[field])
        expected_lit = architectural_luminance(item['rgba'],item['coverage'],item['source_depth'],
            item['materials'],item['capture_span']/48,'bloodgulch')
        np.testing.assert_array_equal(lit, expected_lit)
        levels = nes.NES_LAB[[15,16,45],0]
        expected = np.array([0,2,3],np.uint8)[((expected_lit[...,None]-levels)**2).argmin(-1)]
        expected[~old['coverage']] = 1
        np.testing.assert_array_equal(codes, expected)
        check_rays(item, structures[0 if item['team']=='blue' else 1], profile, angles=32)
    fresh = bake(OUT/'reference-architectural-fit',32,fit_projection=True,
                 style='architectural',capture_observer=after)
    assert not captures
    assert data == (OUT/'reference-architectural-fit/base-views.bin').read_bytes()
    assert candidate == fresh
    assert legacy['structures'] == candidate['structures']
    fields = ('camera','capture_span','capture_vertical_offset','capture_row_offset','edge_pixels','opaque_texels')
    for a,b in zip(legacy['views'], candidate['views']):
        assert all(a[k] == b[k] for k in fields)
    old = (OUT/'reference-legacy-fit/base-views.bin').read_bytes()
    for i in range(192):
        start = i*336
        assert old[start+288:start+336] == data[start+288:start+336]
        a = np.array([(v>>s)&3 for v in old[start:start+288] for s in (0,2,4,6)])
        b = np.array([(v>>s)&3 for v in data[start:start+288] for s in (0,2,4,6)])
        np.testing.assert_array_equal(a==1, b==1)
    # Independent legacy pin is the existing unfitted recipe, never a new pin.
    pinned = bake(OUT/'reference-legacy',32)
    assert pinned['payload_sha256'] == '9fb9ff987500cb4c4fa57afe2aab097dd000d2f166349ef9a71df98f839323a4'
    from base_overlay import geometry
    packed = geometry(build)
    assert packed['capture_style']=='architectural' and packed['style_version']==2
    assert packed['runtime_palette_codes']==[15,15,16,45]
    assert packed['capture_manifest_sha256']==sha(source/'base-views.json')
    payload = (build/'base_geometry.bin').read_bytes()
    assert payload[packed['data_offset']:] == data
    assert digest_parts(scene.parts)==scene_digest
    scene.verify_input()
    return dict(frames=192, independent_ray_probes_per_frame=8, exact_mask_depth_fit_pivot_source=True,
        legacy_unfitted_sha256=pinned['payload_sha256'], legacy_fitted_sha256=legacy['payload_sha256'],
        source_sha256=candidate['source_sha256'], candidate_capture_sha256=candidate['payload_sha256'],
        candidate_manifest_sha256=sha(source/'base-views.json'), packed_sha256=packed['sha256'])


def link_checks(rom):
    from base_overlay import verify
    verify(rom.parent,rom,(rom.parent/'base_runtime.bin').read_bytes())
    receipt = json.loads(rom.with_suffix('.build.json').read_text())
    assert receipt['base_art_style']=='architectural' and receipt['base_art_style_version']==2
    assert receipt['base_geometry_manifest_sha256']==sha(rom.parent/'base_geometry.json')
    from test_zapper import require_full_build
    require_full_build(rom)
    return dict(rom_sha256=sha(rom), debug_sha256=sha(rom.parent/'haloce.dbg'),
        linked_runtime_sha256=sha(rom.parent/'base_runtime.bin'))


def symbols_for_base_game(debug):
    # Reuse the exact existing gate's symbol list, without its hard-coded ROM/build recipe.
    tree = ast.parse((ROOT/'tools/test_base_game.py').read_text())
    main = next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='main')
    assignment = next(n for n in main.body if isinstance(n,ast.Assign) and
                      any(isinstance(t,ast.Name) and t.id=='names' for t in n.targets))
    names = ast.literal_eval(assignment.value)
    symbols = {}
    for name in names:
        match = re.search(r'sym\t[^\n]*name="'+name+r'",[^\n]*?val=0x([0-9A-F]+)',debug)
        if not match:
            raise ValueError('missing live-game symbol '+name)
        symbols[name] = int(match[1],16)
    return symbols


def base_game_gate(rom, split):
    """Existing actual6502 Lua, all existing assertions plus orbit and clipping."""
    import run_game_test as game
    runtime = ROOT/'tools-local/mesen-base-art-runtime'
    runtime.mkdir(parents=True,exist_ok=True)
    original = ROOT/'tools-local/mesen'
    for p in original.iterdir():
        if p.suffix.lower() in ('.exe','.dll','.txt') and not (runtime/p.name).exists():
            shutil.copy2(p,runtime/p.name)
    settings = json.loads((original/'settings.json').read_text(encoding='utf-8-sig'))
    settings.setdefault('Nes',{}).update(Port1={'Type':'NesController'},Port2={'Type':'NesController'},
        EnablePpuOamRowCorruption=True,EnableOamDecay=True,EnablePpuSpriteEvalBug=True)
    (runtime/'settings.json').write_text(json.dumps(settings))
    (runtime/'Saves'/rom.with_suffix('.sav').name).unlink(missing_ok=True)
    steps = game.FRONT+(game.JOIN_SPLIT if split else game.JOIN_SOLO)+[
        (10,'A',None),(game.W,'',None)]*3+[(10,'T',None)]
    frame, events = 0, []
    for delay,buttons,_ in steps:
        frame += delay
        if buttons:
            events.append(f'{frame}-{frame+2}:{buttons}'); frame += 3
    out = OUT/('split-orbit-clipping' if split else 'solo-orbit-clipping')
    out.mkdir(parents=True,exist_ok=True)
    for name in ('result.json','profile.json','failures.log'):
        (out/name).unlink(missing_ok=True)
    syms = symbols_for_base_game((rom.parent/'haloce.dbg').read_text())
    env = dict(os.environ,BASE_GAME_OUT=out.as_posix(),BASE_GAME_SPLIT=str(int(split)),
        BASE_GAME_SAMPLES='0',BASE_GAME_ORBIT='1',BASE_GAME_SYNTHETIC_CLIPPING='1',
        BASE_GAME_ROM=rom.as_posix(),BASE_GAME_SYMS=';'.join(f'{k}={v}' for k,v in syms.items()),
        BASE_GAME_SCRIPT=';'.join(events))
    subprocess.run([str(runtime/'Mesen.exe'),'--testRunner',str(ROOT/'tools/test_base_game.lua'),
        str(rom),'--timeout=90'],env=env,check=True,timeout=110)
    result = json.loads((out/'result.json').read_text())
    profile = json.loads((out/'profile.json').read_text())
    assert result['failures']==0 and result['captures']==15 and result['native_views']>=8
    assert result['display_frames'] >= (35 if split else 50) and result['display_bytes']>=25000
    assert result['pattern_checks']>=1000 and result['synthetic_clip_columns']>=1000
    assert all(profile['marker_cells'][t]>0 for t in ('red','blue'))
    # Lua also checks the actual live full map palette and linked CHR patterns.
    result['rom_sha256'] = sha(rom)
    (out/'result.json').write_text(json.dumps(result,indent=2)+'\n')
    return result


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--contracts-only',action='store_true',help='source-free cache negative tests only; NOT runtime qualification')
    args = ap.parse_args()
    OUT.mkdir(parents=True,exist_ok=True)
    report = dict(status='incomplete', scope='Classic opt-in neutral v2; native and hardware not qualified', gates=[])
    before = baseline_snapshot()
    def save():
        (OUT/'qualification.json').write_text(json.dumps(sanitized(report),indent=2)+'\n')
    def run(script, *args):
        command = [sys.executable,'-I',str(ROOT/'tools'/script),*map(str,args)]
        entry = dict(command=[script,*map(str,args)],status='running'); report['gates'].append(entry); save()
        log_path = OUT/(Path(script).stem+f'-{len(report["gates"])}.log')
        with log_path.open('w') as log:
            result = subprocess.run(command,stdout=log,stderr=subprocess.STDOUT)
        entry.update(status='pass' if result.returncode==0 else 'fail',exit_code=result.returncode,
                     log_sha256=sha(log_path))
        save()
        if result.returncode:
            diagnostic = log_path.read_text().replace(str(ROOT),'<ROOT>').replace(str(Path.home()),'<HOME>')
            lines = diagnostic.splitlines()
            unresolved = sorted(set(line for line in lines if 'Unresolved external' in line))
            print('\n'.join(unresolved) if unresolved else diagnostic[-6000:],flush=True)
            raise RuntimeError('gate failed: '+script+'; see local qualification log')
    try:
        report['contracts'] = negative_contracts(); save()
        print('Source-free style/cache negative contracts passed.',flush=True)
        if args.contracts_only:
            report['status']='contracts-only; runtime NOT run'
            return
        build = ROOT/'build/base-lod-architectural-v2-fit-game'
        run('assets/pack_base_lod.py','--output',build,'--fit-projection','--style','architectural')
        report['source_and_pack'] = source_and_pack_checks(build); save()
        print(json.dumps(report['source_and_pack']),flush=True)
        run('test_base_symmetry.py')
        run('build.py','--base-lod','--fit-base-lod','--base-art-style','architectural')
        rom = build/'haloce_base_lod_architectural_v2_fit.nes'
        identity = sha(rom); report['linked_rom_sha256']=identity; save()
        report['linked'] = link_checks(rom); save()
        for split in (False,True):
            report['base_game_split' if split else 'base_game_solo'] = base_game_gate(rom,split); save()
            run('test_weapon_visibility.py','--rom',rom,'--pixels',*(['--split'] if split else []))
            run('test_frame_pipeline.py','--rom',rom,'--backpressure',*(['--split'] if split else []))
            run('test_map_display.py','--rom',rom,'--maps',','.join(map(str,range(19))),
                '--no-bots',*(['--split'] if split else []))
        run('test_base_filter.py','--rom',rom)
        assert sha(rom)==identity
        report['status']='Classic automated gates passed; native/human/hardware acceptance outstanding'
    except Exception as error:
        report['failure']=str(error).replace(str(ROOT),'<ROOT>')
        report['status']='blocked or failed; NOT qualified'
        raise
    finally:
        report['legacy_snapshot_unchanged'] = baseline_snapshot()==before
        report['legacy_snapshot_files'] = len(before)
        save()
        paths = ('tools/assets/bake_base_lod.py','tools/assets/base_visual_profiles.py',
            'tools/assets/pack_base_lod.py','tools/build.py','tools/test_base_art_readability.py',
            'tools/test_base_art_runtime.py','tools/test_base_symmetry.py','tools/test_base_art_review.py',
            'tools/test_base_game.py','tools/test_base_game.lua','tools/test_base_filter.py',
            'tools/test_base_filter.lua','tools/test_frame_pipeline.py','tools/test_frame_pipeline.lua',
            'tools/test_weapon_visibility.py','tools/test_weapon_visibility.lua',
            'tools/test_map_display.py','tools/test_map_display.lua',
            'src/game/mapload.s','src/engine/base_lod_world.inc','src/engine/base_lod_view.inc')
        report['source_provenance_sha256'] = {p:sha(ROOT/p) for p in paths}
        save()
        safe = json.dumps(sanitized(report),indent=2)
        (OUT/'neutral-art-evidence.json').write_text(safe+'\n',encoding='utf-8')
        print(safe,flush=True)
        assert report['legacy_snapshot_unchanged'], 'legacy outputs changed'


if __name__=='__main__':
    main()
