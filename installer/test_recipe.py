"""Source isolation, bounded conversion and fail-closed generation gates."""
import hashlib
import json
import os
from pathlib import Path
import struct
import sys
import tempfile
import threading
import time
import runpy
import unittest
from unittest import mock
import zlib
from . import core,media,recipe,package_source

sys.dont_write_bytecode=True
sys.path.insert(0,str(core.ROOT/'tools/assets'))
import pc_normalize


class RecipeTests(unittest.TestCase):
    def test_build_requires_attestation_before_source_or_tool_reads(self):
        with mock.patch.object(recipe,'build_pair') as build,mock.patch.object(pc_normalize,'verify_toolchain') as tools:
            with self.assertRaises(media.InstallError):core.build('missing','missing','missing')
            build.assert_not_called();tools.assert_not_called()

    def test_snapshot_excludes_generated_assets_and_local_settings(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)/'source';out=Path(folder)/'workspace'
            for name in ('tools/build.py','tools/probe.lua','src/game/main.s','src/gen/poison.s','tools/assets/audio_music.py',
                         'src/audio/ids.inc','src/ui/hud_tiles.inc','tools/CACHE.LOCAL.json','tools/worker-results/result.py','tools/assets/inputs.local.json','tools/deploy.local.json','private/game.map','src/.codex/memory.py'):
                path=root/name;path.parent.mkdir(parents=True,exist_ok=True);path.write_text('synthetic')
            result=recipe.snapshot(root,out)
            self.assertEqual({f['path'] for f in result['files']},{'tools/build.py','tools/probe.lua','src/game/main.s'})
            self.assertFalse((out/'src/gen').exists());self.assertTrue((out/'docs').is_dir())
            with self.assertRaises(media.InstallError):recipe.snapshot(root,out)

    def test_snapshot_rejects_oversized_source(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)/'source';(root/'tools').mkdir(parents=True)
            with (root/'tools/build.py').open('wb') as stream:stream.truncate((8<<20)+1)
            with self.assertRaises(media.InstallError):recipe.snapshot(root,Path(folder)/'out')

    def test_changed_staged_source_prevents_generation(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);path=root/'staged/sources/xbox/maps/bloodgulch.map';path.parent.mkdir(parents=True)
            path.write_bytes(b'changed')
            (root/'staged/source-receipt.json').write_text(json.dumps({'sources':{'xbox':{'bloodgulch':{'sha256':'0'*64}}}}))
            with mock.patch.object(recipe,'run') as run:
                with self.assertRaisesRegex(media.InstallError,'digest'):
                    recipe.build_pair(root/'staged',root/'out',None,None,None,None,'main','bloodgulch',media.Context())
                run.assert_not_called()

    def test_failed_build_keeps_incomplete_marker_and_inputs(self):
        with tempfile.TemporaryDirectory() as folder:
            out=Path(folder)/'output'
            with mock.patch.object(core,'build_status',return_value=dict(ready=True,source_audio_ready=True)),\
                 mock.patch.object(pc_normalize,'verify_toolchain'),mock.patch.object(core,'stage'),\
                 mock.patch.object(recipe,'build_pair',side_effect=media.InstallError('synthetic failure')):
                with self.assertRaisesRegex(media.InstallError,'synthetic'):
                    core.build('xbox','pc',out,True,tools='tools',definitions='definitions',variant='main')
            self.assertTrue((out/'INCOMPLETE').exists())
            self.assertFalse((out/'build-receipt.json').exists())
            self.assertFalse((out/'roms').exists())

    def test_incorrect_compiler_is_never_copied(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);tools=root/'tools';tools.mkdir();(tools/'ca65.exe').write_bytes(b'wrong executable')
            with self.assertRaises(media.InstallError):recipe.compiler(tools,root/'workspace')
            self.assertFalse((root/'workspace/tools-local/cc65-src/bin/ca65.exe').exists())

    def test_compiler_requires_pinned_macro_and_ignores_extra_tool_files(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);tools=root/'toolchain/bin';tools.mkdir(parents=True)
            includes=tools.parent/'asminc';includes.mkdir()
            (tools/'ca65.exe').write_bytes(b'synthetic assembler')
            (tools/'ld65.exe').write_bytes(b'synthetic linker')
            macro=includes/'longbranch.mac';macro.write_bytes(b'synthetic macro')
            (includes/'unreviewed.mac').write_bytes(b'not copied')
            lock=dict(cc65={name:recipe.digest(tools/name) for name in ('ca65.exe','ld65.exe')},
                      cc65_includes={'longbranch.mac':recipe.digest(macro)})
            with mock.patch.object(recipe.json,'loads',return_value=lock):
                recipe.compiler(tools,root/'pass')
                self.assertEqual((root/'pass/tools-local/cc65-src/asminc/longbranch.mac').read_bytes(),b'synthetic macro')
                self.assertFalse((root/'pass/tools-local/cc65-src/asminc/unreviewed.mac').exists())
                macro.write_bytes(b'changed macro')
                with self.assertRaisesRegex(media.InstallError,'macro'):
                    recipe.compiler(tools,root/'fail')

    def test_rom_check_binds_mapper_length_and_exact_build_hash(self):
        with tempfile.TemporaryDirectory() as folder:
            base=Path(folder);root=base/'build/test';root.mkdir(parents=True);rom=root/'synthetic.nes'
            rom.write_bytes(b'NES\x1a')
            with self.assertRaises(media.InstallError):recipe.verify_rom(rom)
            data=bytearray(786448);data[:4]=b'NES\x1a';data[4:7]=bytes([32,32,0x40])
            rom.write_bytes(data);(root/'haloce.dbg').write_bytes(b'synthetic debug')
            manifest=dict(quick=False,source_menu_audio=True,reference_menu_audio=False,rom_sha256=recipe.digest(rom),debug_sha256=recipe.digest(root/'haloce.dbg'))
            rom.with_suffix('.build.json').write_text(json.dumps(manifest))
            effects=root.parent/'audio_layout.json';effects.write_text('synthetic source effects receipt')
            packed=dict(source_effects_qualified=True,rom_sha256=recipe.digest(rom),
                debug_sha256=recipe.digest(root/'haloce.dbg'),source_effects_receipt_sha256=recipe.digest(effects),
                selected=dict(source_graph_qualified=True,payload_sha256='0'*64))
            (root/'source-menu.private.json').write_text(json.dumps(packed))
            self.assertEqual(recipe.verify_rom(rom)['mapper'],4)
            data[-1]=1;rom.write_bytes(data)
            with self.assertRaisesRegex(media.InstallError,'receipt'):recipe.verify_rom(rom)

    def test_cancellation_stops_only_the_owned_generation_process(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);(root/'wait.py').write_text('import time\ntime.sleep(30)\n')
            context=media.Context();timer=threading.Timer(.3,context.cancel);timer.start()
            start=time.monotonic()
            try:
                with self.assertRaises(media.Cancelled):
                    recipe.run(root,'wait.py',[],dict(__import__('os').environ),context,root/'logs',timeout=5)
            finally:timer.cancel()
            self.assertLess(time.monotonic()-start,6)


    def test_both_local_products_have_readback_verified_names(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);main=root/'work/main';(main/'build').mkdir(parents=True)
            (main/'build/navigation-validation.json').write_text(json.dumps(dict(data_valid=True,route_quality_pass=False)))
            a=root/'main-fixture.nes';a.write_bytes(b'synthetic main test product')
            b=root/'terrain-fixture.nes';b.write_bytes(b'synthetic native test product')
            products={name:dict(path=path,validation=dict(sha256=recipe.digest(path))) for name,path in [('main',a),('terrain',b)]}
            result=recipe.finish_products(root/'inputs',root,dict(sources={}),main,products,{},[], 'bloodgulch',media.Context())
            self.assertEqual(result['products']['main']['file'],'roms/HaloCE-NES-Main.nes')
            self.assertEqual(result['products']['terrain']['file'],'roms/HaloCE-NES-Terrain-bloodgulch.nes')
            for name,source in [('main',a),('terrain',b)]:
                self.assertEqual(recipe.digest(root/result['products'][name]['file']),recipe.digest(source))
            self.assertFalse(result['navigation']['route_quality_pass'])
            self.assertEqual(result['release_level'],'test')


    def test_native_receives_fresh_audio_and_weapon_source_facts(self):
        with tempfile.TemporaryDirectory() as folder:
            main=Path(folder)/'main';terrain=Path(folder)/'terrain'
            reports={'build/audio_layout.json':b'synthetic effect provenance','build/work/weapon_stats.json':b'synthetic weapon provenance'}
            for name,data in reports.items():
                source=main/name;source.parent.mkdir(parents=True,exist_ok=True);source.write_bytes(data)
            result=recipe.share_fact_reports(main,terrain)
            self.assertEqual({row['path'] for row in result},set(reports))
            for name,data in reports.items():self.assertEqual((terrain/name).read_bytes(),data)


class PackageTests(unittest.TestCase):
    def test_included_variant_is_replaced_by_one_pinned_source_inventory(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder).resolve();main=root/'main';terrain=root/'terrain';out=root/'output'
            inputs={main:{'tools/build.py':'pass\n','.gitattributes':'variants/terrain/** -text\n',
                          'setup-sources.json':'stale manifest',
                          'variants/terrain/stale.py':'stale included code'},
                    terrain:{'tools/prepare_terrain_game.py':'pass\n','README.md':'original source\n'}}
            for source,files in inputs.items():
                for name,text in files.items():
                    path=source/name;path.parent.mkdir(parents=True,exist_ok=True);path.write_text(text)
            def git(source,*args):
                if args[0]=='ls-files':return '\0'.join(inputs[source])+'\0'
                if args[0]=='status':return ''
                return 'terrain-pin' if source==terrain else 'main-pin'
            with mock.patch.object(package_source,'_git',side_effect=git):
                receipt=package_source.package(main,terrain,'terrain-pin',out)
            manifest=json.loads((out/'H-CE-NES-Setup/setup-sources.json').read_text())
            names={row['path'] for row in manifest['files']}
            self.assertEqual(names,{'tools/build.py','.gitattributes',
                'variants/terrain/tools/prepare_terrain_game.py','variants/terrain/README.md'})
            self.assertEqual(receipt['source_files'],4)
            self.assertEqual(manifest['terrain']['commit'],'terrain-pin')
            self.assertFalse((out/'H-CE-NES-Setup/variants/terrain/stale.py').exists())


class ConverterTests(unittest.TestCase):
    def test_custom_note_song_recipes_are_rejected_without_changes(self):
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/'songs.json'
            data=dict(schema='halo-nes-derived-songs/1',songs=[
                dict(id=i,loop=0,notes=[[60,12],[None,12]]) for i in range(3)])
            path.write_text(json.dumps(data));before=path.read_bytes()
            with mock.patch.dict(os.environ,HALO_NES_AUDIO_SONGS=str(path)):
                with self.assertRaisesRegex(ValueError,'missing-source-capability'):
                    runpy.run_path(str(core.ROOT/'tools/assets/audio_recipe.py'))['load_songs'](path)
                with self.assertRaisesRegex(SystemExit,'missing-source-capability'):
                    runpy.run_path(str(core.ROOT/'tools/assets/derive_audio.py'),run_name='__main__')
            self.assertEqual(path.read_bytes(),before)

    def test_clean_generation_does_not_call_the_retired_note_recipe(self):
        import ast
        source=(core.ROOT/'installer/recipe.py').read_text()
        self.assertNotIn("'derive_audio.py'",source)
        self.assertNotIn('songs.json',source)
        self.assertNotIn('audio_music.py',recipe.MAIN_FLAGS)

    def test_audio_builder_has_no_legacy_recipe_import(self):
        import ast
        path=core.ROOT/'tools/assets/build_audio.py'
        tree=ast.parse(path.read_text())
        names={alias.name for node in ast.walk(tree) if isinstance(node,ast.Import) for alias in node.names}
        modules={node.module for node in ast.walk(tree) if isinstance(node,ast.ImportFrom)}
        self.assertNotIn('audio_music',names | modules)
        self.assertIn('audio_recipe',names)

    def test_installer_does_not_select_cached_custom_songs(self):
        with mock.patch.dict(os.environ,HALO_NES_AUDIO_SONGS='stale-custom.json'):
            env=recipe.environment(Path('maps'),Path('pc'),Path('definitions'),
                Path('ui.bitmap'),Path('source-audio-receipt.json'))
        self.assertNotIn('HALO_NES_AUDIO_SONGS',env)
        self.assertEqual(env['HALO_NES_SOURCE_AUDIO_RECEIPT'],'source-audio-receipt.json')

    def cache(self,root,padding=b''):
        tags=bytearray(68);struct.pack_into('<4I',tags,0,0x803A6000+36,0,0,1);tags[32:36]=b'sgat'
        head=bytearray(2048);head[:4]=b'daeh';head[-4:]=b'toof'
        struct.pack_into('<5I',head,4,5,2048+len(tags),len(padding),2048,len(tags));head[32:40]=b'infinity'
        path=root/'infinity.map';path.write_bytes(head+zlib.compress(tags)+padding);return path

    def test_compressed_intermediate_rejects_truncation_wrong_identity_and_padding(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);path=self.cache(root)
            pc_normalize.validate_xbox_map(path,'infinity')
            with self.assertRaises(ValueError):pc_normalize.validate_xbox_map(path,'timberland')
            path=self.cache(root,b'X')
            with self.assertRaisesRegex(ValueError,'padding'):pc_normalize.validate_xbox_map(path,'infinity')
            path=self.cache(root);path.write_bytes(path.read_bytes()[:-1])
            with self.assertRaises(ValueError):pc_normalize.validate_xbox_map(path,'infinity')

    def test_extracted_audio_names_and_truncated_ogg_cannot_escape(self):
        for value in ('../outside','C:\\outside','CON','a/b','x.','x\\y',''):
            with self.assertRaises(ValueError):pc_normalize._component(value)
        with self.assertRaises(ValueError):pc_normalize._ogg_streams(b'OggS'+bytes(3))


class CurrentInstallerTests(unittest.TestCase):
    def test_disabled_build_rejects_before_tool_media_or_output_work(self):
        with mock.patch.object(core,'build_status',return_value=dict(ready=False,source_audio_ready=False,blockers=['fixture'])), mock.patch.object(pc_normalize,'verify_toolchain') as tool, mock.patch.object(core,'stage') as stage, mock.patch.object(recipe,'build_pair') as build:
            with self.assertRaisesRegex(media.InstallError,'ROM generation is not qualified'):
                core.build('missing-xbox','missing-pc','unused-output',True,tools='missing',definitions='missing')
            tool.assert_not_called();stage.assert_not_called();build.assert_not_called()

    def test_installer_targets_current_architecture_and_original_menu(self):
        self.assertIn('--source-menu-audio',recipe.MAIN_FLAGS)
        self.assertIn('architectural',recipe.MAIN_FLAGS)
        self.assertNotIn('--reference-menu-audio',recipe.MAIN_FLAGS)
        self.assertIn('architectural-v2-fit-game-source-menu',recipe.MAIN_ROM)
        self.assertEqual(core.build_status()['source_revision'],'2026-11-feedback')
        status=core.build_status()
        self.assertTrue(status['source_audio_ready'])
        self.assertEqual(status['release_level'],'test')
        if (core.ROOT/'tools/prepare_terrain_game.py').is_file():
            self.assertFalse(status['ready']);self.assertIn('package-root',' '.join(status['blockers']))
        else:self.assertTrue(status['ready'])

    def test_asset_tools_do_not_inherit_provider_credentials(self):
        values={'OPENAI_API_KEY':'synthetic','ANTHROPIC_API_KEY':'synthetic',
                'CLAUDE_SESSION_TOKEN':'synthetic','CODEX_HOME':'synthetic',
                'GITHUB_TOKEN':'synthetic','OTHER_SECRET':'synthetic',
                'HTTPS_PROXY':'synthetic','PATH':'keep','SystemRoot':'keep'}
        self.assertEqual(recipe.clean_environment(values),{'PATH':'keep','SystemRoot':'keep'})
        with mock.patch.dict(os.environ,values,clear=True):
            env=recipe.environment(Path('maps'),Path('pc'),Path('definitions'),
                Path('ui.bitmap'),Path('receipt.json'))
        self.assertNotIn('OPENAI_API_KEY',env)
        self.assertEqual(env['HALO_NES_SOURCE_MAPS'],'maps')
