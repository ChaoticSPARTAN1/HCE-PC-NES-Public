#!/usr/bin/env python3
"""Transcription helpers used to write the music in tools/assets/audio_music.py.

  python tools/assets/analyze_music.py melody WAV [--hop 0.25] [--lo 57] [--hi 81] [--t0 0] [--t1 30]
      harmonic-sum pitch salience per hop; prints the 3 strongest MIDI candidates in [lo, hi)
  python tools/assets/analyze_music.py chroma WAV [--hop 1.0]
      12-bin chroma (pitch classes above half of the max) + strongest spectral peaks
  python tools/assets/analyze_music.py tempo WAV [--t0 0] [--t1 60]
      spectral-flux autocorrelation: strongest beat periods

The chant (song 0 part A) was read off `melody music-in.wav --hop 0.25` (and 0.125 for the
third phrase), the key/progression from `chroma` over music-loop-*.wav, and the part B tempo
from `tempo music-loop-1.wav` (0.48 s beat -> 7 frames per 16th). Octave choices and every
non-melody part are arrangement decisions, see docs/AUDIO.md. Analysis only; writes nothing.
"""
import argparse
import wave

import numpy as np

NAMES = 'C C# D D# E F F# G G# A A# B'.split()


def load(path):
    with wave.open(str(path)) as w:
        r = w.getframerate()
        x = np.frombuffer(w.readframes(w.getnframes()), '<i2').astype(float) / 32768
    return x, r


def name(m):
    return f'{NAMES[m % 12]}{m // 12 - 1}'


def melody(a):
    x, r = load(a.wav)
    n = 8192
    win = np.hanning(n)
    t = a.t0
    while t * r + n < len(x) and t < a.t1:
        sp = np.abs(np.fft.rfft(x[int(t * r):int(t * r) + n] * win))
        cands = []
        for m in range(a.lo, a.hi):
            f = 440 * 2 ** ((m - 69) / 12)
            s = 0.0
            for h in range(1, 6):
                k = int(round(f * h * n / r))
                if k + 1 < len(sp):
                    s += sp[k - 1:k + 2].max() * 0.8 ** (h - 1)
            cands.append((s, m))
        cands.sort(reverse=True)
        rms = np.sqrt(np.mean(x[int(t * r):int(t * r) + n] ** 2))
        print(f'{t:7.3f} rms={rms:.3f} ' + ' '.join(name(m) for _, m in cands[:3]))
        t += a.hop


def chroma(a):
    x, r = load(a.wav)
    n = 8192
    win = np.hanning(n)
    f = np.fft.rfftfreq(n, 1 / r)
    ok = (f > 60) & (f < 2000)
    midi = 69 + 12 * np.log2(f[ok] / 440)
    pc = np.round(midi).astype(int) % 12
    t = 0.0
    while t * r + n < len(x):
        sp = np.abs(np.fft.rfft(x[int(t * r):int(t * r) + n] * win))[ok]
        ch = np.bincount(pc, sp ** 2, 12)
        ch /= ch.max() + 1e-12
        peaks = [name(int(round(m))) for m in midi[np.argsort(sp)[-6:][::-1]]]
        print(f'{t:7.2f} ' + ''.join(NAMES[i].ljust(3) if ch[i] > 0.5 else '.  ' for i in range(12)) + ' '.join(peaks))
        t += a.hop


def tempo(a):
    x, r = load(a.wav)
    x = x[int(a.t0 * r):int(a.t1 * r)]
    hop, n = r // 100, 1024
    frames = np.array([np.abs(np.fft.rfft(x[i:i + n] * np.hanning(n))) for i in range(0, len(x) - n, hop)])
    flux = np.maximum(0, np.diff(np.log1p(frames * 10), axis=0)).sum(1)
    flux -= flux.mean()
    ac = np.correlate(flux, flux, 'full')[len(flux) - 1:]
    fps = r / hop
    best = sorted(((ac[l], l) for l in range(int(fps * 0.3), int(fps * 1.5))), reverse=True)[:6]
    for v, l in best:
        print(f'beat {l / fps:.3f} s = {60 * fps / l:.1f} BPM  (score {v:.0f})')


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('mode', choices=['melody', 'chroma', 'tempo'])
    ap.add_argument('wav')
    ap.add_argument('--hop', type=float, default=0.25)
    ap.add_argument('--lo', type=int, default=57)
    ap.add_argument('--hi', type=int, default=81)
    ap.add_argument('--t0', type=float, default=0.0)
    ap.add_argument('--t1', type=float, default=1e9)
    a = ap.parse_args()
    {'melody': melody, 'chroma': chroma, 'tempo': tempo}[a.mode](a)


if __name__ == '__main__':
    main()
