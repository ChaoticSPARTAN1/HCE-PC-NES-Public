"""Real OS decoding, allowlisted outputs and malformed cabinet rejection."""
import hashlib
import os
from pathlib import Path
import struct
import tempfile
import unittest
from unittest import mock

from . import cabinets, core, media
from .media_fixtures import cabinet, cache, make_iso9660, make_xiso


@unittest.skipUnless(os.name == 'nt', 'Windows Cabinet API')
class CabinetTests(unittest.TestCase):
    def test_plain_and_mszip_caches_use_fixed_output_names_and_skip_executables(self):
        for compressed in (False, True):
            with self.subTest(compressed=compressed), tempfile.TemporaryDirectory() as folder:
                root = Path(folder)
                blob = cache('bloodgulch', 'pc')
                cab = cabinet({'Game\\Maps\\BloodGulch.map': blob, 'setup.exe': b'never executed'}, compressed)
                make_iso9660(root / 'pc.iso', {'FilesCab.cab': cab, 'autorun.exe': b'not run'})
                with mock.patch.object(media.subprocess, 'run') as run:
                    _, sources, _ = media.collect_pc(root / 'pc.iso', media.Context())
                    self.assertEqual(set(sources), {'bloodgulch'})
                    with sources['bloodgulch'].open() as reader:
                        self.assertEqual(reader.read(), blob)
                    self.assertEqual({p.name for p in sources['bloodgulch'].path.parent.iterdir()}, {'bloodgulch.map'})
                    run.assert_not_called()

    def test_complete_cabinet_iso_stages_and_validates_all_22_pc_sources(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            xbox = {name + '.map': cache(name, 'xbox') for name in media.XBOX_MAPS}
            xbox['ui.map'] = cache('ui', 'xbox', 2)
            pc = {name + '.map': cache(name, 'pc') for name in media.ALL_MAPS}
            pc['ui.map'] = cache('ui', 'pc', 2)
            for name, kind in [('bitmaps', 1), ('sounds', 2)]:
                blob = bytearray(64)
                struct.pack_into('<4I', blob, 0, kind, 16, 32, 1)
                blob[16:18] = b't\0'
                struct.pack_into('<3I', blob, 32, 0, 4, 48)
                pc[name + '.map'] = bytes(blob)
            make_xiso(root / 'x.iso', xbox)
            make_iso9660(root / 'p.iso', {'FilesCab.cab': cabinet(pc, True)})
            before = hashlib.sha256((root / 'p.iso').read_bytes()).hexdigest()
            report = core.stage(root / 'x.iso', root / 'p.iso', root / 'out', True)
            self.assertEqual(len(report['sources']['pc']), 22)
            self.assertEqual(len(report['sources']['xbox']), 14)
            self.assertFalse(report['rom_built'])
            self.assertFalse(report['ownership_verified'])
            self.assertNotIn(str(root), (root / 'out/source-receipt.json').read_text())
            self.assertEqual(hashlib.sha256((root / 'p.iso').read_bytes()).hexdigest(), before)
            for name, blob in pc.items():
                self.assertEqual((root / 'out/sources/pc/maps' / name).read_bytes(), blob)

    def test_unsafe_duplicate_and_oversized_members_fail_before_native_decoding(self):
        valid = cache('bloodgulch', 'pc')
        oversized = bytearray(cabinet({'bloodgulch.map': valid}))
        struct.pack_into('<I', oversized, 44, media.MAX_MAP_BYTES + 1)
        for blob in (cabinet({'../bloodgulch.map': valid}),
                     cabinet({'bloodgulch.map': valid, 'maps/BloodGulch.map': valid}), oversized):
            with self.subTest(), tempfile.TemporaryDirectory() as folder:
                root = Path(folder)
                make_iso9660(root / 'pc.iso', {'data.cab': blob})
                with mock.patch.object(cabinets.C, 'CDLL') as decoder:
                    with self.assertRaises(media.InstallError):
                        media.collect_pc(root / 'pc.iso', media.Context(), root / 'work')
                    decoder.assert_not_called()
                self.assertFalse((root / 'bloodgulch.map').exists())

    def test_truncated_and_unsupported_cabinets_fail_before_native_decoding(self):
        valid = cabinet({'bloodgulch.map': cache('bloodgulch', 'pc')}, True)
        for blob in (valid[:-1], b'ISc(' + bytes(100)):
            with self.subTest(), tempfile.TemporaryDirectory() as folder:
                root = Path(folder)
                make_iso9660(root / 'pc.iso', {'data.cab': blob})
                with mock.patch.object(cabinets.C, 'CDLL') as decoder:
                    with self.assertRaises(media.InstallError):
                        media.collect_pc(root / 'pc.iso', media.Context(), root / 'work')
                    decoder.assert_not_called()

    def test_cancelled_cabinet_read_does_not_start_decoder(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            make_iso9660(root / 'pc.iso', {'data.cab': cabinet({'bloodgulch.map': cache('bloodgulch', 'pc')})})
            context = media.Context()
            context.cancel()
            with mock.patch.object(cabinets.C, 'CDLL') as decoder:
                with self.assertRaises(media.Cancelled):
                    media.collect_pc(root / 'pc.iso', context, root / 'work')
                decoder.assert_not_called()


if __name__ == '__main__':
    unittest.main()
