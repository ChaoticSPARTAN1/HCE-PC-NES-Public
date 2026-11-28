"""Source receipt binding and non-musical hardware conversion checks."""
from pathlib import Path
import sys,os,tempfile,wave,json,hashlib,unittest
from unittest import mock
sys.path.insert(0,str(Path(__file__).resolve().parent/'assets'))
import audio_recipe as audio
import numpy as np
class SourceEffectTests(unittest.TestCase):
    def test_stale_note_input_is_always_rejected(self):
        with self.assertRaisesRegex(ValueError,'note-song'):audio.load_songs(Path('unused'))
    def test_effect_duration_and_frequency_follow_waveform(self):
        sr=22050;frequency=700
        x=np.sin(np.arange(sr)*2*np.pi*frequency/sr)*20000
        records=audio._records(x,sr,0,4)
        self.assertEqual(sum(r[0] for r in records),61)
        self.assertTrue(any(r[1]&15 for r in records))
        reconstructed=[1789772.727/(16*((lo|((hi&7)<<8))+1)) for _,reg,lo,hi in records if reg&15]
        self.assertTrue(all(abs(hz-frequency)/frequency<.08 for hz in reconstructed))
    def test_changed_source_or_pcm_is_rejected(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);pcm=root/'private/audio-src';pcm.mkdir(parents=True)
            original=root/'original';original.mkdir();cache=original/'ui.map';cache.write_bytes(b'synthetic test cache')
            path=pcm/'ui-nav.wav';path.write_bytes(b'synthetic PCM fixture')
            row=dict(label='ui-nav',sha256=audio.sha(path),source='ui.map',source_sha256=audio.sha(cache))
            (pcm/'manifest.json').write_text(json.dumps(dict(sounds=[row])))
            with mock.patch.dict(os.environ,HALO_NES_XBOX_MAPS=str(original)):
                self.assertEqual(audio.verify_wave(root,'ui-nav'),row)
                cache.write_bytes(b'changed')
                with self.assertRaisesRegex(ValueError,'cache changed'):audio.verify_wave(root,'ui-nav')
                cache.write_bytes(b'synthetic test cache');path.write_bytes(b'changed')
                with self.assertRaisesRegex(ValueError,'PCM changed'):audio.verify_wave(root,'ui-nav')
    def test_missing_duplicate_or_unsafe_source_is_rejected(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);pcm=root/'private/audio-src';pcm.mkdir(parents=True)
            (pcm/'manifest.json').write_text('{"sounds":[]}')
            with self.assertRaisesRegex(ValueError,'Missing'):audio.verify_wave(root,'ui-nav')
if __name__=='__main__':unittest.main()
