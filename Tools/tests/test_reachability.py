"""Tests for the walk-in reachability audit's pure parts (Tools/world/navgrid.py, check_reachability.py).

Synthetic triangle scenes only - the full world check (it needs the exported meshes) is not run here.
Needs numpy (the audit's only dependency).  With a C++ compiler the scenes run on navgrid.cpp, and NativeTests holds
that to the bits of the numpy version; without one they run on numpy.
"""

from __future__ import annotations

import json
import os
import struct
import sys
import tempfile
import types
import unittest
import unittest.mock
import zlib
from pathlib import Path

import numpy as np

WORLD = Path(__file__).resolve().parents[1] / "world"
sys.path[:0] = [str(WORLD), str(Path(__file__).resolve().parent)]

import check_reachability as CR  # noqa: E402
import cxx  # noqa: E402
import fbx_lite  # noqa: E402
import native  # noqa: E402
import navgrid as NG  # noqa: E402


def quad(x0, y0, x1, y1, z):
    """Horizontal rectangle as two upward-facing triangles."""
    return [[(x0, y0, z), (x1, y0, z), (x1, y1, z)], [(x0, y0, z), (x1, y1, z), (x0, y1, z)]]


def box(x0, y0, z0, x1, y1, z1):
    """Closed axis-aligned box (12 triangles, outward normals)."""
    p = [(x0, y0, z0), (x1, y0, z0), (x1, y1, z0), (x0, y1, z0), (x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1)]
    faces = [(0, 2, 1), (0, 3, 2), (4, 5, 6), (4, 6, 7), (0, 1, 5), (0, 5, 4), (1, 2, 6), (1, 6, 5), (2, 3, 7),
             (2, 7, 6), (3, 0, 4), (3, 4, 7)]
    return [[p[a], p[b], p[c]] for a, b, c in faces]


def field(tris, size=(6.0, 4.0, 4.0), cs=0.1, agent=NG.Agent()):
    t = np.asarray(tris, np.float64)
    return NG.build_field(t, np.zeros(len(t), np.int8), np.array([0.0, 0.0, -0.5]), np.array(size), cs, agent)


def reach(f, a, b, origin=(0.0, 0.0, -0.5)):
    o = np.asarray(origin)
    ia = f.snap(*(np.asarray(a) - o), reach=0.3, dz=0.3)
    ib = f.snap(*(np.asarray(b) - o), reach=0.3, dz=0.3)
    if ia < 0 or ib < 0:
        return False
    return bool(f.flood([ia])[ib])


def wall_with_gap(gap, x=3.0, y0=0.0, y1=4.0, h=3.0):
    """A wall across the room at x (0.2 m thick) with a doorway of width `gap` centred at y = 2."""
    a, b = 2.0 - gap / 2, 2.0 + gap / 2
    return box(x - 0.1, y0, 0.0, x + 0.1, a, h) + box(x - 0.1, b, 0.0, x + 0.1, y1, h)


class NavgridTests(unittest.TestCase):
    def test_open_floor_is_connected(self):
        f = field(quad(0, 0, 6, 4, 0.0))
        self.assertTrue(reach(f, (1.0, 2.0, 0.0), (5.0, 2.0, 0.0)))

    def test_wall_separates_and_doorway_connects(self):
        floor = quad(0, 0, 6, 4, 0.0)
        self.assertFalse(reach(field(floor + wall_with_gap(0.0)), (1.0, 2.0, 0.0), (5.0, 2.0, 0.0)))
        self.assertFalse(reach(field(floor + wall_with_gap(0.5)), (1.0, 2.0, 0.0), (5.0, 2.0, 0.0)))
        self.assertTrue(reach(field(floor + wall_with_gap(1.0)), (1.0, 2.0, 0.0), (5.0, 2.0, 0.0)))

    def test_step_height_limit(self):
        for rise, ok in ((0.40, True), (0.55, False)):
            tris = quad(0, 0, 3, 4, 0.0) + box(3, 0, 0.0, 6, 4, rise)
            self.assertEqual(reach(field(tris), (1.0, 2.0, 0.0), (5.0, 2.0, rise)), ok, rise)

    def test_low_ceiling_blocks(self):
        floor = quad(0, 0, 6, 4, 0.0)
        for zc, ok in ((2.1, True), (1.6, False)):
            lintel = box(2.8, 0.0, zc, 3.2, 4.0, zc + 0.3)          # a beam across the whole room
            self.assertEqual(reach(field(floor + lintel), (1.0, 2.0, 0.0), (5.0, 2.0, 0.0)), ok, zc)

    def test_small_hole_is_bridged_large_is_not(self):
        for gap, ok in ((0.2, True), (0.8, False)):
            tris = quad(0, 0, 3 - gap / 2, 4, 0.0) + quad(3 + gap / 2, 0, 6, 4, 0.0)
            self.assertEqual(reach(field(tris), (1.0, 2.0, 0.0), (5.0, 2.0, 0.0)), ok, gap)

    def test_npc_radius_mask_is_less_strict(self):
        # a 0.75 m corridor between two walls: wider than the 36 cm NPC needs on a fine grid, narrower than the
        # 38 cm player
        tris = quad(0, 0, 6, 4, 0.0) + box(0, 0, 0, 6, 1.625, 3.0) + box(0, 2.375, 0, 6, 4, 3.0)
        f = field(tris, cs=0.025)
        i = f.snap(3.0, 2.0, 0.5, reach=0.05, dz=0.3, standable=False)
        self.assertGreaterEqual(i, 0)
        self.assertFalse(bool(f.stand[i]))
        self.assertTrue(bool(f.stand_mask(0.36)[i]))
        self.assertGreaterEqual(f.snap(3.0, 2.0, 0.5, reach=0.05, dz=0.3, stand=f.stand_mask(0.36)), 0)

    def test_components_count_separate_rooms(self):
        f = field(quad(0, 0, 6, 4, 0.0) + wall_with_gap(0.0))
        lab, n = f.components(f.stand & (np.abs(f.fz - 0.5) < 0.1))     # the floor (not the top of the wall)
        self.assertEqual(n, 2)

    def test_thin_wall_does_not_leak(self):
        # walls 0.2 and 0.3 m thick read like a bridgeable gap between their face columns; the floors beside
        # them must still get the radius test (regression: the flood used to walk through such walls)
        for t in (0.2, 0.3):
            tris = quad(0, 0, 6, 4, 0.0) + box(3.0 - t / 2, 0.0, 0.0, 3.0 + t / 2, 4.0, 3.0)
            self.assertFalse(reach(field(tris), (1.0, 2.0, 0.0), (5.0, 2.0, 0.0)), t)


def heights(rng, w, d, cell, rise):
    """Bumpy ground of w x d metres: two triangles per cell."""
    nx, ny = int(w / cell), int(d / cell)
    z = rng.uniform(0.0, rise, (ny + 1, nx + 1))
    p = np.stack([*np.meshgrid(np.arange(nx + 1) * cell, np.arange(ny + 1) * cell), z], -1)
    a, b, c, e = p[:-1, :-1], p[:-1, 1:], p[1:, 1:], p[1:, :-1]
    return np.concatenate([np.stack([a, b, c], 2).reshape(-1, 3, 3), np.stack([a, c, e], 2).reshape(-1, 3, 3)])


def clutter(rng, n, w, d, steps):
    """n boxes, some of them turned, whose heights are whole numbers of `steps`: treads, tables, ceilings, slots."""
    out = []
    for _ in range(n):
        x, y, z = rng.uniform(0, w), rng.uniform(0, d), rng.integers(0, 24) * steps
        sx, sy, sz = rng.uniform(0.02, 2.5), rng.uniform(0.02, 2.5), rng.integers(1, 12) * steps
        b = np.asarray(box(-sx, -sy, 0.0, sx, sy, sz), np.float64)
        out.append(CR.rot_z(b, rng.choice([0.0, 90.0, rng.uniform(0, 360)])) + [x, y, z])
    return np.concatenate(out)


@cxx.needs_compiler("navgrid.cpp against navgrid.py")
class NativeTests(unittest.TestCase):
    """navgrid.cpp returns what the numpy version does, bit for bit."""

    ARRAYS = ("scol", "sbot", "stop", "skey", "fcol", "fz", "fceil", "fsrc", "fkey", "fi", "fj", "nb", "edge", "stand")

    @classmethod
    def setUpClass(cls):
        if os.environ.get("DAI_NATIVE") == "off":
            raise unittest.SkipTest("DAI_NATIVE=off")
        if native.load() is None:
            raise AssertionError("navgrid.cpp does not build")

    def same(self, a, b, what=""):
        a, b = np.asarray(a), np.asarray(b)
        self.assertEqual((a.dtype, a.shape), (b.dtype, b.shape), what)
        self.assertEqual(a.tobytes(), b.tobytes(), what)

    def compare(self, tris, size, cs=0.1, seed=0, origin=(0.0, 0.0, -1.0), rounds=6):
        rng = np.random.default_rng(seed)
        tris = np.asarray(tris, np.float64)
        src = rng.integers(0, 3, len(tris)).astype(np.int8)
        o, agent = np.asarray(origin), NG.Agent()
        shape = tuple(int(np.ceil(s / cs)) for s in size[:2])
        a = NG.Field(NG.rasterize(tris - o, src, shape, cs, agent.slope), shape, cs, agent)
        b = NG.build_field(tris, src, o, np.asarray(size), cs, agent)
        self.assertIsInstance(b, NG.NativeField)
        self.assertGreater(a.n, 0)
        self.assertEqual(a.n, b.n)
        for name in self.ARRAYS:
            self.same(getattr(a, name), getattr(b, name), name)
        self.same(a.neighbours(1.0), b.neighbours(1.0), "neighbours")
        loose = a.stand_mask(0.2)
        for radius, mask in ((0.2, loose), (0.36, a.stand_mask(0.36)), (0.45, a.stand_mask(0.45))):
            self.same(mask, b.stand_mask(radius), radius)
        self.same(a.roofed(), b.roofed())
        self.same(a.roofed(2.5, 1), b.roofed(2.5, 1))
        some = np.sort(rng.integers(0, a.n, 50))
        for x, y in zip(a.take(some), b.take(some)):
            self.same(x, y, "take")
        self.same(a.links(some), b.links(some), "links")

        masks = [a.stand, a.stand & (a.fsrc == 1), rng.random(a.n) < 0.7, np.zeros(a.n, bool)]
        for mask in masks:
            for x, y in zip(a.sheets(mask), b.sheets(mask)):
                self.same(x, y, "sheets")
            self.assertEqual(a.largest(mask), b.largest(mask))
            self.assertEqual(a.path_stats(mask), b.path_stats(mask))
        self.same(a.components(masks[2])[0], b.components(masks[2])[0], "components")

        for k in range(rounds):
            seeds = rng.integers(0, a.n, 1 + k)
            for stand in (None, loose, rng.random(a.n) < 0.8):
                self.same(a.flood(seeds, stand), b.flood(seeds, stand), "flood")
            before = a.stand & (rng.random(a.n) < 0.2)
            self.same(a.flood(seeds, seen=before.copy()), b.flood(seeds, seen=before.copy()), "flood on")
            goals = rng.integers(-1, a.n, 3)
            self.same(a.reaches(seeds[0], goals, loose), b.reaches(seeds[0], goals, loose), "reaches")
            x, y, z = (float(v) for v in rng.uniform(0, size))
            for stand in (None, loose):
                self.assertEqual(a.snap(x, y, z, 1.0, 1.5, stand=stand), b.snap(x, y, z, 1.0, 1.5, stand=stand))
            self.assertEqual(a.snap(x, y, z, 0.4, 9.0, standable=False), b.snap(x, y, z, 0.4, 9.0, standable=False))
            self.same(a.window(x, y, z, 1.3, 2.0), b.window(x, y, z, 1.3, 2.0), "window")

        start = a.flood([a.largest(a.stand)] if a.stand.any() else [])
        sheets = 0
        for step in (None, 1.0):
            sa, sb = start.copy(), start.copy()
            ra, rb = a.relaxed(sa, loose, step), b.relaxed(sb, loose, step)
            self.same(sa, sb, "relaxed")
            self.same(ra.count, rb.count, "sheet sizes")
            self.same(ra.first, rb.first, "sheet starts")
            self.same(ra.depth.astype(np.int64), rb.depth, "sheet depths")
            sheets += len(ra.first)
            for k in range(min(len(ra.first), 40)):
                self.same(ra.route(ra.first[k]), rb.route(rb.first[k]), "route")
        return a, sheets

    def test_rooms(self):
        floor = quad(0, 0, 6, 4, 0.0)
        for gap in (0.0, 0.7, 1.0):
            self.compare(floor + wall_with_gap(gap) + box(1, 1, 0, 1.4, 1.4, 0.4), (6.0, 4.0, 5.0))

    def test_clutter(self):
        # 15 cm steps make chains of treads and links that only go one way; 2 cm ones sit on the merge gap itself
        found = 0
        for seed, steps in enumerate((0.15, 0.02, 0.23, 0.01)):
            rng = np.random.default_rng(seed)
            tris = np.concatenate([quad(0, 0, 9, 8, 0.0), clutter(rng, 60, 9, 8, steps)])
            found += self.compare(tris, (9.0, 8.0, 9.0), seed=seed)[1]
        self.assertGreater(found, 0)                         # sheets that only a relaxed envelope gets to

    def test_gaps_at_the_merge_limit(self):
        # Sheets stacked at the merge gap itself.  numpy adds 8192 m per occupied column before it compares, so in a
        # grid this large the rounding of that sum (to 60 nm) decides whether 1342177 or 1342178 / 2^26 = 0.02 m, short
        # by 4 nm or over by 11, is a gap.  Only near the bottom does float32 hold heights that fine.
        rng = np.random.default_rng(9)
        tris = list(quad(0, 0, 22, 20, -1.0))
        for x in range(22):
            for y in range(20):
                steps = rng.choice([1342177, 1342178, 1600000], 10, p=[0.45, 0.45, 0.1])
                for h in np.cumsum(steps) / 2.0 ** 26 - 1.0:
                    tris += quad(x, y, x + 1, y + 1, h)
        self.compare(tris, (22.0, 20.0, 4.0), rounds=1)

    def test_fine_grid(self):
        # the disc of the capsule spans hundreds of columns here, and the triangles stick out of the box on all sides
        rng = np.random.default_rng(5)
        tris = np.concatenate([heights(rng, 6, 6, 1.0, 0.5), clutter(rng, 25, 6, 6, 0.15)])
        self.compare(tris, (1.6, 1.3, 6.0), 0.025, origin=(1.7, 1.9, 0.1))

    def test_open_ground(self):
        # large enough for threads, for smooth tiles and for flooding by sets instead of floor by floor
        rng = np.random.default_rng(6)
        tris = np.concatenate([heights(rng, 36, 33, 3.0, 0.6), clutter(rng, 40, 36, 33, 0.15)])
        a, _ = self.compare(tris, (36.0, 33.0, 9.0), rounds=2)
        self.assertGreater(a.nx * a.ny, 100000)
        self.assertGreater(NG.build_field(tris, np.zeros(len(tris), np.int8), np.array([0, 0, -1.0]),
                                          np.array([36.0, 33.0, 9.0])).smooth_share(), 0.2)

    def test_degenerate_input(self):
        flat = [[(1, 1, 0), (2, 1, 0), (3, 1, 0)], [(1, 1, 1), (1, 1, 1), (1, 1, 1)]]
        self.compare(quad(0, 0, 3, 3, 0.0) + flat, (3.0, 3.0, 3.0))
        none = NG.build_field(np.zeros((0, 3, 3)), np.zeros(0, np.int8), np.zeros(3), np.array([2.0, 2.0, 2.0]))
        self.assertEqual((none.n, none.snap(1, 1, 0), none.largest(none.stand), len(none.fz)), (0, -1, -1, 0))
        with self.assertRaises(ValueError):
            field(quad(0, 0, 3, 3, 4200.0))

    def test_triangles_of_a_region(self):
        rng = np.random.default_rng(7)
        mesh, hull = clutter(rng, 30, 20, 20, 0.15), np.asarray(box(-1, -2, 0, 1, 2, 2.6), np.float64)
        items = np.column_stack([rng.uniform(-500, 2500, (40, 3)), rng.uniform(-180, 180, 40), rng.uniform(0.5, 2, 40)])
        lo, hi = np.array([2.0, 3.0, -1.0]), np.array([14.0, 12.0, 9.0])
        soups = [NG.Soup(lo, hi), NG.soup(lo, hi)]
        for s in soups:
            for k, (name, yaw) in enumerate((("a", 0.0), ("a", 33.0), ("far", 0.0), ("b", -90.0), ("a", 5.0))):
                x = {"far": 900.0, "b": 0.0}.get(name, k)
                s.add(mesh, yaw, np.array([x, 20.0 if name == "b" else 1.0, 0.5]), k % 3, name)
            s.add_props(hull, items, 2, "box")
            s.finish()
        a, b = soups
        self.assertIsInstance(b, NG.NativeSoup)
        self.assertEqual((a.names, a.names), (b.names, ["a", "b", "a", "box"]))
        for name in ("tris", "cls", "ids"):
            self.same(getattr(a, name), getattr(b, name), name)
        for _ in range(20):
            p, q = np.sort(rng.uniform(-1, 16, (2, 3)), axis=0)
            self.same(a.select(p, q), b.select(p, q), "select")
        for yaw in (0.0, 33.0):
            t = CR.rot_z(mesh, yaw) + [1.0, 2.0, 3.0]
            lo, hi = NG.placed_bounds(mesh, yaw, np.array([1.0, 2.0, 3.0]))
            self.same(np.array([lo, hi]), np.array([t.min((0, 1)), t.max((0, 1))]), "bounds")
        for _ in range(30):
            o, d = rng.uniform(0, 14, 3), rng.normal(size=3)
            fast = CR.ray_hits(o, d, a.tris, 20.0)
            with unittest.mock.patch.object(native, "load", lambda: None):
                self.assertAlmostEqual(fast, CR.ray_hits(o, d, a.tris, 20.0), places=9)

    def test_buried_floors(self):
        rng = np.random.default_rng(8)
        hull = np.asarray(box(-1.2, -2.0, 0.0, 1.2, 2.0, 2.6), np.float64)
        items = np.column_stack([rng.uniform(0, 1500, 12), -rng.uniform(0, 1500, 12), rng.uniform(-50, 50, 12),
                                 rng.uniform(-180, 180, 12), rng.uniform(0.5, 1.5, 12)])

        class Stub:
            props = [("SM_Box", items)]

            def hull_parts(self, name):
                return [CR.hull_planes(hull), CR.hull_planes(hull + [3.0, 0.0, 0.0])]
        tris, src = np.asarray(quad(0, 0, 15, 15, 0.0) + quad(0, 0, 15, 15, 2.0), np.float64), np.zeros(4, np.int8)
        o, agent = np.array([0.0, 0.0, -1.0]), NG.Agent()
        a = NG.Field(NG.rasterize(tris - o, src, (150, 150), 0.1, agent.slope), (150, 150), 0.1, agent)
        b = NG.build_field(tris, src, o, np.array([15.0, 15.0, 5.0]))
        out = CR.World.buried_floors(Stub(), a, o)
        self.assertTrue(out.any() and not out.all())
        self.same(out, CR.World.buried_floors(Stub(), b, o), "buried")


def fbx_node(name, props=b"", count=0, kids=(), at=0):
    """A binary FBX (7.4) node that starts at byte `at` of the file."""
    head = 13 + len(name)
    body = props
    for kid in kids:
        body += kid(at + head + len(body))
    if kids:
        body += bytes(13)
    return struct.pack("<IIIB", at + head + len(body), count, len(props), len(name)) + name + body


def fbx_array(kind, values, packed):
    raw = np.asarray(values, {"d": "<f8", "i": "<i4"}[kind]).tobytes()
    data = zlib.compress(raw) if packed else raw
    return kind.encode() + struct.pack("<III", len(values), packed, len(data)) + data


class FbxLiteTests(unittest.TestCase):
    """The reader on a file written by hand: a square and a five-sided polygon, packed and plain."""

    POINTS = [[0, 0, 0], [1, 0, 0], [1, 1, 0], [0, 1, 0], [0.5, 2, 1.5]]

    def write(self, folder, scale=1.0):
        def node(*a, **k):
            return lambda at: fbx_node(*a, **k, at=at)

        def text(t):
            return b"S" + struct.pack("<I", len(t)) + t

        def number(v):
            return b"L" + struct.pack("<q", v)
        setting = node(b"P", text(b"Lcl Scaling") + text(b"Lcl Scaling") + text(b"") + text(b"A")
                       + b"".join(b"D" + struct.pack("<d", scale) for _ in range(3)), 7)
        other = node(b"P", text(b"RotationOrder") + text(b"enum"), 2)
        kids, links = [], []
        for k, (name, index) in enumerate(((b"Wall", [0, 1, 2, -4]), (b"UCX_Wall_00", [0, 1, 2, 4, -4, 0, 1, -3]))):
            kids.append(node(b"Geometry", number(10 + k) + text(b"g\0\1Geometry"), 2, [
                node(b"Vertices", fbx_array("d", np.ravel(self.POINTS), k), 1), node(b"Normals", b"", 0),
                node(b"PolygonVertexIndex", fbx_array("i", index, 1 - k), 1)]))
            kids.append(node(b"Model", number(20 + k) + text(name + b"\0\1Model"), 2,
                             [node(b"Properties70", b"", 0, [other, setting])]))
            links.append(node(b"C", text(b"OO") + number(10 + k) + number(20 + k), 3))
        data = b"Kaydara FBX Binary  \0\x1a\0" + struct.pack("<I", 7400)
        for top in (node(b"Objects", kids=kids), node(b"Connections", kids=links)):
            data += top(len(data))
        path = Path(folder) / "a.fbx"
        path.write_bytes(data + bytes(200))
        return path

    def test_meshes(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = self.write(tmp)
            wall, hull = fbx_lite.read_meshes(path)
            only = fbx_lite.read_meshes(path, lambda name: name.startswith("UCX_"))
        self.assertEqual((wall[0], hull[0], [m[0] for m in only]), ("Wall", "UCX_Wall_00", ["UCX_Wall_00"]))
        for mesh in (wall, hull, only[0]):
            self.assertEqual(mesh[1].tolist(), self.POINTS)
        self.assertEqual(wall[2].tolist(), [[0, 1, 2], [0, 2, 3]])
        self.assertEqual(sorted(hull[2].tolist()), [[0, 1, 2], [0, 1, 2], [0, 2, 4], [0, 4, 3]])

    def test_refusals(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaisesRegex(fbx_lite.FbxError, "scale"):
                fbx_lite.read_meshes(self.write(tmp, 2.0))
            for data in (b"", b"; FBX 7.4.0 project file"):
                (Path(tmp) / "b.fbx").write_bytes(data)
                with self.assertRaises(fbx_lite.FbxError):
                    fbx_lite.read_meshes(Path(tmp) / "b.fbx")


class AuditHelperTests(unittest.TestCase):
    def test_ue_round_trip(self):
        p = np.array([12.5, -3.25, 4.0])
        self.assertTrue(np.allclose(CR.from_ue(CR.to_ue(p)), p))
        self.assertEqual(CR.to_ue([1.0, 2.0, 3.0]), [100.0, -200.0, 300.0])

    def test_rot_z(self):
        q = CR.rot_z(np.array([1.0, 0.0, 0.5]), 90.0)
        self.assertTrue(np.allclose(q, [0.0, 1.0, 0.5]))

    def test_ray_hits(self):
        tris = np.asarray(box(2.0, -1.0, -1.0, 3.0, 1.0, 1.0), np.float64)
        d = CR.ray_hits(np.zeros(3), np.array([1.0, 0.0, 0.0]), tris, 10.0)
        self.assertAlmostEqual(d, 2.0, places=6)
        self.assertEqual(CR.ray_hits(np.zeros(3), np.array([-1.0, 0.0, 0.0]), tris, 10.0), 10.0)

    def test_measure_door(self):
        # 0.9 x 2.1 m opening in a wall along x (door yaw 0: the wall runs along x, its normal is y)
        w, h = 0.9, 2.1
        wall = box(-3.0, -0.1, 0.0, -w / 2, 0.1, 3.0) + box(w / 2, -0.1, 0.0, 3.0, 0.1, 3.0) + \
            box(-w / 2, -0.1, h, w / 2, 0.1, 3.0) + quad(-3.0, -1.0, 3.0, 1.0, 0.0)
        cw, ch = CR.measure_door(np.zeros(3), 0.0, 1.0, 2.2, np.asarray(wall, np.float64))
        self.assertAlmostEqual(cw, w, places=3)
        self.assertAlmostEqual(ch, h, places=3)

    def test_storeys_merge_close_levels(self):
        f = field(quad(0, 0, 6, 4, 0.0) + quad(0, 0, 6, 4, 0.5) + quad(0, 0, 6, 4, 3.0), size=(6.0, 4.0, 6.0))
        st = CR.storeys(f, f.stand)
        self.assertEqual(len(st), 2)                     # 0.0 and 0.5 are one storey (STOREY_BAND), 3.0 another

    def test_accept_list_matches_boxes(self):
        acc = {"town": [{"box": [0, 0, 0, 2, 2, 2], "reason": "sealed void"}]}
        self.assertEqual(CR.accepted(acc, "town", np.array([1.0, 1.0, 1.0])), "sealed void")
        self.assertIsNone(CR.accepted(acc, "town", np.array([3.0, 1.0, 1.0])))
        self.assertIsNone(CR.accepted(acc, "other", np.array([1.0, 1.0, 1.0])))

    def test_a_closed_room_is_accepted_from_the_region_next_door_too(self):
        acc = {"_doc": "x", "town": [{"box": [0, 0, 0, 2, 2, 2], "reason": "sealed void"}], "gone": [{"box": [0] * 6, "reason": "-"}]}
        world = types.SimpleNamespace(statics=[{"group": "town", "pos": np.array([100.0, 50.0, 5.0]), "yaw_b": 90.0}])
        # the town is turned by 90 degrees: its x runs along the island's y
        self.assertEqual(CR.accepted_next_door(world, acc, "bridges", (99.0, 51.0, 6.0)), "town: sealed void")
        self.assertIsNone(CR.accepted_next_door(world, acc, "bridges", (101.0, 51.0, 6.0)))
        self.assertIsNone(CR.accepted_next_door(world, acc, "town", (99.0, 51.0, 6.0)))         # (asked for itself already)

    def test_accept_ring_matches_annulus(self):
        acc = {"arena": [{"ring": [0, 0, 2, 4, 0, 1], "reason": "hollow under the stands"}]}
        self.assertEqual(CR.accepted(acc, "arena", np.array([0.0, 3.0, 0.5])), "hollow under the stands")
        self.assertIsNone(CR.accepted(acc, "arena", np.array([1.0, 0.0, 0.5])))      # inside the inner radius
        self.assertIsNone(CR.accepted(acc, "arena", np.array([0.0, 3.0, 1.5])))      # above the band

    def test_shipped_accept_list_is_well_formed(self):
        if not CR.ACCEPT.exists():
            self.skipTest("no accept list")
        data = json.loads(CR.ACCEPT.read_text(encoding="utf-8"))
        for group, entries in data.items():
            if group.startswith("_"):
                continue
            for e in entries:
                self.assertGreater(len(e["reason"]), 20, (group, e))
                if "ring" in e:
                    r = e["ring"]
                    self.assertEqual(len(r), 6, group)
                    self.assertTrue(0 <= r[2] <= r[3] and r[4] <= r[5], (group, r))
                    continue
                self.assertEqual(len(e["box"]), 6, group)
                self.assertTrue(all(e["box"][k] <= e["box"][k + 3] for k in range(3)), (group, e["box"]))


class HullTests(unittest.TestCase):
    """Floors inside a prop's convex collision hull (solid in Unreal) are not floors."""

    def test_hull_planes_box(self):
        h = CR.hull_planes(np.asarray(box(0, 0, 0, 2, 6, 2.6), np.float64))
        self.assertIsNotNone(h)
        nrm, d, lo, hi = h
        inside = np.all(np.array([1.0, 3.0, 0.05]) @ nrm.T - d < 0)
        outside = np.all(np.array([3.0, 3.0, 0.05]) @ nrm.T - d < 0)
        self.assertTrue(inside)
        self.assertFalse(outside)
        self.assertTrue(np.allclose(lo, [0, 0, 0]) and np.allclose(hi, [2, 6, 2.6]))

    def test_hull_planes_rejects_non_convex(self):
        # an L-shaped prism (two boxes sharing a face) is not one convex body
        tris = box(0, 0, 0, 2, 1, 1) + box(0, 1, 0, 1, 2, 1)
        self.assertIsNone(CR.hull_planes(np.asarray(tris, np.float64)))

    def test_buried_floors_under_a_container(self):
        # a 2.6 m tall closed box (a shipping container's UCX hull) on an open floor: its sides wall in a
        # standable sheet of floor that Unreal treats as solid
        floor = quad(0, 0, 6, 8, 0.0)
        hull = box(-1.2, -3.0, 0.0, 1.2, 3.0, 2.6)                       # hull in the prop's own frame
        pos = np.array([3.0, 4.0, 0.0])
        f = field(floor + [[tuple(np.asarray(v) + pos) for v in t] for t in hull], size=(6.0, 8.0, 4.0))
        inside = f.snap(3.0, 4.0, 0.5, reach=0.2, dz=0.3)
        self.assertGreaterEqual(inside, 0)                               # before: a closed 'room' under the hull

        class Stub:
            props = [("SM_Box", np.array([[pos[0] * 100.0, -pos[1] * 100.0, 0.0, 0.0, 1.0]]))]

            def hull_parts(self, name):
                return [CR.hull_planes(np.asarray(hull, np.float64))]
        buried = CR.World.buried_floors(Stub(), f, np.array([0.0, 0.0, -0.5]))
        self.assertTrue(buried[inside])
        outside = f.snap(0.5, 4.0, 0.5, reach=0.2, dz=0.3)
        self.assertGreaterEqual(outside, 0)
        self.assertFalse(buried[outside])


class OpenAirLocationTests(unittest.TestCase):
    """A zone without collision geometry of its own (the lake) is audited, not skipped."""

    def world(self, wall=False):
        w = CR.World.__new__(CR.World)
        ground = quad(-60, -60, 60, 60, 0.0)
        if wall:                                                         # between the arrival and the sign
            ground = ground + box(-0.5, -60, -1.0, 0.5, 60, 4.0)
        w.props, w.assets = [], {}
        w._mesh = {("SM_Ground", False): np.asarray(ground, np.float64), ("SM_Hut", False): np.zeros((0, 3, 3))}
        w.statics = [dict(mesh=m, group=g, cls=NG.SRC_TERRAIN, pos=np.zeros(3), yaw_b=0.0, bounds=None)
                     for m, g in (("SM_Ground", "terrain"), ("SM_Hut", "village"))]
        spawn = {"loc": [-1000.0, 0.0, 100.0], "yaw": 0.0}
        w.layout = {"zones": [dict(id=i, parent=p, center=[0.0, 0.0, 0.0], yaw=0.0, spawn=spawn)
                              for i, p in (("village", ""), ("lake", ""), ("village_hall", "village"))],
                    "npcs": [dict(group="lake", name="Angler", loc=[-800.0, 300.0, 95.0], points=[])],
                    "interacts": [dict(group="lake", title="Lake sign", loc=[1000.0, 0.0, 50.0], radius=300.0)],
                    "doors": []}
        w.world = {"anchors": {}, "portals": {}}
        return w

    def test_zone_without_statics_is_listed(self):
        self.assertEqual(CR.location_groups(self.world()), ["village", "lake"])

    def test_its_marks_are_checked(self):
        r = CR.audit_location(self.world(), "lake", 0.2, print, {})
        self.assertIsNotNone(r)
        self.assertEqual(r["failures"], [])
        self.assertTrue(any("marks: 2/2" in ln for ln in r["lines"]), r["lines"])

    def test_an_unreachable_mark_fails(self):
        r = CR.audit_location(self.world(wall=True), "lake", 0.2, print, {})
        self.assertEqual(len(r["failures"]), 1, r["failures"])
        self.assertIn("Lake sign", r["failures"][0])

    def test_every_shipped_zone_is_a_location(self):
        layout = json.loads((CR.SRC / "Data" / "layout.json").read_text(encoding="utf-8"))
        w = self.world()
        w.layout = layout
        zones = {z["id"] for z in layout["zones"] if not z.get("parent")}
        self.assertLessEqual(zones, set(CR.location_groups(w)))


if __name__ == "__main__":
    unittest.main()
