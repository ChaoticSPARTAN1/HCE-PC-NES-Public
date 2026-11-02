#!/usr/bin/env python3
"""Re-synthesise an APU register log (tools/audio_test.lua) into a WAV.

Usage: python tools/assets/render_apu_log.py apu_log.txt rom.nes out.wav [--start F] [--frames N]

Mesen's Lua API cannot record audio, so the test logs every write to $4000-$4017 and
every MMC3 R6 switch per frame; this script plays those writes back through a simple
NTSC 2A03 model (pulse duty tables, 32-step triangle, LFSR noise, 1-bit DMC fetched
from the ROM bank that R6 held when the sample started, non-linear mixer). Writes are
applied at frame granularity (the driver writes once per NMI). It is an approximation
for listening / regression checks, not a cycle-accurate APU.
"""
import argparse
import wave
from pathlib import Path

import numpy as np

CPU = 1789772.727
SR = 44100
FRAME_CYCLES = 29780.5
DUTY = np.array([[0, 1, 0, 0, 0, 0, 0, 0], [0, 1, 1, 0, 0, 0, 0, 0],
                 [0, 1, 1, 1, 1, 0, 0, 0], [1, 0, 0, 1, 1, 1, 1, 1]], dtype=np.float64)
TRI = np.array(list(range(15, -1, -1)) + list(range(16)), dtype=np.float64)
NOISE_P = [4, 8, 16, 32, 64, 96, 128, 160, 202, 254, 380, 508, 762, 1016, 2034, 4068]
DMC_P = [428, 380, 340, 320, 286, 254, 226, 214, 190, 160, 142, 128, 106, 84, 72, 54]


def lfsr(short):
    reg, out = 1, []
    n = 93 if short else 32767
    for _ in range(n):
        out.append(0 if reg & 1 else 1)
        fb = (reg & 1) ^ ((reg >> (6 if short else 1)) & 1)
        reg = (reg >> 1) | (fb << 14)
    return np.array(out, dtype=np.float64)


NOISE_SEQ = {False: lfsr(False), True: lfsr(True)}


def render(log, rom, start=0, frames=None):
    rom = rom[16:]
    by_frame = {}
    for line in log.read_text().splitlines():
        f, a, v = line.split()
        by_frame.setdefault(int(f), []).append((a, int(v, 16)))
    last = max(by_frame) if frames is None else start + frames
    reg = [0] * 0x18
    reg[0x15] = 0
    ph = [0.0, 0.0, 0.0, 0.0]          # pulse1, pulse2, triangle phase; noise clock position
    tri_on = False
    r6 = 0
    dmc = dict(levels=None, pos=0.0, rate=1.0, level=0)
    chunks = []
    acc = 0.0
    for f in range(start, last + 1):
        for a, v in by_frame.get(f, []):
            if a == 'R6':
                r6 = v
                continue
            addr = int(a, 16)
            if addr > 0x4017:
                continue
            reg[addr - 0x4000] = v
            if addr == 0x4008:
                tri_on = (v & 0x7F) != 0
            elif addr == 0x4011:
                dmc['level'] = v & 0x7F
                dmc['levels'] = None if dmc['levels'] is None else dmc['levels']
            elif addr == 0x4015:
                if v & 0x10:
                    sa = 0xC000 + 64 * reg[0x12]
                    ln = 16 * reg[0x13] + 1
                    off = r6 * 0x2000 + (sa - 0xC000)
                    data = rom[off:off + ln]
                    lev = dmc['level']
                    levels = []
                    for byte in data:
                        for bit in range(8):
                            if (byte >> bit) & 1:
                                if lev <= 125:
                                    lev += 2
                            elif lev >= 2:
                                lev -= 2
                            levels.append(lev)
                    dmc.update(levels=np.array(levels, dtype=np.float64), pos=0.0,
                               rate=CPU / DMC_P[reg[0x10] & 15])
                else:
                    if dmc['levels'] is not None:
                        i = min(int(dmc['pos']), len(dmc['levels']) - 1)
                        dmc['level'] = int(dmc['levels'][i])
                    dmc['levels'] = None
        acc += FRAME_CYCLES / CPU * SR
        n = int(acc)
        acc -= n
        idx = np.arange(n, dtype=np.float64)
        sq = []
        for c in range(2):
            r0, lo, hi = reg[c * 4], reg[c * 4 + 2], reg[c * 4 + 3] & 7
            p = lo | (hi << 8)
            vol = r0 & 15
            if p < 8 or vol == 0:
                sq.append(np.zeros(n))
                continue
            freq = CPU / (16 * (p + 1))
            phase = ph[c] + idx * freq / SR
            ph[c] = (ph[c] + n * freq / SR) % 1.0
            sq.append(DUTY[r0 >> 6][(np.floor(phase * 8).astype(int)) % 8] * vol)
        p = reg[0x0A] | ((reg[0x0B] & 7) << 8)
        if tri_on and p >= 2:
            freq = CPU / (32 * (p + 1))
            phase = ph[2] + idx * freq / SR
            ph[2] = (ph[2] + n * freq / SR) % 1.0
            tri = TRI[(np.floor(phase * 32).astype(int)) % 32]
        else:
            tri = np.full(n, TRI[int(ph[2] * 32) % 32])     # holds its last step (no pop)
        short = bool(reg[0x0E] & 0x80)
        seq = NOISE_SEQ[short]
        rate = CPU / NOISE_P[reg[0x0E] & 15]
        pos = ph[3] + idx * rate / SR
        ph[3] = (ph[3] + n * rate / SR) % len(seq)
        noi = seq[np.floor(pos).astype(int) % len(seq)] * (reg[0x0C] & 15)
        if dmc['levels'] is not None:
            pos = dmc['pos'] + idx * dmc['rate'] / SR
            dmc['pos'] += n * dmc['rate'] / SR
            i = np.minimum(np.floor(pos).astype(int), len(dmc['levels']) - 1)
            d = dmc['levels'][i]
            if dmc['pos'] >= len(dmc['levels']):
                dmc['level'] = int(dmc['levels'][-1])
                dmc['levels'] = None
        else:
            d = np.full(n, float(dmc['level']))
        ps = sq[0] + sq[1]
        pulse_out = np.where(ps > 0, 95.88 / (8128.0 / np.maximum(ps, 1e-9) + 100), 0.0)
        den = tri / 8227 + noi / 12241 + d / 22638
        tnd_out = np.where(den > 0, 159.79 / (1 / np.maximum(den, 1e-12) + 100), 0.0)
        chunks.append(pulse_out + tnd_out)
    y = np.concatenate(chunks) if chunks else np.zeros(1)
    # NES output filtering: ~90 Hz high-pass (first order) to drop DC
    a = np.exp(-2 * np.pi * 90 / SR)
    out = np.empty_like(y)
    px = py = 0.0
    for i, v in enumerate(y):
        py = a * (py + v - px)
        px = v
        out[i] = py
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('log', type=Path)
    ap.add_argument('rom', type=Path)
    ap.add_argument('out', type=Path)
    ap.add_argument('--start', type=int, default=0)
    ap.add_argument('--frames', type=int, default=None)
    args = ap.parse_args()
    y = render(args.log, args.rom.read_bytes(), args.start, args.frames)
    y = y / (np.max(np.abs(y)) + 1e-9) * 0.9
    with wave.open(str(args.out), 'wb') as w:
        w.setparams((1, 2, SR, 0, 'NONE', 'NONE'))
        w.writeframes((y * 32767).astype('<i2').tobytes())
    print(f'wrote {args.out} ({len(y) / SR:.1f} s)')


if __name__ == '__main__':
    main()
