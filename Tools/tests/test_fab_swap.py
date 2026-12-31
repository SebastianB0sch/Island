"""Tests for the shared part of the Fab swap layers (Tools/dai/fab_swap.py): flags, variants, placement, banks."""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from collections import Counter
from pathlib import Path

TOOLS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(TOOLS))

from dai import fab_nature, fab_props, fab_swap  # noqa: E402
from dai.fab_swap import Use  # noqa: E402

LAYOUT = TOOLS.parent / "DuelAcademyIsland" / "SourceAssets" / "Data" / "layout.json"
BOULDER = dict(collision=True, cull=[0, 0], shadow=True)
PEBBLE = dict(collision=False, cull=[4000, 7000], shadow=True)

ASSETS = {
    "SM_Round": dict(path="/Game/PackA/SM_Round.SM_Round", height=2.0, ground=-1.0, category="rock"),
    "SM_Flat": dict(path="/Game/PackB/SM_Flat.SM_Flat", height=1.0, ground=0.0, category="rock"),
    "SM_Leaves": dict(path="/Game/PackB/SM_Leaves.SM_Leaves", height=0.5, ground=0.0, category="rock"),
}
CATEGORIES = {"rock": dict(collision=True, cull=(0, 0), shadow=True, folder="Island/test")}


def spec(*variants, **more):
    return dict(dict(target=1.0, category="rock", variants=variants), **more)


def at(x=0.0, y=0.0, z=1000.0, scale=1.0, *lean):
    return [x, y, z, 0.0, scale, *lean]


def run(groups, replace, have=None, banks=None):
    return fab_swap.translate(groups, ASSETS, replace, CATEGORIES, have, banks)


class FlagTests(unittest.TestCase):
    def test_pebbles_do_not_take_the_boulders_collision_away(self) -> None:
        groups, _ = fab_props.translate({
            "SM_Pebbles_A": dict(PEBBLE, items=[at(x) for x in range(60)]),
            "SM_Rock_A": dict(BOULDER, items=[at(x, 500.0) for x in range(60)]),
        })
        stones = [g for g in groups.values() if g["mesh"].endswith(".SM_Stone_1")]
        self.assertEqual(sorted((g["collision"], g["cull"]) for g in stones), [(False, [4000, 7000]), (True, [0, 0])])

    def test_groups_with_the_same_flags_share_an_actor(self) -> None:
        groups, _ = run({"SM_A": dict(BOULDER, items=[at()]), "SM_B": dict(BOULDER, items=[at(5.0)])},
                        {"SM_A": spec(Use("SM_Flat")), "SM_B": spec(Use("SM_Flat"))})
        self.assertEqual(list(groups), ["SM_Flat"])
        self.assertEqual(len(groups["SM_Flat"]["items"]), 2)

    def test_a_look_keeps_a_group_apart_and_is_passed_on(self) -> None:
        groups, _ = run({"SM_A": dict(BOULDER, items=[at()]), "SM_B": dict(BOULDER, items=[at(5.0)])},
                        {"SM_A": spec(Use("SM_Flat")), "SM_B": spec(Use("SM_Flat"), look="dark")})
        self.assertEqual({k: g.get("look") for k, g in groups.items()}, {"SM_Flat": None, "SM_Flat__B": "dark"})

    def test_keys_and_labels_are_unique(self) -> None:
        native = {f"SM_A__{i}": dict(mesh="SM_A", collision=False, cull=[i, 2 * i], shadow=False, items=[at(i)])
                  for i in range(1, 6)}
        groups, _ = run(native, {"SM_A": spec(Use("SM_Flat"))})
        self.assertEqual(len(groups), 5)
        self.assertEqual(len({g["label"] for g in groups.values()}), 5)

    def test_hand_dressed_groups_are_found_by_the_mesh_they_name(self) -> None:
        near = dict(mesh="SM_Fern_A", folder="Island/dressing", collision=False, cull=[1500, 2500], shadow=False)
        groups, stats = fab_nature.translate({
            "SM_Fern_A": dict(collision=False, cull=[4000, 8000], shadow=False, items=[at(x) for x in range(40)]),
            "SM_Fern_A__harbour": dict(near, items=[at(x, 900.0) for x in range(40)]),
            "SM_Crate__harbour": dict(near, mesh="SM_Crate", items=[at()]),
        })
        self.assertEqual(set(stats), {"SM_Fern_A", "SM_Fern_A__harbour"})
        by_cull = Counter()
        for g in groups.values():
            by_cull[tuple(g["cull"])] += len(g["items"])
        self.assertEqual(by_cull, {(4000, 8000): 40, (1500, 2500): 40})


class VariantTests(unittest.TestCase):
    USES = (Use("SM_Round"), Use("SM_Flat"))

    def test_the_choice_belongs_to_the_place(self) -> None:
        items = [at(x * 137.0, x * 91.0) for x in range(50)]
        alone = [fab_swap.choose("SM_A", self.USES, i) for i in items]
        self.assertEqual(alone, [fab_swap.choose("SM_A", self.USES, i) for i in items])
        # one more plant in front does not re-deal the others, as counting them off did
        few, _ = run({"SM_A": dict(items=items)}, {"SM_A": spec(*self.USES)})
        more, _ = run({"SM_A": dict(items=[at(-900.0)] + items)}, {"SM_A": spec(*self.USES)})
        for name, group in few.items():
            self.assertTrue(all(i in more[name]["items"] for i in group["items"]))

    def test_no_stripes_on_a_grid(self) -> None:
        for step in (1.0, 50.0, 128.0):
            pick = [[fab_swap.choose("SM_A", self.USES, at(x * step, y * step)).mesh for x in range(64)] for y in range(64)]
            for name, rows in (("rows", pick), ("columns", list(zip(*pick)))):
                for k, row in enumerate(rows):
                    self.assertLess(max(Counter(row).values()), 50, f"{name} {k} at step {step} is nearly one kind")
            # neighbours agree about as often as two coins do: along x, along y and on both diagonals
            for dx, dy in ((1, 0), (0, 1), (1, 1), (1, -1), (2, 0), (0, 2)):
                pairs = [pick[y][x] == pick[(y + dy) % 64][(x + dx) % 64] for y in range(64) for x in range(64)]
                self.assertAlmostEqual(sum(pairs) / len(pairs), 0.5, delta=0.05, msg=f"step {step}, offset {dx},{dy}")

    def test_weights_are_kept(self) -> None:
        uses = (Use("SM_Round", 3.0), Use("SM_Flat", 1.0))
        n = Counter(fab_swap.choose("SM_A", uses, at(x * 31.0, x * 7.0)).mesh for x in range(4000))
        self.assertAlmostEqual(n["SM_Round"] / 4000, 0.75, delta=0.03)

    def test_a_beach_plant_stays_on_the_beach(self) -> None:
        uses = (Use("SM_Round"), Use("SM_Flat", 5.0, where="coast"))
        low = {fab_swap.choose("SM_A", uses, at(x, 0.0, 200.0)).mesh for x in range(50)}
        high = {fab_swap.choose("SM_A", uses, at(x, 0.0, 2000.0)).mesh for x in range(50)}
        self.assertEqual((low, high), ({"SM_Round", "SM_Flat"}, {"SM_Round"}))


class PackTests(unittest.TestCase):
    REPLACE = {"SM_A": spec(Use("SM_Round"), Use("SM_Flat")), "SM_B": spec(Use("SM_Round")),
               "SM_C": spec(Use("SM_Round"), Use("SM_Flat", where="coast"))}
    GROUPS = {k: dict(items=[at(x, 0.0, 100.0) for x in range(30)]) for k in ("SM_A", "SM_B", "SM_C")}

    def test_an_absent_pack_only_loses_its_own_variants(self) -> None:
        groups, stats = run(self.GROUPS, self.REPLACE, have={"SM_Flat"})
        self.assertEqual(set(groups), {"SM_Flat"})
        # B has nothing left and C only a beach plant: both keep their native mesh
        self.assertEqual({k: s["count"] for k, s in stats.items()}, {"SM_A": 30})

    def test_nothing_installed_changes_nothing(self) -> None:
        self.assertEqual(run(self.GROUPS, self.REPLACE, have=frozenset()), ({}, {}))

    def test_installed_looks_for_every_mesh_by_itself(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(fab_swap.installed(ASSETS, tmp), frozenset())
            path = Path(fab_swap.asset_file(ASSETS["SM_Flat"]["path"], tmp))
            self.assertEqual(path.relative_to(tmp).as_posix(), "DuelAcademyIsland/Content/PackB/SM_Flat.uasset")
            path.parent.mkdir(parents=True)
            path.write_bytes(b"x")
            self.assertEqual(fab_swap.installed(ASSETS, tmp), {"SM_Flat"})


class PlacementTests(unittest.TestCase):
    def test_height_ground_and_sink(self) -> None:
        groups, _ = run({"SM_A": dict(items=[at(z=500.0, scale=1.5)])}, {"SM_A": spec(Use("SM_Round"), target=4.0, sink=0.2)})
        x, y, z, yaw, scale = groups["SM_Round"]["items"][0]
        self.assertEqual(scale, 3.0)                        # 4 m * 1.5 out of a 2 m mesh
        # its lowest point (1 m below the pivot) ends 0.2 m * 1.5 under the native ground line
        self.assertAlmostEqual(z - 100.0 * scale, 500.0 - 30.0, places=1)

    def test_size_and_lean(self) -> None:
        groups, _ = run({"SM_A": dict(items=[at(0.0, 0.0, 1000.0, 1.0, 12.5, -4.0)])}, {"SM_A": spec(Use("SM_Flat", size=0.5))})
        self.assertEqual(groups["SM_Flat"]["items"][0][4:], [0.5, 12.5, -4.0])

    def test_the_leaves_under_a_flower_stand_in_the_same_spot(self) -> None:
        replace = {"SM_A": spec(Use("SM_Flat", under="SM_Leaves", under_height=0.3))}
        groups, stats = run({"SM_A": dict(items=[at(7.0, 8.0, 900.0, 2.0)])}, replace)
        self.assertEqual(groups["SM_Leaves"]["items"][0], [7.0, 8.0, 900.0, 0.0, 1.2])
        self.assertEqual(stats["SM_A"]["count"], 1)
        groups, _ = run({"SM_A": dict(items=[at()])}, replace, have={"SM_Flat"})
        self.assertEqual(set(groups), {"SM_Flat"})


class BankTests(unittest.TestCase):
    RIVER = [dict(points=[[x * 100.0, 0.0, 3000.0, 300.0] for x in range(100)])]

    def test_river_bank(self) -> None:
        banks = fab_swap.Banks(self.RIVER)
        self.assertIn([5000.0, 400.0, 3040.0], banks)
        self.assertNotIn([5000.0, 700.0, 3040.0], banks)       # 4 m from the edge
        self.assertNotIn([5000.0, 400.0, 3200.0], banks)       # up on a wall
        self.assertNotIn([5000.0, 400.0, 2950.0], banks)       # under water
        self.assertNotIn([5000.0, 400.0, 3040.0], fab_swap.Banks())

    def test_a_river_bank_reaches_into_the_cells_around_it(self) -> None:
        for x, y in ((990.0, 990.0), (10.0, 10.0), (-10.0, -990.0)):       # beside a corner of the lookup's 10 m cells
            banks = fab_swap.Banks([dict(points=[[x, y, 3000.0, 300.0]])])
            for dx, dy in ((540.0, 0.0), (-540.0, 0.0), (0.0, 540.0), (0.0, -540.0), (380.0, 380.0), (-380.0, -380.0)):
                self.assertIn([x + dx, y + dy, 3040.0], banks)
                self.assertNotIn([x + 1.1 * dx, y + 1.1 * dy, 3040.0], banks)

    def test_lake_bank_uses_the_layouts_mirrored_y(self) -> None:
        banks = fab_swap.Banks(lake=(0.0, 100000.0, 19000.0, 15000.0, 0.0, 3000.0))
        self.assertIn([19300.0, -100000.0, 3050.0], banks)
        self.assertNotIn([19300.0, 100000.0, 3050.0], banks)
        self.assertNotIn([0.0, -100000.0, 3050.0], banks)

    def test_a_broken_water_file_means_no_banks(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            self.assertNotIn([0.0, 0.0, 3000.0], fab_swap.Banks.load(tmp))


@unittest.skipUnless(LAYOUT.exists(), "SourceAssets/Data/layout.json is not built")
class IslandTests(unittest.TestCase):
    """The real layout through the real tables."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.native = json.loads(LAYOUT.read_text(encoding="utf-8"))["instances"]
        cls.banks = fab_swap.Banks.load()
        cls.out = {}
        for module in (fab_nature, fab_props):
            groups, cls.stats = module.translate(cls.native, None, cls.banks)
            cls.out.update({(module.__name__, k): g for k, g in groups.items()})
        cls.assets = {a["path"]: a for m in (fab_nature, fab_props) for a in m.ASSETS.values()}

    def test_every_colliding_rock_and_tree_still_collides_and_never_pops(self) -> None:
        solid = [k for m in (fab_nature, fab_props) for k in m.REPLACE if self.native.get(k, {}).get("collision")]
        want = sum(len(self.native[k]["items"]) for k in solid)
        got = [g for g in self.out.values() if g["collision"]]
        self.assertEqual(sum(len(g["items"]) for g in got), want)
        lamp = {fab_props.ASSETS[u.mesh]["path"] for u in fab_props.REPLACE["SM_LampPost"]["variants"]}
        self.assertEqual({tuple(g["cull"]) for g in got if g["mesh"] not in lamp}, {(0, 0)})
        # (a street lamp has no Nanite to thin it out: it may go, but only once it is a few pixels high)
        self.assertTrue(all(g["cull"][0] >= 30000 for g in got if g["mesh"] in lamp and g["cull"] != [0, 0]))

    def test_nothing_is_blown_up(self) -> None:
        # the flowers once stood here at 3.6 times their size; the largest honest stretch is a big native instance
        # (scale 2.2) of a pine that is 1.6 times too small
        worst = max((max(i[4] for i in g["items"]), g["mesh"]) for g in self.out.values())
        self.assertLess(worst[0], 3.6, worst[1])

    def test_cattails_grow_at_the_water_and_only_there(self) -> None:
        items = [i for g in self.out.values() if "Cattail" in g["mesh"] for i in g["items"]]
        self.assertGreater(len(items), 50)
        grass = {(i[0], i[1]): i for i in self.native["SM_GrassClump_A"]["items"]}
        self.assertTrue(all(grass[i[0], i[1]] in self.banks for i in items))


if __name__ == "__main__":
    unittest.main()
