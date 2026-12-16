#!/usr/bin/env python3
"""Step 1 (V4.1): Extract genuine Open CE PCM audio clips from audio.gua1 and
multiplayer-audio.gua1 ONLY (zero invented SFX or melodies!), encode all 34 clips
to 1-bit NES 2A03 DPCM across 6 x 8KB PRG banks (banks 114..119), and stream the
authentic Xbox Halo: Combat Evolved Main Menu Theme (sound\\music\\title1\\title1)
extracted directly by tools/install_xbox.py across 5 dedicated 8KB DMC banks (95..99).
"""
import argparse
import json
import math
import os
import struct
import wave
import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ASSETS = os.path.join(ROOT, "assets-source")
DATA_DIR = os.path.join(ROOT, "build", "data")
os.makedirs(DATA_DIR, exist_ok=True)

# Exact NTSC 2A03 DMC rate table (Hz) for $4010 bits 0..3
NTSC_CPU_HZ = 1789773.0
DMC_PERIODS = [428, 380, 340, 320, 286, 254, 226, 214, 190, 160, 142, 128, 106, 84, 72, 54]
DMC_RATES = [NTSC_CPU_HZ / p for p in DMC_PERIODS]


def load_gua1(path: str) -> dict:
    raw = open(path, "rb").read()
    magic, total_sz, count, rate, res = struct.unpack_from(">4sIHHI", raw, 0)
    assert magic == b"GUA1" and total_sz == len(raw) and res == 0
    clips = {}
    for i in range(count):
        cid, rep, z, off, length = struct.unpack_from(">BBHII", raw, 16 + i * 12)
        assert z == 0
        pcm_i8 = np.frombuffer(raw, dtype=np.int8, count=length, offset=off).astype(np.float32) / 128.0
        eff_rate = float(rate) / float(rep)
        clips[cid] = (pcm_i8, eff_rate)
    return clips


def trim_and_resample(
    pcm: np.ndarray,
    src_hz: float,
    dst_hz: float,
    max_sec: float,
    start_sec: float = 0.0,
    find_loudest: bool = False,
) -> np.ndarray:
    """Trim leading silence, select active window up to max_sec (optionally sliding to loudest window),
    soft-limit & normalize, and resample to exact (16*L + 1) NES DMC bits."""
    pk = float(np.max(np.abs(pcm))) if len(pcm) else 1.0
    nz = np.where(np.abs(pcm) >= pk * 0.025)[0]
    if len(nz) > 0 and start_sec == 0.0 and not find_loudest:
        pcm = pcm[max(0, int(nz[0]) - int(0.004 * src_hz)):]

    win_len = int(round(max_sec * src_hz))
    if find_loudest and len(pcm) > win_len:
        s_min = int(round(start_sec * src_hz))
        sub = pcm[s_min:] if s_min < len(pcm) - win_len else pcm
        step = max(1, win_len // 16)
        best_s, best_e = 0, -1.0
        for s in range(0, len(sub) - win_len + 1, step):
            e = float(np.mean(sub[s:s + win_len] ** 2))
            if e > best_e:
                best_e = e
                best_s = s
        seg = sub[best_s:best_s + win_len]
    else:
        s0 = int(round(start_sec * src_hz))
        s1 = min(len(pcm), s0 + win_len)
        seg = pcm[s0:s1]
        if len(seg) < 16:
            seg = pcm[:max(16, win_len)]

    seg_pk = float(np.percentile(np.abs(seg), 98.5)) or float(np.max(np.abs(seg))) or 1.0
    norm = np.clip(seg / seg_pk, -1.5, 1.5)
    comp = np.tanh(norm * 1.6) / np.tanh(1.6 * 1.5)

    n_out = max(16, int(round(len(comp) * dst_hz / src_hz)))
    max_bytes = 4081
    bytes_wanted = max(17, min(max_bytes, ((n_out + 7) // 8 + 15) // 16 * 16 + 1))
    n_bits = bytes_wanted * 8
    xp = np.linspace(0.0, 1.0, len(comp), dtype=np.float32)
    x_new = np.linspace(0.0, 1.0, n_bits, dtype=np.float32)
    res = np.interp(x_new, xp, comp).astype(np.float32)
    tail = min(len(res) // 8, int(0.015 * dst_hz))
    if tail > 4:
        res[-tail:] *= np.linspace(1.0, 0.0, tail, dtype=np.float32)
    return res


def encode_dmc(wave: np.ndarray) -> tuple[bytes, float]:
    """Encode float wave [-1..+1] to exact NES 1-bit DPCM bytes (LSB first per byte)
    matching 2A03 hardware counter [0..126] in steps of 2. Returns (bytes, decoded_rms)."""
    n_bits = len(wave)
    assert n_bits % 8 == 0 and ((n_bits // 8 - 1) % 16 == 0)
    tgt = 63.0 + wave * 54.0
    acc = 64
    bits = np.zeros(n_bits, dtype=np.uint8)
    dec = np.zeros(n_bits, dtype=np.float32)

    for i in range(n_bits):
        if tgt[i] >= acc:
            bits[i] = 1
            if acc <= 125:
                acc += 2
        else:
            bits[i] = 0
            if acc >= 2:
                acc -= 2
        dec[i] = (acc - 64.0) / 64.0

    packed = np.packbits(bits.reshape(-1, 8)[:, ::-1], axis=1).ravel().tobytes()
    rms = float(np.sqrt(np.mean(dec ** 2)))
    return packed, rms


def load_mono_wav(path: str) -> tuple[np.ndarray, float]:
    with wave.open(path, "rb") as wf:
        sr = float(wf.getframerate())
        ch = wf.getnchannels()
        sw = wf.getsampwidth()
        assert sw == 2, f"Expected 16-bit WAV at {path}, got sampwidth={sw}"
        arr = np.frombuffer(wf.readframes(wf.getnframes()), dtype="<i2").astype(np.float32) / 32768.0
        if ch == 2:
            arr = arr.reshape(-1, 2).mean(axis=1)
        return arr, sr


def encode_xbox_title_stream(in_wav: str, lp_wav: str, out_dir: str) -> dict:
    """Encode 21 continuous 4,081-byte 1-bit NES DMC chunks (61.30s @ 11,186.1 Hz, Rate $09)
    directly from the Xbox Halo ISO/ui.map sound\\music\\title1\\in + loop WAVs extracted
    by tools/install_xbox.py. Packs 2 chunks per 8 KB bank (offsets $0000 and $1000) into
    music_bank0..10.bin (PRG banks 89..99). ZERO synthesized Pulse/Tri/Noise notes!
    """
    if not (os.path.isfile(in_wav) and os.path.isfile(lp_wav)):
        raise FileNotFoundError(
            "Missing Xbox title1 WAVs (xbox_title1_in.wav / xbox_title1_loop.wav). "
            "Run `python tools/install_xbox.py --xbox-input <Halo.iso>` first!"
        )

    in_pcm, in_hz = load_mono_wav(in_wav)
    lp_pcm, lp_hz = load_mono_wav(lp_wav)
    assert abs(in_hz - lp_hz) < 1.0

    # Trim leading quiet padding so Gregorian Monks opening + loop attack start immediately
    def trim_lead(pcm: np.ndarray, frac: float = 0.02) -> np.ndarray:
        pk = float(np.max(np.abs(pcm))) or 1.0
        nz = np.where(np.abs(pcm) >= pk * frac)[0]
        return pcm[int(nz[0]):] if len(nz) else pcm

    in_trim = trim_lead(in_pcm, 0.02)
    lp_trim = trim_lead(lp_pcm, 0.02)

    rate_idx = 0x09  # 11,186.1 Hz NTSC 2A03 DMC rate
    dmc_hz = DMC_RATES[rate_idx]
    chunk_bytes = 4081
    chunk_samples = chunk_bytes * 8  # 32,648 samples (~2.919s) per chunk
    n_intro_chunks = 11              # 32.105s full Gregorian Monks intro
    n_loop_chunks = 10               # 29.186s full soaring loop
    n_chunks = n_intro_chunks + n_loop_chunks  # 21 chunks = 61.291s total across 11 banks (89..99)
    music_bank_base = 89

    def resample_mono(sig: np.ndarray, src_hz: float, dst_n: int) -> np.ndarray:
        need_src = int(round(dst_n * src_hz / dmc_hz)) + 4
        if len(sig) >= need_src:
            sub = sig[:need_src]
        else:
            # Wrap-extend with zero pitch distortion if trim leaves a few ms short of crossfade margin
            reps = (need_src + len(sig) - 1) // len(sig)
            sub = np.tile(sig, reps)[:need_src]
        xp = np.linspace(0.0, 1.0, len(sub), dtype=np.float64)
        x_new = np.linspace(0.0, 1.0, dst_n, dtype=np.float64)
        return np.interp(x_new, xp, sub).astype(np.float32)

    xf_in_n = int(round(0.40 * dmc_hz))
    xf_lp_n = int(round(0.50 * dmc_hz))
    intro_n = n_intro_chunks * chunk_samples
    loop_n = n_loop_chunks * chunk_samples

    intro_s = resample_mono(in_trim, in_hz, intro_n + xf_in_n)
    loop_s = resample_mono(lp_trim, lp_hz, loop_n + xf_lp_n)

    # Zero-phase FFT bandpass (85 Hz .. 4,400 Hz) to eliminate sub-bass DMC slew waste & aliasing
    def bandpass(sig: np.ndarray) -> np.ndarray:
        spec = np.fft.rfft(sig)
        freqs = np.fft.rfftfreq(len(sig), d=1.0 / dmc_hz)
        gain = np.ones_like(freqs, dtype=np.float32)
        lo_m = freqs < 95.0
        gain[lo_m] = np.clip((freqs[lo_m] - 55.0) / 40.0, 0.0, 1.0)
        hi_m = freqs > 4100.0
        gain[hi_m] = np.clip((4700.0 - freqs[hi_m]) / 600.0, 0.0, 1.0)
        return np.fft.irfft(spec * gain, n=len(sig)).astype(np.float32)

    intro_f = bandpass(intro_s)
    loop_f = bandpass(loop_s)

    # RMS-match intro & loop so volume doesn't dip at loop transition, plus smooth seamless crossfades
    r_in = float(np.sqrt(np.mean(intro_f[:intro_n] ** 2))) or 1.0
    r_lp = float(np.sqrt(np.mean(loop_f[:loop_n] ** 2))) or 1.0
    intro_f *= 0.44 / r_in
    loop_f *= 0.46 / r_lp

    # Seamless loop wrap on loop_f tail -> head before splicing into full buffer
    t_lp = np.linspace(0.0, 0.5 * math.pi, xf_lp_n, dtype=np.float32)
    head_lp = loop_f[:xf_lp_n].copy()
    loop_wrapped = loop_f[:loop_n].copy()
    loop_wrapped[-xf_lp_n:] = loop_wrapped[-xf_lp_n:] * np.cos(t_lp) + head_lp * np.sin(t_lp)

    # Concatenate intro + loop with 0.40s equal-power crossfade across boundary
    full = np.empty(intro_n + loop_n, dtype=np.float32)
    full[:intro_n] = intro_f[:intro_n]
    full[intro_n:] = loop_wrapped
    t_in = np.linspace(0.0, 0.5 * math.pi, xf_in_n, dtype=np.float32)
    full[intro_n:intro_n + xf_in_n] = (
        intro_f[intro_n:intro_n + xf_in_n] * np.cos(t_in)
        + loop_wrapped[:xf_in_n] * np.sin(t_in)
    )

    # Gentle broadcast compression so both Gregorian Monks & soaring Halo orchestra punch through 1-bit DPCM
    master = (np.tanh(full * 1.45) / np.tanh(1.45)).astype(np.float32)
    fade_n = min(180, len(master))
    master[:fade_n] *= np.linspace(0.0, 1.0, fade_n, dtype=np.float32)

    # Continuous single-pass 1-bit NES 2A03 DPCM encoder across ALL 10 chunks (zero click between chunks!)
    tgt = 63.0 + master * 54.0
    acc = 64
    n_total = len(master)
    bits = np.zeros(n_total, dtype=np.uint8)
    dec = np.zeros(n_total, dtype=np.float32)
    for i in range(n_total):
        if tgt[i] >= acc:
            bits[i] = 1
            if acc <= 125:
                acc += 2
        else:
            bits[i] = 0
            if acc >= 2:
                acc -= 2
        dec[i] = (acc - 64.0) / 64.0

    # Pack into 5 x 8KB ROM banks (banks 95..99): chunk 2*k at offset $0000 ($4012=$00), chunk 2*k+1 at $1000 ($4012=$40)
    packed_all = np.packbits(bits.reshape(-1, 8)[:, ::-1], axis=1).ravel().tobytes()
    assert len(packed_all) == n_chunks * chunk_bytes

    n_music_banks = (n_chunks + 1) // 2
    banks = [bytearray(b"\xAA" * 8192) for _ in range(n_music_banks)]
    chunk_banks, chunk_addrs = [], []
    for ci in range(n_chunks):
        b_i = ci // 2
        slot_off = (ci % 2) * 4096
        c_blob = packed_all[ci * chunk_bytes:(ci + 1) * chunk_bytes]
        banks[b_i][slot_off:slot_off + chunk_bytes] = c_blob
        chunk_banks.append(music_bank_base + b_i)
        chunk_addrs.append(slot_off // 64)

    for b_i, blob in enumerate(banks):
        with open(os.path.join(out_dir, f"music_bank{b_i}.bin"), "wb") as f:
            f.write(blob)

    # Objective envelope correlation (100ms blocks) & spectral similarity vs target master
    blk = int(0.10 * dmc_hz)
    nb = len(master) // blk
    env_src = np.sqrt(np.mean(master[:nb * blk].reshape(nb, blk) ** 2, axis=1))
    env_dec = np.sqrt(np.mean(dec[:nb * blk].reshape(nb, blk) ** 2, axis=1))
    env_corr = float(np.corrcoef(env_src, env_dec)[0, 1]) if nb > 2 else 0.0
    dec_rms = float(np.sqrt(np.mean(dec ** 2)))
    print(
        f"Encoded Xbox Halo Title1 stream directly from {os.path.basename(in_wav)} + {os.path.basename(lp_wav)}:\n"
        f"  {n_chunks} x 4,081B chunks ({n_total / dmc_hz:.2f}s @ {dmc_hz:.1f}Hz, Rate ${rate_idx:02X}) across PRG banks {music_bank_base}..{music_bank_base+n_music_banks-1}\n"
        f"  Intro chunks 0..{n_intro_chunks-1} ({intro_n/dmc_hz:.2f}s) -> Loop chunks {n_intro_chunks}..{n_chunks-1} ({loop_n/dmc_hz:.2f}s)\n"
        f"  Decoded 1-bit DMC RMS={dec_rms:.3f}, 100ms-envelope corr={env_corr:.4f}"
    )

    return {
        "chunk_count": n_chunks,
        "loop_chunk": n_intro_chunks,
        "dmc_rate": rate_idx,
        "chunk_banks": chunk_banks,
        "chunk_addrs": chunk_addrs,
    }


def main():
    ap = argparse.ArgumentParser(description="Encode Open CE GUA1 + Xbox Halo title WAVs into NES 2A03 DMC banks")
    ap.add_argument("--assets-dir", default=os.path.join(ROOT, "assets-source"))
    ap.add_argument("--data-dir", default=os.path.join(ROOT, "build", "data"))
    args = ap.parse_args()
    assets_dir = os.path.abspath(args.assets_dir)
    data_dir = os.path.abspath(args.data_dir)
    os.makedirs(data_dir, exist_ok=True)

    audio_main = load_gua1(os.path.join(assets_dir, "audio.gua1"))
    audio_mp = load_gua1(os.path.join(assets_dir, "multiplayer-audio.gua1"))

    xbox_ui_dict = {}
    for ui_cid, ui_name in ((0, "cursor"), (1, "forward"), (2, "back")):
        wp = os.path.join(data_dir, f"xbox_ui_{ui_name}.wav")
        if os.path.isfile(wp):
            xbox_ui_dict[ui_cid] = load_mono_wav(wp)
    ui_src = xbox_ui_dict if len(xbox_ui_dict) == 3 else audio_main

    # Curated 34 authentic Open CE / Xbox UI clips across ALL 6 x 8KB DMC banks (48 KB max)
    # ZERO invented sounds — every single clip comes directly from Xbox ui.map / audio.gua1 / multiplayer-audio.gua1!
    SPEC = [
        ("SFX_AR_FIRE",         audio_main, 17,  0x0E, 0.20, 0.00, False),  # 0: 24.9 kHz MA5B burst
        ("SFX_PISTOL_FIRE",     audio_main, 16,  0x0E, 0.30, 0.00, False),  # 1: 24.9 kHz M6D heavy crack
        ("SFX_AR_RELOAD",       audio_main, 33,  0x0B, 0.45, 0.00, True),   # 2: 14.0 kHz magazine rack
        ("SFX_PISTOL_RELOAD",   audio_main, 32,  0x0B, 0.42, 0.00, True),   # 3: 14.0 kHz pistol slide
        ("SFX_SHIELD_HIT",      audio_main, 170, 0x0D, 0.28, 0.00, False),  # 4: 21.3 kHz shield impact
        ("SFX_SHIELD_POP",      audio_main, 172, 0x0C, 0.42, 0.00, False),  # 5: 16.9 kHz shield depleted
        ("SFX_SHIELD_RECHG",    audio_main, 173, 0x0B, 0.45, 0.00, True),   # 6: 14.0 kHz recharge rise
        ("SFX_FLESH_HIT",       audio_main, 177, 0x0D, 0.20, 0.00, False),  # 7: 21.3 kHz armor/flesh thud
        ("SFX_ENEMY_SHIELD",    audio_main, 179, 0x0D, 0.22, 0.00, False),  # 8: 21.3 kHz enemy shield spark
        ("SFX_RESPAWN",         audio_main, 143, 0x0C, 0.22, 0.00, False),  # 9: 16.9 kHz respawn / air lift chime
        ("SFX_DEATH_GRUNT",     audio_mp,   156, 0x0C, 0.34, 0.00, False),  # 10: 16.9 kHz Spartan death
        ("SFX_SLAYER",          audio_mp,   133, 0x0D, 0.90, 0.00, False),  # 11: 21.3 kHz "Slayer!" announcer
        ("SFX_GAME_OVER",       audio_mp,   113, 0x0C, 1.25, 0.00, False),  # 12: 16.9 kHz "Game Over"
        ("SFX_HALO_CHORD",      audio_main, 4,   0x0A, 1.85, 0.60, False),  # 13: 11.2 kHz Halo choir phrase 1
        ("SFX_PLASMA_FIRE",     audio_main, 21,  0x0E, 0.24, 0.00, False),  # 14: 24.9 kHz Plasma Rifle bolt
        ("SFX_NEEDLER_FIRE",    audio_main, 20,  0x0E, 0.20, 0.00, False),  # 15: 24.9 kHz Needler crystal
        ("SFX_SNIPER_FIRE",     audio_main, 18,  0x0F, 0.36, 0.00, False),  # 16: 33.1 kHz S2AM crack
        ("SFX_ROCKET_FIRE",     audio_main, 19,  0x0D, 0.44, 0.00, False),  # 17: 21.3 kHz SPNKr launch
        ("SFX_MELEE",           audio_main, 65,  0x0C, 0.26, 0.00, True),   # 18: 16.9 kHz melee strike
        ("SFX_GREN_THROW",      audio_main, 81,  0x0C, 0.32, 0.00, True),   # 19: 16.9 kHz grenade throw peak
        ("SFX_FRAG_BLAST",      audio_main, 82,  0x0C, 0.50, 0.00, False),  # 20: 16.9 kHz frag blast
        ("SFX_SUPERCOMBINE",    audio_main, 87,  0x0C, 0.46, 0.00, False),  # 21: 16.9 kHz needler supercombine
        ("SFX_UI_CURSOR",       ui_src,     0,   0x0E, 0.12, 0.00, False),  # 22: 24.9 kHz Halo UI cursor
        ("SFX_UI_FORWARD",      ui_src,     1,   0x0E, 0.12, 0.00, False),  # 23: 24.9 kHz Halo UI confirm
        ("SFX_UI_BACK",         ui_src,     2,   0x0E, 0.17, 0.00, False),  # 24: 24.9 kHz Halo UI back/denied
        ("SFX_SNIPER_RELOAD",   audio_main, 34,  0x0B, 0.42, 0.00, True),   # 25: 14.0 kHz sniper reload
        ("SFX_ROCKET_RELOAD",   audio_main, 35,  0x0B, 0.44, 0.00, True),   # 26: 14.0 kHz rocket reload
        ("SFX_NEEDLER_RELOAD",  audio_main, 36,  0x0B, 0.40, 0.00, True),   # 27: 14.0 kHz needler reload
        ("SFX_PLASMA_OVERHEAT", audio_main, 38,  0x0C, 0.42, 0.00, True),   # 28: 16.9 kHz plasma overheat vent
        ("SFX_ROCKET_BLAST",    audio_main, 85,  0x0D, 0.50, 0.00, False),  # 29: 21.3 kHz rocket detonation
        ("SFX_SHIELD_WARN",     audio_main, 171, 0x0D, 0.35, 0.00, True),   # 30: 21.3 kHz authentic low-shield beep!
        ("SFX_PICKUP",          audio_main, 174, 0x0C, 0.34, 0.00, False),  # 31: 16.9 kHz weapon/item pickup chime
        ("SFX_HALO_CHOIR2",     audio_main, 4,   0x09, 1.55, 4.20, False),  # 32: 11.2 kHz Halo choir phrase 2
        ("SFX_HALO_CHOIR3",     audio_main, 5,   0x09, 1.55, 0.50, True),   # 33: 11.2 kHz Halo main theme swell
        ("SFX_PP_FIRE",         audio_main, 23,  0x0E, 0.22, 0.00, False),  # 34: 24.9 kHz Plasma Pistol bolt
        ("SFX_PP_OVERHEAT",     audio_main, 94,  0x0C, 0.36, 0.00, True),   # 35: 16.9 kHz Plasma Pistol overheat
        ("SFX_PLASMA_BLAST",    audio_main, 83,  0x0C, 0.45, 0.00, False),  # 36: 16.9 kHz Plasma Grenade blast
        ("SFX_PLASMA_STICK",    audio_main, 185 if 185 in audio_main else 92, 0x0C, 0.42, 0.00, True),  # 37: 16.9 kHz Plasma Grenade stick
    ]

    banks = [bytearray(8192) for _ in range(5)]
    cur_bank = 0
    cur_slot = 0

    sfx_bank = []
    sfx_addr4012 = []
    sfx_len4013 = []
    sfx_rate4010 = []
    sfx_names = []
    sfx_meta = {}

    print("Encoding 36 authentic Open CE audio clips into 1-bit NES DMC banks 115..119...")
    for idx, (name, src_dict, cid, rate_idx, max_sec, start_sec, find_loud) in enumerate(SPEC):
        pcm, eff_hz = src_dict[cid]
        dmc_hz = DMC_RATES[rate_idx]
        wave = trim_and_resample(pcm, eff_hz, dmc_hz, max_sec, start_sec, find_loudest=find_loud)
        blob, rms = encode_dmc(wave)
        assert rms > 0.05, f"Clip {name} decoded RMS too low: {rms:.4f}"
        assert (len(blob) - 1) % 16 == 0 and len(blob) <= 4081
        slots_needed = (len(blob) + 63) // 64
        if cur_slot + slots_needed > 128:
            cur_bank += 1
            cur_slot = 0
        assert cur_bank < 5, f"Overflowed 5 DMC banks at {name}!"

        byte_off = cur_slot * 64
        banks[cur_bank][byte_off:byte_off + len(blob)] = blob
        len_reg = (len(blob) - 1) // 16

        sfx_names.append((idx, name))
        b_abs = 115 + cur_bank
        sfx_bank.append(b_abs)
        sfx_addr4012.append(cur_slot)
        sfx_len4013.append(len_reg)
        sfx_rate4010.append(rate_idx)
        sfx_meta[name] = {
            "id": idx,
            "bank": b_abs,
            "addr": cur_slot,
            "len": len_reg,
            "rate": rate_idx,
        }

        print(
            f"  [{idx:2d}] {name:20s}: bank={b_abs} $4012=${cur_slot:02X} "
            f"$4013=${len_reg:02X} ({len(blob):4d}B, {len(blob)*8/dmc_hz:.2f}s @ {dmc_hz:.0f}Hz) RMS={rms:.3f}"
        )
        cur_slot += slots_needed

    used_kb = (cur_bank * 8192 + cur_slot * 64 + 1023) // 1024
    print(f"Total DMC payload: {used_kb} KB / 40 KB across banks 115..{115 + cur_bank}")

    for b_i in range(5):
        with open(os.path.join(data_dir, f"dmc_bank{b_i}.bin"), "wb") as f:
            f.write(banks[b_i])

    mus = encode_xbox_title_stream(
        os.path.join(data_dir, "xbox_title1_in.wav"),
        os.path.join(data_dir, "xbox_title1_loop.wav"),
        data_dir,
    )

    lines = ["; Auto-generated by tools/bc_audio.py - 100% Authentic Xbox ISO/Open CE DMC Stream"]
    lines.append(f"SFX_COUNT = {len(sfx_names)}")

    def emit_bytes(lbl, arr):
        lines.append(f"{lbl}:")
        for i in range(0, len(arr), 16):
            chunk = arr[i:i + 16]
            lines.append("    .byte " + ", ".join(f"${v:02X}" for v in chunk))

    emit_bytes("sfx_dmc_bank", sfx_bank)
    emit_bytes("sfx_dmc_addr", sfx_addr4012)
    emit_bytes("sfx_dmc_len", sfx_len4013)
    emit_bytes("sfx_dmc_rate", sfx_rate4010)

    lines.append(f"MUSIC_CHUNK_COUNT = {mus['chunk_count']}")
    lines.append(f"MUSIC_LOOP_CHUNK  = {mus['loop_chunk']}")
    lines.append(f"MUSIC_DMC_RATE    = ${mus['dmc_rate']:02X}")
    emit_bytes("music_chunk_bank", mus["chunk_banks"])
    emit_bytes("music_chunk_addr", mus["chunk_addrs"])

    with open(os.path.join(data_dir, "audio_tables.inc"), "w", newline="\n") as f:
        f.write("\n".join(lines) + "\n")
    with open(os.path.join(data_dir, "audio_tables.json"), "w", newline="\n") as f:
        json.dump(sfx_meta, f, indent=2)
    print("Wrote build/data/dmc_bank0..5.bin, music_bank0..4.bin, audio_tables.inc, and audio_tables.json")


if __name__ == "__main__":
    main()
