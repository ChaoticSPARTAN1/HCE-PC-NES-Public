"""Inspect corpse emission and scanline eligibility beside held weapons."""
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


def body_frame(rom, debug):
    """Read the shipped dead frame using its linker's file offset."""
    address, segment=re.search(r'sym\t[^\n]*name="actor_28_dead",[^\n]*val=0x([0-9A-F]+),seg=(\d+)',debug).groups()
    start, offset=re.search(r'^seg\tid='+segment+r',[^\n]*start=0x([0-9A-F]+),[^\n]*ooffs=(\d+)',debug,re.M).groups()
    data=rom.read_bytes();base=int(offset)+int(address,16)-int(start,16)
    return [tuple(data[base+1+4*i:base+5+4*i]) for i in range(data[base])]


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--rom',type=Path,default=ROOT/'build/haloce.nes')
    ap.add_argument('--split',action='store_true')
    args=ap.parse_args();rom=args.rom.resolve();require_full_build(rom)
    debug=(rom.parent/'haloce.dbg').read_text()
    names=['start_match','map_id','init_bots','view_one','collect','sort_ents',
           'oam_end','ov_cam','a_flags','a_hp','a_sh','a_xl','a_xh','a_yl','a_yh',
           'a_ang','a_angf','a_w0','a_wpose','a_flash','a_reload','a_cool','a_charge',
           'a_carry','a_walk','a_zoom','a_resp','a_hurt','a_team','rad_on','p_type',
           'it_id','it_tmr','it_x','it_y','body_gun','oam_ptr','oam_i','oam_page',
           'flip_count','cfg_humans','mode','ACTOR_PAGE','corpse_owner','corpse_age']
    syms={name:int(re.search(r'sym\t[^\n]*name="'+name+r'",[^\n]*val=0x([0-9A-F]+)',debug)[1],16)
          for name in names}
    data=rom.read_bytes();chr_start=16+data[4]*16384
    masks=[]
    body=body_frame(rom,debug)
    for tile in sorted({c[1] for c in body}):
        base=chr_start+syms['ACTOR_PAGE']*1024+((tile&254)-128)*16
        rows=[]
        for y in range(16):
            row=base+(y//8)*16+y%8
            rows.append(data[row]|data[row+8])
        masks.append(f'{tile}='+','.join(str(v) for v in rows))
    runtime=ROOT/'tools-local/mesen-body-visibility';runtime.mkdir(parents=True,exist_ok=True)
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
    out=ROOT/'build/previews/body-visibility'/rom.stem/('split' if args.split else 'solo')
    out.mkdir(parents=True,exist_ok=True)
    (out/'result.json').unlink(missing_ok=True)
    env=dict(os.environ,BODY_OUT=out.as_posix(),BODY_START=str(frame+300),BODY_SPLIT=str(int(args.split)),
        BODY_SCRIPT=';'.join(events),BODY_SYMS=';'.join(f'{k}={v}' for k,v in syms.items()),
        BODY_MASKS=';'.join(masks))
    subprocess.run([str(runtime/'Mesen.exe'),'--testRunner',str(ROOT/'tools/test_body_visibility.lua'),
        str(rom),'--timeout=120'],env=env,check=True,timeout=140)
    result=json.loads((out/'result.json').read_text())
    result['rom_sha256']=hashlib.sha256(data).hexdigest()
    (out/'result.json').write_text(json.dumps(result,indent=2)+'\n')
    print({k:v for k,v in result.items() if k!='cases'})
    weak=sorted(result['cases'],key=lambda c:c['eligible_pixels'])[:10]
    print('Lowest scanline-eligible corpse pixels:',weak)
    assert len(result['cases'])==280*(2 if args.split else 1)
    assert all(c['samples']>0 and c['body_cells']==len(body) and c['eligible_pixels']>0 for c in result['cases'])


if __name__=='__main__':main()
