"""Extract multiplayer layout data (collision BSP + netgame placements) from
Halo CE Xbox caches into a private, data-only JSON cache per map.

Output: private/map-extract/<cache>.json (retail-derived; never publish).
Legacy pickle caches are ignored. Source content hashes invalidate stale data.
"""

import json
import hashlib
import struct
from pathlib import Path

import numpy as np

from map_cache import (XboxMap, SCNR_PLAYER_STARTS, SCNR_NETGAME_FLAGS, SCNR_NETGAME_EQUIP,
                        SIZE_START, SIZE_FLAG, SIZE_EQUIP, ITMC_PERMUTATIONS, ITMC_DEFAULT_SPAWN,
                        SBSP_COLLISION_MATERIALS, SBSP_COLLISION_BSP, SBSP_WORLD_BOUNDS,
                        COLL_PLANES, COLL_SURFACES, COLL_EDGES, COLL_VERTICES, MATERIAL_TYPES,
                       SCNR_SCENERY, SCNR_SCENERY_PALETTE, OBJ_BOUNDING_RADIUS, OBJ_COLLISION_MODEL)

EXTRACT_VERSION = 4


def _table(xmap, address, fmt, limit=200000):
    size = struct.calcsize(fmt)
    count, pointer = struct.unpack('<iI', xmap.read(address, 8))
    if not 0 <= count <= limit:
        raise ValueError('collision table count out of bounds')
    raw = xmap.read(pointer, count * size) if count else b''
    return list(struct.iter_unpack(fmt, raw))


def polygons(surfaces, edges):
    """Walk the winged-edge lists into vertex index loops (one per surface)."""
    out = []
    for index, (_, first, _, _, _) in enumerate(surfaces):
        edge = first
        loop = []
        for _ in range(256):
            a, b, fwd, rev, left, right = edges[edge]
            if left == index:
                loop.append(a)
                edge = fwd
            elif right == index:
                loop.append(b)
                edge = rev
            else:
                raise ValueError('collision polygon/edge ownership mismatch')
            if edge == first:
                break
        else:
            raise ValueError('collision polygon does not close')
        out.append(loop)
    return out


def extract(path):
    xmap = XboxMap(path)
    if xmap.version != 5 or xmap.map_type != 1:
        raise ValueError(f'{path}: expected Xbox v5 multiplayer cache')
    scn = xmap.scenario.address
    spawns = []
    for a in xmap.block(scn + SCNR_PLAYER_STARTS, SIZE_START, 512):
        x, y, z, facing, team, bsp, t0, t1, t2, t3 = struct.unpack('<4fhh4h', xmap.read(a, 28))
        spawns.append(dict(pos=(x, y, z), facing=facing, team=team, bsp=bsp, types=(t0, t1, t2, t3)))
    flags = []
    for a in xmap.block(scn + SCNR_NETGAME_FLAGS, SIZE_FLAG, 512):
        x, y, z, facing, kind, usage = struct.unpack('<4fhh', xmap.read(a, 20))
        flags.append(dict(pos=(x, y, z), facing=facing, type=kind, usage=usage))
    equipment = []
    for a in xmap.block(scn + SCNR_NETGAME_EQUIP, SIZE_EQUIP, 512):
        flag_bits, t0, t1, t2, t3, team, spawn_time = struct.unpack('<I4hhh', xmap.read(a, 16))
        x, y, z, facing = struct.unpack('<4f', xmap.read(a + 0x40, 16))
        itmc = xmap.dependency(a + 0x50)
        items, default_time = [], 0
        if itmc is not None:
            if itmc.group_name != 'itmc':
                raise ValueError('netgame equipment does not reference an item collection')
            default_time = struct.unpack('<h', xmap.read(itmc.address + ITMC_DEFAULT_SPAWN, 2))[0]
            for p in xmap.block(itmc.address + ITMC_PERMUTATIONS, 84, 64):
                weight = struct.unpack('<f', xmap.read(p + 0x20, 4))[0]
                item = xmap.dependency(p + 0x24)
                items.append((weight, item.group_name if item else '', item.name if item else ''))
        equipment.append(dict(pos=(x, y, z), facing=facing, team=team, spawn_time=spawn_time,
                              types=(t0, t1, t2, t3), collection=itmc.name if itmc else '',
                              default_time=default_time, items=items))
    palette = []
    for a in xmap.block(scn + SCNR_SCENERY_PALETTE, 48, 1024):
        t = xmap.dependency(a)
        if t is None:
            palette.append(('', 0.0, False))
            continue
        radius = struct.unpack('<f', xmap.read(t.address + OBJ_BOUNDING_RADIUS, 4))[0]
        palette.append((t.name, radius, xmap.dependency(t.address + OBJ_COLLISION_MODEL) is not None))
    scenery = []
    for a in xmap.block(scn + SCNR_SCENERY, 72, 8192):
        kind, _name, not_placed = struct.unpack('<hhH', xmap.read(a, 6))
        x, y, z, yaw = struct.unpack('<4f', xmap.read(a + 8, 16))
        if 0 <= kind < len(palette):
            nm, radius, coll = palette[kind]
            scenery.append(dict(pos=(x, y, z), yaw=yaw, name=nm, radius=radius, collision=coll,
                                not_placed=not_placed))
    bsp_tag, sbsp, bsp_count = xmap.load_bsp(0)
    bounds = struct.unpack('<6f', xmap.read(sbsp + SBSP_WORLD_BOUNDS, 24))
    materials = []
    for a in xmap.block(sbsp + SBSP_COLLISION_MATERIALS, 20, 4096):
        shader = xmap.dependency(a)
        mtype = struct.unpack('<h', xmap.read(a + 0x12, 2))[0]
        materials.append((shader.name if shader else '', MATERIAL_TYPES[mtype] if 0 <= mtype < len(MATERIAL_TYPES) else '?'))
    coll = xmap.block(sbsp + SBSP_COLLISION_BSP, 96, 1)
    if len(coll) != 1:
        raise ValueError('expected one collision BSP')
    c = coll[0]
    planes = np.array(_table(xmap, c + COLL_PLANES, '<4f'), dtype=np.float64).reshape(-1, 4)
    surfaces = _table(xmap, c + COLL_SURFACES, '<iiBbh')
    edges = _table(xmap, c + COLL_EDGES, '<6i')
    vertices = np.array([v[:3] for v in _table(xmap, c + COLL_VERTICES, '<3fi')], dtype=np.float64)
    loops = polygons(surfaces, edges)
    surf = np.array([(s[0], s[2], s[4]) for s in surfaces], dtype=np.int64)  # plane designator, flags, material
    return dict(version=EXTRACT_VERSION, cache=xmap.name, build=xmap.build, bsp_tag=bsp_tag.name if bsp_tag else '',
                bsp_count=bsp_count, bounds=bounds, materials=materials, planes=planes, surfaces=surf,
                loops=loops, vertices=vertices, spawns=spawns, flags=flags, equipment=equipment,
                scenery=scenery)


def load(path, cache_dir):
    path = Path(path)
    cache_dir.mkdir(parents=True, exist_ok=True)
    st = path.stat()
    with path.open('rb') as source:
        digest = hashlib.file_digest(source, 'sha256').hexdigest()
    key = dict(size=st.st_size, sha256=digest)
    out = cache_dir / (path.stem + '.json')
    if out.is_symlink():
        raise ValueError('map cache must not be a link')
    if out.exists() and out.stat().st_size <= 64 << 20:
        try:
            data = json.loads(out.read_text(encoding='utf-8'))
            if data.get('version') == EXTRACT_VERSION and data.get('source_key') == key:
                for field, dtype in [('planes', np.float64), ('surfaces', np.int64), ('vertices', np.float64)]:
                    data[field] = np.array(data[field], dtype=dtype)
                return data
        except Exception:
            pass
    data = extract(path)
    data['source_key'] = key
    plain = {k: v.tolist() if isinstance(v, np.ndarray) else v for k, v in data.items()}
    out.write_text(json.dumps(plain, allow_nan=False, separators=(',', ':')), encoding='utf-8')
    return data
