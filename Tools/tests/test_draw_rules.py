"""What the renderer is spared (duel_academy/draw_rules.py), and that the leaves are still before the engine stops asking them
(materials.py _plant). No Unreal needed."""

import math
import sys
import unittest
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "DuelAcademyIsland" / "Content" / "Python"))
sys.path.insert(0, str(REPO / "Tools" / "worldtest"))

from duel_academy import draw_rules as DR  # noqa: E402


def rows(size_m, distance_cm):
    return size_m * DR.SCREEN / (distance_cm / 100.0)


class RulesTests(unittest.TestCase):
    def test_a_prop_goes_when_it_is_six_rows_tall_and_never_later_than_the_layout_wants(self):
        near, far = DR.drawn_to(1.0)
        self.assertAlmostEqual(rows(1.0, far), DR.PROP_ROWS, 1)
        self.assertLess(near, far)
        self.assertEqual(DR.drawn_to(1.0, 6000, 9000), (6000.0, 9000.0))
        self.assertLess(DR.drawn_to(0.1, 6000, 9000)[1], 4000)
        self.assertEqual(DR.drawn_to(12.0), (0.0, 0.0))                       # a tree is seen from everywhere
        self.assertEqual(DR.drawn_to(12.0, 100, 200), (100.0, 200.0))

    def test_small_things_neither_cast_shadows_nor_light_the_world(self):
        self.assertFalse(DR.casts_shadow(0.2))
        self.assertTrue(DR.casts_shadow(0.9))
        self.assertFalse(DR.casts_shadow(0.9, wanted=False))
        self.assertFalse(DR.lights_world("SM_GrassClump_A", 1.0))
        self.assertTrue(DR.lights_world("SM_BroadTree_A", 9.0))

    def test_signs_and_lamps_outlast_what_can_be_read_or_seen(self):
        self.assertGreaterEqual(DR.sign_drawn_to(5.0), 2000.0)
        self.assertLess(rows(0.4, DR.sign_drawn_to(40.0)), DR.LETTER_ROWS + 0.1)
        self.assertEqual(DR.lamp_drawn_to(26000.0), (0.0, 0.0))
        for radius in (400.0, 1000.0, 2500.0):
            for night in (False, True):
                far, fade = DR.lamp_drawn_to(radius, night)
                self.assertGreater(far - fade, 4.0 * min(radius, 900.0))
        self.assertGreater(DR.lamp_drawn_to(1000.0, True)[0], DR.lamp_drawn_to(1000.0)[0])

    def test_every_leaf_has_the_reach_of_its_mesh(self):
        for mesh, leaf in (("SM_GrassClump_A", "MT_GrassClump_A_0"), ("SM_BroadTree_B", "MT_BroadTree_B_1"),
                           ("SM_PalmTree_A", "MT_PalmTree_A_1"), ("SM_PineTree_A", "MT_PineTree_A_1"),
                           ("SM_Bush_A", "MT_Bush_A_0"), ("SM_FlowerBush_Red", "MT_FlowerBush_Red_0")):
            self.assertTrue(DR.is_plant(mesh))
            self.assertGreater(DR.wind_off(mesh), DR.plant(leaf)["WindReach"])
        self.assertFalse(DR.is_plant("SM_Bench"))
        # flags and nets hang on meshes of any name
        self.assertGreater(DR.wind_off("SM_Harbor_Main"), DR.plant("M_FlagRed")["WindReach"])


class WindTests(unittest.TestCase):
    """The graph as materials.py builds it, computed."""

    @classmethod
    def setUpClass(cls):
        import masters
        cls.unreal, cls.assets = masters.graphs()

    def instance(self, name):
        return self.assets[name]

    def sway(self, name, up, away, time):
        P = self.unreal.MaterialProperty
        return self.unreal.evaluate(self.instance(name), P.MP_WORLD_POSITION_OFFSET, world_position=(50.0, 20.0, 1000.0 + up),
                                    object_position=(40.0, 0.0, 1000.0), camera_position=(40.0 + away, 0.0, 1000.0), time=time)

    def color(self, name, luck, up):
        P = self.unreal.MaterialProperty
        return self.unreal.evaluate(self.instance(name), P.MP_BASE_COLOR, world_position=(0.0, 0.0, up), object_position=(0.0, 0.0, 0.0),
                                    instance_random=luck, uvs={0: (0.5, 0.5)}, textures=self.textures(name))

    def textures(self, name):
        return {e.props["texture"].name: (lambda u, v: (0.4, 0.5, 0.2, 1.0)) for e in self.instance(name).parent.expressions
                if "texture" in e.props}

    def test_leaves_sway_near_the_camera_and_are_still_before_the_engine_stops_asking(self):
        for name, height in (("MT_GrassClump_A_0", 60.0), ("MT_BroadTree_A_1", 1000.0), ("M_FlagRed", 700.0)):
            near = [self.sway(name, height, 200.0, t / 7.0) for t in range(120)]
            wide = [math.hypot(*o[:2]) for o in near]
            self.assertGreater(max(wide) - min(wide), 2.0, name)
            self.assertLess(max(wide), DR.MOST_SWAY, name)
            self.assertTrue(all(o[2] == 0.0 for o in near))
            step = max(math.dist(a, b) for a, b in zip(near, near[1:]))
            self.assertLess(step * 7.0, 90.0, f"{name} whips about")          # cm a second
            off = DR.plant(name)["WindReach"]
            self.assertEqual(max(abs(c) for t in range(40) for c in self.sway(name, height, off + 60.0, t / 7.0)), 0.0, name)

    def test_a_plant_stands_firm_at_its_foot(self):
        for t in range(20):
            self.assertLess(max(map(abs, self.sway("MT_BroadTree_A_1", 0.0, 200.0, t / 5.0))), 1e-6)

    def test_no_two_trees_are_the_same_green_but_all_flags_are_the_same_red(self):
        a, b = (self.color("MT_BroadTree_A_1", luck, 1000.0) for luck in (0.05, 0.95))
        self.assertGreater(b[0] / a[0], 1.15)
        self.assertLess(b[2] / a[2], 0.92)
        self.assertLess(self.color("MT_GrassClump_A_0", 0.5, 0.0)[1], 0.7 * self.color("MT_GrassClump_A_0", 0.5, 60.0)[1])
        self.assertEqual(self.color("M_FlagRed", 0.0, 700.0), self.color("M_FlagRed", 1.0, 700.0))


class WallTests(unittest.TestCase):
    """The weather on walls and floors (materials.py build_master)."""

    @classmethod
    def setUpClass(cls):
        import masters
        cls.unreal, cls.assets = masters.graphs()

    def wall(self, name, at, grunge, what="MP_BASE_COLOR", depth=500.0, built_at=(0.0, 0.0, 0.0)):
        i = self.assets[name]
        textures = {e.props["texture"].name: lambda u, v: (0.5,) * 3 + (1.0,) for e in i.parent.expressions if "texture" in e.props}
        textures["T_Grunge_D"] = grunge
        return self.unreal.evaluate(i, getattr(self.unreal.MaterialProperty, what), world_position=tuple(a + b for a, b in zip(at, built_at)),
                                    object_position=built_at, vertex_normal=(0.0, -1.0, 0.0), uvs={0: (0.2, 0.3)}, textures=textures, pixel_depth=depth)

    @staticmethod
    def stain(u, v):
        return (0.5 + 0.5 * math.sin(6.283 * (u + v)),) * 3 + (1.0,)

    def test_a_wall_is_stained_in_metres_and_the_stain_goes_where_the_wall_goes(self):
        name = "M_Asphalt" if "M_Asphalt" in self.assets else "M_AcademyRoof"
        here = [self.wall(name, (x, 0.0, 300.0), self.stain)[0] for x in range(0, 4000, 250)]
        self.assertGreater(max(here) / min(here), 1.2)
        self.assertLess(max(here) / min(here), 1.7)
        moved = [self.wall(name, (x, 0.0, 300.0), self.stain, built_at=(70000.0, -300.0, 90.0))[0] for x in range(0, 4000, 250)]
        for a, b in zip(here, moved):
            self.assertAlmostEqual(a, b, 4)

    def test_on_average_the_palette_keeps_its_colours(self):
        def even(u, v):
            return (0.5, 0.5, 0.5, 1.0)
        for name in ("M_WhiteWall", "M_AcademyWall"):
            tint = self.assets[name].vectors["Tint"]
            tint = (tint.r, tint.g, tint.b) if hasattr(tint, "r") else tuple(tint)[:3]
            for got, want in zip(self.wall(name, (0.0, 0.0, 100.0), even), tint):
                self.assertAlmostEqual(got / want, 1.0, delta=0.05)

    def test_the_grain_fades_with_distance(self):
        name = next(n for n, i in self.assets.items() if i.parent.name == "M_DA_Master" and i.scalars.get("DetailStrength", 0) > 0.4
                    and getattr(i.textures.get("DetailTex"), "name", "") == "T_Concrete_D")

        def grain(depth):                                               # (evaluate() reads the master's own texture)
            with mock.patch.dict(self.assets[name].scalars, Weather=0.0):
                a, b = (self.wall(name, (0.0, 0.0, 100.0), lambda u, v: (d,) * 3 + (1.0,), depth=depth)[0] for d in (0.3, 0.7))
            return b / a - 1.0
        self.assertGreater(grain(500.0), 2.0 * grain(9000.0))
        self.assertGreater(grain(9000.0), 0.0)


class LevelTests(unittest.TestCase):
    """The level as the editor's scripts build it."""

    @classmethod
    def setUpClass(cls):
        import island
        cls.world = island.load()

    def test_only_landmarks_and_plants_are_drawn_from_everywhere(self):
        for a in self.world.of("DAInstancedScatter"):
            mesh, items, _, far, _, shadow = a.instances
            e = mesh.get_bounds().box_extent
            size = 2.0 * max(e.x, e.y, e.z) / 100.0
            if size * 2.0 < DR.SHADOW_M:
                self.assertFalse(shadow, mesh.name)
            if not far:
                self.assertGreater(size * 3.0, DR.ALWAYS_M, mesh.name)

    def test_lamps_and_signs_end_somewhere(self):
        endless = [a for a in self.world.of("PointLight") for p in a.parts.values() if not p.props.get("max_draw_distance")]
        self.assertLess(len(endless), 40)              # the large ones: beacons, the volcano, the arena
        for a in self.world.of("TextRenderActor"):
            self.assertGreater(next(iter(a.parts.values())).props["ld_max_draw_distance"], 0.0)

    def test_water_is_laid_in_tiles(self):
        """One sheet of a million triangles was drawn whole in every view."""
        tris = {n: len(self.world.meshes.info[n]["bounds"]) and self.world.meshes.info[n]["seen"]
                for n in self.world.meshes.info if self.world.meshes.entry[n]["folder"] == "Water"}
        self.assertGreater(len(tris), 100)
        self.assertLess(max(tris.values()), 70000)
        self.assertGreater(sum(tris.values()), 1_500_000)


if __name__ == "__main__":
    unittest.main()
