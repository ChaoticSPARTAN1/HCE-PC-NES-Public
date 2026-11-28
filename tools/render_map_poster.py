"""Create a 4x5 poster from 19 actual NES overhead maps and the NES main menu.

Uses emulator captures bound to the supplied ROM; never reads Xbox map caches.
The separate poster backgrounds are colorful; NES foreground pixels keep their
original colors. Does not build/change ROMs or write SD cards. Generated media
and receipts remain in ignored build/posters/map-atlas.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import site
import struct
import subprocess
import sys

sys.dont_write_bytecode = True
if site.getusersitepackages() not in sys.path:
    sys.path.append(site.getusersitepackages())
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parents[1]
PAIRS = [
    ('#227d92','#15374f'), ('#7baec7','#304d80'),
    ('#745297','#30264e'), ('#b36b3e','#573c43'),
    ('#638b9b','#283951'), ('#537fa5','#293d5a'),
    ('#397f94','#302d6b'), ('#87639d','#382c61'),
    ('#b57564','#503549'), ('#4b9b84','#203f61'),
    ('#458f90','#163a59'), ('#6775b8','#33375b'),
    ('#b88741','#533d52'), ('#ad6850','#57364c'),
    ('#379fa0','#1c4667'), ('#8b729f','#384667'),
    ('#679cbe','#344979'), ('#8c8951','#354c62'),
    ('#507e73','#283c5b'), ('#356eaa','#182d51'),
]


def digest(path):
    h = hashlib.sha256()
    with Path(path).open('rb') as f:
        for chunk in iter(lambda: f.read(1 << 20), b''):
            h.update(chunk)
    return h.hexdigest()


def font(size, bold=False):
    candidates = (('bahnschrift.ttf', 'arialbd.ttf', 'DejaVuSans-Bold.ttf') if bold
                  else ('segoeui.ttf', 'arial.ttf', 'DejaVuSans.ttf'))
    for name in candidates:
        for p in (Path(name), Path(os.environ.get('WINDIR', '/Windows'))/'Fonts'/name):
            try:
                return ImageFont.truetype(str(p), size)
            except OSError:
                pass
    return ImageFont.load_default(size=size)


def fit_text(draw, text, width, size, bold=True):
    while size > 14:
        f = font(size, bold)
        if draw.textbbox((0,0), text, font=f)[2] <= width:
            return f
        size -= 1
    return font(size, bold)


class NesRom:
    """Names and dimensions are decoded from the exact compiled ROM/debug pair."""
    def __init__(self,path):
        self.path=path.resolve();self.data=self.path.read_bytes();self.sha=digest(self.path)
        if self.data[:4]!=b'NES\x1a':raise ValueError('Expected an iNES ROM')
        dbg=self.path.parent/'haloce.dbg'
        manifest=json.loads(self.path.with_suffix('.build.json').read_text())
        if manifest.get('quick') or manifest['rom_sha256']!=self.sha or manifest['debug_sha256']!=digest(dbg):
            raise ValueError('A matching full NES ROM, debug file and build manifest are required')
        self.symbols={};self.segments={}
        for line in dbg.read_text().splitlines():
            if not line.startswith(('sym\t','seg\t')):continue
            f={k:v.strip('"') for k,v in re.findall(r'(\w+)=("[^"\n]*"|[^,\n]+)',line)}
            if line.startswith('seg\t'):self.segments[f['id']]=f
            elif 'seg' in f:self.symbols[f['name']]=f
        self.maps=[]
        for i in range(19):
            off=self.offset(f'map_hdr_{i:02d}');ident,shift,height=self.data[off:off+3]
            if ident!=i or not 1<=height<=64 or not 1<=2**shift<=64:raise ValueError('Invalid compiled map header')
            self.maps.append(dict(id=i,name=self.string(f'map_name_{i:02d}'),desc=self.string(f'map_desc_{i:02d}'),width=2**shift,height=height))
    def offset(self,name):
        s=self.symbols[name];seg=self.segments[s['seg']]
        return int(seg['ooffs'],0)+int(s['val'],0)-int(seg['start'],0)
    def string(self,name):
        start=self.offset(name);end=self.data.index(0,start,start+128)
        return self.data[start:end].decode('ascii')


def find_captures(project,rom_sha):
    found={}
    for receipt in sorted((project/'build/previews/map-display').glob('*/result.json'),key=lambda p:p.stat().st_mtime_ns):
        if any(x in receipt.parent.name for x in ('-split','-type','-baseline')):continue
        data=json.loads(receipt.read_text())
        if data.get('rom_sha256')!=rom_sha or not data.get('validation_passed'):continue
        for index,row in enumerate(data['maps'],1):
            screenshot=receipt.parent/f'map{index}-stable-12.png'
            if screenshot.exists() and row['captured_frames']>=12 and not row['missing_map_frames'] and not row['overwritten_combo_tiles']:
                found[row['map']]=(screenshot,receipt)
    return found


def nes_overheads(project,rom,out,recapture):
    """Use real NES loading-overview captures; never read source Xbox maps."""
    captures=find_captures(project,rom.sha)
    if recapture or set(captures)!=set(range(19)):
        for group in (range(0,7),range(7,14),range(14,19)):
            ids=','.join(map(str,group))
            print('Capturing NES maps '+ids,flush=True)
            result=subprocess.run([sys.executable,'-I',str(project/'tools/test_map_display.py'),
                '--maps',ids,'--rom',str(rom.path),'--no-bots'],cwd=project,capture_output=True,timeout=150)
            (out/('capture-'+ids+'.log')).write_bytes(result.stdout+result.stderr)
            if result.returncode:raise RuntimeError('NES overview capture failed; see capture log')
        captures=find_captures(project,rom.sha)
    if set(captures)!=set(range(19)):raise ValueError('Missing qualified NES captures for one or more maps')
    return captures


def extract_overview(screenshot):
    # This exact band is used by the game's overhead display (tile rows 6..21).
    # Only border-connected black backdrop becomes transparent. Every retained
    # foreground pixel keeps its original NES screenshot RGB value.
    from collections import deque
    image=Image.open(screenshot).convert('RGB').crop((0,48,256,176))
    pixels=np.asarray(image);black=pixels.max(axis=2)<=4
    h,w=black.shape;outside=np.zeros((h,w),dtype=bool);pending=deque()
    for x in range(w):pending.extend(((0,x),(h-1,x)))
    for y in range(h):pending.extend(((y,0),(y,w-1)))
    while pending:
        y,x=pending.popleft()
        if not 0<=x<w or not 0<=y<h or outside[y,x] or not black[y,x]:continue
        outside[y,x]=True;pending.extend(((y-1,x),(y+1,x),(y,x-1),(y,x+1)))
    alpha=np.where(outside,0,255).astype(np.uint8)
    if np.count_nonzero(alpha)<30:raise ValueError('NES map capture is empty')
    rgba=np.dstack((pixels,alpha));assert np.array_equal(rgba[alpha>0,:3],pixels[alpha>0])
    return Image.fromarray(rgba),dict(crop=[0,48,256,176],foreground_rgb_unchanged=True,
        foreground_pixels=int(np.count_nonzero(alpha)),background='Only border-connected black padding removed')


def capture_menu(project, rom, out):
    runtime = out/'menu-capture/runtime'
    runtime.mkdir(parents=True,exist_ok=True)
    original = project/'tools-local/mesen'
    for p in original.iterdir():
        if p.suffix.lower() in ('.exe','.dll','.txt') and not (runtime/p.name).exists():
            shutil.copy2(p,runtime/p.name)
    settings = json.loads((original/'settings.json').read_text(encoding='utf-8-sig'))
    settings.setdefault('Nes',{}).update(Port1={'Type':'NesController'},Port2={'Type':'NesController'})
    (runtime/'settings.json').write_text(json.dumps(settings))
    save=runtime/'Saves'/rom.with_suffix('.sav').name
    save.unlink(missing_ok=True)  # Only this poster's isolated capture runtime.
    debug=rom.parent/'haloce.dbg'
    address=None
    if debug.exists():
        match=re.search(r'name="ui_scr"[^\n]*?val=0x([0-9A-F]+)',debug.read_text())
        if match: address=int(match[1],16)
    lua=out/'menu-capture/capture.lua'
    lua.write_text('''local frame=0
emu.addEventCallback(function()
 emu.setInput({start=frame>=100 and frame<105},0,0)
 emu.setInput({},0,1)
end,emu.eventType.inputPolled)
emu.addEventCallback(function()
 frame=frame+1
 if frame==240 then
  local address=tonumber(os.getenv('POSTER_SCREEN') or '')
  local screen=address and emu.read(address,emu.memType.nesDebug) or -1
  if address and screen~=1 then error('Capture is not S_MENU') end
  local f=assert(io.open(os.getenv('POSTER_IMAGE'),'wb'));f:write(emu.takeScreenshot());f:close()
  emu.stop(0)
 end
end,emu.eventType.endFrame)
''')
    png=out/'menu-capture/main-menu.png'
    png.unlink(missing_ok=True)
    env=dict(os.environ,POSTER_IMAGE=png.as_posix(),POSTER_SCREEN='' if address is None else str(address))
    result=subprocess.run([str(runtime/'Mesen.exe'),'--testRunner',str(lua),str(rom),'--timeout=60'],env=env,capture_output=True,timeout=75)
    (out/'menu-capture/runtime.log').write_bytes(result.stdout+result.stderr)
    if result.returncode or not png.is_file():
        raise RuntimeError('Main menu capture failed; see private capture log')
    return Image.open(png).convert('RGBA'),dict(kind='actual NES main menu',rom_sha256=digest(rom),
        image_sha256=digest(png),capture_frame=240,screen_verified=address is not None)


def gradient(size, pair):
    w,h=size
    colours=[np.array(tuple(bytes.fromhex(c.lstrip('#'))),dtype=float) for c in pair]
    yy,xx=np.mgrid[:h,:w]
    t=np.clip(.65*yy/h+.35*xx/w,0,1)[...,None]
    return Image.fromarray(np.clip(colours[0]*(1-t)+colours[1]*t,0,255).astype(np.uint8)).convert('RGBA')


def tile(index,title,description,art,size):
    w,h=size
    panel=gradient(size,PAIRS[index-1])
    decoration=Image.new('RGBA',size);d=ImageDraw.Draw(decoration)
    # Geometric background decoration is separate from the actual map silhouette.
    for x in range(40,w,80): d.line((x,110,x,h-200), fill=(255,255,255,15),width=1)
    d.rounded_rectangle((1,1,w-2,h-2),radius=24,outline=(167,207,231,145),width=2)
    panel=Image.alpha_composite(panel,decoration);d=ImageDraw.Draw(panel)
    d.text((38,29),f'{index:02d}',font=font(35,True),fill='#c9edfa')
    label='MAIN MENU' if index==20 else 'NES OVERHEAD'
    lf=font(22,True);bounds=d.textbbox((0,0),label,font=lf)
    d.text((w-38-bounds[2],39),label,font=lf,fill='#dceaf2')
    area=(w-100,h-275)
    art=art.copy()
    if index!=20:
        bbox=art.getchannel('A').getbbox()
        if bbox: art=art.crop(bbox)
    scale=min(area[0]/art.width,area[1]/art.height)
    art=art.resize((round(art.width*scale),round(art.height*scale)),Image.Resampling.NEAREST)
    x=(w-art.width)//2;y=110+(area[1]-art.height)//2
    shadow=Image.new('RGBA',size);shadow.paste((0,0,0,150),(x+10,y+18,x+10+art.width,y+18+art.height),art.getchannel('A'))
    panel=Image.alpha_composite(panel,shadow.filter(ImageFilter.GaussianBlur(13)))
    if index!=20:
        outline=art.getchannel('A').filter(ImageFilter.MaxFilter(3))
        glow=Image.new('RGBA',size)
        glow.paste((190,224,235,90),(x,y,x+art.width,y+art.height),outline)
        panel=Image.alpha_composite(panel,glow)
    panel.alpha_composite(art,(x,y))
    d=ImageDraw.Draw(panel)
    d.line((38,h-152,w-38,h-152),fill=(208,232,242,120),width=2)
    f=fit_text(d,title,w-76,46)
    d.text((38,h-130),title,font=f,fill='#ffffff')
    f=fit_text(d,description,w-76,24,False)
    d.text((38,h-62),description,font=f,fill='#cfe4ed')
    return panel.convert('RGB')


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--project','--asset-project',dest='project',type=Path,default=ROOT,help='NES checkout with Mesen and capture tools')
    ap.add_argument('--rom',type=Path,required=True,help='Exact full NES game ROM; uses matching haloce.dbg/build manifest')
    ap.add_argument('--output-dir',type=Path,default=ROOT/'build/posters/map-atlas')
    ap.add_argument('--recapture','--refresh',dest='recapture',action='store_true',help='Recapture every map instead of reusing qualified NES captures')
    args=ap.parse_args();project=args.project.resolve();out=args.output_dir.resolve();out.mkdir(parents=True,exist_ok=True)
    for name in ('overheads','captures','frames'):(out/name).mkdir(exist_ok=True)
    rom=NesRom(args.rom);captures=nes_overheads(project,rom,out,args.recapture)
    poster=gradient((4000,5600),('#111e32','#07111f')).convert('RGB');d=ImageDraw.Draw(poster)
    d.text((112,63),'HALO CE',font=font(132,True),fill='#f4f9ff')
    d.text((790,88),'NES',font=font(100,True),fill='#68cdf2')
    d.text((120,231),'THE MULTIPLAYER ATLAS',font=font(41,True),fill='#cde3f0')
    f=font(28);label='19 NES MAPS  /  01 MAIN MENU';box=d.textbbox((0,0),label,font=f)
    d.text((3888-box[2],245),label,font=f,fill='#91b7ce');d.line((112,325,3888,325),fill='#396783',width=3)
    frames=[];size=(920,985)
    for cfg in rom.maps:
        index=cfg['id']+1;print(f"Rendering NES {index:02d}/20 {cfg['name']}",flush=True)
        screenshot,receipt=captures[cfg['id']]
        slug=re.sub('[^a-z0-9]+','-',cfg['name'].lower()).strip('-')
        raw=out/'captures'/f'{index:02d}-{slug}-nes.png';shutil.copy2(screenshot,raw)
        art,info=extract_overview(raw);art_path=out/'overheads'/f'{index:02d}-{slug}.png';art.save(art_path)
        info.update(kind='Actual NES loading overview',rom_sha256=rom.sha,
            capture_sha256=digest(raw),capture_receipt_sha256=digest(receipt),overhead_sha256=digest(art_path),
            compiled_map_dimensions=[cfg['width'],cfg['height']],capture_frame_in_stable_sequence=12)
        card=tile(index,cfg['name'],cfg['desc'],art,size);path=out/'frames'/f'{index:02d}-{slug}.png';card.save(path)
        row,col=divmod(index-1,4);poster.paste(card,(112+col*952,432+row*1017))
        frames.append(dict(frame=index,name=cfg['name'],map_id=cfg['id'],row=row+1,column=col+1,
            image=path.name,sha256=digest(path),source=info))
    print('Capturing NES main menu for frame 20',flush=True)
    art,info=capture_menu(project,rom.path,out);card=tile(20,'MAIN MENU','HALO CE / NES',art,size)
    path=out/'frames/20-main-menu.png';card.save(path);poster.paste(card,(2968,4500))
    frames.append(dict(frame=20,name='MAIN MENU',row=5,column=4,image=path.name,sha256=digest(path),source=info))
    d=ImageDraw.Draw(poster);d.text((112,5522),'ACTUAL NES OVERHEAD MAPS',font=font(22,True),fill='#93b9ce')
    label='NES PIXELS  /  COLORFUL POSTER BACKGROUNDS  /  FRAME 20: MAIN MENU';f=font(20)
    box=d.textbbox((0,0),label,font=f);d.text((3888-box[2],5524),label,font=f,fill='#93b9ce')
    full=out/'halo-ce-nes-overhead-poster.png';poster.save(full,dpi=(300,300))
    preview=out/'halo-ce-nes-overhead-poster-preview.jpg';poster.resize((1200,1680),Image.Resampling.LANCZOS).save(preview,quality=94)
    assert len(frames)==20 and [x['map_id'] for x in frames[:-1]]==list(range(19))
    assert frames[-1]['source']['screen_verified'] and digest(rom.path)==rom.sha
    manifest=dict(format=2,generator_sha256=digest(Path(__file__)),rom_sha256=rom.sha,
        layout=dict(columns=4,rows=5,order='row-major',size=list(poster.size),dpi=300),frames=frames,
        poster_sha256=digest(full),scope='Actual NES loading map captures and NES main menu; no Xbox map imagery or ROM changes')
    (out/'poster-manifest.json').write_text(json.dumps(manifest,indent=2)+'\n')
    command=['python','tools/render_map_poster.py','--project',os.path.relpath(project,ROOT),'--rom',os.path.relpath(rom.path,ROOT)]
    (out/'REGENERATE.txt').write_text('From the HaloCE-NES project folder, run:\n\n'+subprocess.list2cmdline(command)+'\n\n'
        'Requires Python, numpy, Pillow, the full NES ROM/debug/build manifest and the project Mesen capture tools.\n'
        'Uses actual NES loading-map screenshots bound to the exact ROM; no Xbox caches or texture renders are read.\n'
        'Add --recapture to regenerate all 19 NES captures. The main menu is freshly captured each run.\n'
        'Panels 1..19: NES maps in map-ID order. Panel 20: actual NES main menu (bottom right).\n'
        'Only border-connected black padding is removed from map crops; retained NES RGB pixels are unchanged.\n'
        'Color gradients are poster backgrounds. All map art remains NES pixels, enlarged with nearest-neighbor scaling.\n'
        'Output: 4000x5600 PNG at 300 DPI, JPEG preview, 20 individual frames and provenance manifest.\n'
        'No ROM rebuild/change, SD-card writes or publishing.\n',encoding='utf-8')
    print(json.dumps(dict(poster=str(full),preview=str(preview),frames=20,source='Actual NES ROM',rom_sha256=rom.sha),indent=2))


if __name__=='__main__':main()
