"""Extract the Halo CE sounds the NES audio pipeline needs, privately.

Run with `python -I tools/assets/extract_sounds.py` (isolated mode: the retail
caches are only read). Output: private/audio-src/*.wav (16-bit mono PCM at the
tag's native rate) + private/audio-src/manifest.json. Everything here is
retail-derived and must not be published.

Provenance:
- `ext/xboxmap.py` is a verbatim copy of the CC0 reader
  Halo64-PC-Expansion/upstream-20261016-v030/main-45a76cd/tools/n64/xboxmap.py
  (sha256 2c45a927aa5003782fbbdcd8db72e6b1c7b249c192135b3802b38f8202717def).
- The Xbox IMA-ADPCM decoder and the snd! walk are adapted from
  HaloSNES-SuperFX/tools/extract_presentation.py (same owner).
- Tag field offsets below were computed with the CC0 `tagdefs.py` over the
  Invader HEK definitions (sound.json) and are hard-coded so that no
  third-party definition files are needed at build time.
- The title music WAVs and the multiplayer announcer WAVs were already decoded
  by HaloSNES-SuperFX (private/presentation, private/announcer) with the same
  decoder; they are copied (not re-decoded) and their hashes recorded.
"""
import hashlib
import json
import shutil
import struct
import sys
import wave
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE / 'ext'))
import xboxmap  # noqa: E402

xboxmap.MAX_MAP_BYTES = 192 << 20
xboxmap.MAX_MAP_FILE_BYTES = 65 << 20

PROJECTS = ROOT.parent
XBOX_MAPS = PROJECTS / 'Halo64-PC-Expansion/source/build/xbox/disc/maps'
SNES_PRIVATE = PROJECTS / 'HaloSNES-SuperFX/private'
OUT = ROOT / 'private/audio-src'

# Sound (164 bytes), SoundPitchRange (72), SoundPermutation (124)
SND_RATE, SND_CHANNELS, SND_FORMAT, SND_PITCH_RANGES = 6, 108, 110, 152
PR_SIZE, PR_ACTUAL, PR_PERMS = 72, 44, 60
PERM_SIZE, PERM_FORMAT, PERM_NEXT, PERM_SAMPLES = 124, 40, 42, 64

INDEX = (-1, -1, -1, -1, 2, 4, 6, 8)
STEP = (7, 8, 9, 10, 11, 12, 13, 14, 16, 17, 19, 21, 23, 25, 28, 31, 34, 37, 41, 45, 50, 55,
        60, 66, 73, 80, 88, 97, 107, 118, 130, 143, 157, 173, 190, 209, 230, 253, 279, 307, 337, 371,
        408, 449, 494, 544, 598, 658, 724, 796, 876, 963, 1060, 1166, 1282, 1411, 1552, 1707, 1878,
        2066, 2272, 2499, 2749, 3024, 3327, 3660, 4026, 4428, 4871, 5358, 5894, 6484, 7132, 7845,
        8630, 9493, 10442, 11487, 12635, 13899, 15289, 16818, 18500, 20350, 22385, 24623, 27086,
        29794, 32767)

# label -> (map, tag path, permutation)
SOUNDS = {
    'ar-fire': ('beavercreek', r'sound\sfx\weapons\assault rifle\fire', 0),
    'pistol-fire': ('beavercreek', r'sound\sfx\weapons\pistol\fire', 0),
    'sniper-fire': ('beavercreek', r'sound\sfx\weapons\sniper rifle\fire', 0),
    'rocket-fire': ('beavercreek', r'sound\sfx\weapons\rocket launcher\fire', 0),
    'shotgun-fire': ('beavercreek', r'sound\sfx\weapons\shotgun\fire', 0),
    'plasma-fire': ('beavercreek', r'sound\sfx\weapons\plasma rifle\fire', 0),
    'plasma-chargefire': ('beavercreek', r'sound\sfx\weapons\plasma rifle\chargefire', 0),
    'needler-fire': ('beavercreek', r'sound\sfx\weapons\needler\fire', 0),
    'flame-fire': ('beavercreek', r'sound\sfx\weapons\flamethrower\fire', 0),
    'fuelrod-fire': ('dangercanyon', r'sound\sfx\weapons\fuel rod gun\fire', 0),
    'frag-expl': ('beavercreek', r'sound\sfx\weapons\frag grenade\expl', 0),
    'plasma-gren-expl': ('beavercreek', r'sound\sfx\weapons\plasma grenade\plasmagrenexpl', 0),
    'melee-armor': ('beavercreek', r'sound\sfx\impulse\melee\melee_armor', 0),
    'ar-melee': ('beavercreek', r'sound\sfx\weapons\weapon_anims\ar_melee', 0),
    'ar-reload': ('beavercreek', r'sound\sfx\weapons\weapon_anims\ar_reload', 0),
    'pistol-reload': ('beavercreek', r'sound\sfx\weapons\weapon_anims\pistol_reload', 0),
    'sniper-reload': ('beavercreek', r'sound\sfx\weapons\weapon_anims\sniper_reload_empty', 0),
    'rocket-reload': ('beavercreek', r'sound\sfx\weapons\weapon_anims\rocket_reload_e', 0),
    'shotgun-reload': ('beavercreek', r'sound\sfx\weapons\weapon_anims\shotgun_reload2_1', 0),
    'needler-reload': ('beavercreek', r'sound\sfx\weapons\weapon_anims\needle_reload', 0),
    'flame-reload': ('beavercreek', r'sound\sfx\weapons\weapon_anims\flamethrower_reload', 0),
    'plasma-charge-start': ('beavercreek', r'sound\sfx\weapons\plasma rifle\startcharge', 0),
    'plasma-pistol-vent': ('beavercreek', r'sound\sfx\weapons\weapon_anims\plaspistol_overheat', 0),
    'plasma-pistol-ready': ('beavercreek', r'sound\sfx\weapons\weapon_anims\plaspistol_overheat_exit', 0),
    'plasma-rifle-vent': ('beavercreek', r'sound\sfx\weapons\plasma rifle\overheat', 0),
    'needler-expl': ('beavercreek', r'sound\sfx\weapons\needler\expl', 0),
    'ar-dryfire': ('beavercreek', r'sound\sfx\weapons\assault rifle\dryfire', 0),
    'shield-charge': ('beavercreek', r'sound\sfx\ui\shield_charge', 0),
    'shield-depleted': ('beavercreek', r'sound\sfx\ui\shield_depleted', 0),
    'shield-low': ('beavercreek', r'sound\sfx\ui\shield_low', 0),
    'pickup-ammo': ('beavercreek', r'sound\sfx\weapons\weapon_pickup_ammo\ar_ammo', 0),
    'footstep': ('beavercreek', r'sound\sfx\impulse\footsteps\cyborg\cleancement\run', 0),
    'land': ('beavercreek', r'sound\sfx\impulse\footsteps\cyborg\cleancement\jump', 0),
}

COPIES = {  # label -> file under HaloSNES-SuperFX/private
    'music-in': 'presentation/music-in-0.wav',
    'music-loop-0': 'presentation/music-loop-0.wav',
    'music-loop-1': 'presentation/music-loop-1.wav',
    'music-loop-2': 'presentation/music-loop-2.wav',
    'ui-nav': 'presentation/nav-0.wav',
    'ui-confirm': 'presentation/confirm-0.wav',
    'ui-back': 'presentation/back-0.wav',
}
ANNOUNCER = ['slayer', 'team_slayer', 'double_kill', 'triple_kill', 'killtacular', 'killing_spree',
             'capture_the_flag', 'game_over', 'red_team_score', 'blue_team_score',
             'red_team_has_the_flag', 'blue_team_has_the_flag', 'red_team_flag_returned',
             'blue_team_flag_returned', 'king_of_the_hill', 'oddball', 'one_minute_to_win',
             'running_riot', 'play_ball', 'hill_controlled']


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def adpcm(data, channels):
    """Xbox IMA ADPCM: 36-byte blocks per channel, 4-byte interleave, mono mix."""
    assert channels in (1, 2) and len(data) % (36 * channels) == 0
    out = bytearray()
    for start in range(0, len(data), 36 * channels):
        rows = []
        for ch in range(channels):
            pred, index = struct.unpack_from('<hB', data, start + ch * 4)
            assert index <= 88
            samples = [pred]
            for group in range(8):
                off = start + 4 * channels + (group * channels + ch) * 4
                bits = int.from_bytes(data[off:off + 4], 'little')
                for _ in range(7 if group == 7 else 8):
                    n = bits & 15
                    bits >>= 4
                    s = STEP[index]
                    d = (s >> 3) + (s >> 2 if n & 1 else 0) + (s >> 1 if n & 2 else 0) + (s if n & 4 else 0)
                    pred = max(-32768, min(32767, pred + (-d if n & 8 else d)))
                    index = max(0, min(88, index + INDEX[n & 7]))
                    samples.append(pred)
            rows.append(samples)
        out.extend(struct.pack('<64h', *[sum(v) // channels for v in zip(*rows)]))
    return bytes(out)


def u16(m, a):
    return struct.unpack('<H', m.read(a, 2))[0]


def block(m, at, size, limit):
    count, ptr = struct.unpack('<iI', m.read(at, 8))
    assert 0 <= count <= limit
    if count:
        m.read(ptr, count * size)
    return [ptr + i * size for i in range(count)]


def decode(m, tag, want):
    rate = (22050, 44100)[u16(m, tag.address + SND_RATE)]
    channels = u16(m, tag.address + SND_CHANNELS) + 1
    fmt = u16(m, tag.address + SND_FORMAT)
    assert channels in (1, 2) and fmt in (0, 1), (tag.name, channels, fmt)
    perms = []
    for pr in block(m, tag.address + SND_PITCH_RANGES, PR_SIZE, 16):
        rows = block(m, pr + PR_PERMS, PERM_SIZE, 1024)
        actual = u16(m, pr + PR_ACTUAL)
        for first in range(actual):
            data = bytearray()
            seen = set()
            i = first
            while i >= 0:
                assert i < len(rows) and i not in seen
                seen.add(i)
                p = rows[i]
                count, _, off, _, _ = struct.unpack('<iIIII', m.read(p + PERM_SAMPLES, 20))
                assert 0 <= count <= 8 << 20 and 0 <= off <= off + count <= len(m.data)
                data.extend(m.data[off:off + count])
                i = struct.unpack('<h', m.read(p + PERM_NEXT, 2))[0]
            perms.append(data)
    data = perms[want]
    if fmt == 1:
        pcm = adpcm(bytes(data), channels)
    else:
        import array
        a = array.array('h', bytes(data))
        pcm = array.array('h', [sum(a[i:i + channels]) // channels for i in range(0, len(a), channels)]).tobytes()
    return rate, pcm, len(perms)


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    rows = []
    maps = {}
    for label, (mname, tname, perm) in SOUNDS.items():
        if mname not in maps:
            path = XBOX_MAPS / f'{mname}.map'
            maps[mname] = (xboxmap.XboxMap(path), sha(path))
        m, msha = maps[mname]
        tag = next(t for t in m.tags if t.group_name == 'snd!' and t.name == tname)
        rate, pcm, nperm = decode(m, tag, perm)
        dst = OUT / f'{label}.wav'
        with wave.open(str(dst), 'wb') as w:
            w.setparams((1, 2, rate, 0, 'NONE', 'NONE'))
            w.writeframes(pcm)
        rows.append(dict(label=label, source=f'{mname}.map', source_sha256=msha, tag=tname,
                         permutation=perm, permutations=nperm, rate=rate,
                         seconds=round(len(pcm) / 2 / rate, 4), sha256=sha(dst)))
        print(f'{label:20s} {rate} Hz {len(pcm) / 2 / rate:6.3f}s ({nperm} perms)')
    copies = dict(COPIES)
    copies.update({f'ann-{a}': f'announcer/{a}-0.wav' for a in ANNOUNCER})
    for label, rel in copies.items():
        src = SNES_PRIVATE / rel
        dst = OUT / f'{label}.wav'
        shutil.copyfile(src, dst)
        with wave.open(str(dst)) as w:
            rate, n = w.getframerate(), w.getnframes()
        rows.append(dict(label=label, source=str(src), rate=rate, seconds=round(n / rate, 4), sha256=sha(dst)))
        print(f'{label:20s} {rate} Hz {n / rate:6.3f}s (copied)')
    (OUT / 'manifest.json').write_text(json.dumps(dict(sounds=rows), indent=1) + '\n')


if __name__ == '__main__':
    main()
