"""What the island costs to draw stays what it was when it ran at 60 frames a second.

The frame rate itself needs the game; what the renderer is given to do does not. Tools/worldtest/budget.py counts it from the
places the game is looked at from - the camera tour with the eight views of the performance run, the story's scene cameras,
every arrival - and Tools/worldtest/budget_table.json holds the numbers of an island that was measured (Docs/WATER.md: 12.8 to
15.5 ms). A view that grows past its tolerance fails here instead of stuttering there. After looking at what grew:

    python Tools/worldtest/budget.py --accept "why it may"

The budgets the documents write down (rooms, ground cover, props) are checked as they are written there.
"""

import copy
import json
import math
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "worldtest")]
import cxx  # noqa: E402

if cxx.compiler():
    import budget
    import engine
    import island
    import views
from findings import Findings  # noqa: E402

needs_kernel = unittest.skipIf(cxx.compiler() is None, cxx.NO_COMPILER)
NEVER_CULLED = 1_000_000                # triangles: what the whole sea costs (Docs/WATER.md)


class Ratchet:
    group = None

    def check(self):
        load = budget.Load(island.load())
        now = budget.measure(load, [self.group], rest=False)
        stored = {"views": {n: m for n, m in budget.stored()["views"].items() if self.mine(n)}}
        over, _ = budget.compare(stored, now, ["views"])
        if over:
            self.fail("\n".join(over) + '\nTo accept them after looking: python Tools/worldtest/budget.py --accept "why"')
        return load, now

    def mine(self, name):
        return ("arrivals" if name.startswith("arrive_") else "scenes" if name.startswith("scene_") else "tour") == self.group


@needs_kernel
class TourViews(Ratchet, unittest.TestCase):
    group = "tour"

    def test_the_camera_tour_costs_what_it_did(self):
        """No view of the tour got heavier: triangles, instances, draw calls, people, lamps per pixel, layers of glass and water."""
        _, now = self.check()
        shots = json.loads((views.TOUR / "perf.json").read_text(encoding="utf-8"))["shots"]
        measured = {v.name for v in views.tour(island.load())} & {s["name"] for s in shots}
        self.assertEqual(len(measured), 8, "Docs/WATER.md measured eight views of perf.json")
        self.assertLessEqual(measured, now["views"].keys())


@needs_kernel
class ArrivalViews(Ratchet, unittest.TestCase):
    group = "arrivals"

    def test_every_arrival_costs_what_it_did(self):
        """Nobody arrives by fast travel at a place that became too heavy, looking ahead or back."""
        self.check()


@needs_kernel
class PlacesAndTotals(Ratchet, unittest.TestCase):
    group = "scenes"

    def test_scene_cameras_places_and_the_whole_island(self):
        """The story's cameras; what stands in every location (lamps, students, effects); and the memory of all meshes and
        textures, which decides how long the game loads and whether it fits the graphics card."""
        load, _ = self.check()
        over, _ = budget.compare(budget.stored(), {"zones": load.zones(), "totals": {"island": load.totals()}}, ["zones", "totals"])
        self.assertEqual(over, [], "\nplaces or the whole island cost more to draw or to load than their budget. If that is worth it: "
                         "python Tools/worldtest/budget.py --accept \"why\"")


@needs_kernel
class WrittenBudgets(unittest.TestCase):
    """Budgets with a number in a document or a pipeline file."""

    @classmethod
    def setUpClass(cls):
        cls.world = island.load()
        cls.load = budget.Load(cls.world)

    @staticmethod
    def rooms_over(load):
        limits = budget.interior_budget()
        for name, lo, hi in budget.rooms():
            box = load.box(lo, hi)
            for metric, limit in limits.items():
                if not box["instances"] or box[metric] > limit:
                    yield f"{name}: {metric}", f"{box[metric]:,} (limit {limit:,}, Docs/World/INTERIORS.md)"

    @staticmethod
    def dense_props(tris, plain):
        limits, most = budget.prop_limits()
        for name in sorted(plain):
            limit = limits.get(name, most) * 1.02
            if tris[name] > limit:
                yield name, f"{tris[name]:,} triangles without Nanite (limit {limit:,.0f})"

    @staticmethod
    def always_drawn(world, used):
        for a in world.of("DAInstancedScatter"):
            mesh, transforms, _, far, _, _ = a.instances
            cost = used[mesh.name][0] * len(transforms)
            if not far and not world.meshes.entry[mesh.name]["nanite"] and cost > NEVER_CULLED:
                yield mesh.name, f"{len(transforms)} copies of {used[mesh.name][0]:,} triangles, no draw distance, no Nanite"

    def drawn_behind_walls(self, load):
        """From the ten closed rooms far below the island nothing outside is seen; what is drawn all the same, and costs more than a
        room may?"""
        dear = load.tris > budget.interior_budget()["triangles"]
        for name, lo, hi in budget.rooms():
            for v in views.anchors(self.world):
                if np.all((v.eye > lo) & (v.eye < hi)):
                    shown = load.visible(v, load.bounds, load.cull)
                    out = shown & dear & ~np.all((load.bounds[:, :3] >= lo - 200) & (load.bounds[:, 3:] <= hi + 200), 1)
                    yield from ((self.world.items[i].mesh, name) for i in load.seen[np.flatnonzero(out)])

    def test_rooms_props_and_draw_distances(self):
        """A room of the interior block keeps to the table in INTERIORS.md; no small prop is as dense as a whole building; nothing
        dense is drawn from every corner of the island; a closed room does not pay for the island outside."""
        found = Findings("budget", ["room", "dense prop", "always drawn", "drawn behind walls"])
        for what, detail in self.rooms_over(self.load):
            found.add("room", what, detail)
        props = {n for n in self.load.used if self.world.meshes.entry[n]["folder"].split("/")[0] in ("Props", "Doors")
                 and not self.world.meshes.entry[n]["nanite"]}
        self.assertLess(len(props), 60)                                  # glass, plants, signs: the rest is Nanite
        for what, detail in self.dense_props({n: self.load.used[n][0] for n in props}, props):
            found.add("dense prop", what, detail)
        for what, detail in self.always_drawn(self.world, self.load.used):
            found.add("always drawn", what, detail)
        behind = {}
        for mesh, room in self.drawn_behind_walls(self.load):
            behind.setdefault(mesh, []).append(room)
        for mesh, where in behind.items():
            found.add("drawn behind walls", mesh, f"{self.load.used[mesh][0]:,} triangles, in {len(where)} rooms such as {where[0]}")
        found.verify(self)

    def test_ground_cover_ends_where_the_document_says(self):
        """91 000 plants are affordable because grass ends at 60 m, ferns at 80 m ... (Docs/DRESSING.md); grass and ferns cast no
        shadow."""
        words = {"grass": "Grass", "ferns": "Fern", "pebbles": "Pebbles", "flowers": "FlowerBush", "bushes": "SM_Bush"}
        self.assertEqual(self.cover_faults(words, self.world), [], "\nplants of the ground cover do not keep to the table in Docs/DRESSING.md")

        class Plant:                                                    # planted: a grass that is drawn for ever
            instances = (engine.StaticMesh("SM_GrassClump_A", {}), [], 0, 0, False, True)
        wrong = self.cover_faults(words, _World(self.world.of("DAInstancedScatter") + [Plant]))
        self.assertEqual(len(wrong), 2, wrong)

    @staticmethod
    def cover_faults(words, world):
        out = []
        for plant, metres in budget.draw_distances().items():
            groups = [a.instances for a in world.of("DAInstancedScatter") if words[plant] in a.instances[0].name]
            if not groups:
                out.append(f"no {plant} on the island")
            for mesh, _, _, far, _, shadow in groups:
                if far != metres * 100:
                    out.append(f"{mesh.name} is drawn to {far / 100:.0f} m, not {metres} m")
                if shadow and plant in ("grass", "ferns"):
                    out.append(f"{mesh.name} casts shadows")
        return out

    def test_a_planted_fault_is_found(self):
        name, lo, hi = budget.rooms()[0]
        middle = (lo + hi) / 2
        self.assertIn(f"{name}: triangles", dict(self.rooms_over(self.load.plus([[*(middle - 20), *(middle + 20)]], 40000))))
        lamps = copy.copy(self.load)
        lamps.lamps = np.concatenate([lamps.lamps, np.tile([[*middle, 1, 0, 0, 500, -2]], (6, 1))])
        lamps.lamp_kind = np.concatenate([lamps.lamp_kind, np.full(6, 2, np.uint8)])
        over = dict(self.rooms_over(lamps))
        self.assertIn(f"{name}: lamps_by_night", over)
        self.assertIn(f"{name}: lamps_with_shadow", over)
        hall = self.load.plus([[*(middle - (90000, 90000, 100)), *(middle + (90000, 90000, 9000))]], 50000)
        hall.seen = np.append(self.load.seen, self.load.seen[0])
        self.assertIn((self.world.items[self.load.seen[0]].mesh, name), set(self.drawn_behind_walls(hall)))
        limits, most = budget.prop_limits()
        some = next(iter(limits))
        self.assertEqual([n for n, _ in self.dense_props({"SM_New": most * 2, some: limits[some] * 3, "SM_Fine": 500}, ["SM_New", some, "SM_Fine"])],
                         sorted(["SM_New", some]))
        crowd = (engine.StaticMesh("SM_Bench", {}), [None] * 400, 0, 0, False, True)
        island_of = SimpleNamespace(of=lambda kind: [SimpleNamespace(instances=crowd)], meshes=SimpleNamespace(entry={"SM_Bench": {"nanite": False}}))
        self.assertIn("SM_Bench", dict(self.always_drawn(island_of, {"SM_Bench": (50000,)})))


class _World:
    def __init__(self, scatters):
        self.scatters = scatters

    def of(self, _kind):
        return self.scatters


@needs_kernel
class TheCounterItself(unittest.TestCase):
    """The numbers above can only protect anything if a planted fault moves them."""

    @classmethod
    def setUpClass(cls):
        cls.load = budget.Load(island.load())
        cls.view = next(v for v in views.tour(cls.load.world) if v.name == "plaza")
        cls.px = cls.load.picture(cls.view)
        cls.now = cls.load.view(cls.view, cls.px)

    def over(self, load, view=None):
        new = load.view(view or self.view, self.px)
        lines, _ = budget.compare({"views": {"plaza": self.now}}, {"views": {"plaza": new}}, ["views"])
        return {line.split(": ")[1].split()[0] for line in lines}

    def ahead(self, metres, half, side=0.0):
        """A box in front of the camera."""
        p = self.view.eye + self.view.axes[0] * metres * 100 + self.view.axes[1] * side * 100
        return [[*(p - half), *(p + half)]]

    def test_a_heavy_statue_counts_where_it_is_seen(self):
        self.assertEqual(self.over(self.load), set())
        self.assertEqual(self.over(self.load.plus(self.ahead(3, 50), 400000)), {"plain"})
        self.assertEqual(self.over(self.load.plus(self.ahead(-3, 50), 400000)), set(), "behind the camera")
        self.assertEqual(self.over(self.load.plus(self.ahead(3, 50), 400000, cull=200.0)), set(), "beyond its draw distance")
        self.assertEqual(self.over(self.load.plus(self.ahead(3, 50) - np.array([[0, 0, 3000, 0, 0, 3000]]), 400000)), set(), "under the ground")
        crowd = np.repeat(self.ahead(3, 20), 80, 0)
        self.assertEqual(self.over(self.load.plus(crowd, 10)), {"instances", "draws"})

    def test_everything_in_the_picture_is_counted(self):
        """The test for what is hidden must never drop what a ray does hit: from ten places all over the tour."""
        for v in views.tour(self.load.world)[::5]:
            px = self.load.picture(v)
            shown = self.load.seen[self.load.visible(v, self.load.bounds, self.load.cull, px["depth"])]
            hit = np.unique(px["item"][px["depth"] > 0])
            row = np.searchsorted(self.load.seen, hit)
            away = np.linalg.norm(self.load.bounds[row].reshape(-1, 2, 3).mean(1) - v.eye, axis=1)
            near = (self.load.cull[row] == 0) | (away < self.load.cull[row])
            self.assertEqual([self.load.world.name(i) for i in np.setdiff1d(hit[near], shown)], [], v.name)
            self.assertLess(len(shown), 0.2 * len(self.load.seen), f"{v.name}: nothing is hidden")

    def test_lamps(self):
        """Lamps per pixel against a plain count, and planted lamps over the plaza."""
        rng = np.random.default_rng(3)
        points = np.array(self.load.lamps[rng.integers(0, len(self.load.lamps), 400), :3]) + rng.normal(0, 700, (400, 3))
        points[7] = np.nan
        count, reaches = self.load.lights(points)
        d = points[:, None] - self.load.lamps[None, :, :3]
        far = np.linalg.norm(d, axis=2)
        with np.errstate(invalid="ignore"):
            lit = (far < self.load.lamps[:, 6]) & ((d * self.load.lamps[:, 3:6]).sum(2) >= self.load.lamps[:, 7] * far)
        night, shadow = (self.load.lamp_kind & 1) > 0, (self.load.lamp_kind & 2) > 0
        np.testing.assert_array_equal(count, np.stack([lit[:, ~night].sum(1), lit.sum(1), lit[:, shadow].sum(1)], 1))
        np.testing.assert_array_equal(reaches, lit.any(0))
        self.assertGreater(count[:, 1].max(), 3)
        more = copy.copy(self.load)
        spot = [*(self.view.eye + self.view.axes[0] * 600), 0, 0, -1, 3000, -2]
        more.lamps, more.lamp_kind = np.concatenate([self.load.lamps, [spot] * 14]), np.concatenate([self.load.lamp_kind, [1] * 13 + [3]]).astype(np.uint8)
        more.lamp_reach = np.concatenate([self.load.lamp_reach, [np.inf] * 14])
        self.assertEqual(self.over(more), {"night", "most", "shadows"})
        cone = copy.copy(more)
        cone.lamps = more.lamps.copy()
        cone.lamps[-14:, 3:] = [0, 0, 1, 3000, math.cos(math.radians(20))]              # turned to the sky
        self.assertEqual(self.over(cone), set())

    def test_layers_of_glass(self):
        px = self.px.copy()
        px["glass"] *= 0.6 ** 4
        new = self.load.view(self.view, px)
        self.assertAlmostEqual(new["layers"], self.now["layers"] + 4, 2)
        self.assertEqual(new["deepest"], self.now["deepest"] + 4)

    def test_the_ratchet(self):
        """Growth past the tolerance, a place without a budget and a budget without its place are told; less is not a fault."""
        old = {"views": {"a": {"plain": 1000000, "most": 3}, "b": {"plain": 1, "most": 0}}}

        def over(**views_now):
            return budget.compare(old, {"views": views_now}, ["views"])
        fine = {"plain": 1040000, "most": 5}
        self.assertEqual(over(a=fine, b=old["views"]["b"]), ([], []))
        self.assertEqual(len(over(a={"plain": 1060000, "most": 6}, b=old["views"]["b"])[0]), 2)
        self.assertEqual(len(over(a=fine)[0]), 1)
        self.assertEqual(len(over(a=fine, b=old["views"]["b"], c=fine)[0]), 1)
        self.assertEqual(tuple(map(len, over(a={"plain": 500000, "most": 3}, b=old["views"]["b"]))), (0, 1))


if __name__ == "__main__":
    unittest.main()
