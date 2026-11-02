"""Verify explosion presentation and bounded unseen lifetimes in the actual game."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.dont_write_bytecode = True
sys.path.insert(0, str(ROOT / 'tools'))
import run_game_test as game
from test_zapper import require_full_build


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--rom', type=Path, default=ROOT/'build/haloce.nes')
    args = ap.parse_args()
    rom = args.rom.resolve()
    require_full_build(rom)
    runtime = ROOT/'tools-local/mesen-explosion-presentation'
    runtime.mkdir(parents=True, exist_ok=True)
    original = ROOT/'tools-local/mesen'
    for p in original.iterdir():
        if p.suffix.lower() in ('.exe', '.dll', '.txt') and not (runtime/p.name).exists():
            shutil.copy2(p, runtime/p.name)
    config = json.loads((original/'settings.json').read_text(encoding='utf-8-sig'))
    config.setdefault('Nes', {}).update(Port2={'Type':'NesController'},
        EnablePpuOamRowCorruption=True, EnableOamDecay=True, EnablePpuSpriteEvalBug=True)
    (runtime/'settings.json').write_text(json.dumps(config))
    (runtime/'Saves'/rom.with_suffix('.sav').name).unlink(missing_ok=True)
    names = ['game_tick','do_weapons','do_timers','a_inp','a_w0','a_w1','a_mag0','a_res0',
             'a_cool','a_reload','a_wpose','a_charge','a_flags','a_hp','a_sh','a_needles',
             'fp_fire_pending','a_carry','a_xl','a_xh','a_yl','a_yh','a_ang','a_zoom','p_type','p_owner',
             'p_tgt','p_life','p_xl','p_xh','p_yl','p_yh','p_vx','p_vy','p_ang',
             'dmc_play','sfx_play','start_dmc','start_sfx','s_prio','audio_bank_map',
             'RES_DMC_BANK','RES_DMC_ADDR','RES_DMC_LEN','RES_DMC_RATE',
             'proj_update','splash_at','oam_end','oam_view','oam_i','oam_ptr','ov_cam','ray_hh','cam_x','cam_y','cam_ang','start_match','map_id','aw_on','gm_teams','a_turn','a_strafe']
    debug = (rom.parent/'haloce.dbg').read_text()
    syms = {}
    for name in names:
        m = re.search(r'sym\t[^\n]*name="'+name+r'",[^\n]*val=0x([0-9A-F]+)',debug)
        if not m:
            raise RuntimeError('Missing symbol '+name)
        syms[name] = int(m[1],16)
    steps = game.FRONT+game.JOIN_SOLO+[(10,'A',None),(game.W,'',None)]*3+[(10,'T',None)]
    frame,events=0,[]
    for delay,buttons,_ in steps:
        frame+=delay
        if buttons:
            events.append(f'{frame}-{frame+2}:{buttons}')
            frame+=3
    out=ROOT/'private/explosion-presentation'/rom.stem
    out.mkdir(parents=True,exist_ok=True)
    env=dict(os.environ,WEAPON_OUT=out.as_posix(),WEAPON_START=str(frame+300),
        WEAPON_ROM=rom.as_posix(),
        WEAPON_SYMS=';'.join(f'{k}={v}' for k,v in syms.items()),WEAPON_SCRIPT=';'.join(events))
    (out/'result.json').unlink(missing_ok=True)
    subprocess.run([str(runtime/'Mesen.exe'),'--testRunner',str(ROOT/'tools/test_explosion_presentation.lua'),
        str(rom),'--timeout=90'],env=env,check=True,timeout=120)
    result=json.loads((out/'result.json').read_text())
    result['rom_sha256']=hashlib.sha256(rom.read_bytes()).hexdigest()
    (out/'result.json').write_text(json.dumps(result,indent=2)+'\n')
    print(result)
    assert result['failures']==0
    assert result['frag_presentations'] > 0 and result['fuel_presentations'] > 0
    assert result['unseen_hold_checks'] > 20 and result['unseen_expired']



if __name__=='__main__':
    main()
