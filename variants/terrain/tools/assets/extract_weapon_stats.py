"""Extract the real Halo CE multiplayer weapon / grenade / melee / equipment / Spartan
numbers from the user's own Xbox v5 caches (read-only) into build/work/weapon_stats.json.

    python -I tools/assets/extract_weapon_stats.py [--no-extract] [--dump GROUP TAGNAME MAP]

After writing the JSON it runs tools/assets/weapon_stats_convert.py, which turns it into
src/gen/weapon_stats.inc and docs/WEAPON-STATS.md (--no-extract: convert the existing JSON
without opening the caches).

Inputs (never modified): Halo64-PC-Expansion/source/build/xbox/disc/maps/*.map, opened
through halo_load.Cache (bounded inflation, see halo_ref/xboxmap.py). Tag layouts are
Invader's HEK JSON definitions (read in place, GPL-3, never copied); every field is read
by its Invader name, so no offset is hard-coded here.

Which tag is "the" multiplayer weapon: the one the map's netgame item collections
(`itmc` "item collections\\single weapons\\...") place, looked up in SOURCE_MAPS order
(Xbox Battle Creek first; Danger Canyon -- a PC map converted to the Xbox cache layout --
for the Flamethrower and Fuel Rod Gun, which the Xbox maps don't place). The same tag in
every other cache is compared and any difference is listed under "variants".

Cache values are stored the way the game uses them at run time: projectile velocities
in world units per TICK (Invader pre_compile multiplies by 1/30; we multiply back by 30
and keep the raw value too), collision-model `shield recharge rate` per tick. Everything
else is in tag units (seconds, world units, radians for angles, 0..1 fractions).

The output is deterministic (sorted keys, floats rounded to 6 significant digits).
src/gen/weapon_stats.inc + docs/WEAPON-STATS.md are produced from it by
tools/assets/weapon_stats_convert.py (run automatically at the end).
"""
import json
import math
import struct
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import halo_load as H  # noqa: E402

ROOT = H.ROOT
OUT = ROOT / 'build/work/weapon_stats.json'
TICKS = 30.0

# lookup order: Xbox MP maps first (Battle Creek = the reference), then the PC map
XBOX_MAPS = ['beavercreek', 'sidewinder', 'damnation', 'ratrace', 'prisoner', 'hangemhigh',
             'chillout', 'carousel', 'boardingaction', 'putput', 'bloodgulch', 'wizard', 'longest']
PC_MAPS = ['dangercanyon', 'deathisland', 'gephyrophobia', 'icefields', 'infinity', 'timberland']
SOURCE_MAPS = XBOX_MAPS + PC_MAPS

# engine weapon ids (docs/CONTRACTS.md) -> item collection name(s)
WEAPONS = [
    ('assault_rifle', ['item collections\\single weapons\\assault rifle']),
    ('pistol', ['item collections\\single weapons\\pistol']),
    ('sniper_rifle', ['item collections\\single weapons\\sniper rifle']),
    ('rocket_launcher', ['item collections\\single weapons\\rocket launcher']),
    ('shotgun', ['item collections\\single weapons\\shotgun']),
    ('plasma_pistol', ['item collections\\single weapons\\plasma pistol']),
    ('plasma_rifle', ['item collections\\single weapons\\plasma rifle']),
    ('needler', ['item collections\\single weapons\\needler']),
    ('flamethrower', ['item collections\\single weapons\\flame thrower',
                      'item collections\\single weapons\\flamethrower']),
    ('fuel_rod', ['item collections\\single weapons\\plasma_cannon',
                  'item collections\\single weapons\\fuel rod']),
]
# PC-only multiplayer weapons: take the PC multiplayer tag (Danger Canyon) even where an Xbox
# cache carries an older/campaign copy (carousel has an unused flamethrower collection)
PC_FIRST = ('flamethrower', 'fuel_rod')
EQUIPMENT = [
    ('overshield', 'powerups\\over shield'),
    ('active_camo', 'powerups\\active camouflage'),
    ('health_pack', 'powerups\\health pack'),
]
SPARTAN = 'characters\\cyborg_mp\\cyborg_mp'
# first-person weapon animation slots (first-person weapon animation contract)
FP_ANIMS = {2: 'primary fire', 7: 'reload while empty', 8: 'reload while full', 9: 'overheated',
            10: 'ready', 13: 'melee', 16: 'throw grenade', 23: 'shotgun enter',
            24: 'shotgun exit empty', 25: 'shotgun exit full', 26: 'overheated exit'}


def num(v):
    """deterministic float formatting"""
    if isinstance(v, float):
        if v != v or v in (math.inf, -math.inf):
            return str(v)
        return float(f'{v:.6g}')
    return v


class Reader:
    """Invader-definition driven struct reader over one cache."""

    def __init__(self, cache):
        self.c = cache
        self.d = cache.defs
        self.m = cache.cache

    def tagname(self, datum):
        t = self.m.tag(datum)
        return None if t is None else f'{t.group_name}:{t.name}'

    def struct(self, addr, name, depth=0, follow=True):
        out = {}
        for off, f in self.d.fields(name):
            if f.kind == 'pad' or not f.name:
                continue
            a = addr + off
            raw = f.raw
            t = f.type
            if f.kind == 'TagDependency':
                datum = struct.unpack('<I', self.m.read(a + 12, 4))[0]
                out[f.name] = self.tagname(datum)
            elif f.kind == 'TagReflexive':
                count, ptr = struct.unpack('<iI', self.m.read(a, 8))
                if not follow or depth > 3 or count <= 0 or count > 64:
                    out[f.name] = {'count': count}
                    continue
                size = self.d.size(f.struct)
                out[f.name] = [self.struct(ptr + i * size, f.struct, depth + 1)
                               for i in range(count)]
            elif f.kind == 'TagDataOffset':
                continue
            elif f.kind == 'struct':
                if f.count == 1:
                    out[f.name] = self.struct(a, f.struct, depth + 1, follow)
            else:
                n = f.count
                if t in ('float', 'Angle', 'Fraction'):
                    v = struct.unpack(f'<{n}f', self.m.read(a, 4 * n))
                    v = [num(x) for x in v]
                elif t in ('int16',) or t in self.d.enums:
                    v = list(struct.unpack(f'<{n}h', self.m.read(a, 2 * n)))
                    if t in self.d.enums:
                        opts = self.d.enums[t]['options']
                        v = [opts[x] if 0 <= x < len(opts) else x for x in v]
                elif t in ('uint16', 'Index'):
                    v = list(struct.unpack(f'<{n}H', self.m.read(a, 2 * n)))
                elif t in ('int32',):
                    v = list(struct.unpack(f'<{n}i', self.m.read(a, 4 * n)))
                elif t in ('uint32', 'TagID', 'Pointer'):
                    v = list(struct.unpack(f'<{n}I', self.m.read(a, 4 * n)))
                elif t in ('int8',):
                    v = list(struct.unpack(f'<{n}b', self.m.read(a, n)))
                elif t in ('uint8',):
                    v = list(struct.unpack(f'<{n}B', self.m.read(a, n)))
                elif t in self.d.bitfields:
                    w = self.d.bitfields[t]['width'] // 8
                    fmt = {1: 'B', 2: 'H', 4: 'I'}[w]
                    bits = struct.unpack('<' + fmt, self.m.read(a, w))[0]
                    names = self.d.bitfields[t]['fields']
                    v = [[names[i] for i in range(len(names)) if bits >> i & 1]]
                elif t == 'TagString':
                    v = [self.m.read(a, 32).split(b'\0')[0].decode('latin-1')]
                else:
                    sz = f.size // 4
                    if f.size % 4 == 0 and sz:
                        v = [num(x) for x in struct.unpack(f'<{sz * n}f', self.m.read(a, f.size * n))]
                        v = [v]
                    else:
                        continue
                if raw.get('bounds') and len(v) == 2:
                    out[f.name] = v
                else:
                    out[f.name] = v[0] if len(v) == 1 else v
        return out

    def tag(self, group, name, root=None):
        t = self.c.tag(group, name)
        if t is None:
            return None
        root = root or self.d.fourcc_struct(t.group)
        return self.struct(t.address, root)


# ----------------------------------------------------------------- per-kind trims

WEAP_KEEP = ['weapon flags', 'label', 'secondary trigger mode', 'maximum alternate shots loaded',
             'ready time', 'heat recovery threshold', 'overheated threshold',
             'heat detonation threshold', 'heat detonation fraction', 'heat loss rate',
             'player melee damage', 'player melee response', 'zoom levels',
             'zoom magnification range', 'autoaim angle', 'autoaim range', 'magnetism angle',
             'magnetism range', 'deviation angle', 'movement penalized', 'forward movement penalty',
             'sideways movement penalty', 'age heat recovery penalty', 'age rate of fire penalty',
             'age misfire start', 'age misfire chance', 'active camo ding',
             'active camo regrowth rate', 'weapon type', 'magazines', 'triggers', 'item flags',
             'detonation delay']
TRIG_KEEP = ['flags', 'maximum rate of fire', 'acceleration time', 'deceleration time',
             'blurred rate of fire', 'magazine', 'rounds per shot', 'minimum rounds loaded',
             'error', 'error acceleration time', 'error deceleration time', 'charging time',
             'charged time', 'overcharged action', 'spew time', 'distribution function',
             'projectiles per shot', 'distribution angle', 'minimum error', 'error angle',
             'projectile', 'heat generated per round', 'age generated per round', 'overload time',
             'firing effects']
MAG_KEEP = ['flags', 'rounds recharged', 'rounds total initial', 'rounds reserved maximum',
            'rounds loaded maximum', 'reload time', 'rounds reloaded', 'chamber time',
            'magazine objects']
PROJ_KEEP = ['projectile flags', 'detonation timer starts', 'collision radius', 'arming time',
             'danger radius', 'effect', 'timer', 'minimum velocity', 'maximum range',
             'air gravity scale', 'air damage range', 'initial velocity', 'final velocity',
             'guided angular velocity', 'attached detonation damage', 'impact damage',
             'super detonation', 'detonation started']
JPT_KEEP = ['radius', 'cutoff scale', 'flags', 'damage side effect', 'damage category',
            'damage flags', 'damage aoe core radius', 'damage lower bound', 'damage upper bound',
            'damage vehicle passthrough penalty', 'damage active camouflage damage',
            'damage stun', 'damage maximum stun', 'damage stun time',
            'cyborg armor', 'cyborg energy shield', 'human armor', 'human skin',
            'elite energy shield', 'elite']
COLL_KEEP = ['flags', 'indirect damage material', 'maximum body vitality', 'body system shock',
             'friendly damage resistance', 'body damaged threshold', 'body destroyed threshold',
             'maximum shield vitality', 'shield material type', 'shield failure function',
             'shield failure threshold', 'failing shield leak fraction', 'minimum stun damage',
             'stun time', 'recharge time', 'shield damaged threshold', 'shield recharge rate',
             'materials', 'regions']


def lst(x):
    """a read reflexive: list of element dicts, or [] when empty/unfollowed"""
    return x if isinstance(x, list) else []


def keep(d, names):
    return {k: d[k] for k in names if k in d}


def _ref_name(ref):
    return ref.split(':', 1)[1] if ref else None


class Extractor:
    def __init__(self):
        self.caches = {}
        self.readers = {}

    def reader(self, m):
        if m not in self.readers:
            path = H.XBOX_MAPS / (m + '.map')
            if not path.exists():
                return None
            self.readers[m] = Reader(H.Cache(m))
        return self.readers[m]

    # ---- low level tag readers (trimmed, units annotated)
    def jpt(self, r, name):
        if not name:
            return None
        d = r.tag('jpt!', name)
        if d is None:
            return None
        out = keep(d, JPT_KEEP)
        out['_tag'] = name
        return out

    def proj(self, r, name, depth=0):
        d = r.tag('proj', name)
        if d is None:
            return None
        out = keep(d, PROJ_KEEP)
        for k in ('minimum velocity', 'initial velocity', 'final velocity'):
            if k in out:
                out[k + ' (cache, wu/tick)'] = out[k]
                out[k] = num(out[k] * TICKS)            # world units per second
        out['_tag'] = name
        for k in ('impact damage', 'attached detonation damage'):
            if out.get(k):
                out[k + ' jpt'] = self.jpt(r, _ref_name(out[k]))
        # explosion damage lives in the detonation effect's damage-effect events
        out['detonation damages'] = self.effect_damages(r, _ref_name(out.get('effect')))
        if out.get('super detonation'):
            out['super detonation damages'] = self.effect_damages(r, _ref_name(out['super detonation']))
        return out

    def effect_damages(self, r, effect_name):
        """jpt! tags spawned by an effect's events (explosions); followed one level into
        child effects."""
        if not effect_name:
            return []
        d = r.tag('effe', effect_name)
        if d is None:
            return []
        found = []
        for ev in lst(d.get('events')):
            for p in lst(ev.get('parts')):
                ref = p.get('type')
                if ref and ref.startswith('jpt!:'):
                    j = self.jpt(r, _ref_name(ref))
                    if j and j not in found:
                        found.append(j)
        return found

    def weapon(self, r, name):
        d = r.tag('weap', name)
        out = keep(d, WEAP_KEEP)
        out['_tag'] = name
        out['magazines'] = [keep(m, MAG_KEEP) for m in lst(d.get('magazines'))]
        trigs = []
        for t in lst(d.get('triggers')):
            tt = keep(t, TRIG_KEEP)
            tt['firing effects'] = [
                {k: fe.get(k) for k in ('shot count lower bound', 'shot count upper bound',
                                        'firing damage')} for fe in lst(t.get('firing effects'))]
            if tt.get('projectile'):
                tt['projectile data'] = self.proj(r, _ref_name(tt['projectile']))
            trigs.append(tt)
        out['triggers'] = trigs
        out['player melee damage jpt'] = self.jpt(r, _ref_name(d.get('player melee damage')))
        out['first person animations'] = d.get('first person animations')
        out['first person animation frames'] = self.fp_frames(r, _ref_name(d.get('first person animations')))
        return out

    def fp_frames(self, r, antr):
        """frame counts (30 fps) of the first-person weapon animations the game times
        weapon states by (weapons.c weapon_get_first_person_animation_time: a reload lasts
        the 'reload while empty/full' animation; the tag's magazine 'reload time' is unused)"""
        if not antr:
            return None
        t = r.c.tag('antr', antr)
        if t is None:
            return None
        f = {fl.name: o for o, fl in r.d.fields('ModelAnimations')}
        fpc, fpp = struct.unpack('<iI', r.m.read(t.address + f['first person weapons'], 8))
        ac, ap = struct.unpack('<iI', r.m.read(t.address + f['animations'], 8))
        if fpc < 1:
            return None
        fw = {fl.name: o for o, fl in r.d.fields('ModelAnimationsAnimationGraphFirstPersonWeaponAnimations')}
        ic, ip = struct.unpack('<iI', r.m.read(fpp + fw['animations'], 8))
        idx = struct.unpack(f'<{ic}h', r.m.read(ip, 2 * ic)) if ic > 0 else ()
        af = {fl.name: o for o, fl in r.d.fields('ModelAnimationsAnimation')}
        asz = r.d.size('ModelAnimationsAnimation')
        out = {}
        for slot, name in FP_ANIMS.items():
            if slot < len(idx) and 0 <= idx[slot] < ac:
                a = ap + idx[slot] * asz
                frames = struct.unpack('<H', r.m.read(a + af['frame count'], 2))[0]
                key = struct.unpack('<H', r.m.read(a + af['key frame index'], 2))[0]
                nm = r.m.read(a + af['name'], 32).split(b'\0')[0].decode('latin-1')
                out[name] = {'frames': frames, 'key frame': key, 'animation': nm}
        return out

    def itmc_items(self, r, name):
        d = r.tag('itmc', name)
        if d is None:
            return None
        return [_ref_name(p.get('item')) for p in lst(d.get('permutations'))]

    # ---- top level
    def find_weapon(self, key, collections):
        order = PC_MAPS + XBOX_MAPS if key in PC_FIRST else SOURCE_MAPS
        for m in order:
            r = self.reader(m)
            if r is None:
                continue
            for c in collections:
                items = self.itmc_items(r, c)
                if items:
                    return m, c, items[0]
        return None, None, None

    def run(self):
        out = {'_about': {
            'generator': 'tools/assets/extract_weapon_stats.py',
            'units': 'tag units: seconds, world units (wu), radians, fractions 0..1; '
                     'projectile velocities converted from cache wu/tick to wu/s (x30), '
                     'raw cache value kept as "... (cache, wu/tick)"; '
                     'coll "shield recharge rate" is the cache per-tick value',
            'source_order': SOURCE_MAPS,
        }}
        weapons = {}
        for key, colls in WEAPONS:
            m, c, wname = self.find_weapon(key, colls)
            if wname is None:
                weapons[key] = {'_missing': colls}
                continue
            r = self.reader(m)
            w = self.weapon(r, wname)
            w['_map'], w['_item_collection'] = m, c
            w['variants'] = self.variants('weap', wname, w, lambda rr: self.weapon(rr, wname), m)
            weapons[key] = w
        out['weapons'] = weapons

        # globals: grenades, player info, MP unit
        r = self.reader('beavercreek')
        g = r.tag('matg', 'globals\\globals')
        gren = []
        for gg in lst(g.get('grenades')):
            e = dict(gg)
            pr = _ref_name(gg.get('projectile'))
            e['projectile data'] = self.proj(r, pr) if pr else None
            gren.append(e)
        out['grenades'] = gren
        pinfo = (lst(g.get('player information')) or [{}])[0]
        out['player_information'] = {k: v for k, v in pinfo.items()
                                     if not isinstance(v, (list, dict)) or k in ('grenade origin',)}
        mp = (lst(g.get('multiplayer information')) or [{}])[0]
        out['multiplayer_information'] = {'unit': mp.get('unit'), 'flag': mp.get('flag'),
                                          'ball': mp.get('ball')}
        out['_globals_map'] = 'beavercreek'

        # equipment
        eq = {}
        for key, name in EQUIPMENT:
            d = r.tag('eqip', name)
            if d is None:
                continue
            eq[key] = {k: d.get(k) for k in ('powerup type', 'grenade type', 'powerup time',
                                              'item flags', 'detonation delay')}
            eq[key]['_tag'] = name
        for key, name in (('frag_grenade_pickup', 'weapons\\frag grenade\\frag grenade'),
                          ('plasma_grenade_pickup', 'weapons\\plasma grenade\\plasma grenade')):
            d = r.tag('eqip', name)
            if d is not None:
                eq[key] = {k: d.get(k) for k in ('powerup type', 'grenade type', 'powerup time')}
                eq[key]['_tag'] = name
        out['equipment'] = eq
        # netgame item collections: default respawn of the powerups
        itmc = {}
        for name in ('item collections\\powerups\\powerup super shield',
                     'item collections\\powerups\\powerup invisibility',
                     'item collections\\powerups\\powerup health pack',
                     'item collections\\single weapons\\frag grenades',
                     'item collections\\single weapons\\plasma grenades'):
            d = r.tag('itmc', name)
            if d is not None:
                itmc[name] = {'default spawn time': d.get('default spawn time'),
                              'items': [_ref_name(p.get('item')) for p in lst(d.get('permutations'))],
                              'weights': [p.get('weight') for p in lst(d.get('permutations'))]}
        out['item_collections'] = itmc

        # Spartan (MP cyborg)
        unit_name = _ref_name(mp.get('unit')) or SPARTAN
        b = r.tag('bipd', unit_name)
        coll_name = _ref_name(b.get('collision model'))
        coll = keep(r.tag('coll', coll_name), COLL_KEEP)
        coll['_tag'] = coll_name
        out['spartan'] = {
            '_tag': unit_name,
            'melee damage': b.get('melee damage'),
            'melee damage jpt': self.jpt(r, _ref_name(b.get('melee damage'))),
            # unit grenade velocity stays wu/s in the cache (units.c divides by
            # TICKS_PER_SECOND when throwing; Invader converts only the actor_variant one)
            'grenade velocity': b.get('grenade velocity'),
            'grenade type': b.get('grenade type'), 'grenade count': b.get('grenade count'),
            'max velocity': b.get('max velocity'), 'collision radius': b.get('collision radius'),
            'standing collision height': b.get('standing collision height'),
            'jump velocity': b.get('jump velocity'),
            'weapons': [_ref_name(w.get('weapon')) for w in lst(b.get('weapons'))],
            'collision model': coll,
        }
        # MP loadout = the MP unit's weapons block (above) + game_engine.c grenades; the
        # scenario's player starting profiles are recorded for completeness (empty in MP)
        out['starting_profiles'] = self.starting_profiles(r)
        return out

    def starting_profiles(self, r):
        """scenario 'player starting profile' block (read alone, not the whole scenario)"""
        sc = r.c.cache.scenario
        off = {f.name: (o, f) for o, f in r.d.fields('Scenario')}['player starting profile'][0]
        count, ptr = struct.unpack('<iI', r.m.read(sc.address + off, 8))
        size = r.d.size('ScenarioPlayerStartingProfile')
        res = []
        for i in range(max(0, min(count, 16))):
            p = r.struct(ptr + i * size, 'ScenarioPlayerStartingProfile')
            res.append({k: (_ref_name(v) if isinstance(v, str) and ':' in v else v)
                        for k, v in p.items()})
        return res

    def variants(self, group, name, ref, build, ref_map):
        """compare the same tag across all caches; return {map: [differing keys]}"""
        diffs = {}
        base = json.dumps(_strip(ref), sort_keys=True)
        for m in SOURCE_MAPS:
            if m == ref_map:
                continue
            r = self.reader(m)
            if r is None or r.c.tag(group, name) is None:
                continue
            other = build(r)
            if json.dumps(_strip(other), sort_keys=True) != base:
                diffs[m] = sorted(_diffkeys(_strip(ref), _strip(other)))
        return diffs


def _strip(d):
    if isinstance(d, dict):
        return {k: _strip(v) for k, v in d.items() if not k.startswith('_') and k != 'variants'}
    if isinstance(d, list):
        return [_strip(v) for v in d]
    return d


def _diffkeys(a, b, prefix=''):
    out = []
    if isinstance(a, dict) and isinstance(b, dict):
        for k in sorted(set(a) | set(b)):
            out += _diffkeys(a.get(k), b.get(k), f'{prefix}{k}.')
    elif isinstance(a, list) and isinstance(b, list) and len(a) == len(b):
        for i, (x, y) in enumerate(zip(a, b)):
            out += _diffkeys(x, y, f'{prefix}{i}.')
    elif a != b:
        out.append(prefix.rstrip('.'))
    return out


def main():
    if '--dump' in sys.argv:
        i = sys.argv.index('--dump')
        group, name, m = sys.argv[i + 1:i + 4]
        r = Reader(H.Cache(m))
        print(json.dumps(r.tag(group, name), indent=1))
        return
    if '--no-extract' not in sys.argv:
        data = Extractor().run()
        OUT.parent.mkdir(parents=True, exist_ok=True)
        OUT.write_text(json.dumps(data, indent=1, sort_keys=True) + '\n', encoding='utf-8')
        print('wrote', OUT.relative_to(ROOT))
    # conversion to engine units (pure function of the JSON above)
    import weapon_stats_convert
    weapon_stats_convert.main(json.loads(OUT.read_text(encoding='utf-8')))


if __name__ == '__main__':
    main()
