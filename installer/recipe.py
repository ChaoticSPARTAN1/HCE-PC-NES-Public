"""Offline source-bound generation in fresh, isolated code workspaces.

Only reviewed source/tool directories are executable inputs. Game media is data.
No generated asset from a developer checkout is copied into a clean workspace.
"""
import hashlib
from concurrent.futures import ThreadPoolExecutor,as_completed
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time
from . import media

ROOT=Path(__file__).resolve().parents[1]
SOURCE_DIRS=('src','tools','cfg','installer','config')
SOURCE_EXT={'.s','.inc','.py','.lua','.cfg','.json','.txt','.cmd','.sh'}
EXCLUDED={'audio_music.py','analyze_music.py','inputs.local.json','data06.s','data07.s'}
GENERATED_SOURCE={'src/audio/ids.inc','src/ui/hud_tiles.inc'}
MAIN_FLAGS=['--base-lod','--fit-base-lod','--base-art-style','architectural','--source-menu-audio']
MAIN_ROM='build/base-lod-architectural-v2-fit-game-source-menu/haloce_base_lod_architectural_v2_fit.nes'


def digest(path):
    with path.open('rb') as stream:return hashlib.file_digest(stream,'sha256').hexdigest()


def snapshot(source,destination):
    media.require_no_links(source)
    source=Path(source).resolve(strict=True)
    if destination.exists():raise media.InstallError('A fresh source workspace is required')
    inventory=[];total=0
    for folder in SOURCE_DIRS:
        base=source/folder
        if not base.is_dir():continue
        for parent,dirs,files in os.walk(base,followlinks=False):
            for name in dirs[:]:
                path=Path(parent)/name
                if name.lower() in ('gen','__pycache__','private','build','tools-local','references','worker-results') or name.startswith(('.claude','.codex','.git')):
                    dirs.remove(name);continue
                media.require_no_links(path)
            for name in sorted(files):
                path=Path(parent)/name
                if path.relative_to(source).as_posix() in GENERATED_SOURCE or name in EXCLUDED or '.local.' in name.lower() or path.suffix.lower() not in SOURCE_EXT or name.startswith('.'):
                    continue
                media.require_no_links(path)
                if not path.is_file() or path.stat().st_size>8<<20:raise media.InstallError('Unsupported source file')
                total+=path.stat().st_size
                if total>64<<20 or len(inventory)>=2048:raise media.InstallError('Source workspace exceeds bounds')
                relative=path.relative_to(source);target=destination/relative
                target.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(path,target)
                expected=digest(path)
                if digest(target)!=expected:raise media.InstallError('Source changed during snapshot')
                inventory.append(dict(path=relative.as_posix(),sha256=expected))
    if not (destination/'tools/build.py').is_file():raise media.InstallError('Incomplete source project')
    (destination/'docs').mkdir(exist_ok=True)
    for name in ('README.md','NOTICES.md'):
        path=source/name
        if path.is_file():media.require_no_links(path);shutil.copyfile(path,destination/name)
    inventory.sort(key=lambda row:row['path'])
    return dict(files=inventory,sha256=hashlib.sha256(json.dumps(inventory,sort_keys=True).encode()).hexdigest())


def dependencies(definitions,destination,lock):
    """Copy only pinned layout data and the P8 palette into this owned workspace."""
    definitions=Path(definitions).resolve(strict=True)
    tree=destination/'tag-layouts'
    target=tree/'src/tag/hek/definition';target.mkdir(parents=True)
    for name,expected in lock['definitions'].items():
        source=definitions/name;media.require_no_links(source)
        if Path(name).name!=name or digest(source)!=expected:raise media.InstallError('Layout pin mismatch')
        shutil.copyfile(source,target/name)
    header=definitions.parents[3]/'include/invader/hek/fourcc.hpp'
    if digest(header)!=lock['fourcc_sha256']:raise media.InstallError('Tag-class pin mismatch')
    (tree/'include/invader/hek').mkdir(parents=True)
    shutil.copyfile(header,tree/'include/invader/hek/fourcc.hpp')
    palette=definitions.parents[2]/'bitmap/p8/p8_palette'
    if palette.is_file():media.require_no_links(palette);data=palette.read_bytes()
    else:
        media.require_no_links(palette.with_suffix('.hex'))
        data=bytes.fromhex(palette.with_suffix('.hex').read_text(encoding='ascii').strip())
    if len(data)!=1024:raise media.InstallError('Incomplete bitmap palette dependency')
    expected=json.loads((ROOT/'config/asset-tools.lock.json').read_text())['p8_palette_sha256']
    if hashlib.sha256(data).hexdigest()!=expected:raise media.InstallError('Bitmap palette pin mismatch')
    (tree/'src/bitmap/p8').mkdir(parents=True)
    (tree/'src/bitmap/p8/p8_palette').write_bytes(data)
    return target


def compiler(source,workspace):
    folder=Path(source);media.require_no_links(folder)
    lock=json.loads((ROOT/'config/asset-tools.lock.json').read_text())
    for name in lock['cc65']:
        media.require_no_links(folder/name)
        if not (folder/name).is_file():
            raise media.InstallError('Missing reviewed compiler tool: ' + name)
    pins = {name: digest(folder/name) for name in lock['cc65']}
    if pins not in (lock['cc65'], lock.get('reproducible_cc65')):
        raise media.InstallError('Assembler/linker differs from the reviewed toolchains')
    target=workspace/'tools-local/cc65-src/bin';target.mkdir(parents=True)
    for name,expected in pins.items():
        path=folder/name;media.require_no_links(path)
        if digest(path)!=expected:raise media.InstallError('Assembler/linker differs from the reviewed toolchain: '+name)
        shutil.copyfile(path,target/name)
    includes=target.parent/'asminc';includes.mkdir()
    for name,expected in lock['cc65_includes'].items():
        path=folder.parent/'asminc'/name;media.require_no_links(path)
        if Path(name).name!=name or digest(path)!=expected:
            raise media.InstallError('Assembler macro differs from the reviewed toolchain: '+name)
        shutil.copyfile(path,includes/name)


def clean_environment(values):
    """Offline asset tools do not need provider credentials or agent sessions."""
    import re
    prefixes=('OPENAI_','ANTHROPIC_','CLAUDE_','CODEX_','AWS_','AZURE_',
              'GOOGLE_','GCP_','GITHUB_','GH_','HF_','HUGGINGFACE_','HUGGING_FACE_',
              'HALO_NES_','INVADER_','HFX_','PYTHON')
    excluded={'SSH_AUTH_SOCK','SSH_ASKPASS','GIT_ASKPASS','HTTP_PROXY','HTTPS_PROXY','ALL_PROXY'}
    return {key:value for key,value in values.items()
            if not key.upper().startswith(prefixes) and key.upper() not in excluded
            and not re.search(r'(?:^|_)(?:TOKEN|SECRET|PASSWORD|CREDENTIALS?|API_KEY)(?:_|$)',key.upper())}


def run(workspace,script,args,env,ctx,logs,timeout=3600):
    ctx.check();ctx.emit('status',message='Generating: '+Path(script).name)
    logs.mkdir(parents=True,exist_ok=True)
    log=logs/(str(len(list(logs.glob('*.log')))+1).zfill(3)+'-'+Path(script).stem+'.log')
    bootstrap=('import sys,site,runpy;from pathlib import Path;sys.dont_write_bytecode=True;'
               'sys.path.append(site.getusersitepackages());sys.path.insert(0,str(Path(sys.argv[1]).parent));'
               'sys.argv=sys.argv[1:];runpy.run_path(sys.argv[0],run_name="__main__")')
    command=[sys.executable,'-I','-c',bootstrap,str(workspace/script),*map(str,args)]
    child_env={key:value for key,value in clean_environment(env).items() if key not in
               ('CA65_INC','CC65_INC','CC65_LIB','LD65_LIB','CC65_HOME')}
    for key in ('HALO_NES_SOURCE_MAPS','HALO_NES_XBOX_MAPS','HALO_NES_PC_MAPS',
                'INVADER_DEFINITIONS','HALO_NES_PC_UI_BITMAP','HALO_NES_SOURCE_AUDIO_RECEIPT'):
        if key in env:child_env[key]=env[key]
    child_env['CA65_INC']=str(workspace/'tools-local/cc65-src/asminc')
    options=dict(cwd=workspace,env=child_env,stdin=subprocess.DEVNULL)
    if os.name=='nt':options['creationflags']=subprocess.CREATE_NO_WINDOW|subprocess.BELOW_NORMAL_PRIORITY_CLASS
    else:options['start_new_session']=True
    with log.open('wb') as writer:
        process=subprocess.Popen(command,stdout=writer,stderr=subprocess.STDOUT,**options)
        start=time.monotonic()
        try:
            while process.poll() is None:
                ctx.check()
                if time.monotonic()-start>timeout or log.stat().st_size>64<<20:
                    raise media.InstallError('Generation exceeded its time/log bounds: '+Path(script).name)
                time.sleep(.1)
            if process.returncode:
                raise media.InstallError('Generation failed: '+Path(script).name+'\n'+
                    media.redact(log.read_text(encoding='utf-8',errors='replace')[-1800:]))
        except BaseException:
            if process.poll() is None:
                if os.name=='nt':
                    subprocess.run(['taskkill','/PID',str(process.pid),'/T','/F'],capture_output=True,
                        creationflags=subprocess.CREATE_NO_WINDOW,timeout=15)
                else:
                    import signal
                    os.killpg(process.pid,signal.SIGTERM)
                process.wait(timeout=15)
            raise


def environment(maps,pc,definitions,ui_bitmap,source_audio_receipt):
    env=clean_environment(os.environ)
    env.update(HALO_NES_SOURCE_MAPS=str(maps),HALO_NES_XBOX_MAPS=str(maps),HALO_NES_PC_MAPS=str(pc),
        INVADER_DEFINITIONS=str(definitions),HALO_NES_PC_UI_BITMAP=str(ui_bitmap),
        HALO_NES_SOURCE_AUDIO_RECEIPT=str(source_audio_receipt))
    return env


def generate(workspace,env,ctx,logs):
    steps=[('extract_ui.py',[]),('build_ui.py',[]),('extract_sounds.py',[]),
        ('build_audio.py',['--no-rom']),('extract_weapon_stats.py',[]),('build_maps.py',[])]
    for script,args in steps:run(workspace,'tools/assets/'+script,args,env,ctx,logs)
    workers=max(1,min(19,(os.cpu_count() or 1)-4))
    heavy=[('build_nav.py',['--jobs',str(workers),'--no-previews']),('build_sprites.py',['--no-cache'])]
    with ThreadPoolExecutor(max_workers=2) as pool:
        futures=[pool.submit(run,workspace,'tools/assets/'+script,args,env,ctx,logs,14400)
                 for script,args in heavy]
        try:
            for future in as_completed(futures):future.result()
        except BaseException:
            ctx.cancel();raise
    return finish_generation(workspace,env,ctx,logs)


def finish_generation(workspace,env,ctx,logs):
    """Validate this job's fresh assets and cook the complete MAIN game."""
    for script,args in [('check_maps.py',[]),('check_nav.py',['--pairs','200','--scope','data','--report',workspace/'build/navigation-validation.json']),('check_sprites.py',[]),
                         ('bake_base_lod.py',['--fit-projection','--style','architectural'])]:
        run(workspace,'tools/assets/'+script,args,env,ctx,logs)
    # A clean build must contain every map; partial previews cannot pass this check.
    import re
    ids=sorted(int(x) for x in re.findall(r'^map_hdr_(\d+):',(workspace/'src/gen/maps.s').read_text(),re.M))
    if ids!=list(range(19)):raise media.InstallError('Generated map set is incomplete')
    nav=json.loads((workspace/'build/navigation-validation.json').read_text())
    if not nav['data_valid'] or not nav['assembly_checked'] or sorted(r['map_id'] for r in nav['maps'])!=list(range(19)):
        raise media.InstallError('Complete valid navigation data is required')
    run(workspace,'tools/build.py',MAIN_FLAGS,env,ctx,logs)
    return workspace/MAIN_ROM


def verify_rom(path):
    if not path.is_file() or path.stat().st_size!=786448:
        raise media.InstallError('Generated ROM has the wrong size')
    data=path.read_bytes();head=data[:16]
    mapper=(head[6]>>4)|(head[7]&0xF0)
    if head[:4]!=b'NES\x1a' or mapper!=4 or len(data)!=16+head[4]*16384+head[5]*8192 or len(data)!=786448:
        raise media.InstallError('Generated ROM failed its mapper/size checks')
    report=json.loads(path.with_suffix('.build.json').read_text())
    if report.get('quick') or report['rom_sha256']!=digest(path) or report['debug_sha256']!=digest(path.parent/'haloce.dbg'):
        raise media.InstallError('Generated ROM does not match its build receipt')
    if not report.get('source_menu_audio') or report.get('reference_menu_audio'):
        raise media.InstallError('Clean installer products require the original-source menu backend')
    packed=json.loads((path.parent/'source-menu.private.json').read_text())
    if (not packed.get('source_effects_qualified') or packed['rom_sha256']!=digest(path)
            or packed['debug_sha256']!=report['debug_sha256']
            or not packed['selected'].get('source_graph_qualified')):
        raise media.InstallError('Fresh source-effects and menu packing receipt required')
    effects=path.parent.parent/'audio_layout.json'
    if digest(effects)!=packed['source_effects_receipt_sha256']:
        raise media.InstallError('Source effects receipt changed after ROM packing')
    return dict(sha256=digest(path),bytes=len(data),mapper=mapper,full_menu=True,
        source_effects_qualified=True,source_effects_receipt_sha256=digest(effects),
        menu_payload_sha256=packed['selected']['payload_sha256'])


def shared_assets(main,terrain,ctx):
    """Share only the assets freshly generated in this job, checking every copy."""
    inventory=[]
    for folder in ('src/gen','assets/gen','private/ui-src'):
        source=main/folder;target=terrain/folder
        if not source.is_dir() or target.exists():raise media.InstallError('Fresh shared assets required')
        shutil.copytree(source,target)
        for path in source.rglob('*'):
            ctx.check()
            if path.is_file():
                relative=path.relative_to(main);expected=digest(path)
                if digest(terrain/relative)!=expected:raise media.InstallError('Shared asset copy mismatch')
                inventory.append(dict(path=relative.as_posix(),sha256=expected))
    for name in ('src/ui/data06.s','src/ui/data07.s','src/ui/hud_tiles.inc','src/audio/ids.inc'):
        source=main/name;target=terrain/name
        shutil.copyfile(source,target)
        expected=digest(source)
        if digest(target)!=expected:raise media.InstallError('Shared interface mismatch')
        inventory.append(dict(path=name,sha256=expected))
    inventory.extend(share_fact_reports(main,terrain))
    return inventory


def share_fact_reports(main,terrain):
    """Keep native source/ammo validation independent of old developer caches."""
    inventory=[]
    for relative in ('build/audio_layout.json','build/work/weapon_stats.json'):
        source=main/relative;target=terrain/relative
        if not source.is_file():raise media.InstallError('Fresh source-facts report required: '+relative)
        target.parent.mkdir(parents=True,exist_ok=True)
        shutil.copyfile(source,target)
        expected=digest(source)
        if digest(target)!=expected:raise media.InstallError('Shared source-facts receipt mismatch')
        inventory.append(dict(path=relative,sha256=expected))
    return inventory


def native_product(main,terrain_source,work,merged,pc_maps,deps,ui_bitmap,cc65,terrain_map,ctx,logs):
    """Derive and verify a native product from this job's checked common assets."""
    terrain=work/'terrain';source=snapshot(terrain_source,terrain)
    if not (terrain/'tools/prepare_terrain_game.py').is_file():raise media.InstallError('Terrain source lacks native preparation support')
    compiler(cc65,terrain);shared=shared_assets(main,terrain,ctx)
    terrain_env=environment(merged,pc_maps,deps,ui_bitmap,terrain/'private/audio-src/source-audio-receipt.json')
    run(terrain,'tools/prepare_terrain_game.py',[
        '--source-maps',merged,'--definitions',deps,'--map',terrain_map,
        '--expected-source-sha256',digest(merged/(terrain_map+'.map')),'--build','--source-menu-audio'],terrain_env,ctx,logs)
    folder=terrain/('build/terrain-game'+('-'+terrain_map if terrain_map!='bloodgulch' else '')+'-source-menu')
    native=json.loads((folder/'native-preparation.json').read_text())
    if (native.get('schema')!='halo-nes-native-preparation/1' or not native['rom_built']
        or not native['native_inputs_regenerated'] or native['lobby_map_count']!=19):
        raise media.InstallError('Native preparation did not satisfy the complete build contract')
    terrain_rom=folder/native['rom']
    if terrain_rom.name!=native['rom'] or digest(terrain_rom)!=native['rom_sha256']:
        raise media.InstallError('Native ROM receipt mismatch')
    product=dict(path=terrain_rom,validation=verify_rom(terrain_rom),
        selectable_map_ids=list(range(19)),native_terrain_maps=[terrain_map],
        other_maps_use_classic_renderer=True,detailed_source_bases=['bloodgulch'] if terrain_map=='bloodgulch' else [])
    return product,source,shared


def build_pair(staged,out,tools,definitions,cc65,terrain_source,variant,terrain_map,ctx):
    """Run the complete recipe after core.stage has validated/copied source media."""
    # Import the code adapter, never anything from the supplied game folders.
    sys.path.insert(0,str(ROOT/'tools/assets'))
    import pc_normalize
    out=Path(out);staged=Path(staged)
    report=json.loads((staged/'source-receipt.json').read_text())
    for platform,records in report['sources'].items():
        for name,record in records.items():
            ctx.check();path=staged/'sources'/platform/'maps'/(name+'.map')
            media.require_no_links(path)
            if digest(path)!=record['sha256']:raise media.InstallError('Staged source digest changed')
    work=out/'work';main=work/'main'
    main_source=snapshot(ROOT,main)
    lock=pc_normalize.read_tool_lock(ROOT/'config/pc-normalizer.lock.json')
    deps=dependencies(definitions,work/'dependencies',lock)
    compiler(cc65,main)
    env=environment(work/'compatible-maps',staged/'sources/pc/maps',deps,
        work/'pending-ui.bitmap',main/'private/audio-src/source-audio-receipt.json')
    run(main,'tools/assets/pc_normalize.py',[
        staged/'sources/pc/maps','--work',work/'normalization','--tools',tools,
        '--definitions',deps,'--lock',ROOT/'config/pc-normalizer.lock.json'],env,ctx,out/'logs/main')
    converted=json.loads((work/'normalization/result.json').read_text())
    normalized=Path(converted['maps']);ui_bitmap=Path(converted['ui_bitmap'])
    if not normalized.is_relative_to(work.resolve()) or not ui_bitmap.is_relative_to(work.resolve()):
        raise media.InstallError('Converter result escaped the isolated workspace')
    merged=work/'compatible-maps';merged.mkdir()
    for name in (*media.XBOX_MAPS,'ui',*media.PC_ONLY_MAPS):
        source=(normalized if name in media.PC_ONLY_MAPS else staged/'sources/xbox/maps')/(name+'.map')
        media.require_no_links(source);target=merged/source.name
        shutil.copyfile(source,target)
        if digest(source)!=digest(target):raise media.InstallError('Compatible cache copy mismatch')
    env=environment(merged,staged/'sources/pc/maps',deps,ui_bitmap,main/'private/audio-src/source-audio-receipt.json')
    main_rom=generate(main,env,ctx,out/'logs/main')
    products={};sources={'main':main_source};shared=[]
    if variant in ('main','both'):
        products['main']=dict(path=main_rom,validation=verify_rom(main_rom),selectable_map_ids=list(range(19)),
            native_terrain_maps=[],detailed_source_bases=['bloodgulch'])
    if variant in ('terrain','both'):
        products['terrain'],sources['terrain'],shared=native_product(main,terrain_source,work,merged,
            staged/'sources/pc/maps',deps,ui_bitmap,cc65,terrain_map,ctx,out/'logs/terrain')
    return finish_products(staged,out,report,main,products,sources,shared,terrain_map,ctx)


def finish_products(staged,out,report,main,products,sources,shared,terrain_map,ctx):
    """Verify original inputs and publish only hash-checked local test products."""
    # Recheck all staged input bytes before publishing any finished product.
    for platform,records in report['sources'].items():
        for name,record in records.items():
            ctx.check()
            if digest(staged/'sources'/platform/'maps'/(name+'.map'))!=record['sha256']:
                raise media.InstallError('Staged media changed during generation')
    target=out/'roms';target.mkdir()
    for kind,product in products.items():
        name='HaloCE-NES-Main.nes' if kind=='main' else 'HaloCE-NES-Terrain-'+terrain_map+'.nes'
        destination=target/name
        with product.pop('path').open('rb') as reader,destination.open('xb') as writer:shutil.copyfileobj(reader,writer)
        if digest(destination)!=product['validation']['sha256']:raise media.InstallError('Product readback mismatch')
        product['file']='roms/'+name
    generated={}
    for folder in ('src/gen','assets/gen'):
        for path in (main/folder).rglob('*'):
            if path.is_file():generated[path.relative_to(main).as_posix()]=digest(path)
    return dict(schema='halo-nes-build/1',state='built',rom_built=True,ownership_attested=True,
        ownership_verified=False,sources=report['sources'],code_sources=sources,products=products,
        generated_assets=generated,terrain_shared_assets=shared,clean_generation=True,
        release_level='test',navigation=json.loads((main/'build/navigation-validation.json').read_text()),
        physical_hardware_accepted=False)
