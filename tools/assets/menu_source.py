#!/usr/bin/env python3
"""Privately qualify/bake whole UI title branches; not a streaming ROM builder.

Explicit local cache/definition environment is required. No sibling-project
fallback, guessed filename sequence, excerpt, note extraction or seam repair.
Only aggregate diagnostics leave private/menu-source. Source-only builds must
fail closed until storage, source-use semantics and runtime are all qualified.
"""
import argparse
import hashlib
import json
import math
import os
from pathlib import Path
import re
import struct
import sys
import wave

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(Path(__file__).resolve().parent))
BANK_BYTES, AUDIO_BANKS = 8192, 14
TITLE_START = r'sound\music\title1\in'
TITLE_LOOP = r'sound\music\title1\loops'
ROLES = ('start', 'loop', 'end', 'alternate loop', 'alternate end')


def save(path, value):
    path.write_text(json.dumps(value, indent=2, sort_keys=True, allow_nan=False) + '\n')


def metadata(c, kind, at, budget, depth=0):
    """Read tag parameters/dependencies, never embed sample/data arrays in JSON."""
    budget[0] -= 1
    if depth > 8 or budget[0] < 0:
        raise ValueError('Source graph exceeds structural bound')
    result = {}
    for offset, f in c.defs.fields(kind):
        a = at + offset
        if f.kind == 'pad':
            continue
        if f.kind == 'TagDependency':
            tag = c.dependency(a)
            result[f.name] = None if tag is None else dict(group=tag.group_name, name=tag.name, id=tag.datum & 0xffffffff)
        elif f.kind == 'TagReflexive':
            result[f.name] = [metadata(c, f.struct, row, budget, depth + 1) for row in c.block(a, f.struct, 1024)]
        elif f.kind == 'TagDataOffset':
            count = struct.unpack('<i', c.read(a, 4))[0]
            if not 0 <= count <= 32 << 20:
                raise ValueError('Source data size exceeds bound')
            result[f.name] = dict(bytes=count)
        elif f.kind == 'prim':
            raw = c.read(a, f.size * f.count)
            if f.type == 'TagString':
                value = raw.split(b'\0', 1)[0].decode('latin1')
            elif f.type in ('float', 'Fraction', 'Angle'):
                values = struct.unpack('<' + 'f' * f.count, raw)
                if any(not math.isfinite(v) for v in values):
                    raise ValueError('Nonfinite source parameter')
                value = values[0] if f.count == 1 else list(values)
            else:
                values = [int.from_bytes(raw[i:i + f.size], 'little', signed=f.type in ('int8', 'int16', 'int32', 'Index')) for i in range(0, len(raw), f.size)]
                value = values[0] if f.count == 1 else values
            result[f.name] = value
        else:
            raise ValueError('Unsupported source metadata field')
    return result


def existing_layout(root):
    """Measure actual current bank images/tables, not historical occupancy docs.

    Keep every nonzero byte AND every DMA extent, including trailing zeroes.
    The common prefix is conservative, not asserted exact resident occupancy.
    No generated melody/sample/descriptor sequence is returned in diagnostics.
    """
    gen = root / 'src/gen/audio'
    pairs = re.findall(r'^([A-Z_0-9]+)\s*=\s*(\$?)([0-9A-Fa-f]+)\s*$', (gen / 'layout.inc').read_text(), re.M)
    eq = {name: int(value, 16 if dollar else 10) for name, dollar, value in pairs}
    if len(eq) != len(pairs):
        raise ValueError('Duplicate existing layout equate')
    count = eq['AUDIO_BANK_COUNT']
    if not 1 <= count <= AUDIO_BANKS:
        raise ValueError('Invalid existing audio bank count')
    banks = [(gen / ('bank%d.bin' % i)).read_bytes() for i in range(count)]
    if any(len(b) != BANK_BYTES for b in banks):
        raise ValueError('Invalid existing bank size')
    prefix = next((i for i in range(BANK_BYTES) if any(b[i] != banks[0][i] for b in banks)), BANK_BYTES)
    extents, payloads = set(), {}

    def table(key, index, limit=BANK_BYTES):
        offset = eq['RES_' + key] - 0xc000 + index
        if not 0 <= offset < limit:
            raise ValueError('Existing table outside resident window')
        return banks[0][offset]

    if not 1 <= eq['AUDIO_DMC_COUNT'] <= 128:
        raise ValueError('Invalid existing DMC count')
    for i in range(eq['AUDIO_DMC_COUNT']):
        bank, address, length = table('DMC_BANK', i), table('DMC_ADDR', i) * 64, table('DMC_LEN', i) * 16 + 1
        if bank >= count or address + length > BANK_BYTES or table('DMC_RATE', i) > 15:
            raise ValueError('Existing DMC fetch outside bank or invalid rate')
        prefix = min(prefix, address)
        extents.add((bank, address, length))
        payloads[hashlib.sha256(banks[bank][address:address + length]).hexdigest()] = length
    prefix = (prefix // 64) * 64
    if not 0 < prefix < BANK_BYTES or any(not 0 <= v - 0xc000 < prefix for k, v in eq.items() if k.startswith('RES_')):
        raise ValueError('Cannot establish identical resident table prefix')
    for name in ('BANK', 'ADDR', 'LEN', 'RATE', 'PRIO'):
        table('DMC_' + name, eq['AUDIO_DMC_COUNT'] - 1, prefix)
    # Verify all queued APU SFX streams remain in the shared prefix too.
    if not 1 <= eq['AUDIO_SFX_COUNT'] <= 32:
        raise ValueError('Invalid existing SFX count')
    for i in range(eq['AUDIO_SFX_COUNT']):
        for key in ('SFX_CHAN', 'SFX_PRIO'):
            table(key, i, prefix)
        at = table('SFX_LO', i, prefix) + 256 * table('SFX_HI', i, prefix) - 0xc000
        for _ in range(1024):
            if not 0 <= at < prefix:
                raise ValueError('SFX stream outside identical prefix')
            if banks[0][at] == 0:
                break
            if at + 4 > prefix:
                raise ValueError('Truncated SFX stream')
            at += 4
        else:
            raise ValueError('Unterminated SFX stream')
    ends = [max(prefix, len(b.rstrip(b'\0'))) for b in banks]
    for bank, address, length in extents:
        ends[bank] = max(ends[bank], address + length)
    report = dict(banks=count, shared_prefix_bytes=prefix, live_bytes=sum(ends),
        dmc_entries=eq['AUDIO_DMC_COUNT'], distinct_sample_extents=len(extents),
        distinct_dmc_bytes=sum(n for _, _, n in extents), deduplicated_dmc_bytes=sum(payloads.values()),
        trailing_slack_bytes=sum(BANK_BYTES - ((n + 63) & ~63) for n in ends),
        additional_banks=AUDIO_BANKS-count,
        bank_set_sha256=hashlib.sha256(b''.join(banks)).hexdigest(),
        layout_sha256=hashlib.sha256((gen / 'layout.inc').read_bytes()).hexdigest())
    return report, ends


def literal_budget(existing_bytes, source_bytes):
    """Optimistic literal-storage bound: no residents, tables, alignment or code."""
    if any(type(n) is not int or n < 0 for n in (existing_bytes, source_bytes)):
        raise ValueError('Invalid literal byte budget')
    total = existing_bytes + source_bytes
    return dict(optimistic_literal_bytes=total, reserved_bytes=BANK_BYTES * AUDIO_BANKS,
                optimistic_literal_deficit=max(0, total - BANK_BYTES * AUDIO_BANKS))


def append_plan(lengths, ends, prefix):
    """Try actual existing tails + unused banks without overwriting any live byte."""
    if (type(prefix) is not int or not 0 < prefix < BANK_BYTES or prefix % 64 or
            not 1 <= len(ends) <= AUDIO_BANKS or
            any(type(n) is not int or not prefix <= n <= BANK_BYTES for n in ends)):
        raise ValueError('Invalid preserved layout bounds')
    used = list(ends)
    descriptors = []
    for length in lengths:
        if type(length) is not int or not 1 <= length <= 4081 or length % 16 != 1:
            raise ValueError('Illegal source run')
        bank = next((i for i, end in enumerate(used) if ((end + 63) & ~63) + length <= BANK_BYTES), None)
        if bank is None:
            if len(used) == AUDIO_BANKS or prefix + length > BANK_BYTES:
                return None
            bank = len(used)
            used.append(prefix)
        offset = (used[bank] + 63) & ~63
        descriptors.append(dict(bank=bank, address=offset // 64, length=(length - 1) // 16))
        used[bank] = offset + length
    return descriptors


def bake_candidates(graphs, sounds, out, existing, ends):
    """Explicit SINGLE loop-branch candidates; never claim all-branch semantics."""
    from menu_audio import encode, digest, wav_info
    targets = [g for g in graphs if any(t['start'] and t['loop'] and t['start']['name'] == TITLE_START and t['loop']['name'] == TITLE_LOOP for t in g['fields']['tracks'])]
    if len(targets) != 1:
        raise ValueError('No unique title source track')
    graph = targets[0]
    tracks = graph['fields']['tracks']
    if len(tracks) != 1 or graph['fields']['detail sounds']:
        raise ValueError('Candidate requires unsupported simultaneous sources')
    track = tracks[0]
    if any(track[role] for role in ('end', 'alternate loop', 'alternate end')) or track['gain'] != 1 or track['fade in duration'] != 0:
        raise ValueError('Candidate requires additional gain/fade/branch semantics')
    by_id = {s['id']: s for s in sounds}
    start, loop = by_id[track['start']['id']], by_id[track['loop']['id']]
    for sound in (start, loop):
        f = sound['fields']
        if len(f['pitch ranges']) != 1 or f['pitch ranges'][0]['natural pitch'] != 1 or f['skip fraction'] != 0 or f['random gain modifier'] != 1:
            raise ValueError('Candidate requires additional source selection semantics')
        if any(p['gain'] != 1 or p['skip fraction'] != 0 for p in f['pitch ranges'][0]['permutations']):
            raise ValueError('Candidate requires permutation gain/skip semantics')
    if len(start['decoded']) != 1:
        raise ValueError('Multiple intro branches are not supported by candidate baker')
    reports = []
    for branch in loop['decoded']:
        intro = start['decoded'][0]
        rows = (intro, branch)
        if intro['rate'] != branch['rate']:
            raise ValueError('Source rates differ; no implicit resampling recipe')
        path = out / ('candidate-%02d.wav' % branch['permutation'])
        with wave.open(str(path), 'wb') as w:
            w.setparams((1, 2, intro['rate'], 0, 'NONE', 'NONE'))
            for row in rows:
                src = out / row['file']
                if digest(src) != row['sha256'] or wav_info(src)['frames'] != row['frames']:
                    raise ValueError('Decoded source changed before candidate bake')
                with wave.open(str(src), 'rb') as r:
                    w.writeframes(r.readframes(row['frames']))
        payload, lengths, report = encode(path, 0, intro['frames'])
        # A private converted-DMC preview, NOT an actual-APU capture or audition.
        preview = bytearray()
        level = report['initial_dac']
        for byte in payload:
            for bit in range(8):
                if byte & (1 << bit):
                    if level <= 125:
                        level += 2
                elif level >= 2:
                    level -= 2
                preview.extend(struct.pack('<h', (level - 64) * 400))
        if level != report['final_dac']:
            raise ValueError('Preview DAC reconstruction mismatch')
        with wave.open(str(path.with_name(path.stem + '-dmc-preview.wav')), 'wb') as w:
            w.setparams((1, 2, round(report['dmc_hz']), 0, 'NONE', 'NONE'))
            w.writeframes(preview)
        path.with_suffix('.dmc').write_bytes(payload)
        plan = append_plan(lengths, ends, existing['shared_prefix_bytes'])
        report.update(literal_budget(existing['deduplicated_dmc_bytes'], len(payload)))
        report.update(branch_id=branch['permutation'], title_graph_id=graph['id'],
                      supported_source_subset='whole start plus ONE whole loop permutation; not unrestricted original selection',
                      all_source_branches_supported=False, source_usage_verified=False,
                      current_layout_fit=plan is not None, source_components_sha256=[r['sha256'] for r in rows])
        save(path.with_suffix('.transport.json'), dict(report=report, run_lengths=lengths, descriptors=plan))
        reports.append(report)
    return reports


def inspect_local():
    if not os.environ.get('HALO_NES_XBOX_MAPS') or not os.environ.get('INVADER_DEFINITIONS'):
        raise ValueError('Explicit cache and definition environment is required')
    from halo_load import Cache, sha
    import map_cache
    from extract_sounds import decode
    map_cache.MAX_MAP_BYTES = map_cache.MAX_MAP_FILE_BYTES = 192 << 20
    c = Cache('ui', folder=Path(os.environ['HALO_NES_XBOX_MAPS']))
    source_hash = sha(c.path)
    validated = map_cache.read_xbox_map(c.path)
    if hashlib.sha256(validated).digest() != hashlib.sha256(c.cache.data).digest():
        raise ValueError('Cache readers disagree')
    del validated
    # The existing decoder's hard-coded layouts must agree with local definitions.
    layouts = {'Sound': (164, {'sample rate': 6, 'channel count': 108, 'format': 110, 'pitch ranges': 152}),
               'SoundPitchRange': (72, {'actual permutation count': 44, 'permutations': 60}),
               'SoundPermutation': (124, {'format': 40, 'next permutation index': 42, 'samples': 64})}
    for kind, (size, fields) in layouts.items():
        if c.defs.size(kind) != size or any(c.fields(kind)[key] != offset for key, offset in fields.items()):
            raise ValueError('Decoder layout differs from local definitions')
    out = ROOT / 'private/menu-source'
    out.mkdir(parents=True, exist_ok=True)
    graphs, sound_ids = [], set()
    for tag in c.tags('lsnd'):
        row = dict(id=tag.datum & 0xffffffff, name=tag.name, fields=metadata(c, 'SoundLooping', tag.address, [10000]))
        for track in row['fields']['tracks']:
            for role in ROLES:
                if track[role]:
                    sound_ids.add(track[role]['id'])
        graphs.append(row)
    sounds = []
    for tag in c.tags('snd!'):
        if tag.datum & 0xffffffff not in sound_ids:
            continue
        fields = metadata(c, 'Sound', tag.address, [10000])
        count = sum(pr['actual permutation count'] for pr in fields['pitch ranges'])
        if not 1 <= count <= 64:
            raise ValueError('Unsupported whole permutation count')
        decoded = []
        for index in range(count):
            rate, pcm, total = decode(c.cache, tag, index)  # follows complete next chains; rejects cycles
            if total != count or len(pcm) % 2:
                raise ValueError('Decoder permutation count mismatch')
            path = out / ('sound-%08x-%02d.wav' % (tag.datum & 0xffffffff, index))
            with wave.open(str(path), 'wb') as w:
                w.setparams((1, 2, rate, 0, 'NONE', 'NONE'))
                w.writeframes(pcm)
            decoded.append(dict(permutation=index, frames=len(pcm) // 2, rate=rate, seconds=len(pcm) / (2 * rate), sha256=sha(path), file=path.name))
        sounds.append(dict(id=tag.datum & 0xffffffff, name=tag.name, fields=fields, decoded=decoded))
    definition_dir = Path(os.environ['INVADER_DEFINITIONS'])
    definition_hashes = {p.name: sha(p) for p in sorted(definition_dir.glob('*.json'))}
    existing, ends = existing_layout(ROOT)
    candidates = bake_candidates(graphs, sounds, out, existing, ends)
    if sha(c.path) != source_hash or any(sha(definition_dir / name) != h for name, h in definition_hashes.items()):
        raise ValueError('Source or definitions changed during qualification')
    receipt = dict(schema='halo-nes-private-menu-source/2', source_sha256=source_hash,
        definition_hashes=definition_hashes, graphs=graphs, sounds=sounds, existing_audio=existing,
        candidates=candidates, runtime_ready=False, ui_script_sequence_verified=False,
        holds=['literal source branches do not fit preserved current audio layout',
               'UI script usage/selection semantics not yet qualified',
               'continuous DMC IRQ transport and playback/transition verification not implemented'])
    save(out / 'receipt.json', receipt)
    return dict(schema='halo-nes-menu-source/2', runtime_ready=False, cache_version=c.version,
        source_sha256=source_hash, receipt_sha256=sha(out / 'receipt.json'),
        looping_sound_tags=len(graphs), decoded_permutations=sum(len(s['decoded']) for s in sounds),
        decoded_seconds=round(sum(d['seconds'] for s in sounds for d in s['decoded']), 6),
        existing_audio=existing,
        candidates=[{key: r[key] for key in ('branch_id', 'source_sha256', 'payload_sha256', 'source_seconds', 'bytes', 'descriptors', 'dmc_hz', 'duration_error_us', 'loop_period_error_us', 'loop_closed', 'current_layout_fit', 'optimistic_literal_bytes', 'optimistic_literal_deficit')} for r in candidates],
        holds=receipt['holds'])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--inspect-local', action='store_true', required=True)
    parser.add_argument('--require-runtime', action='store_true', help='fail closed instead of building a legacy-theme ROM')
    args = parser.parse_args()
    try:
        result = inspect_local()
    except (ValueError, OSError, KeyError, AssertionError, IndexError) as exc:
        out = ROOT / 'private/menu-source'
        out.mkdir(parents=True, exist_ok=True)
        save(out / 'failure.json', dict(error_type=type(exc).__name__, detail=str(exc)))
        print(json.dumps(dict(runtime_ready=False, error_type=type(exc).__name__, hold='Source qualification failed; private failure receipt written')))
        return 1
    print(json.dumps(result, sort_keys=True))
    return 2 if args.require_runtime and not result['runtime_ready'] else 0


if __name__ == '__main__':
    raise SystemExit(main())
