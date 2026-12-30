"""The clothes of the cast stay over the skin while it moves (Tools/dai/anime/fitcheck.py).

settle_skin runs on a small leg with two bones, so the test needs bpy (cxx.py finds it) but no base models and no takes.
"""
import json
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import cxx  # noqa: E402


@cxx.needs_bpy("the fit of the clothes on a moving body")
class CastFit(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        run = cxx.run_bpy(HERE / "fit" / "settle.py")
        line = next((x for x in run.stdout.splitlines() if x.startswith("FIT ")), None)
        assert line, (run.stdout + run.stderr)[-3000:]
        cls.r = json.loads(line[4:])

    def test_the_shared_cloth_slot_is_measured(self):
        """The wardrobe's outfits share one slot. While the check did not know it, it measured nothing and said 0."""
        self.assertEqual(self.r["layers"]["M_test_Cloth"], "Cloth")
        self.assertEqual(self.r["layers"]["M_test_JacketTint"], "Cloth")
        self.assertEqual(self.r["layers"]["M_Anime_OutlineSkin"], "ink")
        self.assertIsNone(self.r["layers"]["M_Anime_Outline"])
        self.assertEqual(self.r["above"], [True, True])

    def test_nothing_measured_is_no_pass(self):
        self.assertTrue(self.r["unmeasured"])

    def test_skin_that_came_through_the_cloth_stays_under_it(self):
        self.assertGreater(self.r["first"], 10, "the test leg no longer breaks through its sleeve: it proves nothing")
        self.assertLessEqual(self.r["left"], self.r["first"] // 10)
        self.assertEqual(self.r["again"], self.r["left"], "what was written to the mesh is not what was measured")

    def test_skin_deep_in_close_fitting_cloth_is_removed(self):
        self.assertGreater(self.r["gone"], self.r["faces"] // 4)
        self.assertLess(self.r["gone"], self.r["faces"])
        self.assertEqual(self.r["kept"], 0, "one can look into a wide sleeve")

    def test_a_lining_covers_nothing(self):
        """The inner wall of a glove faces the skin: taken for its outside, it pushed the skin out through the glove."""
        self.assertEqual(self.r["lined"], 0)
        outside, inside, sunk = self.r["walls"]
        self.assertEqual(outside, 0, "the outside of a sleeve is no lining")
        self.assertEqual(inside, self.r["faces"])
        self.assertEqual(sunk, 0, "cloth a little under the skin still faces outwards")

    def test_what_is_through_at_rest_counts(self):
        """Ink of skin close under a glove, and faces that cut through while their corners are all under the cloth."""
        self.assertGreater(self.r["close"][0], 100)
        self.assertLessEqual(self.r["close"][1], self.r["close"][0] // 10)
        self.assertGreater(self.r["between"][0], 20)
        self.assertEqual(self.r["between"][1], 0, "a face that is through between corners that never are has to go")
        self.assertGreater(self.r["cut"], 0)
        self.assertGreater(self.r["left_faces"], 0, "only those faces")
        self.assertGreater(self.r["report"]["poke"].get("skin>Cloth", 0), 20)
        self.assertGreater(self.r["report"]["depth"], 2.0)

    def test_the_armature_is_left_at_rest(self):
        """The eye check (bespoke.eye_clearance) looks at the character as build_model leaves it."""
        self.assertLess(self.r["turned"], 1e-6)

    def test_the_build_uses_it(self):
        anime = HERE.parent / "dai" / "anime"
        self.assertIn("fitcheck.settle_skin(body, worn, arm", (anime / "models.py").read_text(encoding="utf-8"))
        self.assertIn("    _mark_lining(obj, body,", (anime / "wardrobe.py").read_text(encoding="utf-8"))

    def test_only_the_skin_at_fault_moves(self):
        self.assertLess(self.r["moved"], 0.03)
        self.assertLess(self.r["moved_far"], 1e-5)
        for total in self.r["weights"]:
            self.assertAlmostEqual(total, 1.0, places=4)


if __name__ == "__main__":
    unittest.main()
