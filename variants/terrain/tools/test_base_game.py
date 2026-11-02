"""Capture the isolated base LOD game through real menus with fixed source poses.

Cameras are test-controlled. Checks include live game integration, buffer/grid
ownership, source column depths, pixel/mask reference results, team flags and
a foreground-wall fixture. This does not establish hardware acceptance.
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
sys.dont_write_bytecode=True
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'tools'))
import run_game_test as game


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--split',action='store_true')
    args=parser.parse_args()
    build=ROOT/'build/base-lod-game'
    subprocess.run([sys.executable,'-I',str(ROOT/'tools/build.py'),'--base-lod'],check=True)
    rom=build/'haloce_base_lod.nes'
    debug=(build/'haloce.dbg').read_text()
    names=('start_match','map_id','init_humans','init_bots','render_view','cam_x','cam_y','cam_ang','cam_frac',
           'a_xl','a_xh','a_yl','a_yh','a_ang','a_angf','mode','ov_cam','v_view','v_stage_hi',
           'base_lod_view','base_lod_view_done','up_active','job_ready','pal_buffer',
           'render_occlusion','base_lod_hide_grid','base_lod_grid_restored','ray_hh',
           'base_lod_time_world','base_lod_time_project','base_lod_time_load','base_lod_time_blit',
           'base_lod_time_marker','base_team_markers','base_team_markers_done','oam_i','oam_ptr','map_styles',
           'base_lod_blit','cam_zoom','irq_blank','irq_s_combo','irq_s_r3','irq_s_hud','irq_s_spr',
           'irq_d_combo1','irq_d_font','irq_d_spr1','irq_d_combo2','irq_d_hud','irq_d_spr2',
           'nmi','vblank_done','nmi_ready','vram_queue_len')
    symbols={}
    for name in names:
        match=re.search(r'sym\tid=\d+,name="'+name+r'",[^\n]*?val=0x([0-9A-F]+)',debug)
        if not match:
            raise ValueError('missing live-game symbol '+name)
        symbols[name]=int(match[1],16)
    runtime=ROOT/'tools-local/mesen-base-game'
    runtime.mkdir(parents=True,exist_ok=True)
    original=ROOT/'tools-local/mesen'
    for path in original.iterdir():
        if path.suffix.lower() in ('.exe','.dll','.txt') and not (runtime/path.name).exists():
            shutil.copy2(path,runtime/path.name)
    settings=json.loads((original/'settings.json').read_text(encoding='utf-8-sig'))
    settings.setdefault('Nes',{}).update(Port1={'Type':'NesController'},Port2={'Type':'NesController'},
        EnablePpuOamRowCorruption=True,EnableOamDecay=True,EnablePpuSpriteEvalBug=True)
    (runtime/'settings.json').write_text(json.dumps(settings))
    (runtime/'Saves'/rom.with_suffix('.sav').name).unlink(missing_ok=True)
    steps=game.FRONT+(game.JOIN_SPLIT if args.split else game.JOIN_SOLO)+[
        (10,'A',None),(game.W,'',None),(10,'A',None),(game.W,'',None),
        (10,'A',None),(game.W,'',None),(10,'T',None)]
    frame,events=0,[]
    for delay,buttons,_ in steps:
        frame+=delay
        if buttons:
            events.append(f'{frame}-{frame+2}:{buttons}');frame+=3
    out=ROOT/'build/previews/base-game'/('split' if args.split else 'solo')
    out.mkdir(parents=True,exist_ok=True)
    (out/'result.json').unlink(missing_ok=True)
    (out/'failures.log').unlink(missing_ok=True)
    (out/'anchors.log').unlink(missing_ok=True)
    (out/'startup-timing.log').unlink(missing_ok=True)
    env=dict(os.environ,BASE_GAME_OUT=out.as_posix(),BASE_GAME_SPLIT=str(int(args.split)),
        BASE_GAME_SYMS=';'.join(f'{k}={v}' for k,v in symbols.items()),BASE_GAME_SCRIPT=';'.join(events))
    subprocess.run([str(runtime/'Mesen.exe'),'--testRunner',str(ROOT/'tools/test_base_game.lua'),
        str(rom),'--timeout=90'],env=env,check=True,timeout=110)
    result=json.loads((out/'result.json').read_text())
    result['rom_sha256']=hashlib.sha256(rom.read_bytes()).hexdigest()
    (out/'result.json').write_text(json.dumps(result,indent=2)+'\n')
    print(json.dumps(result))
    profile=json.loads((out/'profile.json').read_text())
    if (result['failures'] or result['captures']!=5 or result['native_views']<8 or
            not all(profile['marker_cells'][team]>0 for team in ('red','blue'))):
        raise ValueError('base game integration smoke failed')


if __name__=='__main__':
    main()
