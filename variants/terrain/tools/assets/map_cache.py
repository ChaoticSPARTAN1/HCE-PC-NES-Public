"""Read-only access to Halo CE Xbox (cache v5) multiplayer maps.

Provenance:
- `read_xbox_map` and `XboxMap` are copied (trimmed) from
  Halo64-PC-Expansion/upstream-20261016-v030/main-45a76cd/tools/n64/xboxmap.py
  (CC0, see that repository's LICENSE.md; sha256 2c45a927...717def). The
  bounded zlib inflation and header checks are unchanged.
- Tag field offsets below were computed once with that repository's
  tagdefs.py over Invader's HEK tag definitions
  (Halo64/dependencies/invader/src/tag/hek/definition) and are hard-coded so
  this tool has no run-time dependency on either.

Nothing here writes to the input files. Run Python with -I when reading
retail caches.
"""

import os
import re
import struct
import zlib
from pathlib import Path

TAG_BASE = 0x803A6000
MAX_MAP_BYTES = 512 << 20
MAX_MAP_FILE_BYTES = MAX_MAP_BYTES + (1 << 20) + 4096
_MAP_CHUNK = 1 << 20

# ---- tag layouts (byte offsets, Invader definitions) ----
SCNR_PLAYER_STARTS = 0x354      # ScenarioPlayerStartingLocation, 52 bytes
SCNR_NETGAME_FLAGS = 0x378      # ScenarioNetgameFlags, 148 bytes
SCNR_NETGAME_EQUIP = 0x384      # ScenarioNetgameEquipment, 144 bytes
SCNR_STRUCTURE_BSPS = 0x5A4     # ScenarioBSP, 32 bytes
SCNR_SCENERY = 0x210            # ScenarioScenery, 72 bytes: type idx +0, position +8, yaw +0x14
SCNR_SCENERY_PALETTE = 0x21C    # 48 bytes: scenery dep +0
OBJ_BOUNDING_RADIUS = 0x4       # object: float
OBJ_COLLISION_MODEL = 0x70      # object: collision model dep
SIZE_START, SIZE_FLAG, SIZE_EQUIP, SIZE_SBSP_REF = 52, 148, 144, 32
ITMC_PERMUTATIONS = 0x0         # ItemCollectionPermutation, 84 bytes; item dep at +0x24
ITMC_DEFAULT_SPAWN = 0xC        # int16 seconds
SBSP_COLLISION_MATERIALS = 0xA4  # 20 bytes: shader dep +0, material type int16 +0x12
SBSP_COLLISION_BSP = 0xB0       # ModelCollisionGeometryBSP, 96 bytes
SBSP_WORLD_BOUNDS = 0xC8        # 6 floats
COLL_PLANES, COLL_SURFACES, COLL_EDGES, COLL_VERTICES = 0x0C, 0x3C, 0x48, 0x54

FLAG_TYPES = ['ctf flag', 'ctf vehicle', 'oddball ball spawn', 'race track', 'race vehicle',
              'vegas bank', 'teleport from', 'teleport to', 'hill flag']
MATERIAL_TYPES = ['dirt', 'sand', 'stone', 'snow', 'wood', 'metal hollow', 'metal thin', 'metal thick',
                  'rubber', 'glass', 'force field', 'grunt', 'hunter armor', 'hunter skin', 'elite',
                  'jackal', 'jackal energy shield', 'engineer skin', 'engineer force field',
                  'flood combat form', 'flood carrier form', 'cyborg armor', 'cyborg energy shield',
                  'human armor', 'human skin', 'sentinel', 'monitor', 'plastic', 'water', 'leaves',
                  'elite energy shield', 'ice', 'hunter shield']


def read_xbox_map(path):
    """Read one v5 cache with bounded inflation and exact stream/padding checks."""
    with Path(path).open('rb') as stream:
        before = os.fstat(stream.fileno())
        if not 2048 < before.st_size <= MAX_MAP_FILE_BYTES:
            raise ValueError('Xbox cache compressed size exceeds supported bounds')
        header = stream.read(2048)
        if len(header) != 2048 or header[:4] != b'daeh' or header[-4:] != b'toof':
            raise ValueError('Invalid Xbox cache header/footer')
        version, declared, padding, tag_offset, tag_size = struct.unpack_from('<5I', header, 4)
        if version != 5:
            raise ValueError('Expected Xbox cache version 5')
        if (not 2048 < declared <= MAX_MAP_BYTES or padding > 4095 or
                tag_offset < 2048 or tag_size < 36 or tag_offset + tag_size > declared):
            raise ValueError('Invalid Xbox cache declared size, padding or tag bounds')
        raw_name = header[0x20:0x40]
        name = raw_name.split(b'\0', 1)[0]
        if b'\0' not in raw_name or not re.fullmatch(rb'[A-Za-z0-9][A-Za-z0-9_-]{0,30}', name):
            raise ValueError('Unsafe or unterminated Xbox cache name')
        decompressor = zlib.decompressobj()
        data = bytearray(header)
        remaining = before.st_size - len(header)
        trailing = 0
        try:
            while remaining:
                block = stream.read(min(_MAP_CHUNK, remaining))
                if not block:
                    raise ValueError('Truncated Xbox compressed stream')
                remaining -= len(block)
                if not decompressor.eof:
                    while block:
                        chunk = decompressor.decompress(block, min(_MAP_CHUNK, declared - len(data) + 1))
                        if len(data) + len(chunk) > declared:
                            raise ValueError('Xbox cache exceeds its declared decompressed size')
                        data.extend(chunk)
                        if decompressor.eof:
                            block = decompressor.unused_data
                            break
                        block = decompressor.unconsumed_tail
                if decompressor.eof:
                    trailing += len(block)
                    if trailing > padding or any(block):
                        raise ValueError('Invalid Xbox cache trailing padding')
        except zlib.error as error:
            raise ValueError('Invalid Xbox compressed stream') from error
        if not decompressor.eof or len(data) != declared or trailing != padding:
            raise ValueError('Incomplete Xbox stream or inconsistent length/padding')
    tag_header = data[tag_offset:tag_offset + 36]
    address, scenario, _, count = struct.unpack_from('<4I', tag_header)
    relative = address - TAG_BASE
    if (tag_header[32:] != b'sgat' or not 0 < count <= 65535 or relative < 36 or
            relative + count * 32 > tag_size or (scenario & 0xffff) >= count):
        raise ValueError('Invalid Xbox tag table bounds')
    return bytes(data)


class Tag:
    __slots__ = ('index', 'datum', 'group', 'name', 'address')

    @property
    def group_name(self):
        return self.group.to_bytes(4, 'big').decode('latin-1')


class XboxMap:
    def __init__(self, path):
        self.path = Path(path)
        self.data = read_xbox_map(self.path)
        (_, self.version, _, _, self.tag_data_offset, self.tag_data_size) = struct.unpack_from('<4sIIIII', self.data, 0)
        self.name = self.data[0x20:0x40].split(b'\0')[0].decode()
        self.build = self.data[0x40:0x60].split(b'\0')[0].decode()
        self.map_type = struct.unpack_from('<H', self.data, 0x60)[0]
        self.tag_data = self.data[self.tag_data_offset:self.tag_data_offset + self.tag_data_size]
        instances, scenario_datum, _, count = struct.unpack_from('<IiIi', self.tag_data, 0)
        self.regions = [(TAG_BASE, self.tag_data)]
        self.tags = []
        for i in range(count):
            o = instances - TAG_BASE + i * 32
            group, _, _, datum, name, address, _, _ = struct.unpack_from('<IIIiIIII', self.tag_data, o)
            t = Tag()
            t.index, t.datum, t.group, t.address = i, datum, group, address
            t.name = self.cstring(name)
            self.tags.append(t)
        self.scenario = self.tags[scenario_datum & 0xFFFF]

    def region(self, address):
        for base, data in self.regions:
            if base <= address < base + len(data):
                return base, data
        raise KeyError(f'address {address:#x} is outside the loaded data')

    def read(self, address, size):
        base, data = self.region(address)
        o = address - base
        if o + size > len(data):
            raise KeyError(f'{address:#x}+{size:#x} runs past its region')
        return data[o:o + size]

    def cstring(self, address):
        base, data = self.region(address)
        o = address - base
        return data[o:data.index(b'\0', o)].decode('latin-1')

    def tag(self, datum):
        if datum in (0xFFFFFFFF, -1):
            return None
        return self.tags[datum & 0xFFFF]

    def block(self, address, size, limit=65535):
        count, pointer = struct.unpack('<iI', self.read(address, 8))
        if not 0 <= count <= limit:
            raise ValueError('block count out of bounds')
        return [pointer + i * size for i in range(count)]

    def dependency(self, address):
        return self.tag(struct.unpack('<I', self.read(address + 12, 4))[0])

    def load_bsp(self, index=0):
        refs = self.block(self.scenario.address + SCNR_STRUCTURE_BSPS, SIZE_SBSP_REF, 32)
        file_offset, file_size, base, _ = struct.unpack('<iiII', self.read(refs[index], 16))
        if not 0 < file_offset < file_offset + file_size <= len(self.data):
            raise ValueError('BSP outside cache')
        blob = self.data[file_offset:file_offset + file_size]
        self.regions.append((base, blob))
        tag = self.dependency(refs[index] + 0x10)
        return tag, struct.unpack_from('<I', blob, 0)[0], len(refs)
