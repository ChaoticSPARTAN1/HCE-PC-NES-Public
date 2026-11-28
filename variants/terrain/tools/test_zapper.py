"""Exercise the full-menu ROM with Mesen's actual port-2 Zapper model.

Uses an isolated portable configuration; never changes the user's controllers.
Requires a fresh full tools/build.py build (not --quick).
"""
import hashlib
import argparse
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.dont_write_bytecode=True
sys.path.insert(0, str(ROOT / 'tools'))
import run_game_test as game


def require_full_build(rom=None):
    rom = Path(rom) if rom is not None else ROOT / 'build/haloce.nes'
    manifest = json.loads(rom.with_suffix('.build.json').read_text())
    if (manifest['quick'] or manifest['rom_sha256'] != hashlib.sha256(rom.read_bytes()).hexdigest()
            or manifest['debug_sha256'] != hashlib.sha256((rom.parent / 'haloce.dbg').read_bytes()).hexdigest()):
        raise RuntimeError('Rebuild the full ROM with tools/build.py before testing.')


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--rom',type=Path,default=ROOT/'build/haloce.nes')
    parser.add_argument('--map',type=int,choices=range(19))
    parser.add_argument('scenarios',nargs='*')
    args=parser.parse_args()
    rom=args.rom.resolve()
    require_full_build(rom)
    runtime = ROOT / 'tools-local/mesen-zapper'
    runtime.mkdir(parents=True, exist_ok=True)
    original = ROOT / 'tools-local/mesen'
    for path in original.iterdir():
        if path.suffix.lower() in ('.exe', '.dll', '.txt'):
            dest = runtime / path.name
            if not dest.exists():
                shutil.copy2(path, dest)
    config = json.loads((original / 'settings.json').read_text(encoding='utf-8-sig'))
    config.setdefault('Nes', {}).update(Port2={'Type': 'NesZapper'},
        EnablePpuOamRowCorruption=True, EnableOamDecay=True, EnablePpuSpriteEvalBug=True)
    (runtime / 'settings.json').write_text(json.dumps(config), encoding='utf-8')
    debug = (rom.parent / 'haloce.dbg').read_text()
    from test_body_visibility import body_frame
    corpse_tiles=','.join(str(c[1]) for c in body_frame(rom,debug))
    names = ['mode', 'cfg_humans', 'gm_teams', 'a_team', 'a_flags', 'a_w0', 'a_hp', 'a_sh', 'a_xl',
             'a_xh', 'a_yl', 'a_yh', 'a_ang', 'a_cool', 'a_reload', 'a_carry',
             'a_mag0', 'a_charge', 'snes_pad', 'p_owner', 'p_ang', 'p_type', 'p_tgt', 'proj_set_vel', 'zap_probe', 'zap_light_frame', 'zap_rect', 'zap_frame', 'cur_bank_a000',
             'start_match','map_id','cfg_controls','buffer_free','pick_oam_page','up_active','up_buf',
             'corpse_owner','corpse_age','it_id','it_x','it_y']
    values = {}
    for name in names:
        match = re.search(r'sym\tid=\d+,name="' + re.escape(name) + r'",[^\n]*?val=0x([0-9A-F]+)', debug)
        if match:
            values[name] = int(match[1], 16)
    values.setdefault('cur_bank_a000', 0xF6)
    frame_body='zap_frame_banked' if 'name="zap_frame_banked"' in debug else 'zap_frame'
    parent=re.search(r'sym\tid=(\d+),name="'+frame_body+r'",[^\n]*val=',debug)[1]
    values['zap_wait']=int(re.search(r'sym\t[^\n]*name="@wait",[^\n]*parent='+parent+r',[^\n]*val=0x([0-9A-F]+)',debug)[1],16)
    scenarios = args.scenarios or ['hit', 'miss', 'pad', 'ambient', 'rocket_hit', 'rocket_miss',
        'auto', 'auto_pistol', 'semi_pistol', 'auto_release', 'empty', 'reload', 'reload_release', 'cooldown', 'overheat', 'queued', 'snes_r',
        'charge_hit', 'charge_miss', 'charge_cancel', 'charge_reload']
    for scenario in scenarios:
        out = ROOT / 'build/previews/zapper' / scenario
        if rom.stem!='haloce' or args.map is not None:
            out=ROOT/'build/previews/zapper'/rom.stem/('map-'+str(args.map))/scenario
        out.mkdir(parents=True, exist_ok=True)
        # Normal menu input, one joined profile. Battle Creek keeps this fast.
        steps = game.FRONT + game.JOIN_SOLO + [(10, 'A', None), (game.W, '', None),
            (10, 'A', None), (game.W, '', None), (10, 'A', None), (game.W, '', None)]
        blocked = scenario in ('empty', 'reload', 'reload_release', 'cooldown', 'overheat')
        if scenario == 'pad':
            steps += [(10, 'E', None)]  # AUTO -> controller only
        frame, events = 0, []
        for wait, buttons, _ in steps:
            frame += wait
            if buttons:
                events.append(f'{frame}-{frame+2}:{buttons}')
                frame += 3
        lobby = frame + 30
        frame += 50
        events.append(f'{frame}-{frame+2}:T')
        play = frame + 300
        save = runtime / 'Saves'/rom.with_suffix('.sav').name
        if save.exists():
            save.unlink()
        env = dict(os.environ, ZAP_OUT=out.as_posix(), ZAP_CASE=scenario,
                   ZAP_SCRIPT=';'.join(events), ZAP_LOBBY=str(lobby),
                   ZAP_PLAY=str(play), ZAP_SYMS=json.dumps(values), ZAP_BODY_TILES=corpse_tiles)
        if args.map is not None:
            env['ZAP_MAP']=str(args.map)
        # Lua has no built-in JSON parser: expose a simple numeric assignment list.
        env['ZAP_SYMS'] = ';'.join(f'{k}={v}' for k, v in values.items())
        (out / 'result.json').unlink(missing_ok=True)
        subprocess.run([str(runtime / 'Mesen.exe'), '--testRunner',
            (ROOT / 'tools/test_zapper.lua').as_posix(), rom.as_posix(),
            '--timeout=90'], env=env, check=True, timeout=120)
        result = json.loads((out / 'result.json').read_text())
        result.update(rom_sha256=hashlib.sha256(rom.read_bytes()).hexdigest(),map_override=args.map)
        (out/'result.json').write_text(json.dumps(result,indent=2)+'\n')
        print(scenario, result)
        assert result['device'] == 1, 'actual Zapper was not detected'
        assert result['humans'] == result['mode'] == 1, 'gun joined as a second player'
        if scenario.startswith('charge_'):
            full = scenario in ('charge_hit', 'charge_miss')
            assert result['active'] == 1 and result['probes'] == (2 if full else 1)
            assert result['spent'] == (12 if full else 1), 'incorrect optical charge drain'
            assert result['charged'] == (1 if scenario == 'charge_hit' else 0)
            assert result['charged_target'] == (2 if scenario == 'charge_hit' else 255)
            assert result['projectiles'] == (0 if scenario == 'charge_miss' else (2 if full else 1))
            assert result['angle_errors'] == 0
            if scenario == 'charge_miss':
                assert result['damage'] == 0
        elif scenario in ('auto', 'auto_pistol', 'auto_release'):
            assert result['active'] == 1 and result['probes'] >= 2 and result['spent'] >= 2
            assert result['damage'] > 0 and result['target'] == 2
            if scenario=='auto_release':
                assert result['late_repeat_requests']==0, 'repeat started after trigger release'
                assert result['wait_release']==1 and result['probes']==result['spent']==2, 'queued repeat did not cancel on release'
        elif scenario=='semi_pistol':
            assert result['active']==1 and result['probes']==1 and result['spent']==1 and result['damage']>0
        elif blocked or scenario == 'snes_r':
            assert result['active'] == 1 and result['probes'] == 0
            assert result['spent'] == (1 if scenario == 'snes_r' else 0)
            if scenario == 'snes_r':
                assert result['snes'] == 1 and result['damage'] > 0
        elif scenario == 'pad':
            assert result['active'] == 0 and result['probes'] == 0
        else:
            assert result['active'] == 1 and result['probes'] == 1
            assert result['target'] == (2 if scenario in ('hit', 'rocket_hit') else 255)
            assert result['spent'] == 1, 'trigger must consume exactly one round'
        if scenario in ('hit', 'rocket_hit'):
            assert result['damage'] > 0, 'optical target did not receive weapon damage'
            assert result['cursor_seen'] == 1 and result['cursor_returned'] == 1
        if scenario=='corpse':
            assert result['corpse_cells']>0 and result['aimX']>=0 and result['aimY']>=0
            assert result['damage']==0 and result['target']==255 and result['cursor_seen']==0
        if scenario.startswith('rocket'):
            assert result['projectiles'] == (1 if scenario == 'rocket_hit' else 0)
            assert result['angle_errors'] == 0
        assert result['resumed'] == 1, 'game display did not resume after the probe'


if __name__ == '__main__':
    main()
