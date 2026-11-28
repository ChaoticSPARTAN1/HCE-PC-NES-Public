"""Assemble and execute PRIVATE synthetic MMC3 transport fixtures in local Mesen.
No game ROM, source assets, sibling imports, downloads, or shipping gen directory.
"""
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'private/menu-transport'


def tool(relative, fallback):
    local = ROOT / relative
    found = next((p for p in (local, local.with_suffix('.exe')) if p.is_file()), None) or shutil.which(fallback)
    if not found:
        raise RuntimeError(f'Missing owned local tool: {relative}')
    return str(found)


def run(cmd, **kwargs):
    result = subprocess.run(list(map(str, cmd)), capture_output=True, text=True, **kwargs)
    if result.returncode:
        raise RuntimeError(f'{Path(str(cmd[0])).name} exited {result.returncode}:\n'
                           + result.stdout[-4000:] + result.stderr[-4000:])
    return result


def fixtures():
    OUT.mkdir(parents=True, exist_ok=True)
    # All arrays/binaries remain private. Descriptor offsets/bytes are synthetic.
    banks = [bytearray([0xCC] * 8192) for _ in range(6)]
    lengths = [65, 81, 97, 113]
    for bank, size in enumerate(lengths):
        for offset in range(size):
            banks[bank][offset] = 0x55 if bank == 0 else (0xAA if offset % 2 else 0x55)
    for offset in range(4081):
        banks[0][0x1000 + offset] = 0x55
    names = sorted(set(re.findall(r'\bRES_[A-Z0-9_]+\b',
                                 (ROOT / 'src/audio/driver.s').read_text())))
    # Ignore comment-only words; real constants are independently assembled below.
    names = [n for n in names if n != 'RES_INST_']
    values = {'RES_DMC_PRIO': 1, 'RES_DMC_BANK': 0, 'RES_DMC_RATE': 8,
              'RES_DMC_ADDR': 16, 'RES_DMC_LEN': 4,
              'RES_SFX_CHAN': 0, 'RES_SFX_PRIO': 1,
              'RES_SFX_LO': 0, 'RES_SFX_HI': 0xC1, 'RES_SONG_BANK': 255}
    layout = []
    for offset, name in enumerate(names):
        layout.append(f'{name} = ${0xC000 + offset:04X}')
        banks[4][offset] = values.get(name, 0)
    banks[4][0x100] = 0  # terminated private SFX stream
    banks[4][0x400:0x441] = bytes([0x55] * 65)
    for bank in (4, 5):
        banks[bank][0x7FF] = bank  # main-loop R7 identity sentinel
    (OUT / 'layout.inc').write_text('\n'.join(layout) + '\n')
    for bank, data in enumerate(banks):
        (OUT / f'bank{bank}.bin').write_bytes(data)
    mem = ['HEADER: start=$0,size=$10,type=ro,file=%O,fill=yes;']
    for bank in range(8):
        start = 0x8000 if bank == 6 else 0xE000 if bank == 7 else 0xC000
        size = 0x1FFA if bank == 7 else 8192
        mem.append(f'P{bank}: start=${start:X},size=${size:X},type=ro,file=%O,fill=yes,bank={bank};')
    mem += ['VEC: start=$FFFA,size=6,type=ro,file=%O,fill=yes;',
            'CHR: start=0,size=$2000,type=ro,file=%O,fill=yes;']
    seg = ['HEADER: load=HEADER,type=ro;', 'AUDIOCODE: load=P7,type=ro;',
           'VECTORS: load=VEC,type=ro;']
    seg += [f'DATA{b}: load=P{b},type=ro;' for b in range(6)]
    (OUT / 'test.cfg').write_text('MEMORY {\n' + '\n'.join(mem) + '\n}\nSEGMENTS {\n' + '\n'.join(seg) + '\n}\n')
    asm = ['.include "menu_stream.inc"', '.segment "AUDIOCODE"',
           '.export fixture_first, fixture_loop, fixture_max']
    for prefix in ('finite', 'repeat'):
        for bank, size in enumerate(lengths):
            label = ('fixture_first' if prefix == 'finite' else 'fixture_loop') if bank == 0 else f'{prefix}{bank}'
            nxt = f'{prefix}{bank+1}' if bank < 3 else ('fixture_loop' if prefix == 'repeat' else '0')
            asm.append(f'MENU_DMC_RUN {label}, {bank}, $C000, {size}, {nxt}')
    asm += ['MENU_DMC_RUN fixture_max, 0, $D000, 4081, 0']
    for bank in range(6):
        asm += [f'.segment "DATA{bank}"', f'.incbin "{(OUT / f"bank{bank}.bin").as_posix()}"']
    (OUT / 'fixture.s').write_text('\n'.join(asm) + '\n')
    # Private expected bytes are generated independently of production routines.
    expected = ['return { lengths={65,81,97,113}, banks={']
    for data in banks:
        expected.append('{' + ','.join(map(str, data)) + '},')
    expected += ['}}']
    (OUT / 'expected.lua').write_text('\n'.join(expected))


def main():
    fixtures()
    ca65 = tool('tools-local/cc65-src/bin/ca65', 'ca65')
    ld65 = tool('tools-local/cc65-src/bin/ld65', 'ld65')
    mesen = tool('tools-local/mesen/Mesen.exe', 'Mesen')
    sources = [ROOT / 'src/audio/driver.s', ROOT / 'src/audio/menu_stream.s',
               ROOT / 'src/audio/test/stream_test.s', OUT / 'fixture.s']
    objects = []
    for i, source in enumerate(sources):
        obj = OUT / f'{i}.o'
        run([ca65, '-g', '-D', 'MENU_DMC_TRANSPORT=1', '-I', ROOT / 'src/audio',
             '-I', OUT, '-o', obj, source], timeout=30)
        objects.append(obj)
    # Compile-time rejection tests exercise the actual descriptor macro too.
    for name, bank, address, length in [('short', 0, 0xC000, 64),
            ('long', 0, 0xC000, 4082), ('alignment', 0, 0xC001, 65),
            ('crossing', 0, 0xDFC0, 65), ('code-bank', 62, 0xC000, 65)]:
        bad = OUT / f'invalid-{name}.s'
        bad.write_text('.include "menu_stream.inc"\n.segment "AUDIOCODE"\n'
                       f'MENU_DMC_RUN bad, {bank}, ${address:X}, {length}, 0\n')
        rejected = subprocess.run([ca65, '-I', str(ROOT / 'src/audio'), '-o',
                                   str(OUT / 'invalid.o'), str(bad)], capture_output=True)
        if rejected.returncode == 0:
            raise RuntimeError(f'Illegal descriptor accepted: {name}')
    rom = OUT / 'transport.nes'
    run([ld65, '-C', OUT / 'test.cfg', '-Ln', OUT / 'labels.txt', '-m', OUT / 'map.txt',
         '-o', rom, *objects], timeout=30)
    cases = ['finite-fast', 'finite-slow', 'bitstream', 'loop', 'irq-stress', 'stop-mid', 'restart',
             'preempt-dmc', 'preempt-sfx', 'max-run', 'deadline-negative']
    reports = []
    for case in cases:
        result = OUT / f'{case}.json'
        result.unlink(missing_ok=True)
        env = dict(os.environ, TRANSPORT_OUT=OUT.as_posix(), TRANSPORT_CASE=case)
        execution = subprocess.run([mesen, '--testRunner', str(ROOT / 'tools/test_menu_transport.lua'),
                                   str(rom), '--timeout=45'], env=env, capture_output=True,
                                  text=True, timeout=60)
        (OUT / f'{case}.log').write_text(execution.stdout + execution.stderr)
        if not result.exists():
            detail = execution.stdout[-1000:] + execution.stderr[-1000:]
            raise RuntimeError(f'{case}: no Mesen result (exit {execution.returncode}): {detail}')
        report = json.loads(result.read_text())
        reports.append(report)
        print(case, json.dumps(report, sort_keys=True))
        if case == 'deadline-negative':
            required = {'rearm missed byte-buffer deadline', 'DMC fetch discontinuity/rate timing'}
            allowed = required | {'DMC IRQ did not retain final output buffer',
                                  'steady-level DAC corrupted'}
            if (not execution.returncode or report['pass'] or
                    not required.issubset(report['failures']) or not set(report['failures']) <= allowed):
                raise RuntimeError('Unsafe-NMI negative control did not reject exactly the timing defects')
            continue
        if execution.returncode or not report['pass']:
            raise RuntimeError(f'{case}: execution requirement failed; see private trace/log')
    tracked = sources[:3] + [ROOT / p for p in ('src/audio/menu_stream.inc',
        'src/audio/menu_irq.inc', 'tools/test_menu_transport.py', 'tools/test_menu_transport.lua')]
    manifest = {'rom_sha256': hashlib.sha256(rom.read_bytes()).hexdigest(),
                'sources': {p.relative_to(ROOT).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
                            for p in tracked},
                'emulator_sha256': hashlib.sha256(Path(mesen).read_bytes()).hexdigest(),
                'reports': reports}
    (OUT / 'result.json').write_text(json.dumps(manifest, indent=2) + '\n')
    print('Evidence hashes:', json.dumps({k: v for k, v in manifest.items() if k != 'reports'}, sort_keys=True))
    print('PASS: actual assembly/Mesen transport fixtures only; NOT original-source music qualification.')


if __name__ == '__main__':
    main()
