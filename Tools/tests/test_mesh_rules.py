"""Material-slot and Nanite-fallback rules of the mesh importer (no Unreal needed)."""

import json
import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "DuelAcademyIsland" / "Content" / "Python"))

from duel_academy import mesh_rules as MR  # noqa: E402

PALETTE = {
    "M_GlassClear": {"kind": "glass"},
    "M_IntPlasterCream": {"kind": "toon"},
    "M_AcademyWall": {"kind": "opaque"},
}


class SlotTests(unittest.TestCase):
    def test_the_imported_name_wins_over_a_stale_slot_name(self):
        # a re-import over an older asset keeps the old slot name: the academy's plaster walls became glass
        self.assertEqual(MR.slot_key("M_GlassClear", "M_IntPlasterCream", PALETTE), "M_IntPlasterCream")

    def test_the_slot_name_is_used_when_there_is_no_imported_name(self):
        for imported in ("", "None", None, "NoSuchMaterial"):
            self.assertEqual(MR.slot_key("M_AcademyWall", imported, PALETTE), "M_AcademyWall")

    def test_importer_suffixes_are_stripped(self):
        self.assertEqual(MR.slot_key("x", "M_AcademyWall.001", PALETTE), "M_AcademyWall")
        self.assertEqual(MR.slot_key("x", "M_AcademyWall_001", PALETTE), "M_AcademyWall")
        self.assertIsNone(MR.slot_key("x", "y", PALETTE))


class FallbackTests(unittest.TestCase):
    def test_a_mesh_that_collides_keeps_every_triangle(self):
        self.assertEqual(MR.nanite_fallback({"collision": "complex", "folder": "Locations/academy"}, 269.0),
                         ("percent", 1.0))

    def test_a_large_mesh_without_collision_stays_within_a_centimetre(self):
        kind, percent = MR.nanite_fallback({"collision": "none", "folder": "Locations/academy"}, 269.0)
        self.assertEqual(kind, "error")
        self.assertLessEqual(percent / 100.0 * 269.0, 0.0101)

    def test_props_keep_the_engine_default(self):
        self.assertIsNone(MR.nanite_fallback({"collision": "simple", "folder": "Props"}, 2.0))


class LeafTests(unittest.TestCase):
    def test_every_plant_and_nothing_else_keeps_its_area(self):
        manifest = json.loads((REPO / "DuelAcademyIsland" / "SourceAssets" / "Data" / "assets.json").read_text(encoding="utf-8"))
        leafy = {e["name"] for e in manifest if MR.keeps_area(e)}
        for name in ("SM_BroadTree_A", "SM_PineTree_A", "SM_PalmTree_A", "SM_Bush_B", "SM_FlowerBush_Red", "SM_Fern_A",
                     "SM_GrassClump_A", "SM_Int_PottedPlant"):
            self.assertIn(name, leafy)
        self.assertEqual({n for n in leafy if "Plant" not in n and not any(k in n for k in ("Tree_", "Bush_", "Fern_", "Grass"))}, set())
        self.assertFalse(MR.keeps_area({"name": "SM_Rock_A", "nanite": True}))
        self.assertFalse(MR.keeps_area({"name": "SM_Bush_A", "nanite": False}))


class AuditTests(unittest.TestCase):
    def test_translucent_material_on_a_nanite_mesh_is_reported(self):
        got = MR.mesh_problems("SM_A", True, [("M_IntPlasterCream", "MI_M_GlassClear", True)], 10, 10)
        self.assertEqual(len(got), 2)       # wrong material, and Nanite is refused

    def test_simplified_collision_is_reported(self):
        self.assertTrue(MR.mesh_problems("SM_A", True, [("M_AcademyWall", "MI_M_AcademyWall", False)], 21061, 201740))

    def test_a_correct_mesh_is_clean(self):
        self.assertEqual(MR.mesh_problems("SM_A", True, [("M_AcademyWall", "MI_M_AcademyWall", False)], 10, 10), [])
        self.assertEqual(MR.mesh_problems("SM_G", False, [("M_GlassClear", "MI_M_GlassClear", True)], 10, None), [])


class ExactUvTests(unittest.TestCase):
    def test_what_is_mapped_in_metres_over_a_kilometre_keeps_its_uvs(self):
        import json
        data = Path(__file__).resolve().parents[2] / "DuelAcademyIsland" / "SourceAssets" / "Data" / "assets.json"
        exact = {e["name"] for e in json.loads(data.read_text(encoding="utf-8")) if MR.needs_exact_uvs(e)}
        self.assertGreater(sum(n.startswith("SM_River_") for n in exact), 20)
        self.assertIn("SM_Road_main_road", exact)                        # (Nanite keeps its own, finer than 16 bits)
        self.assertNotIn("SM_BroadTree_C", exact)
        self.assertNotIn("SM_Terrain_00_00", exact)


class LightDetailTests(unittest.TestCase):
    def test_terrain_with_a_shore_gets_a_finer_distance_field(self):
        self.assertEqual(MR.light_detail({"name": "SM_Terrain_06_05"}, 21.4), 2.0)
        self.assertEqual(MR.light_detail({"name": "SM_Terrain_02_07"}, -2.3), 2.0, "a bed two metres down is seen")
        self.assertIsNone(MR.light_detail({"name": "SM_Terrain_00_00"}, -43.5), "the deep sea")
        self.assertIsNone(MR.light_detail({"name": "SM_Ocean"}, 0.0))


if __name__ == "__main__":
    unittest.main()
