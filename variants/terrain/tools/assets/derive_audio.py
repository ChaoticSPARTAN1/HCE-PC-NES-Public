"""Retired note-song entry point. Use the source waveform build pipeline."""
MISSING_CAPABILITY = 'missing-source-capability: note-song generation is unsupported; use verified source waveform audio'
def require_source_audio():
    from audio_recipe import require_source_audio as require
    return require()
def main():
    raise SystemExit(MISSING_CAPABILITY)
if __name__ == '__main__':main()
