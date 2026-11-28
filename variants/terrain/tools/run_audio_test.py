#!/usr/bin/env python3
"""Run build/audio_test.nes headless in Mesen 2 with tools/audio_test.lua and report.

Usage: python tools/run_audio_test.py [--frames N] [--no-render]
Outputs (private/audio-test/, retail-derived audio => private):
  audio_test_result.txt  pass/fail + measured audio_update cycle costs
  audio_cost.txt         per-frame cycle cost
  apu_log.txt            every APU register write + R6 bank switch, per frame
  audio_test_run.wav     the APU log re-synthesised (tools/assets/render_apu_log.py)
Exit status 0 = pass.
"""
import argparse
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'private/audio-test'


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--frames', type=int, default=7800)
    ap.add_argument('--no-render', action='store_true')
    args = ap.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    rom = ROOT / 'build/audio_test.nes'
    env = dict(os.environ, AUDIO_LABELS=str(ROOT / 'build/audio_test.labels'), AUDIO_OUT=str(OUT),
               AUDIO_FRAMES=str(args.frames))
    result = OUT / 'audio_test_result.txt'
    result.unlink(missing_ok=True)
    r = subprocess.run([str(ROOT / 'tools-local/mesen/Mesen.exe'), '--testRunner',
                        str(ROOT / 'tools/audio_test.lua'), str(rom)], env=env, timeout=900)
    print(result.read_text() if result.exists() else 'no result file (Lua error?)')
    if not args.no_render and (OUT / 'apu_log.txt').exists():
        subprocess.run([sys.executable, str(ROOT / 'tools/assets/render_apu_log.py'), str(OUT / 'apu_log.txt'),
                        str(rom), str(OUT / 'audio_test_run.wav')], check=True)
    sys.exit(r.returncode)


if __name__ == '__main__':
    main()
