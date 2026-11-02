"""Trace loading-screen bank switches and palettes across real match transitions."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
sys.dont_write_bytecode=True

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'tools'))
import run_game_test as game
from assets.map_config import MAPS


def background_changes(out, index):
    import site
    sys.path.append(site.getusersitepackages())
    from PIL import Image, ImageChops, ImageDraw, ImageOps
    previous = None
    changed = unexplained = captures = 0
    for number in range(1,25):
        path=out/f'map{index}-stable-{number}.png'
        if not path.exists():
            break
        pixels=Image.open(path).convert('RGB').crop((0,48,256,176))
        mask=Image.new('L',pixels.size)
        draw=ImageDraw.Draw(mask)
        for line in path.with_suffix('.txt').read_text().splitlines():
            x,y=map(int,line.split(','))
            draw.rectangle((x-1,y-49,x+8,y-40),fill=255)
        captures+=1
        if previous:
            delta=ImageChops.difference(previous[0],pixels).convert('L').point(lambda n:255 if n else 0)
            changed+=delta.histogram()[255]
            masked=ImageChops.multiply(delta,ImageOps.invert(ImageChops.lighter(mask,previous[1])))
            unexplained+=masked.histogram()[255]
        previous=pixels,mask
    return dict(captures=captures,changed_pixels=changed,background_changed_pixels=unexplained)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--maps', default='0,5,0')
    parser.add_argument('--gametype', type=int, choices=range(5), default=0)
    parser.add_argument('--rom', type=Path, default=ROOT/'build/haloce.nes')
    parser.add_argument('--split',action='store_true',help='load maps with two joined humans')
    parser.add_argument('--no-bots',action='store_true',help='isolate map loading from combat stress')
    parser.add_argument('--expect-flicker', action='store_true', help='verify the preserved pre-fix ROM reproduces the edge artifact')
    args=parser.parse_args()
    ids=[int(n) for n in args.maps.split(',')]
    if not ids or any(n<0 or n>=19 for n in ids):
        raise ValueError('invalid map sequence')
    rom_path=args.rom.resolve()
    debug_path=rom_path.parent/'haloce.dbg'
    manifest_path=rom_path.with_suffix('.build.json')
    if not manifest_path.exists():
        manifest_path=rom_path.parent/'haloce.build.json'
    manifest=json.loads(manifest_path.read_text())
    if (manifest['quick'] or manifest['rom_sha256']!=hashlib.sha256(rom_path.read_bytes()).hexdigest()
            or manifest['debug_sha256']!=hashlib.sha256(debug_path.read_bytes()).hexdigest()):
        raise ValueError('map test requires a matching full ROM, debug file and manifest')
    runtime=ROOT/'tools-local/mesen-map-display'
    runtime.mkdir(parents=True,exist_ok=True)
    original=ROOT/'tools-local/mesen'
    for p in original.iterdir():
        if p.suffix.lower() in ('.exe','.dll','.txt') and not (runtime/p.name).exists():
            shutil.copy2(p,runtime/p.name)
    config=json.loads((original/'settings.json').read_text(encoding='utf-8-sig'))
    config.setdefault('Nes',{}).update(Port2={'Type':'NesController'},
        EnablePpuOamRowCorruption=True, EnableOamDecay=True, EnablePpuSpriteEvalBug=True)
    (runtime/'settings.json').write_text(json.dumps(config),encoding='utf-8')
    (runtime/'Saves'/rom_path.with_suffix('.sav').name).unlink(missing_ok=True)
    debug=debug_path.read_text()
    names=['start_match','map_id','ui_loading','render_set_scale','pal_buffer','gm_over','st_pal','gm_type','gm_teams','mode','init_bots']
    syms={}
    for name in names:
        match=re.search(r'sym\tid=\d+,name="'+name+r'",[^\n]*?val=0x([0-9A-F]+)',debug)
        if not match:
            raise ValueError('missing map-display symbol '+name)
        syms[name]=int(match[1],16)
    parent=re.search(r'sym\tid=(\d+),name="ld_band",',debug).group(1)
    tile=re.search(r'sym\t[^\n]*name="@put",[^\n]*parent='+parent+r',[^\n]*val=0x([0-9A-F]+)',debug)
    syms['loading_tile_write']=int(tile[1],16)
    rom=rom_path.read_bytes()
    bad_combos=[]
    for code in range(256):
        pixels=[[((code >> ((x//4)*2+(y//4)*4)) & 3) for x in range(8)] for y in range(8)]
        expected=bytes(sum(((pixels[y][x]>>plane)&1)<<(7-x) for x in range(8)) for plane in range(2) for y in range(8))
        offset=16+0x80000+code*16
        if rom[offset:offset+16]!=expected:
            bad_combos.append(code)
    steps=game.FRONT+(game.JOIN_SPLIT if args.split else game.JOIN_SOLO)+[(10,'A',None),(game.W,'',None),
        (10,'A',None),(game.W,'',None),(10,'A',None),(game.W,'',None),(10,'T',None)]
    frame,events=0,[]
    for delay,buttons,_ in steps:
        frame+=delay
        if buttons:
            events.append(f'{frame}-{frame+2}:{buttons}')
            frame+=3
    out=ROOT/'build/previews/map-display'/('-'.join(map(str,ids))+(f'-type{args.gametype}' if args.gametype else '')+
        ('-baseline' if args.expect_flicker else '')+('-split' if args.split else '')+('-no-bots' if args.no_bots else ''))
    out.mkdir(parents=True,exist_ok=True)
    env=dict(os.environ, MAP_OUT=out.as_posix(), MAP_IDS=','.join(map(str,ids)),
        MAP_SYMS=';'.join(f'{k}={v}' for k,v in syms.items()),MAP_SCRIPT=';'.join(events),
        MAP_BAD_COMBOS=','.join(map(str,bad_combos)))
    env['MAP_GAMETYPE']=str(args.gametype)
    env['MAP_NO_BOTS']=str(int(args.no_bots))
    (out/'result.json').unlink(missing_ok=True)
    subprocess.run([str(runtime/'Mesen.exe'),'--testRunner',
        (ROOT/'tools/test_map_display.lua').as_posix(),rom_path.as_posix(),
        '--timeout=90'],env=env,timeout=120,check=True)
    result=json.loads((out/'result.json').read_text())
    result['rom_sha256']=hashlib.sha256(rom).hexdigest()
    result['validation_passed']=False
    for index,row in enumerate(result['maps'],1):
        row.update(background_changes(out,index))
    (out/'result.json').write_text(json.dumps(result,indent=2)+'\n')
    print(dict(matches=result['matches'],palette_failures=result['palette_failures'],
        missing_map_frames=sum(r['missing_map_frames'] for r in result['maps']),
        overwritten_combo_tiles=sum(r['overwritten_combo_tiles'] for r in result['maps']),
        background_changed_pixels=sum(r['background_changed_pixels'] for r in result['maps']),
        result=out.relative_to(ROOT).as_posix()+'/result.json'))
    assert result['matches']==len(ids)
    assert result['palette_failures']==0
    assert all(r['overwritten_combo_tiles']==0 for r in result['maps']), 'loading map uses replaced combo art'
    for row in result['maps']:
        assert row['humans']==(2 if args.split else 1), 'map loaded with the wrong human count'
        pal=MAPS[row['map']]['pal']
        expected=[15,pal[0],pal[2],pal[3],15,pal[1],pal[2],pal[3],
                  15,pal[0],pal[4],pal[5],15,pal[1],pal[4],pal[5]]
        if manifest.get('base_lod') and row['map']==10:
            # The reviewed Blood Gulch build reserves the second wall hue for
            # its metal bases; sky, grass and canyon shades stay map-specific.
            expected[10]=expected[14]=0x10
            expected[11]=expected[15]=0x2D
        assert row['palette']==expected, 'ROM map palette differs from current map configuration'
        assert row['missing_map_frames']==0
        assert 40<=row['start_min']<=row['start_max']<48
        assert 176<=row['end_min']<=row['end_max']<192
        assert row['captures']==row['captured_frames']==24
        if args.expect_flicker:
            assert row['background_changed_pixels']>0, 'baseline failed to reproduce loading flicker'
        else:
            assert row['background_changed_pixels']==0
    result['validation_passed']=True
    (out/'result.json').write_text(json.dumps(result,indent=2)+'\n')


if __name__=='__main__':
    main()
