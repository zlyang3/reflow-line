# SPDX-License-Identifier: GPL-3.0-or-later
"""Screen-space picking on reference meshes. Reproject only when the view changes."""
from mathutils import Vector as V
from mathutils.kdtree import KDTree


class References:
    def __init__(self, context, excluded):
        graph = context.evaluated_depsgraph_get()
        self.meshes = []
        self.view = None
        for obj in context.visible_objects:
            if obj in excluded or obj.type != "MESH":
                continue
            ev = obj.evaluated_get(graph)
            mesh = ev.to_mesh()
            try:
                self.meshes.append(
                    (
                        [ev.matrix_world @ v.co for v in mesh.vertices],
                        [tuple(e.vertices) for e in mesh.edges],
                    )
                )
            finally:
                ev.to_mesh_clear()

    def project(self, op):
        matrix = op.rv.perspective_matrix
        self.points = []
        self.edges = []
        for pts, edges in self.meshes:
            xy = [op.screen(p) for p in pts]
            self.points.extend(
                (q, p, "Vertex") for q, p in zip(xy, pts) if q is not None
            )
            for i, j in edges:
                a, b = xy[i], xy[j]
                if a is None or b is None:
                    continue
                p, r = pts[i], pts[j]
                mid = (p + r) * 0.5
                self.points.append((op.screen(mid), mid, "Midpoint"))
                if (b - a).length_squared < 1e-6:
                    continue
                wa = (matrix @ p.to_4d()).w
                wb = (matrix @ r.to_4d()).w
                self.edges.append(
                    (
                        min(a.x, b.x),
                        max(a.x, b.x),
                        min(a.y, b.y),
                        max(a.y, b.y),
                        a,
                        b - a,
                        p,
                        r,
                        wa,
                        wb,
                    )
                )
        self.tree = KDTree(len(self.points))
        for i, (q, _, _) in enumerate(self.points):
            self.tree.insert((q.x, q.y, 0), i)
        self.tree.balance()
        self.view = (matrix.copy(), op.region.width, op.region.height)

    def pick(self, op, q):
        if self.view != (op.rv.perspective_matrix, op.region.width, op.region.height):
            self.project(op)
        if self.points:
            near = self.tree.find_range((q.x, q.y, 0), 12)
            if near:
                _, i, _ = min(
                    near,
                    key=lambda hit: (
                        hit[2] + (2 if self.points[hit[1]][2] == "Midpoint" else 0),
                        self.points[hit[1]][1].dot(op.rv.view_rotation @ V((0, 0, -1))),
                    ),
                )
                return self.points[i][1:]
        best = 9
        result = None
        for x0, x1, y0, y1, a, d, p, r, wa, wb in self.edges:
            if not (x0 - 9 <= q.x <= x1 + 9 and y0 - 9 <= q.y <= y1 + 9):
                continue
            t = min(1, max(0, (q - a).dot(d) / d.length_squared))
            dist = (q - a - d * t).length
            if dist < best:
                best = dist
                result = (p.lerp(r, t * wa / (wb * (1 - t) + wa * t)), "Edge")
        return result
