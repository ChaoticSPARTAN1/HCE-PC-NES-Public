"""Regenerate native game inputs from explicitly supplied compatible v5 caches.

The shared installer must first regenerate the full game's assets from its
validated backups. This entry point supplies the native fields/base solids;
it does not substitute an old developer ROM for a source-media conversion.
"""
import sys
sys.dont_write_bytecode=True
from pathlib import Path
import argparse,hashlib,json,os,subprocess,shutil

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'tools'))
from assets.map_config import MAPS
SUPPORTED=('bloodgulch','sidewinder','timberland')

def sha(path):
    h=hashlib.sha256()
    with path.open('rb') as stream:
        for block in iter(lambda:stream.read(1<<20),b''):h.update(block)
    return h.hexdigest()

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source-maps',type=Path,required=True,
                        help='validated Xbox-compatible v5 maps, including converted PC maps when needed')
    parser.add_argument('--definitions',type=Path,required=True,help='Invader HEK definition directory')
    parser.add_argument('--map',choices=SUPPORTED,default='bloodgulch')
    parser.add_argument('--expected-source-sha256',help='installer-validated selected cache digest')
    parser.add_argument('--build',action='store_true',help='also assemble with already-regenerated shared game assets')
    parser.add_argument('--source-menu-audio',action='store_true',help='use the original-source menu backend')
    args=parser.parse_args()
    if args.source_menu_audio and not args.build:parser.error('--source-menu-audio requires --build')
    maps=args.source_maps.resolve(strict=True);definitions=args.definitions.resolve(strict=True)
    if not maps.is_dir() or not definitions.is_dir():parser.error('source maps and definitions must be directories')
    cache=maps/(args.map+'.map')
    if not cache.is_file() or cache.is_symlink():parser.error('selected compatible cache is missing or is a symlink')
    if not 2048<cache.stat().st_size<=192<<20:parser.error('selected cache exceeds supported size bounds')
    before=sha(cache)
    if args.expected_source_sha256 and before!=args.expected_source_sha256.lower():
        parser.error('selected cache does not match the validated source digest')
    # Bind every definition and the FourCC header, used by the tag reader.
    definition_paths=sorted(definitions.glob('*.json'))
    header=definitions.parent.parent.parent.parent/'include/invader/hek/fourcc.hpp'
    if not definition_paths or not header.is_file():parser.error('incomplete Invader definitions/header')
    definition_inventory=[(p.name,sha(p)) for p in definition_paths]+[('fourcc.hpp',sha(header))]
    env=dict(os.environ,HALO_NES_SOURCE_MAPS=str(maps),INVADER_DEFINITIONS=str(definitions))
    def run(script,options):
        code='import sys;sys.dont_write_bytecode=True;import runpy,site;sys.path.append(site.getusersitepackages());sys.argv='+repr([script,*options])+';runpy.run_path('+repr(script)+',run_name="__main__")'
        subprocess.run([sys.executable,'-I','-c',code],cwd=ROOT,env=env,check=True)
    # Never reuse cached native source data or landmarks in this recipe.
    run('tools/assets/build_terrain_walk.py',['--map',args.map,'--native-inputs-only'])
    inputs=ROOT/('build/terrain-walk'+('-'+args.map if args.map!='bloodgulch' else ''))
    receipt=json.loads((inputs/'build.json').read_text())
    if receipt['source_sha256']!=before or sha(cache)!=before:
        raise RuntimeError('selected source changed during native preparation')
    native=ROOT/('build/terrain-game'+('-'+args.map if args.map!='bloodgulch' else ''))
    native.mkdir(parents=True,exist_ok=True)
    if args.map=='bloodgulch':run('tools/assets/bake_terrain_structures.py',['--output',str(native/'structures')])
    files={str((inputs/name).relative_to(ROOT)).replace('\\','/'):digest for name,digest in receipt['files'].items()}
    files[str((inputs/'source/terrain-manifest.json').relative_to(ROOT)).replace('\\','/')]=sha(inputs/'source/terrain-manifest.json')
    if args.map=='bloodgulch':
        for name in ('structures.json',*[f'{team}-{suffix}.bin' for team in ('red','blue') for suffix in ('span-rows','spans-rle')]):
            p=native/'structures'/name
            files[str(p.relative_to(ROOT)).replace('\\','/')]=sha(p)
    report=dict(schema='halo-nes-native-preparation/1',map=args.map,source_sha256=before,
                definitions_sha256=hashlib.sha256(json.dumps(definition_inventory).encode()).hexdigest(),
                native_inputs_regenerated=True,shared_game_assets_regenerated_by_this_step=False,
                native_maps_supported=list(SUPPORTED),lobby_map_count=19,
                lobby_maps=[dict(id=m['id'],cache=m['cache'],
                                renderer='native-terrain' if m['cache']==args.map else 'classic') for m in MAPS],
                other_lobby_maps_use_classic_renderer=True,files=files,rom_built=False)
    if args.build:
        run('tools/build.py',['--terrain-game','--terrain-map',args.map]+(['--source-menu-audio'] if args.source_menu_audio else []))
        if args.source_menu_audio:
            product=native.with_name(native.name+'-source-menu')
            if args.map=='bloodgulch':shutil.copytree(native/'structures',product/'structures')
            native=product
        rom=native/('haloce_terrain'+('_'+args.map if args.map!='bloodgulch' else '')+'.nes')
        report.update(rom_built=True,source_menu_audio=args.source_menu_audio,rom=rom.name,rom_sha256=sha(rom),
                      build_manifest=rom.with_suffix('.build.json').name)
    if sorted(definitions.glob('*.json'))!=definition_paths or sha(cache)!=before or any(sha(p)!=h for p,h in zip(definition_paths+[header],[h for _,h in definition_inventory])):
        raise RuntimeError('source cache or definitions changed during native build')
    if any(sha(ROOT/name)!=digest for name,digest in files.items()):
        raise RuntimeError('generated native inputs changed during native build')
    (native/'native-preparation.json').write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps(report,indent=2))

if __name__=='__main__':main()
