"""Compare real ROM APU output with the exact selected reference, across all loops."""
from pathlib import Path
import argparse,hashlib,json,os,re,shutil,site,subprocess,sys
sys.dont_write_bytecode=True
if site.getusersitepackages() not in sys.path:sys.path.append(site.getusersitepackages())
import numpy as np
ROOT=Path(__file__).resolve().parents[1]
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()

def main():
    ap=argparse.ArgumentParser(description=__doc__);ap.add_argument('--rom',type=Path,required=True);ap.add_argument('--frames',type=int,default=24000);args=ap.parse_args()
    if not 100<=args.frames<=24000:ap.error('frames must be 100..24000; only 24000 is full loop qualification')
    rom=args.rom.resolve();build=rom.parent;manifest=json.loads(rom.with_suffix('.build.json').read_text());pack=json.loads((build/'reference-menu.private.json').read_text());dbg=build/'haloce.dbg'
    assert not manifest['quick'] and manifest['reference_menu_audio'] and not manifest['source_menu_audio']
    assert pack['rom_sha256']==manifest['rom_sha256']==sha(rom) and pack['debug_sha256']==manifest['debug_sha256']==sha(dbg)
    syms={}
    for name in ('reference_menu_started','reference_menu_tick_done','audio_update_return'):
        syms[name]=int(re.search(r'name="'+name+r'"[^\n]*?val=0x([0-9A-F]+)',dbg.read_text())[1],16)
    runtime=ROOT/'tools-local/mesen-reference-check';runtime.mkdir(exist_ok=True);source=ROOT/'tools-local/mesen'
    for p in source.iterdir():
        if p.suffix.lower() in ('.exe','.dll','.txt') and not(runtime/p.name).exists():shutil.copy2(p,runtime/p.name)
    settings=json.loads((source/'settings.json').read_text(encoding='utf-8-sig'));settings.setdefault('Nes',{}).update(Port1={'Type':'NesController'},Port2={'Type':'NesController'})
    (runtime/'settings.json').write_text(json.dumps(settings));(runtime/'Saves'/rom.with_suffix('.sav').name).unlink(missing_ok=True)
    out=ROOT/'private/reference-menu-runtime'/sha(rom)[:16];out.mkdir(parents=True,exist_ok=True)
    lua=out/'check.lua';lua.write_text('''local host,frames,pending,starts=0,0,false,0
local registers={0x4000,0x4002,0x4003,0x4004,0x4006,0x4007,0x4008,0x400A,0x400B,0x400C,0x400E,0x400F}
local state,lookup={},{};for i,a in ipairs(registers)do state[i]=0;lookup[a]=i end
local f=assert(io.open(os.getenv('REFERENCE_CHECK_OUT')..'/apu-frames.bin','wb'))
emu.addMemoryCallback(function(a,v)if lookup[a]then state[lookup[a]]=v end end,emu.callbackType.write,0x4000,0x400F)
emu.addMemoryCallback(function()starts=starts+1 end,emu.callbackType.exec,tonumber(os.getenv('REFERENCE_STARTED')))
emu.addMemoryCallback(function()pending=true end,emu.callbackType.exec,tonumber(os.getenv('REFERENCE_TICK_DONE')))
emu.addMemoryCallback(function()
 if not pending then return end;pending=false;frames=frames+1;f:write(string.char(table.unpack(state)))
 if frames==tonumber(os.getenv('REFERENCE_FRAME_COUNT'))then
  f:close();local o=assert(io.open(os.getenv('REFERENCE_CHECK_OUT')..'/runtime.json','w'));o:write(string.format('{"frames":%d,"starts":%d}',frames,starts));o:close();emu.stop(0)
 end
end,emu.callbackType.exec,tonumber(os.getenv('REFERENCE_AUDIO_RETURN')))
emu.addEventCallback(function()emu.setInput({},0,0);emu.setInput({},0,1)end,emu.eventType.inputPolled)
emu.addEventCallback(function()host=host+1;if host>tonumber(os.getenv('REFERENCE_FRAME_COUNT'))+2000 then error('Reference playback stalled')end end,emu.eventType.endFrame)
''')
    env=dict(os.environ,REFERENCE_CHECK_OUT=out.as_posix(),REFERENCE_STARTED=str(syms['reference_menu_started']),REFERENCE_TICK_DONE=str(syms['reference_menu_tick_done']),
             REFERENCE_AUDIO_RETURN=str(syms['audio_update_return']),REFERENCE_FRAME_COUNT=str(args.frames))
    result=subprocess.run([str(runtime/'Mesen.exe'),'--testRunner',str(lua),str(rom),'--timeout=150'],env=env,capture_output=True,timeout=170)
    (out/'runtime.log').write_bytes(result.stdout+result.stderr);assert result.returncode==0,'Runtime failed; inspect private log'
    actual=np.frombuffer((out/'apu-frames.bin').read_bytes(),dtype=np.uint8).reshape(-1,12)
    ref=ROOT/'private/reference-menu'/pack['reference_rom_sha256']/'frames.bin'
    assert sha(ref)==pack['capture']['frames_sha256'],'Reference capture changed'
    expected=np.frombuffer(ref.read_bytes(),dtype=np.uint8).reshape(-1,12)[:args.frames]
    assert actual.shape==expected.shape
    wrong=np.argwhere(actual!=expected)
    report=dict(rom_sha256=sha(rom),debug_sha256=sha(dbg),reference_rom_sha256=pack['reference_rom_sha256'],
                frames=args.frames,register_comparisons=int(actual.size),mismatches=len(wrong),
                first_mismatches=wrong[:12].tolist(),full_loop_qualification=args.frames==24000,
                pass_actual_apu_register_states=not len(wrong),human_listening_and_hardware_pending=True)
    (out/'result.json').write_text(json.dumps(report,indent=2)+'\n');print(json.dumps(report,indent=2))
    assert not len(wrong),'Actual APU output differs from selected reference'
if __name__=='__main__':main()
