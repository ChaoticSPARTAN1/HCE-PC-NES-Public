#!/usr/bin/env python3
"""Synthetic/source-only checks; never loads generated melody or retail media."""
import importlib.util
from pathlib import Path
import struct
import sys
import tempfile
import unittest
import wave

ROOT = Path(__file__).resolve().parents[1]
sys.dont_write_bytecode = True
sys.path.insert(0, str(ROOT / 'tools/assets'))


class SourceMappingTests(unittest.TestCase):
    def test_installer_derivation_fails_closed(self):
        import derive_audio
        with self.assertRaisesRegex(SystemExit, 'missing-source-capability'):
            derive_audio.main()

    def test_historical_title_song_mapping_is_rejected(self):
        # The old loader silently labels title permutations AMBIENT and POSTGAME.
        import os
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as folder:
            import json
            path = Path(folder) / 'songs.json'
            path.write_text(json.dumps({'schema': 'halo-nes-derived-songs/1',
                'songs': [{'id': i, 'notes': [[None, 1]], 'loop': 0} for i in range(3)]}))
            with patch.dict(os.environ, {'HALO_NES_AUDIO_SONGS': str(path)}):
                spec = importlib.util.spec_from_file_location('mapping_under_test', ROOT / 'tools/assets/audio_recipe.py')
                module=importlib.util.module_from_spec(spec)
                spec.loader.exec_module(module)
                with self.assertRaisesRegex(ValueError, 'missing-source-capability'):
                    module.load_songs(path)


class SampledPrerequisiteTests(unittest.TestCase):
    def setUp(self):
        import menu_audio
        self.audio = menu_audio
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / 'synthetic.wav'

    def pcm(self, frames=8000, value=0):
        with wave.open(str(self.path), 'wb') as stream:
            stream.setparams((1, 2, 8000, 0, 'NONE', 'NONE'))
            stream.writeframes(struct.pack('<h', value) * frames)
        return self.path

    def test_riff_truncation_and_trailing_data(self):
        original = self.pcm().read_bytes()
        for data in (original[:-1], original[:20], original + b'junk'):
            self.path.write_bytes(data)
            with self.assertRaises(ValueError):
                self.audio.wav_info(self.path)

    def test_bad_alignment_and_duplicate_data(self):
        original = bytearray(self.pcm().read_bytes())
        original[32:34] = struct.pack('<H', 4)
        self.path.write_bytes(original)
        with self.assertRaises(ValueError):
            self.audio.wav_info(self.path)
        original = bytearray(self.pcm().read_bytes())
        original += b'data' + struct.pack('<I', 2) + b'\0\0'
        original[4:8] = struct.pack('<I', len(original) - 8)
        self.path.write_bytes(original)
        with self.assertRaises(ValueError):
            self.audio.wav_info(self.path)

    def test_chunk_bounds_and_non_pcm(self):
        for offset, data in ((40, struct.pack('<I', 1 << 25)), (20, struct.pack('<H', 3)),
                             (22, struct.pack('<H', 2)), (34, struct.pack('<H', 8))):
            original = bytearray(self.pcm().read_bytes())
            original[offset:offset + len(data)] = data
            self.path.write_bytes(original)
            with self.assertRaises(ValueError):
                self.audio.wav_info(self.path)

    def test_legal_runs_are_exact_without_padding(self):
        for size in (1, 2, 15, 16, 17, 4080, 4081, 4082, 8192, 65536, 114688):
            runs = self.audio.run_lengths(size)
            self.assertEqual(sum(runs), size)
            self.assertTrue(all(1 <= n <= 4081 and n % 16 == 1 for n in runs))
            self.assertLessEqual(max(runs) - min(runs), 16)
        for invalid in (0, -1, True, 1.5):
            with self.assertRaises(ValueError):
                self.audio.run_lengths(invalid)

    def test_packing_cannot_cross_resident_or_dfff(self):
        descriptors, usage = self.audio.pack_runs([4081, 4081, 4081], 2354)
        self.assertEqual(len(usage), 3)
        for desc in descriptors:
            offset = desc['address'] * 64
            self.assertGreaterEqual(offset, 2354)
            self.assertLessEqual(offset + desc['bytes'], 8192)
            self.assertEqual(desc['bytes'], desc['length'] * 16 + 1)
        with self.assertRaisesRegex(ValueError, 'reserved audio banks'):
            self.audio.pack_runs([4081] * 15, 2354)
        with self.assertRaises(ValueError):
            self.audio.pack_runs([4080], 2354)

    def test_full_duration_not_old_24_second_cap(self):
        payload, lengths, report = self.audio.encode(self.pcm(8000 * 25 + 7), 0)
        self.assertGreater(report['source_seconds'], 25)
        self.assertEqual(report['source_frames'], 8000 * 25 + 7)
        self.assertEqual(sum(lengths), len(payload))
        self.assertEqual(report['padding_bytes'], 0)
        self.assertLessEqual(abs(report['duration_error_us']), 4000000 / report['dmc_hz'])
        self.assertFalse(report['runtime_ready'])

    def test_overbudget_fails_instead_of_truncating(self):
        with self.assertRaisesRegex(ValueError, 'no truncation'):
            self.audio.encode(self.pcm(8000 * 30), 15)

    def test_loop_boundary_is_descriptor_boundary_and_dac_continuous(self):
        payload, lengths, report = self.audio.encode(self.pcm(), 0, 4000)
        split = report['loop_descriptor']
        self.assertEqual(sum(lengths[:split]), report['loop_byte'])
        self.assertEqual(sum(lengths), len(payload))
        self.assertTrue(report['loop_closed'])
        self.assertEqual(report['loop_dac'], report['final_dac'])
        self.assertLessEqual(abs(report['loop_error_us']), 4000000 / report['dmc_hz'])
        # Replay the loop twice without resetting the DAC: synthetic closure proof.
        level = report['loop_dac']
        for _ in range(2):
            for byte in payload[report['loop_byte']:]:
                for bit in range(8):
                    if byte & (1 << bit):
                        if level <= 125: level += 2
                    elif level >= 2: level -= 2
            self.assertEqual(level, report['loop_dac'])

    def test_nonclosing_loop_is_not_hidden_by_dac_reset(self):
        _, _, report = self.audio.encode(self.pcm(value=24000), 0, 0)
        self.assertFalse(report['loop_closed'])
        self.assertFalse(report['runtime_ready'])
        for boundary in (-1, 8000, True):
            with self.assertRaises(ValueError):
                self.audio.encode(self.path, 0, boundary)

    def test_no_implicit_title_permutation_sequence(self):
        _, _, report = self.audio.encode(self.pcm(), 0)
        self.assertIsNone(report['loop_byte'])
        self.assertIsNone(report['loop_descriptor'])
        self.assertIsNone(report['loop_closed'])

    def test_ui_cues_do_not_touch_dmc_or_mapper(self):
        # Source-only coexistence guard, not emulated/audible acceptance. Retain
        # independent APU SFX handling; never load audio_music/generated melody.
        source = (ROOT / 'src/audio/driver.s').read_text()
        sfx = source.split('start_sfx:', 1)[1].split('; ---------------------------------------------------------------- music', 1)[0]
        self.assertNotIn('$401', sfx)
        self.assertNotIn('map_r6', sfx)
        self.assertIn('jsr sfx_tick', source)
        self.assertIn('sta $4000', source)
        self.assertIn('sta $4004', source)
        self.assertIn('sta $4011', source.split('start_dmc:', 1)[1].split('start_sfx:', 1)[0])


class RomTailBudgetTests(unittest.TestCase):
    """Synthetic ROM/map data only; never read the user's ROM or source arrays."""
    def setUp(self):
        import menu_rom_budget
        self.budget = menu_rom_budget
        self.config = (ROOT / 'cfg/haloce.cfg').read_text()
        self.map = ('Segment list:\nName Start End Size Align\n----------------\n'
                    'BANK01 00A000 00A040 000041 00001\n'
                    'AUDIODATA0 00C000 00DFFF 002000 00001\nExports list by name:\n')
        self.rom = bytearray(b'NES\x1a' + bytes((32, 32, 0x42, 8)) + bytes(8)
                             + b'\xff' * (64*8192 + 0x40000))
        self.audio = bytes(8192)
        self.rom[16+48*8192:16+49*8192] = self.audio

    def inventory(self):
        return self.budget.inventory(self.rom, self.map, self.config, [self.audio], [64])

    def test_map_terminal_fill_and_postlink_extents_are_protected(self):
        # BANK01 consists entirely of FF: rstrip alone would corrupt live data.
        # BANK02 simulates data packed *after* linking, not listed in the map.
        self.rom[16+2*8192+321] = 0
        tails = {bank: start for bank, start, _ in self.inventory()}
        self.assertEqual(tails[1], 128)
        self.assertEqual(tails[2], 384)
        self.assertEqual(tails[48], 64)
        self.assertTrue(self.budget.RESERVED.isdisjoint(tails))
        self.assertTrue(all(start % 64 == 0 for start in tails.values()))

    def test_map_zero_tail_remains_live(self):
        self.rom[16+8192:16+8192+65] = bytes(65)
        self.assertEqual(dict((b, s) for b, s, _ in self.inventory())[1], 128)

    def test_bad_map_and_rom_fail_closed(self):
        for replacement in ('UNKNOWN 00A000 00A040 000041 00001',
                            'BANK01 00BFFF 00C03F 000041 00001',
                            'BANK01 00A000 00A040 000040 00001'):
            bad = self.map.replace('BANK01 00A000 00A040 000041 00001', replacement)
            with self.assertRaises(ValueError):
                self.budget.inventory(self.rom, bad, self.config, [self.audio], [64])
        self.rom[6] |= 4  # trainer changes physical file offsets
        with self.assertRaises(ValueError):
            self.inventory()

    def test_audio_images_must_match_rom_exactly(self):
        self.rom[16+48*8192+8000] = 1
        with self.assertRaisesRegex(ValueError, 'differ'):
            self.inventory()

    def test_audio_unaccounted_tail_rejected(self):
        self.audio = bytes(100) + b'\x01' + bytes(8091)
        self.rom[16+48*8192:16+49*8192] = self.audio
        with self.assertRaisesRegex(ValueError, 'unaccounted'):
            self.inventory()

    def test_no_zero_capacity_tail(self):
        self.rom[16+3*8192+8190] = 1
        self.assertNotIn(3, [b for b, _, _ in self.inventory()])

    def test_exact_runs_use_physical_game_banks_without_r7_assumptions(self):
        lengths = [17, 4081, 1, 4081]
        extents = [(1, 128, 8192), (16, 0, 8192), (48, 8128, 8192)]
        plan = self.budget.plan_runs(lengths, extents)
        self.assertIsNotNone(plan)
        self.assertEqual([d['bytes'] for d in plan], lengths)
        occupied = {}
        starts = {b: s for b, s, _ in extents}
        for desc in plan:
            bank, start, end = desc['bank'], desc['address']*64, desc['address']*64+desc['bytes']
            self.assertGreaterEqual(start, starts[bank])
            self.assertLessEqual(end, 8192)
            self.assertEqual(desc['bytes'], desc['length']*16+1)
            self.assertTrue(all(end <= lo or start >= hi for lo, hi in occupied.get(bank, [])))
            occupied.setdefault(bank, []).append((start, end))
        self.assertTrue(any(d['bank'] < 48 for d in plan))
        self.assertIsNone(self.budget.plan_runs([4081]*5, extents))

    def test_reserved_duplicate_and_unaligned_extents_rejected(self):
        for extents in ([(13, 0, 8192)], [(34, 0, 8192)], [(62, 0, 8192)],
                        [(35, 0, 8192)], [(1, 1, 8192)], [(1, 0, 8192)]*2):
            with self.assertRaises(ValueError):
                self.budget.plan_runs([17], extents)
        for length in (0, 16, 4082, True):
            with self.assertRaises(ValueError):
                self.budget.plan_runs([length], [(1, 0, 8192)])

    def test_source_menu_invalid_modes_rejected_before_build_side_effects(self):
        # The full implementation now exists; incompatible modes must still
        # fail before asset extraction or output-directory creation.
        import runpy
        from unittest.mock import patch
        script = ROOT / 'tools/build.py'
        native = 'TERRAIN_GAME =' in script.read_text()
        base = ['--terrain-game'] if native else [
            '--base-lod', '--fit-base-lod', '--base-art-style', 'architectural']
        combinations = [['--source-menu-audio']] + [
            base + ['--source-menu-audio', flag]
            for flag in ('--quick', '--stub-audio', '--no-ui', '--assets')]
        for flags in combinations:
            with self.subTest(flags=flags), patch.object(sys, 'argv', [str(script), *flags]):
                with patch.object(Path, 'mkdir', side_effect=AssertionError('unexpected output creation')):
                    with patch('subprocess.run') as execute:
                        with self.assertRaisesRegex(SystemExit, 'source-menu requires'):
                            runpy.run_path(str(script), run_name='build_guard_test')
                        execute.assert_not_called()



if __name__ == '__main__':
    unittest.main()
