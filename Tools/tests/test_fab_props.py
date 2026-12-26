"""Tests for the optional Fab prop/rock swapper (Tools/dai/fab_props.py).

The module is pure Python so it runs without Unreal or Blender.  How the draw,
the flags and the placement work is tested in test_fab_swap.py.
"""

from __future__ import annotations

import math
import re
import sys
import unittest
from pathlib import Path

TOOLS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(TOOLS))

from dai import fab_props  # noqa: E402


ROCKS = {"SM_Rock_A", "SM_Rock_B", "SM_Rock_C", "SM_Rock_D", "SM_CliffRock_A", "SM_VolcanicRock_A", "SM_Pebbles_A"}
PROPS = {"SM_LampPost", "SM_BeachUmbrella"}
# Swapped once for College Raimon meshes that are something else (a table for the vending machine, an ashtray for
# the bin ...) and for a palm without a pot: the native props are right.
NATIVE_AGAIN = {"SM_Bollard", "SM_Planter", "SM_VendingMachine", "SM_TrashBin", "SM_BeachChair"}

# the native rocks' footprint in metres at scale 1 (Tools/dai/assets/props.py rock()/blob()): placement cleared
# this much ground, and the Fab rock is what collides
FOOTPRINT = {"SM_Rock_C": 3.0, "SM_CliffRock_A": 13.6}


def turned(vector, rot):
    """A vector after Unreal's rotator (pitch, yaw, roll): the rows of FRotationMatrix are the turned axes."""
    sp, cp, sy, cy, sr, cr = (f(math.radians(a)) for a in rot for f in (math.sin, math.cos))
    axes = ((cp * cy, cp * sy, sp),
            (sr * sp * cy - cr * sy, sr * sp * sy + cr * cy, -sr * cp),
            (-(cr * sp * cy + sr * sy), cy * sr - cr * sp * sy, cr * cp))
    return tuple(round(sum(v * axis[k] for v, axis in zip(vector, axes)), 6) for k in range(3))


class FabPropsTests(unittest.TestCase):
    def test_all_target_groups_are_covered(self) -> None:
        self.assertEqual(set(fab_props.REPLACE), ROCKS | PROPS)

    def test_props_that_are_not_what_their_name_says_stay_native(self) -> None:
        for name in NATIVE_AGAIN:
            self.assertFalse(fab_props.is_replaced(name), name)
        groups, stats = fab_props.translate({k: dict(items=[[0.0, 0.0, 0.0, 0.0, 1.0]]) for k in NATIVE_AGAIN})
        self.assertEqual((groups, stats), ({}, {}))

    def test_the_tables_agree(self) -> None:
        used = {use.mesh for spec in fab_props.REPLACE.values() for use in spec["variants"]}
        self.assertEqual(used, set(fab_props.ASSETS))
        for name, asset in fab_props.ASSETS.items():
            self.assertTrue(asset["path"].endswith(f"/{name}.{name}"), name)
            for key in ("height", "width", "depth", "tris"):
                self.assertGreater(asset[key], 0, name)
            self.assertIn(asset["category"], fab_props.CATEGORIES)

    def test_college_raimon_stands_up(self) -> None:
        """These meshes are authored with -Y up. A roll of -90 hung 282 lamp posts below the ground; without one the
        parasols lay on their side."""
        college = {n: a for n, a in fab_props.ASSETS.items() if a["path"].startswith(fab_props.COLLEGE)}
        self.assertEqual(len(college), 2)
        for name, asset in college.items():
            self.assertEqual(turned((0, -1, 0), asset["rot"]), (0, 0, 1), name)
            self.assertEqual(asset["ground"], 0.0, name)
        self.assertEqual(turned((0, -1, 0), (0.0, 0.0, -90.0)), (0, 0, -1))     # what it was

    def test_the_rotation_reaches_the_group(self) -> None:
        groups, _ = fab_props.translate({"SM_LampPost": dict(items=[[0.0, 0.0, 250.0, 0.0, 1.0]])})
        group = groups["SM_ao017_polelight_1_lv1"]
        self.assertEqual(group["rot"], [0.0, 0.0, 90.0])
        self.assertEqual(group["items"][0][2], 250.0)           # the foot stays on the ground

    def test_the_lamp_head_is_at_the_light(self) -> None:
        """layout.py hangs the light at PROP_LIGHTS' offset; the Fab lamp's head is the top 12 % of the mesh."""
        source = (TOOLS / "dai" / "assets" / "props.py").read_text(encoding="utf-8")
        light = float(re.search(r'"SM_LampPost": dict\(offset=\(0, 0, ([\d.]+)\)', source).group(1))
        top = fab_props.REPLACE["SM_LampPost"]["target"]
        self.assertTrue(0.88 * top < light < top, (light, top))

    def test_rocks_are_as_wide_as_the_place_cleared_for_them(self) -> None:
        for native, width in FOOTPRINT.items():
            spec = fab_props.REPLACE[native]
            for use in spec["variants"]:
                asset = fab_props.ASSETS[use.mesh]
                scale = spec["target"] * use.size / asset["height"]
                self.assertLess(max(asset["width"], asset["depth"]) * scale, width * 1.3, f"{native} -> {use.mesh}")

    def test_rocks_keep_a_sane_scale_and_are_bedded_in(self) -> None:
        for native in ROCKS - {"SM_Pebbles_A"}:
            spec = fab_props.REPLACE[native]
            self.assertGreater(spec["sink"], 0.0, native)
            for use in spec["variants"]:
                scale = spec["target"] * use.size / fab_props.ASSETS[use.mesh]["height"]
                self.assertLess(scale, 2.2, f"{native} -> {use.mesh}")

    def test_lava_rock_has_its_own_look(self) -> None:
        groups, _ = fab_props.translate({"SM_VolcanicRock_A": dict(items=[[0.0, 0.0, 0.0, 0.0, 1.0]]),
                                         "SM_Rock_C": dict(items=[[9.0, 0.0, 0.0, 0.0, 1.0]])})
        self.assertEqual(sorted(g.get("look", "") for g in groups.values()), ["", "volcanic"])


if __name__ == "__main__":
    unittest.main()
