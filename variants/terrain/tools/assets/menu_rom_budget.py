#!/usr/bin/env python3
"""Audit existing MMC3 physical PRG tails for private source DMC planning.

Read the *linked* map, its exact config and the installed ROM (including packed
base/terrain extents), not just a bank-count estimate. Never print sample bytes,
source sequences or descriptors. This is a storage proof, NOT a runtime gate.
R6 in PRG mode 1 may map game banks at C000 independently of R7 at A000.
"""
import hashlib
import json
from pathlib import Path
import re
import sys

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[2]
BANK_SIZE = 8192
# Optical/mapper probes, all renderer/geometry reservations, loading UI, fixed
# code/vectors. Do not infer these are free from fill bytes or a missing segment.
RESERVED = frozenset({13, 34, *range(35, 48), 62, 63})
MAX_RUN = 4081


def sha(data):
    return hashlib.sha256(data).hexdigest()


def bounded(path, maximum):
    if not 0 < path.stat().st_size <= maximum:
        raise ValueError('Input size outside audit bound')
    return path.read_bytes()


def linked_ends(text, config):
    """Map segment ends to physical offsets using this build's ld65 config.

    Preserve alignment holes and all terminal zero/FF bytes in live segments.
    Unrecognized map rows/configs fail closed; non-PRG RAM/CHR/overlay outputs
    are not candidates. Return one conservative high-water mark per bank.
    """
    memory = {}
    for name, body in re.findall(r'^\s*(\w+):\s*([^;{}]+);', config.split('SEGMENTS', 1)[0], re.M):
        start = re.search(r'\bstart\s*=\s*\$([0-9a-f]+)', body, re.I)
        bank = re.search(r'\bbank\s*=\s*(\d+)', body)
        if bank:
            if not start or name in memory:
                raise ValueError('Ambiguous physical PRG config')
            number = int(bank[1])
            if not 0 <= number < 64:
                raise ValueError('Physical PRG bank outside MMC3 ROM')
            memory[name] = (number, int(start[1], 16))
    if len(memory) != 64 or {b for b, _ in memory.values()} != set(range(64)):
        raise ValueError('Expected all 64 physical PRG banks')
    loads = dict(re.findall(r'^\s*(\w+):\s*load\s*=\s*(\w+)', config.split('SEGMENTS', 1)[1], re.M))
    try:
        section = text.split('Segment list:', 1)[1].split('Exports list', 1)[0]
    except IndexError:
        raise ValueError('Missing ld65 segment list') from None
    ends, seen = [0] * 64, set()
    for line in section.splitlines():
        match = re.fullmatch(r'\s*(\w+)\s+([0-9A-Fa-f]{6})\s+([0-9A-Fa-f]{6})\s+([0-9A-Fa-f]{6})\s+([0-9A-Fa-f]+)\s*', line)
        if not match:
            if line.strip() and not line.strip().startswith(('Name', '-')):
                raise ValueError('Unrecognized ld65 segment row')
            continue
        name, first, last, size, _ = match.groups()
        if name in seen or name not in loads:
            raise ValueError('Duplicate or unmapped linked segment')
        seen.add(name)
        if loads[name] not in memory:
            continue
        bank, base = memory[loads[name]]
        first, last, size = int(first, 16), int(last, 16), int(size, 16)
        if not size:
            continue
        if last - first + 1 != size or not base <= first <= last < base + BANK_SIZE:
            raise ValueError('Linked segment outside physical bank')
        ends[bank] = max(ends[bank], last + 1 - base)
    if not seen:
        raise ValueError('Empty ld65 segment list')
    return ends


def inventory(rom, map_text, config, audio_images, audio_ends):
    """Private extents; caller may serialize privately, never print this return.

    Audio incbins occupy a full bank in ld65. Shorten *only* after exact image
    equality and an independently audited resident/DMA high-water mark. For all
    other banks take max(linked end, actual non-fill end), including post-link
    packed extents not represented by a map segment.
    """
    if (len(rom) != 16 + 64 * BANK_SIZE + 0x40000 or rom[:4] != b'NES\x1a'
            or rom[4:6] != bytes((32, 32)) or rom[6] >> 4 != 4 or rom[6] & 4
            or rom[7] not in (0, 8) or rom[8:10] != b'\x00\x00'):
        raise ValueError('Expected unchanged mapper-4 512K PRG/256K CHR ROM')
    if not 1 <= len(audio_images) <= 14 or len(audio_images) != len(audio_ends):
        raise ValueError('Invalid preserved audio image set')
    ends = linked_ends(map_text, config)
    for bank in range(64):
        image = rom[16 + bank * BANK_SIZE:16 + (bank + 1) * BANK_SIZE]
        ends[bank] = max(ends[bank], len(image.rstrip(b'\xff')))
    for i, (image, end) in enumerate(zip(audio_images, audio_ends)):
        if (len(image) != BANK_SIZE or type(end) is not int or not 0 < end <= BANK_SIZE
                or image != rom[16 + (48+i)*BANK_SIZE:16 + (49+i)*BANK_SIZE]):
            raise ValueError('Generated audio and linked ROM differ; rebuild before budgeting')
        if any(image[end:]):
            raise ValueError('Audio tail contains unaccounted data')
        ends[48+i] = end
    return [(bank, (end + 63) & ~63, BANK_SIZE)
            for bank, end in enumerate(ends) if bank not in RESERVED and ((end + 63) & ~63) < BANK_SIZE]


def plan_runs(lengths, extents):
    """Best-fit append into proven tails; exact legal runs, no byte padding.

    Result is physical bank / DMC address / DMC length / byte count. The address
    is in the R6 C000 view, regardless of that bank's original linker address.
    A failed heuristic is not a mathematical impossibility certificate.
    """
    used = {}
    for bank, start, stop in extents:
        if (type(bank) is not int or not 0 <= bank < 62 or bank in RESERVED or bank in used
                or type(start) is not int or start % 64 or not 0 <= start <= stop == BANK_SIZE):
            raise ValueError('Invalid or overlapping tail extent')
        used[bank] = start
    result = [None] * len(lengths)
    for i, length in sorted(enumerate(lengths), key=lambda pair: -pair[1]):
        if type(length) is not int or not 1 <= length <= MAX_RUN or length % 16 != 1:
            raise ValueError('Illegal DMC run')
        choices = [(BANK_SIZE - start - length, bank) for bank, start in used.items()
                   if start + length <= BANK_SIZE]
        if not choices:
            return None
        _, bank = min(choices)
        offset = used[bank]
        result[i] = dict(bank=bank, address=offset//64, length=(length-1)//16, bytes=length)
        used[bank] = (offset + length + 63) & ~63
    return result


def adaptive_plan(section_bytes, extents):
    """Exact whole-section partition into proven tails, without sampled padding.

    DP assigns at most four runs per tail. This is deliberately a bounded
    search, not an impossibility proof. Internal runs end at offset 49 mod 64
    (15 bytes unsampled alignment); the last run absorbs the 16-byte residue.
    Each section has its own exact count modulo 16 and remains in source order.
    """
    # Reuse strict physical-tail validation without assigning any payload.
    plan_runs([], extents)
    remaining = {bank: start for bank, start, _ in extents}
    result, boundaries = [], []
    for total in section_bytes:
        if type(total) is not int or total < 65:
            raise ValueError('Whole section too short for production transport')
        bins = sorted(remaining, key=lambda b: -(BANK_SIZE - remaining[b]))
        # State (run count, sample bytes mod64) -> maximal sample capacity and
        # allocation. Max capacity dominates lesser capacities at the same state.
        states = {(0, 0): (0, [])}
        for bank in bins:
            cap = BANK_SIZE - remaining[bank]
            options = [(0, 0)]
            for count in range(1, 5):
                for residue in range(count % 64, 64, 16):
                    maximum = min(count * MAX_RUN, cap - 15 * (count - 1))
                    maximum -= (maximum - residue) % 64
                    minimum = 113 * (count - 1) + 65
                    if maximum >= minimum:
                        options.append((count, maximum))
            updated = {}
            for (n, mod), (capacity, allocation) in states.items():
                for k, size in options:
                    key = (n + k, (mod + size) % 64)
                    value = (capacity + size, allocation + [(bank, k, size)])
                    if key not in updated or value[0] > updated[key][0]:
                        updated[key] = value
            states = updated
        choices = [(n, value) for (n, mod), value in states.items()
                   if n % 16 == total % 16 and mod == total % 64
                   and value[0] >= total and 113 * n <= total]
        if not choices:
            return None
        _, (capacity, allocation) = min(choices, key=lambda item: item[0])
        excess = capacity - total
        lengths_by_bank = []
        for bank, count, size in allocation:
            if not count:
                continue
            # Reduce capacity only in 64-byte units, preserving the state residue.
            reduction = min(excess, ((size - (113*(count-1)+128)) // 64) * 64)
            reduction = max(0, reduction)
            size -= reduction
            excess -= reduction
            final = 65 + (size - 113*(count-1) - 65) % 64
            units = (size - final - 113*(count-1)) // 64
            lengths = []
            for _ in range(count-1):
                take = min(units, 62)  # 113 + 62*64 = 4081
                lengths.append(113 + take*64)
                units -= take
            final += units*64
            if not 65 <= final <= MAX_RUN:
                raise ValueError('Adaptive partition construction failed')
            lengths.append(final)
            lengths_by_bank.append((bank, lengths))
        if excess:
            return None
        boundaries.append(len(result))
        for bank, lengths in lengths_by_bank:
            for length in lengths:
                offset = remaining[bank]
                if length % 16 != 1 or offset + length > BANK_SIZE:
                    raise ValueError('Adaptive partition escaped proven tail')
                result.append(dict(bank=bank, address=offset//64,
                                   length=(length-1)//16, bytes=length))
                remaining[bank] = (offset+length+63) & ~63
        if sum(r['bytes'] for r in result[boundaries[-1]:]) != total:
            raise ValueError('Adaptive partition changed sampled byte count')
    return result, boundaries


def local_audit():
    from menu_source import existing_layout
    from menu_audio import run_lengths
    native = ROOT.name == 'native'
    build = ROOT / ('build/terrain-game' if native else 'build/base-lod-architectural-v2-fit-game')
    stem = 'haloce_terrain' if native else 'haloce_base_lod_architectural_v2_fit'
    config_path = build / ('terrain_game.cfg' if native else 'haloce_bases.cfg')
    rom = bounded(build / (stem + '.nes'), 1 << 20)
    map_data = bounded(build / 'haloce.map', 4 << 20)
    config_data = bounded(config_path, 1 << 20)
    debug_data = bounded(build / 'haloce.dbg', 32 << 20)
    existing, ends = existing_layout(ROOT)
    images = [bounded(ROOT / ('src/gen/audio/bank%d.bin' % i), BANK_SIZE) for i in range(existing['banks'])]
    extents = inventory(rom, map_data.decode(), config_data.decode(), images, ends)
    # Actual full source duration is byte-quantized once per whole component at
    # rate 0. No candidate filename sorting or convenient short branch selection.
    # Receipt contains private graph/PCM identity. Only aggregate totals leave it.
    receipt_data = bounded(ROOT / 'private/menu-source/receipt.json', 4 << 20)
    receipt = json.loads(receipt_data)
    from menu_audio import byte_boundary
    from menu_source import TITLE_START, TITLE_LOOP
    titles = [g for g in receipt['graphs'] if any(
        t['start'] and t['loop'] and t['start']['name'] == TITLE_START and t['loop']['name'] == TITLE_LOOP
        for t in g['fields']['tracks'])]
    if len(titles) != 1 or len(titles[0]['fields']['tracks']) != 1 or titles[0]['fields']['detail sounds']:
        raise ValueError('No unique single title source track')
    track = titles[0]['fields']['tracks'][0]
    ids = {track[role]['id'] for role in ('start', 'loop')}
    components = [d for sound in receipt['sounds'] if sound['id'] in ids for d in sound['decoded']]
    if len(components) != 4:
        raise ValueError('Unexpected whole title source component count')
    lengths = [n for d in components for n in run_lengths(byte_boundary(d['frames'], d['rate'], 0))]
    plan = plan_runs(lengths, extents)
    candidates, private_candidates = [], []
    for candidate in receipt['candidates']:
        # Private transport receipts carry exact section boundaries; never infer
        # split points from a duration or recreate a shorter convenient loop.
        path = ROOT / ('private/menu-source/candidate-%02d.transport.json' % candidate['branch_id'])
        transport_data = bounded(path, 1 << 20)
        transport = json.loads(transport_data)
        runs = transport['run_lengths']
        if sum(runs) != candidate['bytes'] or transport['report'] != candidate:
            raise ValueError('Candidate receipt changed')
        candidate_plan = plan_runs(runs, extents)
        private_candidates.append(dict(branch_id=candidate['branch_id'],
            transport_sha256=sha(transport_data), descriptors=candidate_plan))
        candidates.append(dict(bytes=sum(runs), runs=len(runs),
                               storage_plan_fits=candidate_plan is not None))
    hashes = dict(rom_sha256=sha(rom), debug_sha256=sha(debug_data), map_sha256=sha(map_data), config_sha256=sha(config_data))
    # Descriptors/extent arrays and receipt binding are PRIVATE, not stdout.
    private = ROOT / 'private/menu-source'
    private.mkdir(parents=True, exist_ok=True)
    (private / 'rom-budget.json').write_text(json.dumps(dict(schema='halo-nes-private-rom-budget/1',
        **hashes, source_receipt_sha256=sha(receipt_data), extents=extents, descriptors=plan,
        candidates=private_candidates, runtime_ready=False), indent=2) + '\n')
    game_bytes = sum(stop-start for bank, start, stop in extents if bank < 48)
    audio_bytes = sum(stop-start for bank, start, stop in extents if bank >= 48)
    return dict(schema='halo-nes-rom-budget/1', **hashes, runtime_ready=False,
        eligible_tail_banks=len(extents), excluded_banks=len(RESERVED),
        game_tail_bytes=game_bytes, audio_tail_bytes=audio_bytes,
        aligned_tail_bytes=game_bytes+audio_bytes, full_source_bytes=sum(lengths),
        full_source_runs=len(lengths), full_source_storage_plan_fits=plan is not None,
        whole_title_seconds=round(sum(d['frames']/d['rate'] for d in components), 6),
        whole_branch_candidates=candidates,
        preserved_dmc_entries=existing['dmc_entries'],
        preserved_distinct_dmc_bytes=existing['deduplicated_dmc_bytes'],
        limitations='Storage only; source selection, DAC closure, IRQ transport and emulator acceptance remain separate gates')


def main():
    try:
        print(json.dumps(local_audit(), sort_keys=True))
    except (OSError, ValueError, KeyError, IndexError) as exc:
        # No input paths, media bytes, graph identities or descriptors in errors.
        print(json.dumps(dict(runtime_ready=False, error_type=type(exc).__name__,
                             hold='ROM budget audit failed; current build, config, audio and private source receipt required',
                             validation=str(exc) if type(exc) is ValueError and str(exc) in {
                                 'Unrecognized ld65 segment row', 'Expected all 64 physical PRG banks',
                                 'Expected unchanged mapper-4 512K PRG/256K CHR ROM',
                                 'Duplicate or unmapped linked segment', 'Linked segment outside physical bank',
                                 'Generated audio and linked ROM differ; rebuild before budgeting',
                                 'Audio tail contains unaccounted data', 'Empty ld65 segment list',
                                 'Missing ld65 segment list', 'Input size outside audit bound'} else 'input validation')))
        return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
