"""Check camera rays and complete displayed frames, including uploader backpressure."""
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
    ap.add_argument('--rom',type=Path,default=ROOT/'build/haloce.nes')
    ap.add_argument('--split',action='store_true')
    ap.add_argument('--map',type=int,default=10,choices=range(19))
    ap.add_argument('--backpressure',action='store_true')
    args=ap.parse_args();rom=args.rom.resolve();require_full_build(rom)
    dbg=(rom.parent/'haloce.dbg').read_text()
    names=['start_match','map_id','view_one','cast_one','dda_pp','dda_pn','dda_np','dda_nn',
           'cam_ang','cam_frac','cam10','cam_zoom','ang','ang_hi','ray_i','ray_off0','ray_off1','ray_off2',
           'ov_cam','a_flags','a_hp','a_sh','a_w0','a_mag0','a_charge','a_cool','a_reload','a_carry',
           'a_ang','a_angf','a_zoom','cfg_controls','cfg_sens','cfg_p2_sens','aw_on','mode','rad_on',
           'job_ready','job_buf','job_oam','job_chr','job_sp','job_chr_latch','job_sp_latch',
           'up_active','up_buf','up_oam','flip_count','front_nt','disp_chr','disp_sp','oam_page','irq_budget',
           'irq_s_r3','irq_d_font','irq_d_hud','nmi','irq_blank','irq_blank_end']
    syms={n:int(re.search(r'sym\t[^\n]*name="'+n+r'",[^\n]*val=0x([0-9A-F]+)',dbg)[1],16) for n in names}
    runtime=ROOT/'tools-local/mesen-frame-pipeline';runtime.mkdir(exist_ok=True);source=ROOT/'tools-local/mesen'
    for p in source.iterdir():
        if p.suffix.lower() in ('.exe','.dll','.txt') and not(runtime/p.name).exists():shutil.copy2(p,runtime/p.name)
    config=json.loads((source/'settings.json').read_text(encoding='utf-8-sig'))
    config.setdefault('Nes',{}).update(Port1={'Type':'NesController'},Port2={'Type':'NesController'},
        EnablePpuOamRowCorruption=True,EnableOamDecay=True,EnablePpuSpriteEvalBug=True)
    (runtime/'settings.json').write_text(json.dumps(config))
    (runtime/'Saves'/rom.with_suffix('.sav').name).unlink(missing_ok=True)
    steps=game.FRONT+(game.JOIN_SPLIT if args.split else game.JOIN_SOLO)+[(10,'A',None),(game.W,'',None)]*3+[(10,'T',None)]
    frame=0;events=[]
    for delay,buttons,_ in steps:
        frame+=delay
        if buttons:events.append(f'{frame}-{frame+2}:{buttons}');frame+=3
    tag=('split' if args.split else 'solo')+('-backpressure' if args.backpressure else '')
    out=ROOT/'build/previews/frame-pipeline'/rom.stem/str(args.map)/tag;out.mkdir(parents=True,exist_ok=True)
    env=dict(os.environ,PIPE_OUT=out.as_posix(),PIPE_ROM=rom.as_posix(),PIPE_START=str(frame+300),PIPE_MAP=str(args.map),
             PIPE_BACKPRESSURE=str(int(args.backpressure)),PIPE_SPLIT=str(int(args.split)),
             PIPE_SCRIPT=';'.join(events),PIPE_SYMS=';'.join(f'{k}={v}' for k,v in syms.items()))
    for name in ('result.json','failures.log'):(out/name).unlink(missing_ok=True)
    subprocess.run([str(runtime/'Mesen.exe'),'--testRunner',str(ROOT/'tools/test_frame_pipeline.lua'),str(rom),'--timeout=90'],env=env,check=True,timeout=110)
    result=json.loads((out/'result.json').read_text());result['rom_sha256']=hashlib.sha256(rom.read_bytes()).hexdigest()
    (out/'result.json').write_text(json.dumps(result,indent=2)+'\n');print(result)
    assert result['failures']==0
    assert result['flips']>=50 and result['rays']>2000 and result['headings']>=200
    assert result['chr_bytes']>100000
    assert result['interrupt_handoffs']>0
    if args.backpressure:assert result['deferred_reads']>100


if __name__=='__main__':main()
