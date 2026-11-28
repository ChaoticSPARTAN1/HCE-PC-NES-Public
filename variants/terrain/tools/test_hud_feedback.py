"""Check actual displayed HUD numbers/icons and optical readiness messages.

Controlled display-state fixtures, not proof of every event that sets each state.
The full-menu ROM runs normal HUD queues, NMI/IRQ and dual nametables.
"""
import argparse,hashlib,json,os,re,shutil,subprocess,sys
from pathlib import Path
sys.dont_write_bytecode=True
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'tools'))
import run_game_test as game
from test_zapper import require_full_build


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--rom',type=Path,default=ROOT/'build/haloce.nes')
    parser.add_argument('--split',action='store_true')
    args=parser.parse_args();rom=args.rom.resolve();require_full_build(rom)
    debug=(rom.parent/'haloce.dbg').read_text()
    names=['start_match','map_id','init_bots','hud_update','nmi_ready','mode','cfg_humans',
        'a_flags','a_w0','a_mag0','a_res0','a_hp','a_sh','a_frag','a_plas','a_cool','a_reload',
        'a_charge','a_carry','a_tmr','rad_on','zap_active','zap_ready',
        'TILE_DIGIT_BIG_0','TILE_WICON_BASE','TILE_WICON_SM_BASE','TILE_FRAG','TILE_PLASMA_GREN']
    symbols={}
    for name in names:
        match=re.search(r'sym\t[^\n]*name="'+name+r'",[^\n]*val=0x([0-9A-F]+)',debug)
        if not match:raise RuntimeError('Missing symbol '+name)
        symbols[name]=int(match[1],16)
    runtime=ROOT/'tools-local/mesen-hud-feedback';runtime.mkdir(exist_ok=True)
    source=ROOT/'tools-local/mesen'
    for path in source.iterdir():
        if path.suffix.lower() in ('.exe','.dll','.txt') and not (runtime/path.name).exists():shutil.copy2(path,runtime/path.name)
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
    out=ROOT/'build/previews/hud-feedback'/rom.stem/('split' if args.split else 'solo');out.mkdir(parents=True,exist_ok=True)
    for name in ('result.json','failures.log'):(out/name).unlink(missing_ok=True)
    env=dict(os.environ,HUD_OUT=out.as_posix(),HUD_START=str(frame+300),HUD_SPLIT=str(int(args.split)),
        HUD_SCRIPT=';'.join(events),HUD_SYMS=';'.join(f'{k}={v}' for k,v in symbols.items()))
    subprocess.run([str(runtime/'Mesen.exe'),'--testRunner',str(ROOT/'tools/test_hud_feedback.lua'),str(rom),'--timeout=90'],
        env=env,check=True,timeout=110)
    result=json.loads((out/'result.json').read_text())
    result.update(rom_sha256=hashlib.sha256(rom.read_bytes()).hexdigest(),validation_passed=False)
    (out/'result.json').write_text(json.dumps(result,indent=2)+'\n')
    assert result['humans']==result['mode']==(2 if args.split else 1)
    assert result['failures']==0 and result['cases']==(18 if args.split else 24)
    assert result['tile_checks']>100 and result['readiness_labels']==(0 if args.split else 6)
    result['validation_passed']=True
    (out/'result.json').write_text(json.dumps(result,indent=2)+'\n');print(result)


if __name__=='__main__':main()
