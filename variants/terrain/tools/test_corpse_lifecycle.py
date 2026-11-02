"""Exercise death drops, respawn, gun consumption and independent corpse expiry."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys

sys.dont_write_bytecode=True
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'tools'))
import run_game_test as game
from test_zapper import require_full_build
from test_body_visibility import body_frame


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--rom',type=Path,default=ROOT/'build/haloce.nes')
    ap.add_argument('--split',action='store_true')
    args=ap.parse_args();rom=args.rom.resolve();require_full_build(rom)
    debug=(rom.parent/'haloce.dbg').read_text()
    body=body_frame(rom,debug)
    names=['start_match','map_id','init_bots','game_tick','do_weapons','respawn','consume',
        'view_one','sort_ents','oam_end','oam_ptr','ov_cam','oam_page','flip_count','cur',
        'a_flags','a_hp','a_sh','a_xl','a_xh','a_yl','a_yh','a_ang','a_angf','a_w0','a_w1',
        'a_mag0','a_res0','a_resp','a_inp','a_turn','a_strafe','a_zoom','a_cool','a_reload',
        'a_wpose','a_flash','a_carry','a_walk','a_team','rad_on','aw_on','gm_sec','gm_teams',
        'body_gun','corpse_owner','corpse_age','it_id','it_tmr','it_x','it_y','p_type','tmp5',
        'ent_n','ent_k','ent_i','cfg_humans','mode']
    syms={name:int(re.search(r'sym\t[^\n]*name="'+name+r'",[^\n]*val=0x([0-9A-F]+)',debug)[1],16)
          for name in names}
    runtime=ROOT/'tools-local/mesen-corpse-lifecycle';runtime.mkdir(parents=True,exist_ok=True)
    original=ROOT/'tools-local/mesen'
    for p in original.iterdir():
        if p.suffix.lower() in ('.exe','.dll','.txt') and not (runtime/p.name).exists():
            shutil.copy2(p,runtime/p.name)
    config=json.loads((original/'settings.json').read_text(encoding='utf-8-sig'))
    config.setdefault('Nes',{}).update(Port1={'Type':'NesController'},Port2={'Type':'NesController'},
        EnablePpuOamRowCorruption=True,EnableOamDecay=True,EnablePpuSpriteEvalBug=True)
    (runtime/'settings.json').write_text(json.dumps(config))
    (runtime/'Saves'/rom.with_suffix('.sav').name).unlink(missing_ok=True)
    steps=game.FRONT+(game.JOIN_SPLIT if args.split else game.JOIN_SOLO)
    steps += [(10,'A',None),(game.W,'',None)]*3+[(10,'T',None)]
    frame,events=0,[]
    for delay,buttons,_ in steps:
        frame+=delay
        if buttons:events.append(f'{frame}-{frame+2}:{buttons}');frame+=3
    out=ROOT/'build/previews/corpse-lifecycle'/rom.stem/('split' if args.split else 'solo')
    out.mkdir(parents=True,exist_ok=True)
    for name in ('result.json','failures.log','phases.log'):(out/name).unlink(missing_ok=True)
    env=dict(os.environ,BODY_OUT=out.as_posix(),BODY_START=str(frame+300),BODY_SPLIT=str(int(args.split)),
        BODY_SCRIPT=';'.join(events),BODY_SYMS=';'.join(f'{k}={v}' for k,v in syms.items()),
        BODY_TILES=','.join(str(c[1]) for c in body),BODY_CELLS=str(len(body)))
    subprocess.run([str(runtime/'Mesen.exe'),'--testRunner',str(ROOT/'tools/test_corpse_lifecycle.lua'),
        str(rom),'--timeout=90'],env=env,check=True,timeout=110)
    result=json.loads((out/'result.json').read_text())
    result['rom_sha256']=hashlib.sha256(rom.read_bytes()).hexdigest()
    (out/'result.json').write_text(json.dumps(result,indent=2)+'\n')
    print(result)
    assert result['failures']==0 and result['cases']==10 and result['respawns']==result['pickups']==10
    assert result['display_checks']>=160 and result['collected_after_respawn']>=80
    assert result['collected_after_pickup']>=80 and result['expiry_checks']>=80


if __name__=='__main__':main()
