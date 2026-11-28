"""Capture the explicitly selected earlier NES menu soundtrack, without guessing notes.

The user chose this exact earlier project ROM as a menu-only exception to the
original-cache policy. Media, register streams and receipts stay private.
"""
from pathlib import Path
import hashlib,json,os,shutil,subprocess,sys,site
sys.dont_write_bytecode=True
if site.getusersitepackages() not in sys.path:sys.path.append(site.getusersitepackages())
import numpy as np

REFERENCE_SHA256='7471fae85ccf2cc5061e4a0f57effda62c1b7be18edda45eba598dc9ace57184'
VERSION=1
FRAMES=24000

def sha(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest()

def capture(root,rom):
    rom=Path(rom).resolve()
    if sha(rom)!=REFERENCE_SHA256:raise ValueError('Menu reference differs from the explicitly selected earlier ROM')
    out=root/'private/reference-menu'/REFERENCE_SHA256;out.mkdir(parents=True,exist_ok=True)
    data=out/'frames.bin';receipt=out/'capture.json'
    exe=root/'tools-local/mesen/Mesen.exe'
    if data.exists() and receipt.exists():
        meta=json.loads(receipt.read_text())
        if (meta.get('version'),meta.get('reference_rom_sha256'),meta.get('frames_sha256'),meta.get('emulator_sha256'),meta.get('frames'),meta.get('dmc_starts'))==(
                VERSION,REFERENCE_SHA256,sha(data),sha(exe),FRAMES,0):
            return data,meta
    runtime=root/'tools-local/mesen-reference-menu';runtime.mkdir(exist_ok=True)
    for p in exe.parent.iterdir():
        if p.suffix.lower() in ('.exe','.dll','.txt') and not(runtime/p.name).exists():shutil.copy2(p,runtime/p.name)
    config=json.loads((exe.parent/'settings.json').read_text(encoding='utf-8-sig'))
    config.setdefault('Nes',{}).update(Port1={'Type':'NesController'},Port2={'Type':'NesController'})
    (runtime/'settings.json').write_text(json.dumps(config));(runtime/'Saves'/rom.with_suffix('.sav').name).unlink(missing_ok=True)
    lua=out/'capture.lua';lua.write_text('''local frame,dmc=0,0
local registers={0x4000,0x4002,0x4003,0x4004,0x4006,0x4007,0x4008,0x400A,0x400B,0x400C,0x400E,0x400F}
local lookup,state={},{};for i,a in ipairs(registers)do lookup[a]=i;state[i]=0 end
local f=assert(io.open(os.getenv('REFERENCE_CAPTURE')..'/frames.bin','wb'))
emu.addMemoryCallback(function(a,v)if lookup[a]then state[lookup[a]]=v end end,emu.callbackType.write,0x4000,0x400F)
emu.addMemoryCallback(function(_,v)if v&0x10~=0 then dmc=dmc+1 end end,emu.callbackType.write,0x4015)
emu.addEventCallback(function()emu.setInput({},0,0);emu.setInput({},0,1)end,emu.eventType.inputPolled)
emu.addEventCallback(function()
 frame=frame+1;f:write(string.char(table.unpack(state)))
 if frame==24000 then f:close();local o=assert(io.open(os.getenv('REFERENCE_CAPTURE')..'/capture-result.json','w'));o:write(string.format('{"frames":%d,"dmc_starts":%d}',frame,dmc));o:close();emu.stop(0)end
end,emu.eventType.endFrame)
''')
    proc=subprocess.run([str(runtime/'Mesen.exe'),'--testRunner',str(lua),str(rom),'--timeout=120'],
        env=dict(os.environ,REFERENCE_CAPTURE=out.as_posix()),capture_output=True,timeout=140)
    (out/'runtime.log').write_bytes(proc.stdout+proc.stderr)
    if proc.returncode:raise ValueError('Reference capture failed; retained private logs')
    meta=json.loads((out/'capture-result.json').read_text())
    if meta['dmc_starts'] or meta['frames']!=FRAMES:raise ValueError('Unsupported reference capture; no partial replacement')
    meta.update(version=VERSION,reference_rom_sha256=REFERENCE_SHA256,frames_sha256=sha(data),emulator_sha256=sha(exe))
    receipt.write_text(json.dumps(meta,indent=2)+'\n')
    return data,meta

def loops(frames):
    if frames.shape!=(FRAMES,12):raise ValueError('Reference frame data length differs')
    result=[]
    for channel in range(4):
        values=frames[:,channel*3:channel*3+3]
        _,ids=np.unique(values,axis=0,return_inverse=True)
        for period in range(1,8001):
            if not np.array_equal(ids[-period:],ids[-2*period:-period]):continue
            differences=np.flatnonzero(ids[:-period]!=ids[period:])
            start=int(differences[-1]+1) if len(differences) else 0
            if start<=len(ids)//4 and start+3*period<=len(ids):break
        else:raise ValueError('No complete independently repeated reference channel loop')
        result.append(dict(channel=channel,loop_start_frame=start,loop_frames=period,
                           verified_complete_repeats=(len(ids)-start)//period))
    return result

def encode(values,start,period):
    """Mask+changed bytes; zero/count repeats; FF jumps to exact channel loop."""
    output=bytearray();loop_offset=None
    for a,b in ((0,start),(start,start+period)):
        if a==start:loop_offset=len(output)
        previous=None;repeats=0
        def flush():
            nonlocal repeats
            while repeats:
                n=min(255,repeats);output.extend((0,n));repeats-=n
        for row in values[a:b]:
            mask=7 if previous is None else sum((int(row[i])!=int(previous[i]))<<i for i in range(3))
            if mask==0:repeats+=1
            else:
                flush();output.append(mask);output.extend(int(row[i]) for i in range(3) if mask&(1<<i))
            previous=row
        flush()
    output.append(255)
    return bytes(output),loop_offset

def verify(payload,loop_offset,expected):
    pointer=repeat=0;state=[0,0,0]
    for row in expected:
        if repeat:repeat-=1
        else:
            mask=payload[pointer];pointer+=1
            if mask==255:
                pointer=loop_offset;mask=payload[pointer];pointer+=1
            if mask==0:
                if not payload[pointer]:raise ValueError('Zero reference repeat count')
                repeat=payload[pointer]-1;pointer+=1
            elif 1<=mask<=7:
                for i in range(3):
                    if mask&(1<<i):state[i]=payload[pointer];pointer+=1
            else:raise ValueError('Invalid encoded reference frame')
        if state!=list(map(int,row)):raise ValueError('Reference channel round trip differs')

def prepare(root,rom):
    data,meta=capture(root,rom);frames=np.frombuffer(data.read_bytes(),dtype=np.uint8).reshape(-1,12)
    channels=loops(frames);streams=[]
    for c in channels:
        i=c['channel'];values=frames[:,i*3:i*3+3]
        payload,offset=encode(values,c['loop_start_frame'],c['loop_frames']);verify(payload,offset,values)
        c.update(bytes=len(payload),loop_byte=offset,payload_sha256=hashlib.sha256(payload).hexdigest())
        streams.append(payload)
    report=dict(reference_rom_sha256=REFERENCE_SHA256,capture=meta,channels=channels,
        register_state_comparisons=FRAMES*12,bytes=sum(map(len,streams)),
        scope='Exact user-selected earlier NES arrangement; independent original channel loops; no note transcription; host sub-frame phase may differ')
    (data.parent/'receipt.json').write_text(json.dumps(report,indent=2)+'\n')
    return streams,report
