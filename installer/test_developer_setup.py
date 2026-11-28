import hashlib
import io
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import zlib

from . import core, setup_developer as setup


class ToolSetupTests(unittest.TestCase):
    def test_bundled_terrain_inventory_matches_checkout(self):
        if not (core.ROOT / 'setup-sources.json').exists():
            self.skipTest('standalone source checkout')
        self.assertEqual(core.bundled_terrain_source(), core.ROOT / 'variants/terrain')

    def test_converter_requires_exact_range_and_digest(self):
        tool = b'small test fixture'
        encoder = zlib.compressobj(wbits=-15)
        packed = encoder.compress(tool) + encoder.flush()
        size = len(packed)
        spec = {'url': 'https://example.invalid/tools.zip', 'size': 300,
                'members': {'fixture.exe': {'offset': 10, 'compressed': size, 'size': len(tool)}}}
        expected = hashlib.sha256(tool).hexdigest()
        with tempfile.TemporaryDirectory() as tmp, patch.dict(setup.LOCK, converter_archive=spec):
            target = Path(tmp)
            for status, pin, ok in [(200, expected, False), (206, '0' * 64, False), (206, expected, True)]:
                reply = io.BytesIO(packed)
                reply.status = status
                reply.headers = {'Content-Range': f'bytes 10-{9+size}/300'}
                with patch('urllib.request.urlopen', return_value=reply), patch.dict(setup.CONVERTER, tools={'fixture.exe': pin}):
                    if ok:
                        setup.converter_tools(target)
                        self.assertEqual((target/'fixture.exe').read_bytes(), tool)
                    else:
                        with self.assertRaises(ValueError):
                            setup.converter_tools(target)
                        self.assertFalse((target/'fixture.exe').exists())
