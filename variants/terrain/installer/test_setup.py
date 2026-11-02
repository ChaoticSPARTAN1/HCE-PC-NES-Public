"""Malformed-media rejection, source protection and fail-closed release checks."""
import json
import hashlib
from pathlib import Path
import struct
import tempfile
import unittest
from unittest import mock

from . import core, media
from .media_fixtures import cache, make_xiso, make_iso9660


class SetupTests(unittest.TestCase):
    def test_display_errors_remove_absolute_paths_but_keep_logical_labels(self):
        examples = ('Q:' + '\\Personal Files\\project\\game.map',
                    'Q:' + '/Users/' + 'sample/private/game.map',
                    '\\\\server\\private share\\game.map', '/home/' + 'sample/game.map',
                    '/Volumes/' + 'private/game.map', 'file:///' + 'Q:/personal/game.map',
                    '~' + '/private/game.map')
        for example in examples:
            with self.subTest(example=example):
                message = media.redact('Input invalid: "' + example + '"; use a compatible cache.')
                self.assertNotIn(example, message)
                self.assertIn('<local path>', message)
                self.assertIn('Input invalid:', message)
                self.assertIn('use a compatible cache.', message)
        self.assertEqual(media.redact('pc: bloodgulch.map invalid'), 'pc: bloodgulch.map invalid')
        self.assertEqual(media.redact('https://example.org/help'), 'https://example.org/help')

    def test_attestation_precedes_media_read_and_output_creation(self):
        with tempfile.TemporaryDirectory() as folder:
            out = Path(folder) / 'output'
            with mock.patch.object(media, 'collect_xbox') as collect:
                with self.assertRaises(media.InstallError):
                    core.stage('missing', 'missing', out)
                collect.assert_not_called()
                self.assertFalse(out.exists())

    def test_wrong_version_truncated_and_wrong_identity_rejected(self):
        head = bytearray(2048)
        head[:4], head[-4:] = b'daeh', b'toof'
        struct.pack_into('<5I', head, 4, 7, 4096, 0, 2048, 64)
        head[0x20:0x20+10] = b'bloodgulch'
        build = b'01.00.00.0564'
        head[0x40:0x40+len(build)] = build
        struct.pack_into('<I', head, 0x60, 1)
        media.parse_cache_header(head, 4096, 'pc', 'bloodgulch')
        for version, size, name in [(609, 4096, 'bloodgulch'), (7, 3000, 'bloodgulch'), (7, 4096, 'wizard')]:
            struct.pack_into('<I', head, 4, version)
            with self.assertRaises(media.InstallError):
                media.parse_cache_header(head, size, 'pc', name)

    def test_image_extents_and_output_overlap_refused(self):
        with tempfile.TemporaryDirectory() as folder:
            p = Path(folder)
            image = p / 'disc.iso'
            image.write_bytes(bytes(64))
            reader = media.DiscImage(image)
            with self.assertRaises(media.InstallError):
                reader._add('maps/test.map', 60, 20, False)
            source = p / 'source'
            source.mkdir()
            for out in [source / 'out', p]:
                with self.assertRaises(media.InstallError):
                    media.check_output(out, [source])

    def test_unknown_build_variant_does_not_read_media(self):
        with mock.patch.object(media,'collect_xbox') as collect:
            with self.assertRaises(media.InstallError):
                core.build('missing','missing','missing',True,variant='unknown')
            collect.assert_not_called()

    def test_complete_disc_images_stage_only_named_extents(self):
        with tempfile.TemporaryDirectory() as folder:
            p = Path(folder)
            xbox = {n + '.map': cache(n, 'xbox') for n in media.XBOX_MAPS}
            xbox['ui.map'] = cache('ui', 'xbox', 2)
            pc = {n + '.map': cache(n, 'pc') for n in media.ALL_MAPS}
            pc['ui.map'] = cache('ui', 'pc', 2)
            for name, kind in [('bitmaps', 1), ('sounds', 2)]:
                blob = bytearray(64)
                struct.pack_into('<4I', blob, 0, kind, 16, 32, 1)
                blob[16:18] = b't\0'
                struct.pack_into('<3I', blob, 32, 0, 4, 48)
                pc[name + '.map'] = bytes(blob)
            make_xiso(p / 'x.iso', xbox)
            make_iso9660(p / 'p.iso', {'maps/' + n: b for n, b in pc.items()})
            report = core.stage(p / 'x.iso', p / 'p.iso', p / 'out', True)
            self.assertEqual(len(report['sources']['xbox']), 14)
            self.assertEqual(len(report['sources']['pc']), 22)
            self.assertFalse(report['rom_built'])
            self.assertFalse(report['ownership_verified'])
            self.assertEqual((p / 'out/sources/xbox/maps/ui.map').read_bytes(), xbox['ui.map'])
            self.assertEqual((p / 'out/sources/pc/maps/bitmaps.map').read_bytes(), pc['bitmaps.map'])

    def test_malformed_cabinet_disc_does_not_execute_an_extractor(self):
        with tempfile.TemporaryDirectory() as folder:
            p = Path(folder)
            make_iso9660(p / 'pc.iso', {'data1.cab': b'MSCF' + bytes(100)})
            (p / 'xbox').mkdir()
            (p / 'xbox/ui.map').write_bytes(cache('ui', 'xbox', 2))
            with mock.patch.object(media.subprocess, 'run') as run:
                with self.assertRaisesRegex(media.InstallError, '[Cc]abinet'):
                    core.inspect(p / 'xbox', p / 'pc.iso', True)
                run.assert_not_called()

    def test_changed_source_is_not_published_as_complete(self):
        with tempfile.TemporaryDirectory() as folder:
            p = Path(folder)
            game = p / 'game.map'
            game.write_bytes(b'changed')
            src = media.MapSource('bloodgulch', 'file', path=game)
            report = {'sources': {'xbox': {'bloodgulch': {'sha256': '0' * 64}}, 'pc': {}}}
            with mock.patch.object(core, 'inspect', return_value=(report, {'bloodgulch': src}, {})):
                with self.assertRaisesRegex(media.InstallError, 'changed'):
                    core.stage(game, game, p / 'out', True)
            self.assertTrue((p / 'out/INCOMPLETE').exists())
            self.assertFalse((p / 'out/source-receipt.json').exists())

    def test_successful_stage_has_matching_hashes_and_no_source_paths(self):
        with tempfile.TemporaryDirectory() as folder:
            p = Path(folder)
            game = p / 'game.map'
            game.write_bytes(b'bounded source bytes')
            digest = hashlib.sha256(game.read_bytes()).hexdigest()
            src = media.MapSource('bloodgulch', 'file', path=game)
            report = {'sources': {'xbox': {'bloodgulch': {'sha256': digest}}, 'pc': {}}}
            with mock.patch.object(core, 'inspect', return_value=(report, {'bloodgulch': src}, {})):
                result = core.stage(game, game, p / 'out', True)
            self.assertEqual(result['state'], 'staged')
            self.assertEqual((p / 'out/sources/xbox/maps/bloodgulch.map').read_bytes(), game.read_bytes())
            self.assertFalse((p / 'out/INCOMPLETE').exists())
            self.assertNotIn(str(p), (p / 'out/source-receipt.json').read_text())


if __name__ == '__main__':
    unittest.main()
