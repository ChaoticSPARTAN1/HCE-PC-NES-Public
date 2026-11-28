"""Private whole-title selection. No source arrays are emitted to diagnostics."""
import json
import os
from pathlib import Path

SOURCE_SHA256 = '35e3e560478d85178749be310ad13d6d6ecde618d32675261a3554592333a833'


def inspect(root):
    from menu_source import TITLE_START, TITLE_LOOP
    receipt = json.loads((root / 'private/menu-source/receipt.json').read_text())
    if receipt['source_sha256'] != SOURCE_SHA256:
        raise ValueError('Unexpected original UI source')
    graphs = [g for g in receipt['graphs'] if any(t['start'] and t['loop'] and t['start']['name'] == TITLE_START and t['loop']['name'] == TITLE_LOOP for t in g['fields']['tracks'])]
    if len(graphs) != 1:
        raise ValueError('No unique title graph')
    graph = graphs[0]
    track = graph['fields']['tracks'][0]
    sounds = {s['id']: s for s in receipt['sounds']}
    selected = [sounds[track[role]['id']] for role in ('start', 'loop')]
    # Only bounded non-media selection parameters; no graph/reference arrays.
    scalar = lambda fields: {k: v for k, v in fields.items() if type(v) in (int, float, bool) and any(s in k for s in ('flag', 'count', 'gain', 'skip', 'weight'))}
    return receipt, graph, selected, dict(graph=scalar(graph['fields']), track=scalar(track))


def qualify(root):
    """Select the longest eligible complete branch, never a cropped easy-fit clip.

    Branch 1 is a documented deterministic NES adaptation of random selection.
    All actual root permutations must have unity gain and zero skip probability;
    continuation chunks are not counted as independently selectable roots.
    """
    import hashlib
    import struct
    from halo_load import Cache, sha
    from menu_source import metadata
    receipt, graph, sounds, _ = inspect(root)
    c = Cache('ui', folder=Path(os.environ['HALO_NES_XBOX_MAPS']))
    if sha(c.path) != SOURCE_SHA256:
        raise ValueError('Original UI source changed')
    definitions = Path(os.environ['INVADER_DEFINITIONS'])
    for name, expected in receipt['definition_hashes'].items():
        if sha(definitions/name) != expected:
            raise ValueError('Source definitions changed')
    expected_flags = {
        'SoundFlags': ['fit to adpcm blocksize', 'split long sound into permutations', 'thirsty grunt'],
        'SoundLoopingTrackFlags': ['fade in at start', 'fade out at stop', 'fade in alternate']}
    found = {}
    for path in definitions.glob('*.json'):
        rows = json.loads(path.read_text())
        if isinstance(rows, list):
            for row in rows:
                if row.get('name') in expected_flags:
                    found[row['name']] = row.get('fields')
    if found != expected_flags:
        raise ValueError('Unsupported source flag definitions')
    f = graph['fields']
    if f['flags'] != 0 or len(f['tracks']) != 1 or f['detail sounds']:
        raise ValueError('Unsupported title looping graph')
    track = f['tracks'][0]
    if track['flags'] != 2 or track['gain'] != 1 or track['fade in duration'] != 0:
        raise ValueError('Unsupported title track gain/fade flags')
    if any(track[role] for role in ('end', 'alternate loop', 'alternate end')):
        raise ValueError('Unsupported alternate track references')
    for sound in sounds:
        f = sound['fields']
        if f['flags'] != 3 or f['skip fraction'] != 0 or f['random gain modifier'] != 1 or len(f['pitch ranges']) != 1:
            raise ValueError('Unsupported sound flags/random gain/skip semantics')
        pitch = f['pitch ranges'][0]
        count = pitch['actual permutation count']
        if pitch['natural pitch'] != 1 or len(sound['decoded']) != count:
            raise ValueError('Invalid chained whole permutation count')
        if any(p['gain'] != 1 or p['skip fraction'] != 0 for p in pitch['permutations']):
            raise ValueError('Ineligible or weighted source permutation')
    # Original scenario references establish that this looping graph is used by
    # the original UI, not merely an unused tag with a suggestive filename.
    uses = 0
    for tag in c.tags('scnr'):
        fields = c.fields('Scenario')
        if 'references' not in fields:
            raise ValueError('Scenario references are unavailable')
        for at in c.block(tag.address+fields['references'], 'ScenarioReference', 4096):
            row = metadata(c, 'ScenarioReference', at, [32])
            uses += sum(1 for value in row.values() if isinstance(value, dict) and value.get('id') == graph['id'])
    # No Scenario-reference proof has been established; do not fabricate it.
    # Selection is qualified from the actual title lsnd -> snd root graph; the
    # requested NES title-screen trigger is an explicit adaptation, not original
    # UI script emulation. Preserve this limitation in the private build receipt.
    candidates = receipt['candidates']
    if len(sounds[0]['decoded']) != 1 or len(candidates) != 3:
        raise ValueError('Unsupported source title branch set')
    selected = max(candidates, key=lambda r: r['source_seconds'])
    if selected['branch_id'] != 1 or not selected['loop_closed'] or selected['initial_dac'] != 64:
        raise ValueError('Unsupported deterministic whole-branch selection or DAC closure')
    selected = dict(selected, source_graph_qualified=True, source_usage_verified=False, original_scenario_references=uses,
        selection='Longest eligible whole musical branch (index 1); deterministic adaptation, not complete random original set',
        unsupported_alternate_permutations=[r['branch_id'] for r in candidates if r['branch_id'] != selected['branch_id']],
        stop_adaptation='Immediate transition stop instead of original fade-out-at-stop; no replacement music')
    return selected
