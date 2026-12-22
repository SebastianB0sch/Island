"""
The cast's shading in Unreal, checked without the engine: M_DA_Cel tells the cel post-process through its roughness which
shadow colour a surface falls into, and PP_DA_Cel must turn that into the tones of Tools/dai/anime/cel.py. The graphs are
built and evaluated against the recording stand-in for the `unreal` module (Tools/tests/water/fake_unreal.py).
"""
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))
from test_water_engine import _EDITOR_MODULES, load_editor_module  # noqa: E402

from dai.anime import cel  # noqa: E402

LUMA = (0.3, 0.59, 0.11)


def lum(c):
    return sum(a * b for a, b in zip(c, LUMA))


class CelPost(unittest.TestCase):
    def setUp(self):
        self.materials = load_editor_module("materials")
        self.unreal = _EDITOR_MODULES["unreal"]
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.unreal.reset(tmp.name)
        self.post = self.materials.build_cel_post()
        self.assertEqual(self.unreal.LOG["warning"] + self.unreal.LOG["error"] + self.unreal.PROBLEMS, [])

    def shade(self, light, cls, albedo=(0.5, 0.5, 0.5), stencil=1.0):
        tone = self.materials.shadow_tone(dict(cel.params("x", {"cel": cls})))
        color = tuple(a * light for a in albedo) + (1.0,)
        scene = {"PPI_POST_PROCESS_INPUT0": color, "PPI_DIFFUSE_COLOR": albedo + (1.0,),
                 "PPI_ROUGHNESS": (tone, tone, tone, 1.0), "PPI_CUSTOM_STENCIL": (stencil, 0.0, 0.0, 0.0)}
        return self.unreal.evaluate(self.post, self.unreal.MaterialProperty.MP_EMISSIVE_COLOR, scene=scene)

    def test_lit_surfaces_keep_their_colour(self):
        for cls in ("skin", "face", "hair", "cloth", "flat"):
            for got, want in zip(self.shade(1.0, cls), (0.5, 0.5, 0.5)):
                self.assertAlmostEqual(got, want, places=6, msg=cls)

    def test_shadow_takes_the_hue_of_its_class(self):
        for cls in ("skin", "cloth"):
            got = self.shade(0.1, cls)
            want = cel.CLASSES[cls]["shadow"]
            for a, b in zip(got, want):
                self.assertAlmostEqual(a / lum(got), b / lum(want), places=5, msg=cls)
        skin, cloth = self.shade(0.1, "skin"), self.shade(0.1, "cloth")
        self.assertGreater(skin[0], skin[2] * 1.3)              # reddened
        self.assertGreater(cloth[2], cloth[0] * 1.2)            # blue
        self.assertGreater(lum(skin), lum(cloth))

    def test_eyes_stay_brighter_than_the_face_in_shade(self):
        self.assertGreater(lum(self.shade(0.1, "flat")), 1.1 * lum(self.shade(0.1, "face")))

    def test_only_the_cast_is_banded(self):
        for got in self.shade(0.1, "cloth", stencil=0.0):
            self.assertAlmostEqual(got, 0.05, places=6)

    def test_tone_stays_clear_of_lumen_reflections(self):
        for cls in cel.CLASSES:
            tone = self.materials.shadow_tone(dict(cel.params("x", {"cel": cls})))
            self.assertTrue(0.5 <= tone <= 1.0, cls)
        blonde = self.materials.shadow_tone(dict(cel="hair", shadow=cel.hair_shadow((0.92, 0.80, 0.50))[0]))
        black = self.materials.shadow_tone(dict(cel="hair", shadow=cel.hair_shadow((0.10, 0.10, 0.13))[0]))
        self.assertGreater(blonde, black)


if __name__ == "__main__":
    unittest.main()
