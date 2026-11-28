"""Regression harness: headless Mesen runs of the quick ROM with pass/fail thresholds.

usage: python -I tools/regress.py [ROM] [--build] [--only name,name] [--keep]
  ROM      default build/haloce_quick.nes (a QUICKSTART build: tools/build.py --quick)
  --build  run tools/build.py --quick first
  --only   run a subset of scenarios: split, single, kills, allguns

Scenarios (each one Mesen run, ~10 s; outputs in build/previews/regress/<name>/):
  split    1500-frame split soak (both players turn + fire)
  single   1500-frame single soak, Select taps every 37 frames (weapon swaps)
  kills    1800 frames single, bots held at 1 HP / no shields, bot 2 kept 1.5 cells in
           front of P1 while alive; P1 walks, turns, fires: kills, drops, pickups, bodies
  allguns  radial ALL GUNS (Select + up-left + B), then Select taps cycle every gun

Checks (thresholds in LIMITS):
  soak          view areas never mostly black (broken split/band/upload frame)
  irq_lines     every IRQ handler enters on its expected scanline, every traced frame
  nmi_margin    the NMI's rendering-enable write lands >= 1 line before the
                pre-render line (261) on every frame (late = wrong nametable +
                IRQ chain one line late)
  oam_parity    no visible sprite uses an even tile (8x16 sprites: even tile =
                pattern table $0000 = extra MMC3 A12 clocks)
  kill_pickup   enough kills and human pickups happened, and every check above
                held on the frames around them (the old kill/pickup glitch frames)
  reticle_lock  ret_red (P1) both set and clear while aiming at bots
  body_drop     a dead body kept its dropped gun (body_gun) on some frames; the
                drop slot is live then
  all_guns      aw_all set, and Select taps visit all ten weapons
Exit status 0 = all pass.
"""
import os, sys, subprocess, pathlib, collections, shutil, json
R = pathlib.Path(__file__).resolve().parents[1]
os.chdir(R)
MESEN = R / 'tools-local/mesen'
if '--hardware' in sys.argv:
    # A separate portable instance keeps accuracy tests out of the user's settings.
    target = R / 'tools-local/mesen-oam'
    target.mkdir(parents=True, exist_ok=True)
    for p in MESEN.iterdir():
        if p.suffix.lower() in ('.exe', '.dll', '.txt') and not (target / p.name).exists():
            shutil.copy2(p, target / p.name)
    config = json.loads((MESEN / 'settings.json').read_text(encoding='utf-8-sig'))
    config.setdefault('Nes', {}).update(EnablePpuOamRowCorruption=True,
        EnableOamDecay=True, EnablePpuSpriteEvalBug=True, RamPowerOnState='Random')
    (target / 'settings.json').write_text(json.dumps(config), encoding='utf-8')
    MESEN = target
sys.path.append(__import__('site').getusersitepackages())   # PIL under python -I
from PIL import Image

args = [a for a in sys.argv[1:] if not a.startswith('--')]
ROM = args[0] if args else 'build/haloce_quick.nes'
ONLY = None
for i, a in enumerate(sys.argv):
    if a == '--only': ONLY = sys.argv[i + 1].split(',')
if ONLY and args and args[0] == ','.join(ONLY): ROM = 'build/haloce_quick.nes'

LIMITS = dict(soak_bad=0, irq_off=0, nmi_margin_lines=1.0, oam_even=0, kills=5, pickups=1,
              ret_set=1, ret_clear=1, body_frames=1, guns=10)

EXPECT = {   # handler -> allowed entry scanlines
    'split': {'irq_d_combo1': {15}, 'irq_d_font': {107}, 'irq_d_spr1': {112}, 'irq_d_combo2': {127},
              'irq_d_hud': {221}, 'irq_d_spr2': {224}, 'irq_blank': {231}},
    'single': {'irq_s_combo': {31}, 'irq_s_r3': set(range(96, 184)), 'irq_s_hud': {189},
               'irq_s_spr': {192}, 'irq_blank': {223}},
}

def sym(*names):
    v = subprocess.run([sys.executable, 'tools/sym.py', *names], capture_output=True, text=True).stdout.strip().split(',')
    if '??' in v: sys.exit(f'regress: symbol missing in build/haloce.dbg: {names}')
    return [int(x, 16) for x in v]

def soak_inputs(split, n, start=330):
    ev = ['1-40:PT'] if split else []
    for k in range(0, n + 120, 120):
        a = start + k
        ev += [f'{a}-{a+50}:AR', f'{a}-{a+50}:PAL', f'{a+60}-{a+110}:AU', f'{a+60}-{a+110}:PAU']
    return ev

def run(name, mode, script, f1, f2, trace=(), hold='', holdf=0, watch=(), chase=''):
    out = R / 'build/previews/regress' / name
    shutil.rmtree(out, ignore_errors=True); out.mkdir(parents=True)
    sav = MESEN / 'Saves' / (pathlib.Path(ROM).stem + '.sav')
    if sav.exists(): sav.unlink()
    hn = list(EXPECT[mode]) + ['nmi', 'pal_hud'] + [t for t in trace]
    env = dict(os.environ, OUT=out.as_posix(), END=str(f2 + 1), SCRIPT=';'.join(script), SHOTS=f'{f1}-{f2}',
               TF1=str(f1), TF2=str(f2), TRACE=' '.join(f'{a:04X}={n}' for a, n in zip(sym(*hn), hn)),
               HOLD=hold, HOLDF=str(holdf), CHASE=chase, WATCH=' '.join(f'{a:04X}' for a in watch),
               OAMCHK=f'{sym("irq_blank")[0]:04X}',
               CHASEPC=f'{sym("do_weapons")[0]:04X}' if chase else '')
    subprocess.run([str(MESEN / 'Mesen.exe'), '--testRunner', (R / 'tools/regress.lua').as_posix(),
                    (R / ROM).as_posix(), f'--timeout={f2 // 50 + 60}'], env=env, timeout=900, check=True)
    tr = collections.defaultdict(list)
    for ln in open(out / 'trace.txt'):
        f, nm, sl, cy, x = ln.split()
        tr[int(f)].append((nm, int(sl), int(cy), int(x)))
    w = {}
    for ln in open(out / 'watch.txt'):
        p = ln.split()
        if p: w[int(p[0])] = [int(v, 16) for v in p[1:]]
    even = {int(l.split()[0]): int(l.split()[1]) for l in open(out / 'oam.txt') if l.strip()}
    return out, tr, w, even

def black_frames(out, mode, f1, f2, skip=()):
    regions = ((24, 104), (136, 216)) if mode == 'split' else ((36, 184),)
    bad = []
    for f in range(f1, f2 + 1):
        if f in skip: continue
        p = out / f'f{f}.png'
        if not p.exists(): bad.append(f); continue
        im = Image.open(p).convert('RGB')
        for y0, y1 in regions:
            pts = [(x, y) for y in range(y0, y1, 6) for x in range(24, 232, 8)]
            if sum(1 for q in pts if im.getpixel(q) == (0, 0, 0)) > len(pts) // 3:
                bad.append(f); break
    return bad

def timing(tr, mode):
    off = collections.Counter(); total = collections.Counter(); offf = set()
    worst = (0, None)
    seq = [(f, e) for f in sorted(tr) for e in tr[f]]
    pos = lambda sl, cy: (sl if sl >= 200 else sl + 262) * 341 + cy
    for i, (f, (nm, sl, cy, x)) in enumerate(seq):
        if nm in EXPECT[mode]:
            total[nm] += 1
            if sl not in EXPECT[mode][nm]: off[nm] += 1; offf.add(f)
        if nm == 'nmi':
            for _, (n2, s2, c2, _) in seq[i + 1:i + 60]:
                if n2.startswith('w2001') and n2 != 'w2001=00':
                    t = pos(s2, c2)
                    if t > worst[0]: worst = (t, f)
                    break
    margin = (261 * 341 - worst[0]) / 341 if worst[1] else 99
    return off, total, offf, margin, worst

results = []
def check(name, ok, detail):
    results.append((name, ok, detail))
    print(f'  {"PASS" if ok else "FAIL"}  {name:14s} {detail}', flush=True)

def timing_checks(tag, out, tr, w, even, mode, f1, f2, skip=()):
    integrity = [tuple(map(int, l.split())) for l in (out / 'oamchk.txt').read_text().splitlines()]
    corrupt = [(f, n) for f, n in integrity if n]
    check(f'{tag}.oam_integrity', len(integrity) == f2 - f1 + 1 and not corrupt,
          f'{len(integrity)} frames, corrupt {len(corrupt)} {corrupt[:6]}')
    bad = black_frames(out, mode, f1, f2, skip)
    check(f'{tag}.soak', len(bad) <= LIMITS['soak_bad'], f'{f2 - f1 + 1} frames, bad {len(bad)} {bad[:8]}')
    off, total, offf, margin, worst = timing(tr, mode)
    n_off = sum(off.values())
    check(f'{tag}.irq_lines', n_off <= LIMITS['irq_off'],
          f'{sum(total.values())} IRQs, off-line {n_off} ' + (str(dict(off)) + f' frames {sorted(offf)[:6]}' if n_off else ''))
    t, f = worst
    check(f'{tag}.nmi_margin', margin >= LIMITS['nmi_margin_lines'],
          f'latest NMI enable line {t // 341 if t // 341 < 262 else t // 341 - 262} dot {t % 341} (frame {f}), margin {margin:.1f} lines (min {LIMITS["nmi_margin_lines"]})')
    check(f'{tag}.oam_parity', sum(even.values()) <= LIMITS['oam_even'],
          f'even-tile visible sprites: {sum(even.values())} in {len(even)} frames {sorted(even)[:6]}')
    return bad, offf

def main():
    if '--build' in sys.argv:
        r = subprocess.run([sys.executable, 'tools/build.py', '--quick'], capture_output=True, text=True)
        if r.returncode: print(r.stdout[-2000:], r.stderr[-2000:]); sys.exit('regress: build failed')
    dt = abs((R / ROM).stat().st_mtime - (R / 'build/haloce.dbg').stat().st_mtime)
    if dt > 120:   # trace/watch addresses come from the last build's debug file
        sys.exit(f'regress: {ROM} is not from the last build (build/haloce.dbg differs by {dt:.0f} s); rebuild or use --build')
    print('regress:', ROM)
    want = ONLY or ['split', 'single', 'kills', 'allguns']
    a_hp, a_sh, a_w0, a_flags, ret_red, body_gun, aw_all, it_tmr, it_id = sym(
        'a_hp', 'a_sh', 'a_w0', 'a_flags', 'ret_red', 'body_gun', 'aw_all', 'it_tmr', 'it_id')

    if 'split' in want:
        print('[split]')
        out, tr, w, even = run('split', 'split', soak_inputs(True, 1500), 330, 1829)
        timing_checks('split', out, tr, w, even, 'split', 330, 1829)

    if 'single' in want:
        print('[single]')
        ev = soak_inputs(False, 1500) + [f'{a}-{a+2}:E' for a in range(340, 1830, 37)]
        out, tr, w, even = run('single', 'single', ev, 330, 1829)
        timing_checks('single', out, tr, w, even, 'single', 330, 1829)

    if 'kills' in want:
        print('[kills]')
        hold = ' '.join(f'{a_hp + i:04X}=1 {a_sh + i:04X}=0' for i in range(2, 8))
        ev = []
        for k in range(330, 2140, 200):          # walk + fire, turn + fire (finds bots, walks over drops)
            ev += [f'{k}-{k+90}:AU', f'{k+90}-{k+150}:AR', f'{k+150}-{k+199}:AUL']
        watch = [ret_red, a_flags] + [body_gun + i for i in range(8)]
        ch = ' '.join(f'{a:04X}' for a in sym('a_ang', 'a_xl', 'a_xh', 'a_yl', 'a_yh', 'a_flags')) + ' 2 400'
        out, tr, w, even = run('kills', 'single', ev, 330, 2129, trace=('kill_actor', 'pk_sound'),
                               hold=hold, holdf=300, watch=watch, chase=ch)
        dead = {f for f, v in w.items() if not v[1] & 0x80}
        skip = {g for f in dead for g in range(f, f + 3)}   # P1 dead: death cam frames
        bad, offf = timing_checks('kills', out, tr, w, even, 'single', 330, 2129, skip)
        kills = [f for f in tr for e in tr[f] if e[0] == 'kill_actor']
        picks = [f for f in tr for e in tr[f] if e[0] == 'pk_sound' and e[3] < 2]
        around = {g for f in kills + picks for g in range(f - 2, f + 4)}
        hit = sorted(around & (set(bad) | offf))
        check('kill_pickup', len(kills) >= LIMITS['kills'] and len(picks) >= LIMITS['pickups'] and not hit,
              f'kills {len(kills)} (min {LIMITS["kills"]}), human pickups {len(picks)} (min {LIMITS["pickups"]}), '
              f'event frames {len(around)}, broken among them {len(hit)} {hit[:6]}; P1 dead frames skipped {len(dead)}')
        rs = sum(1 for v in w.values() if v[0] & 1); rc = sum(1 for v in w.values() if not v[0] & 1)
        check('reticle_lock', rs >= LIMITS['ret_set'] and rc >= LIMITS['ret_clear'], f'ret_red set {rs} frames, clear {rc}')
        bf = sorted(f for f, v in w.items() if any(b < 0x80 for b in v[2:]))
        check('body_drop', len(bf) >= LIMITS['body_frames'], f'frames with a body beside its gun: {len(bf)} '
              f'(first {bf[:3]}); screenshots in {out.relative_to(R).as_posix()}/f<N>.png')

    if 'allguns' in want:
        print('[allguns]')
        ev = ['400-440:EUL', '420-423:EULB'] + [f'{a}-{a+2}:E' for a in range(480, 480 + 30 * 14, 30)]
        out, tr, w, even = run('allguns', 'single', ev, 380, 920, watch=[aw_all, a_w0])
        on = [f for f, v in w.items() if v[0]]
        guns = sorted({v[1] for f, v in w.items() if v[0] and v[1] < 10})
        check('all_guns', bool(on) and len(guns) >= LIMITS['guns'], f'aw_all from frame {on[0] if on else None}, weapons seen {guns}')
        off, total, offf, margin, worst = timing(tr, 'single')
        check('allguns.irq_lines', sum(off.values()) == 0, f'{sum(total.values())} IRQs, off-line {sum(off.values())}')

    nf = sum(1 for r in results if not r[1])
    print(f'regress: {len(results) - nf}/{len(results)} checks pass' + ('' if not nf else f', FAILED: {", ".join(r[0] for r in results if not r[1])}'))
    sys.exit(1 if nf else 0)

main()
