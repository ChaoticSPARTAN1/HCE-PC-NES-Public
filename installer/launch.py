"""Isolated entry point: python -I installer/launch.py [validate|stage|inspect]."""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from installer.__main__ import main

raise SystemExit(main())
