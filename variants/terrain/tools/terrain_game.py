"""Pack native terrain into the full game's unused MMC3 banks.

Each data bank starts with an identical 2 KiB renderer. R7 can therefore change
while the renderer executes; R6 remains available to music and DMC samples.
"""
import sys
sys.dont_write_bytecode=True
from pathlib import Path
import hashlib,json,math
from assets.map_config import MAPS

ROOT=Path(__file__).resolve().parents[1]
KERNEL_SIZE=0x800
MAP_IDS={m['cache']:m['id'] for m in MAPS if m['cache'] in ('bloodgulch','sidewinder','timberland')}


def prepare(build,map_name='bloodgulch'):
    source=ROOT/('build/terrain-walk' if map_name=='bloodgulch' else 'build/terrain-walk-'+map_name)
    receipt=json.loads((source/'build.json').read_text())
    blocks={bank:bytearray(0x1800) for bank in range(35,47)}
    blocks[34]=bytearray(0x1800)   # data tail after the fixed-address optical probe
    for bank in range(4):
        field=(source/f'field-{bank}.bin').read_bytes()
        heights=field[::2];colours=field[1::2]
        assert len(heights)==4096 and max(colours)<16
        blocks[36+bank][:4096]=heights
        blocks[36+bank][4096:]=bytes(colours[i]|colours[i+1]<<4 for i in range(0,4096,2))
    projection=(source/'projection.bin').read_bytes()
    blocks[40][:6144]=projection[:6144]
    blocks[41][:2048]=projection[6144:]
    blocks[42][:4096]=(source/'floors.bin').read_bytes()
    rays=b''.join((source/f'rays-{i}.bin').read_bytes()[:7168] for i in range(2))
    ray_banks=[];ray_addresses=[]
    for angle in range(64):
        bank=43+angle//27;offset=angle%27*224
        blocks[bank][offset:offset+224]=rays[angle*224:(angle+1)*224]
        ray_banks.append(bank);ray_addresses.append(0xA800+offset)
    # Quarter-field near projection, sharing the unused aligned table tails.
    near=bytes(max(0,min(40,math.floor(20+delta*20/depth)))
               for depth in range(1,32) for delta in range(-128,128))
    blocks[41][2048:6144]=near[:4096]
    blocks[45][2304:6144]=near[4096:]
    structures=[]
    if map_name=='bloodgulch':
        folder=ROOT/'build/terrain-game/structures'
        structure_source=json.loads((folder/'structures.json').read_text())
        assert structure_source['source_sha256']==receipt['source_sha256']
        for base,bank in zip(structure_source['bases'],(35,46)):
            rows=(folder/(base['team']+'-span-rows.bin')).read_bytes()
            payload=(folder/(base['team']+'-spans-rle.bin')).read_bytes()
            assert hashlib.sha256(payload).hexdigest()==base['span_payload_sha256']
            assert base['maximum_spans_per_column']<=3 and max(base['size'])<=64
            decoded=[]
            for row in range(base['size'][1]):
                at=int.from_bytes(rows[row*2:row*2+2],'little');column=0;records=[]
                while column<base['size'][0]:
                    run,count=payload[at:at+2]
                    records.extend([payload[at+2:at+2+count*4]]*run)
                    column+=run;at+=2+count*4
                assert column==base['size'][0]
                decoded.append(records)
            # Direct descriptors share identical source slabs. The top three
            # bits store count; the remaining 13 store the A000-relative address.
            # This removes a variable RLE scan from every projected column.
            width,height=base['size'];index=bytearray();dictionary=bytearray();intern={}
            row_table=b''.join((row*width*2).to_bytes(2,'little') for row in range(height))
            start=0xA800+len(row_table)+width*height*2
            for records in decoded:
                for spans in records:
                    count=len(spans)//4
                    if not spans:descriptor=0
                    else:
                        if spans not in intern:
                            intern[spans]=start+len(dictionary);dictionary+=spans
                        address=intern[spans]
                        assert 0xA800<=address and address+len(spans)<=0xC000
                        descriptor=(count<<13)|(address&0x1fff)
                    index+=descriptor.to_bytes(2,'little')
            packed=row_table+index+dictionary
            assert len(packed)<=6144 and len(row_table)<256
            # Decode every packed descriptor independently against source RLE.
            for row,records in enumerate(decoded):
                for column,spans in enumerate(records):
                    at=len(row_table)+(row*width+column)*2
                    descriptor=int.from_bytes(packed[at:at+2],'little')
                    count=descriptor>>13;address=(descriptor&0x1fff)|0xA000
                    assert count==len(spans)//4
                    assert not count or packed[address-0xA800:address-0xA800+count*4]==spans
            blocks[bank][:len(packed)]=packed
            structures.append(dict(base,bank=bank,payload_offset=len(row_table),
                span_format='direct-shared-slabs',span_index_bytes=len(index),
                span_dictionary_bytes=len(dictionary),packed_span_bytes=len(packed)))
    # Black backdrop keeps HUD bands black; colour 1 is sky in all four palettes.
    colours=receipt['colours']
    # Reuse the demo's perceptual colour metric without copying its assets.
    import site
    sys.path.append(site.getusersitepackages());sys.path.insert(0,str(ROOT/'tools/assets'))
    import nes
    from halo_load import Cache,sha
    context=Cache(map_name)
    assert sha(context.path)==receipt['source_sha256']
    biped=context.tag('bipd',r'characters\cyborg_mp\cyborg_mp')
    camera_height=context.f32(biped.address+context.fields('Biped')['standing camera height'])
    field_manifest=json.loads((source/'source/terrain-manifest.json').read_text())
    eye_height=max(1,round(camera_height*8/field_manifest['cell']))
    body_height=context.f32(biped.address+context.fields('Biped')['standing collision height'])
    body_radius=context.f32(biped.address+context.fields('Biped')['collision radius'])
    collision_height=math.ceil(body_height*8/field_manifest['cell'])
    collision_radius=math.ceil(body_radius*128/field_manifest['cell'])
    flag_fields=context.fields('ScenarioNetgameFlags');flags=[]
    for address in context.block(context.cache.scenario.address+context.fields('Scenario')['netgame flags'],'ScenarioNetgameFlags',1024):
        kind=context.u16(address+flag_fields['type'])
        if kind in (6,7):
            position=context.f32(address+flag_fields['position'],3)
            x0,y0,z0=field_manifest['origin'];cell=field_manifest['cell']
            flags.append(dict(kind=kind,channel=context.u16(address+flag_fields['usage id']),
                x=round((position[0]-x0)*128/cell),y=round((y0-position[1])*128/cell),
                height=round((position[2]-z0)*8/cell),
                angle=round(-context.f32(address+flag_fields['facing'])*128/math.pi)&255))
    teleports=[]
    for entry in (f for f in flags if f['kind']==6):
        exit=next(f for f in flags if f['kind']==7 and f['channel']==entry['channel'])
        assert all(0<=f[key]<16384 for f in (entry,exit) for key in ('x','y'))
        assert all(0<=f['height']<255 for f in (entry,exit))
        teleports.append(dict(entry=entry,exit=exit))
    (build/'terrain_game_collision_constants.inc').write_text(
        f'TC_STRUCT_COUNT = {len(structures)}\nTC_TELE_COUNT = {len(teleports)}\nTC_BODY_HEIGHT = {collision_height}\nTC_EYE_HEIGHT = {eye_height}\nTC_RADIUS = {collision_radius}\nTC_STEP = 2\n')
    # Direct collision rows avoid scanning visual RLE records for every body
    # probe. Uncommon three-solid columns use the complete shared slab records.
    collision_rows=[];collision_offsets={34:0,42:4096};collision_bank=34;collision_first=[];special_columns=0
    for base in structures:
        collision_first.append(len(collision_rows))
        folder=ROOT/'build/terrain-game/structures'
        row_offsets=(folder/(base['team']+'-span-rows.bin')).read_bytes()
        payload=(folder/(base['team']+'-spans-rle.bin')).read_bytes()
        width,height=base['size']
        for row in range(height):
            at=int.from_bytes(row_offsets[row*2:row*2+2],'little');columns=[]
            while len(columns)<width:
                run,count=payload[at:at+2];at+=2
                spans=[tuple(payload[at+i*4:at+i*4+4]) for i in range(count)];at+=count*4
                if not spans:code=31|(31<<5)|(31<<10)
                elif len(spans)>2 or spans[0][0]!=0 or any(v>=31 for s in spans for v in s[:2]):code=0x8000;special_columns+=run
                else:code=spans[0][1]|((spans[1][0] if len(spans)>1 else 31)<<5)|((spans[1][1] if len(spans)>1 else 31)<<10)
                if not code&0x8000:
                    unpacked=[] if code&31==31 else [(0,code&31)]
                    if (code>>5)&31!=31:unpacked.append(((code>>5)&31,(code>>10)&31))
                    assert unpacked==[(s[0],s[1]) for s in spans]
                columns.extend([code]*run)
            assert len(columns)==width
            if collision_offsets[collision_bank]+width*2>6144:collision_bank=42
            offset=collision_offsets[collision_bank];data=b''.join(c.to_bytes(2,'little') for c in columns)
            assert offset+len(data)<=6144
            blocks[collision_bank][offset:offset+len(data)]=data
            collision_rows.append((collision_bank,0xA800+offset));collision_offsets[collision_bank]+=len(data)
    # Outdoor floor reuse is valid only where an entire field cell cannot
    # intersect a base. Keep at least one 128-unit cell between the source
    # bounds and the Classic/native movement neighbourhood boundary.
    for structure in structures:
        for origin,size in zip(structure['quarter_field_origin'],structure['size']):
            assert (origin//8-1)*256 <= origin*32-128
            assert ((origin+size)//8+2)*256 >= (origin+size)*32+128
    collision=[]
    # This broad phase only rejects rows proven outside every source base.
    # Overlapping source row ranges fail generation rather than choosing one.
    if structures:
        row_candidates=[]
        for y in range(64):
            possible=[i for i,s in enumerate(structures)
                      if s['quarter_field_origin'][1]//8 <= y < (s['quarter_field_origin'][1]+s['size'][1]+7)//8]
            assert len(possible)<=1, 'Row broad phase needs disjoint source base row ranges'
            row_candidates.append(possible[0] if possible else 255)
        collision.append('.segment "RODATA"')
        collision.append('tc_base_by_row: .byte '+','.join(map(str,row_candidates)))
        collision.append('.segment "BANK00"')
    for label,values in [
        ('tc_banks',[s['bank'] for s in structures]),
        ('tc_origin_x_lo',[(s['quarter_field_origin'][0]*32)&255 for s in structures]),
        ('tc_origin_x_hi',[(s['quarter_field_origin'][0]*32)>>8 for s in structures]),
        ('tc_origin_y_lo',[(s['quarter_field_origin'][1]*32)&255 for s in structures]),
        ('tc_origin_y_hi',[(s['quarter_field_origin'][1]*32)>>8 for s in structures]),
        ('tc_widths',[s['size'][0] for s in structures]),('tc_heights',[s['size'][1] for s in structures]),
        ('tc_payload_offsets',[s['payload_offset'] for s in structures]),
        ('tc_min_x',[s['quarter_field_origin'][0]//8-1 for s in structures]),
        ('tc_max_x',[(s['quarter_field_origin'][0]+s['size'][0])//8+2 for s in structures]),
        ('tc_min_y',[s['quarter_field_origin'][1]//8-1 for s in structures]),
        ('tc_max_y',[(s['quarter_field_origin'][1]+s['size'][1])//8+2 for s in structures])]:
        collision.append(label+': .byte '+','.join(map(str,values or [0])))
    for label,values in (
        ('tc_field_min_x',[s['quarter_field_origin'][0]//4 for s in structures]),
        ('tc_field_max_x',[(s['quarter_field_origin'][0]+s['size'][0]+3)//4 for s in structures]),
        ('tc_field_min_y',[s['quarter_field_origin'][1]//4 for s in structures]),
        ('tc_field_max_y',[(s['quarter_field_origin'][1]+s['size'][1]+3)//4 for s in structures])):
        collision.append(label+': .byte '+','.join(map(str,values or [0])))
    for label,values in (
        ('tc_column_min_x',[s['quarter_field_origin'][0]//8 for s in structures]),
        ('tc_column_max_x',[(s['quarter_field_origin'][0]+s['size'][0]+7)//8 for s in structures]),
        ('tc_column_min_y',[s['quarter_field_origin'][1]//8 for s in structures]),
        ('tc_column_max_y',[(s['quarter_field_origin'][1]+s['size'][1]+7)//8 for s in structures])):
        collision.append(label+': .byte '+','.join(map(str,values or [0])))
    for endpoint in ('entry','exit'):
        for key in ('x','y'):
            for byte in ('lo','hi'):
                values=[(t[endpoint][key] if byte=='lo' else t[endpoint][key]>>8)&255 for t in teleports]
                collision.append(f'tc_{endpoint}_{key}_{byte}: .byte '+','.join(map(str,values or [0])))
        for key in ('height','angle'):
            collision.append(f'tc_{endpoint}_{key}: .byte '+','.join(str(t[endpoint][key]) for t in teleports or [{endpoint:{key:0}}]))
    for label,values in [('tc_row_first',collision_first),('tc_row_bank',[b for b,a in collision_rows]),('tc_row_lo',[a&255 for b,a in collision_rows]),('tc_row_hi',[a>>8 for b,a in collision_rows])]:
        collision.append(label+': .byte '+','.join(map(str,values or [0])))
    (build/'terrain_game_collision_tables.inc').write_text('\n'.join(collision)+'\n')
    # A conservative upper envelope can prove a complete actor-to-actor box
    # clear without walking its individual source columns. It never decides a
    # ray is blocked; boxes touching taller geometry use the exact traversal.
    fields=b''.join((source/f'field-{bank}.bin').read_bytes() for bank in range(4))[::2]
    envelope=bytearray(max(fields[(y*2+dy)*128+x*2+dx] for dy in range(2) for dx in range(2))
                       for y in range(64) for x in range(64)) if structures else bytearray((source/'floors.bin').read_bytes())
    for base in structures:
        folder=ROOT/'build/terrain-game/structures'
        offsets=(folder/(base['team']+'-span-rows.bin')).read_bytes()
        payload=(folder/(base['team']+'-spans-rle.bin')).read_bytes()
        ox,oy=base['quarter_field_origin']
        for row in range(base['size'][1]):
            at=int.from_bytes(offsets[row*2:row*2+2],'little');column=0
            while column<base['size'][0]:
                run,count=payload[at:at+2];at+=2
                top=max((payload[at+i*4+1] for i in range(count)),default=0)
                for cx in range(column,column+run):
                    index=((oy+row)//8)*64+(ox+cx)//8
                    envelope[index]=max(envelope[index],top)
                column+=run;at+=count*4
    assert len(envelope)==4096
    (build/'terrain_sight_upper.bin').write_bytes(envelope)
    (build/'terrain_game_sight_tables.inc').write_text('\n'.join(
        [line.replace('tc_','tl_',1) for line in collision if line.startswith(('tc_min_','tc_max_'))]+
        [label+': .byte '+','.join(map(str,values or [0])) for label,values in (
            ('tl_tile_min_x',[s['quarter_field_origin'][0]//8 for s in structures]),
            ('tl_tile_max_x',[(s['quarter_field_origin'][0]+s['size'][0]+7)//8 for s in structures]),
            ('tl_tile_min_y',[s['quarter_field_origin'][1]//8 for s in structures]),
            ('tl_tile_max_y',[(s['quarter_field_origin'][1]+s['size'][1]+7)//8 for s in structures]))])+'\n')
    counts=[0]*len(colours)
    for bank in range(4):
        field=(source/f'field-{bank}.bin').read_bytes()
        for height,colour in zip(field[::2],field[1::2]):
            if height!=255:counts[colour]+=1
    palettes=[]
    for family in range(4):
        candidates=[i for i,f in enumerate(receipt['families']) if i>=2 and f==family and colours[i] not in (15,colours[0])]
        candidates.sort(key=lambda i:(-counts[i],i))
        shades=[]
        for i in candidates:
            if colours[i] not in shades:shades.append(colours[i])
        while len(shades)<2:shades.append(shades[-1] if shades else 16)
        palettes.append([15,colours[0],*shades[:2]])
    (build/'terrain_game_palette.inc').write_text('tr_game_palette: .byte '+','.join(str(c) for p in palettes for c in p)+'\n')
    transfer=[]
    for palette in palettes:
        for colour in range(16):
            if colour>=len(colours): transfer.append(0);continue
            costs=[float(nes.lab_dist(nes.NES_LAB[colours[colour]],nes.NES_LAB[c])) for c in palette]
            transfer.append(min(range(4),key=lambda i:costs[i]))
    encoding=['; Generated colour tables for the BANK00 streaming tile encoder.',
              'tr_families: .byte '+','.join(map(str,receipt['families'])),
              'tr_transfer: .byte '+','.join(map(str,transfer)),
              'tr_transfer_top: .byte '+','.join(str(c*5) for c in transfer),
              'tr_transfer_bottom: .byte '+','.join(str(c*80) for c in transfer)]
    (build/'terrain_game_encoding.inc').write_text('\n'.join(encoding)+'\n')
    tables=['; Generated native terrain game tables, source-derived data stays ignored.',
            f'TR_EYE_HEIGHT = {eye_height}',
            f'TR_STRUCT_COUNT = {len(structures)}',
            'tr_strides: .byte 2,1,4']
    for label,values in [('tr_ray_banks',ray_banks),('tr_ray_lo',[a&255 for a in ray_addresses]),('tr_ray_hi',[a>>8 for a in ray_addresses])]:
        tables.append(label+': .byte '+','.join(map(str,values)))
    (build/'terrain_game_tables.inc').write_text('\n'.join(tables)+'\n')
    metadata=[]
    for label,values in [
        ('ts_banks',[s['bank'] for s in structures]),
        ('ts_origin_x_lo',[(s['quarter_field_origin'][0]*64)&255 for s in structures]),
        ('ts_origin_x_hi',[(s['quarter_field_origin'][0]*64)>>8 for s in structures]),
        ('ts_origin_y_lo',[(s['quarter_field_origin'][1]*64)&255 for s in structures]),
        ('ts_origin_y_hi',[(s['quarter_field_origin'][1]*64)>>8 for s in structures]),
        ('ts_widths',[s['size'][0] for s in structures]),('ts_heights',[s['size'][1] for s in structures]),
        ('ts_max_x_lo',[(s['size'][0]*64+512)&255 for s in structures]),
        ('ts_max_x_hi',[(s['size'][0]*64+512)>>8 for s in structures]),
        ('ts_max_y_lo',[(s['size'][1]*64+512)&255 for s in structures]),
        ('ts_max_y_hi',[(s['size'][1]*64+512)>>8 for s in structures]),
        ('ts_payload_offsets',[s['payload_offset'] for s in structures])]:
        metadata.append(label+': .byte '+','.join(map(str,values or [0])))
    (build/'terrain_game_structures.inc').write_text('\n'.join(metadata)+'\n')
    lines=['.segment "TERRAIN_DATA35"']
    for bank,data in blocks.items():
        path=build/f'terrain-game-bank-{bank}.bin';path.write_bytes(data)
        if bank==34:lines += ['.segment "TERRAIN_COLLISION_DATA34"']
        elif bank!=35: lines += [f'.segment "BANK{bank:02d}"','.res $800,$FF']
        lines.append('.incbin "'+path.name+'"')
    overlay=build/'terrain_game_banks.s';overlay.write_text('\n'.join(lines)+'\n')
    config=(ROOT/'cfg/haloce.cfg').read_text()
    config=config.replace('    BANK36:', '    TERRAIN_DATA35: load = PRG35, type = ro, start = $A800;\n    BANK36:')
    config=config.replace('    BANK35:', '    TERRAIN_COLLISION_DATA34: load = PRG34, type = ro, start = $A800;\n    BANK35:')
    (build/'terrain_game.cfg').write_text(config)
    (build/'terrain-game-source.json').write_text(json.dumps(dict(map=map_name,source_sha256=receipt['source_sha256'],
        data_banks=list(blocks),kernel_bytes=KERNEL_SIZE,palettes=palettes,transfer=transfer,source_colours=colours,
        eye_height=eye_height,eye_height_source_world=camera_height,
        collision_height=collision_height,collision_radius=collision_radius,
        collision_height_source_world=body_height,collision_radius_source_world=body_radius,
        teleports=teleports,
        collision_direct_bytes=sum(s['size'][0]*s['size'][1]*2 for s in structures),collision_special_columns=special_columns,
        structures=structures,
        limitations=['source spatial base slabs; vertical-face colour is inferred','initial Blood Gulch base collision only; full collision/gravity and elevation-aware combat pending','scenery object port pending']),indent=2)+'\n')
    return overlay


def install(build,rom):
    import re
    debug=(build/'haloce.dbg').read_text()
    def symbol(name):return int(re.search(r'sym\tid=\d+,name="'+name+r'",[^\n]*?val=0x([0-9A-F]+)',debug)[1],16)
    start=symbol('terrain_game_view');end=symbol('terrain_game_kernel_end')
    assert start==0xA000 and end<=0xA800,(hex(start),hex(end))
    data=bytearray(rom.read_bytes())
    kernel=data[16+35*8192:16+35*8192+KERNEL_SIZE]
    for bank in range(36,47):data[16+bank*8192:16+bank*8192+KERNEL_SIZE]=kernel
    rom.write_bytes(data)
    assert all(data[16+b*8192:16+b*8192+KERNEL_SIZE]==kernel for b in range(35,47))
    return dict(kernel_bytes=end-start,kernel_sha256=hashlib.sha256(kernel).hexdigest())
