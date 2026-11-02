"""Convert build/work/weapon_stats.json (raw Halo CE tag values, written by
extract_weapon_stats.py) into HaloCE-NES engine units:

    src/gen/weapon_stats.inc   ca65 .define lists / equates, same names & orders as the
                               tables in src/game/logic.s (wp_*) and src/game/proj.s (pr_*)
    docs/WEAPON-STATS.md       raw CE value -> engine value, hits-to-kill CE vs engine

Deterministic: a pure function of the JSON. Run through extract_weapon_stats.py (which
calls main()), or `python -I tools/assets/extract_weapon_stats.py --no-extract`.

Damage conversion. The CE multiplayer Spartan (cyborg_mp -> collision model
characters\\cyborg\\cyborg) has 75 shield and 75 body vitality -- the engine's 75/75 bars --
so a CE damage number is already in engine points. What does NOT carry over is CE's per-
material scaling (each damage effect has its own 'cyborg energy shield' and 'cyborg armor'
multipliers, e.g. plasma rifle 2.0 / 0.5) and the shield->body excess rule, which the
engine replaces with one damage byte (+50% vs shields for plasma bolts, DF_PLASMA). So for
every weapon we
  1. simulate CE exactly (float32, shield damage /
     object_damage_body) against a fresh Spartan at close range (damage scale 1, mean of
     the jpt! random range) -> hits to kill and hits to strip the shields;
  2. simulate the engine (src/game/combat.s `damage`, integer, DF_PLASMA/DF_DRAIN as the
     engine sets them for that weapon) for every byte value;
  3. pick the byte that gives the same hits-to-kill, then the same shield-break count,
     then the value nearest the CE body damage per hit.
"""
import json
import math
import struct
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
INC = ROOT / 'src/gen/weapon_stats.inc'
DOC = ROOT / 'docs/WEAPON-STATS.md'
TICK = 30

ORDER = ['assault_rifle', 'pistol', 'sniper_rifle', 'rocket_launcher', 'shotgun',
         'plasma_pistol', 'plasma_rifle', 'needler', 'flamethrower', 'fuel_rod']
SHORT = ['AR', 'PST', 'SNP', 'RKT', 'SHG', 'PPS', 'PRF', 'NDL', 'FLM', 'FRG']
NAMES = ['Assault Rifle', 'Pistol', 'Sniper Rifle', 'Rocket Launcher', 'Shotgun',
         'Plasma Pistol', 'Plasma Rifle', 'Needler', 'Flamethrower', 'Fuel Rod Gun']
PROJ = ['RKT', 'BOLT', 'NDL', 'FRAG', 'PGRN', 'FUEL', 'FLAME', 'EXPL', 'CHG']
# engine tables at the time of writing (src/game/logic.s, proj.s), for the comparison only
ENGINE_NOW = {
    'WS_MAG': [60, 12, 4, 2, 12, 100, 100, 20, 100, 5],
    'WS_RESMAX': [240, 48, 24, 6, 36, 0, 0, 80, 200, 15],
    'WS_DELAY': [2, 5, 15, 24, 15, 4, 3, 3, 2, 18],
    'WS_AUTO': [1, 0, 0, 0, 0, 0, 1, 1, 1, 0],
    'WS_DMG': [7, 26, 110, 170, 80, 13, 10, 9, 6, 130],
    'WS_CONE': [5, 2, 1, 3, 12, 3, 3, 4, 8, 3],
    'WS_RELOAD': [45, 36, 54, 60, 60, 0, 0, 50, 50, 60],
    'WS_DRAIN': [1, 1, 1, 1, 1, 2, 1, 1, 1, 1],
    'WS_SPD': [0, 0, 0, 16, 0, 24, 24, 14, 10, 14],
    'WS_LIFE': [0, 0, 0, 60, 0, 40, 40, 50, 8, 50],
    'PS_DMG': [170, 13, 9, 0, 0, 130, 6, 0, 10],
    'PS_SPLASH': [150, 0, 0, 140, 170, 120, 0, 0, 0],
    'PS_RAD': [16, 0, 0, 20, 14, 12, 0, 0, 0],
}
FUZZ = [1.0]       # damage multiplier, nudged to find hits-to-kill that sit on an exact zero
PP_TAP_DELAY = 4   # CE plasma pistol: rate of fire 0 = as fast as the trigger is tapped


def f32(x):
    return struct.unpack('<f', struct.pack('<f', x))[0]


def mean(b):
    return (b[0] + b[1]) / 2.0


def rnd(x):
    return int(math.floor(x + 0.5))


def byte(x):
    return max(0, min(255, rnd(x)))


# ----------------------------------------------------------------- CE damage model

class Hit:
    """one damage event against the Spartan: jpt! damage at a given scale"""
    __slots__ = ('dmg', 'sh', 'arm', 'emp', 'hs', 'aoe', 'name')

    def __init__(self, j, scale=1.0, pick='mean', aoe=False, name=''):
        rng = j['damage upper bound']
        r = {'lo': rng[0], 'mean': mean(rng), 'hi': rng[1]}[pick]
        # damage.c object_cause_damage: (1-scale)*damage_minimum + random(lower,upper)*scale
        self.dmg = ((1.0 - scale) * j['damage lower bound'] + r * scale) * FUZZ[0]
        self.sh = j['cyborg energy shield']
        self.arm = j['cyborg armor']
        self.emp = j['damage side effect'] == 'emp'
        fl = j['damage flags']
        self.hs = 'kill' if 'can cause headshots' in fl else (
            'x2' if 'can cause multiplayer headshots' in fl else None)
        self.aoe = aoe          # area damage uses the indirect material (body), never the head
        self.name = name or j['_tag'].split('\\')[-1]


def ce_apply(sh, body, hit, head, smax, bmax):
    """objects/damage.c object_damage_shield + object_damage_body for one hit on the
    'body'/'head' material (shield/body material multipliers 1.0, leak 0). Vitalities are
    0..1 fractions; returns (shield, body, dead)."""
    total = f32(hit.dmg)
    if sh > 0.0:
        shield_damage = total                     # (1 - leak 0) * total
        total = f32(total - shield_damage)
        actual = f32(f32(1.0 * shield_damage) * f32(hit.sh))
        norm = f32(actual * f32(1.0 / smax))
        if norm > sh or hit.emp:
            excess = f32(actual - f32(smax * sh))
            if excess > 0.0:
                total = f32(total + excess)
            sh = 0.0
        else:
            sh = f32(sh - norm)
    else:
        sh = 0.0
    amount = f32(1.0 * total)
    actual = f32(f32(amount * f32(1.0 / bmax)) * f32(hit.arm))
    if amount > 0.0 and head and not hit.aoe:
        if hit.hs == 'kill':
            body = 0.0                            # killed instantly
        elif hit.hs == 'x2':
            actual = f32(actual * 2.0)
    body = f32(body - actual)
    return sh, body, body < 0.0                   # death: body vitality below zero


def ce_htk(shot, smax, bmax, head=False, limit=400):
    """shots until dead and shots until the shield is gone; shot(n) -> [Hit]"""
    sh, body, sb = 1.0, 1.0, None
    for n in range(1, limit + 1):
        for h in shot(n):
            sh, body, dead = ce_apply(sh, body, h, head, smax, bmax)
            if sb is None and sh <= 0.0:
                sb = n
            if dead:
                return n, sb or n
    return None, sb


# ----------------------------------------------------------------- engine model

def eng_apply(sh, hp, d, plasma=False, drain=False):
    """src/game/combat.s `damage` (integer): drain zeroes the shield; plasma does
    d + d/2 (cap 255) to shields; overflow past the shield hits health; dead at hp <= 0"""
    if drain:
        sh = 0
    over = 0
    if sh > 0:
        t = d + (d >> 1) if plasma else d
        t = min(255, t)
        if sh - t >= 0:
            return sh - t, hp, False, 0
        d = t - sh
        over = d
        sh = 0
    hp -= d
    return sh, hp, hp <= 0, over


def eng_htk(shot, smax=75, hmax=75, hs_rule=None, limit=400):
    """shot(n) -> [(d, plasma, drain)]. hs_rule: None, 'now' (logic.s: shieldless before
    the shot -> kill) or 'break' (proposed: the shot reaches health -> kill)"""
    sh, hp, sb = smax, hmax, None
    for n in range(1, limit + 1):
        for d, plasma, drain in shot(n):
            if hs_rule == 'now' and sh == 0:
                return n, sb or n
            sh, hp, dead, over = eng_apply(sh, hp, d, plasma, drain)
            if sb is None and sh == 0:
                sb = n
            if dead or (hs_rule == 'break' and (over > 0 or (sb is not None and sb < n))):
                return n, sb or n
    return None, sb


def solve(ce, eng_shot, nominal, lo=1, hi=255):
    """byte d with engine (htk, shield-break) closest to CE, then nearest `nominal`"""
    best = None
    for d in range(lo, hi + 1):
        h, s = eng_htk(eng_shot(d))
        if h is None:
            continue
        key = (abs(h - ce[0]), abs(s - ce[1]), abs(d - nominal), d)
        if best is None or key < best[0]:
            best = (key, d, h, s)
    return best[1], (best[2], best[3])


# ----------------------------------------------------------------- helpers on the JSON

def trig(w, i=0):
    return w['triggers'][i]


def projd(w, i=0):
    return trig(w, i).get('projectile data') or {}


def impact(w, i=0):
    return projd(w, i).get('impact damage jpt')


def det_damage(p):
    """the explosion jpt! of a projectile's detonation effect (the one that does damage)"""
    for j in p.get('detonation damages') or []:
        if j['damage upper bound'][1] > 0:
            return j
    return None


def super_damage(p):
    for j in p.get('super detonation damages') or []:
        if j['damage upper bound'][1] > 0:
            return j
    return None


def travel_ticks(p):
    """projectile life: time to cover 'maximum range' with the CE speed profile
    (initial velocity up to the near air-damage range, the mean of initial/final between
    the near and far range, final beyond), or the detonation timer when it starts at once"""
    rng, v0, v1 = p['maximum range'], p['initial velocity'], p['final velocity']
    d0, d1 = p['air damage range']
    t = math.inf
    if rng > 0:
        t, x = 0.0, 0.0
        for a, b, v in ((0.0, d0, v0), (d0, d1, (v0 + v1) / 2), (d1, math.inf, v1)):
            seg = max(0.0, min(b, rng) - max(a, x))
            if seg > 0:
                if v <= 0:
                    t = math.inf
                    break
                t += seg / v
                x = min(b, rng)
            if x >= rng:
                break
    if p['detonation timer starts'] == 'immediately' and p['timer'][0] > 0:
        t = min(t, p['timer'][0])
    return 255 if t == math.inf else min(255, math.ceil(t * TICK - 1e-3))


def define(name, vals, comment=''):
    s = f'.define {name:<16} ' + ', '.join(str(v) for v in vals)
    return s + (f'   ; {comment}' if comment else '')


def equ(name, val, comment=''):
    s = f'{name:<22} = {val}'
    return s + (f'   ; {comment}' if comment else '')


# ----------------------------------------------------------------- conversion

def convert(d):
    W = [d['weapons'][k] for k in ORDER]
    sp = d['spartan']
    coll = sp['collision model']
    smax, bmax = coll['maximum shield vitality'], coll['maximum body vitality']
    run = d['player_information']['run forward']
    rows = {}           # per-weapon doc rows
    T = {}              # emitted tables
    C = []              # emitted constants (name, value, comment)
    notes = []

    energy = [1 if (not w['magazines'] or w['magazines'][0]['rounds loaded maximum'] == 0) else 0
              for w in W]
    T['WS_ENERGY'] = energy
    # ---- magazines
    mag, res, pick = [], [], []
    for w, e in zip(W, energy):
        if e:
            mag.append(100), res.append(0), pick.append(0)
            continue
        m = w['magazines'][0]
        lm, rm = m['rounds loaded maximum'], m['rounds reserved maximum']
        mag.append(lm)
        cap = rm if rm <= 255 else (255 // lm) * lm
        res.append(cap)
        pick.append(min(cap, m['rounds total initial'] - min(m['rounds total initial'], lm)))
    T['WS_MAG'], T['WS_RESMAX'], T['WS_PICKRES'] = mag, res, pick
    # ---- rate of fire, auto, drain
    delay, auto, drain, drain10 = [], [], [], []
    for w, e in zip(W, energy):
        t = trig(w)
        rof = t['maximum rate of fire'][1]
        delay.append(math.ceil(TICK / rof - 1e-9) if rof > 0 else PP_TAP_DELAY)
        auto.append(0 if ('does not repeat automatically' in t['flags'] or t['charging time'] > 0) else 1)
        if e:
            a = t['age generated per round'] * 100
            drain.append(max(1, rnd(a)))
            drain10.append(rnd(a * 10))
        else:
            drain.append(t['rounds per shot'])
            drain10.append(t['rounds per shot'] * 10)
    T['WS_DELAY'], T['WS_AUTO'], T['WS_DRAIN'], T['WS_DRAIN10'] = delay, auto, drain, drain10
    # ---- aim cone: autoaim angle + half the maximum error angle, as 32*tan
    cone = []
    for w in W:
        a = w['autoaim angle'] + trig(w)['error angle'][1] / 2
        cone.append(max(1, rnd(32 * math.tan(a))))
    T['WS_CONE'] = cone
    T['WS_AIMRANGE'] = [rnd(w['autoaim range']) for w in W]
    # ---- reload: first-person 'reload while empty' animation length (frames = ticks)
    reload = []
    for w, e in zip(W, energy):
        fp = w.get('first person animation frames') or {}
        if e or 'reload while empty' not in fp:
            reload.append(0)
        elif w['weapon type'] == 'shotgun':
            per = fp['reload while empty']['frames']
            enter = fp.get('shotgun enter', {}).get('frames', 0)
            reload.append(min(255, enter + per * w['magazines'][0]['rounds loaded maximum']))
        else:
            reload.append(min(255, fp['reload while empty']['frames']))
    T['WS_RELOAD'] = reload
    T['WS_MELEE_COOL'] = [(w.get('first person animation frames') or {}).get('melee', {}).get('frames', 0)
                          for w in W]
    # ---- projectile speed multiplier and life
    spd, life = [], []
    for k, w in zip(ORDER, W):
        p = projd(w)
        if k in ('assault_rifle', 'pistol', 'sniper_rifle', 'shotgun'):
            spd.append(0), life.append(0)
            continue
        spd.append(byte(4 * p['initial velocity'] / run))
        life.append(travel_ticks(p))
    T['WS_SPD'], T['WS_LIFE'] = spd, life
    # ---- zoom
    T['WS_ZOOM'] = [w['zoom levels'] for w in W]
    # ---- heat (percent of the overheated threshold)
    heat, cool, vent = [], [], []
    for w in W:
        thr = w['overheated threshold']
        h = trig(w)['heat generated per round']
        if thr <= 0 or h <= 0:
            heat.append(0), cool.append(0), vent.append(0)
            continue
        heat.append(rnd(100 * h / thr))
        cool.append(rnd(16 * 100 * w['heat loss rate'] / TICK / thr))
        vent.append(math.ceil((thr - w['heat recovery threshold']) / w['heat loss rate'] * TICK - 1e-9))
    T['WS_HEAT'], T['WS_COOL16'], T['WS_VENT'] = heat, cool, vent

    # ---------------------------------------------------------------- damage
    dmg = [0] * 10
    dmg_sh, dmg_hp, hsflag = [0] * 10, [0] * 10, [0] * 10
    ps_dmg = [0] * 9
    ps_splash = [0] * 9
    ps_rad = [0] * 9
    ps_fall = [0] * 9
    ps_min = [0] * 9
    htk_rows = []

    def ce_range(shot_for):
        """CE (htk, shieldbreak) at mean, and htk at the low/high end of the random range"""
        res = {pk: ce_htk(shot_for(pk), smax, bmax) for pk in ('lo', 'mean', 'hi')}
        edge = []
        for f in (0.999, 1.001):
            FUZZ[0] = f
            edge.append(ce_htk(shot_for('mean'), smax, bmax)[0])
        FUZZ[0] = 1.0
        knife[0] = edge[0] != edge[1]
        return res['mean'], (res['hi'][0], res['lo'][0])

    knife = [False]

    def record(name, ce, rng, eng, d, nominal, how, hs=None):
        edge, knife[0] = knife[0], False
        htk_rows.append({'name': name, 'ce': ce, 'rng': rng, 'eng': eng, 'd': d,
                         'nominal': nominal, 'how': how, 'hs': hs, 'edge': edge})

    def single(j, aoe=False, scale=1.0):
        return lambda pk: (lambda n: [Hit(j, scale, pk, aoe)])

    # hitscan weapons (engine: WS_DMG, no flags)
    for i, k in enumerate(ORDER):
        w = W[i]
        if k not in ('assault_rifle', 'pistol', 'sniper_rifle'):
            continue
        j = impact(w)
        ce, rng = ce_range(single(j))
        nominal = mean(j['damage upper bound']) * j['cyborg armor']
        v, eng = solve(ce, lambda x: (lambda n: [(x, False, False)]), nominal)
        dmg[i] = v
        hs = None
        if Hit(j).hs:
            hsflag[i] = 1 if Hit(j).hs == 'kill' else 2
            ce_hs = ce_htk(lambda n: [Hit(j)], smax, bmax, head=True)[0]
            e_now = eng_htk(lambda n: [(v, False, False)], hs_rule='now')[0]
            e_brk = eng_htk(lambda n: [(v, False, False)], hs_rule='break')[0]
            hs = (ce_hs, e_now, e_brk)
        record(NAMES[i], ce, rng, eng, v, nominal, 'hitscan WS_DMG', hs)

    # shotgun: 15 pellets, all on target at close range
    i = ORDER.index('shotgun')
    w = W[i]
    j = impact(w)
    pps = trig(w)['projectiles per shot']
    ce, rng = ce_range(lambda pk: (lambda n: [Hit(j, 1.0, pk)] * pps))
    nominal = pps * mean(j['damage upper bound']) * j['cyborg armor']
    v, eng = solve(ce, lambda x: (lambda n: [(x, False, False)]), min(255, nominal))
    dmg[i] = v
    record(NAMES[i], ce, rng, eng, v, nominal, f'hitscan WS_DMG ({pps} pellets in one byte)')
    p = projd(w)
    far_ce = ce_htk(lambda n: [Hit(j, 0.0)] * pps, smax, bmax)
    far_nom = pps * j['damage lower bound'] * j['cyborg armor']
    far_v, far_eng = solve(far_ce, lambda x: (lambda n: [(x, False, False)]), far_nom)
    C.append(('SHG_NEAR_R8', rnd(p['air damage range'][0] * 8), 'CE: full pellet damage inside this (1/8 wu)'))
    C.append(('SHG_FAR_R8', rnd(p['air damage range'][1] * 8), 'CE: minimum pellet damage beyond this (1/8 wu)'))
    C.append(('SHG_FAR_DMG', far_v, f'engine byte for all {pps} pellets at minimum damage (CE {far_ce[0]} shots to kill)'))
    record(NAMES[i] + ' (beyond far range)', far_ce, (far_ce[0], far_ce[0]), far_eng, far_v, far_nom,
           'SHG_FAR_DMG')

    # plasma pistol / plasma rifle bolts: engine P_PBOLT with DF_PLASMA
    bolt = {}
    for k in ('plasma_pistol', 'plasma_rifle'):
        i = ORDER.index(k)
        j = impact(W[i])
        ce, rng = ce_range(single(j))
        nominal = mean(j['damage upper bound']) * j['cyborg armor']
        v, eng = solve(ce, lambda x: (lambda n: [(x, True, False)]), nominal)
        dmg[i] = v
        bolt[k] = v
        hs = None
        if Hit(j).hs == 'x2':
            hsflag[i] = 2
            hs = (ce_htk(lambda n: [Hit(j)], smax, bmax, head=True)[0], None, None)
        record(NAMES[i], ce, rng, eng, v, nominal, 'P_PBOLT, DF_PLASMA', hs)
    ps_dmg[PROJ.index('BOLT')] = bolt['plasma_rifle']
    C.append(('PS_DMG_PPBOLT', bolt['plasma_pistol'],
              'plasma pistol bolt (P_PBOLT is shared; PS_DMG BOLT holds the plasma rifle value)'))

    # overcharged plasma pistol: trigger 2, charged bolt (emp): DF_DRAIN|DF_PLASMA
    i = ORDER.index('plasma_pistol')
    t2 = trig(W[i], 1)
    j = t2['projectile data']['impact damage jpt']
    ce, rng = ce_range(single(j))
    nominal = mean(j['damage upper bound']) * j['cyborg armor']
    v, eng = solve(ce, lambda x: (lambda n: [(x, True, True)]), nominal)
    ps_dmg[PROJ.index('CHG')] = v
    record('Plasma Pistol overcharge', ce, rng, eng, v, nominal, 'P_CHARGED, DF_DRAIN|DF_PLASMA')
    pc = t2['projectile data']
    C.append(('CHG_SPD', byte(4 * pc['initial velocity'] / run), 'overcharged bolt speed multiplier (engine now 24)'))
    C.append(('CHG_LIFE', travel_ticks(pc), 'overcharged bolt life, ticks (engine now 50)'))
    C.append(('CHG_DRAIN', rnd(t2['age generated per round'] * 100), 'battery % per overcharged shot (engine now 10)'))
    C.append(('PP_CHARGE_TICKS', rnd(trig(W[i])['charging time'] * TICK), 'hold time to full charge (engine now 20/40)'))
    C.append(('PP_CHARGED_HOLD', rnd(trig(W[i])['charged time'] * TICK), 'ticks a full charge can be held (overcharged action: none)'))
    C.append(('CHG_HEAT', rnd(100 * t2['heat generated per round'] / W[i]['overheated threshold']),
              'heat % per overcharged shot (100 = vents immediately)'))
    C.append(('CHG_SH_DMG', rnd(mean(j['damage upper bound']) * j['cyborg energy shield']),
              'CE: EMP strips all shields; only the part above the shields left reaches health'))

    # needler: 10 per needle, supercombine on the 7th (projectiles.c MAXIMUM_COMBINING_PROJECTILES 6)
    i = ORDER.index('needler')
    p = projd(W[i])
    jn = p['attached detonation damage jpt']
    js = super_damage(p)
    combine = 7

    def needle_ce(pk):
        return lambda n: [Hit(jn, 1.0, pk)] + ([Hit(js, 1.0, pk, aoe=True)] if n % combine == 0 else [])
    ce, rng = ce_range(needle_ce)
    nd_nom = mean(jn['damage upper bound']) * jn['cyborg armor']
    sp_nom = mean(js['damage upper bound']) * js['cyborg armor']
    best = None
    for dn in range(1, 41):
        for ds in range(1, 256):
            h, s = eng_htk(lambda n: [(ds if n % combine == 0 else dn, False, False)])
            if h is None:
                continue
            key = (abs(h - ce[0]), abs(s - ce[1]), abs(dn - nd_nom), abs(ds - sp_nom))
            if best is None or key < best[0]:
                best = (key, dn, ds, (h, s))
    _, dn, ds, eng = best
    dmg[i] = dn
    ps_dmg[PROJ.index('NDL')] = dn
    record(NAMES[i], ce, rng, eng, f'{dn}/{ds}', f'{nd_nom:g}/{sp_nom:g}',
           f'needle / supercombine on needle {combine}')
    C.append(('NEEDLE_DMG', dn, 'per needle (logic: proj.s contact, now 9)'))
    C.append(('NEEDLE_SUPER_DMG', ds, 'supercombine, replaces the 7th needle (now 120)'))
    C.append(('NEEDLE_SUPER_COUNT', combine, 'needles attached when it combines (CE: more than 6)'))
    C.append(('NEEDLE_SUPER_R8', rnd(js['radius'][1] * 8), 'supercombine radius, 1/8 wu'))
    C.append(('NEEDLE_FUSE', rnd(p['timer'][0] * TICK), 'CE: a stuck needle detonates after this many ticks'))

    # flamethrower: per trigger shot 2 flames, each impact + detonation (0.4 wu)
    i = ORDER.index('flamethrower')
    t = trig(W[i])
    p = projd(W[i])
    ji, je = p['impact damage jpt'], det_damage(p)
    pps = t['projectiles per shot']
    ce, rng = ce_range(lambda pk: (lambda n: [Hit(ji, 1.0, pk), Hit(je, 1.0, pk, aoe=True)] * pps))
    nominal = pps * (mean(ji['damage upper bound']) * ji['cyborg armor'] + mean(je['damage upper bound']) * je['cyborg armor'])
    v, eng = solve(ce, lambda x: (lambda n: [(x, False, False)]), min(255, nominal))
    dmg[i] = v
    ps_dmg[PROJ.index('FLAME')] = v
    record(NAMES[i], ce, rng, eng, v, nominal, f'P_FLAME, one engine flame = one CE trigger shot ({pps} flames)')

    # explosives (engine: splash, full damage inside half the radius)
    def splash(label, slot, jx, extra=None, wi=None, impact_j=None):
        hits = (lambda pk: (lambda n: ([Hit(impact_j, 1.0, pk)] if impact_j else []) + [Hit(jx, 1.0, pk, aoe=True)]))
        ce, rng = ce_range(hits)
        nominal = mean(jx['damage upper bound']) * jx['cyborg armor']
        if impact_j:
            nominal += mean(impact_j['damage upper bound']) * impact_j['cyborg armor']
        v, eng = solve(ce, lambda x: (lambda n: [(x, False, False)]), min(255, nominal))
        ps_splash[slot] = v
        ps_rad[slot] = rnd(jx['radius'][1] * 8)
        ps_fall[slot] = rnd(jx['radius'][0] * 8)
        ps_min[slot] = byte(jx['damage lower bound'] * jx['cyborg armor'])
        if wi is not None:
            dmg[wi] = v
        record(label, ce, rng, eng, v, nominal, extra or 'splash')
        return v

    i = ORDER.index('rocket_launcher')
    splash(NAMES[i], PROJ.index('RKT'), det_damage(projd(W[i])), 'splash (direct hit)', i)
    i = ORDER.index('fuel_rod')
    p = projd(W[i])
    splash(NAMES[i], PROJ.index('FUEL'), det_damage(p), 'splash (direct hit; impact folded in)', i,
           impact_j=p['impact damage jpt'])
    G = d['grenades']
    gf, gp = G[0]['projectile data'], G[1]['projectile data']
    splash('Frag grenade', PROJ.index('FRAG'), det_damage(gf), 'splash (inside falloff radius)')
    pg_ex = det_damage(gp)
    splash('Plasma grenade (not stuck)', PROJ.index('PGRN'), pg_ex, 'splash (inside falloff radius)')
    ja = gp['attached detonation damage jpt']
    ce_stuck = ce_htk(lambda n: [Hit(ja), Hit(pg_ex, aoe=True)], smax, bmax)
    pv = ps_splash[PROJ.index('PGRN')]
    eng_stuck_now = eng_htk(lambda n: [(pv, False, False)])
    av, eng_stuck = solve(ce_stuck, lambda x: (lambda n: [(x, False, True), (pv, False, False)]),
                          mean(ja['damage upper bound']))
    record('Plasma grenade (stuck)', ce_stuck, (ce_stuck[0], ce_stuck[0]), eng_stuck_now, pv,
           mean(ja['damage upper bound']) + mean(pg_ex['damage upper bound']),
           'engine today: one splash on the victim')
    record('Plasma grenade (stuck, with PGREN_ATTACH_DMG)', ce_stuck, (ce_stuck[0], ce_stuck[0]), eng_stuck,
           f'{av}+{pv}', mean(ja['damage upper bound']) + mean(pg_ex['damage upper bound']),
           'proposed: DF_DRAIN hit of PGREN_ATTACH_DMG, then the splash')

    # melee (per weapon; damage scale = forward speed / run speed, 1 when running)
    melee, melee_stand = [], []
    for i, w in enumerate(W):
        jm = w['player melee damage jpt']
        ce, rng = ce_range(single(jm, aoe=True))
        nominal = mean(jm['damage upper bound']) * jm['cyborg armor']
        v, eng = solve(ce, lambda x: (lambda n: [(x, False, False)]), nominal)
        melee.append(v)
        st = ce_htk(lambda n: [Hit(jm, 0.0, aoe=True)], smax, bmax)
        sv, seng = solve(st, lambda x: (lambda n: [(x, False, False)]), jm['damage lower bound'] * jm['cyborg armor'])
        melee_stand.append(sv)
        if i in (0, 8, 9):
            record(f'Melee ({NAMES[i]}), moving', ce, rng, eng, v, nominal, 'do_melee dmg_amt')
            record(f'Melee ({NAMES[i]}), standing', st, (st[0], st[0]), seng, sv,
                   jm['damage lower bound'] * jm['cyborg armor'], 'damage scale 0')
    T['WS_MELEE'] = melee
    T['WS_MELEE_STAND'] = melee_stand

    T['WS_DMG'] = dmg
    # exact CE per-hit damage (mean, close range) to shields and to health, for an engine
    # that wants separate shield/health multipliers instead of DF_PLASMA
    for i, k in enumerate(ORDER):
        w = W[i]
        if k == 'needler':
            j = projd(w)['attached detonation damage jpt']
        elif k in ('rocket_launcher',):
            j = det_damage(projd(w))
        else:
            j = impact(w)
        n = trig(w)['projectiles per shot'] if k in ('shotgun', 'flamethrower') else 1
        extra_sh = extra_hp = 0.0
        if k in ('flamethrower', 'fuel_rod'):
            je = det_damage(projd(w))
            extra_sh = mean(je['damage upper bound']) * je['cyborg energy shield']
            extra_hp = mean(je['damage upper bound']) * je['cyborg armor']
        dmg_sh[i] = byte(n * (mean(j['damage upper bound']) * j['cyborg energy shield'] + (extra_sh if k == 'flamethrower' else 0)) + (extra_sh if k == 'fuel_rod' else 0))
        dmg_hp[i] = byte(n * (mean(j['damage upper bound']) * j['cyborg armor'] + (extra_hp if k == 'flamethrower' else 0)) + (extra_hp if k == 'fuel_rod' else 0))
    T['WS_DMG_SH'], T['WS_DMG_HP'], T['WS_HEADSHOT'] = dmg_sh, dmg_hp, hsflag
    T['PS_DMG'], T['PS_SPLASH'], T['PS_RAD'] = ps_dmg, ps_splash, ps_rad
    T['PS_FALLOFF'], T['PS_SPLASH_MIN'] = ps_fall, ps_min

    # ---------------------------------------------------------------- grenades
    C.append(('PGREN_ATTACH_DMG', av, 'stuck plasma: EMP hit (apply with DF_DRAIN) before the splash'))
    C.append(('FRAG_MAX', G[0]['maximum count'], 'globals grenades[0] maximum count'))
    C.append(('PGREN_MAX', G[1]['maximum count'], 'globals grenades[1] maximum count'))
    C.append(('FRAG_START', G[0]['maximum count'], 'game_engine.c postspawn: maximum count with 1-4 players'))
    C.append(('FRAG_START_5', 2, 'game_engine.c: 5-8 players'))
    C.append(('FRAG_START_9', 1, 'game_engine.c: 9+ players'))
    C.append(('PGREN_START', 0, 'game_engine.c: generic starting equipment gives no plasmas'))
    C.append(('GREN_PICKUP', 1, 'units.c: one grenade per grenade item (engine now 2)'))
    C.append(('GREN_SPD', byte(4 * sp['grenade velocity'] / run), f"throw speed multiplier (cyborg_mp {sp['grenade velocity']:g} wu/s)"))
    C.append(('FRAG_LIFE', rnd(max(gf['arming time'], gf['timer'][0]) * TICK), 'frag fuse: arming time (timer 0.5 s after it lands)'))
    C.append(('PGREN_LIFE', rnd(gp['timer'][0] * TICK), 'plasma fuse once at rest (engine: from the throw)'))
    C.append(('PGREN_STUCK_LIFE', rnd(gp['timer'][0] * TICK), 'plasma fuse once stuck (engine now 45)'))

    # ---------------------------------------------------------------- melee constants
    C.append(('MELEE_DMG', melee[0], 'assault rifle melee while moving (do_melee now 50)'))
    C.append(('MELEE_STAND_DMG', melee_stand[0], 'assault rifle melee from a standstill'))
    C.append(('MELEE_REACH8', 6, 'units.c melee rays: 0.8 wu from the head marker, 1/8 wu'))
    C.append(('MELEE_BACK_HALF', 64, 'unit_unsuspecting: victim facing away (dot > 0) = +-64/256 turn (now +-40)'))

    # ---------------------------------------------------------------- Spartan
    stun = coll['stun time']
    rech = coll['recharge time']
    C.append(('SHIELD_DELAY', rnd(stun * TICK), 'coll stun time: ticks after damage before recharge (now 150)'))
    num, den = 5, 8
    assert abs(smax / (rech * TICK) - num / den) < 1e-6, 'shield recharge no longer 5 per 8 ticks'
    C.append(('SHIELD_REGEN_AMT', num, f'coll recharge time {rech:g} s for {smax:g}: {num} points ...'))
    C.append(('SHIELD_REGEN_TICKS', den, '... every this many ticks (now +2 every tick)'))
    C.append(('HEALTH_REGEN', 0, 'CE multiplayer health never recharges (health packs only)'))
    C.append(('OVERSHIELD_MAX', rnd(3 * smax), 'damage.c: overshield = 3x shield vitality'))
    C.append(('OS_CHARGE_TICKS', rnd(2 / 0.033333335), 'object_damage_update: +1/30 per tick from 1x to 3x'))
    C.append(('OS_BLEED_TICKS', rnd(1 / (0.00074074074 * smax)), 'object_damage_update: -1/1350 vitality per tick = 1 point per this many ticks (now 4)'))
    eq = d['equipment']
    C.append(('CAMO_TICKS', rnd(eq['active_camo']['powerup time'] * TICK), 'eqip powerup time'))
    C.append(('CAMO_POW8', math.ceil(eq['active_camo']['powerup time'] * TICK / 8), 'same in the engine a_pow 8-tick units (now 170)'))
    ic = d['item_collections']
    C.append(('POWERUP_RESPAWN', ic['item collections\\powerups\\powerup super shield']['default spawn time'],
              'itmc default spawn time, seconds (overshield & camo)'))
    C.append(('PGREN_RESPAWN', ic['item collections\\single weapons\\plasma grenades']['default spawn time'],
              'itmc default spawn time, seconds (0 elsewhere = scenario value)'))

    # ---------------------------------------------------------------- loadout
    ar, pst = W[0]['magazines'][0], W[1]['magazines'][0]
    C.append(('START_MAG0', min(ar['rounds total initial'], ar['rounds loaded maximum']), 'assault rifle (cyborg_mp weapons block)'))
    C.append(('START_RES0', ar['rounds total initial'] - min(ar['rounds total initial'], ar['rounds loaded maximum']), 'weapons.c weapon_new: total initial - loaded (now 120)'))
    C.append(('START_MAG1', min(pst['rounds total initial'], pst['rounds loaded maximum']), 'pistol'))
    C.append(('START_RES1', pst['rounds total initial'] - min(pst['rounds total initial'], pst['rounds loaded maximum']), '(now 24)'))

    # headshots
    C.append(('HS_RULE_BREAK', 1, 'CE: a headshot kills when the hit gets past the shield (damage.c object_damage_body)'))
    C.append(('HS_X2_MULT', 2, "'can cause multiplayer headshots' (plasma rifle): x2 to health on the head"))
    return T, C, htk_rows, notes


# ----------------------------------------------------------------- output

INC_ORDER = [
    ('WS_MAG', 'magazine rounds (energy weapons: battery %)'),
    ('WS_RESMAX', 'reserve maximum (byte-capped to whole magazines)'),
    ('WS_DELAY', 'ticks between shots = ceil(30 / max rate of fire)'),
    ('WS_AUTO', 'trigger repeats while held'),
    ('WS_DMG', 'damage per hit, solved for CE hits-to-kill (hitscan; projectile weapons: per projectile, info)'),
    ('WS_CONE', 'aim cone, 32*tan(autoaim angle + max error/2)'),
    ('WS_RELOAD', 'reload ticks = first-person reload animation frames'),
    ('WS_DRAIN', 'rounds per shot (energy: battery % per shot, min 1)'),
    ('WS_SPD', 'projectile speed multiplier = 4 * v / run speed'),
    ('WS_LIFE', 'projectile life, ticks'),
]
EXTRA_ORDER = [
    ('WS_ENERGY', 'battery weapon (no magazine)'),
    ('WS_DRAIN10', 'exact drain per shot in tenths (energy: 0.1 % units)'),
    ('WS_PICKRES', 'reserve on a freshly spawned weapon (rounds total initial - loaded)'),
    ('WS_ZOOM', 'zoom levels'),
    ('WS_AIMRANGE', 'autoaim range, world units'),
    ('WS_HEAT', 'heat % (of overheated threshold) per shot'),
    ('WS_COOL16', 'heat % lost per tick, x16'),
    ('WS_VENT', 'ticks from overheated until it can fire again'),
    ('WS_MELEE', 'melee damage while moving, solved for CE hits-to-kill'),
    ('WS_MELEE_STAND', 'melee damage from a standstill'),
    ('WS_MELEE_COOL', 'melee animation frames (ticks)'),
    ('WS_HEADSHOT', '1 headshot kills, 2 headshot x2'),
    ('WS_DMG_SH', 'exact CE mean damage to shields per shot (all pellets/flames)'),
    ('WS_DMG_HP', 'exact CE mean damage to health per shot'),
]
PS_ORDER = [
    ('PS_DMG', 'contact damage, solved (FUEL impact folded into PS_SPLASH)'),
    ('PS_SPLASH', 'splash damage, full (engine: inside half the radius)'),
    ('PS_RAD', 'splash cutoff radius, 1/8 world unit'),
]
PS_EXTRA = [
    ('PS_FALLOFF', 'CE full-damage (falloff) radius, 1/8 world unit'),
    ('PS_SPLASH_MIN', 'CE damage at the cutoff radius (damage lower bound)'),
]


def write_inc(T, C, d):
    L = ['; Generated by tools/assets/extract_weapon_stats.py + weapon_stats_convert.py -- do not edit.',
         '; Halo CE multiplayer weapon numbers (user\'s own Xbox caches) in HaloCE-NES units.',
         '; Private: retail-derived. See docs/WEAPON-STATS.md for every conversion.',
         ';',
         '; Weapon order (logic.s wp_*):    ' + ' '.join(SHORT),
         '; Projectile order (proj.s pr_*): ' + ' '.join(PROJ),
         '',
         '; ---- drop-in replacements for logic.s wp_* (same order)']
    for name, c in INC_ORDER:
        L.append(f'; {c}')
        L.append(define(name, T[name]))
    L.append('')
    L.append('; ---- drop-in replacements for proj.s pr_* (same order)')
    for name, c in PS_ORDER:
        L.append(f'; {c}')
        L.append(define(name, T[name]))
    L.append('')
    L.append('; ---- extra per-weapon tables (same weapon order)')
    for name, c in EXTRA_ORDER:
        L.append(f'; {c}')
        L.append(define(name, T[name]))
    L.append('')
    L.append('; ---- extra per-projectile tables (same projectile order)')
    for name, c in PS_EXTRA:
        L.append(f'; {c}')
        L.append(define(name, T[name]))
    L.append('')
    L.append('; ---- constants')
    for name, val, c in C:
        L.append(equ(name, val, c))
    INC.parent.mkdir(parents=True, exist_ok=True)
    INC.write_text('\n'.join(L) + '\n', encoding='utf-8', newline='\n')


def fmt_htk(x):
    return '-' if x is None else str(x)


def write_doc(T, C, rows, d):
    W = [d['weapons'][k] for k in ORDER]
    out = [DOC_HEAD]
    # sources
    out.append('## Sources\n')
    out.append('| Weapon | Map read | Tag | Differs in other caches |')
    out.append('| --- | --- | --- | --- |')
    for i, w in enumerate(W):
        v = w.get('variants') or {}
        keys = sorted({k for ks in v.values() for k in ks})
        short = ', '.join(sorted({k.split('.')[0] if not k.startswith('triggers') else '.'.join(k.split('.')[:2])
                                  for k in keys}))
        maps = sorted(v)
        pc = {'dangercanyon', 'deathisland', 'gephyrophobia', 'icefields', 'infinity', 'timberland'}
        where = ('all PC maps' if set(maps) == pc else
                 'all Xbox maps (older tag, not placed in Xbox multiplayer)' if len(maps) == 13 and not set(maps) & pc
                 else ', '.join(maps))
        out.append(f"| {NAMES[i]} | {w['_map']} | `{w['_tag']}` | {(where + ': ' + short) if v else 'identical'} |")
    out.append('')
    # raw weapon table
    out.append('## Raw CE weapon values\n')
    out.append('Times in seconds, angles in degrees, speeds in world units (wu) per second '
               '(cache stores wu/tick; x30). Damage `min / [lo, hi]` = jpt! damage lower bound / '
               'upper-bound range; `sh x / hp x` = the jpt!\'s cyborg energy shield / cyborg armor '
               'multipliers.\n')
    out.append('| Weapon | Mag / reserve max / initial | Rate of fire (/s) | Rounds/shot, proj/shot | '
               'Error (deg) | Autoaim (deg, wu) | Reload anim (frames) | Battery per shot | Heat per shot / loss /s / recovery |')
    out.append('| --- | --- | --- | --- | --- | --- | --- | --- | --- |')
    for i, w in enumerate(W):
        t = trig(w)
        m = w['magazines'][0] if w['magazines'] else None
        mg = (f"{m['rounds loaded maximum']} / {m['rounds reserved maximum']} / {m['rounds total initial']}"
              if m and m['rounds loaded maximum'] else 'battery')
        fp = w.get('first person animation frames') or {}
        rl = fp.get('reload while empty', {}).get('frames', '-') if m and m['rounds loaded maximum'] else '-'
        ea = t['error angle']
        heat = (f"{t['heat generated per round']:g} / {w['heat loss rate']:g} / {w['heat recovery threshold']:g}"
                if t['heat generated per round'] else '-')
        out.append(f"| {NAMES[i]} | {mg} | {t['maximum rate of fire'][0]:g}-{t['maximum rate of fire'][1]:g} | "
                   f"{t['rounds per shot']}, {t['projectiles per shot']} | {math.degrees(ea[0]):.2g}-{math.degrees(ea[1]):.3g} | "
                   f"{math.degrees(w['autoaim angle']):.3g}, {w['autoaim range']:g} | {rl} | "
                   f"{t['age generated per round']:g} | {heat} |")
    out.append('')
    out.append('| Weapon | Projectile | v0 -> v1 (wu/s) | Max range (wu) | Damage range (wu) | Impact damage | Explosion damage (radius falloff-cutoff wu) | Melee damage |')
    out.append('| --- | --- | --- | --- | --- | --- | --- | --- |')

    def jd(j):
        if not j:
            return '-'
        u = j['damage upper bound']
        s = f"{j['damage lower bound']:g} / [{u[0]:g}, {u[1]:g}] sh x{j['cyborg energy shield']:g} hp x{j['cyborg armor']:g}"
        if j['damage side effect'] not in ('none',):
            s += f" ({j['damage side effect']})"
        if 'can cause headshots' in j['damage flags']:
            s += ' headshot'
        if 'can cause multiplayer headshots' in j['damage flags']:
            s += ' MP headshot x2'
        return s
    for i, w in enumerate(W):
        for ti, t in enumerate(w['triggers']):
            p = t.get('projectile data') or {}
            ex = det_damage(p) if p else None
            exs = jd(ex) + (f" ({ex['radius'][0]:g}-{ex['radius'][1]:g})" if ex else '')
            if ORDER[i] == 'needler':
                imp = 'attached: ' + jd(p.get('attached detonation damage jpt'))
                sj = super_damage(p)
                exs = 'supercombine: ' + jd(sj) + f" ({sj['radius'][0]:g}-{sj['radius'][1]:g})"
            else:
                imp = jd(p.get('impact damage jpt'))
            nm = NAMES[i] + (' (overcharge)' if ti else '')
            out.append(f"| {nm} | `{p.get('_tag', '-')}` | {p.get('initial velocity', 0):g} -> {p.get('final velocity', 0):g} | "
                       f"{p.get('maximum range', 0):g} | {p.get('air damage range', [0, 0])[0]:g}-{p.get('air damage range', [0, 0])[1]:g} | "
                       f"{imp} | {exs} | {jd(w['player melee damage jpt']) if ti == 0 else ''} |")
    G = d['grenades']
    for nm, g in (('Frag grenade', G[0]), ('Plasma grenade', G[1])):
        p = g['projectile data']
        ex = det_damage(p)
        att = p.get('attached detonation damage jpt')
        out.append(f"| {nm} | `{p['_tag']}` | throw {d['spartan']['grenade velocity']:g} | - | - | "
                   f"{('attached: ' + jd(att)) if att else '-'} | {jd(ex)} ({ex['radius'][0]:g}-{ex['radius'][1]:g}) | - |")
    out.append('')
    sp = d['spartan']
    c = sp['collision model']
    eq = d['equipment']
    out.append('## Spartan, equipment, grenades (raw)\n')
    out.append(f"- MP unit `{sp['_tag']}` (globals multiplayer information), collision model `{c['_tag']}`: "
               f"maximum body vitality **{c['maximum body vitality']:g}**, maximum shield vitality **{c['maximum shield vitality']:g}**, "
               f"shield stun time {c['stun time']:g} s, recharge time {c['recharge time']:g} s "
               f"(cache rate {c['shield recharge rate']:g}/tick), shield material `{c['shield material type']}`, "
               f"indirect damage material {c['indirect damage material']} (`{c['materials'][c['indirect damage material']]['name']}`).")
    out.append('- Materials: ' + '; '.join(f"`{m['name']}` {m['material type']} body x{m['body damage multiplier']:g}"
                                          + (' (head)' if 'head' in m['flags'] else '') for m in c['materials']) + '.')
    out.append(f"- Starting weapons (unit weapons block): {', '.join('`' + x + '`' for x in sp['weapons'])}. "
               f"Grenades: globals maximum count {G[0]['maximum count']} frag / {G[1]['maximum count']} plasma "
               f"(mp spawn default {G[0]['mp spawn default']}/{G[1]['mp spawn default']}); unit grenade velocity {sp['grenade velocity']:g} wu/s.")
    out.append(f"- Frag: arming {G[0]['projectile data']['arming time']:g} s, timer {G[0]['projectile data']['timer'][0]:g} s "
               f"({G[0]['projectile data']['detonation timer starts']}). Plasma: timer {G[1]['projectile data']['timer'][0]:g} s "
               f"({G[1]['projectile data']['detonation timer starts']}, flags {', '.join(G[1]['projectile data']['projectile flags'])}).")
    out.append(f"- Overshield `{eq['overshield']['_tag']}` powerup time {eq['overshield']['powerup time']:g} s (only gates the pickup; "
               f"the shield itself is set to 3x and bleeds, see below). Active camo `{eq['active_camo']['_tag']}` "
               f"powerup time {eq['active_camo']['powerup time']:g} s. Health pack powerup time {eq['health_pack']['powerup time']:g} s (restores full body).")
    ic = d['item_collections']
    out.append('- Item collection default respawn (s): ' + ', '.join(
        f"{k.split(chr(92))[-1]} {v['default spawn time']}" for k, v in sorted(ic.items())) + '.')
    pi = d['player_information']
    out.append(f"- Player run forward {pi['run forward']:g} wu/s (the engine's map_speed), sideways {pi['run sideways']:g}, backward {pi['run backward']:g}.")
    out.append('')
    # engine tables
    out.append('## Engine tables (src/gen/weapon_stats.inc)\n')
    out.append('| Table | ' + ' | '.join(SHORT) + ' |')
    out.append('| --- |' + ' --- |' * 10)
    for name, _ in INC_ORDER + EXTRA_ORDER:
        now = ENGINE_NOW.get(name)
        cells = []
        for i, v in enumerate(T[name]):
            cells.append(f'{v}' + (f' ({now[i]})' if now and now[i] != v else ''))
        out.append(f'| `{name}` | ' + ' | '.join(cells) + ' |')
    out.append('\nValues in parentheses: the engine table today, where different.\n')
    out.append('| Table | ' + ' | '.join(PROJ) + ' |')
    out.append('| --- |' + ' --- |' * 9)
    for name, _ in PS_ORDER + PS_EXTRA:
        now = ENGINE_NOW.get(name)
        cells = [f'{v}' + (f' ({now[i]})' if now and now[i] != v else '') for i, v in enumerate(T[name])]
        out.append(f'| `{name}` | ' + ' | '.join(cells) + ' |')
    out.append('\n| Constant | Value | Meaning |')
    out.append('| --- | --- | --- |')
    for name, val, cm in C:
        out.append(f'| `{name}` | {val} | {cm} |')
    out.append('')
    # hits to kill
    out.append('## Hits to kill, close range (fresh Spartan: 75 shield + 75 health)\n')
    out.append('CE = float32 replay of `object_damage_shield`/`object_damage_body` with the mean of the '
               'random damage range (range in brackets: low/high end of the random range). Engine = '
               '`combat.s damage` with the chosen byte. "sb" = hits until the shield is gone.\n')
    out.append('| Weapon | CE hits (sb) | CE range | Engine byte | Engine hits (sb) | CE body dmg/hit | Engine path |')
    out.append('| --- | --- | --- | --- | --- | --- | --- |')
    for r in rows:
        ok = '' if r['ce'][0] == r['eng'][0] else ' **!=**'
        nom = r['nominal'] if isinstance(r['nominal'], str) else f"{r['nominal']:.4g}"
        rng = f"{r['rng'][0]}-{r['rng'][1]}" if r['rng'][0] != r['rng'][1] else f"{r['rng'][0]}"
        edg = ' *' if r['edge'] else ''
        out.append(f"| {r['name']} | {fmt_htk(r['ce'][0])}{edg} ({fmt_htk(r['ce'][1])}) | {rng} | {r['d']} | "
                   f"{fmt_htk(r['eng'][0])} ({fmt_htk(r['eng'][1])}){ok} | {nom} | {r['how']} |")
    out.append('')
    out.append('Headshots (all hits to the head):\n')
    out.append('| Weapon | CE | Engine, current rule (shieldless + centred) | Engine, HS_RULE_BREAK |')
    out.append('| --- | --- | --- | --- |')
    for r in rows:
        if r['hs']:
            out.append(f"| {r['name']} | {fmt_htk(r['hs'][0])} | {fmt_htk(r['hs'][1])} | {fmt_htk(r['hs'][2])} |")
    out.append('')
    out.append(DOC_TAIL)
    DOC.write_text('\n'.join(out) + '\n', encoding='utf-8', newline='\n')


DOC_HEAD = """# Weapon stats: Halo CE multiplayer -> HaloCE-NES

Generated by `python -I tools/assets/extract_weapon_stats.py` (extraction ->
`build/work/weapon_stats.json`, then `tools/assets/weapon_stats_convert.py` ->
`src/gen/weapon_stats.inc` and this file). Do not edit by hand; edit the converter.
Retail-derived numbers: private, like everything else in `src/gen/`.

The `.inc` uses the same table names and orders as `src/game/logic.s` (`wp_*`, weapon ids
0-9) and `src/game/proj.s` (`pr_*`, projectile types 0-8), as `.define` lists, so the engine
owner can write e.g. `wp_mag: .byte WS_MAG`. Nothing in the engine was changed.

## How the numbers were read

- Caches: the user's Xbox v5 multiplayer maps
  (`Halo64-PC-Expansion/source/build/xbox/disc/maps/`), opened read-only through
  `tools/assets/halo_load.py` (bounded inflation in `halo_ref/xboxmap.py`). Every field is
  located by name from Invader's HEK tag definitions (`weapon.json`, `projectile.json`,
  `damage_effect.json`, `model_collision_geometry.json`, `globals.json`, `equipment.json`,
  `item_collection.json`, `model_animations.json`, ...), no hard-coded offsets.
- Which tag: the one the map's netgame item collection places
  (`item collections\\single weapons\\<weapon>`), Battle Creek first. Flamethrower and Fuel
  Rod Gun are PC multiplayer weapons: read from Danger Canyon (a PC map converted to the
  Xbox cache layout; the fuel rod is `weapons\\plasma_cannon\\plasma_cannon`). The same tag
  in every other cache is compared; differences are listed below.
- Cache units: projectile initial/final/minimum velocity are stored per tick (Invader
  `Projectile::pre_compile` multiplies by 1/30); converted back to wu/s. The unit's grenade
  velocity stays wu/s (`units.c` divides by `TICKS_PER_SECOND` when throwing). The collision
  model's `shield recharge rate` is the cache-only per-tick value (`1/(30*recharge time)`).
- Explosion damage is not on the projectile: it is the `jpt!` part of the projectile's
  detonation `effe` (and `super detonation` for the needler), which the extractor follows.

## Gameplay validation model

- `objects/damage.c object_cause_damage`: damage = `((1-scale)*damage_minimum +
  random(lower,upper)*scale) * multiplier`; area damage (explosions, melee) uses the
  collision model's *indirect damage material*; `lethal to the unsuspecting` (melee) kills
  outright when `units.c unit_unsuspecting` (victim's looking vector points away, dot > 0).
- `objects/damage.c object_damage_shield`: shield takes the whole hit times the jpt!'s
  material modifier for the shield material (`cyborg energy shield`); if that exceeds what
  is left (or the side effect is `emp`) the shield drops to 0 and the *excess, in shield-
  scaled points*, continues to the body.
- `objects/damage.c object_damage_body`: body takes `total * material body multiplier *
  jpt! cyborg armor modifier`; on a `head` material a `can cause headshots` hit sets body
  vitality to 0 (instant kill) and a `can cause multiplayer headshots` hit does x2. A hit
  that the shield fully absorbs reaches the body with 0 damage, so headshots only count
  once the shot gets through. Death is body vitality **< 0** (the engine kills at <= 0).
- `objects/damage.c area_of_effect_cause_damage_to_object`: scale = 1 inside the falloff
  radius (jpt! radius lower bound), linear to 0 at the cutoff radius (upper bound), so at
  the edge the damage tends to the jpt!'s `damage lower bound`.
- `objects/damage.c object_damage_update`: shield stun ticks = coll stun time * 30, then
  recharge by `shield recharge rate` per tick; overshield charges +1/30 per tick up to 3.0
  and then bleeds 1/1350 (0.00074074) per tick down to 1.0. Body never regenerates.
- `items/projectiles.c projectile_collision`: impact damage scale = (speed - final
  velocity) / (initial - final), i.e. full while the projectile is still at its initial
  speed (inside the near air-damage range) and the jpt! minimum once it has slowed to the
  final speed. Needler: `MAXIMUM_COMBINING_PROJECTILES = 6`, more than 6 needles attached
  to a biped supercombine (`projectile_detonate`).
- `items/weapons.c weapon_trigger_can_fire_again`: ticks between shots = 30 / rate of fire
  (interpolated from the initial to the final rate by the trigger's spin-up); rate 0 =
  no limit. `weapon_trigger_fire`: heat += heat generated per round, battery `age` +=
  age generated per round; `weapon_update`: heat -= heat loss per second / 30, the weapon
  stays overheated until heat < heat recovery threshold. `weapon_get_first_person_animation_time`:
  reloads last as long as the first-person reload animation (the magazine's `reload time`
  field is not used). Plasma pistol: trigger 1 charges for `charging time`, a release before
  that fires a normal bolt, a full charge fires trigger 2 (overcharged bolt, heat 1.0).
- `units.c unit_cause_player_melee_damage`: melee uses the held weapon's `player melee
  damage`, scale = forward speed / run speed (0..1), 1.5 after 15 airborne ticks; rays
  of length ~0.8 wu from the head marker.
- `game/game_engine.c game_engine_postspawn_player_update`: multiplayer spawn grenades =
  globals maximum count (4) frags with 1-4 players, 2 with 5-8, 1 with 9+, no plasmas with
  generic starting equipment. `game/players.c player_handle_powerup_equipment`: powerup
  duration = powerup time * 30; overshield -> `object_double_charge_shield`, health ->
  `object_restore_body`.
- `items/weapons.c weapon_new`: a new weapon has min(total initial, loaded max) loaded and
  the rest in reserve.
"""

DOC_TAIL = """## Conversions

- **Damage** (`WS_DMG`, `PS_DMG`, `PS_SPLASH`, `WS_MELEE`, needle/supercombine): CE and the
  engine both use 75 shield + 75 health, so the CE number is kept where the engine's damage
  model reproduces CE's hits-to-kill. Where CE's separate shield/health multipliers or the
  engine's DF_PLASMA (+50 % to shields) change the count, the byte is re-solved: same
  hits-to-kill first, then same hits-to-strip-shields, then nearest to the CE health damage
  per hit. Rows marked **!=** in the table above are where no byte matches both
  (the engine's single damage byte cannot express the CE split); the shield/health tables
  `WS_DMG_SH` / `WS_DMG_HP` give the exact CE per-hit numbers for an engine that wants two
  multipliers instead of DF_PLASMA.
- **Shotgun**: all 15 pellets in one hitscan byte (close range, all pellets on target).
  CE falloff is by distance travelled: full damage inside `SHG_NEAR_R8`, the jpt! minimum
  beyond `SHG_FAR_R8` (1/8 wu; the engine halves at 4 and 8 cells today); `SHG_FAR_DMG`
  is the byte for a full pellet hit at minimum damage.
- **Splash**: `PS_RAD` = cutoff radius, `PS_FALLOFF` = full-damage radius (both 1/8 wu, the
  engine's unit), `PS_SPLASH_MIN` = CE damage just inside the cutoff. The engine does full
  damage inside half the radius and half beyond; the byte is solved for a direct hit.
- **Rate of fire**: `WS_DELAY` = ceil(30 / maximum (final) rate of fire). Plasma pistol has
  rate 0 in CE (as fast as you tap); `WS_DELAY` keeps the engine's 4 for it.
- **Battery**: energy weapons keep `WS_MAG` = 100 (%), `WS_DRAIN` = age per shot in %,
  minimum 1; `WS_DRAIN10` has tenths of a % (plasma pistol 0.2 %/shot = 500 shots per
  battery, plasma rifle 0.5 % = 200, fuel rod 3.6 % = ~28, overcharge `CHG_DRAIN` 11 %).
  The PC fuel rod gun is a battery weapon (no magazine).
- **Reserve**: CE assault rifle and flamethrower carry 600 in reserve; capped to whole
  magazines that fit a byte (240 / 200).
- **Speeds**: `WS_SPD` = 4 * v0 / 2.25 (run speed), because the engine's projectile speed is
  `map_speed * mult / 8` in 1/128 cell per tick and `map_speed` is the run speed in 1/256
  cell per tick. The engine clamps the product at 127 (about one cell per tick), so fast
  bolts (plasma rifle 50 wu/s = mult 89) saturate on maps with large `map_speed`. Hitscan
  weapons (AR, pistol, sniper, shotgun: CE bullets fly 300-1000 wu/s) stay hitscan.
- **Life**: time to cover the projectile's maximum range with its speed profile, or its
  detonation timer when that starts at once (flame 1.3 s); 255 = no CE range limit
  (plasma rifle, fuel rod) or more than 8.5 s (rocket, 128 wu).
- **Cone**: 32 * tan(autoaim angle + half the maximum error angle) (the engine's lateral
  tolerance is depth*cone/32). Only hitscan weapons use it.
- **Reload**: frames of the first-person `reload while empty` animation (= ticks; the CE
  tag's reload time is unused). Shotgun: `shotgun enter` + 12 shells x per-shell animation
  (the engine reloads the whole tube at once).
- **Heat**: % of the overheated threshold (1.0 for all); `WS_COOL16` = heat loss per tick
  x16; `WS_VENT` = ticks from overheated until heat < recovery threshold.

## Headshots, melee, special rules

- `WS_HEADSHOT`: pistol and sniper bullets `can cause headshots` (kill), plasma rifle bolts
  `can cause multiplayer headshots` (x2 to health). CE checks the head only for the part of
  a hit that gets past the shield, so a sniper headshot (101 > 75) kills through full
  shields and the pistol's 3rd shot kills on the head (the shield is at 25/75 and float
  rounding leaves a sliver of excess). `HS_RULE_BREAK` proposes the same rule for the
  engine (kill when the shot's damage reaches health), replacing "shieldless before the
  shot", which costs the pistol one shot.
- Melee: per weapon `player melee damage` x cyborg modifier (1.4 for most), scale 1 when
  moving at run speed, the jpt! minimum when standing (`WS_MELEE_STAND`); flamethrower
  melee is 60-80 x1.0. Assassination (`lethal to the unsuspecting`): any hit while the
  victim faces away (half-space, `MELEE_BACK_HALF` = +-64/256 turn).
- Overcharged plasma pistol (`emp`): strips all shields; only damage above the remaining
  shield reaches health (x0.6). On a full shield it does no health damage at all; the
  engine's DF_DRAIN path applies `PS_DMG CHG` to health every time, so the byte is solved
  for hits-to-kill (3 overcharges, CE: strip + 2 x 42).
- Plasma grenade: explosion is `emp` too; a stuck grenade adds its `attached` damage (120,
  emp) before the explosion. The engine applies only the splash to a stuck victim; with
  the CE byte (120) that no longer kills, so `PGREN_ATTACH_DMG` should be applied first
  (DF_DRAIN) when `p_tgt` is set.
- Needler: CE needles hurt when they detonate (0.75 s after sticking, `NEEDLE_FUSE`); the
  7th attached needle supercombines (60, emp, radius 1 wu). Timing is simplified to "each
  needle hits on contact, the 7th adds the supercombine".
- Flamethrower: each CE trigger shot fires 2 flames (impact + 0.4 wu explosion each); one
  engine flame stands for one CE shot. The engine's flame passes through and can hit on
  several ticks; CE flames hit once (then detonate), so the engine should remove the flame
  on contact for these numbers to hold. `flaming death` burn damage is not modelled.

## Assumptions and caveats

- Close range = damage scale 1 (inside every projectile's near air-damage range), all
  pellets/flames on target, body (not head/legs: legs take x0.8), mean of the random range.
- CE difficulty/AI damage scaling, friendly-fire resistance and vehicle pass-through are
  not applied (multiplayer, enemy hits).
- PC maps differ from the Xbox tags in a few fields (listed under Sources): mainly trigger
  flags (`projectile is client side only`, netcode) and, for the plasma pistol overcharge,
  final velocity / guided angular velocity; Xbox values are used.
- Grenade fuses are approximations of CE's projectile timers (frag: arming time 1.5 s,
  timer 0.5 s after landing; plasma: 2 s once at rest or stuck); the engine has no "at rest".
- Not read / not applicable: the overshield's `powerup time` (60 s) only gates the pickup;
  the scenario's `player starting profile` block is empty in the MP caches (the loadout
  comes from the unit's weapons block + game_engine.c); vehicles, the oddball/flag melee
  and the gravity rifle are not covered.
"""


def main(d):
    T, C, rows, notes = convert(d)
    write_inc(T, C, d)
    write_doc(T, C, rows, d)
    print('wrote', INC.relative_to(ROOT), 'and', DOC.relative_to(ROOT))
