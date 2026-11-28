#!/usr/bin/env python3
"""Private source-menu build support. No media/descriptors in stdout or source.

The compatibility resident is reconstructed from exact existing DMC tables and
payload extents only. Legacy song/instrument/envelope bytes are never copied.
APU feedback is retained separately and explicitly has unresolved provenance.
"""
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
ROOT = Path(__file__).resolve().parents[2]


def sha(data):
    return hashlib.sha256(data).hexdigest()


def equates(text):
    pairs = re.findall(r'^([A-Z_0-9]+)\s*=\s*(\$?)([0-9A-Fa-f]+)\s*$', text, re.M)
    result = {k: int(v, 16 if dollar else 10) for k, dollar, v in pairs}
    if len(result) != len(pairs):
        raise ValueError('Duplicate layout equate')
    return result


def emit_bytes(data):
    return '\n'.join('    .byte ' + ','.join('$%02X' % b for b in data[i:i+16]) for i in range(0, len(data), 16)) + '\n'


def prepare(build, reference_selected=None):
    from menu_source import inspect_local, existing_layout, save
    from source_menu_recipe import qualify
    # Fresh original-cache decode, not a cached songs/PCM fallback.
    if reference_selected is None:
        inspect_local()
        selected = qualify(ROOT)
    else:
        # Explicit user-selected earlier NES soundtrack; never an implicit
        # fallback for missing original-cache audio.
        selected = reference_selected
    gen = ROOT / 'src/gen/audio'
    old_layout = (gen/'layout.inc').read_text()
    eq = equates(old_layout)
    baseline = [(gen/('bank%d.bin' % i)).read_bytes() for i in range(eq['AUDIO_BANK_COUNT'])]
    existing_layout(ROOT)  # validates all legacy extents and SFX streams
    fresh_receipt = ROOT/'build/audio_layout.json'
    effects = json.loads(fresh_receipt.read_text()) if fresh_receipt.is_file() else {}
    qualified = effects.get('schema') == 'halo-nes-source-effects/1' and effects.get('source_only') is True
    if qualified:
        if (effects['bank_set_sha256'] != sha(b''.join(baseline)) or
            effects['layout_sha256'] != sha(old_layout.encode()) or
            effects['ids_sha256'] != sha((ROOT/'src/audio/ids.inc').read_bytes())):
            raise ValueError('Fresh source effects differ from generation receipt')
    def table(name, count):
        offset = eq['RES_'+name] - 0xC000
        if not 0 <= offset <= 8192-count:
            raise ValueError('Compatibility table outside resident')
        return baseline[0][offset:offset+count]
    dcount, scount = eq['AUDIO_DMC_COUNT'], eq['AUDIO_SFX_COUNT']
    keys = ('DMC_BANK', 'DMC_ADDR', 'DMC_LEN', 'DMC_RATE', 'DMC_PRIO')
    tables = {key: table(key, dcount) for key in keys}
    resident = bytearray()
    layout = ['AUDIO_BANK_COUNT = %d' % len(baseline), 'AUDIO_DMC_COUNT = %d' % dcount, 'AUDIO_SFX_COUNT = %d' % scount]
    for key, data in tables.items():
        layout.append('RES_%s = $%04X' % (key, 0xC000+len(resident)))
        resident.extend(data)
    extents = set()
    for i in range(dcount):
        bank, start, size = tables['DMC_BANK'][i], tables['DMC_ADDR'][i]*64, tables['DMC_LEN'][i]*16+1
        if start < len(resident) or start+size > 8192:
            raise ValueError('DMC overlaps compatibility resident')
        extents.add((bank, start, size))
    # Read bounded non-musical streams from the freshly generated layout.
    slo, shi = table('SFX_LO', scount), table('SFX_HI', scount)
    streams=[]
    for i in range(scount):
        start = (slo[i] | shi[i]<<8) - 0xC000
        end = start
        for _ in range(256):
            if not 0 <= end < 8192:
                raise ValueError('Compatibility SFX extent out of range')
            if baseline[0][end] == 0:
                end += 1
                break
            end += 4
        else:
            raise ValueError('Compatibility SFX not terminated')
        streams.append(baseline[0][start:end])
    if qualified:
        # Read cues through R7 during NMI, restoring the interrupted R7 bank.
        # R6 remains owned by the live DMC stream/sample. No extra RAM is used.
        layout.append('SOURCE_EFFECTS_R7 = 1')
        images=[bytearray(8192)]
        ends=[len(resident)]
        cue_addresses=[]
        for data in streams:
            cue_addresses.append(0xA000+ends[0])
            images[0][ends[0]:ends[0]+len(data)]=data
            ends[0]+=len(data)
        places={}
        for extent in sorted(extents,key=lambda e:(-e[2],e)):
            bank,start,size=extent
            fits=[i for i,end in enumerate(ends) if ((end+63)&~63)+size<=8192]
            if fits:
                bi=min(fits,key=lambda i:(8192-((ends[i]+63)&~63)-size,i))
            else:
                bi=len(images);images.append(bytearray(8192));ends.append(len(resident))
            off=(ends[bi]+63)&~63
            images[bi][off:off+size]=baseline[bank][start:start+size]
            ends[bi]=off+size;places[extent]=(bi,off)
        if len(images)>14:raise ValueError('Fresh source effect banks exceed reservation')
        for i in range(dcount):
            extent=(tables['DMC_BANK'][i],tables['DMC_ADDR'][i]*64,tables['DMC_LEN'][i]*16+1)
            bi,off=places[extent]
            resident[i]=bi
            resident[dcount+i]=off//64
        for image in images:image[:len(resident)]=resident
        # Independently verify every API sample after relocation, including aliases.
        for i in range(dcount):
            old_bank,old_at,n=tables['DMC_BANK'][i],tables['DMC_ADDR'][i]*64,tables['DMC_LEN'][i]*16+1
            bi,off=resident[i],resident[dcount+i]*64
            if images[bi][off:off+n] != baseline[old_bank][old_at:old_at+n]:
                raise ValueError('Source sample changed during bank relocation')
        for address,data in zip(cue_addresses,streams):
            if images[0][address-0xA000:address-0xA000+len(data)]!=data:
                raise ValueError('Source cue changed during bank relocation')
        layout[0]='AUDIO_BANK_COUNT = %d'%len(images)
    else:
        # Preserve the separately selected developer-reference behavior.
        images=[bytearray(8192) for _ in baseline]
        ends=[len(resident)]*len(images)
        for bank,start,size in extents:
            images[bank][start:start+size]=baseline[bank][start:start+size]
            ends[bank]=max(ends[bank],start+size)
        for image in images:image[:len(resident)]=resident
    fixed = ['.segment "AUDIOCODE"']
    for key in ('SFX_CHAN', 'SFX_PRIO'):
        layout.append('.import RES_'+key)
        fixed += ['.export RES_'+key, 'RES_'+key+':', emit_bytes(table(key, scount))]
    for key in ('SFX_LO', 'SFX_HI'):
        layout.append('.import RES_'+key)
        fixed += ['.export RES_'+key, 'RES_'+key+':', '    .byte ' + ','.join(('<' if key.endswith('LO') else '>')+'source_sfx_%d' % i for i in range(scount))]
    for i,data in enumerate(streams):
        if qualified:fixed.append('source_sfx_%d = $%04X'%(i,cue_addresses[i]))
        else:fixed += ['source_sfx_%d:' % i, emit_bytes(data)]
    (build/'layout.inc').write_text('\n'.join(layout)+'\n')
    audio = ['.segment "AUDIOCODE"', '.export audio_bank_map', 'audio_bank_map:', emit_bytes(bytes(range(48, 48+len(images))))] + fixed
    for i, image in enumerate(images):
        name = 'source_audio_%d.bin' % i
        (build/name).write_bytes(image)
        audio += ['.segment "AUDIODATA%d"' % i, '.incbin "'+name+'"']
    (build/'source_audio.s').write_text('\n'.join(audio)+'\n')
    # Fixed-space reservation is linked before physical PRG tail accounting.
    # 48 descriptors is an explicit code-space ceiling, not a media truncation.
    (build/'menu_descriptors.inc').write_text('.export source_menu_first\nsource_menu_first:\n.res 240, 0\n')
    state = dict(selected=selected, audio_ends=ends,
        baseline_layout_sha256=sha(old_layout.encode()),
        preserved_payload_sha256=sha(b''.join(baseline[b][a:a+n] for b,a,n in sorted(extents))),
        preserved_dmc_entries=dcount, preserved_distinct_extents=len(extents),
        source_effects_qualified=qualified,
        source_effects_receipt_sha256=sha(fresh_receipt.read_bytes()) if qualified else None,
        cue_provenance='Fresh source waveform effects; APU envelope/period approximation' if qualified else 'Existing APU SFX preserved verbatim, not qualified source-derived; installer blocked')
    save(build/'source-menu.prepare.json', state)
    return build/'source_audio.s'


def link_config(config, build, native=False):
    """Isolated source-menu fixed input code; never modify the shared config."""
    text = config.read_text()
    if 'MENUPADS:' not in text:
        # Native CODE leaves a proven alignment gap before MATHTAB; placing
        # timed input there preserves the existing table/data addresses.
        if native:
            marker = re.search(r'^\s*MATHTAB:[^\n]+', text, re.M)
            if not marker:
                raise ValueError('Missing native math-table linker segment')
            text = text[:marker.start()] + '\n    MENUPADS: load = PRG62, type = ro, align = $80;\n' + text[marker.start():]
        else:
            marker = 'RODATA:   load = PRG62, type = ro;'
            if text.count(marker) != 1:
                raise ValueError('Missing fixed resident linker segment')
            text = text.replace(marker, marker + '\n    MENUPADS: load = PRG62, type = ro, align = $80;')
    path = build/'source_menu.cfg'
    path.write_text(text)
    return path


def install(build, output, config):
    from menu_rom_budget import inventory, adaptive_plan
    from menu_source import save
    state = json.loads((build/'source-menu.prepare.json').read_text())
    selected = state['selected']
    rom = bytearray(output.read_bytes())
    images = [(build/('source_audio_%d.bin' % i)).read_bytes() for i in range(len(state['audio_ends']))]
    tails = inventory(rom, (build/'haloce.map').read_text(), config.read_text(), images, state['audio_ends'])
    path = ROOT/'private/menu-source'/('candidate-%02d.dmc' % selected['branch_id'])
    payload = path.read_bytes()
    if sha(payload) != selected['payload_sha256'] or len(payload) != selected['bytes']:
        raise ValueError('Fresh source payload changed')
    plan = adaptive_plan([selected['loop_byte'], len(payload)-selected['loop_byte']], tails)
    if plan is None:
        raise ValueError('Adaptive whole-branch search found no fit; not a hardware impossibility proof')
    runs, boundaries = plan
    if len(runs) > 48:
        raise ValueError('Whole branch exceeds linked descriptor reservation')
    # Locate reservation through ca65 debug symbols, not guessed fixed addresses.
    debug = (build/'haloce.dbg').read_text()
    symbols = re.findall(r'^sym\s+.*?name="source_menu_first".*?val=0x([0-9A-Fa-f]+)', debug, re.M)
    if len(set(symbols)) != 1:
        raise ValueError('No unique fixed descriptor symbol')
    address = int(symbols[0], 16)
    if not 0xE000 <= address <= 0xFFFA-240:
        raise ValueError('Descriptor reservation is not fixed E000')
    descriptor_data = bytearray()
    offset = 0
    for i, run in enumerate(runs):
        bank, start, size = run['bank'], run['address']*64, run['bytes']
        physical = 16+bank*8192+start
        rom[physical:physical+size] = payload[offset:offset+size]
        offset += size
        link = address + (i+1 if i+1 < len(runs) else boundaries[1])*5
        descriptor_data.extend((bank, run['address'], run['length'], link & 255, link >> 8))
    if offset != len(payload):
        raise ValueError('Whole payload was not installed exactly')
    physical = 16+63*8192+(address-0xE000)
    if any(rom[physical:physical+240]):
        raise ValueError('Descriptor reservation was not empty')
    rom[physical:physical+len(descriptor_data)] = descriptor_data
    output.write_bytes(rom)
    # Full private plan for playback checker. Never printed/uploaded.
    save(build/'source-menu.private.json', dict(**state, runs=runs, boundaries=boundaries,
        descriptor_address=address, tails=tails, rom_sha256=sha(rom),
        debug_sha256=sha((build/'haloce.dbg').read_bytes()),
        map_sha256=sha((build/'haloce.map').read_bytes()), config_sha256=sha(config.read_bytes()),
        descriptor_sha256=sha(descriptor_data), playback_accepted=False))
    print(json.dumps(dict(stage='source-menu-packed', rom_sha256=sha(rom),
        whole_seconds=selected['source_seconds'], bytes=len(payload), runs=len(runs),
        all_source_permutations=False, playback_accepted=False), sort_keys=True))


def main():
    import os
    definitions = Path(os.environ['INVADER_DEFINITIONS'])
    found = []
    for path in definitions.glob('*.json'):
        rows = json.loads(path.read_text())
        if isinstance(rows, list):
            for row in rows:
                for field in row.get('fields', []):
                    if isinstance(field, dict) and field.get('type') == 'TagDependency' and 'sound_looping' in str(field):
                        found.append(dict(struct=row['name'], field=field))
    from halo_load import Cache
    from source_menu_recipe import inspect
    import struct
    _, graph, _, _ = inspect(ROOT)
    c = Cache('ui', folder=Path(os.environ['HALO_NES_XBOX_MAPS']))
    summary = []
    for tag in c.tags('scnr'):
        fields = c.fields('Scenario')
        for key in ('script syntax data', 'script string data'):
            at = tag.address+fields[key]
            size, _, _, pointer, _ = struct.unpack('<5I', c.read(at, 20))
            data = c.read(pointer, size)
            matches = [i for i in range(len(data)-3) if data[i:i+4] == struct.pack('<I', graph['id'])]
            summary.append(dict(kind=key, bytes=size, title_id_occurrences=len(matches),
                matching_node_types=[struct.unpack_from('<HH', data, i-10) for i in matches if i >= 10] if key == 'script syntax data' else [],
                looping_start_names=data.count(b'sound_looping_start'), title_name_occurrences=data.count(graph['name'].encode())))
    uses = []
    from menu_source import metadata
    bsp, _, _ = c.cache.load_bsp(0)
    for tag in [bsp]:
        fields = c.fields('ScenarioStructureBSP')
        for at in c.block(tag.address+fields['background sound palette'], 'ScenarioStructureBSPBackgroundSoundPalette', 1024):
            row = metadata(c, 'ScenarioStructureBSPBackgroundSoundPalette', at, [64])
            dep = row.get('background sound')
            if dep and dep['id'] == graph['id']:
                uses.append(dict(kind='bsp-background-palette', parameters={k:v for k,v in row.items() if type(v) in (float,int)}))
    for tag in c.tags('fog '):
        row = metadata(c, 'Fog', tag.address, [256])
        dep = row.get('background sound')
        if dep and dep['id'] == graph['id']:
            uses.append(dict(kind='fog-background', parameters={k:v for k,v in row.items() if type(v) in (float,int)}))
    print(json.dumps(dict(script_evidence=summary, title_uses=uses), sort_keys=True))


if __name__ == '__main__':
    main()
