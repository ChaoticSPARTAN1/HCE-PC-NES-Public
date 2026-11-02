"""Source-audio capability gate; custom note-song generation is removed."""
MISSING_CAPABILITY = (
    'missing-source-capability: verified original menu-audio playback is not yet '
    'integrated into the clean installer. Custom theme, ambience and note-song '
    'generation are disabled; no replacement audio was generated.'
)

def require_source_audio():
    raise ValueError(MISSING_CAPABILITY)

def main():
    raise SystemExit(MISSING_CAPABILITY)

if __name__ == '__main__':
    main()
