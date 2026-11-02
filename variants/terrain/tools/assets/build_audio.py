#!/usr/bin/env python3
"""Generate source-backed effect banks for full source-menu builds.

Menu music is packed separately from the complete original UI waveform by
source_menu_build.py. No note songs, custom melody or cached bank is accepted.
"""
import argparse
import hashlib
import json
import sys
import wave
from pathlib import Path
import site
sys.path.append(site.getusersitepackages())
import numpy as np
sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))
import audio_recipe as M
SRC = ROOT / 'private/audio-src'
GEN = ROOT / 'src/gen/audio'
PREVIEW = ROOT / 'private/audio-preview'
BUILD = ROOT / 'build'
CPU = 1789772.727
DMC_PERIODS = [428, 380, 340, 320, 286, 254, 226, 214, 190, 160, 142, 128, 106, 84, 72, 54]
DMC_RATES = [CPU / p for p in DMC_PERIODS]
DMC_MAX = 4081
SFX_AMP = 58.0                 # peak deviation from level 64 (7-bit DAC) for weapons/explosions
VOICE_AMP = 40.0               # announcer lines
BANK_SIZE = 0x2000
WINDOW = 0xC000
PERIOD_BASE_MIDI = 32          # period table index i <-> pulse MIDI note 32+i (i >= 1)
PERIOD_COUNT = 80              # A1 .. E8

# ------------------------------------------------------------------------------------------ DMC
# id name, source label, start s, length s, fade s, rate index, highpass Hz, drive, priority
SAMPLES = [
    ('DMC_AR',            'ar-fire',           0.00, 0.20, 0.08, 14, 120, 3.0, 2),
    ('DMC_PISTOL',        'pistol-fire',       0.00, 0.42, 0.20, 14, 100, 3.0, 3),
    ('DMC_SNIPER',        'sniper-fire',       0.00, 0.80, 0.40, 13, 60, 3.5, 4),
    ('DMC_ROCKET',        'rocket-fire',       0.00, 0.85, 0.40, 12, 50, 3.0, 4),
    ('DMC_SHOTGUN',       'shotgun-fire',      0.00, 0.65, 0.30, 13, 60, 3.5, 4),
    ('DMC_PLASMA_PISTOL', None,                0, 0, 0, 15, 0, 0, 2),   # alias of plasma rifle, faster rate
    ('DMC_PLASMA_RIFLE',  'plasma-fire',       0.00, 0.26, 0.12, 13, 120, 2.5, 2),
    ('DMC_NEEDLER',       'needler-fire',      0.00, 0.28, 0.12, 14, 150, 2.5, 2),
    ('DMC_FLAMETHROWER',  'flame-fire',        0.30, 0.55, 0.20, 12, 80, 2.0, 2),
    ('DMC_FUEL_ROD',      'fuelrod-fire',      0.00, 0.70, 0.35, 13, 60, 3.0, 4),
    ('DMC_FRAG_EXPL',     'frag-expl',         0.00, 1.20, 0.70, 11, 40, 3.5, 5),
    ('DMC_PLASMA_EXPL',   'plasma-gren-expl',  0.00, 1.05, 0.55, 11, 50, 3.0, 5),
    ('DMC_MELEE',         'melee-armor',       0.00, 0.30, 0.15, 13, 80, 3.0, 3),
    ('DMC_SLAYER',        'ann-slayer',        0, 9, 0.05, 14, 150, 3.0, 9),
    ('DMC_TEAM_SLAYER',   'ann-team_slayer',   0, 9, 0.05, 14, 150, 3.0, 9),
    ('DMC_DOUBLE_KILL',   'ann-double_kill',   0, 9, 0.05, 14, 150, 3.0, 8),
    ('DMC_TRIPLE_KILL',   'ann-triple_kill',   0, 9, 0.05, 14, 150, 3.0, 8),
    ('DMC_KILLTACULAR',   'ann-killtacular',   0, 9, 0.05, 14, 150, 3.0, 8),
    ('DMC_KILLING_SPREE', 'ann-killing_spree', 0, 9, 0.05, 14, 150, 3.0, 8),
    ('DMC_CTF',           'ann-capture_the_flag', 0, 9, 0.05, 14, 150, 3.0, 9),
    ('DMC_GAME_OVER',     'ann-game_over',     0, 9, 0.05, 14, 150, 3.0, 10),
    ('DMC_RED_SCORE',     'ann-red_team_score', 0, 9, 0.05, 14, 150, 3.0, 9),
    ('DMC_BLUE_SCORE',    'ann-blue_team_score', 0, 9, 0.05, 14, 150, 3.0, 9),
    ('DMC_RED_HAS_FLAG',  'ann-red_team_has_the_flag', 0, 9, 0.05, 14, 150, 3.0, 9),
    ('DMC_BLUE_HAS_FLAG', 'ann-blue_team_has_the_flag', 0, 9, 0.05, 14, 150, 3.0, 9),
    ('DMC_AR_RELOAD',     'ar-reload',          0.00, 0.75, 0.08, 10, 100, 2.0, 3),
    ('DMC_PISTOL_RELOAD', 'pistol-reload',      0.00, 0.75, 0.08, 10, 100, 2.0, 3),
    ('DMC_SNIPER_RELOAD', 'sniper-reload',      0.00, 0.80, 0.08, 10, 100, 2.0, 3),
    ('DMC_ROCKET_RELOAD', 'rocket-reload',      0.00, 0.80, 0.08, 10, 100, 2.0, 3),
    ('DMC_SHOTGUN_RELOAD','shotgun-reload',     0.00, 0.50, 0.06, 10, 100, 2.0, 3),
    ('DMC_NEEDLER_RELOAD','needler-reload',     0.00, 0.70, 0.08, 10, 100, 2.0, 3),
    ('DMC_FLAME_RELOAD',  'flame-reload',       0.00, 0.75, 0.08, 10, 100, 2.0, 3),
    ('DMC_CHARGE_START',  'plasma-charge-start',0.00, 0.45, 0.10, 10, 100, 2.0, 3),
    ('DMC_CHARGE_FIRE',   'plasma-chargefire',  0.00, 0.60, 0.20, 12, 80, 2.5, 4),
    ('DMC_PISTOL_VENT',   'plasma-pistol-vent', 0.00, 0.80, 0.20, 10, 80, 2.0, 3),
    ('DMC_PISTOL_READY',  'plasma-pistol-ready',0.00, 0.45, 0.12, 10, 100, 2.0, 3),
    ('DMC_RIFLE_VENT',    'plasma-rifle-vent',  0.00, 0.80, 0.25, 10, 80, 2.0, 3),
    ('DMC_NEEDLER_EXPL',  'needler-expl',       0.00, 0.65, 0.25, 11, 60, 2.5, 5),
]


def read_wav(label):
    M.verify_wave(ROOT, label)
    with wave.open(str(SRC / f'{label}.wav')) as w:
        assert w.getsampwidth() == 2 and w.getnchannels() == 1
        rate = w.getframerate()
        x = np.frombuffer(w.readframes(w.getnframes()), '<i2').astype(np.float64) / 32768.0
    return x, rate


def lowpass(x, sr, cutoff, taps=63):
    n = np.arange(taps) - (taps - 1) / 2
    h = np.sinc(2 * cutoff / sr * n) * np.hamming(taps)
    h /= h.sum()
    return np.convolve(x, h, mode='same')


def resample(x, sr, dst):
    if dst < sr:
        x = lowpass(x, sr, 0.45 * dst)
    t = np.arange(int(len(x) * dst / sr)) * (sr / dst)
    return np.interp(t, np.arange(len(x)), x)


def highpass(x, sr, hz):
    if not hz:
        return x
    a = np.exp(-2 * np.pi * hz / sr)
    y = np.zeros_like(x)
    prev_x = prev_y = 0.0
    for i, v in enumerate(x):          # 1st-order DC/rumble blocker
        prev_y = a * (prev_y + v - prev_x)
        prev_x = v
        y[i] = prev_y
    return y


def prepare(label, start, length, fade, hp, drive, rate_idx):
    x, sr = read_wav(label)
    x = x[int(start * sr):]
    peak = np.max(np.abs(x)) + 1e-9
    loud = np.nonzero(np.abs(x) > peak * 0.02)[0]
    x = x[max(0, loud[0] - int(0.004 * sr)):loud[-1] + 1]          # trim silence both ends
    x = x[:int(length * sr)]
    x = highpass(x, sr, hp)
    nf = min(len(x), int(fade * sr))
    if nf:
        x[-nf:] *= 0.5 + 0.5 * np.cos(np.linspace(0, np.pi, nf))
    x /= np.max(np.abs(x)) + 1e-9
    x = np.tanh(drive * x) / np.tanh(drive)                         # loudness/limiting
    rate = DMC_RATES[rate_idx]
    y = resample(x, sr, rate)
    return y


def dmc_encode(y, amp=58.0):
    """Greedy 1-bit delta encoder (start level 64); returns bytes padded to 16n+1."""
    target = 64.0 + np.clip(y, -1, 1) * amp
    nbits = len(target)
    nbytes = (nbits + 7) // 8
    nbytes = ((max(nbytes, 1) - 1 + 15) // 16) * 16 + 1
    level = 64
    out = bytearray(nbytes)
    levels = []
    for i in range(nbytes * 8):
        t = target[i] if i < nbits else 64.0
        if i >= nbits:
            up = level < 64 or (level == 64 and (i & 1))   # settle around centre
        else:
            up = t > level
        if up:
            out[i >> 3] |= 1 << (i & 7)
            if level <= 125:
                level += 2
        else:
            if level >= 2:
                level -= 2
        levels.append(level)
    return bytes(out), np.array(levels)


def build_samples():
    PREVIEW.mkdir(parents=True, exist_ok=True)
    blobs = {}
    info = []
    for name, label, start, length, fade, rate_idx, hp, drive, prio in SAMPLES:
        if label is None:
            info.append(dict(name=name, alias='DMC_PLASMA_RIFLE', rate=rate_idx, prio=prio))
            continue
        voice = label.startswith('ann-')
        while True:
            y = prepare(label, start, length, fade, hp, drive, rate_idx)
            if voice:
                # band-limit speech to 5 kHz and encode at a lower peak: 1-bit delta slews
                # 2 steps/sample, so full-scale speech mostly turns into slope overload
                y = lowpass(y, DMC_RATES[rate_idx], 5000, 63)
                y /= np.max(np.abs(y)) + 1e-9
            data, levels = dmc_encode(y, VOICE_AMP if voice else SFX_AMP)
            if len(data) <= DMC_MAX:
                break
            if rate_idx == 0:
                raise ValueError('Source sample exceeds a hardware DMC run at every rate')
            rate_idx -= 1
        blobs[name] = data
        rate = DMC_RATES[rate_idx]
        with wave.open(str(PREVIEW / f'{name.lower()}.wav'), 'wb') as w:
            w.setparams((1, 2, int(round(rate)), 0, 'NONE', 'NONE'))
            w.writeframes(((levels - 64) * 400).astype('<i2').tobytes())
        info.append(dict(name=name, source=label, rate=rate_idx, hz=round(rate), bytes=len(data),
                         seconds=round(len(data) * 8 / rate, 3), prio=prio))
    return blobs, info



def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--no-rom', action='store_true')
    args = ap.parse_args()
    if not args.no_rom:
        raise ValueError('Build the full game with --source-menu-audio; no standalone note-song ROM')
    M.require_source_audio(ROOT)
    GEN.mkdir(parents=True, exist_ok=True)
    BUILD.mkdir(exist_ok=True)
    samples, sample_info = build_samples()
    sfx, cue_receipt = M.sfx_list(ROOT)
    names = [s[0] for s in SAMPLES]
    resident = bytearray()
    symbols = {}
    def put(name, data):
        symbols[name] = WINDOW + len(resident)
        resident.extend(data)
        return len(resident)-len(data)
    tables = {key:put('RES_DMC_'+key, bytes(len(names))) for key in ('BANK','ADDR','LEN','RATE','PRIO')}
    for key in ('CHAN','PRIO','LO','HI'):
        put('RES_SFX_'+key, bytes(len(sfx)))
    for i,(name,chan,prio,recs,link) in enumerate(sfx):
        address = WINDOW + len(resident)
        for frames,r0,lo,hi in recs:
            resident.extend((frames,r0,lo,hi))
        resident.append(0)
        for key,value in [('CHAN',chan),('PRIO',prio),('LO',address&255),('HI',address>>8)]:
            resident[symbols['RES_SFX_'+key]-WINDOW+i]=value
    prefix = len(resident)
    align = lambda n:(n+63)&~63
    banks = [dict(used=align(prefix),items=[])]
    place = {}
    for name in sorted(samples,key=lambda n:(-len(samples[n]),n)):
        size=align(len(samples[name]))
        fits=[i for i,b in enumerate(banks) if b['used']+size<=BANK_SIZE]
        if fits:
            bi=min(fits,key=lambda i:(BANK_SIZE-banks[i]['used']-size,i))
        else:
            bi=len(banks);banks.append(dict(used=align(prefix),items=[]))
        off=banks[bi]['used'];banks[bi]['items'].append((name,off));banks[bi]['used']+=size
        place[name]=(bi,off)
    if len(banks)>14:raise ValueError('Fresh effects exceed the game audio bank reservation')
    for i,(name,label,*_) in enumerate(SAMPLES):
        source='DMC_PLASMA_RIFLE' if label is None else name
        bi,off=place[source]
        row=next(s for s in sample_info if s['name']==name)
        rate=row['rate']
        if label is None:
            rate=min(15,next(s['rate'] for s in sample_info if s['name']==source)+2)
        values=dict(BANK=bi,ADDR=off//64,LEN=(len(samples[source])-1)//16,RATE=rate,PRIO=row['prio'])
        for key,value in values.items():resident[tables[key]+i]=value
        row.update(bank=bi,offset=off,rate=rate,payload_sha256=hashlib.sha256(samples[source]).hexdigest())
    for bi,b in enumerate(banks):
        image=bytearray(BANK_SIZE);image[:prefix]=resident
        for name,off in b['items']:image[off:off+len(samples[name])]=samples[name]
        (GEN/('bank%d.bin'%bi)).write_bytes(image)
    layout=[f'{name} = ${address:04X}' for name,address in symbols.items()]
    layout += [f'AUDIO_BANK_COUNT = {len(banks)}',f'AUDIO_DMC_COUNT = {len(names)}',f'AUDIO_SFX_COUNT = {len(sfx)}','AUDIO_SONG_COUNT = 0']
    (GEN/'layout.inc').write_text('\n'.join(layout)+'\n',newline='\n')
    lines=['.export audio_bank_map','.segment "AUDIOCODE"','audio_bank_map:']
    lines+=['    .byte %d'%(48+i) for i in range(len(banks))]
    for bi in range(len(banks)):lines += ['.segment "AUDIODATA%d"'%bi,'.incbin "bank%d.bin"'%bi]
    (GEN/'audio_data.s').write_text('\n'.join(lines)+'\n',newline='\n')
    ids=['; Generated source-audio API; no song sequences.', 'SONG_MENU = 0','SONG_AMBIENT = 1','SONG_POSTGAME = 2','SONG_STOP = $FF']
    ids += [f'{row[0]} = {i}' for i,row in enumerate(sfx)]+[f'SFX_COUNT = {len(sfx)}']
    ids += [f'{name} = {i}' for i,name in enumerate(names)]+[f'DMC_COUNT = {len(names)}']
    (ROOT/'src/audio/ids.inc').write_text('\n'.join(ids)+'\n',newline='\n')
    report=dict(schema='halo-nes-source-effects/1',source_manifest_sha256=M.sha(SRC/'manifest.json'),
        source_only=True,custom_songs=False,menu_generated_separately=True,resident_bytes=prefix,banks=len(banks),
        samples=sample_info,cues=cue_receipt,
        bank_set_sha256=hashlib.sha256(b''.join((GEN/('bank%d.bin'%i)).read_bytes() for i in range(len(banks)))).hexdigest(),
        layout_sha256=M.sha(GEN/'layout.inc'),ids_sha256=M.sha(ROOT/'src/audio/ids.inc'),
        approximation='DMC effects retain existing bounded hardware encoding. Concurrent APU cues use measured source waveform envelope/period, no note or song transcription.')
    (BUILD/'audio_layout.json').write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps(dict(source_effects=True,banks=len(banks),resident_bytes=prefix,samples=len(names),cues=len(sfx))))

if __name__ == '__main__':main()
