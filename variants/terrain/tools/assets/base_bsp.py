"""Build a painter traversal from the actual base triangles, retaining openings.

Faces which cross a partition plane are split, rather than incorrectly ordered
by a centre-depth approximation. All geometry stays in the source coordinate
frame. The result is an offline input for a separate native visual build.
"""
import numpy as np

EPSILON = .0005


def plane(points):
    normal = np.cross(points[1]-points[0], points[2]-points[0])
    length = np.linalg.norm(normal)
    if length < 1e-9:
        return None
    normal /= length
    return normal, float(normal@points[0])


def split(points, normal, distance):
    values = points@normal-distance
    front, back = [], []
    for i, a in enumerate(points):
        j = (i+1) % len(points)
        b, da, db = points[j], values[i], values[j]
        if da >= -EPSILON:
            front.append(a)
        if da <= EPSILON:
            back.append(a)
        if da > EPSILON and db < -EPSILON or da < -EPSILON and db > EPSILON:
            hit = a+(b-a)*(da/(da-db))
            front.append(hit)
            back.append(hit)
    return np.asarray(front), np.asarray(back)


class Tree:
    def __init__(self, parts):
        self.nodes, self.faces, self.source = [], [], []
        polygons = []
        for part_index, part in enumerate(parts):
            if part['material']['blend'] is not None:
                continue
            for indices in part['tris']:
                points = part['xyz'][indices]
                if plane(points) is not None:
                    index = len(self.source)
                    self.source.append((part_index, indices.tolist()))
                    polygons.append((points.copy(), index))
        self.root = self._build(polygons, 0)
        if len(self.faces) > 16384:
            raise ValueError('base partition produced too many triangles')

    def _build(self, polygons, depth):
        if not polygons:
            return -1
        if depth > 80 or len(self.nodes) >= 8192:
            raise ValueError('base partition tree exceeded bound')
        samples = sorted(set(np.linspace(0, len(polygons)-1, min(24, len(polygons)), dtype=int)))
        best = None
        for index in samples:
            definition = plane(polygons[index][0])
            if definition is None:
                continue
            normal, distance = definition
            counts = [0, 0, 0]
            for points, _ in polygons:
                d = points@normal-distance
                lo, hi = d.min(), d.max()
                if lo < -EPSILON and hi > EPSILON:
                    counts[2] += 1
                elif lo < -EPSILON:
                    counts[1] += 1
                elif hi > EPSILON:
                    counts[0] += 1
            score = counts[2]*8+abs(counts[0]-counts[1])
            if best is None or score < best[0]:
                best = score, normal, distance
        if best is None:
            return -1
        _, normal, distance = best
        front, back, coplanar = [], [], []
        for points, original in polygons:
            d = points@normal-distance
            lo, hi = d.min(), d.max()
            if lo < -EPSILON and hi > EPSILON:
                positive, negative = split(points, normal, distance)
                if len(positive) >= 3:
                    front.append((positive, original))
                if len(negative) >= 3:
                    back.append((negative, original))
            elif lo < -EPSILON:
                back.append((points, original))
            elif hi > EPSILON:
                front.append((points, original))
            else:
                for i in range(1, len(points)-1):
                    tri = points[[0, i, i+1]]
                    if plane(tri) is not None:
                        coplanar.append(len(self.faces))
                        self.faces.append((tri, original))
        index = len(self.nodes)
        self.nodes.append(dict(normal=normal.tolist(), distance=distance,
            triangles=coplanar, front=-1, back=-1, depth=depth))
        self.nodes[index]['front'] = self._build(front, depth+1)
        self.nodes[index]['back'] = self._build(back, depth+1)
        return index

    def order(self, camera):
        output = []
        def visit(index):
            if index < 0:
                return
            node = self.nodes[index]
            front = np.dot(node['normal'], camera) >= node['distance']
            visit(node['back'] if front else node['front'])
            output.extend(node['triangles'])
            visit(node['front'] if front else node['back'])
        visit(self.root)
        return output

    def export(self):
        return dict(epsilon=EPSILON, root=self.root, nodes=self.nodes,
                    triangles=[dict(points=p.tolist(), source=index) for p, index in self.faces],
                    source=self.source, max_depth=max(n['depth'] for n in self.nodes))
