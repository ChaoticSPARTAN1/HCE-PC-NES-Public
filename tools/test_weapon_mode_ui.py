"""Actual controller lobby + cold-process SAV regression. No emulated RAM writes.

All saves are disposable, isolated per renderer. Fixtures contain synthetic
profile/custom records with the game's real checksum, never a user's SAV.
Also provides local binding/runner helpers for the explicit overflow fixtures.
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
import time

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools'))
import run_game_test as game


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


class Harness:
    def __init__(self, renderer, kind, project_root=None, build_dir=None):
        self.root = project_root.resolve() if project_root else (ROOT if renderer == 'main' else ROOT / 'native')
        self.build = build_dir.resolve() if build_dir else self.root / ('build/base-lod-architectural-v2-fit-game' if renderer == 'main' else 'build/terrain-game')
        self.rom = self.build / ('haloce_base_lod_architectural_v2_fit.nes' if renderer == 'main' else 'haloce_terrain.nes')
        self.debug = self.build / 'haloce.dbg'
        self.binding = dict(rom_sha256=sha(self.rom), debug_sha256=sha(self.debug))
        manifest = json.loads(self.rom.with_suffix('.build.json').read_text())
        assert not manifest.get('quick') and all(manifest.get(k) == v for k, v in self.binding.items()), 'Fresh full binding required'
        self.text = self.debug.read_text()
        self.data = self.rom.read_bytes()
        self.out = self.build / (kind + '-test') / str(time.time_ns())
        self.out.mkdir(parents=True)
        self.runtime = self.root / 'tools-local' / ('mesen-inventory-' + kind)
        self.runtime.mkdir(parents=True, exist_ok=True)
        original = self.root / 'tools-local/mesen'
        for p in original.iterdir():
            if p.suffix.lower() in ('.exe', '.dll', '.txt'):
                shutil.copy2(p, self.runtime / p.name)
        config = json.loads((original / 'settings.json').read_text(encoding='utf-8-sig'))
        config.setdefault('Nes', {}).update(Port1={'Type': 'NesController'}, Port2={'Type': 'NesController'},
            EnablePpuOamRowCorruption=True, EnableOamDecay=True, EnablePpuSpriteEvalBug=True)
        (self.runtime / 'settings.json').write_text(json.dumps(config))
        self.save = self.runtime / 'Saves' / self.rom.with_suffix('.sav').name
        self.save.parent.mkdir(exist_ok=True)
        self.syms = {}
        print('Evidence: ' + str(self.out.relative_to(self.root)), flush=True)

    def symbol(self, name, bank=None):
        for m in re.finditer(r'^sym\t([^\n]*name="' + name + r'",[^\n]*val=0x[0-9A-F]+[^\n]*)', self.text, re.M):
            s = dict(re.findall(r'(\w+)=([^,\n]+)', m[1]))
            offset = None
            if 'seg' in s:
                seg = re.search(r'^seg\t([^\n]*\bid=' + s['seg'] + r',[^\n]*)', self.text, re.M)
                f = dict(re.findall(r'(\w+)=([^,\n]+)', seg[1]))
                if 'ooffs' in f:
                    offset = int(f['ooffs'], 0) + int(s['val'], 0) - int(f['start'], 0)
            if bank is None or (offset is not None and (offset-16)//8192 == bank):
                return int(s['val'], 0), offset
        raise RuntimeError('Missing linked symbol ' + name)

    def symbols(self, names, bank=None):
        for name in names.split():
            self.syms[name] = self.symbol(name, bank)[0]

    def table(self, name):
        _, p = self.symbol(name)
        assert p is not None
        return list(self.data[p:p+10])

    def script(self, split=False, first_profile=False):
        join = game.JOIN_SPLIT if split else game.JOIN_SOLO
        if first_profile:
            join = [(n, '' if b == 'D' else b, shot) for n, b, shot in join]
        steps = game.FRONT + join + [(10, 'A', None), (game.W, '', None)]*3
        frame, events = 0, []
        for delay, buttons, _ in steps:
            frame += delay
            if buttons:
                events.append(f'{frame}-{frame+2}:{buttons}')
                frame += 3
        return ';'.join(events)

    def run(self, name, lua, extra):
        out = self.out / name
        out.mkdir()
        env = dict(os.environ, INV_OUT=out.as_posix(), INV_SYMS=';'.join(f'{k}={v}' for k, v in self.syms.items()), **extra)
        proc = subprocess.run([str(self.runtime / 'Mesen.exe'), '--testRunner', str(ROOT / 'tools' / lua), str(self.rom), '--timeout=180'],
                              env=env, timeout=200, capture_output=True)
        (out / 'runtime.stdout.log').write_bytes(proc.stdout)
        (out / 'runtime.stderr.log').write_bytes(proc.stderr)
        result = out / 'result.json'
        if not result.exists():
            trace = out / 'trace.txt'
            if trace.exists():
                print(trace.read_text()[-1800:])
            # Do not dump emulator state/private paths or fixture bytes.
            raise RuntimeError('Missing result: ' + name + '; exit=' + str(proc.returncode))
        r = json.loads(result.read_text())
        r.update(self.binding)
        result.write_text(json.dumps(r, indent=2)+'\n')
        print(name + ': ' + json.dumps(r, sort_keys=True), flush=True)
        if r['failures']:
            print((out / 'trace.txt').read_text()[-1800:])
        assert proc.returncode == 0 and r['failures'] == 0, 'Regression: ' + name
        return out


def checksum(data):
    lo, hi = 0x5A, 0xC3
    for b in data:
        lo = (lo + b) & 255
        n = lo ^ hi
        hi = ((n << 1) | (n >> 7)) & 255
    return bytes((lo, hi))


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--renderer', choices=('main', 'native'), required=True)
    ap.add_argument('--project-root', type=Path, help='Explicit standalone project root')
    ap.add_argument('--build-dir', type=Path, help='Exact build directory under test')
    args = ap.parse_args()
    h = Harness(args.renderer, 'ui', args.project_root, args.build_dir)
    h.symbols('ui_scr ui_live ui_sel st_skill st_humans cfg_teams ui_ptr cur_bank_a000 cfg_allwpn cfg_bot_skill cfg_controls cfg_p2_controls cfg_rumble cfg_p2_rumble cfg_sens cfg_p2_sens game_tick')
    h.symbols('upd_pregame text_big text_small_pad', 5)
    controls = h.symbol('PR_CONTROLS')[0]
    sens = h.symbol('PR_SENS')[0]
    h.save.unlink(missing_ok=True)
    for case, encoding in [('fresh', None), ('legacy-off', 0x83), ('legacy-on', 3), ('sandbox', 0x43), ('invalid', 0xFF)]:
        fixture = None
        if encoding is None:
            h.save.unlink(missing_ok=True)
        else:
            fixture = bytearray(8192)
            base = 0x1F00
            fixture[base:base+5] = b'HCE1\x01'
            for p in range(4):
                at = base+5+12*p
                fixture[at:at+8] = b'TESTER ' + bytes((49+p,))
                fixture[at+controls] = (0x1D, 0x08, 0x15, 0x04)[p]
                fixture[at+sens] = p+1
            # Unused custom records: terminated names, nonzero unrelated bytes.
            for p in range(4):
                at = base+0x35+30*p
                fixture[at+1:at+30] = bytes((11+p,))*29
            fixture[base+0xAD:base+0xB5] = bytes((0, 0, 3, encoding, 0, 1, 0, 1))
            fixture[base+0xB5:base+0xB7] = checksum(fixture[base:base+0xB5])
            h.save.write_bytes(fixture)
        expected = 0 if encoding is None or encoding & 0x80 else (2 if encoding & 0x40 else 1)
        for reboot in (False, True):
            out = h.run(case + ('-cold-reboot' if reboot else '-select'), 'test_weapon_mode_ui.lua',
                        dict(INV_SCRIPT=h.script(first_profile=True), INV_EXPECT=str(2 if reboot else expected), INV_REBOOT=str(int(reboot)),
                             INV_SKILL=str(1 if encoding is None else 3)))
            assert h.save.exists(), 'Emulator did not flush an actual SAV'
            saved = h.save.read_bytes()
            assert len(saved) == 8192
            record = saved[0x1F00:0x1FB7]
            assert record[0xB5:] == checksum(record[:0xB5]), 'Persisted checksum mismatch'
            assert record[0xB0] == (0x40 | (1 if encoding is None else 3)), 'Sandbox encoding not persisted'
            if fixture is not None:
                for i in range(0xB5):
                    if i != 0xB0:
                        assert record[i] == fixture[0x1F00+i], 'Unrelated record byte changed: ' + str(i)
            (out / 'save-proof.json').write_text(json.dumps(dict(save_sha256=hashlib.sha256(saved).hexdigest(),
                persisted_mode=2, checksum_valid=True, unrelated_record_bytes_preserved=fixture is not None,
                cold_process=reboot), indent=2)+'\n')
    print('PASS actual UI and cold-process SAV: 5 cases x 2 processes')


if __name__ == '__main__':
    main()
