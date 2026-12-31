"""The geometry kernel under every test_world_*.py, against a slow and obvious calculation of the same answers, so that
what those tests say about the island can be believed."""

import concurrent.futures
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import cxx  # noqa: E402

if cxx.compiler():
    sys.path.insert(0, str(HERE.parent / "worldtest"))
    import engine
    import kernel


def quad(a, b, c, d):
    return [[a, b, c], [a, c, d]]


def square(half=100.0, z=0.0):
    """A floor that is seen from above: (b - a) x (c - a) points out of the front, as fbx.py returns corners."""
    return np.array(quad((-half, -half, z), (half, -half, z), (half, half, z), (-half, half, z)), np.float32)


def scene(meshes, items, flags=(0,)):
    """meshes: corner arrays; items: (mesh, mask, 4x3 matrix[, material])."""
    blocks = [kernel.mesh_block(m, np.zeros(len(m)), 1) for m in meshes]
    return kernel.Scene(blocks, [i[0] for i in items], [i[1] for i in items], np.array([i[2] for i in items], float).reshape(-1, 4, 3),
                        [[0]] * len(meshes), list(flags))


def placed(location=(0, 0, 0), rotation=(0, 0, 0), scale=(1, 1, 1)):
    return np.vstack([[location], np.array(engine.axes(rotation)) * np.array(scale, float)[:, None]])


def brute_rays(tris, origin, direction):
    """Distance of the first triangle of tris (T, 3, 3) along each ray, and which."""
    best, which = np.full(len(origin), np.inf), np.full(len(origin), -1)
    e1, e2 = tris[:, 1] - tris[:, 0], tris[:, 2] - tris[:, 0]
    for i, (o, d) in enumerate(zip(origin, direction)):
        p = np.cross(d, e2)
        det = (e1 * p).sum(1)
        with np.errstate(divide="ignore", invalid="ignore"):
            s = o - tris[:, 0]
            u = (s * p).sum(1) / det
            q = np.cross(s, e1)
            v = (q @ d) / det
            t = (e2 * q).sum(1) / det
        ok = (u >= 0) & (v >= 0) & (u + v <= 1) & (t > 0) & np.isfinite(t)
        if ok.any():
            t = np.where(ok, t, np.inf)
            which[i], best[i] = t.argmin(), t.min()
    return best, which


def point_triangle(p, a, b, c):
    """Distance from p to a triangle: to its plane if p lies over it, else to the nearest edge."""
    n = np.cross(b - a, c - a)
    n /= np.linalg.norm(n)
    foot = p - n * ((p - a) @ n)
    if all(np.cross(y - x, foot - x) @ n >= 0 for x, y in ((a, b), (b, c), (c, a))):
        return abs((p - a) @ n)
    return min(np.linalg.norm(p - (x + (y - x) * np.clip((p - x) @ (y - x) / ((y - x) @ (y - x)), 0, 1)))
               for x, y in ((a, b), (b, c), (c, a)))


@unittest.skipUnless(cxx.compiler(), "no C++ compiler")
class KernelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        rng = cls.rng = np.random.default_rng(7)
        # four meshes of random triangles, sixty of them placed any way round, some mirrored, some flat
        cls.meshes = [(rng.uniform(-60, 60, (n, 1, 3)) + rng.normal(0, 14, (n, 3, 3))).astype(np.float32) for n in (1, 7, 60, 400)]
        cls.items = []
        for i in range(60):
            scale = rng.uniform(0.3, 2.5, 3) * rng.choice([1, 1, 1, -1], 3)
            cls.items.append((i % 4, 1 << (i % 3), placed(rng.uniform(-400, 400, 3), rng.uniform(-180, 180, 3), scale)))
        cls.scene = scene(cls.meshes, cls.items)
        world, owner, local = [], [], []
        for i, (m, _, t) in enumerate(cls.items):
            world.append(cls.meshes[m].astype(float) @ t[1:] + t[0])
            owner += [i] * len(cls.meshes[m])
            local += range(len(cls.meshes[m]))
        cls.world, cls.owner, cls.local = np.concatenate(world), np.array(owner), np.array(local)

    def test_rays_hit_what_a_loop_over_every_triangle_hits(self):
        n = 1500
        o = self.rng.uniform(-500, 500, (n, 3))
        d = self.rng.normal(size=(n, 3))
        d[:60] = np.eye(3)[np.arange(60) % 3] * self.rng.choice([-1, 1], 60)[:, None]          # along the axes too
        d /= np.linalg.norm(d, axis=1)[:, None]
        for mask in (7, 2):
            keep = np.array([self.items[i][1] & mask != 0 for i in self.owner])
            want, which = brute_rays(self.world[keep], o, d)
            got = self.scene.rays(o, d, mask=mask)
            self.assertGreater(np.isfinite(want).sum(), n // 10)
            np.testing.assert_array_equal(got.hit, np.isfinite(want))
            h = got.hit
            np.testing.assert_allclose(got.distance[h], want[h], atol=0.02)
            same = got.item[h] == self.owner[keep][which[h]]
            self.assertGreater(same.mean(), 0.995)                       # (two surfaces may cross at the hit)
            np.testing.assert_array_equal(got.tri[h][same], self.local[keep][which[h]][same])
            any_hit = self.scene.rays(o, d, mask=mask, any_hit=True)
            np.testing.assert_array_equal(any_hit.hit, h)

    def test_normals_point_out_of_the_front_whatever_the_placement(self):
        for scale in ((1, 1, 1), (2, 1, 0.5), (-1, 1, 1), (1, 1, -1), (-1, -1, -1)):
            for rotation in ((0, 0, 0), (30, 70, 20)):
                with self.subTest(scale=scale, rotation=rotation):
                    t = placed((10, 20, 30), rotation, scale)
                    s = scene([square()], [(0, 1, t)])
                    front = np.linalg.inv(t[1:]) @ (0, 0, 1.0)           # normals go by the inverse transpose
                    front /= np.linalg.norm(front)
                    for side in (1, -1):
                        r = s.rays(t[0] + front * 50 * side, -front * side)
                        self.assertTrue(r.hit[0])
                        self.assertAlmostEqual(r.distance[0], 50, delta=1e-2)
                        np.testing.assert_allclose(r.normal[0], front, atol=1e-3)
                        self.assertEqual(r.back[0], side < 0)

    def test_closest_is_the_closest(self):
        n = 150
        p = self.rng.uniform(-450, 450, (n, 3))
        want = np.array([min(point_triangle(q, *t) for t in self.world[near]) if len(near) else np.inf
                         for q in p for near in [np.flatnonzero(np.linalg.norm(self.world - q, axis=2).min(1) < 160)]])
        got = self.scene.closest(p, reach=80.0, mask=7)
        inside = want < 80
        self.assertGreater(inside.sum(), n // 4)
        np.testing.assert_array_equal(got.hit, inside)
        np.testing.assert_allclose(got.distance[inside], want[inside], atol=0.02)
        np.testing.assert_allclose(np.linalg.norm(got.point - p, axis=1)[inside], want[inside], atol=0.02)

    def test_segments_are_as_near_as_their_nearest_point(self):
        n = 60
        a = self.rng.uniform(-400, 400, (n, 3))
        b = a + self.rng.normal(0, 60, (n, 3))
        got = self.scene.closest(a, b, reach=200.0, mask=7)
        steps = np.linspace(0, 1, 201)[:, None, None]
        points = (a + (b - a) * steps).reshape(-1, 3)
        dense = self.scene.closest(points, reach=250.0, mask=7).distance.reshape(201, n).min(0)
        gap = np.linalg.norm(b - a, axis=1) / 400                         # (half a sampling step)
        self.assertTrue(got.hit.sum() > n // 2)
        h = got.hit
        self.assertTrue(np.all(got.distance[h] <= dense[h] + 0.02))
        self.assertTrue(np.all(got.distance[h] >= dense[h] - gap[h] - 0.02))

    def test_far_limit_skip_and_empty(self):
        s = scene([square()], [(0, 1, placed()), (0, 1, placed((0, 0, -50)))])
        self.assertFalse(s.rays((0, 0, 40), (0, 0, -1), far=39.9).hit[0])
        self.assertTrue(s.rays((0, 0, 40), (0, 0, -1), far=40.1).hit[0])
        r = s.rays((5, 5, 40), (0, 0, -1), skip=0)
        self.assertEqual((r.item[0], round(float(r.distance[0]), 2)), (1, 90.0))
        self.assertFalse(s.rays((0, 0, 40), (0, 0, -1), mask=2).hit[0])
        self.assertEqual(len(s.rays(np.zeros((0, 3)), (0, 0, -1)).hit), 0)
        empty = scene([square()], [])
        self.assertFalse(empty.rays((0, 0, 1), (0, 0, -1)).hit[0])
        self.assertFalse(empty.closest((0, 0, 1)).hit[0])

    def test_skipping_an_item_leaves_what_lies_in_its_plane(self):
        """A crate stands on the floor with its bottom in the floor's plane: without the crate the floor is still there."""
        s = scene([square(), square(20)], [(0, 1, placed()), (1, 1, placed())])
        for item in (0, 1):
            r = s.rays((3, 5, 40), (0, 0, -1), skip=item)
            self.assertEqual((r.item[0], r.distance[0]), (1 - item, 40.0))
            self.assertTrue(s.rays((3, 5, 40), (0, 0, -1), skip=item, any_hit=True).hit[0])

    def test_the_number_of_threads_changes_nothing(self):
        o, d = self.rng.uniform(-500, 500, (2000, 3)), self.rng.normal(size=(2000, 3))
        one, many = (self.scene.rays(o, d, mask=7, threads=t) for t in (1, 4))
        np.testing.assert_array_equal(one.distance, many.distance)
        np.testing.assert_array_equal(one.item, many.item)

    def test_bounds_hold_every_item(self):
        for i, (lo, hi) in enumerate(self.scene.bounds):
            v = self.world[self.owner == i]
            self.assertTrue(np.all(v.min((0, 1)) >= lo - 0.01) and np.all(v.max((0, 1)) <= hi + 0.01))


@unittest.skipUnless(cxx.compiler(), "no C++ compiler")
class PictureTests(unittest.TestCase):
    """A camera 200 cm above a floor, looking straight down: every pixel can be worked out by hand."""
    DOWN = np.array([(0, 0, -1), (0, 1, 0), (1, 0, 0)], float)

    def look(self, meshes, items, flags=(0,), materials=None, **more):
        blocks = [kernel.mesh_block(m, np.zeros(len(m)), 1) for m in meshes]
        s = kernel.Scene(blocks, [i[0] for i in items], [1] * len(items), np.array([i[1] for i in items]),
                         [[m] for m in materials or [0] * len(meshes)], list(flags))
        return s.picture((0, 0, 200), self.DOWN, 90.0, (40, 40), **more)

    def test_depth_sides_and_sky(self):
        px = self.look([square(100)], [(0, placed())])
        seen = px["depth"] > 0
        self.assertEqual(seen.sum(), 400)                                # half of the width and of the height
        self.assertAlmostEqual(px["depth"][20, 20], 200 * np.sqrt(1 + 2 * 0.025 ** 2), places=2)
        self.assertTrue(np.all(px["item"][~seen] == -1))
        self.assertFalse(px["flags"].any())
        np.testing.assert_allclose(px["normal"][seen], [(0, 0, 1)] * 400, atol=0.01)
        flipped = [(0, placed(rotation=(0, 0, 180)))]
        self.assertTrue(np.all(self.look([square()], flipped)["flags"][seen] == kernel.BEHIND))
        self.assertFalse(self.look([square()], flipped, flags=(kernel.TWO_SIDED,))["flags"].any())

    def test_right_is_right_and_up_is_up(self):
        px = self.look([square(20)], [(0, placed((0, 100, 0)))])         # right of the picture is +y, up is +x
        ys, xs = np.nonzero(px["depth"])
        self.assertTrue(xs.min() > 20 and 15 < ys.mean() < 25)
        px = self.look([square(20)], [(0, placed((100, 0, 0)))])
        ys, xs = np.nonzero(px["depth"])
        self.assertTrue(ys.max() < 20 and 15 < xs.mean() < 25)

    def test_flicker_is_two_materials_in_one_plane(self):
        def fights(gap, materials=(0, 1), rotation=(0, 0, 0)):
            px = self.look([square(100), square(60)], [(0, placed()), (1, placed((0, 0, -gap), rotation))], flags=(0, 0), materials=materials)
            return int((px["flags"] & kernel.FIGHTS != 0).sum())
        self.assertGreater(fights(0.01), 100)
        self.assertEqual(fights(0.0), fights(0.01))                       # exactly one plane: no first and second
        self.assertEqual(fights(1.0), 0)
        self.assertEqual(fights(0.01, materials=(0, 0)), 0)              # the same material: nobody sees it
        self.assertEqual(fights(0.01, rotation=(0, 0, 180)), 0)          # turned away: the engine does not draw it

    def test_flicker_within_one_mesh(self):
        """A floor and a strip of another material in it, in one piece: also when both lie at the very same distance."""
        def fights(gap, slots=(0, 0, 1, 1)):
            both = np.concatenate([square(100), square(60) - (0, 0, gap)])
            s = kernel.Scene([kernel.mesh_block(both, np.array(slots), 2)], [0], [1], np.array([placed()]), [[0, 1]], [0, 0])
            return int((s.picture((0, 0, 200), self.DOWN, 90.0, (40, 40))["flags"] & kernel.FIGHTS != 0).sum())
        self.assertEqual(fights(0.0), 144)                               # 60 of 100 cm, both ways, of 400 pixels
        self.assertEqual(fights(0.01), 144)
        self.assertEqual(fights(0.0, slots=(1, 1, 0, 0)), 144)
        self.assertEqual(fights(1.0), 0)
        self.assertEqual(fights(0.0, slots=(0, 0, 0, 0)), 0)

    def test_what_is_not_drawn_does_not_flicker(self):
        """The bottom of a one-sided box in the plane of a floor: seen from above it is not there, whichever of the two comes first."""
        def look(order, two_sided=0, gap=0.0):
            down = (placed((0, 0, gap), (0, 0, 180)), 1)
            things = [(placed(), 0), down][::order]
            s = kernel.Scene([kernel.mesh_block(square(100), np.zeros(2), 1)] * 2, [0, 1], [1, 1], np.array([m for m, _ in things]),
                             [[m] for _, m in things], [0, two_sided])
            px = s.picture((0, 0, 200), self.DOWN, 90.0, (20, 20))
            px = px[px["depth"] > 0]
            return {n for n, bit in (("fights", kernel.FIGHTS), ("behind", kernel.BEHIND)) if (px["flags"] & bit).any()}, set(px["mat"].tolist())
        for order in (1, -1):
            for gap in (0.0, 0.001, -0.001):
                self.assertEqual(look(order, gap=gap), (set(), {0}), (order, gap))
                self.assertEqual(look(order, kernel.TWO_SIDED, gap)[0], {"fights"}, (order, gap))
            self.assertEqual(look(order, gap=1.0), ({"behind"}, {1}), "a whole centimetre over it hides nothing, but is seen from behind")

    def test_ink_hull_is_seen_only_from_its_front(self):
        def seen(flag, rotation):
            px = self.look([square(100), square(60)], [(0, placed()), (1, placed((0, 0, 50), rotation))], flags=(0, flag), materials=(0, 1))
            return int(px["item"][20, 20]), int(px["flags"][20, 20] & kernel.BEHIND)
        self.assertEqual(seen(kernel.FRONT_ONLY, (0, 0, 180)), (0, 0))
        self.assertEqual(seen(kernel.FRONT_ONLY, (0, 0, 0)), (1, 0))
        self.assertEqual(seen(0, (0, 0, 180)), (1, kernel.BEHIND))

    def test_rays_leave_out_one_side(self):
        items = [(0, 1, placed((0, 0, 50), (0, 0, 180))), (0, 1, placed()), (1, 1, placed((0, 0, 20), (0, 0, 180)))]
        for flags, leave, want in ((0, None, 0), (0, "backs", 1), (0, "fronts", 0), (kernel.TWO_SIDED, "backs", 2)):
            blocks = [kernel.mesh_block(square(100), np.zeros(2), 1) for _ in range(2)]
            s = kernel.Scene(blocks, [i[0] for i in items], [i[1] for i in items], np.array([i[2] for i in items]), [[0], [1]], [0, flags])
            self.assertEqual(int(s.rays((5, 5, 90), (0, 0, -1), leave=leave).item[0]), want, (flags, leave))

    def test_glass_lets_through_and_shadow_falls(self):
        items = [(0, placed()), (1, placed((0, 0, 100)))]
        px = self.look([square(100), square(20)], items, flags=(0, kernel.TRANSLUCENT), materials=(0, 1), sun=(0, 0, 1))
        self.assertAlmostEqual(px["glass"][20, 20], 0.6, places=4)
        self.assertEqual(px["item"][20, 20], 0)
        flush = self.look([square(100), square(60)], [(0, placed()), (1, placed())], flags=(0, kernel.TRANSLUCENT), materials=(0, 1))
        self.assertEqual(set(flush["item"].ravel()) - {-1}, {0})          # a pane lying on a board does not hide the board
        self.assertFalse((px["flags"] & kernel.SHADOW).any())
        px = self.look([square(100), square(20)], items, sun=(0, 0.5, 0.8660254))
        shade = np.argwhere((px["flags"] & kernel.SHADOW != 0) & (px["item"] == 0))
        self.assertTrue(len(shade))
        self.assertTrue(np.all(shade[:, 1] < 20))                         # the sun is on the right, the shadow on the left


class LockTests(unittest.TestCase):
    """What takes long is made once: the others wait, and nobody waits for a run that was killed (cxx.alone)."""

    def test_one_makes_it_the_others_wait(self):
        with tempfile.TemporaryDirectory() as tmp:
            store, inside, most = Path(tmp), [], []

            def make(_):
                with cxx.alone(store, "thing"):
                    inside.append(1)
                    most.append(len(inside))
                    time.sleep(0.02)
                    inside.pop()
            with concurrent.futures.ThreadPoolExecutor(4) as pool:
                list(pool.map(make, range(4)))
            self.assertEqual(most, [1] * 4)
            self.assertEqual(list(store.iterdir()), [])
            left = store / "thing.lock"                                     # of a run that was killed a minute ago
            left.touch()
            os.utime(left, (time.time() - 60,) * 2)
            began = time.time()
            make(0)
            self.assertLess(time.time() - began, 5)
            with cxx.alone(None, "thing"):
                pass


if __name__ == "__main__":
    unittest.main()
