"""Check real reload transfers/locks and reload/charge audio playback."""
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
    args=parser.parse_args();rom=args.rom.resolve();require_full_build(rom)
    debug=(rom.parent/'haloce.dbg').read_text()
    names=['start_match','map_id','init_bots','game_tick','do_weapons','do_timers','a_flags','a_hp','a_sh',
        'a_inp','a_w0','a_w1','a_mag0','a_res0','a_cool','a_reload','a_wpose','a_charge','a_carry','a_zoom',
        'a_turn','a_strafe','wp_mag','wp_energy','wp_reload','wp_reload_sound','aw_on','gm_over',
        'start_dmc','start_sfx','s_prio','audio_bank_map','RES_DMC_BANK','RES_DMC_ADDR','RES_DMC_LEN','RES_DMC_RATE',
        'DMC_CHARGE_START','DMC_CHARGE_FIRE','SFX_CHARGE_HOLD']
    symbols={}
    for name in names:
        match=re.search(r'sym\t[^\n]*name="'+name+r'",[^\n]*val=0x([0-9A-F]+)',debug)
        if not match:raise RuntimeError('Missing symbol '+name)
        symbols[name]=int(match[1],16)
    runtime=ROOT/'tools-local/mesen-weapon-cues';runtime.mkdir(exist_ok=True);source=ROOT/'tools-local/mesen'
    for path in source.iterdir():
        if path.suffix.lower() in ('.exe','.dll','.txt') and not (runtime/path.name).exists():shutil.copy2(path,runtime/path.name)
    settings=json.loads((source/'settings.json').read_text(encoding='utf-8-sig'))
    settings.setdefault('Nes',{}).update(Port1={'Type':'NesController'},Port2={'Type':'NesController'})
    (runtime/'settings.json').write_text(json.dumps(settings));(runtime/'Saves'/rom.with_suffix('.sav').name).unlink(missing_ok=True)
    steps=game.FRONT+game.JOIN_SOLO+[(10,'A',None),(game.W,'',None)]*3+[(10,'T',None)]
    frame=0;events=[]
    for delay,buttons,_ in steps:
        frame+=delay
        if buttons:events.append(f'{frame}-{frame+2}:{buttons}');frame+=3
    out=ROOT/'build/previews/weapon-cues'/rom.stem;out.mkdir(parents=True,exist_ok=True)
    for name in ('result.json','failures.log'):(out/name).unlink(missing_ok=True)
    env=dict(os.environ,CUE_OUT=out.as_posix(),CUE_ROM=rom.as_posix(),CUE_START=str(frame+300),
        CUE_SCRIPT=';'.join(events),CUE_SYMS=';'.join(f'{k}={v}' for k,v in symbols.items()))
    subprocess.run([str(runtime/'Mesen.exe'),'--testRunner',str(ROOT/'tools/test_weapon_cues.lua'),str(rom),'--timeout=90'],
        env=env,check=True,timeout=110)
    result=json.loads((out/'result.json').read_text())
    result.update(rom_sha256=hashlib.sha256(rom.read_bytes()).hexdigest(),validation_passed=False)
    (out/'result.json').write_text(json.dumps(result,indent=2)+'\n')
    assert result['failures']==0 and result['weapons']==10
    assert result['reloads']==7 and result['energy_reloads_rejected']==3
    assert result['reload_sample_starts']==7 and result['sample_byte_checks']>1000
    assert result['charge_start']==result['charge_release']==result['charge_hold_channel']==1
    result['validation_passed']=True;(out/'result.json').write_text(json.dumps(result,indent=2)+'\n');print(result)


if __name__=='__main__':main()
