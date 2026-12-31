"""Tests for the dressing overlay: the merge (duel_academy/dressing.py), the scene table (Tools/dressing_scenes.py)
and the shipped SourceAssets/Data/dressing.json.

No Unreal, no Blender and no exported mesh is needed, except for the one test that reads the new props' FBX files.
Whether a bench stands on the ground is not repeated here: Tools/dress_island.py checks that for every item and
writes nothing when one fails.
"""

from __future__ import annotations

import copy
import functools
import json
import math
import re
import sys
import unittest
from collections import Counter
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
PROJECT = ROOT / "DuelAcademyIsland"
SRC = PROJECT / "SourceAssets"
sys.path.insert(0, str(ROOT / "Tools" / "world"))
sys.path.insert(0, str(ROOT / "Tools"))
sys.path.insert(0, str(PROJECT / "Content" / "Python"))

import dress_island as DI  # noqa: E402
import dressing_scenes as S  # noqa: E402
import fbx_lite  # noqa: E402
from dai import config as C  # noqa: E402
from duel_academy import dressing  # noqa: E402

NEW_PROPS = ("SM_MarketStall_Fruit", "SM_MarketStall_Bread", "SM_MarketStall_Fish", "SM_BeachedBoat", "SM_NetRack", "SM_VegBed",
             "SM_LaundryLine", "SM_Campfire", "SM_RopeCoil", "SM_NoticeBoard", "SM_PicnicBlanket", "SM_BeachTowel", "SM_Surfboards",
             "SM_Sandcastle", "SM_LogPile", "SM_HayBales", "SM_HandCart", "SM_PalletSacks", "SM_FishingRod", "SM_Telescope",
             "SM_Barricade", "SM_Cairn", "SM_TowelRack", "SM_CardSpread", "SM_FlowerTub")


@functools.lru_cache(maxsize=None)
def data(name):
    """A shipped data file, read once: the tests only look at it."""
    return json.loads((SRC / "Data" / name).read_text(encoding="utf-8"))


def line_gap(p, line):
    """How far each point lies from a polyline."""
    x, y = p[:, 0].copy(), p[:, 1].copy()
    best = np.full(len(p), np.inf)
    for (ax, ay), (bx, by) in zip(line, line[1:]):
        dx, dy = bx - ax, by - ay
        px, py = x - ax, y - ay
        t = np.clip((px * dx + py * dy) / (dx * dx + dy * dy), 0.0, 1.0)
        px -= t * dx
        py -= t * dy
        np.minimum(best, px * px + py * py, out=best)
    return np.sqrt(best)


class Bridges(unittest.TestCase):
    def test_the_road_runs_straight_over_a_bridge(self):
        way, side = np.array([0.8, 0.6]), np.array([-0.6, 0.8])
        deck = np.array([(100, 50) + a * way + b * side for a in np.linspace(-15, 15, 31) for b in (-2.0, -1.0, 1.0, 2.0)])
        half, ends = DI.bridge_line(deck)
        self.assertAlmostEqual(half, 2.0, places=6)
        ends = ends[np.argsort(ends[:, 0])]
        np.testing.assert_allclose(ends, [(100, 50) - 29 * way, (100, 50) + 29 * way], atol=1e-6)


class Merge(unittest.TestCase):
    NAMES = {"SM_Bench", "SM_Grass", "SM_Tub"}

    def setUp(self):
        self.layout = {
            "zones": [1],
            "instances": {"SM_Grass": {"items": [[0, 0, 0, 0, 1, 2, 3]], "collision": False, "cull": [1, 2], "shadow": False},
                          "SM_Bench": {"items": [[0, 0, 0, 0, 1]], "collision": True, "cull": [0, 0], "shadow": True}},
            "npcs": [{"name": "Mio"}], "lights": [{"old": 1}]}
        self.npc = dict(loc=[0, 0, 0], yaw=0, dorm="red", cast="student_m1", name="Jun", lines=["Hi."], points=[])

    def merge(self, **extra):
        return dressing.merge(self.layout, extra, self.NAMES)

    def refuse(self, words, **extra):
        with self.assertRaisesRegex(ValueError, words):
            self.merge(**extra)

    def test_adds_behind_what_is_there_and_leaves_the_inputs_alone(self):
        before = copy.deepcopy(self.layout)
        extra = {"instances": {"SM_Bench": {"items": [[5, 5, 0, 90, 1]]}}, "npcs": [self.npc],
                 "lights": [dict(loc=[0, 0, 0], color=[1, 1, 1], intensity=1, radius=1)]}
        kept = copy.deepcopy(extra)
        out = dressing.merge(self.layout, extra, self.NAMES)
        # the Fab variants are dealt by index: an older bench must keep its number
        self.assertEqual(out["instances"]["SM_Bench"]["items"], [[0, 0, 0, 0, 1], [5, 5, 0, 90, 1]])
        self.assertEqual([n["name"] for n in out["npcs"]], ["Mio", "Jun"])
        self.assertEqual(len(out["lights"]), 2)
        self.assertEqual((self.layout, extra), (before, kept))

    def test_no_overlay_is_the_layout(self):
        self.assertIs(dressing.merge(self.layout, {}, self.NAMES), self.layout)

    def test_upright_items_get_a_level_lean_in_a_leaning_group(self):
        out = self.merge(instances={"SM_Grass": {"items": [[1, 1, 0, 0, 1]]}})
        self.assertEqual(out["instances"]["SM_Grass"]["items"][1], [1, 1, 0, 0, 1, 0.0, 0.0])

    def test_wrong_instances_are_refused_by_name(self):
        ok = dict(folder="Props", collision=True, cull=[1, 2], shadow=True)
        self.refuse("SM_Lamp.*assets.json", instances={"SM_Lamp": dict(ok, items=[[0, 0, 0, 0, 1]])})
        self.refuse("native mesh name", instances={"/Game/Fab/Tub": dict(ok, items=[[0, 0, 0, 0, 1]])})
        self.refuse("SM_Tub needs .*cull", instances={"SM_Tub": dict(folder="Props", collision=True, shadow=True, items=[[0, 0, 0, 0, 1]])})
        self.refuse("SM_Bench.collision", instances={"SM_Bench": {"collision": False, "items": [[0, 0, 0, 0, 1]]}})
        self.refuse("scale 0", instances={"SM_Bench": {"items": [[0, 0, 0, 0, 0]]}})
        self.refuse("finite", instances={"SM_Bench": {"items": [[0, 0, math.nan, 0, 1]]}})
        self.refuse("outside the island", instances={"SM_Bench": {"items": [[2e5, 0, 0, 0, 1]]}})
        self.refuse("finite", instances={"SM_Bench": {"items": [[0, 0, True, 0, 1]]}})
        self.refuse("no items", instances={"SM_Bench": {"items": []}})
        self.refuse("unknown keys", instances={"SM_Bench": {"itmes": [], "items": [[0, 0, 0, 0, 1]]}})

    def test_wrong_entries_are_refused_by_name(self):
        self.refuse("unknown keys", benches=[])
        self.refuse("emitter kind 'smog'", emitters=[dict(kind="smog", loc=[0, 0, 0], scale=1)])
        self.refuse("flock", specials=[dict(kind="birds", loc=[0, 0, 0], props={"kind": "crow"})])
        self.refuse("npcs.0. needs points", npcs=[{k: v for k, v in self.npc.items() if k != "points"}])
        self.refuse("already is an NPC called 'Mio'", npcs=[dict(self.npc, name="Mio")])
        self.refuse("already is an NPC called 'Jun'", npcs=[self.npc, self.npc])

    def test_the_known_kinds_are_the_ones_of_the_module(self):
        for header, enum, kinds in (("DAWorldActors.h", "EDAEmitterKind", dressing.EMITTER_KINDS), ("DALifeActors.h", "EDABirdKind", dressing.BIRD_KINDS)):
            text = (PROJECT / "Source" / "DuelAcademyIsland" / "Public" / header).read_text(encoding="utf-8")
            body = re.search(rf"enum class {enum} : uint8\s*{{(.*?)}};", text, re.S).group(1)
            names = re.findall(r"\w+", re.sub(r"/\*.*?\*/|//[^\n]*", "", body, flags=re.S))
            self.assertEqual({n.lower() for n in names}, kinds, enum)


class Scenes(unittest.TestCase):
    def test_the_item_notation(self):
        self.assertEqual(DI.parse("Bench@0,0 TrashBin@1.8,.2,15*.9 Int_TeaSet@0,0^.75"),
                         [("Bench", 0, 0, 0, 1, None), ("TrashBin", 1.8, 0.2, 15, 0.9, None), ("Int_TeaSet", 0, 0, 0, 1, 0.75)])
        with self.assertRaises(ValueError):
            DI.parse("Bench@1")

    def test_every_location_has_scenes_of_its_own(self):
        n = Counter(sc.area for sc in S.SCENES)
        self.assertEqual({k: n[k] for k in C.LOCATIONS if n[k] < 2}, {})

    def test_every_long_road_has_scenes_along_it(self):
        at = np.array([(sc.x, sc.y) for sc in S.SCENES], float)
        bare = {}
        for p in C.PATHS:
            pts = np.array(p["pts"], float)
            length = np.hypot(*np.diff(pts, axis=0).T).sum()
            near = line_gap(at, pts) < 25
            if length > 400 and near.sum() < 3:
                bare[p["id"]] = int(near.sum())
        self.assertEqual(bare, {})

    def test_no_set_is_copied(self):
        twice = [k for k, n in Counter(" ".join(sorted(sc.items.split())) for sc in S.SCENES).items() if n > 1]
        self.assertEqual(twice, [])

    def test_every_board_can_be_read_and_every_text_has_a_board(self):
        self.assertEqual({sc.name for sc in S.SCENES if "NoticeBoard@" in sc.items}, set(S.BOARDS))


class Shipped(unittest.TestCase):
    """dressing.json as it lies there, against the layout it is merged into."""

    @classmethod
    def setUpClass(cls):
        cls.layout, cls.extra, manifest = data("layout.json"), data(dressing.FILE), data("assets.json")
        cls.assets = {a["name"]: a for a in manifest}
        cls.merged = dressing.merge(cls.layout, cls.extra, cls.assets)
        cls.groups = cls.extra["instances"]
        cls.scene_items = Counter()
        for sc in S.SCENES:
            for name, *_ in DI.parse(sc.items):
                cls.scene_items["SM_Campfire" if name == "Fire" else "SM_" + name] += 1

    def test_it_was_written_from_the_present_scene_table(self):
        count = Counter()
        for key, g in self.groups.items():
            count[g.get("mesh", key)] += len(g["items"])
        for mesh, n in self.scene_items.items():
            if mesh in DI.Cover.KINDS:                           # the ground cover grows into the same group
                self.assertGreaterEqual(count[mesh], n, mesh)
            else:
                self.assertEqual(count[mesh], n, f"{mesh}: run Tools/dress_island.py")
        self.assertEqual(set(count) - set(self.scene_items), set(DI.Cover.KINDS) - set(self.scene_items))
        self.assertEqual([n["name"] for n in self.extra["npcs"]], [p["name"] for sc in S.SCENES for p in sc.people])

    def test_its_size(self):
        n = sum(len(g["items"]) for g in self.groups.values())
        self.assertTrue(40_000 <= n <= 100_000, n)
        self.assertLess((SRC / "Data" / dressing.FILE).stat().st_size, 6e6)
        values = np.array([v for g in self.groups.values() for it in g["items"] for v in it], float)
        # (whatever numpy's rounding leaves alone has two decimals; the rest is asked again the exact way)
        long = [v for v in values[np.round(values, 2) != values].tolist() if round(v, 2) != v]
        self.assertEqual(long, [])

    def test_ground_cover_is_cheap(self):
        for mesh in ("SM_GrassClump_A", "SM_Fern_A"):
            g = self.merged["instances"][mesh]
            self.assertEqual((g["collision"], g["shadow"]), (False, False), mesh)
            self.assertLessEqual(g["cull"][1], 8000, mesh)
        for mesh in DI.Cover.KINDS:
            g = self.merged["instances"][mesh]
            self.assertFalse(g["collision"], mesh)
            self.assertGreater(g["cull"][1], 0, f"{mesh} is drawn at any distance")

    def test_new_groups_fade_out(self):
        for key, g in self.groups.items():
            if key not in self.layout["instances"]:
                self.assertTrue(0 < g["cull"][0] < g["cull"][1] <= 30000, f"{key}: {g['cull']}")

    def test_nothing_grows_on_a_road(self):
        pts = np.concatenate([np.array(self.groups[m]["items"], dtype=object)[:, :2].astype(float) for m in DI.Cover.KINDS]) / 100.0
        pts[:, 1] *= -1.0
        for p in C.PATHS:
            line = np.array(p["pts"], float)
            gap = line_gap(pts, line)
            self.assertGreaterEqual(gap.min(), p["width"] / 2.0 - 0.05, p["id"])

    def test_the_people(self):
        people = self.extra["npcs"]
        self.assertTrue(14 <= len(people) <= 30, len(people))
        spawns = json.loads((PROJECT / "Content" / "Data" / "World" / "spawns.json").read_text(encoding="utf-8"))
        taken = {n.get("display_name") for n in spawns.get("spawns", [])}
        self.assertGreater(len(taken), 1)
        self.assertEqual({n["name"] for n in people} & taken, set())
        for n in people:
            self.assertEqual((n["points"], n["wander"]), ([], 0.0), f"{n['name']} would walk over unchecked ground")
            self.assertTrue(all(len(t) <= 110 for t in n["lines"]), n["name"])

    def test_every_fire_burns_and_every_lamp_waits_for_the_night(self):
        for x, y, *_ in self.groups["SM_Campfire"]["items"]:
            near = {e["kind"] for e in self.extra["emitters"] if math.hypot(e["loc"][0] - x, e["loc"][1] - y) < 50}
            self.assertLessEqual({"sparks", "smoke"}, near)
            self.assertTrue(any(math.hypot(e["loc"][0] - x, e["loc"][1] - y) < 50 for e in self.extra["lights"]))
        self.assertTrue(all(e["night_only"] and not e["shadows"] for e in self.extra["lights"]))


class Props(unittest.TestCase):
    def test_the_new_props_are_exported_and_listed(self):
        listed = {a["name"]: a for a in data("assets.json")}
        self.assertEqual(max(Counter(a["name"] for a in data("assets.json")).values()), 1)
        for name in NEW_PROPS:
            self.assertEqual(listed[name]["file"], f"Meshes/Props/{name}.fbx")
            path = SRC / listed[name]["file"]
            self.assertTrue(path.is_file(), path)
            if path.read_bytes()[:20] == b"version https://git-":
                self.skipTest("the meshes are Git LFS pointers here")
            meshes = {n: v for n, v, _ in fbx_lite.read_meshes(path)}
            self.assertIn(name, meshes)
            lo, hi = meshes[name].min(0), meshes[name].max(0)
            self.assertTrue(-0.6 < lo[2] < 0.1, f"{name} does not stand on its origin: {lo[2]:.2f}")
            self.assertTrue(0.0 < max(hi - lo) < 6.0, f"{name} is {hi - lo} m")
            solid = any(n.startswith("UCX_") for n in meshes)
            group = data(dressing.FILE)["instances"].get(name)
            if group and group["collision"]:
                self.assertTrue(solid, f"{name} should stop the player but brings no collision shape")


if __name__ == "__main__":
    unittest.main()
