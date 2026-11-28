"""Bounded local-media readers adapted from the sibling SNES installer.
No game programs are executed. Compatibility does not prove ownership.
"""
import datetime

import contextlib

import hashlib

import json

import importlib.util

import io

import os

import re

import shutil

import stat

import struct

import subprocess

import sys

import tempfile

import threading

import zlib

from pathlib import Path

sys.dont_write_bytecode = True

SCHEMA = 'halo-nes-setup/1'

TOOL_VERSION = '0.1.0'

MAPS = (
    ('beavercreek', 'Battle Creek', 'xbox'), ('bloodgulch', 'Blood Gulch', 'xbox'),
    ('boardingaction', 'Boarding Action', 'xbox'), ('carousel', 'Derelict', 'xbox'),
    ('chillout', 'Chill Out', 'xbox'), ('damnation', 'Damnation', 'xbox'),
    ('hangemhigh', "Hang 'Em High", 'xbox'), ('longest', 'Longest', 'xbox'),
    ('prisoner', 'Prisoner', 'xbox'), ('putput', 'Chiron TL-34', 'xbox'),
    ('ratrace', 'Rat Race', 'xbox'), ('sidewinder', 'Sidewinder', 'xbox'),
    ('wizard', 'Wizard', 'xbox'),
    ('dangercanyon', 'Danger Canyon', 'pc'), ('deathisland', 'Death Island', 'pc'),
    ('gephyrophobia', 'Gephyrophobia', 'pc'), ('icefields', 'Ice Fields', 'pc'),
    ('infinity', 'Infinity', 'pc'), ('timberland', 'Timberland', 'pc'),
)

XBOX_MAPS = tuple(m for m, _, o in MAPS if o == 'xbox')

PC_ONLY_MAPS = tuple(m for m, _, o in MAPS if o == 'pc')

ALL_MAPS = tuple(m for m, _, _ in MAPS)

CACHE_VERSION = {'xbox': 5, 'pc': 7, 'mcc': 13}

REJECTED_VERSIONS = {609: 'Halo Custom Edition cache (free CE add-on, not the retail PC game)'}

KNOWN_BUILDS = {'xbox': {'01.10.12.2276'}, 'pc': {'01.00.00.0564'}}

MAP_TYPE = {0: 'singleplayer', 1: 'multiplayer', 2: 'ui'}

MAX_MAP_BYTES = 512 << 20

MAX_EXTRACT_BYTES = 8 << 30

class InstallError(Exception):
    """Validation or safety failure. Always fails closed."""

class Cancelled(Exception):
    pass

class Context:
    """Progress sink + cancellation token shared by worker and UI."""

    def __init__(self, emit=None):
        self._cancel = threading.Event()
        self.emit = emit or (lambda kind, **data: None)

    def cancel(self):
        self._cancel.set()

    def check(self):
        if self._cancel.is_set():
            raise Cancelled('cancelled by user')

    def log(self, msg, level='info'):
        self.emit('log', level=level, message=msg)

def redact(path):
    """Remove absolute filesystem paths from displayed diagnostics.

    Raw subprocess logs stay in the user's local incomplete/build workspace.
    Shareable receipts use logical names and hashes rather than these strings.
    """
    text = str(path)
    tail = r'''[^"'\r\n<>|]*'''
    patterns = (r'(?i)file:///' + tail, r'(?<![A-Za-z0-9])[A-Za-z]:[\\/]+' + tail,
                r'(?<![:/\w])(?:\\\\|//)' + tail,
                r'(?<![:/\w])/[A-Za-z0-9_.~-]' + tail,
                r'(?<!\w)~[\\/]+' + tail)
    for pattern in patterns:
        text = re.sub(pattern, '<local path>', text)
    return text

def _is_link(p):
    p = Path(p)
    try:
        if p.is_symlink():
            return True
        st = os.lstat(p)
        return bool(getattr(st, 'st_file_attributes', 0) & 0x400)  # FILE_ATTRIBUTE_REPARSE_POINT
    except FileNotFoundError:
        return False

def require_no_links(path):
    """Refuse a path if it or any existing ancestor is a symlink, junction or reparse point."""
    p = Path(os.path.abspath(path))
    for q in [p, *p.parents]:
        if q.exists() and _is_link(q):
            raise InstallError(f'{redact(q)} is a symlink/junction; refusing to follow it')

def sha256_stream(f, size, ctx, label=''):
    h = hashlib.sha256()
    left = size
    while left:
        ctx.check()
        block = f.read(min(left, 4 << 20))
        if not block:
            raise InstallError(f'{label}: short read (truncated source?)')
        h.update(block)
        left -= len(block)
        ctx.emit('bytes', n=len(block))
    return h.hexdigest()

def sha256_file(path, ctx):
    with open(path, 'rb') as f:
        return sha256_stream(f, os.fstat(f.fileno()).st_size, ctx, redact(path))

def parse_cache_header(head, stored_size, platform, expect_name=None, expect_type=1, after=b''):
    """Validate a Halo CE cache header by content. `after` = first bytes past the 2 KiB header."""
    if len(head) < 0x800 or head[:4] != b'daeh' or head[0x7FC:0x800] != b'toof':
        raise InstallError('not a Halo cache file (head/foot signature missing)')
    version, file_size, _, tag_off, tag_size = struct.unpack_from('<IIIII', head, 4)
    if version in REJECTED_VERSIONS:
        raise InstallError(f'cache version {version}: {REJECTED_VERSIONS[version]}')
    if version != CACHE_VERSION[platform]:
        raise InstallError(f'cache version {version}; expected {CACHE_VERSION[platform]} for {platform}')
    name = head[0x20:0x40].split(b'\0')[0].decode('latin-1')
    build = head[0x40:0x60].split(b'\0')[0].decode('latin-1')
    (map_type,) = struct.unpack_from('<I', head, 0x60)
    if expect_name and name.lower() != expect_name.lower():
        raise InstallError(f'header names "{name}", expected "{expect_name}"')
    if expect_type is not None and map_type != expect_type:
        raise InstallError(f'map type {MAP_TYPE.get(map_type, map_type)}; expected {MAP_TYPE[expect_type]}')
    if not build or not all(c.isdigit() or c == '.' for c in build):
        raise InstallError(f'implausible build string {build!r}')
    if not 0x800 < file_size <= MAX_MAP_BYTES or tag_size == 0 or tag_off + tag_size > file_size:
        raise InstallError('header sizes out of range')
    notes = []
    if platform == 'xbox':
        # Xbox caches are zlib-compressed after the header; prove the stream decodes.
        if stored_size >= file_size:
            raise InstallError('Xbox cache is not compressed (modified or wrong platform)')
        try:
            out = zlib.decompressobj().decompress(after, 4096)
        except zlib.error as exc:
            raise InstallError(f'Xbox zlib stream invalid: {exc}')
        if not out:
            raise InstallError('Xbox zlib stream produced no data')
    elif platform == 'pc':
        if stored_size != file_size:
            raise InstallError(f'PC cache stored size {stored_size} != header size {file_size} (truncated/modified)')
    if platform in KNOWN_BUILDS and build not in KNOWN_BUILDS[platform]:
        notes.append(f'unrecognised build {build}; recorded, not rejected')
    return dict(version=version, name=name, build=build, type=MAP_TYPE.get(map_type, map_type),
                header_size=file_size, stored_size=stored_size, notes=notes)

class ImageEntry:
    __slots__ = ('path', 'offset', 'size', 'is_dir')

    def __init__(self, path, offset, size, is_dir):
        self.path, self.offset, self.size, self.is_dir = path, offset, size, is_dir

class DiscImage:
    """Read-only access to files inside a disc image by (offset, size) extent."""
    kind = 'image'

    def __init__(self, path):
        self.path = Path(path)
        self.size = self.path.stat().st_size
        self.files = {}  # lower-case posix path -> ImageEntry

    def read(self, entry, n, start=0):
        with open(self.path, 'rb') as f:
            f.seek(entry.offset + start)
            return f.read(min(n, entry.size - start))

    def find(self, rel):
        return self.files.get(rel.replace('\\', '/').strip('/').lower())

    def _add(self, path, offset, size, is_dir):
        if not is_dir and offset + size > self.size:
            raise InstallError(f'{path}: extent past end of image (truncated image?)')
        if len(self.files) > 20000:
            raise InstallError('image directory tree too large')
        self.files[path.lower()] = ImageEntry(path, offset, size, is_dir)

XISO_PARTITIONS = (0, 0x18300000, 0x0FD90000, 0x02080000)

XDVDFS_MAGIC = b'MICROSOFT*XBOX*MEDIA'

class XisoImage(DiscImage):
    kind = 'xdvdfs'

    def __init__(self, path):
        super().__init__(path)
        with open(self.path, 'rb') as f:
            for base in XISO_PARTITIONS:
                if base + 0x10800 > self.size:
                    continue
                f.seek(base + 0x10000)
                vd = f.read(0x800)
                if vd[:20] == XDVDFS_MAGIC and vd[0x7EC:0x800] == XDVDFS_MAGIC:
                    self.base = base
                    root = struct.unpack_from('<II', vd, 20)
                    break
            else:
                raise InstallError('no XDVDFS volume descriptor: not an Xbox disc image')
            self._walk(f, root[0], root[1], '', 0)

    def _walk(self, f, sector, dsize, prefix, depth):
        if depth > 8 or not 0 < dsize <= 4 << 20:
            raise InstallError('XDVDFS directory out of bounds')
        f.seek(self.base + sector * 2048)
        table = f.read(dsize)
        stack, seen = [0], set()
        while stack:
            off = stack.pop()
            if off in seen or off + 14 > len(table):
                continue
            seen.add(off)
            left, right, sec, size, attrs, nlen = struct.unpack_from('<HHIIBB', table, off)
            if left == 0xFFFF and right == 0xFFFF and sec == 0xFFFFFFFF:
                continue
            raw = table[off + 14:off + 14 + nlen]
            if not nlen or len(raw) != nlen:
                raise InstallError('corrupt XDVDFS directory entry')
            name = raw.decode('latin-1')
            if name in ('.', '..') or '/' in name or '\\' in name:
                raise InstallError(f'unsafe XDVDFS entry name {name!r}')
            path = prefix + name
            is_dir = bool(attrs & 0x10)
            self._add(path, self.base + sec * 2048, size, is_dir)
            if is_dir and size:
                self._walk(f, sec, size, path + '/', depth + 1)
                f.seek(0)
            for child in (left, right):
                if child not in (0, 0xFFFF):
                    stack.append(child * 4)

class Iso9660Image(DiscImage):
    """ISO 9660 reader (prefers Joliet names). UDF-only discs fail closed."""
    kind = 'iso9660'

    def __init__(self, path):
        super().__init__(path)
        primary = joliet = None
        with open(self.path, 'rb') as f:
            for i in range(16, 64):
                f.seek(i * 2048)
                vd = f.read(2048)
                if len(vd) < 2048 or vd[1:6] != b'CD001':
                    break
                if vd[0] == 1 and primary is None:
                    primary = vd
                elif vd[0] == 2 and vd[88:91] in (b'%/@', b'%/C', b'%/E'):
                    joliet = vd
                elif vd[0] == 255:
                    break
            vd = joliet or primary
            if vd is None:
                raise InstallError('no ISO 9660 volume descriptor: not a PC disc image')
            self.joliet = vd is joliet
            (self.block,) = struct.unpack_from('<H', vd, 128)
            if self.block not in (512, 1024, 2048):
                raise InstallError('implausible ISO 9660 block size')
            rec = vd[156:190]
            lba, length = struct.unpack_from('<I', rec, 2)[0], struct.unpack_from('<I', rec, 10)[0]
            self._walk(f, lba, length, '', 0)

    def _walk(self, f, lba, length, prefix, depth):
        if depth > 8 or not 0 < length <= 4 << 20:
            raise InstallError('ISO 9660 directory out of bounds')
        f.seek(lba * self.block)
        data = f.read(length)
        pos = 0
        subdirs = []
        while pos < len(data):
            rlen = data[pos]
            if rlen == 0:
                pos = (pos // self.block + 1) * self.block
                continue
            if rlen < 34 or pos + rlen > len(data):
                raise InstallError('corrupt ISO 9660 directory record')
            rec = data[pos:pos + rlen]
            ext, size, flags, nlen = struct.unpack_from('<I', rec, 2)[0], struct.unpack_from('<I', rec, 10)[0], rec[25], rec[32]
            raw = rec[33:33 + nlen]
            pos += rlen
            if raw in (b'\0', b'\1'):
                continue
            name = raw.decode('utf-16-be', 'replace') if self.joliet else raw.decode('latin-1')
            name = name.split(';')[0].rstrip('.')
            if not name or name in ('.', '..') or '/' in name or '\\' in name:
                raise InstallError(f'unsafe ISO 9660 entry name {name!r}')
            path = prefix + name
            is_dir = bool(flags & 0x02)
            self._add(path, ext * self.block, size, is_dir)
            if is_dir:
                subdirs.append((ext, size, path + '/'))
        for ext, size, sub in subdirs:
            self._walk(f, ext, size, sub, depth + 1)

def open_image(path, expected):
    """Open by content: Xbox discs are XDVDFS, PC discs ISO 9660. Wrong type fails closed."""
    p = Path(path)
    require_no_links(p)
    if not p.is_file():
        raise InstallError(f'{redact(p)}: not a file')
    if expected == 'xbox':
        return XisoImage(p)
    return Iso9660Image(p)

class MapSource:
    """One validated map cache wherever it lives (plain file or image extent)."""

    def __init__(self, name, origin_kind, path=None, image=None, entry=None):
        self.name, self.origin_kind, self.path, self.image, self.entry = name, origin_kind, path, image, entry

    def size(self):
        return self.entry.size if self.entry else self.path.stat().st_size

    def head(self, n):
        if self.entry:
            return self.image.read(self.entry, n)
        with open(self.path, 'rb') as f:
            return f.read(n)

    def open(self):
        if self.entry:
            f = open(self.image.path, 'rb')
            f.seek(self.entry.offset)
            return f
        return open(self.path, 'rb')

    def where(self):
        return f'{self.image.kind}:{self.entry.path}' if self.entry else redact(self.path)

def _scan_dir(path):
    """Map lower-case *.map names in a folder to regular files; links are refused."""
    out = {}
    with os.scandir(path) as it:
        for e in it:
            if not e.name.lower().endswith('.map'):
                continue
            if e.is_symlink() or _is_link(e.path):
                raise InstallError(f'{redact(e.path)} is a symlink/junction; refusing to follow it')
            if e.is_file(follow_symlinks=False):
                out[e.name[:-4].lower()] = Path(e.path)
    return out

def maps_folder(path):
    """Accept a maps folder, or an install/disc folder containing maps/."""
    p = Path(path)
    require_no_links(p)
    if not p.is_dir():
        raise InstallError(f'{redact(p)}: not a folder')
    found = _scan_dir(p)
    if not found and (p / 'maps').is_dir():
        require_no_links(p / 'maps')
        found = _scan_dir(p / 'maps')
    if not found:
        raise InstallError(f'{redact(p)}: no *.map cache files (give the maps folder or the install folder)')
    return found

def find_tool(name):
    hit = shutil.which(name)
    if hit:
        return hit
    if os.name == 'nt' and name == '7z':
        for base in (os.environ.get('ProgramFiles'), os.environ.get('ProgramFiles(x86)')):
            if base and Path(base, '7-Zip', '7z.exe').is_file():
                return str(Path(base, '7-Zip', '7z.exe'))
    return None

def collect_xbox(spec, ctx):
    """spec: path to an XISO image file or an extracted maps/disc folder."""
    p = Path(spec)
    if p.is_dir():
        files = maps_folder(p)
        return 'xbox-maps-folder', {n: MapSource(n, 'file', path=f) for n, f in files.items()}, None
    img = open_image(p, 'xbox')
    xbe = img.find('default.xbe')
    if not xbe or xbe.is_dir or img.read(xbe, 4) != b'XBEH':
        raise InstallError('Xbox image has no valid default.xbe (XBEH magic)')
    out = {}
    for e in img.files.values():
        parts = e.path.lower().split('/')
        if not e.is_dir and len(parts) == 2 and parts[0] == 'maps' and parts[1].endswith('.map'):
            out[parts[1][:-4]] = MapSource(parts[1][:-4], 'image', image=img, entry=e)
    if not out:
        raise InstallError('Xbox image has no maps/*.map')
    return 'xbox-iso', out, dict(default_xbe_bytes=xbe.size, image_bytes=img.size, partition_base=img.base)

def collect_pc(spec, ctx, workdir=None):
    p = Path(spec)
    if p.is_dir():
        files = maps_folder(p)
        return 'pc-install-folder', {n: MapSource(n, 'file', path=f) for n, f in files.items()}, None
    img = open_image(p, 'pc')
    out = {}
    for e in img.files.values():
        parts = e.path.lower().split('/')
        if not e.is_dir and parts[-1].endswith('.map') and 'maps' in parts[:-1]:
            out.setdefault(parts[-1][:-4], MapSource(parts[-1][:-4], 'image', image=img, entry=e))
    info = dict(image_bytes=img.size, joliet=img.joliet)
    if out:
        return 'pc-iso', out, info
    cabs = sorted(e.path for e in img.files.values() if e.path.lower().endswith(('.cab', '.hdr')))
    from . import cabinets
    owner = tempfile.TemporaryDirectory(prefix='halo-nes-cabinets-') if workdir is None else None
    try:
        files = cabinets.extract(img, Path(owner.name) if owner else Path(workdir), ctx)
        out = {name: MapSource(name, 'file', path=path) for name, path in files.items()}
        # A caller may keep returned sources open after inspect() returns.
        for source in out.values():
            source._temporary_owner = owner
    except BaseException:
        if owner:
            owner.cleanup()
        raise
    info.update(cabinets=cabs, extracted=True)
    return 'pc-iso-cabinets', out, info


def validate_maps(sources, platform, wanted, ctx, hash_files=True):
    """Validate header/content of each wanted map; returns (records, errors)."""
    recs, errors = {}, []
    for name in wanted:
        src = sources.get(name)
        if src is None:
            errors.append(f'{platform}: {name}.map missing')
            continue
        ctx.check()
        try:
            size = src.size()
            blob = src.head(0x800 + 8192)
            info = parse_cache_header(blob[:0x800], size, platform, name,
                                      2 if name == 'ui' else 1, blob[0x800:])
            if hash_files:
                ctx.emit('status', message=f'hashing {platform} {name}.map')
                with src.open() as f:
                    info['sha256'] = sha256_stream(f, size, ctx, name)
            info['where'] = src.where()
            recs[name] = info
        except InstallError as exc:
            errors.append(f'{platform}: {name}.map invalid: {exc}')
    return recs, errors

def validate_bitmap_resources(source, ctx, hash_files=True, resource_kind=1):
    """Check the bounded retail PC bitmap resource index without decoding images."""
    size = source.size()
    if not 16 <= size <= MAX_MAP_BYTES:
        raise InstallError('PC bitmap resource size is outside the supported range')
    header = source.head(16)
    if len(header) != 16:
        raise InstallError('PC bitmap resource header is truncated')
    kind, paths, index, count = struct.unpack('<4I', header)
    if kind != resource_kind or not 0 < count <= 65535 or not 16 <= paths < size or not 16 <= index <= size - count * 12:
        raise InstallError('PC bitmap resource header or index bounds are invalid')
    with source.open() as f:
        base = f.tell()
        f.seek(base + index)
        rows = f.read(count * 12)
        if len(rows) != count * 12:
            raise InstallError('PC bitmap resource index is truncated')
        for i in range(count):
            ctx.check()
            name, length, offset = struct.unpack_from('<3I', rows, i * 12)
            if name >= size - paths or offset > size or length > size - offset:
                raise InstallError('PC bitmap resource entry is outside the file')
            f.seek(base + paths + name)
            text = f.read(min(1024, size - paths - name))
            if not text or not text[0] or b'\0' not in text:
                raise InstallError('PC bitmap resource name is empty or unterminated')
    with source.open() as f:
        digest = sha256_stream(f, size, ctx, 'pc bitmaps.map') if hash_files else None
    return dict(type='bitmap-resources' if resource_kind == 1 else 'sound-resources', count=count,
                stored_size=size, sha256=digest)

def _removable(path):
    if os.name != 'nt':
        return False
    try:
        import ctypes
        drive = os.path.splitdrive(os.path.abspath(path))[0] + '\\'
        return ctypes.windll.kernel32.GetDriveTypeW(drive) == 2  # DRIVE_REMOVABLE
    except Exception:
        return False

def check_output(out, source_paths, allow_existing_empty=True):
    out = Path(os.path.abspath(out))
    require_no_links(out)
    anchor = Path(out.anchor) if out.anchor else None
    if out == anchor:
        raise InstallError('output may not be a drive root')
    for marker in ('Assets/nes', 'Cores', 'EDN8'):
        if anchor and (anchor / marker).exists():
            raise InstallError(f'output drive looks like a Pocket/EverDrive SD card ({marker}); '
                               'this installer never writes SD cards; copy files yourself after checking them')
    if _removable(out):
        raise InstallError('output is on a removable drive; this installer never writes SD cards')
    for s in source_paths:
        if not s:
            continue
        sp = Path(os.path.abspath(s))
        if sp.is_relative_to(out) or (not sp.is_file() and out.is_relative_to(sp)):
            raise InstallError(f'output overlaps a source ({redact(sp)}); choose a separate folder')
    if out.exists():
        if not out.is_dir():
            raise InstallError(f'{redact(out)} exists and is not a folder')
        if any(out.iterdir()):
            raise InstallError(f'{redact(out)} is not empty; refusing to overwrite existing output')
        if not allow_existing_empty:
            raise InstallError(f'{redact(out)} already exists')
    return out
