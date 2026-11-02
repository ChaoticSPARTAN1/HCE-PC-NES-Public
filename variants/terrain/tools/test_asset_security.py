"""Exercise hostile constant expressions and legacy executable cache files."""
import importlib.util
from pathlib import Path
import site
import sys
import tempfile
import unittest
from unittest import mock

sys.path.append(site.getusersitepackages())
sys.path.insert(0, str(Path(__file__).resolve().parent / 'assets'))
import check_sprites
import map_extract
import numpy as np


class AssetSecurityTests(unittest.TestCase):
    def test_constant_expressions_reject_python_execution(self):
        self.assertEqual(check_sprites.parse_inc('X = 4\nY = X + 3 - 1')['Y'], 6)
        for expr in ["__import__('os').getcwd()", '(1).__class__', '[1][0]', '2 ** 1000000']:
            with self.assertRaises(ValueError):
                check_sprites.parse_inc('X = ' + expr)

    def test_legacy_pickle_ignored_and_json_round_trip(self):
        with tempfile.TemporaryDirectory() as folder:
            p = Path(folder)
            source = p / 'map.map'
            source.write_bytes(b'cache source')
            cache = p / 'cache'
            cache.mkdir()
            (cache / 'map.pkl').write_bytes(b'cos\nsystem\n(S\'should-never-execute\'\ntR.')
            expected = dict(version=map_extract.EXTRACT_VERSION,
                planes=np.array([[1., 2., 3., 4.]]), surfaces=np.array([[1, 2, 3]]),
                vertices=np.array([[1., 2., 3.]]))
            with mock.patch.object(map_extract, 'extract', return_value=expected) as extract:
                map_extract.load(source, cache)
                actual = map_extract.load(source, cache)
                self.assertEqual(extract.call_count, 1)
                np.testing.assert_array_equal(actual['vertices'], expected['vertices'])
                # Identical size/mtime cannot hide different source content.
                st = source.stat()
                source.write_bytes(b'other source')
                import os
                os.utime(source, ns=(st.st_atime_ns, st.st_mtime_ns))
                map_extract.load(source, cache)
                self.assertEqual(extract.call_count, 2)


if __name__ == '__main__':
    unittest.main()
