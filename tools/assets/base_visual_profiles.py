"""Map-specific source structure selection and capture dimensions.

Profiles select original building triangles. Capture pivots, footprints and team
identity come from that map's source data; layouts are never generated boxes.
Adding a map requires reviewing its material/ownership recipe explicitly.
"""
from pathlib import Path
import hashlib
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
from visual_source import ROOT
from build_map_visuals import base_parts
import map_extract
import numpy as np

PROFILES = {
    'bloodgulch': dict(version=1, selection='local_structure', pivot='flag',
        span=16., distances=(8, 12, 24), minimum_distance=6., depth_fraction_bits=4,
        eye_world_z=-.275985+.9, palette_pair=(16, 45), clip_policy='legacy'),
    'beavercreek': dict(version=2, selection='connected_structure', pivot='mesh_bounds',
        span=32., width=96, height=48, samples=4, tone_version=3,
        distances=(14, 24, 40), minimum_distance=12., depth_fraction_bits=3,
        eye_height=.9, palette_pair=(16, 45), clip_policy='reject',
        materials=('metal', 'beavercreek ladder', 'bright blue beaver',
                   'bright yellow beaver', 'light bright overhead prisoner', 'greenlight')),
}


# Reviewed source-space relationship, not a request to mirror/copy any pixels.
# Blood Gulch is a half-turn (orientation-preserving), not an X screen flip.
# Its flag markers/pivots are slightly off the geometric symmetry centres.
LAYOUT_RELATIONSHIPS = {
    'bloodgulch': dict(symmetric_geometry=True,
        linear=[[-1.,0.,0.],[0.,-1.,0.],[0.,0.,1.]],
        translation=[135.67621994018555,-238.63236236572266,0.],
        vertex_tolerance=.006, direction_rule='red=(blue+angles/2)%angles',
        note='Half-turn layout with small source vertex deviations (7/392 exceed .001; max .005814 using rounded source vertices). Preserve these, UV/lightmap differences and flag-pivot offsets, not identical pixels.'),
    'beavercreek': dict(symmetric_geometry=None, symmetry_status='unverified',
        linear=None, translation=None, direction_rule='independent world-space directions pending paired-surface qualification',
        note='Independent source assemblies retained. Unequal triangle/vertex counts can reflect BSP tessellation, not physical asymmetry; qualify corresponding surfaces/silhouette/depth before selecting a mirror transform.'),
}


def layout_relationship(map_name,structures):
    """Record a common source-space contract for future Classic/Terrain use.

    This candidate does not change either ROM. In particular, never move a flag
    pivot onto an inferred symmetry centre to make two billboards look alike.
    """
    relation=dict(LAYOUT_RELATIONSHIPS[map_name])
    if relation['symmetric_geometry']:
        blue,red=structures
        matrix=np.array(relation['linear']);shift=np.array(relation['translation'])
        relation['anchor_residual']=(red['anchor']-(matrix@blue['anchor']+shift)).tolist()
        relation['pivot_residual']=(red['centre']-(matrix@blue['centre']+shift)).tolist()
    return relation


def connected_structure(parts):
    """Keep the building assembly; detached cliff ladders remain map landmarks.

    Weld source positions across material boundaries only for connectivity. The
    selected triangles and all original vertex/material data remain unchanged.
    """
    faces, parents, vertices = [], [], {}

    def root(index):
        while parents[index] != index:
            parents[index] = parents[parents[index]]
            index = parents[index]
        return index

    for part_index, part in enumerate(parts):
        for triangle_index, triangle in enumerate(part['tris']):
            index = len(faces)
            faces.append((part_index, triangle_index))
            parents.append(index)
            for position in part['xyz'][triangle]:
                key = tuple(np.round(position, 4))
                if key in vertices:
                    parents[root(index)] = root(vertices[key])
                vertices[key] = index
    groups = {}
    for index, face in enumerate(faces):
        groups.setdefault(root(index), []).append(face)
    ordered = sorted(groups.values(), key=len, reverse=True)
    if not ordered or len(ordered[0]) < 500 or (len(ordered) > 1 and len(ordered[1]) > 20):
        raise ValueError('source building component recipe needs review')
    chosen = {}
    for part_index, triangle_index in ordered[0]:
        chosen.setdefault(part_index, []).append(triangle_index)
    return [dict(part, tris=part['tris'][chosen[index]])
            for index, part in enumerate(parts) if index in chosen]


def source_structures(scene):
    """Return distinct reviewed structure recipes in blue/red frame order."""
    if scene.name not in PROFILES:
        raise ValueError('source structure profile needs review for '+scene.name)
    profile = PROFILES[scene.name]
    width, height = profile.get('width', 48), profile.get('height', 24)
    if (type(width) is not int or type(height) is not int
            or width <= 0 or height <= 0 or width % 4):
        raise ValueError('invalid structure capture resolution')
    # Span is horizontal. Match the capture projection's aspect ratio rather
    # than assuming every map uses Blood Gulch's 48x24 (2:1) frame.
    half_height = profile['span'] * height / (2 * width)
    layout = map_extract.load(scene.ctx.path, ROOT/'private/map-extract')
    placements = [i for i in scene.landmarks if 'flag_base' in i['source_tag']
                  and not i['not_placed_flags'] & 1]
    anchors = []
    for team, usage in (('blue', 1), ('red', 0)):
        flags = [f for f in layout['flags'] if f['type'] == 0 and f['usage'] == usage]
        if len(flags) != 1 or not placements:
            raise ValueError('source team structure anchor is ambiguous: '+team)
        flag = np.array(flags[0]['pos'])
        distances = [np.linalg.norm(np.array(i['position'])[:2]-flag[:2]) for i in placements]
        index = int(np.argmin(distances))
        if distances[index] > .25:
            raise ValueError('flag marker and team objective disagree: '+team)
        item = placements[index]
        if any(item['id'] == a[1]['id'] for a in anchors):
            raise ValueError('teams share a source structure marker')
        anchors.append((team, item, np.array(item['position'])))
    centres = np.array([a[2] for a in anchors])
    structures = []
    for owner, (team, item, anchor) in enumerate(anchors):
        if profile['selection'] == 'local_structure':
            parts = base_parts(scene, anchor)
        else:
            parts = []
            for part in scene.parts:
                name = part['material']['name'].lower()
                if not any(token in name for token in profile['materials']):
                    continue
                triangles = part['xyz'][part['tris']]
                distances = np.linalg.norm(triangles.mean(1)[:, None, :2]-centres[None, :, :2], axis=2)
                keep = distances.argmin(1) == owner
                if keep.any():
                    parts.append(dict(part, tris=part['tris'][keep]))
        parts = [p for p in parts if p['material']['blend'] is None]
        if profile['selection'] == 'connected_structure':
            parts = connected_structure(parts)
        if not parts:
            raise ValueError('source building geometry missing: '+team)
        points = np.concatenate([p['xyz'][p['tris']].reshape(-1, 3) for p in parts])
        lower, upper = points.min(0), points.max(0)
        pivot = anchor.copy()
        if profile['pivot'] == 'mesh_bounds':
            pivot[:2] = (lower[:2]+upper[:2])/2
        radius = float(np.linalg.norm(points[:, :2]-pivot[:2], axis=1).max())
        if radius >= profile['minimum_distance'] or 2*radius >= profile['span']:
            raise ValueError('capture recipe clips a source structure: '+team)
        eye = profile.get('eye_world_z', float(anchor[2])+profile.get('eye_height', .9))
        if lower[2] < eye-half_height or upper[2] > eye+half_height:
            raise ValueError('capture height clips a source structure: '+team)
        digest = hashlib.sha256()
        materials = []
        for part in parts:
            digest.update(part['xyz'][part['tris']].astype('<f8').tobytes())
            digest.update(part['uv'][part['tris']].astype('<f8').tobytes())
            materials.append(dict(shader=part['material']['name'], triangles=len(part['tris'])))
        structures.append(dict(team=team, marker_id=item['id'], anchor=anchor,
            centre=pivot, eye=eye, parts=parts, bounds=[lower.tolist(), upper.tolist()],
            radius=radius, source_geometry_sha256=digest.hexdigest(), materials=materials))
    return profile, structures
