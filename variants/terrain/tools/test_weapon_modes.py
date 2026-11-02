"""Bounded source/synthetic mode contracts, NOT real menu or gametype fidelity.

The small interpreter executes only the selected menu byte-manipulation snippets;
it is deliberately not a replacement for the Mesen UI/save acceptance gate.
"""
import argparse
import hashlib
import importlib.util
import json
from pathlib import Path
import re
import sys

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[1]
ORDER = ('assault_rifle', 'pistol', 'sniper_rifle', 'rocket_launcher', 'shotgun',
         'plasma_pistol', 'plasma_rifle', 'needler', 'flamethrower', 'fuel_rod')


def load_generator(root):
    spec = importlib.util.spec_from_file_location('modes', root / 'tools/assets/build_weapon_modes.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def raw_expected(data):
    result = []
    for name in ORDER:
        blocks = data['weapons'][name]['magazines']
        if not blocks or blocks[0]['rounds loaded maximum'] == 0:
            result.append((100, 0))
            continue
        b = blocks[0]
        initial = b['rounds total initial']
        loaded = min(initial, b['rounds loaded maximum'])
        result.append((loaded, min(255, b['rounds reserved maximum'], initial-loaded)))
    return result


def execute(code, memory, constants, decode=None):
    """Fail-closed accumulator interpreter for the exact tested source subset."""
    instructions, labels = [], {}
    for line in code.splitlines():
        line = line.split(';')[0].strip()
        if not line:
            continue
        if re.match(r'^(?:@\w+)?:', line):
            label, line = line.split(':', 1)
            labels[label or 'anonymous'] = len(instructions)
            line = line.strip()
        if line:
            fields = line.split(None, 1)
            instructions.append((fields[0], fields[1] if len(fields) > 1 else ''))
    a = y = 0
    carry = zero = negative = False
    pc = 0
    def value(s):
        if s.startswith('#'):
            s = s[1:]
            result = 0
            for term in s.split('|'):
                term = term.strip()
                result |= int(term) if term.isdigit() else constants[term]
            return result
        if s == 'inventory_bits,y':
            return (0x80, 0, 0x40)[y]
        return memory[s]
    for _ in range(100):
        if pc >= len(instructions):
            return a
        op, operand = instructions[pc]
        pc += 1
        if op == 'lda': a = value(operand)
        elif op == 'sta': memory[operand] = a
        elif op == 'and': a &= value(operand)
        elif op == 'ora': a |= value(operand)
        elif op == 'cmp':
            v = value(operand)
            carry, zero, negative = a >= v, a == v, bool((a-v)&128)
            continue
        elif op == 'inc': memory[operand] = (memory[operand]+1)&255; a_flags = memory[operand]
        elif op == 'dec': memory[operand] = (memory[operand]-1)&255; a_flags = memory[operand]
        elif op == 'tay': y = a
        elif op == 'jsr':
            assert operand == 'inventory_mode'
            a = decode(memory['st_skill'])
        elif op == 'rts': return a
        elif op in ('beq', 'bne', 'bmi', 'bpl', 'bcc', 'jmp'):
            take = {'beq': zero, 'bne': not zero, 'bmi': negative,
                    'bpl': not negative, 'bcc': not carry, 'jmp': True}[op]
            if take:
                if operand == '@chg': return a
                pc = labels['anonymous' if operand == ':+' else operand]
            continue
        else: raise AssertionError('Unsupported test instruction '+op)
        v = a_flags if op in ('inc', 'dec') else a
        zero, negative = v == 0, bool(v & 128)
    raise AssertionError('Unbounded source snippet')


def menu_tests(root):
    front = (root/'src/ui/frontend.s').read_text()
    screen = (root/'src/ui/screens_b.s').read_text()
    const = (root/'src/ui/const.inc').read_text()
    constants = {k: int(v, 16) for k, v in re.findall(r'^(ST_AW_\w+)\s*=\s*\$([0-9A-Fa-f]+)', const, re.M)}
    constants['BTN_RIGHT'] = 1
    assert constants == dict(ST_AW_OFF=128, ST_AW_SANDBOX=64, ST_AW_MASK=192, BTN_RIGHT=1)
    decoder = screen.split('inventory_mode:\n', 1)[1].split('inventory_bits:', 1)[0]
    def decode(v):
        return execute(decoder, {'st_skill': v}, constants)
    sanitize = 'lda st_skill\n'+front.split(':       lda st_skill\n', 1)[1].split('        lda st_team1', 1)[0]
    change = 'jsr inventory_mode\n'+screen.split('@aw:    jsr inventory_mode\n', 1)[1].split('        jsr pre_hint', 1)[0]
    for value in range(256):
        expected = 0 if value & 128 else (2 if value & 64 else 1)
        assert decode(value) == expected
        mem = dict(st_skill=value, profile=0xA7, crc=0x39)
        execute(sanitize, mem, constants)
        expected_bits = (value & 0xC0) if (value & 0xC0) != 0xC0 else 0x80
        assert mem == dict(st_skill=expected_bits | (value & 3), profile=0xA7, crc=0x39)
        for right in (0, 1):
            mem = dict(st_skill=value, ui_in=right, profile=0xA7)
            execute(change, mem, constants, decode)
            want = (expected + (1 if right else -1)) % 3
            assert mem['st_skill'] == (value & 3) | (128, 0, 64)[want]
            assert mem['profile'] == 0xA7
    assert 'lda #1 | ST_AW_OFF' in front
    assert 'jsr inventory_mode' in screen and 'sta cfg_allwpn' in screen
    assert 'inventory_bits: .byte ST_AW_OFF, 0, ST_AW_SANDBOX' in screen
    for suffix in ('off', 'on', 'sandbox'):
        assert 's_aw_hint_'+suffix in screen and 's_aw_'+suffix in screen
    # Save/profile layout and checksum routine remain shared and unchanged by
    # the mode encoding. This is a structural gate, NOT persisted-SAV UI proof.
    core = (root/'src/ui/core.inc').read_text()
    assert 'jsr save_sum\n        lda u0\n        sta SAVE_SUM' in core
    assert 'sta SAVE_LAST,x' in core and 'cpx #<(SAVE_END-SAVE_SIG)' in core
    assert 'cmp SAVE_SUM' in front and 'cmp SAVE_SUM+1' in front


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--source', action='store_true')
    ap.add_argument('--synthetic', action='store_true')
    ap.add_argument('--project-root', type=Path, help='Explicit standalone project root')
    ap.add_argument('--renderer', choices=('main', 'native'), default='main')
    ap.add_argument('--build-dir', type=Path, help='Exact build directory under test')
    args = ap.parse_args()
    assert args.source or args.synthetic
    for root in ((args.project_root.resolve(),) if args.project_root else (ROOT, ROOT/'native')):
        is_native = args.renderer == 'native' if args.project_root else root != ROOT
        gen = load_generator(root)
        if args.source:
            raw = root/'build/work/weapon_stats.json'
            data = json.loads(raw.read_text())
            mags, reserves = gen.starting_ammo(data)
            assert list(zip(mags, reserves)) == raw_expected(data)
            menu_tests(root)
            logic = (root/'src/game/logic.s').read_text()
            helper = (root/'src/game/inventory_ammo.inc').read_text()
            assert 'jsr aw_promote_humans' in logic
            promote = helper.split('aw_promote_humans:', 1)[1].split('; Sandbox', 1)[0]
            assert 'ldx #1' in promote and 'bpl @human' in promote
            assert 'jsr aw_fill' not in promote and 'jsr give_loadout' not in promote
            assert re.findall(r'\bsta\s+(a_\w+)', promote) == ['a_w1'], 'Other-human owned state must not reset'
            # Supersedes the old lossy 255-total cap guard: normal and arsenal
            # now share the real reserve cap, with explicit ninth-bit storage.
            capacity = helper.split('aw_pickcap:', 1)[1].split('; Global', 1)[0]
            assert 'lda wp_resmax,y\n        sta tmp2\n        rts' in capacity
            assert 'sbc a_mag0,x' not in capacity and 'lda aw_on' not in capacity
            assert 'aw_hi_mask: .byte 2,0,0,0,0,0,0,0,4,0, 8,0,0,0,0,0,0,0,16,0' in helper
            assert 'aw_keep:    .byte $F9,$E7' in helper and '.res ' not in helper
            assert 'php' in helper.split('aw_index:', 1)[1].split('aw_store:', 1)[0]
            assert 'plp' in helper.split('aw_index:', 1)[1].split('aw_store:', 1)[0]
            assert 'cmp #1\n        lda aw_tot,y' in helper
            assert 'lda aw_all\n        and #1' in helper
            assert 'ora #1' in logic and 'and aw_keep,x' in logic
            cycle = logic.split('aw_cycle:', 1)[1].split('; firing rumble', 1)[0]
            assert 'bcs @got' in cycle and 'jsr aw_store' in cycle and 'plp\n        bcs @full' in cycle
            for section in (promote, cycle, logic.split('aw_take:', 1)[1].split('; Rounds held', 1)[0]):
                assert 'lda #255' not in section, 'Nine-bit totals must not saturate to255'
            # Independent supported-class gate, using raw source capacities,
            # not the runtime mask table or generator's own interpretation.
            overflow = set()
            for i, name in enumerate(ORDER):
                blocks = data['weapons'][name]['magazines']
                if blocks and blocks[0]['rounds loaded maximum']:
                    b = blocks[0]
                    if b['rounds loaded maximum'] + min(255, b['rounds reserved maximum']) > 255:
                        overflow.add(i)
            assert overflow <= {0, 8}, 'New overflow class requires explicit storage/consumer support'
            assert 'Inventory high-bit class needs explicit support' in (root/'tools/assets/build_weapon_modes.py').read_text()
            assert 'parents[3]' not in (root/'tools/assets/build_weapon_modes.py').read_text()
            print(('native' if is_native else 'main')+' source contracts PASS; raw SHA256='+hashlib.sha256(raw.read_bytes()).hexdigest())
            build = args.build_dir.resolve() if args.build_dir else root / ('build/terrain-game' if is_native else 'build/base-lod-architectural-v2-fit-game')
            debug = (build/'haloce.dbg').read_text()
            wanted = {'ZEROPAGE', 'BSS', 'BSS2', 'WBSS', 'WBSS2', 'WBSS3',
                      'CODE', 'FIXED', 'RODATA', 'MATHTAB', 'UIFIXED', 'BANK01'}
            resident = {}
            for line in debug.splitlines():
                if not line.startswith('seg\t'):
                    continue
                fields = dict(re.findall(r'(\w+)=([^,\n]+)', line))
                name = fields['name'].strip('"')
                if name in wanted:
                    start, size = int(fields['start'], 0), int(fields['size'], 0)
                    resident[name] = dict(bytes=size, end_exclusive=start+size)
            print('Linked segment counts/tails: '+json.dumps(resident, sort_keys=True))
        if args.synthetic:
            # Exercise initial<loaded, zero initial, reserve clamp, byte clamp,
            # and both battery representations; no maximum/half-max inference.
            fixtures = [(0,60,240,(0,0)), (20,60,240,(20,0)), (240,60,600,(60,180)),
                        (900,60,999,(60,255)), (240,60,10,(60,10)), (500,0,500,(100,0))]
            for initial, loaded, capacity, expected in fixtures:
                data = {'weapons': {name: {'magazines': [{'rounds total initial': initial,
                    'rounds loaded maximum': loaded, 'rounds reserved maximum': capacity}]} for name in ORDER}}
                m, r = gen.starting_ammo(data)
                assert list(zip(m, r)) == [expected]*10
            data = {'weapons': {name: {'magazines': []} for name in ORDER}}
            assert gen.starting_ammo(data) == ([100]*10, [0]*10)
            print(('native' if is_native else 'main')+' synthetic ammo PASS (70 numeric cases)')


if __name__ == '__main__':
    main()
