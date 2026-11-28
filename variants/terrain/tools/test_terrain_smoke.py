"""Check standalone hardware probe boot, all PPU data and held/edge controls."""
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess

ROOT=Path(__file__).resolve().parents[1]
BUILD=ROOT/'build/terrain-smoke'


def main():
    receipt=json.loads((BUILD/'probe-build.json').read_text())
    rom=BUILD/receipt['rom']
    if hashlib.sha256(rom.read_bytes()).hexdigest()!=receipt['rom_sha256']:
        raise ValueError('probe ROM does not match build receipt')
    debug=(BUILD/'terrain-smoke.dbg').read_text()
    symbols={}
    for name in ('view','load_done'):
        match=re.search(r'sym\tid=\d+,name="'+name+r'",[^\n]*?val=0x([0-9A-F]+)',debug)
        if not match:
            raise ValueError('missing probe symbol '+name)
        symbols[name]=int(match[1],16)
    runtime=ROOT/'tools-local/mesen-terrain-probe'
    runtime.mkdir(parents=True,exist_ok=True)
    original=ROOT/'tools-local/mesen'
    for path in original.iterdir():
        if path.suffix.lower() in ('.exe','.dll','.txt') and not (runtime/path.name).exists():
            shutil.copy2(path,runtime/path.name)
    settings=json.loads((original/'settings.json').read_text(encoding='utf-8-sig'))
    settings.setdefault('Nes',{}).update(Port1={'Type':'NesController'},Port2={'Type':'NesController'})
    (runtime/'settings.json').write_text(json.dumps(settings))
    env=dict(os.environ,PROBE_OUT=BUILD.as_posix(),
             PROBE_SYMS=';'.join(f'{k}={v}' for k,v in symbols.items()))
    result_path=BUILD/'probe-test.json'
    result_path.unlink(missing_ok=True)
    subprocess.run([str(runtime/'Mesen.exe'),'--testRunner',str(ROOT/'tools/test_terrain_smoke.lua'),
                    str(rom),'--timeout=20'],env=env,check=True,timeout=30)
    result=json.loads(result_path.read_text())
    result['rom_sha256']=receipt['rom_sha256']
    result_path.write_text(json.dumps(result,indent=2)+'\n')
    if result['failures'] or result['view_loads']!=5:
        raise ValueError('probe boot/PPU/controller validation failed')
    print(json.dumps(result))


if __name__=='__main__':
    main()
