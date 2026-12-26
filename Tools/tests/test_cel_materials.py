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

    def shade(self, light, cls, albedo=(0.5, 0.5, 0.5), stencil=1.0, front=500.0, own=500.0):
        tone = self.materials.shadow_tone(dict(cel.params("x", {"cel": cls})))
        color = tuple(a * light for a in albedo) + (1.0,)
        scene = {"PPI_POST_PROCESS_INPUT0": color, "PPI_DIFFUSE_COLOR": albedo + (1.0,),
                 "PPI_ROUGHNESS": (tone, tone, tone, 1.0), "PPI_CUSTOM_STENCIL": (stencil, 0.0, 0.0, 0.0),
                 "PPI_SCENE_DEPTH": (front, 0.0, 0.0, 0.0), "PPI_CUSTOM_DEPTH": (own, 0.0, 0.0, 0.0)}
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

    def test_a_student_behind_something_is_left_alone(self):
        # under water or behind a wall the stencil is still set, but the picture there shows something else
        for front in (300.0, 5000.0):
            for got in self.shade(0.1, "cloth", front=front, own=front * 1.05):
                self.assertAlmostEqual(got, 0.05, places=6)
        # the two depth buffers may differ by a hair, also far away
        near = self.shade(0.1, "cloth")
        for front in (300.0, 5000.0):
            for got, want in zip(self.shade(0.1, "cloth", front=front, own=front * 1.001), near):
                self.assertAlmostEqual(got, want, places=6)

    def test_tone_stays_clear_of_lumen_reflections(self):
        for cls in cel.CLASSES:
            tone = self.materials.shadow_tone(dict(cel.params("x", {"cel": cls})))
            self.assertTrue(0.5 <= tone <= 1.0, cls)
        blonde = self.materials.shadow_tone(dict(cel="hair", shadow=cel.hair_shadow((0.92, 0.80, 0.50))[0]))
        black = self.materials.shadow_tone(dict(cel="hair", shadow=cel.hair_shadow((0.10, 0.10, 0.13))[0]))
        self.assertGreater(blonde, black)


class Gloss(unittest.TestCase):
    """The outfits' gloss code: matte cloth is left alone, leather takes a drawn highlight, metal mirrors sky and ground."""

    def setUp(self):
        self.materials = load_editor_module("materials")
        self.unreal = _EDITOR_MODULES["unreal"]
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.unreal.reset(tmp.name)
        self.unreal.register_texture("T_White", "color")

    def test_the_numbers_are_the_previews_numbers(self):
        from dai.anime.atelier import paint
        m = self.materials
        self.assertEqual(m.GLOSS_CODE, cel.GLOSS_CODE)
        self.assertEqual(paint.GLOSS_CODE, cel.GLOSS_CODE)
        for k, v in cel.GLOSS.items():
            self.assertEqual(m.GLOSS[k], v[1] if k == "strength" else v, k)

    def test_only_cloth_sheets_with_a_code_ask_for_it(self):
        self.assertNotIn("gloss", cel.params("M_Anime_X_Hair", {}))
        self.assertEqual(cel.params("M_Anime_X_Cloth", {"gloss": True})["gloss"], 1.0)

    def test_the_masters_build(self):
        mpc = self.materials.build_mpc() if hasattr(self.materials, "build_mpc") else self.unreal.MaterialParameterCollection("MPC")
        for name, masked in (("M_DA_Cel", False), ("M_DA_CelMasked", True)):
            mat = self.materials.build_cel(name, mpc, masked=masked)
            names = [e.props.get("parameter_name") for e in mat.expressions]
            self.assertEqual("Gloss" in names, not masked)
        self.assertEqual(self.unreal.LOG["warning"] + self.unreal.LOG["error"] + self.unreal.PROBLEMS, [])

    def look(self, gloss, normal, camera, prop, on=1.0):
        """Base colour or emission of a mid grey texel with this gloss, seen along `camera`, lit from the front above."""
        u = self.unreal
        mpc = self.materials.build_mpc()
        mat = self.materials.build_cel("M_DA_Cel", mpc)
        for e in mat.expressions:
            if e.props.get("parameter_name") == "Gloss":
                e.props["default_value"] = on
        alpha = 1.0 - cel.GLOSS_CODE * gloss
        got = u.evaluate(mat, getattr(u.MaterialProperty, prop), textures={"T_White": lambda *_: (0.4, 0.4, 0.4, alpha)},
                         vertex_normal=normal, camera_vector=camera)
        return lum(got)

    def test_each_surface_answers_the_light_in_its_own_way(self):
        import math
        sun = (0.3, 0.2, 0.93)
        size = math.sqrt(sum(c * c for c in sun))
        sun = tuple(c / size for c in sun)
        side = (1.0, 0.0, 0.0)
        facing = lambda gl, **kw: self.look(gl, sun, sun, "MP_EMISSIVE_COLOR", **kw)          # noqa: E731
        away = lambda gl: self.look(gl, side, sun, "MP_EMISSIVE_COLOR")                       # noqa: E731
        cloth, satin, leather, metal = (facing(g) for g in (0.0, cel.SATIN, cel.LEATHER, cel.METAL))
        self.assertLess(cloth, satin)
        self.assertLess(satin, leather)
        self.assertLess(leather, metal)
        self.assertGreater(leather, away(cel.LEATHER) + 0.05)                                 # a highlight, not a glow
        self.assertAlmostEqual(facing(cel.LEATHER, on=0.0), cloth, places=6)                  # materials without a code stay matte
        up, down = (0.0, 0.0, 1.0), (0.0, 0.0, -1.0)
        eye = (0.0, 0.8, 0.6)
        base = lambda gl, n, e: self.look(gl, n, e, "MP_BASE_COLOR")                          # noqa: E731
        self.assertGreater(base(cel.METAL, up, eye), 1.5 * base(cel.METAL, down, (0.0, 0.8, -0.6)))
        self.assertAlmostEqual(base(0.0, up, eye), base(0.0, down, (0.0, 0.8, -0.6)), places=6)


if __name__ == "__main__":
    unittest.main()
