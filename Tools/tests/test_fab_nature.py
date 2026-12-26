"""Tests for the optional Fab nature swapper (Tools/dai/fab_nature.py).

The module is pure Python so it runs without Unreal or Blender.  How the draw,
the flags and the placement work is tested in test_fab_swap.py.
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

TOOLS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(TOOLS))

from dai import fab_nature  # noqa: E402


NATIVE_VEGETATION = {
    "SM_PalmTree_A", "SM_PalmTree_B",
    "SM_BroadTree_A", "SM_BroadTree_B", "SM_BroadTree_C",
    "SM_PineTree_A", "SM_DeadTree_A",
    "SM_Bush_A", "SM_Bush_B",
    "SM_FlowerBush_Red", "SM_FlowerBush_Yellow", "SM_FlowerBush_Blue", "SM_FlowerBush_White",
    "SM_Fern_A", "SM_GrassClump_A",
}


def variants():
    for native, spec in fab_nature.REPLACE.items():
        for use in spec["variants"]:
            yield native, spec, use, fab_nature.ASSETS[use.mesh]


class FabNatureTests(unittest.TestCase):
    def test_all_native_vegetation_is_covered(self) -> None:
        self.assertEqual(set(fab_nature.REPLACE), NATIVE_VEGETATION)
        self.assertTrue(fab_nature.is_replaced("SM_Fern_A"))
        self.assertFalse(fab_nature.is_replaced("SM_Rock_A"))

    def test_the_tables_agree(self) -> None:
        used = {name for _, _, use, _ in variants() for name in (use.mesh, use.under) if name}
        self.assertEqual(used, set(fab_nature.ASSETS))          # measured but unused rows would only go stale
        for name, asset in fab_nature.ASSETS.items():
            self.assertTrue(asset["path"].endswith(f"/{name}.{name}"), name)
            self.assertTrue(asset["path"].startswith("/Game/"), name)
            for key in ("height", "width", "depth", "tris"):
                self.assertGreater(asset[key], 0, name)
            self.assertIn(asset["category"], fab_nature.CATEGORIES)
        for native, spec in fab_nature.REPLACE.items():
            self.assertIn(spec["category"], fab_nature.CATEGORIES)
            # beach and bank plants do not carry a group: there has to be one that grows anywhere
            self.assertTrue(any(not use.where for use in spec["variants"]), native)

    def test_every_group_survives_without_the_newest_pack(self) -> None:
        old = {n for n, a in fab_nature.ASSETS.items() if not a["path"].startswith(fab_nature.LUXART)}
        item = [0.0, 0.0, 1000.0, 0.0, 1.0]
        _, stats = fab_nature.translate({k: dict(items=[item]) for k in fab_nature.REPLACE}, old)
        self.assertEqual(set(stats), NATIVE_VEGETATION)

    def test_translate_scales_from_native_target_height(self) -> None:
        groups, stats = fab_nature.translate({"SM_PalmTree_A": dict(items=[[100.0, 200.0, 300.0, 45.0, 1.0]])})
        self.assertEqual(stats["SM_PalmTree_A"]["count"], 1)
        asset, group = fab_nature.ASSETS["SM_PlamTree"], groups["SM_PlamTree"]
        self.assertEqual(group["mesh"], asset["path"])
        self.assertEqual(group["items"], [[100.0, 200.0, 300.0, 45.0, round(11.0 / asset["height"], 3)]])
        self.assertEqual((group["collision"], group["cull"], group["shadow"]), (True, [0, 0], True))

    def test_meshes_keep_a_sane_scale(self) -> None:
        """At native scale 1 no plant is drawn far from the size it was modelled at: texel density, leaf size and
        the width of what it blocks all go with the scale. The flowers once stood at 3.6 times theirs."""
        shrunk = {"SM_BeachGrass", "SM_GrassClumps_Straight"}   # modelled as whole dunes of grass, 5-9 m high
        for native, spec, use, asset in variants():
            scale = spec["target"] * use.size / asset["height"]
            if use.mesh not in shrunk:
                self.assertGreater(scale, 0.4, f"{native} -> {use.mesh}")
            self.assertLess(scale, 2.1, f"{native} -> {use.mesh}")
            if use.under:
                self.assertLess(use.under_height / fab_nature.ASSETS[use.under]["height"], 1.0)

    def test_flower_beds_have_the_colour_they_are_called(self) -> None:
        """StyleHex' clumps are golden (1), cream (2) and violet (3): once red beds were golden and yellow ones cream."""
        clump = {name: ({u.mesh[-1] for u in spec["variants"] if "Flower_Clump" in u.mesh}, spec.get("look"))
                 for name, spec in fab_nature.REPLACE.items() if name.startswith("SM_FlowerBush_")}
        self.assertEqual(clump, {"SM_FlowerBush_Red": ({"2"}, "red"), "SM_FlowerBush_Yellow": ({"1"}, None),
                                 "SM_FlowerBush_Blue": ({"3"}, None), "SM_FlowerBush_White": ({"2"}, None)})

    def test_only_trees_with_a_trunk_to_walk_into(self) -> None:
        self.assertNotIn("S_Tree_C", fab_nature.ASSETS)         # the pack gave it no collision

    def test_the_undergrowth_stays_cheap(self) -> None:
        """Average LOD 0 triangles per plant where there are thousands: LuxArt's plants have no LODs and no Nanite."""
        budget = {"SM_GrassClump_A": 200, "SM_Fern_A": 700, "SM_Bush_A": 800, "SM_Bush_B": 700}
        for native, limit in budget.items():
            uses = [u for u in fab_nature.REPLACE[native]["variants"] if u.where in ("", "inland")]
            mean = sum(u.weight * fab_nature.ASSETS[u.mesh]["tris"] for u in uses) / sum(u.weight for u in uses)
            self.assertLess(mean, limit, native)
        for name, asset in fab_nature.ASSETS.items():
            self.assertLess(asset["tris"], 5500, name)

    def test_groups_keep_their_own_flags(self) -> None:
        flags = dict(collision=False, cull=[1000, 2000], shadow=False)
        groups, _ = fab_nature.translate({"SM_Bush_A": dict(flags, items=[[0.0, 0.0, 0.0, 0.0, 1.0]])})
        for group in groups.values():
            self.assertEqual({k: group[k] for k in flags}, flags)


if __name__ == "__main__":
    unittest.main()
