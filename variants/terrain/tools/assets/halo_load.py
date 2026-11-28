"""Read-only access to the user's own Halo CE cache files (Xbox v5 caches).

Adapted from HaloSNES-SuperFX/tools/halo_assets.py (Assets class) with the
hash-pinning/receipt plumbing of that project removed. The cache/layout/bitmap
readers are CC0 copies in halo_ref/ (see their headers). Tag layouts come from
Invader's GPL-3 JSON definitions, read in place at run time (never copied).
"""
import hashlib
import json
import os
import struct
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PROJECTS = ROOT.parent
INVADER_DEFS = Path(os.environ.get('INVADER_DEFINITIONS') or PROJECTS / 'Halo64/dependencies/invader/src/tag/hek/definition')
os.environ.setdefault('INVADER_DEFINITIONS', str(INVADER_DEFS))
sys.dont_write_bytecode = True
import site  # python -I drops user site-packages (numpy/Pillow live there)
if site.getusersitepackages() not in sys.path:
    sys.path.append(site.getusersitepackages())
sys.path.insert(0, str(Path(__file__).resolve().parent))

from halo_ref import xboxmap, tagdefs, bitmaps  # noqa: E402

_local_inputs = ROOT / 'tools/assets/inputs.local.json'
_inputs = json.loads(_local_inputs.read_text(encoding='utf-8')) if _local_inputs.exists() else {}
XBOX_MAPS = Path(os.environ.get('HALO_NES_SOURCE_MAPS') or os.environ.get('HALO_NES_XBOX_MAPS') or
                 _inputs.get('source_maps') or PROJECTS / 'Halo64-PC-Expansion/source/build/xbox/disc/maps')
PC_RETAIL_MAPS = Path(os.environ.get('HALO_NES_PC_MAPS') or _inputs.get('pc_maps') or ROOT / 'private/inputs/pc/maps')

xboxmap.MAX_MAP_BYTES = 192 << 20
xboxmap.MAX_MAP_FILE_BYTES = 192 << 20
_DEFS = None


def defs():
    global _DEFS
    if _DEFS is None:
        _DEFS = tagdefs.TagDefinitions(INVADER_DEFS)
    return _DEFS


def sha(path):
    h = hashlib.sha256()
    with Path(path).open('rb') as f:
        for block in iter(lambda: f.read(1 << 20), b''):
            h.update(block)
    return h.hexdigest()


def header_info(path):
    """Validate a cache header without inflating it: (version, name, build)."""
    with Path(path).open('rb') as f:
        h = f.read(2048)
    if len(h) != 2048 or h[:4] != b'daeh' or h[-4:] != b'toof':
        raise ValueError(f'{path}: not a Halo cache file')
    version = struct.unpack_from('<I', h, 4)[0]
    name = h[0x20:0x40].split(b'\0')[0].decode('latin-1')
    build = h[0x40:0x60].split(b'\0')[0].decode('latin-1')
    return version, name, build


class Cache:
    def __init__(self, name, folder=XBOX_MAPS):
        self.path = Path(folder) / (name + '.map')
        version, hname, build = header_info(self.path)
        if version != 5:
            raise ValueError(f'{self.path}: expected Xbox cache v5, found v{version}')
        if hname != name:
            raise ValueError(f'{self.path}: header names {hname!r}')
        self.version, self.build = version, build
        self.cache = xboxmap.XboxMap(self.path)
        self.defs = defs()
        self.by_name = {(t.group_name, t.name): t for t in self.cache.tags}
        self._fields = {}
        self._images = {}

    def fields(self, kind):
        if kind not in self._fields:
            self._fields[kind] = {f.name: o for o, f in self.defs.fields(kind)}
        return self._fields[kind]

    def read(self, at, n):
        return self.cache.read(at, n)

    def u16(self, at):
        return struct.unpack('<H', self.read(at, 2))[0]

    def i16(self, at):
        return struct.unpack('<h', self.read(at, 2))[0]

    def f32(self, at, n=1):
        v = struct.unpack(f'<{n}f', self.read(at, 4 * n))
        return v[0] if n == 1 else v

    def block(self, at, kind, limit=4096):
        count, pointer = struct.unpack('<iI', self.read(at, 8))
        assert 0 <= count <= limit, (kind, count)
        size = self.defs.size(kind)
        return [pointer + i * size for i in range(count)]

    def dependency(self, at, group=None):
        datum = struct.unpack('<I', self.read(at + 12, 4))[0]
        tag = self.cache.tag(datum)
        if group and tag is not None:
            assert tag.group_name == group, (tag, group)
        return tag

    def tag(self, group, name):
        return self.by_name.get((group, name))

    def tags(self, group):
        return [t for t in self.cache.tags if t.group_name == group]

    def bitmap_count(self, tag):
        return len(self.block(tag.address + self.fields('Bitmap')['bitmap data'], 'BitmapData', 4096))

    def image(self, tag, index=0, target=2048):
        key = (tag.datum & 0xffffffff, index, target)
        if key not in self._images:
            rows = self.block(tag.address + self.fields('Bitmap')['bitmap data'], 'BitmapData', 4096)
            img = bitmaps.BitmapImage(self.read(rows[index], self.defs.size('BitmapData')))
            self._images[key] = bitmaps.decode(self.cache, img, target).convert('RGBA')
        return self._images[key].copy()

    def sequences(self, tag):
        """bitmap sequences: list of (first index, count, [sprite rects])"""
        f = self.fields('Bitmap')
        sf = self.fields('BitmapGroupSequence')
        out = []
        for a in self.block(tag.address + f['bitmap group sequence'], 'BitmapGroupSequence', 1024):
            first = self.i16(a + sf['first bitmap index'])
            count = self.i16(a + sf['bitmap count'])
            spr = []
            pf = self.fields('BitmapGroupSprite')
            for s in self.block(a + sf['sprites'], 'BitmapGroupSprite', 1024):
                bi = self.i16(s + pf['bitmap index'])
                l, r, t, b = struct.unpack('<4f', self.read(s + pf['left'], 16))
                spr.append((bi, l, r, t, b))
            out.append((first, count, spr))
        return out
