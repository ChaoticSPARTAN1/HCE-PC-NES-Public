"""Synthetic, asset-free disc fixtures adapted from the SNES setup tests."""
import struct
import zlib
from pathlib import Path
from . import media


def cabinet(files, compressed=False):
    """Small original MS-CAB fixture, with optional independent MSZIP blocks."""
    rows, contents = bytearray(), bytearray()
    for name, data in files.items():
        rows.extend(struct.pack('<II4H', len(data), len(contents), 0, 0, 0, 0x20))
        rows.extend(name.encode('ascii') + b'\0')
        contents.extend(data)
    blocks, count = bytearray(), 0
    for offset in range(0, len(contents), 32768):
        raw = contents[offset:offset + 32768]
        if compressed:
            compressor = zlib.compressobj(wbits=-15)
            packed = b'CK' + compressor.compress(raw) + compressor.flush()
        else:
            packed = raw
        blocks.extend(struct.pack('<IHH', 0, len(packed), len(raw)) + packed)
        count += 1
    start = 44 + len(rows)
    header = struct.pack('<4s5IBB5H', b'MSCF', 0, start + len(blocks), 0, 44, 0,
                         3, 1, 1, len(files), 0, 123, 0)
    return header + struct.pack('<IHH', start, count, int(compressed)) + rows + blocks

def cache(name, platform, map_type=1, version=None):
    version = version or media.CACHE_VERSION[platform]
    body = (name.encode() * 4000)[:60000]
    payload = zlib.compress(body) if platform == 'xbox' else body
    file_size = 0x800 + len(body)
    head = bytearray(0x800)
    head[:4] = b'daeh'
    struct.pack_into('<IIIII', head, 4, version, file_size, 0, 0x800, 1000)
    head[0x20:0x20 + len(name)] = name.encode()
    build = {'xbox': '01.10.12.2276', 'pc': '01.00.00.0564', 'mcc': '01.03.43.0000'}[platform]
    head[0x40:0x40 + len(build)] = build.encode()
    struct.pack_into('<I', head, 0x60, map_type)
    head[0x7FC:0x800] = b'toof'
    return bytes(head) + payload

def make_xiso(path, maps, xbe=True):
    """Trimmed XISO: volume descriptor at 0x10000, root dir, maps dir, files."""
    S = 2048
    def table(entries):  # entries: (name, sector, size, attrs); chained via right child
        out = bytearray()
        offs = []
        for name, sec, size, attrs in entries:
            offs.append(len(out))
            rec = struct.pack('<HHIIBB', 0, 0, sec, size, attrs, len(name)) + name.encode()
            out += rec + b'\xff' * (-len(rec) % 4)
        for i, o in enumerate(offs[:-1]):
            struct.pack_into('<H', out, o + 2, offs[i + 1] // 4)
        return bytes(out) + b'\xff' * (-len(out) % S)
    next_sec = 40
    blobs = []
    file_entries = []
    for name, data in maps.items():
        file_entries.append((name, next_sec, len(data), 0x20))
        blobs.append((next_sec, data))
        next_sec += -(-len(data) // S)
    maps_tbl = table(file_entries)
    root_entries = [('maps', 34, len(maps_tbl), 0x10)]
    if xbe:
        x = b'XBEH' + bytes(1000)
        root_entries.append(('default.xbe', next_sec, len(x), 0x20))
        blobs.append((next_sec, x))
        next_sec += 1
    root_tbl = table(root_entries)
    img = bytearray(next_sec * S + S)
    vd = bytearray(S)
    vd[:20] = media.XDVDFS_MAGIC
    struct.pack_into('<II', vd, 20, 33, len(root_tbl))
    vd[0x7EC:0x800] = media.XDVDFS_MAGIC
    img[0x10000:0x10800] = vd
    img[33 * S:33 * S + len(root_tbl)] = root_tbl
    img[34 * S:34 * S + len(maps_tbl)] = maps_tbl
    for sec, data in blobs:
        img[sec * S:sec * S + len(data)] = data
    Path(path).write_bytes(img)

def make_iso9660(path, files):
    """Minimal primary-volume ISO: root -> MAPS/ (or root files when the key has no '/')."""
    S = 2048
    def rec(name, lba, size, is_dir):
        n = name if isinstance(name, bytes) else name.encode()
        r = struct.pack('<BBII', 0, 0, lba, 0) + struct.pack('>I', lba)[:0]
        body = bytearray(33 + len(n) + (len(n) + 1) % 2)
        body[2:6] = struct.pack('<I', lba)
        body[10:14] = struct.pack('<I', size)
        body[25] = 2 if is_dir else 0
        body[32] = len(n)
        body[33:33 + len(n)] = n
        body[0] = len(body)
        return bytes(body)
    sub = {k.split('/')[1]: v for k, v in files.items() if '/' in k}
    top = {k: v for k, v in files.items() if '/' not in k}
    next_lba, blobs = 21, []
    def place(data):
        nonlocal next_lba
        lba = next_lba
        blobs.append((lba, data))
        next_lba += -(-len(data) // S)
        return lba
    maps_dir = rec(b'\0', 19, S, True) + rec(b'\1', 18, S, True) + b''.join(
        rec(n.upper() + ';1', place(d), len(d), False) for n, d in sub.items())
    root = rec(b'\0', 18, S, True) + rec(b'\1', 18, S, True) + (rec('MAPS', 19, S, True) if sub else b'') + b''.join(
        rec(n.upper() + ';1', place(d), len(d), False) for n, d in top.items())
    img = bytearray(next_lba * S + S)
    pvd = bytearray(S)
    pvd[0], pvd[1:6], pvd[6] = 1, b'CD001', 1
    struct.pack_into('<H', pvd, 128, S)
    pvd[156:156 + 34] = rec(b'\0', 18, S, True)
    img[16 * S:17 * S] = pvd
    img[17 * S:17 * S + 6] = b'\xffCD001'
    img[18 * S:18 * S + len(root)] = root
    img[19 * S:19 * S + len(maps_dir)] = maps_dir
    for lba, data in blobs:
        img[lba * S:lba * S + len(data)] = data
    Path(path).write_bytes(img)
