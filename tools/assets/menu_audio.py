#!/usr/bin/env python3
"""Private, opt-in full-PCM DMC conversion/transport prerequisite, NOT a ROM builder.

No note extraction, source trimming, normalization, invented parts, or inferred
permutation order. Encoding uses the NTSC clock and records byte-grid timing
error. Descriptors do not insert padding; replay requires continuous DAC state.
The current driver cannot stream these descriptors. Payloads/descriptor sequences
stay private; stdout is bounded aggregate metadata only.
"""
import argparse
from fractions import Fraction
import hashlib
import json
from pathlib import Path
import struct
import sys

ROOT = Path(__file__).resolve().parents[2]
CPU = Fraction(19687500, 11)
PERIODS = (428, 380, 340, 320, 286, 254, 226, 214, 190, 160, 142, 128, 106, 84, 72, 54)
BANK_SIZE = 8192
BANK_COUNT = 14                    # cfg/haloce.cfg: physical PRG 48..61, R6 $C000
MAX_RUN = 4081                     # $4013: 16*n+1 bytes
MAX_WAV = 32 << 20
LABELS = ('music-in', 'music-loop-0', 'music-loop-1', 'music-loop-2')


def wav_info(path):
    """Reject truncated RIFF/data, duplicate chunks and inconsistent PCM headers."""
    size = path.stat().st_size
    if not 44 <= size <= MAX_WAV:
        raise ValueError('PCM file size outside supported bounds')
    with path.open('rb') as stream:
        header = stream.read(12)
        if header[:4] != b'RIFF' or header[8:] != b'WAVE' or struct.unpack('<I', header[4:8])[0] + 8 != size:
            raise ValueError('Invalid or truncated PCM RIFF')
        fmt = data = None
        chunks = 0
        while stream.tell() < size:
            chunk = stream.read(8)
            if len(chunk) != 8:
                raise ValueError('Truncated PCM chunk header')
            kind, length = struct.unpack('<4sI', chunk)
            offset = stream.tell()
            end = offset + length + (length & 1)
            chunks += 1
            if end > size or chunks > 1024:
                raise ValueError('Invalid PCM chunk bounds')
            if kind == b'fmt ':
                if fmt is not None or length != 16:
                    raise ValueError('Unsupported or duplicate PCM format')
                fmt = struct.unpack('<HHIIHH', stream.read(16))
            elif kind == b'data':
                if data is not None or not length or length % 2:
                    raise ValueError('Invalid PCM data chunk')
                data = (offset, length)
            stream.seek(end)
        if fmt is None or data is None:
            raise ValueError('Missing PCM chunks')
        codec, channels, rate, byte_rate, alignment, bits = fmt
        if (codec, channels, alignment, bits) != (1, 1, 2, 16) or not 8000 <= rate <= 48000 or byte_rate != rate * 2:
            raise ValueError('Expected mono 16-bit PCM at 8..48 kHz')
    return dict(rate=rate, frames=data[1] // 2, offset=data[0], size=size)


def digest(path):
    h = hashlib.sha256()
    with path.open('rb') as stream:
        for block in iter(lambda: stream.read(65536), b''):
            h.update(block)
    return h.hexdigest()


def rate_hz(index):
    if type(index) is not int or not 0 <= index < len(PERIODS):
        raise ValueError('Invalid NTSC DMC rate index')
    return CPU / PERIODS[index]


def byte_boundary(frame, source_rate, index):
    """Nearest byte clock, ties up; at most four DMC ticks error, never frame-grid."""
    position = Fraction(frame, source_rate) * rate_hz(index) / 8
    return (2 * position.numerator + position.denominator) // (2 * position.denominator)


def run_lengths(nbytes):
    """Partition exact bytes into legal 16*n+1 runs, no internal/tail padding.

    Minimal descriptor count obeys count == nbytes (mod 16). Evenly distribute
    16-byte units so a greedy split cannot hide tiny final runs from budgeting.
    """
    if type(nbytes) is not int or nbytes <= 0:
        raise ValueError('DMC section must contain bytes')
    count = (nbytes + MAX_RUN - 1) // MAX_RUN
    count += (nbytes - count) % 16
    units, extra = divmod((nbytes - count) // 16, count)
    return [1 + 16 * (units + (i < extra)) for i in range(count)]


def pack_runs(lengths, resident_bytes, bank_limit=BANK_COUNT):
    """Conservative fresh-bank plan; existing effects must be budgeted separately."""
    if type(resident_bytes) is not int or not 0 <= resident_bytes < BANK_SIZE:
        raise ValueError('Invalid resident size')
    if type(bank_limit) is not int or not 1 <= bank_limit <= BANK_COUNT:
        raise ValueError('Invalid audio bank budget')
    used = []
    descriptors = []
    base = (resident_bytes + 63) & ~63
    for length in lengths:
        if type(length) is not int or not 1 <= length <= MAX_RUN or length % 16 != 1:
            raise ValueError('Invalid DMC run length')
        bank = next((i for i, end in enumerate(used) if ((end + 63) & ~63) + length <= BANK_SIZE), None)
        if bank is None:
            if len(used) >= bank_limit or base + length > BANK_SIZE:
                raise ValueError('DMC stream exceeds reserved audio banks')
            bank = len(used)
            used.append(base)
        offset = (used[bank] + 63) & ~63
        descriptors.append(dict(bank=bank, address=offset // 64, length=(length - 1) // 16, bytes=length))
        used[bank] = offset + length
    return descriptors, used


def _numpy():
    # Same local dependency location used by build_audio.py. Never downloads.
    import site
    sys.path.append(site.getusersitepackages())
    import numpy
    return numpy


def encode(path, index, loop_start_frame=None):
    """Encode all decoded PCM as a continuous delta stream starting at DAC 64.

    A loop is only transportable if its natural final DAC equals its entry DAC.
    We do not force a closing cadence/fade/reset. The caller must check the
    reported closure and timing error; this result never enables ROM playback.
    """
    info = wav_info(path)
    rate = rate_hz(index)
    frames = info['frames']
    if loop_start_frame is not None and (type(loop_start_frame) is not int or not 0 <= loop_start_frame < frames):
        raise ValueError('Invalid source-frame loop boundary')
    nbytes = byte_boundary(frames, info['rate'], index)
    loop_byte = None if loop_start_frame is None else byte_boundary(loop_start_frame, info['rate'], index)
    if nbytes < 1 or loop_byte is not None and loop_byte >= nbytes:
        raise ValueError('Source section collapses on DMC byte clock')
    if nbytes > BANK_COUNT * BANK_SIZE:
        raise ValueError('Full PCM exceeds even the raw reserved-bank ceiling; no truncation permitted')
    source_hash = digest(path)
    np = _numpy()
    with path.open('rb') as stream:
        stream.seek(info['offset'])
        pcm = stream.read(frames * 2)
    if len(pcm) != frames * 2:
        raise ValueError('PCM changed or truncated during conversion')
    source = np.frombuffer(pcm, '<i2').astype(np.float64) / 32768.0
    # Fixed 127-tap windowed sinc, unity DC gain, no loudness processing.
    # Cutoff .45*min(source,target); stopband is not an ideal Nyquist wall.
    cutoff = .45 * min(float(rate), info['rate'])
    taps = np.arange(127) - 63
    kernel = np.sinc(2 * cutoff / info['rate'] * taps) * np.hamming(127)
    kernel /= kernel.sum()
    source = np.convolve(np.pad(source, (63, 63), mode='edge'), kernel, mode='valid')
    positions = np.arange(nbytes * 8) * (info['rate'] / float(rate))
    target = 64 + 40 * np.interp(positions, np.arange(frames), source)
    payload = bytearray(nbytes)
    level = 64
    loop_level = 64 if loop_byte == 0 else None
    for i, sample in enumerate(target):
        if loop_byte is not None and i == loop_byte * 8:
            loop_level = level
        if sample > level:
            payload[i >> 3] |= 1 << (i & 7)
            if level <= 125:
                level += 2
        elif level >= 2:
            level -= 2
    sections = ([loop_byte] if loop_byte else []) + [nbytes - (loop_byte or 0)]
    lengths = [length for section in sections for length in run_lengths(section)]
    error = Fraction(nbytes * 8, 1) / rate - Fraction(frames, info['rate'])
    loop_error = None if loop_byte is None else Fraction(loop_byte * 8, 1) / rate - Fraction(loop_start_frame, info['rate'])
    if digest(path) != source_hash:
        raise ValueError('PCM changed during conversion')
    report = dict(schema='halo-nes-private-menu-dmc/1', runtime_ready=False,
        source_sha256=source_hash, payload_sha256=hashlib.sha256(payload).hexdigest(),
        source_frames=frames, source_rate=info['rate'], source_seconds=frames / info['rate'],
        rate_index=index, dmc_hz=float(rate), bytes=nbytes, descriptors=len(lengths),
        min_run_ms=min(lengths) * 8000 / float(rate),
        duration_error_us=float(error * 1000000), loop_error_us=None if loop_error is None else float(loop_error * 1000000),
        loop_period_error_us=None if loop_error is None else float((error - loop_error) * 1000000),
        loop_byte=loop_byte, loop_descriptor=None if loop_byte is None else (len(run_lengths(loop_byte)) if loop_byte else 0),
        initial_dac=64, final_dac=level, loop_dac=loop_level,
        loop_closed=None if loop_byte is None else level == loop_level,
        lowpass_hz=cutoff, peak_dac_deviation=40, padding_bytes=0,
        limitations='lossy 1-bit delta, finite lowpass, byte-clock timing quantization; no streaming driver or source sequence proof')
    return bytes(payload), lengths, report


def verify_local():
    """Read only owned local copies and receipts; print no source/descriptor sequence."""
    source = ROOT / 'private/audio-src'
    infos = [wav_info(source / (label + '.wav')) for label in LABELS]
    hashes = [digest(source / (label + '.wav')) for label in LABELS]
    seconds = sum(Fraction(info['frames'], info['rate']) for info in infos)
    layout_path = ROOT / 'build/audio_layout.json'
    layout = None
    if layout_path.is_file():
        if layout_path.stat().st_size > 1 << 20:
            raise ValueError('Layout receipt exceeds bounds')
        layout = json.loads(layout_path.read_text())
        uses = layout['bank_use']
        if not isinstance(uses, list) or not 1 <= len(uses) <= BANK_COUNT or any(type(n) is not int or not 0 <= n <= BANK_SIZE for n in uses):
            raise ValueError('Invalid existing bank receipt')
        resident = layout['resident_bytes']
        if type(resident) is not int or not 0 <= resident < BANK_SIZE:
            raise ValueError('Invalid existing resident receipt')
        slack = sum(BANK_SIZE - ((n + 63) & ~63) for n in uses) + (BANK_COUNT - len(uses)) * (BANK_SIZE - ((resident + 63) & ~63))
    else:
        resident = slack = None
    measurements = []
    for index in (0, 10, 15):
        rate = rate_hz(index)
        size = sum(byte_boundary(info['frames'], info['rate'], index) for info in infos)
        measurements.append(dict(rate_index=index, hz=round(float(rate), 3), bytes=size,
            raw_bank_lower_bound=(size + BANK_SIZE - 1) // BANK_SIZE,
            max_run_seconds=round(MAX_RUN * 8 / float(rate), 6),
            dma_stall_percent_upper=round(100 * 4 / (8 * PERIODS[index]), 4),
            existing_slack_seconds_upper=None if slack is None else round(slack * 8 / float(rate), 3)))
    return dict(schema='halo-nes-menu-feasibility/1', runtime_ready=False,
        source_files=len(infos), total_decoded_seconds=round(float(seconds), 6),
        source_set_sha256=hashlib.sha256(''.join(sorted(hashes)).encode('ascii')).hexdigest(),
        reserved_banks=BANK_COUNT, reserved_bytes=BANK_COUNT * BANK_SIZE,
        existing_resident_bytes=resident, existing_slack_bytes_upper=slack,
        measurements=measurements, source_sequence_verified=False,
        note='Stored inputs counted once, not asserted playback order; bank/slack lower/upper bounds exclude new tables, alignment, effects coexistence and stream code')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument('--verify-local', action='store_true')
    action.add_argument('--encode-local', choices=LABELS)
    parser.add_argument('--rate-index', type=int, default=0)
    parser.add_argument('--loop-start-frame', type=int)
    args = parser.parse_args()
    try:
        if args.verify_local:
            result = verify_local()
        else:
            path = ROOT / 'private/audio-src' / (args.encode_local + '.wav')
            # Conversion requires an extractor receipt, not an ownership assertion.
            manifest = path.parent / 'manifest.json'
            if not manifest.is_file() or manifest.stat().st_size > 1 << 20:
                raise ValueError('Missing bounded extractor provenance receipt')
            rows = json.loads(manifest.read_text())['sounds']
            matches = [row for row in rows if row.get('label') == args.encode_local and row.get('sha256') == digest(path)]
            if len(matches) != 1:
                raise ValueError('PCM does not match extractor provenance receipt')
            payload, lengths, result = encode(path, args.rate_index, args.loop_start_frame)
            if result['source_sha256'] != matches[0]['sha256']:
                raise ValueError('PCM changed since provenance validation')
            # This is a private intermediate, NOT src/gen/audio or an installer input.
            out = ROOT / 'private/audio-preview/menu-dmc'
            out.mkdir(parents=True, exist_ok=True)
            (out / (args.encode_local + '.dmc')).write_bytes(payload)
            (out / (args.encode_local + '.json')).write_text(json.dumps(dict(result, run_lengths=lengths, provenance=matches[0]), indent=2) + '\n')
            # Do not print loop offsets/DAC state or descriptor arrays.
            result = {key: result[key] for key in ('schema', 'runtime_ready', 'source_sha256', 'payload_sha256', 'source_seconds', 'dmc_hz', 'bytes', 'descriptors', 'min_run_ms', 'duration_error_us', 'loop_error_us', 'loop_period_error_us', 'loop_closed', 'lowpass_hz', 'limitations')}
        print(json.dumps(result, sort_keys=True))
    except (OSError, ValueError, KeyError, TypeError, ImportError):
        # Avoid media contents, exception reprs, and personal paths in stdout.
        print('Menu PCM prerequisite failed: missing/invalid local input, receipt or dependency', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
