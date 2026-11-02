"""Private packing for the explicitly chosen earlier NES menu soundtrack."""
from pathlib import Path
import hashlib,json,re
import reference_menu_capture as capture
import source_menu_build as common

ROOT=Path(__file__).resolve().parents[2]
MAX_BLOCKS=16
TABLES={'ref_block_bank':16,'ref_block_lo':16,'ref_block_hi':16,'ref_block_end_lo':16,'ref_block_end_hi':16,
        'ref_start_block':4,'ref_start_lo':4,'ref_start_hi':4,'ref_loop_block':4,'ref_loop_lo':4,'ref_loop_hi':4}
def sha(data):return hashlib.sha256(data).hexdigest()

def prepare(build,reference):
    streams,report=capture.prepare(ROOT,reference)
    selected=dict(backend='explicit-earlier-nes-menu',reference_rom_sha256=report['reference_rom_sha256'],
                  bytes=sum(map(len,streams)),channels=report['channels'],capture=report['capture'])
    source=common.prepare(build,reference_selected=selected)
    for i,stream in enumerate(streams):(build/f'reference-channel-{i}.bin').write_bytes(stream)
    (build/'reference_menu_data.inc').write_text('\n'.join(
        line for name,count in TABLES.items() for line in ('.export '+name,name+':',f'.res {count},0'))+'\n')
    (build/'reference-menu.prepare.json').write_text(json.dumps(report,indent=2)+'\n')
    return source

def symbol_offset(debug,name):
    symbols=[];segments={}
    for line in debug.splitlines():
        if not line.startswith(('sym\t','seg\t')):continue
        f={k:v.strip('"') for k,v in re.findall(r'(\w+)=("[^"\n]*"|[^,\n]+)',line)}
        if line.startswith('seg\t'):segments[f['id']]=f
        elif f.get('name')==name and 'seg' in f:symbols.append(f)
    offsets={int(segments[s['seg']]['ooffs'],0)+int(s['val'],0)-int(segments[s['seg']]['start'],0) for s in symbols}
    if len(offsets)!=1:raise ValueError('No unique fixed reference table '+name)
    return offsets.pop()

def install(build,output,config):
    from menu_rom_budget import inventory
    rom=bytearray(output.read_bytes());before=sha(rom)
    state=json.loads((build/'source-menu.prepare.json').read_text())
    report=json.loads((build/'reference-menu.prepare.json').read_text())
    images=[(build/f'source_audio_{i}.bin').read_bytes() for i in range(len(state['audio_ends']))]
    tails=inventory(rom,(build/'haloce.map').read_text(),config.read_text(),images,state['audio_ends'])
    streams=[(build/f'reference-channel-{i}.bin').read_bytes() for i in range(4)]
    if any(sha(stream)!=report['channels'][i]['payload_sha256'] for i,stream in enumerate(streams)):
        raise ValueError('Reference payload changed after qualification')
    payload=b''.join(streams);remaining=len(payload);offset=0;blocks=[]
    for bank,start,end in sorted(tails,key=lambda t:-(t[2]-t[1])):
        if not remaining:break
        n=min(remaining,end-start)
        if n<=0:continue
        blocks.append(dict(bank=bank,start=start,end=start+n,payload_start=offset,payload_end=offset+n))
        physical=16+bank*8192+start;rom[physical:physical+n]=payload[offset:offset+n]
        offset+=n;remaining-=n
    if remaining or len(blocks)>MAX_BLOCKS:raise ValueError('Reference streams do not fit audited unused PRG tails')
    def pointer(position):
        for i,b in enumerate(blocks):
            if b['payload_start']<=position<b['payload_end']:
                address=0xC000+b['start']+position-b['payload_start'];return i,address&255,address>>8
        raise ValueError('Reference pointer outside payload')
    starts=[];loops=[];p=0
    for i,stream in enumerate(streams):
        starts.append(pointer(p));loops.append(pointer(p+report['channels'][i]['loop_byte']));p+=len(stream)
    values={'ref_block_bank':[b['bank'] for b in blocks],
            'ref_block_lo':[(0xC000+b['start'])&255 for b in blocks],
            'ref_block_hi':[(0xC000+b['start'])>>8 for b in blocks],
            'ref_block_end_lo':[(0xC000+b['end'])&255 for b in blocks],
            'ref_block_end_hi':[(0xC000+b['end'])>>8 for b in blocks]}
    for prefix,rows in (('ref_start',starts),('ref_loop',loops)):
        for i,suffix in enumerate(('block','lo','hi')):values[prefix+'_'+suffix]=[row[i] for row in rows]
    debug=(build/'haloce.dbg').read_text()
    for name,count in TABLES.items():
        at=symbol_offset(debug,name);data=bytes(values[name])+bytes(count-len(values[name]))
        if any(rom[at:at+count]):raise ValueError('Reference table reservation is not empty')
        rom[at:at+count]=data
    readback=b''.join(rom[16+b['bank']*8192+b['start']:16+b['bank']*8192+b['end']] for b in blocks)
    if readback!=payload:raise ValueError('Packed reference differs')
    output.write_bytes(rom)
    report.update(rom_sha256=sha(rom),debug_sha256=sha((build/'haloce.dbg').read_bytes()),
                  preinstall_rom_sha256=before,blocks=blocks,channel_start=starts,channel_loop=loops,
                  runtime_playback_accepted=False,preserved_dmc_entries=state['preserved_dmc_entries'])
    (build/'reference-menu.private.json').write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps(dict(stage='selected-earlier-menu-packed',bytes=len(payload),blocks=len(blocks),
                          reference_rom_sha256=report['reference_rom_sha256'],rom_sha256=report['rom_sha256'],runtime_accepted=False)))
