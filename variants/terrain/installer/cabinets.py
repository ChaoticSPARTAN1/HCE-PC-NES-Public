"""Read selected PC cache files through the Windows Cabinet API.

Original binding to the documented FDI interface. Archive names never become
output paths; the application creates only its fixed cache-name allowlist.
https://learn.microsoft.com/windows/win32/api/fdi/nf-fdi-fdicreate
https://learn.microsoft.com/windows/win32/api/fdi/nf-fdi-fnfdinotify
"""
import ctypes as C
import os
from pathlib import Path
import re
import struct
import time

from . import media

MAX_CABINETS = 64
MAX_MEMORY = 64 << 20
MAX_TOTAL_MEMORY = 256 << 20
WANTED = frozenset((*media.ALL_MAPS, 'ui', 'bitmaps', 'sounds'))


def _member(raw):
    try:
        name = raw.decode('ascii')
    except UnicodeDecodeError:
        # Game cache names are ASCII. Other contents are never extracted.
        return None
    parts = name.replace('\\', '/').split('/')
    if (len(name) > 1024 or any(not part or part in ('.', '..') or part[-1:] in (' ', '.')
        or re.search(r'[\x00-\x1f:<>|?*]', part) for part in parts)):
        raise media.InstallError('Unsafe cabinet member name')
    base = parts[-1].lower()
    return base[:-4] if base.endswith('.map') and base[:-4] in WANTED else None


def _metadata(path):
    """Bound sizes and cache identities before invoking the OS decompressor."""
    size = path.stat().st_size
    with path.open('rb') as stream:
        head = stream.read(36)
        if len(head) != 36 or head[:4] != b'MSCF':
            raise media.InstallError('PC cabinets use an unsupported format; select the installed game folder.')
        reserved1, declared, reserved2, offset, reserved3 = struct.unpack_from('<5I', head, 4)
        minor, major, folders, files, flags, set_id, index = struct.unpack_from('<BB5H', head, 24)
        if (any((reserved1, reserved2, reserved3)) or declared != size or size > 0x7FFFFFFF
            or not 36 <= offset < size or (major, minor) != (1, 3) or flags & ~7
            or not 0 < folders <= 256 or not 0 < files <= 20000):
            raise media.InstallError('Cabinet header or size is outside the supported bounds')
        stream.seek(offset)
        selected, total = {}, 0
        for _ in range(files):
            row = stream.read(16)
            if len(row) != 16:
                raise media.InstallError('Truncated cabinet file index')
            length, _, folder, _, _, attributes = struct.unpack('<II4H', row)
            raw = bytearray()
            while True:
                value = stream.read(1)
                if not value or len(raw) > 1024:
                    raise media.InstallError('Unterminated cabinet file name')
                if value == b'\0':
                    break
                raw.extend(value)
            total += length
            if total > media.MAX_EXTRACT_BYTES or stream.tell() > size:
                raise media.InstallError('Cabinet declared contents exceed the extraction bound')
            name = _member(bytes(raw))
            if name:
                if name in selected or not 16 <= length <= media.MAX_MAP_BYTES or attributes & 0x40:
                    raise media.InstallError('Duplicate, executable or oversized cabinet cache')
                if folder >= folders and folder not in (0xFFFD, 0xFFFE, 0xFFFF):
                    raise media.InstallError('Cabinet cache has an invalid folder index')
                selected[name] = dict(bytes=length, continued=folder >= 0xFFFD,
                                      member=bytes(raw).decode('ascii').lower(), set_id=set_id)
        return dict(index=index, set_id=set_id, files=selected)


def extract(image, workdir, ctx):
    """Copy bounded CAB extents, then decode only the required cache filenames."""
    if os.name != 'nt':
        raise media.InstallError('PC cabinet discs require Windows or the installed game Maps folder.')
    ctx.check()
    work = Path(workdir)
    media.require_no_links(work)
    cab_dir, output = work / 'cabinets', work / 'cabinet-maps'
    cab_dir.mkdir(parents=True)
    output.mkdir()
    entries = [entry for entry in image.files.values() if not entry.is_dir and entry.path.lower().endswith('.cab')]
    if not 0 < len(entries) <= MAX_CABINETS:
        raise media.InstallError('PC ISO has no supported cabinet set; select the installed game folder.')
    cabinets, metadata, expected = {}, {}, {}
    total = 0
    for entry in entries:
        ctx.check()
        name = entry.path.replace('\\', '/').split('/')[-1]
        if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9 _.()-]{0,100}\.cab', name, re.I) or name.lower() in cabinets:
            raise media.InstallError('Ambiguous or unsafe cabinet filename')
        total += entry.size
        if total > media.MAX_EXTRACT_BYTES:
            raise media.InstallError('PC cabinet set exceeds its size bound')
        dest = cab_dir / name
        with image.path.open('rb') as src, dest.open('xb') as writer:
            src.seek(entry.offset)
            left = entry.size
            while left:
                ctx.check()
                block = src.read(min(left, 1 << 20))
                if not block:
                    raise media.InstallError('Truncated cabinet image extent')
                writer.write(block)
                left -= len(block)
        info = _metadata(dest)
        cabinets[name.lower()] = dest
        metadata[name.lower()] = info
        for key, record in info['files'].items():
            previous = expected.get(key)
            if previous and not (previous['continued'] and record['continued']
                and previous['member'] == record['member'] and previous['set_id'] == record['set_id']
                and previous['bytes'] == record['bytes']):
                raise media.InstallError('Multiple cabinet files provide the same cache name')
            expected[key] = record
    if not expected:
        raise media.InstallError('PC cabinets contain no supported game caches')
    ctx.emit('status', message='Reading PC cabinet caches without running disc programs.')
    decoder = _Decoder(cabinets, expected, output, ctx)
    for name in sorted(cabinets, key=lambda key: (metadata[key]['set_id'], metadata[key]['index'], key)):
        decoder.copy(name)
    if set(decoder.completed) != set(expected):
        raise media.InstallError('PC cabinet set did not produce all declared caches')
    return decoder.completed


class _Error(C.Structure):
    _fields_ = [('operation', C.c_int), ('kind', C.c_int), ('error', C.c_int)]


class _Notification(C.Structure):
    _fields_ = [('cb', C.c_int32), ('psz1', C.c_char_p), ('psz2', C.c_char_p),
                ('psz3', C.c_char_p), ('user', C.c_void_p), ('handle', C.c_ssize_t),
                ('date', C.c_ushort), ('time', C.c_ushort), ('attributes', C.c_ushort),
                ('set_id', C.c_ushort), ('cabinet', C.c_ushort), ('folder', C.c_ushort), ('error', C.c_int)]


class _Decoder:
    def __init__(self, cabinets, expected, output, ctx):
        self.cabinets, self.expected, self.output, self.ctx = cabinets, expected, output, ctx
        self.memory, self.handles, self.completed = {}, {}, {}
        self.failure = None
        self.started = time.monotonic()
        # LOAD_LIBRARY_SEARCH_SYSTEM32 prevents a game folder from supplying a DLL.
        self.dll = C.CDLL('cabinet.dll', winmode=0x800)
        alloc = C.CFUNCTYPE(C.c_void_p, C.c_ulong)
        free = C.CFUNCTYPE(None, C.c_void_p)
        open_ = C.CFUNCTYPE(C.c_ssize_t, C.c_char_p, C.c_int, C.c_int)
        io = C.CFUNCTYPE(C.c_uint, C.c_ssize_t, C.c_void_p, C.c_uint)
        close = C.CFUNCTYPE(C.c_int, C.c_ssize_t)
        seek = C.CFUNCTYPE(C.c_int32, C.c_ssize_t, C.c_int32, C.c_int)
        notify = C.CFUNCTYPE(C.c_ssize_t, C.c_int, C.POINTER(_Notification))
        self.callbacks = [alloc(self._guard(self._alloc, None)), free(self._guard(self._free, None)),
            open_(self._guard(self._open, -1)), io(self._guard(self._read, 0xFFFFFFFF)),
            io(self._guard(self._write, 0xFFFFFFFF)), close(self._guard(self._close, -1)),
            seek(self._guard(self._seek, -1))]
        self.notify = notify(self._guard(self._notify, -1))
        self.dll.FDICreate.argtypes = [alloc, free, open_, io, io, close, seek, C.c_int, C.POINTER(_Error)]
        self.dll.FDICreate.restype = C.c_void_p
        self.dll.FDICopy.argtypes = [C.c_void_p, C.c_char_p, C.c_char_p, C.c_int, notify, C.c_void_p, C.c_void_p]
        self.dll.FDICopy.restype = C.c_int
        self.dll.FDIDestroy.argtypes = [C.c_void_p]
        self.dll.FDIDestroy.restype = C.c_int

    def _check(self):
        self.ctx.check()
        if self.failure:
            raise self.failure
        if time.monotonic() - self.started > 1800:
            raise media.InstallError('Cabinet decoding exceeded its time bound')

    def _guard(self, function, failure):
        def callback(*args):
            try:
                return function(*args)
            except Exception as exc:
                self.failure = self.failure or exc
                return failure
        return callback

    def _alloc(self, size):
        self._check()
        if size > MAX_MEMORY or sum(C.sizeof(buffer) for buffer in self.memory.values()) + size > MAX_TOTAL_MEMORY:
            raise media.InstallError('Cabinet decoder exceeded its memory bound')
        buffer = C.create_string_buffer(size)
        pointer = C.addressof(buffer)
        self.memory[pointer] = buffer
        return pointer

    def _free(self, pointer):
        self.memory.pop(pointer, None)

    def _open(self, raw, flags, mode):
        self._check()
        name = raw.decode('ascii').replace('\\', '/')
        if '/' in name or name.lower() not in self.cabinets or len(self.handles) >= 64:
            raise media.InstallError('Cabinet decoder requested an unapproved input')
        path = self.cabinets[name.lower()]
        media.require_no_links(path)
        handle = os.open(path, os.O_RDONLY | os.O_BINARY)
        self.handles[handle] = dict(kind='input', size=path.stat().st_size)
        return handle

    def _read(self, handle, pointer, length):
        self._check()
        record = self.handles[handle]
        if record['kind'] != 'input' or length > 1 << 20:
            raise media.InstallError('Invalid cabinet read')
        data = os.read(handle, length)
        C.memmove(pointer, data, len(data))
        return len(data)

    def _write(self, handle, pointer, length):
        self._check()
        record = self.handles[handle]
        if record['kind'] != 'output' or length > 1 << 20 or record['written'] + length > record['size']:
            raise media.InstallError('Cabinet output exceeds its declared size')
        data = C.string_at(pointer, length)
        count = os.write(handle, data)
        record['written'] += count
        return count

    def _close(self, handle):
        os.close(handle)
        self.handles.pop(handle)
        return 0

    def _seek(self, handle, distance, origin):
        self._check()
        record = self.handles[handle]
        if record['kind'] != 'input' or origin not in (0, 1, 2):
            raise media.InstallError('Invalid cabinet seek')
        current = os.lseek(handle, 0, os.SEEK_CUR)
        target = distance + (0 if origin == 0 else current if origin == 1 else record['size'])
        if not 0 <= target <= record['size']:
            raise media.InstallError('Cabinet seek exceeds its input')
        return os.lseek(handle, target, os.SEEK_SET)

    def _notify(self, kind, pointer):
        self._check()
        info = pointer.contents
        if kind == 2:  # fdintCOPY_FILE
            name = _member(info.psz1 or b'')
            if not name or name in self.completed:
                return 0
            expected = self.expected.get(name)
            if not expected or info.cb != expected['bytes'] or info.attributes & 0x40:
                raise media.InstallError('Cabinet cache metadata changed during decoding')
            path = self.output / (name + '.map')
            media.require_no_links(path)
            handle = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_BINARY, 0o600)
            self.handles[handle] = dict(kind='output', size=info.cb, written=0, name=name, path=path)
            return handle
        if kind == 3:  # fdintCLOSE_FILE_INFO: never honor the execute-after-copy flag.
            record = self.handles[info.handle]
            self._close(info.handle)
            if record['kind'] != 'output' or record['written'] != record['size'] or info.cb:
                raise media.InstallError('Incomplete or executable cabinet output')
            self.completed[record['name']] = record['path']
            return 1
        if kind == 4:  # fdintNEXT_CABINET
            name = (info.psz1 or b'').decode('ascii').lower()
            if info.error or name not in self.cabinets:
                raise media.InstallError('Cabinet set requests a missing or unapproved volume')
        return 0

    def copy(self, name):
        self._check()
        error = _Error()
        handle = self.dll.FDICreate(*self.callbacks, -1, C.byref(error))
        try:
            if not handle or not self.dll.FDICopy(handle, name.encode('ascii'), b'', 0, self.notify, None, None):
                raise self.failure or media.InstallError(f'Cabinet decoding failed (code {error.operation}).')
        finally:
            if handle:
                self.dll.FDIDestroy(handle)
            for file in list(self.handles):
                self._close(file)
            self.memory.clear()
