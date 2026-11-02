#!/usr/bin/env python3
"""Regenerate every HaloCE-NES audio data file deterministically, then build the test ROM.

Inputs : private/audio-src/*.wav   (made by tools/assets/extract_sounds.py, retail-derived)
         verified source-audio adapter (currently blocked; no custom-song fallback)
Outputs: src/gen/audio/bank<N>.bin     8 KB audio banks (each starts with the resident block)
         src/gen/audio/audio_data.s    AUDIODATA<N> segments + audio_bank_map (AUDIOCODE)
         src/gen/audio/layout.inc      resident-table equates used by src/audio/driver.s
         src/audio/ids.inc             song / sfx / sample ids
         build/audio_layout.json       sizes report
         private/audio-preview/*.wav   what each DMC sample sounds like after 1-bit encoding
         build/audio_test.nes          (unless --no-rom)

Usage: python tools/assets/build_audio.py [--no-rom]
"""
import argparse
import json
import os
import re
import subprocess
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
# Source-only adapter fails clearly until verified playback is integrated.
# There is no legacy/custom music fallback.
import audio_recipe as M

SRC = ROOT / 'private/audio-src'
GEN = ROOT / 'src/gen/audio'
PREVIEW = ROOT / 'private/audio-preview'
BUILD = ROOT / 'build'
BIN = ROOT / 'tools-local/cc65-src/bin'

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
            rate_idx -= 1                       # too long for one DMC run: lower the rate
        blobs[name] = data
        rate = DMC_RATES[rate_idx]
        with wave.open(str(PREVIEW / f'{name.lower()}.wav'), 'wb') as w:
            w.setparams((1, 2, int(round(rate)), 0, 'NONE', 'NONE'))
            w.writeframes(((levels - 64) * 400).astype('<i2').tobytes())
        info.append(dict(name=name, source=label, rate=rate_idx, hz=round(rate), bytes=len(data),
                         seconds=round(len(data) * 8 / rate, 3), prio=prio))
    return blobs, info


# ------------------------------------------------------------------------------------------ music
NOTE_PC = {'c': 0, 'd': 2, 'e': 4, 'f': 5, 'g': 7, 'a': 9, 'b': 11}
TOKEN = re.compile(r'\s+|\||T(\d+)|o(\d)|>|<|l(\d+)|@(\w+)|v(\d+)|([a-g])([#+\-]?)(\d*)|r(\d*)|\^(\d*)|'
                   r'n(\d+)(?::(\d+))?|\[|\](\d+)|L')


def tokenize(s):
    pos = 0
    out = []
    while pos < len(s):
        m = TOKEN.match(s, pos)
        if not m or m.end() == pos:
            raise ValueError(f'MML syntax error at: {s[pos:pos + 20]!r}')
        pos = m.end()
        out.append(m)
    return out


class Channel:
    def __init__(self, kind, inst_index):
        self.kind = kind                # 'P', 'TR', 'NO'
        self.inst_index = inst_index
        self.out = []                   # list of bytes / ('loop',) / ('jump',)
        self.frames = 0.0               # exact running frame position
        self.ticks = 0
        self.fpt = 1
        self.dur = None
        self.loop_at = None
        self.loop_frame = None

    def emit_len(self, ticks, first_code):
        """first_code: note byte or 0x60 tie; splits long events into note + ties."""
        start = round(self.frames)
        self.frames += ticks * self.fpt
        self.ticks += ticks
        total = round(self.frames) - start
        assert total >= 1, 'event shorter than one frame'
        code = first_code
        while total > 0:
            d = min(64, total)
            if d != self.dur:
                self.out.append(0x80 | (d - 1))
                self.dur = d
            self.out.append(code)
            total -= d
            code = 0x60 if first_code != 0 else 0


def compile_channel(mml, kind, inst_index):
    ch = Channel(kind, inst_index)
    octave, default = 4, 4
    stack = []
    for m in tokenize(mml):
        g = m.group(0)
        if g.strip() == '' or g == '|':
            continue
        if m.group(1):
            ch.fpt = int(m.group(1))
        elif m.group(2):
            octave = int(m.group(2))
        elif g == '>':
            octave += 1
        elif g == '<':
            octave -= 1
        elif m.group(3):
            default = int(m.group(3))
        elif m.group(4):
            ch.out.append(0xC0 | inst_index[m.group(4)])
        elif m.group(5):
            ch.out.append(0xE0 | int(m.group(5)))
        elif m.group(6):
            assert kind != 'NO'
            midi = 12 * (octave + 1) + NOTE_PC[m.group(6)] + {'': 0, '#': 1, '+': 1, '-': -1}[m.group(7)]
            idx = midi - PERIOD_BASE_MIDI + (12 if kind == 'TR' else 0)
            assert 1 <= idx < PERIOD_COUNT and idx < 0x60, (mml[:30], midi)
            ch.emit_len(int(m.group(8) or default), idx)
        elif g.startswith('r'):
            ch.emit_len(int(m.group(9) or default), 0)
        elif g.startswith('^'):
            ch.emit_len(int(m.group(10) or default), 0x60)
        elif g.startswith('n'):
            v = int(m.group(11))
            assert 0 <= v < 32
            ch.emit_len(int(m.group(12) or default), 1 + v)   # driver maps bit 4 -> $400E bit 7
        elif g == '[':
            stack.append((len(ch.out), ch.frames, ch.ticks))
        elif g.startswith(']'):
            n = int(m.group(13))
            at, f0, t0 = stack.pop()
            body = ch.out[at:]
            # every iteration must have identical frame lengths (integer frames per tick)
            assert ch.fpt == int(ch.fpt)
            span_f, span_t = ch.frames - f0, ch.ticks - t0
            if not stack and n > 1:
                ch.out[at:] = [0xFC, n] + body + [0xFD]
            else:
                ch.out[at:] = body * n
            ch.frames = f0 + span_f * n
            ch.ticks = t0 + span_t * n
            ch.dur = None
        elif g == 'L':
            ch.loop_at = len(ch.out)
            ch.loop_frame = ch.frames
            ch.dur = None       # force a duration byte after the loop point
    return ch


def build_song(fn):
    inst_index = {name: i for i, name in enumerate(M.INSTRUMENTS)}
    chans = fn()
    out = {}
    lengths = set()
    loops = set()
    for key, kind in (('P1', 'P'), ('P2', 'P'), ('TR', 'TR'), ('NO', 'NO')):
        ch = compile_channel(chans[key], kind, inst_index)
        out[key] = ch
        lengths.add(round(ch.frames))
        loops.add(None if ch.loop_frame is None else round(ch.loop_frame))
    assert len(lengths) == 1, f'channel lengths differ: {lengths}'
    assert len(loops) == 1, f'loop points differ: {loops}'
    return out, lengths.pop(), loops.pop()


def link_stream(ch, base):
    """Return bytes for a channel placed at absolute address base."""
    data = []
    loop_addr = None
    for i, b in enumerate(ch.out):
        if ch.loop_at == i:
            loop_addr = base + len(data)
        data.append(b)
    if ch.loop_at is not None:
        if ch.loop_at == len(ch.out):
            loop_addr = base + len(data)
        data += [0xFE, loop_addr & 0xFF, loop_addr >> 8]
    else:
        data.append(0xFF)
    return bytes(data)


# ------------------------------------------------------------------------------------------ layout
def period_tables():
    lo, hi = [0] * PERIOD_COUNT, [0] * PERIOD_COUNT
    for i in range(1, PERIOD_COUNT):
        midi = PERIOD_BASE_MIDI + i
        f = 440.0 * 2 ** ((midi - 69) / 12)
        p = int(round(CPU / (16 * f) - 1))
        p = max(8, min(0x7FF, p))
        lo[i], hi[i] = p & 0xFF, p >> 8
    return lo, hi


def vib_table():
    depths = [0, 2, 3, 5]
    out = []
    for d in depths:
        out += [int(round(d * np.sin(2 * np.pi * p / 16))) & 0xFF for p in range(16)]
    return out


class Blob:
    def __init__(self, base):
        self.base = base
        self.data = bytearray()
        self.syms = {}

    def put(self, name, b, align=1):
        while len(self.data) % align:
            self.data.append(0)
        self.syms[name] = self.base + len(self.data)
        self.data += bytes(b)
        return self.syms[name]

    @property
    def addr(self):
        return self.base + len(self.data)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--no-rom', action='store_true')
    args = ap.parse_args()
    GEN.mkdir(parents=True, exist_ok=True)
    BUILD.mkdir(exist_ok=True)

    # instruments / envelopes
    env = bytearray()
    inst = dict(env=[], spd=[], spd1=[], duty=[], vibdep=[], vibdly=[])
    for name, (vols, speed, duty, vdepth, vdelay) in M.INSTRUMENTS.items():
        inst['env'].append(len(env))
        env += bytes(vols) + b'\xff'
        inst['spd'].append(speed)
        inst['spd1'].append(speed + 1)
        inst['duty'].append((duty << 6) | 0x30)       # pulse reg0 without volume
        inst['vibdep'].append(vdepth * 16)             # row in RES_VIB, 0 = off
        inst['vibdly'].append(vdelay * 4)              # frames before vibrato starts
    assert len(env) <= 256 and len(M.INSTRUMENTS) <= 32

    songs = [(sid, *build_song(fn), resident) for sid, fn, resident in M.SONGS]
    if [song[0] for song in songs] != ['SONG_MENU', 'SONG_AMBIENT', 'SONG_POSTGAME']:
        raise ValueError('Song symbols do not match the game audio interface')
    sfx = M.sfx_list()
    assert len(sfx) <= 32
    samples, sample_info = build_samples()
    names = [s[0] for s in SAMPLES]

    # ---- resident block (identical copy at $C000 of every audio bank)
    res = Blob(WINDOW)
    lo, hi = period_tables()
    res.put('RES_PERIOD_LO', lo)
    res.put('RES_PERIOD_HI', hi)
    res.put('RES_VIB', vib_table())
    res.put('RES_ENV', env)
    for k, tag in (('env', 'ENV'), ('spd', 'SPD'), ('spd1', 'SPD1'), ('duty', 'DUTY'), ('vibdep', 'VIBDEP'),
                   ('vibdly', 'VIBDLY')):
        res.put(f'RES_INST_{tag}', inst[k])
    # noise note byte n (1-32) -> $400E value: 1-16 long mode periods 0-15, 17-32 short mode
    res.put('RES_NOISE', [0] + list(range(16)) + [0x80 | p for p in range(16)])
    nsfx, nsong, ndmc = len(sfx), len(songs), len(SAMPLES)
    sfx_chan = res.put('RES_SFX_CHAN', [0] * nsfx)
    sfx_prio = res.put('RES_SFX_PRIO', [0] * nsfx)
    sfx_lo = res.put('RES_SFX_LO', [0] * nsfx)
    sfx_hi = res.put('RES_SFX_HI', [0] * nsfx)
    song_bank = res.put('RES_SONG_BANK', [0] * nsong)
    song_lo = res.put('RES_SONG_LO', [0] * (nsong * 4))
    song_hi = res.put('RES_SONG_HI', [0] * (nsong * 4))
    dmc_tabs = {k: res.put(f'RES_DMC_{k}', [0] * ndmc) for k in ('BANK', 'ADDR', 'LEN', 'RATE', 'PRIO')}

    def poke(addr, val):
        res.data[addr - WINDOW] = val

    for i, (name, chan, prio, recs, link) in enumerate(sfx):
        data = bytearray()
        for frames, r0, plo, phi in recs:
            while frames > 0:
                n = min(255, frames)
                data += bytes([n, r0, plo, phi])
                frames -= n
        data.append(0)
        a = res.put(f'sfx_{name}', data)
        poke(sfx_chan + i, chan | (0x80 if link else 0))
        poke(sfx_prio + i, prio)
        poke(sfx_lo + i, a & 0xFF)
        poke(sfx_hi + i, a >> 8)

    song_report = []
    for si, (sid, chans, length, loop, resident) in enumerate(songs):
        if not resident:
            continue
        poke(song_bank + si, 0xFF)
        for ci, key in enumerate(('P1', 'P2', 'TR', 'NO')):
            data = link_stream(chans[key], res.addr)
            a = res.put(f'song{si}_{key}', data)
            poke(song_lo + si * 4 + ci, a & 0xFF)
            poke(song_hi + si * 4 + ci, a >> 8)

    res_size = len(res.data)
    # ---- non-resident songs go right after the resident block of bank 0
    bank0_extra = Blob(WINDOW + res_size)
    for si, (sid, chans, length, loop, resident) in enumerate(songs):
        song_report.append(dict(id=sid, seconds=round(length / 60.0988, 2),
                                loop_seconds=None if loop is None else round(loop / 60.0988, 2),
                                resident=resident))
        if resident:
            continue
        poke(song_bank + si, 0)
        for ci, key in enumerate(('P1', 'P2', 'TR', 'NO')):
            data = link_stream(chans[key], bank0_extra.addr)
            a = bank0_extra.put(f'song{si}_{key}', data)
            poke(song_lo + si * 4 + ci, a & 0xFF)
            poke(song_hi + si * 4 + ci, a >> 8)

    # sizes per song (bytes of streams)
    for rep, (sid, chans, *_r) in zip(song_report, songs):
        rep['bytes'] = sum(len(link_stream(chans[k], 0)) for k in ('P1', 'P2', 'TR', 'NO'))

    # ---- pack DMC samples: best-fit decreasing into banks, 64-byte aligned
    def align64(n):
        return (n + 63) & ~63

    banks = [dict(used=align64(res_size + len(bank0_extra.data)), items=[])]
    order = sorted(samples, key=lambda k: (-len(samples[k]), k))
    for name in order:
        size = align64(len(samples[name]))
        fits = [b for b in banks if b['used'] + size <= BANK_SIZE]
        if fits:
            b = min(fits, key=lambda b: (BANK_SIZE - b['used'] - size, banks.index(b)))
        else:
            b = dict(used=align64(res_size), items=[])
            banks.append(b)
        b['items'].append((name, b['used']))
        b['used'] += size
    place = {}
    for bi, b in enumerate(banks):
        for name, off in b['items']:
            place[name] = (bi, off)
    for i, (name, label, start, length, fade, rate_idx, hp, drive, prio) in enumerate(SAMPLES):
        src = 'DMC_PLASMA_RIFLE' if label is None else name
        bi, off = place[src]
        assert off % 64 == 0 and off + len(samples[src]) <= BANK_SIZE
        rate = next(s['rate'] for s in sample_info if s['name'] == name)
        if label is None:
            rate = min(15, next(s['rate'] for s in sample_info if s['name'] == src) + 2)
            next(s for s in sample_info if s['name'] == name).update(rate=rate, hz=round(DMC_RATES[rate]),
                                                                       bytes=0)
        poke(dmc_tabs['BANK'] + i, bi)
        poke(dmc_tabs['ADDR'] + i, off // 64)
        poke(dmc_tabs['LEN'] + i, (len(samples[src]) - 1) // 16)
        poke(dmc_tabs['RATE'] + i, rate)
        poke(dmc_tabs['PRIO'] + i, prio)
        next(s for s in sample_info if s['name'] == name).update(bank=bi, offset=off)

    # ---- write banks
    bank_files = []
    for bi, b in enumerate(banks):
        img = bytearray(BANK_SIZE)
        img[:res_size] = res.data
        if bi == 0:
            img[res_size:res_size + len(bank0_extra.data)] = bank0_extra.data
        for name, off in b['items']:
            img[off:off + len(samples[name])] = samples[name]
        p = GEN / f'bank{bi}.bin'
        p.write_bytes(bytes(img))
        bank_files.append(p.name)

    # ---- assembly glue
    lines = ['; generated by tools/assets/build_audio.py -- do not edit', '; Retail-derived data: private build only.', '']
    lines.append('.export audio_bank_map')
    for bi in range(len(banks)):
        lines += [f'.segment "AUDIODATA{bi}"', f'audio_bank{bi}:', f'    .incbin "bank{bi}.bin"', '']
    lines += ['.segment "AUDIOCODE"', '; physical PRG bank of each audio bank (resolved by ld65 "bank" attributes)',
              'audio_bank_map:']
    lines += [f'    .byte <.bank(audio_bank{bi})' for bi in range(len(banks))]
    (GEN / 'audio_data.s').write_text('\n'.join(lines) + '\n')

    inc = ['; generated by tools/assets/build_audio.py -- resident table addresses (same in every audio bank)']
    for k, v in sorted(res.syms.items(), key=lambda kv: kv[1]):
        if k.startswith('RES_'):
            inc.append(f'{k} = ${v:04X}')
    inc.append(f'AUDIO_BANK_COUNT = {len(banks)}')
    inc.append(f'AUDIO_SONG_COUNT = {nsong}')
    inc.append(f'AUDIO_SFX_COUNT = {nsfx}')
    inc.append(f'AUDIO_DMC_COUNT = {ndmc}')
    (GEN / 'layout.inc').write_text('\n'.join(inc) + '\n')

    ids = ['; generated by tools/assets/build_audio.py -- audio ids for music_play / sfx_play / dmc_play', '']
    ids.append('; songs (music_play A=id, A=SONG_STOP stops)')
    for si, (sid, *_r) in enumerate(songs):
        ids.append(f'{sid} = {si}')
    ids.append('SONG_STOP = $FF')
    ids.append('')
    ids.append('; APU sound effects (sfx_play)')
    for i, s in enumerate(sfx):
        ids.append(f'{s[0]} = {i}')
    ids.append(f'SFX_COUNT = {nsfx}')
    ids.append('')
    ids.append('; DMC samples (dmc_play). DMC_AR..DMC_FUEL_ROD follow the contract weapon ids 0-9.')
    for i, n in enumerate(names):
        ids.append(f'{n} = {i}')
    ids.append(f'DMC_COUNT = {ndmc}')
    (ROOT / 'src/audio/ids.inc').write_text('\n'.join(ids) + '\n', newline='\n')

    report = dict(
        resident_bytes=res_size, menu_song_bytes=len(bank0_extra.data), banks=len(banks),
        rom_bytes=len(banks) * BANK_SIZE,
        bank_use=[b['used'] for b in banks],
        dmc_bytes=sum(len(v) for v in samples.values()),
        songs=song_report, samples=sample_info,
        sfx=[dict(name=s[0], channel=s[1], prio=s[2], frames=sum(r[0] for r in s[3])) for s in sfx])
    (BUILD / 'audio_layout.json').write_text(json.dumps(report, indent=1) + '\n')
    print(f'resident {res_size} B, menu song {len(bank0_extra.data)} B, DMC {report["dmc_bytes"]} B,'
          f' {len(banks)} banks ({len(banks) * 8} KB): use {report["bank_use"]}')
    for s in song_report:
        print('  song', s)

    if not args.no_rom:
        build_rom()


def run(cmd):
    r = subprocess.run([str(c) for c in cmd], cwd=ROOT, capture_output=True, text=True)
    if r.returncode:
        print(r.stdout, r.stderr)
        (BUILD / 'audio_test.nes').unlink(missing_ok=True)
        raise SystemExit(f'failed: {cmd}')
    return r


def test_rom_cfg(nbanks):
    """ld65 config for the standalone test ROM: audio banks 0..15 at $C000, R7 signature banks
    60/61, everything else fixed in bank 63 ($E000). Every area carries a `bank` attribute."""
    mem = ['    HDR: start = $0, size = $10, file = %O, fill = yes;']
    seg = ['    HEADER: load = HDR, type = ro;']
    for b in range(64):
        start = {60: 0xA000, 61: 0xA000, 62: 0x8000, 63: 0xE000}.get(b, 0xC000 if b < 16 else 0xA000)
        mem.append(f'    B{b:02d}: start = ${start:04X}, size = $2000, file = %O, fill = yes, bank = {b};')
    for b in range(16):
        seg.append(f'    AUDIODATA{b}: load = B{b:02d}, type = ro, optional = yes;')
    seg += ['    SIG60: load = B60, type = ro;', '    SIG61: load = B61, type = ro;',
            '    CODE: load = B63, type = ro;', '    AUDIOCODE: load = B63, type = ro;',
            '    VECTORS: load = B63, type = ro, start = $FFFA;',
            '    ZEROPAGE: load = ZP, type = zp, optional = yes;',
            '    BSS: load = RAM, type = bss, define = yes;']
    assert nbanks <= 16
    head = ['MEMORY {', '    ZP: start = $00, size = $100, type = rw;',
            '    RAM: start = $0400, size = $300, type = rw;']
    return '\n'.join(head + mem + ['}', 'SEGMENTS {'] + seg + ['}']) + '\n'


def build_rom():
    nbanks = len(list(GEN.glob('bank*.bin')))
    (BUILD / 'audio_test.cfg').write_text(test_rom_cfg(nbanks))
    obj = BUILD / 'audio-obj'
    obj.mkdir(exist_ok=True)
    inc = ['-I', 'src/audio', '-I', 'src/gen/audio', '--bin-include-dir', 'src/gen/audio']
    units = [('src/audio/driver.s', 'driver.o'), ('src/gen/audio/audio_data.s', 'audio_data.o'),
             ('src/audio/test/audio_test.s', 'audio_test.o')]
    for s, o in units:
        run([BIN / 'ca65.exe', *inc, '-g', s, '-o', obj / o])
    run([BIN / 'ld65.exe', '-C', BUILD / 'audio_test.cfg', '-o', BUILD / 'audio_test.nes',
         '-m', BUILD / 'audio_test.map', '-Ln', BUILD / 'audio_test.labels', '--dbgfile', BUILD / 'audio_test.dbg',
         *[obj / o for _, o in units]])
    print('built', BUILD / 'audio_test.nes', (BUILD / 'audio_test.nes').stat().st_size, 'bytes')


if __name__ == '__main__':
    main()
