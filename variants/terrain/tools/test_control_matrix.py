"""Exercise actual controller polling and player movement across saved layouts."""
import sys
sys.dont_write_bytecode=True
from pathlib import Path
import argparse,hashlib,json,os,re,shutil,subprocess
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'tools'))
import run_game_test as game
from test_zapper import require_full_build


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--rom',type=Path,default=ROOT/'build/terrain-game/haloce_terrain.nes')
    ap.add_argument('--split',action='store_true')
    ap.add_argument('--map',type=int,default=10,choices=range(19))
    ap.add_argument('--scheme',choices=['all','nes','southpaw','snes','mixed'],default='all')
    ap.add_argument('--sens',type=int,choices=range(1,11))
    ap.add_argument('--zoom',type=int,choices=range(3))
    ap.add_argument('--pattern-frames',type=int,default=32)
    args=ap.parse_args();rom=args.rom.resolve();require_full_build(rom)
    assert args.pattern_frames>=16
    dbg=(rom.parent/'haloce.dbg').read_text()
    names=['start_match','map_id','game_tick','human_input','do_move','do_weapons','view_one','cam_ang',
           'ov_cam','a_ang','a_angf','a_flags','a_hp','a_sh','a_inp','a_turn','a_strafe',
           'a_w0','a_w1','a_mag0','a_res0','a_charge','a_cool','a_reload','a_zoom','a_carry',
           'cfg_controls','cfg_sens','gm_limit','gm_time','gm_over','a_score','tick_pad','tick_edge','tick_ext','tick_xedge',
           'pad_held','pad_ext','snes_pad','aw_on','a_tmr','look_yaw_lo','look_yaw_hi',
           'look_sample','look_sample_done','read_pads','read_pads_rejected']
    syms={n:int(re.search(r'sym\t[^\n]*name="'+n+r'",[^\n]*val=0x([0-9A-F]+)',dbg)[1],16) for n in names}
    runtime=ROOT/'tools-local/mesen-control-matrix';runtime.mkdir(exist_ok=True);source=ROOT/'tools-local/mesen'
    for p in source.iterdir():
        if p.suffix.lower() in ('.exe','.dll','.txt') and not(runtime/p.name).exists():shutil.copy2(p,runtime/p.name)
    settings=json.loads((source/'settings.json').read_text(encoding='utf-8-sig'))
    settings.setdefault('Nes',{}).update(Port1={'Type':'NesController'},Port2={'Type':'NesController'},
        EnablePpuOamRowCorruption=True,EnableOamDecay=True,EnablePpuSpriteEvalBug=True)
    (runtime/'settings.json').write_text(json.dumps(settings))
    (runtime/'Saves'/rom.with_suffix('.sav').name).unlink(missing_ok=True)
    steps=game.FRONT+(game.JOIN_SPLIT if args.split else game.JOIN_SOLO)+[(10,'A',None),(game.W,'',None)]*3+[(10,'T',None)]
    frame=0;events=[]
    for delay,buttons,_ in steps:
        frame+=delay
        if buttons:events.append(f'{frame}-{frame+2}:{buttons}');frame+=3
    tag=('split' if args.split else 'solo')+'-'+args.scheme
    if args.sens:tag+='-sens'+str(args.sens)
    if args.zoom is not None:tag+='-zoom'+str(args.zoom)
    out=ROOT/'build/previews/control-matrix'/rom.stem/str(args.map)/tag;out.mkdir(parents=True,exist_ok=True)
    env=dict(os.environ,CTRL_OUT=out.as_posix(),CTRL_START=str(frame+300),CTRL_MAP=str(args.map),
             CTRL_SPLIT=str(int(args.split)),CTRL_SCHEME=args.scheme,CTRL_SENS=str(args.sens or 0),
             CTRL_ZOOM=str(args.zoom if args.zoom is not None else -1),CTRL_PATTERN_FRAMES=str(args.pattern_frames),
             CTRL_SCRIPT=';'.join(events),CTRL_SYMS=';'.join(f'{k}={v}' for k,v in syms.items()))
    for name in ('result.json','failures.log'):(out/name).unlink(missing_ok=True)
    subprocess.run([str(runtime/'Mesen.exe'),'--testRunner',str(ROOT/'tools/test_control_matrix.lua'),str(rom),'--timeout=360'],env=env,check=True,timeout=380)
    data=json.loads((out/'result.json').read_text());data['rom_sha256']=hashlib.sha256(rom.read_bytes()).hexdigest()
    (out/'result.json').write_text(json.dumps(data,indent=2)+'\n');print({k:v for k,v in data.items() if k!='cases'})
    assert data['failures']==0
    assert data['poll_checks']>1000 and data['move_checks']>100 and data['camera_checks']>20
    assert all(min(c['patterns'])>0 for c in data['cases']), 'a held input pattern was never simulated'


if __name__=='__main__':main()
