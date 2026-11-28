"""Conservative base-mesh reduction with boundary, topology and normal checks.

Input is the user's source triangles. Collapses must satisfy the manifold link
condition; openings and connected components cannot be silently closed.
"""
import heapq
import numpy as np


def topology(vertices, faces):
    edges, counts = np.unique(np.sort(np.concatenate((faces[:, [0, 1]], faces[:, [1, 2]],
        faces[:, [2, 0]])), axis=1), axis=0, return_counts=True)
    return dict(euler=len(np.unique(faces))-len(edges)+len(faces),
                boundary_edges=int((counts == 1).sum()), nonmanifold_edges=int((counts > 2).sum()))


def simplify(parts, target=240, plane_error=.06):
    solids = [p for p in parts if p['material']['blend'] is None]
    source = np.concatenate([p['xyz'][p['tris']] for p in solids])
    vertices, inverse = np.unique(np.round(source.reshape(-1, 3), 4), axis=0, return_inverse=True)
    faces = inverse.reshape(-1, 3).copy()
    before = topology(vertices, faces)
    if before['nonmanifold_edges']:
        raise ValueError('source base is not a manifold input')
    initial_vertices = vertices.copy()
    active = np.ones(len(faces), dtype=bool)
    alive = np.ones(len(vertices), dtype=bool)
    versions = np.zeros(len(vertices), dtype=np.int64)
    vf = [set() for _ in vertices]
    quadrics = np.zeros((len(vertices), 4, 4))
    for fi, tri in enumerate(faces):
        points = vertices[tri]
        normal = np.cross(points[1]-points[0], points[2]-points[0])
        length = np.linalg.norm(normal)
        if length < 1e-9:
            raise ValueError('degenerate source base triangle')
        normal /= length
        plane = np.append(normal, -normal@points[0])
        for vi in tri:
            vf[vi].add(fi)
            quadrics[vi] += np.outer(plane, plane)
    edges, counts = np.unique(np.sort(np.concatenate((faces[:, [0, 1]], faces[:, [1, 2]],
        faces[:, [2, 0]])), axis=1), axis=0, return_counts=True)
    pinned = set(edges[counts == 1].reshape(-1))
    heap = []
    def neighbours(v):
        return set(faces[list(vf[v])].reshape(-1))-{v} if vf[v] else set()
    def candidate(a, b):
        if not alive[a] or not alive[b] or a == b or (a in pinned and b in pinned):
            return
        q = quadrics[a]+quadrics[b]
        if a in pinned:
            position = vertices[a].copy()
        elif b in pinned:
            position = vertices[b].copy()
        else:
            matrix = q[:3, :3]
            try:
                if np.linalg.cond(matrix) > 1e8:
                    raise np.linalg.LinAlgError('planar quadric')
                position = np.linalg.solve(matrix, -q[:3, 3])
            except np.linalg.LinAlgError:
                position = (vertices[a]+vertices[b])*.5
            if not np.isfinite(position).all():
                return
        h = np.append(position, 1.)
        error = max(0., float(h@q@h))
        heapq.heappush(heap, (error, a, b, int(versions[a]), int(versions[b]), tuple(position)))
    for a, b in edges:
        candidate(int(a), int(b))
    remaining, collapses = len(faces), 0
    while remaining > target and heap:
        _, a, b, va, vb, xyz = heapq.heappop(heap)
        if not alive[a] or not alive[b] or va != versions[a] or vb != versions[b]:
            continue
        shared = vf[a]&vf[b]
        if len(shared) != 2:
            continue
        opposite = set(faces[list(shared)].reshape(-1))-{a, b}
        if neighbours(a)&neighbours(b) != opposite:
            continue
        position = np.asarray(xyz)
        affected = vf[a]|vf[b]
        keep_faces = list(affected-shared)
        old = vertices[faces[keep_faces]]
        new = old.copy()
        for ti, fi in enumerate(keep_faces):
            for corner, vertex in enumerate(faces[fi]):
                if vertex == a or vertex == b:
                    new[ti, corner] = position
        n0 = np.cross(old[:, 1]-old[:, 0], old[:, 2]-old[:, 0])
        n1 = np.cross(new[:, 1]-new[:, 0], new[:, 2]-new[:, 0])
        l0 = np.linalg.norm(n0, axis=1)
        l1 = np.linalg.norm(n1, axis=1)
        if np.any(l1 < 1e-9) or np.any(np.einsum('ij,ij->i', n0, n1) < .85*l0*l1):
            continue
        deviation = np.abs(np.einsum('ij,ij->i', position-old[:, 0], n0)/l0)
        if np.any(deviation > plane_error):
            continue
        if b in pinned:
            a, b = b, a
        touched = neighbours(a)|neighbours(b)|{a, b}
        for fi in affected:
            for vertex in faces[fi]:
                vf[vertex].discard(fi)
        for fi in shared:
            active[fi] = False
        for fi in keep_faces:
            faces[fi][faces[fi] == b] = a
            for vertex in faces[fi]:
                vf[vertex].add(fi)
        vertices[a] = position
        quadrics[a] += quadrics[b]
        alive[b] = False
        vf[b].clear()
        remaining -= len(shared)
        collapses += 1
        for vertex in touched:
            versions[vertex] += 1
        for vertex in touched:
            if alive[vertex]:
                for neighbour in neighbours(vertex):
                    candidate(*sorted((vertex, neighbour)))
    surviving = faces[active]
    used = np.unique(surviving)
    remap = np.full(len(vertices), -1)
    remap[used] = np.arange(len(used))
    reduced_v, reduced_f = vertices[used], remap[surviving]
    after = topology(reduced_v, reduced_f)
    if before != after:
        raise ValueError('base topology changed: '+repr((before, after)))
    for vertex in pinned:
        if not alive[vertex] or not np.array_equal(vertices[vertex], initial_vertices[vertex]):
            raise ValueError('base opening boundary moved')
    return dict(vertices=reduced_v, indices=reduced_f, triangles=reduced_v[reduced_f],
                source_triangles=len(source), source_vertices=len(initial_vertices),
                target=target, target_met=len(reduced_f) <= target, collapses=collapses, plane_error=plane_error, topology=after)
