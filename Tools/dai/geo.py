"""
MeshBuilder - a small procedural modelling kit on top of bpy.

All dimensions are metres. Primitives are appended in *local* space and
transformed by the current transform stack (see `MeshBuilder.at`). Every face
carries a palette material name; `build()` turns the accumulated data into a
Blender mesh object with box-projected UVs (1 UV unit = 1 metre) and material
slots named exactly like the palette entries, which is what the Unreal import
keys on. Smooth round surfaces with a tiling texture are unrolled instead
(MeshBuilder.wrap_uv): a projection that switches axis half way round a tower
would cut the plaster or the bricks along four vertical lines. Roof slopes are
laid out in their own plane (MeshBuilder.roof_uvs).

Faces are never welded between primitives, so flat-shaded boxes stay crisp and
smooth surfaces (lathe/cylinder sides) smooth only among themselves.
"""

import math
from contextlib import contextmanager

import bpy
import numpy as np
from mathutils import Matrix, Vector

from . import blend, palette

TAU = math.pi * 2.0

# Detail textures with a direction (courses, boards, ribs, joints): on a dome or a cone they run round it. The
# others are grain without a direction and are laid over a dome from its top.
COURSED = {"RoofTiles", "Bricks", "Siding", "Planks", "Corrugated", "FloorTiles", "Paving", "Bark", "Fabric"}
ROOFING = {"RoofTiles", "Corrugated"}        # laid along the slope they are on (MeshBuilder.roof_uvs)
WRAP_MIN_REPEATS = 0.62      # thinner round things keep the box projection (one repeat would be squeezed)


def _v(p):
    return Vector((float(p[0]), float(p[1]), float(p[2]) if len(p) > 2 else 0.0))


class _GridChart:
    """Lengths along the rows and columns of a grid of points, and the UVs they unroll it to."""

    def __init__(self, pts, closed_u):
        self.pts, self.closed = pts, closed_u
        self.nv, self.nu = pts.shape[:2]
        ring = np.concatenate([pts, pts[:, :1]], 1) if closed_u else pts
        along = np.linalg.norm(np.diff(ring, axis=1), axis=2)              # length of every step along a row
        self.row_len = along.sum(1)
        total = np.maximum(self.row_len[:, None], 1e-9)
        frac = np.concatenate([np.zeros((self.nv, 1)), np.cumsum(along, 1) / total], 1)
        weight = self.row_len / max(self.row_len.sum(), 1e-9)
        self.frac = (frac * weight[:, None]).sum(0)                        # 0 .. 1 along a row
        self.step = np.linalg.norm(np.diff(pts, axis=0), axis=2)           # row to row, per column
        self.height = np.concatenate([[0.0], np.cumsum(self.step.mean(1))])

    def unroll(self, idx, tiling, coursed):
        """Per-corner (u, v) in metres for quads given by point numbers, or None to keep the projection."""
        p = self.pts.reshape(-1, 3)[idx]
        n = np.cross(p[:, 2] - p[:, 0], p[:, 3] - p[:, 1])
        size = np.linalg.norm(n, axis=1)
        keep = size > 1e-8
        axis = np.abs(n).argmax(1)
        if not keep.any() or len(set(axis[keep].tolist())) < 2:
            return None
        widest = self.row_len.max()
        steps = np.diff(self.height)
        mean = (0.5 * (self.row_len[1:] + self.row_len[:-1]) * steps).sum() / max(steps.sum(), 1e-9)
        around = 0.5 * (widest + mean)
        j, i = idx // self.nu, idx % self.nu
        if self.closed:
            if around * tiling < WRAP_MIN_REPEATS:
                return None
            # the corner after the last column is the end of the ring, not its start
            i = np.where((i == 0) & (i.max(1, keepdims=True) == self.nu - 1) & (self.nu > 2), self.nu, i)
        pole = [k for k in (self.nv - 1, 0) if self.row_len[k] < 0.05 * widest]
        if pole and self.closed and not coursed:
            # a dome or a boulder: from its top outwards, one chart without a seam
            k = max(pole, key=lambda r: self.pts[r, :, 2].mean())
            way = np.concatenate([np.zeros((1, self.nu)), np.cumsum(self.step, 0)])
            way = np.concatenate([np.abs(way - way[k])] * 2, 1)[:, :self.nu + 1]
            ang = TAU * self.frac
            c = self.pts[k].mean(0)
            uv = np.stack([way[j, i] * np.cos(ang[i]) + c[0], way[j, i] * np.sin(ang[i]) + c[1]], 2)
            return self._facing(uv)
        length = around
        if self.closed:
            length = max(1.0, round(around * tiling)) / tiling
        height = self.height
        rows_closed = np.linalg.norm(self.pts[0] - self.pts[-1], axis=1).max() < 1e-6
        if rows_closed and height[-1] * tiling >= WRAP_MIN_REPEATS:      # a torus: closed the other way too
            height = height * (max(1.0, round(height[-1] * tiling)) / tiling / height[-1])
        a, b = self.frac[i] * length, height[j]
        # which way did the projection have the pattern? (u, v) of blend.box_uv's axes, face by face
        s = np.sign(np.take_along_axis(n, axis[:, None], 1))[:, 0]
        e = np.eye(3)
        bu = np.where((axis == 0)[:, None], e[1] * s[:, None], np.where((axis == 1)[:, None], -e[0] * s[:, None], e[0]))
        bv = np.where((axis == 2)[:, None], e[1] * s[:, None], e[2])
        pu, pv = np.einsum("fcx,fx->fc", p, bu), np.einsum("fcx,fx->fc", p, bv)

        def agree(x, y):                                                  # > 0: they grow the same way
            return ((x - x.mean(1, keepdims=True)) * (y - y.mean(1, keepdims=True))).sum(1)
        if np.abs(agree(a, pu)).sum() + np.abs(agree(b, pv)).sum() \
                < np.abs(agree(b, pu)).sum() + np.abs(agree(a, pv)).sum():
            a, b = b, a
        if agree(b, pv).sum() < -1e-9:
            b = -b
        uv = self._facing(np.stack([a, b], 2))
        # start where the projection starts, so a straight wall and the round one it runs into line up
        k = int(np.argmax(keep))
        return uv + (np.array([pu[k, 0], pv[k, 0]]) - uv[k, 0])

    @staticmethod
    def _facing(uv):
        """Never mirrored: a face that is counter-clockwise from the front is so in its UVs (or the normal map
        would light the relief from the wrong side)."""
        d1, d2 = uv[:, 2] - uv[:, 0], uv[:, 3] - uv[:, 1]
        if (d1[:, 0] * d2[:, 1] - d1[:, 1] * d2[:, 0]).sum() < 0.0:
            uv = uv * np.array([-1.0, 1.0])
        return uv


class MeshBuilder:
    def __init__(self, name="Mesh"):
        self.name = name
        self.verts = []        # list[Vector]
        self.faces = []        # list[tuple[int]]
        self.face_mats = []    # list[str]
        self.face_smooth = []  # list[bool]
        self.colors = {}       # vertex index -> (r, g, b, a); vertices not listed are white
        self.uvs = {}          # frozenset(face) -> {vertex index: (u, v)} in metres; others are box-projected
        self.soft = set()      # numbers of faces nobody bumps into: a slack rope (no furniture collision, see collision.py)
        self.solids = None     # set to [] to record the world bounds of every box / cylinder (x0 .. z1)
        self._stack = [Matrix.Identity(4)]

    # ------------------------------------------------------------------ transforms
    @property
    def matrix(self):
        return self._stack[-1]

    @contextmanager
    def at(self, offset=(0, 0, 0), rot=0.0, scale=1.0, rot_x=0.0, rot_y=0.0):
        """Push a local transform: translate, then rotate (degrees about Z, Y, X), then scale."""
        if isinstance(scale, (int, float)):
            scale = (scale, scale, scale)
        m = (Matrix.Translation(_v(offset))
             @ Matrix.Rotation(math.radians(rot), 4, "Z")
             @ Matrix.Rotation(math.radians(rot_y), 4, "Y")
             @ Matrix.Rotation(math.radians(rot_x), 4, "X")
             @ Matrix.Diagonal((scale[0], scale[1], scale[2], 1.0)))
        self._stack.append(self.matrix @ m)
        try:
            yield self
        finally:
            self._stack.pop()

    def _add_vert(self, p):
        self.verts.append(self._stack[-1] @ (Vector(p) if len(p) == 3 else _v(p)))
        return len(self.verts) - 1

    # ------------------------------------------------------------------ low level
    def poly(self, pts, mat, smooth=False, flip=False):
        """Add a single n-gon from local points (counter-clockwise seen from the front)."""
        if flip:
            pts = list(reversed(pts))
        m, first = self._stack[-1], len(self.verts)
        self.verts.extend([m @ (Vector(p) if len(p) == 3 else _v(p)) for p in pts])
        self.faces.append(tuple(range(first, len(self.verts))))
        self.face_mats.append(mat)
        self.face_smooth.append(smooth)

    def quad(self, a, b, c, d, mat, smooth=False):
        self.poly([a, b, c, d], mat, smooth)

    def cquad(self, pts, colors, mat, smooth=False):
        """Quad with a vertex colour per corner ((r, g, b, a) or a grey value): data for a material, e.g.
        the paving coverage of a road ribbon (M_DA_Road reads R)."""
        base = len(self.verts)
        self.poly(list(pts), mat, smooth)
        for i, c in enumerate(colors):
            self.colors[base + i] = (c, c, c, 1.0) if isinstance(c, (int, float)) else tuple(c)

    def grid_faces(self, rows, mat, smooth=True, closed_u=False, flip=False):
        """rows: list of rows of points (v-major). Builds quads between consecutive rows."""
        nv = len(rows)
        nu = len(rows[0])
        base, first = len(self.verts), len(self.faces)
        for row in rows:
            for p in row:
                self._add_vert(p)
        ucount = nu if closed_u else nu - 1
        for j in range(nv - 1):
            for i in range(ucount):
                i2 = (i + 1) % nu
                a = base + j * nu + i
                b = base + j * nu + i2
                c = base + (j + 1) * nu + i2
                d = base + (j + 1) * nu + i
                f = (a, b, c, d) if not flip else (d, c, b, a)
                self.faces.append(f)
                self.face_mats.append(mat)
                self.face_smooth.append(smooth)
        if smooth:
            self.wrap_uv(first, base, nv, nu, closed_u)

    def wrap_uv(self, first, base, nv, nu, closed_u):
        """Unrolled UVs (metres) for the smooth grid of nv rows of nu vertices from `base` on, whose faces are
        self.faces[first:].

        Only for materials with a tiling detail texture, and only where the box projection would change its axis
        within the grid: everywhere else that projection is seamless and lines up with the flat faces beside
        it. Lengths follow the surface; round a closed ring they are stretched to a whole number of texture
        repeats, so the pattern meets itself. The pattern stands the way the projection had it."""
        groups = {}
        for k in range(first, len(self.faces)):
            groups.setdefault(self.face_mats[k], []).append(k)
        chart = None
        for mat, members in groups.items():
            spec = palette.MATERIALS.get(mat, {})
            detail, tiling = spec.get("detail"), float(spec.get("tiling", 1.0) or 1.0)
            if not detail:
                continue
            if chart is None:
                chart = _GridChart(np.array([tuple(v) for v in self.verts[base:base + nv * nu]], np.float64)
                                   .reshape(nv, nu, 3), closed_u)
            idx = np.array([self.faces[k] for k in members], np.int64) - base
            corner = chart.unroll(idx, tiling, detail in COURSED)
            if corner is None:
                continue
            for k, uv in zip(members, corner.tolist()):
                f = self.faces[k]
                self.uvs[frozenset(f)] = {i: (u, v) for i, (u, v) in zip(f, uv)}

    def roof_uvs(self):
        """UVs (as in self.uvs) of the sloping flat faces with a roofing texture: u level along the slope, v up
        it. The box projection sees a roof of less than 45 degrees from above, which stretches the tiles and
        lays the courses of every slope that falls to east or west across it, at right angles to those of the
        slope next to it. With v = height / sin(pitch) the courses of slopes of one pitch meet at the hips."""
        out = {}
        for f, mat, smooth in zip(self.faces, self.face_mats, self.face_smooth):
            if smooth or palette.MATERIALS.get(mat, {}).get("detail") not in ROOFING:
                continue
            key = frozenset(f)
            if key in self.uvs:
                continue
            p = [self.verts[i] for i in f]
            n = Vector((0.0, 0.0, 0.0))                                   # Newell: any planar polygon
            for a, b in zip(p, p[1:] + p[:1]):
                n += Vector(((a.y - b.y) * (a.z + b.z), (a.z - b.z) * (a.x + b.x), (a.x - b.x) * (a.y + b.y)))
            if n.length < 1e-9:
                continue
            n.normalize()
            pitch = math.hypot(n.x, n.y)                                  # sine of the slope
            if not 0.1 < pitch < 0.995:
                continue
            tx, ty = -n.y / pitch, n.x / pitch
            out[key] = {i: (q.x * tx + q.y * ty, q.z / pitch) for i, q in zip(f, p)}
        return out

    def own_uvs(self):
        """Every face that is not left to the box projection: unrolled round surfaces and roof slopes."""
        return {**self.roof_uvs(), **self.uvs}

    # ------------------------------------------------------------------ boxes
    def box(self, center, size, mat, skip=(), mats=None):
        """Axis aligned (in local space) box. skip: subset of {'+x','-x','+y','-y','+z','-z'}.
        mats: optional dict side->material overriding `mat`."""
        cx, cy, cz = center
        sx, sy, sz = size[0] / 2.0, size[1] / 2.0, size[2] / 2.0
        x0, x1, y0, y1, z0, z1 = cx - sx, cx + sx, cy - sy, cy + sy, cz - sz, cz + sz
        sides = {
            "+z": [(x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1)],
            "-z": [(x0, y1, z0), (x1, y1, z0), (x1, y0, z0), (x0, y0, z0)],
            "-y": [(x0, y0, z0), (x1, y0, z0), (x1, y0, z1), (x0, y0, z1)],
            "+y": [(x1, y1, z0), (x0, y1, z0), (x0, y1, z1), (x1, y1, z1)],
            "+x": [(x1, y0, z0), (x1, y1, z0), (x1, y1, z1), (x1, y0, z1)],
            "-x": [(x0, y1, z0), (x0, y0, z0), (x0, y0, z1), (x0, y1, z1)],
        }
        self._note_solid((x0, y0, z0), (x1, y1, z1))
        for k, pts in sides.items():
            if k in skip:
                continue
            m = mats.get(k, mat) if mats else mat
            self.poly(pts, m)

    def _note_solid(self, mn, mx):
        if self.solids is None:
            return
        ps = [self.matrix @ _v((x, y, z)) for x in (mn[0], mx[0]) for y in (mn[1], mx[1]) for z in (mn[2], mx[2])]
        self.solids.append(tuple(f(p[i] for p in ps) for f in (min, max) for i in range(3)))

    def box_mm(self, mn, mx, mat, skip=(), mats=None):
        c = ((mn[0] + mx[0]) / 2, (mn[1] + mx[1]) / 2, (mn[2] + mx[2]) / 2)
        s = (mx[0] - mn[0], mx[1] - mn[1], mx[2] - mn[2])
        self.box(c, s, mat, skip, mats)

    def beam(self, p0, p1, w, h, mat):
        """Box of cross-section w x h stretched between two points (any direction)."""
        p0, p1 = _v(p0), _v(p1)
        d = p1 - p0
        length = d.length
        if length < 1e-6:
            return
        yaw = math.degrees(math.atan2(d.y, d.x))
        pitch = -math.degrees(math.atan2(d.z, math.hypot(d.x, d.y)))
        with self.at(p0, rot=yaw, rot_y=pitch):
            self.box((length / 2, 0, 0), (length, w, h), mat)

    # ------------------------------------------------------------------ revolved shapes
    def lathe(self, profile, mat, seg=24, cap_top=True, cap_bottom=True, center=(0, 0, 0),
              smooth=True, angle0=0.0, cap_mat=None, sx=1.0, sy=1.0):
        """Revolve [(radius, z), ...] (bottom to top) around the local Z axis."""
        cx, cy, cz = center
        rows = []
        for r, z in profile:
            row = []
            for i in range(seg):
                a = angle0 + TAU * i / seg
                row.append((cx + math.cos(a) * r * sx, cy + math.sin(a) * r * sy, cz + z))
            rows.append(row)
        self.grid_faces(rows, mat, smooth=smooth, closed_u=True)
        cm = cap_mat or mat
        if cap_bottom and profile[0][0] > 1e-4:
            self.poly(list(reversed(rows[0])), cm)
        if cap_top and profile[-1][0] > 1e-4:
            self.poly(rows[-1], cm)

    def cylinder(self, base, radius, height, mat, seg=16, radius_top=None, cap_top=True,
                 cap_bottom=True, smooth=True, cap_mat=None, angle0=0.0):
        rt = radius if radius_top is None else radius_top
        r = max(radius, rt)
        self._note_solid((base[0] - r, base[1] - r, base[2]), (base[0] + r, base[1] + r, base[2] + height))
        self.lathe([(radius, 0.0), (rt, height)], mat, seg, cap_top, cap_bottom, base, smooth,
                   angle0=angle0, cap_mat=cap_mat)

    def cone(self, base, radius, height, mat, seg=16, smooth=True, cap_bottom=True):
        cx, cy, cz = base
        ring = [(cx + math.cos(TAU * i / seg) * radius, cy + math.sin(TAU * i / seg) * radius, cz)
                for i in range(seg)]
        apex = (cx, cy, cz + height)
        for i in range(seg):
            self.poly([ring[i], ring[(i + 1) % seg], apex], mat, smooth)
        if cap_bottom:
            self.poly(list(reversed(ring)), mat)

    def sphere(self, center, radius, mat, seg=16, rings=10, hemi=False, scale=(1, 1, 1), smooth=True):
        # A full sphere samples both poles, so an odd ring count would put one profile
        # row past -Z (a negative radius clamped to a degenerate pole ring).  Round up
        # to the next even count; hemispheres only walk 0..+Z and are fine as authored.
        if not hemi:
            rings = max(2, rings + (rings % 2))
        prof = []
        lo = 0 if hemi else -rings // 2
        n = rings // 2 if hemi else rings // 2
        for j in range(lo, n + 1):
            phi = (math.pi / 2) * j / (rings // 2)
            prof.append((math.cos(phi) * radius, math.sin(phi) * radius))
        # avoid zero radius rows for clean quads: nudge poles slightly
        prof = [(max(r, radius * 0.001), z) for r, z in prof]
        cx, cy, cz = center
        rows = []
        for r, z in prof:
            rows.append([(cx + math.cos(TAU * i / seg) * r * scale[0],
                          cy + math.sin(TAU * i / seg) * r * scale[1],
                          cz + z * scale[2]) for i in range(seg)])
        self.grid_faces(rows, mat, smooth=smooth, closed_u=True)
        if hemi:
            self.poly(list(reversed(rows[0])), mat)

    def torus(self, center, major, minor, mat, seg=24, tube_seg=8):
        cx, cy, cz = center
        rows = []
        for j in range(tube_seg + 1):
            b = TAU * j / tube_seg
            r = major + math.cos(b) * minor
            z = math.sin(b) * minor
            rows.append([(cx + math.cos(TAU * i / seg) * r, cy + math.sin(TAU * i / seg) * r, cz + z)
                         for i in range(seg)])
        self.grid_faces(rows, mat, smooth=True, closed_u=True)

    # ------------------------------------------------------------------ extrusions
    def prism(self, poly2d, z0, z1, mat, cap_top=True, cap_bottom=True, top_mat=None, smooth=False):
        """Vertical extrusion of a CCW 2D polygon."""
        n = len(poly2d)
        for i in range(n):
            a = poly2d[i]
            b = poly2d[(i + 1) % n]
            self.poly([(a[0], a[1], z0), (b[0], b[1], z0), (b[0], b[1], z1), (a[0], a[1], z1)], mat, smooth)
        if cap_top:
            self.poly([(p[0], p[1], z1) for p in poly2d], top_mat or mat)
        if cap_bottom:
            self.poly([(p[0], p[1], z0) for p in reversed(poly2d)], mat)

    def slab_ring(self, outer, inner, z0, z1, mat):
        """Annular slab between two concentric CCW polygons with the same vertex count."""
        n = len(outer)
        for i in range(n):
            j = (i + 1) % n
            o0, o1, i0, i1 = outer[i], outer[j], inner[i], inner[j]
            self.quad((o0[0], o0[1], z1), (o1[0], o1[1], z1), (i1[0], i1[1], z1), (i0[0], i0[1], z1), mat)
            self.quad((i0[0], i0[1], z0), (i1[0], i1[1], z0), (o1[0], o1[1], z0), (o0[0], o0[1], z0), mat)
            self.quad((o0[0], o0[1], z0), (o1[0], o1[1], z0), (o1[0], o1[1], z1), (o0[0], o0[1], z1), mat)
            self.quad((i1[0], i1[1], z0), (i0[0], i0[1], z0), (i0[0], i0[1], z1), (i1[0], i1[1], z1), mat)

    # ------------------------------------------------------------------ roofs
    def gable_roof(self, center, w, d, h, mat, overhang=0.6, thick=0.25, gable_mat=None, ridge_axis="x"):
        """Pitched roof over a w (x) by d (y) rectangle; ridge along x by default.
        `center` is the eave-level centre. gable_mat fills the triangular end walls."""
        cx, cy, cz = center
        if ridge_axis == "y":
            with self.at((cx, cy, cz), rot=90):
                self.gable_roof((0, 0, 0), d, w, h, mat, overhang, thick, gable_mat, "x")
            return
        hw, hd = w / 2 + overhang, d / 2 + overhang
        slope_drop = h * overhang / (d / 2) if d > 0 else 0
        z_e = cz - slope_drop
        top = cz + h
        # two roof planes (with thickness)
        for s in (-1, 1):
            a = (cx - hw, cy + s * hd, z_e)
            b = (cx + hw, cy + s * hd, z_e)
            r1 = (cx + hw, cy, top)
            r0 = (cx - hw, cy, top)
            if s < 0:
                self.quad(a, b, r1, r0, mat)
                self.quad((a[0], a[1], a[2] - thick), (r0[0], r0[1], r0[2] - thick),
                          (r1[0], r1[1], r1[2] - thick), (b[0], b[1], b[2] - thick), mat)
            else:
                self.quad(b, a, r0, r1, mat)
                self.quad((b[0], b[1], b[2] - thick), (r1[0], r1[1], r1[2] - thick),
                          (r0[0], r0[1], r0[2] - thick), (a[0], a[1], a[2] - thick), mat)
            # eave edge
            self.quad((a[0], a[1], a[2] - thick), (b[0], b[1], b[2] - thick), b, a, mat) if s < 0 else \
                self.quad((b[0], b[1], b[2] - thick), (a[0], a[1], a[2] - thick), a, b, mat)
        # verge (gable edges)
        for sx in (-1, 1):
            x = cx + sx * hw
            pts = [(x, cy - hd, z_e), (x, cy, top), (x, cy + hd, z_e)]
            low = [(p[0], p[1], p[2] - thick) for p in pts]
            if sx > 0:
                self.quad(low[0], low[1], pts[1], pts[0], mat)
                self.quad(low[1], low[2], pts[2], pts[1], mat)
            else:
                self.quad(pts[0], pts[1], low[1], low[0], mat)
                self.quad(pts[1], pts[2], low[2], low[1], mat)
        # gable walls (triangles at the actual wall line)
        if gable_mat:
            for sx in (-1, 1):
                x = cx + sx * w / 2
                tri = [(x, cy - d / 2, cz), (x, cy + d / 2, cz), (x, cy, cz + h - thick)]
                self.poly(tri if sx > 0 else list(reversed(tri)), gable_mat)

    def hip_roof(self, center, w, d, h, mat, overhang=0.6, ridge_frac=None, thick=0.25):
        """Hipped roof. ridge_frac: ridge length as fraction of (w-d); 0 -> pyramid."""
        cx, cy, cz = center
        if d > w:
            # keep the ridge along the long side
            with self.at((cx, cy, cz), rot=90):
                self.hip_roof((0, 0, 0), d, w, h, mat, overhang, ridge_frac, thick)
            return
        hw, hd = w / 2 + overhang, d / 2 + overhang
        if ridge_frac is None:
            ridge = max(0.0, (w - d) / 2)
        else:
            ridge = max(0.0, (w - d) / 2 * ridge_frac)
        drop = h * overhang / max(min(w, d) / 2, 0.1)
        ze = cz - drop
        top = cz + h
        a, b, c, e = (cx - hw, cy - hd, ze), (cx + hw, cy - hd, ze), (cx + hw, cy + hd, ze), (cx - hw, cy + hd, ze)
        r0, r1 = (cx - ridge, cy, top), (cx + ridge, cy, top)
        if ridge > 1e-3:
            self.poly([a, b, r1, r0], mat)
            self.poly([c, e, r0, r1], mat)
        else:
            self.poly([a, b, r1], mat)
            self.poly([c, e, r0], mat)
        self.poly([b, c, r1], mat)
        self.poly([e, a, r0], mat)
        # underside + fascia
        lo = lambda p: (p[0], p[1], p[2] - thick)
        self.poly([lo(a), lo(e), lo(c), lo(b)], mat)
        for p, q in ((a, b), (b, c), (c, e), (e, a)):
            self.quad(lo(p), lo(q), q, p, mat)

    def pyramid(self, center, w, d, h, mat, base=True):
        cx, cy, cz = center
        a, b, c, e = (cx - w / 2, cy - d / 2, cz), (cx + w / 2, cy - d / 2, cz), (cx + w / 2, cy + d / 2, cz), (cx - w / 2, cy + d / 2, cz)
        t = (cx, cy, cz + h)
        for p, q in ((a, b), (b, c), (c, e), (e, a)):
            self.poly([p, q, t], mat)
        if base:
            self.poly([e, c, b, a], mat)

    def stepped_pyramid(self, center, w, d, steps, step_h, inset, mat):
        cx, cy, cz = center
        for i in range(steps):
            ww, dd = w - 2 * inset * i, d - 2 * inset * i
            if ww <= 0 or dd <= 0:
                break
            self.box((cx, cy, cz + step_h * (i + 0.5)), (ww, dd, step_h), mat)

    # ------------------------------------------------------------------ walls
    def wall(self, p0, p1, z0, height, thick, mat, openings=(), inner_mat=None, cap_mat=None):
        """Straight wall from p0 to p1 (2D) with rectangular openings.
        openings: iterable of dict(u=centre distance from p0, w=width, z0=bottom (rel), z1=top (rel),
                  glass=material or None, frame=material or None)
        The wall's outward side is to the RIGHT of p0->p1 (i.e. walls listed CCW face outwards)."""
        p0, p1 = _v(p0), _v(p1)
        d = p1 - p0
        length = d.length
        if length < 1e-4:
            return
        yaw = math.degrees(math.atan2(d.y, d.x))
        ops = sorted([dict(o) for o in openings], key=lambda o: o["u"])
        with self.at((p0.x, p0.y, z0), rot=yaw):
            # local: x along wall, y: +y inside (left), -y outside (right), z up
            t = thick
            def piece(u0, u1, v0, v1):
                if u1 - u0 < 1e-4 or v1 - v0 < 1e-4:
                    return
                self.box(((u0 + u1) / 2, t / 2, (v0 + v1) / 2), (u1 - u0, t, v1 - v0), mat,
                         mats={"+y": inner_mat} if inner_mat else None)
            spans = [(max(o["u"] - o["w"] / 2, 0.0), min(o["u"] + o["w"] / 2, length), o.get("z0", 0.0), o["z1"])
                     for o in ops]
            ss = sorted(spans)
            overlap = any(ss[k + 1][0] < max(sp[1] for sp in ss[:k + 1]) - 1e-4 for k in range(len(ss) - 1))
            if overlap:
                # openings share a stretch of wall (a door under a window, doors on two storeys): cut the wall
                # into columns at every opening edge and keep, per column, what no opening covers. (The
                # sequential pass below would refill one opening with the solid above / below the other.)
                cuts = sorted({0.0, length, *[c for a_, b_, _, _ in spans for c in (a_, b_)]})
                cols = []
                for ua, ub in zip(cuts, cuts[1:]):
                    if ub - ua < 1e-4:
                        continue
                    holes = sorted((z0_, z1_) for a_, b_, z0_, z1_ in spans if a_ <= ua + 1e-6 and b_ >= ub - 1e-6)
                    solid, v = [], 0.0
                    for z0_, z1_ in holes:
                        if z0_ > v + 1e-4:
                            solid.append((v, z0_))
                        v = max(v, z1_)
                    if height > v + 1e-4:
                        solid.append((v, height))
                    if cols and cols[-1][2] == solid and abs(cols[-1][1] - ua) < 1e-6:
                        cols[-1][1] = ub                   # same profile as the column before: one piece
                    else:
                        cols.append([ua, ub, solid])
                for ua, ub, solid in cols:
                    for v0, v1 in solid:
                        piece(ua, ub, v0, v1)
            u = 0.0
            for o in ops:
                ou0, ou1 = o["u"] - o["w"] / 2, o["u"] + o["w"] / 2
                ou0, ou1 = max(ou0, 0.0), min(ou1, length)
                if not overlap:
                    piece(u, ou0, 0.0, height)                 # solid part before opening
                    piece(ou0, ou1, 0.0, o.get("z0", 0.0))      # below opening
                    piece(ou0, ou1, o["z1"], height)            # above opening
                fr = o.get("frame")
                if fr:
                    fw = 0.08
                    z0o, z1o = o.get("z0", 0.0), o["z1"]
                    # (the frame stands on the outer face: reaching 3-4 cm into the opening, its inner faces
                    # z-fought with the opening's cut faces)
                    self.box((ou0 - fw / 2, -0.045, (z0o + z1o) / 2), (fw, 0.09, z1o - z0o + fw), fr)
                    self.box((ou1 + fw / 2, -0.045, (z0o + z1o) / 2), (fw, 0.09, z1o - z0o + fw), fr)
                    self.box(((ou0 + ou1) / 2, -0.045, z1o + fw / 2), (ou1 - ou0 + 2 * fw, 0.09, fw), fr)
                    if z0o > 0.01:
                        self.box(((ou0 + ou1) / 2, -0.08, z0o - fw / 2), (ou1 - ou0 + 2 * fw, 0.16, fw), fr)
                gl = o.get("glass")
                if gl:
                    self.box(((ou0 + ou1) / 2, t / 2, (o.get("z0", 0.0) + o["z1"]) / 2),
                             (ou1 - ou0, 0.04, o["z1"] - o.get("z0", 0.0)), gl)
                u = ou1
            if not overlap:
                piece(u, length, 0.0, height)
            if cap_mat:
                self.box((length / 2, t / 2, height + 0.05), (length + 0.1, t + 0.1, 0.1), cap_mat)

    def room(self, poly2d, z0, height, thick, mat, openings=None, floor_mat=None, ceil_mat=None,
             inner_mat=None):
        """Closed walls along a CCW footprint (walls are placed INSIDE the footprint line).
        openings: dict edge_index -> list of opening dicts (see wall())."""
        n = len(poly2d)
        openings = openings or {}
        for i in range(n):
            a, b = poly2d[i], poly2d[(i + 1) % n]
            # walls go CCW, outward side is right of a->b for a CW polygon; our footprint is CCW so
            # the outside is to the right when walking CW. We therefore walk b->a? No - for a CCW
            # footprint the interior is on the LEFT of a->b, which matches wall() (+y inside).
            self.wall(a, b, z0, height, thick, mat, openings.get(i, ()), inner_mat=inner_mat)
        if floor_mat:
            self.poly([(p[0], p[1], z0 + 0.02) for p in poly2d], floor_mat)
        if ceil_mat:
            self.poly([(p[0], p[1], z0 + height) for p in reversed(poly2d)], ceil_mat)

    def facade_windows(self, p0, p1, rows_z, count, w, h, glass="M_Glass", frame="M_WindowFrame",
                       margin=None, sill=True, depth=0.06):
        """Decorative windows on the outside face of a solid block whose face runs p0->p1
        (outside is to the RIGHT of p0->p1, same as wall())."""
        p0, p1 = _v(p0), _v(p1)
        d = p1 - p0
        length = d.length
        if count <= 0 or length < 1e-3:
            return
        yaw = math.degrees(math.atan2(d.y, d.x))
        margin = (length / count - w) / 2 if margin is None else margin
        step = (length - 2 * margin) / count
        with self.at((p0.x, p0.y, 0.0), rot=yaw):
            for z in rows_z:
                for i in range(count):
                    u = margin + step * (i + 0.5)
                    self.box((u, -depth / 2, z + h / 2), (w, depth, h), glass, skip=("+y",))
                    fw = 0.1
                    self.box((u - w / 2 - fw / 2, -depth, z + h / 2), (fw, depth * 2, h + 2 * fw), frame, skip=("+y",))
                    self.box((u + w / 2 + fw / 2, -depth, z + h / 2), (fw, depth * 2, h + 2 * fw), frame, skip=("+y",))
                    self.box((u, -depth, z + h + fw / 2), (w, depth * 2, fw), frame, skip=("+y",))
                    if sill:
                        self.box((u, -depth * 2, z - fw / 2), (w + 0.3, depth * 4, fw), frame, skip=("+y",))

    # ------------------------------------------------------------------ circulation
    def stairs(self, origin, yaw, width, steps, rise, run, mat, solid=True):
        """Straight stairs going up along local +x from origin (bottom front edge centre)."""
        with self.at(origin, rot=yaw):
            for i in range(steps):
                z1 = rise * (i + 1)
                if solid:
                    self.box((run * (i + 0.5), 0, z1 / 2), (run, width, z1), mat)
                else:
                    self.box((run * (i + 0.5), 0, z1 - 0.04), (run, width, 0.08), mat)

    def ramp(self, p0, p1, width, mat, thick=0.3):
        """Sloped slab from p0 to p1 (3D points on the walking surface centre line)."""
        p0, p1 = _v(p0), _v(p1)
        d = p1 - p0
        side = Vector((-d.y, d.x, 0.0))
        if side.length < 1e-6:
            return
        side.normalize()
        side *= width / 2
        a, b, c, e = p0 - side, p1 - side, p1 + side, p0 + side
        dn = Vector((0, 0, thick))
        self.quad(a, b, c, e, mat)
        self.quad(e - dn, c - dn, b - dn, a - dn, mat)
        self.quad(a - dn, b - dn, b, a, mat)
        self.quad(c - dn, e - dn, e, c, mat)
        self.quad(e - dn, a - dn, a, e, mat)
        self.quad(b - dn, c - dn, c, b, mat)

    def railing(self, pts, height, mat, post_spacing=1.5, post_size=0.08, rail_size=0.06, mid_rail=True):
        pts = [_v(p) for p in pts]
        for i in range(len(pts) - 1):
            a, b = pts[i], pts[i + 1]
            seg = (b - a)
            n = max(1, int(seg.length / post_spacing))
            for k in range(n + (1 if i == len(pts) - 2 else 0)):
                p = a + seg * (k / n)
                self.box((p.x, p.y, p.z + height / 2), (post_size, post_size, height), mat)
            self.beam(a + Vector((0, 0, height)), b + Vector((0, 0, height)), rail_size, rail_size, mat)
            if mid_rail:
                self.beam(a + Vector((0, 0, height * 0.5)), b + Vector((0, 0, height * 0.5)),
                          rail_size * 0.7, rail_size * 0.7, mat)

    def column(self, base, radius, height, mat, seg=12, cap_mat=None, fluted=False):
        cm = cap_mat or mat
        x, y, z = base
        self.box((x, y, z + 0.15), (radius * 2.6, radius * 2.6, 0.3), cm)
        self.lathe([(radius * 1.15, 0.3), (radius, 0.45), (radius * 0.9, height - 0.5), (radius * 1.1, height - 0.35)],
                   mat, seg, False, False, (x, y, z))
        self.box((x, y, z + height - 0.15), (radius * 2.6, radius * 2.6, 0.3), cm)

    def arch(self, center, width, height, depth, thick, mat, seg=10):
        """Semicircular arch frame (opening in the local XZ plane, facing -y). center=(x,y,z_base)."""
        cx, cy, cz = center
        r_in = width / 2
        r_out = r_in + thick
        spring = cz + height - r_in
        # jambs
        self.box((cx - r_in - thick / 2, cy, (cz + spring) / 2), (thick, depth, spring - cz), mat)
        self.box((cx + r_in + thick / 2, cy, (cz + spring) / 2), (thick, depth, spring - cz), mat)
        for i in range(seg):
            a0 = math.pi * i / seg
            a1 = math.pi * (i + 1) / seg
            pts_o = [(cx + math.cos(a) * r_out, spring + math.sin(a) * r_out) for a in (a0, a1)]
            pts_i = [(cx + math.cos(a) * r_in, spring + math.sin(a) * r_in) for a in (a0, a1)]
            y0, y1 = cy - depth / 2, cy + depth / 2
            # front & back
            self.quad((pts_i[0][0], y0, pts_i[0][1]), (pts_o[0][0], y0, pts_o[0][1]),
                      (pts_o[1][0], y0, pts_o[1][1]), (pts_i[1][0], y0, pts_i[1][1]), mat)
            self.quad((pts_i[1][0], y1, pts_i[1][1]), (pts_o[1][0], y1, pts_o[1][1]),
                      (pts_o[0][0], y1, pts_o[0][1]), (pts_i[0][0], y1, pts_i[0][1]), mat)
            # outer & inner
            self.quad((pts_o[0][0], y0, pts_o[0][1]), (pts_o[0][0], y1, pts_o[0][1]),
                      (pts_o[1][0], y1, pts_o[1][1]), (pts_o[1][0], y0, pts_o[1][1]), mat, smooth=True)
            self.quad((pts_i[1][0], y0, pts_i[1][1]), (pts_i[1][0], y1, pts_i[1][1]),
                      (pts_i[0][0], y1, pts_i[0][1]), (pts_i[0][0], y0, pts_i[0][1]), mat, smooth=True)

    def sign_board(self, center, w, h, mat_board, mat_frame, thick=0.12, posts=True, post_mat=None):
        cx, cy, cz = center
        self.box((cx, cy, cz), (w, thick, h), mat_board)
        self.box((cx, cy, cz + h / 2 + 0.05), (w + 0.2, thick + 0.06, 0.1), mat_frame)
        self.box((cx, cy, cz - h / 2 - 0.05), (w + 0.2, thick + 0.06, 0.1), mat_frame)
        if posts:
            pm = post_mat or mat_frame
            for sx in (-1, 1):
                self.box((cx + sx * (w / 2 + 0.05), cy, (cz + h / 2) / 2), (0.12, 0.12, cz + h / 2), pm)

    # ------------------------------------------------------------------ merge / build
    def extend(self, other, offset=(0, 0, 0), rot=0.0, scale=1.0):
        with self.at(offset, rot=rot, scale=scale):
            base = len(self.verts)
            for v in other.verts:
                self.verts.append(self.matrix @ v)
            for f in other.faces:
                self.faces.append(tuple(i + base for i in f))
            for f, uv in other.uvs.items():
                self.uvs[frozenset(i + base for i in f)] = {i + base: c for i, c in uv.items()}
            self.face_mats.extend(other.face_mats)
            self.face_smooth.extend(other.face_smooth)

    def bounds(self):
        xs = [v.x for v in self.verts]
        ys = [v.y for v in self.verts]
        zs = [v.z for v in self.verts]
        return (min(xs), min(ys), min(zs)), (max(xs), max(ys), max(zs))

    def build(self, name=None, collection=None, uv_scale=1.0):
        name = name or self.name
        mesh = bpy.data.meshes.new(name)
        mesh.from_pydata([tuple(v) for v in self.verts], [], self.faces)
        # material slots in first-use order
        order = []
        index = {}
        for m in self.face_mats:
            if m not in index:
                index[m] = len(order)
                order.append(m)
        for m in order:
            mesh.materials.append(blend.material(m))
        mesh.polygons.foreach_set("material_index", [index[m] for m in self.face_mats])
        mesh.polygons.foreach_set("use_smooth", self.face_smooth)
        if self.colors:
            # per-corner byte colours: the FBX exporter writes the active colour attribute
            layer = mesh.color_attributes.new("Col", "BYTE_COLOR", "CORNER")
            white = (1.0, 1.0, 1.0, 1.0)
            for loop in mesh.loops:
                layer.data[loop.index].color = self.colors.get(loop.vertex_index, white)
            mesh.color_attributes.active_color = layer
            try:
                mesh.color_attributes.render_color_index = 0
            except Exception:  # noqa: BLE001
                pass
        blend.box_uv(mesh, uv_scale)
        own_uvs = self.own_uvs()
        if own_uvs:
            data = mesh.uv_layers["UVMap"].data
            for poly in mesh.polygons:
                own = own_uvs.get(frozenset(poly.vertices))
                if own:
                    for loop, vert in zip(poly.loop_indices, poly.vertices):
                        u, v = own[vert]
                        data[loop].uv = (u * uv_scale, v * uv_scale)
        mesh.update()
        obj = bpy.data.objects.new(name, mesh)
        (collection or bpy.context.scene.collection).objects.link(obj)
        return obj
