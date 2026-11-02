"""Reject retired custom/guessed note-song recipes, including cached files."""
from pathlib import Path
import runpy

_gate = runpy.run_path(str(Path(__file__).with_name('derive_audio.py')))
MISSING_CAPABILITY = _gate['MISSING_CAPABILITY']
require_source_audio = _gate['require_source_audio']

def load_songs(path):
    # Reject without reading or modifying a stale note-song payload.
    raise ValueError(MISSING_CAPABILITY)

require_source_audio()
