"""Isolated entry point: python -I installer/launch.py [validate|stage|inspect]."""
from pathlib import Path
import sys

root=Path(__file__).resolve().parents[1]
# A bundled variant shares the package-root installer and both code backends.
if root.name=='terrain' and root.parent.name=='variants' and (root.parent.parent/'setup-sources.json').is_file():
    root=root.parent.parent
sys.path.insert(0, str(root))
from installer.__main__ import main

raise SystemExit(main())
