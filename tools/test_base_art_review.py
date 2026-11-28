"""Source-free destination regressions for the opt-in art review.

No retail input, asset generation, filesystem writes or emulator runs. Mock the
first side effect, not the destination decision, so unsafe paths fail loudly.
"""
import sys
sys.dont_write_bytecode = True
from pathlib import Path
import site
import unittest
from unittest.mock import patch

sys.path.append(site.getusersitepackages())
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'tools/assets'))
import bake_base_lod as baker
import pack_base_lod as packer


class SideEffectReached(RuntimeError):
    pass


class ArchitecturalDestinationTests(unittest.TestCase):
    def invoke(self, tool, output):
        # Neither cache contents nor missing source media can cause a false pass.
        # Fail at the first side effect; even mkdir is blocked in this regression.
        with patch.object(Path, 'exists', return_value=False), \
             patch.object(Path, 'is_file', return_value=False), \
             patch.object(Path, 'mkdir', side_effect=SideEffectReached('mkdir reached')), \
             patch.object(baker, 'Scene', side_effect=SideEffectReached('source reached')), \
             patch.object(packer, 'bake', side_effect=SideEffectReached('rebake reached')):
            if tool == 'bake':
                baker.bake(output, 32, fit_projection=True, style='architectural')
            else:
                packer.pack(output, True, 'architectural')

    def test_source_package_and_parent_escape_rejected_before_io(self):
        for tool in ('bake', 'pack'):
            for output in (ROOT/'tools/base-art-review-output',
                           ROOT/'build/../tools/base-art-review-output', ROOT/'build'):
                with self.subTest(tool=tool, output=output.relative_to(ROOT).as_posix()):
                    with self.assertRaisesRegex(ValueError, 'local build subdirectory'):
                        self.invoke(tool, output)

    def test_legacy_cache_descendants_rejected_before_io(self):
        for tool in ('bake', 'pack'):
            for name in ('base-lod', 'base-lod-fit', 'base-lod-game', 'base-lod-fit-game',
                         'bases-lod-test', 'bases-lod-fit-test'):
                with self.subTest(tool=tool, cache=name):
                    with self.assertRaisesRegex(ValueError, 'legacy'):
                        self.invoke(tool, ROOT/'build'/name/'art-review-output')

    def test_resolved_destination_not_lexical_prefix(self):
        # Simulate an already-resolved directory alias; no OS symlink privileges
        # or real filesystem mutation are needed to exercise the guard.
        output = ROOT/'build/base-art-review-alias'
        original = Path.resolve
        def resolve(path, *args, **kwargs):
            return ROOT/'tools/base-art-review-output' if path == output else original(path, *args, **kwargs)
        for tool in ('bake', 'pack'):
            with self.subTest(tool=tool), patch.object(Path, 'resolve', resolve):
                with self.assertRaisesRegex(ValueError, 'local build subdirectory'):
                    self.invoke(tool, output)

    def test_dedicated_local_outputs_remain_valid(self):
        for tool in ('bake', 'pack'):
            for name in ('base-lod-architectural-v2-fit-32',
                         'base-lod-architectural-v2-fit-game', 'previews/art-review'):
                with self.subTest(tool=tool, output=name):
                    with self.assertRaises(SideEffectReached):
                        self.invoke(tool, ROOT/'build'/name)


if __name__ == '__main__':
    unittest.main()
