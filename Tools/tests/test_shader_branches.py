"""Reads that are skipped where nobody would see them (materials.Graph.reads, Tools/worldtest/pixels.py).

The shader code of those branches is the only code of ours that Unreal's compiler sees, so it is compiled here as well, in
a function like the one Unreal writes around a Custom node. Whether the pictures stay the same is asked of the graphs
themselves: with the branches and without, every output must come out alike.
"""

from __future__ import annotations

import importlib.util
import random
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "Tools" / "worldtest"))

import masters  # noqa: E402

BRANCHED = {"M_Terrain": "M_DA_Terrain", "M_Ocean": "M_DA_Water", "M_LakeWater": "M_DA_Water", "M_River": "M_DA_River",
            "M_RoadPaving": "M_DA_Road"}
# What a Custom node finds around it in Unreal (Common.ush, the view's uniform buffer), as far as the branches use it
AROUND = """
typedef float MaterialFloat; typedef float2 MaterialFloat2; typedef float4 MaterialFloat4;
struct ViewData { float MaterialTextureDerivativeMultiply; SamplerState MaterialTextureBilinearWrapedSampler; SamplerState MaterialTextureBilinearClampedSampler; };
ParameterBlock<ViewData> View;
MaterialFloat4 UnpackNormalMap(MaterialFloat4 t) { float2 n = t.rg * 2.0 - 1.0; return float4(n, sqrt(saturate(1.0 - dot(n, n))), 1.0); }
MaterialFloat4 Texture2DSampleGrad(Texture2D t, SamplerState s, float2 uv, float2 dx, float2 dy) { return t.SampleGrad(s, uv, dx, dy); }
"""


def branches(material):
    return [e for e in material.expressions if type(e).__name__ == "MaterialExpressionCustom"]


def wrapped(node):
    """The function Unreal makes of a Custom node: its pins as parameters, a sampler beside every texture."""
    pins = []
    for pin in node.INPUTS:
        pins.append(f"Texture2D {pin}, SamplerState {pin}Sampler" if pin.startswith("Tex") else
                    f"MaterialFloat{'' if pin == 'When' else 2} {pin}")
    pins += [f"inout MaterialFloat4 {out}" for out in node.OUTPUTS[1:]]
    return f"MaterialFloat4 CustomExpression0({', '.join(pins)})\n{{\n{node.props['code']}\n}}\n"


class BranchTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.u, cls.instances = masters.graphs()

    def test_the_large_materials_have_them(self):
        for name, master in BRANCHED.items():
            with self.subTest(name):
                self.assertEqual(self.instances[name].parent.name, master)
                self.assertGreater(len(branches(self.instances[name].parent)), 5)

    def test_no_vertex_reads_through_one(self):
        """The size of a pixel on a texture does not exist in a vertex shader: one branch there and nothing compiles."""
        for material in {self.instances[name].parent for name in BRANCHED}:
            todo = [n for prop, (n, _) in material.outputs.items() if "WORLD_POSITION_OFFSET" in str(prop)]
            todo += [n.inputs["VS"][0] for n in material.expressions if type(n).__name__.endswith("VertexInterpolator")]
            seen = set()
            while todo:
                n = todo.pop()
                if n not in seen:
                    seen.add(n)
                    todo += [m for m, _ in n.inputs.values()]
            self.assertEqual({type(n).__name__ for n in seen} & {"MaterialExpressionCustom", "MaterialExpressionDDX",
                                                                 "MaterialExpressionDDY", "MaterialExpressionPixelDepth"}, set())

    def test_an_engine_that_refuses_them_gets_plain_nodes(self):
        from duel_academy_loader import scripts
        u = self.u
        kept = u.Kept()
        self.addCleanup(kept.restore)
        with scripts(u):
            materials = importlib.import_module("duel_academy.materials")
            def refused(material):
                return ["error X3004"] if branches(material) else []
            own, materials._compile_report = materials._compile_report, refused
            try:
                plain = materials.build_terrain()
            finally:
                materials._compile_report = own
            self.assertEqual(branches(plain), [])
            self.assertNotIn("M_DA_Terrain", materials.COMPILE_ERRORS)
            self.assertGreater(sum(type(e).__name__.startswith("MaterialExpressionTextureSample") for e in plain.expressions), 50)

            # ... and looks the same, but for the second copy of the grounds that only branches can afford
            turned, materials.TURNED_LAYERS = materials.TURNED_LAYERS, set()
            try:
                branched = materials.build_terrain()
            finally:
                materials.TURNED_LAYERS = turned
            self.assertGreater(len(branches(branched)), 5)
            rng, prop = random.Random(3), u.MaterialProperty
            for _ in range(60):
                weights = [rng.choice([0.0, 0.0, 0.0, 0.25]) for _ in range(7)]
                maps = {"T_TerrainSplatA": tuple(weights[:4]), "T_TerrainSplatB": (*weights[4:], 0.0),
                        "T_WaterShore": tuple(rng.random() for _ in range(4))}

                class Textures(dict):
                    def __missing__(self, name):
                        shade = maps.get(name) or tuple(random.Random(name).uniform(0.2, 0.8) for _ in range(4))
                        self[name] = lambda u_, v_: shade
                        return self[name]
                at = (rng.uniform(-9e4, 9e4), rng.uniform(-9e4, 9e4), rng.choice([-400.0, 90.0, 3000.0, 9000.0]))
                for out in (prop.MP_BASE_COLOR, prop.MP_NORMAL, prop.MP_ROUGHNESS, prop.MP_SPECULAR):
                    a, b = (u.evaluate(m, out, world_position=at, uvs={0: (0.3, 0.6)}, textures=Textures({"": None}), time=7.0,
                                       vertex_normal=(0.6, 0.0, 0.8)) for m in (plain, branched))
                    for x, y in zip(a, b):
                        self.assertAlmostEqual(x, y, delta=0.002)       # (half a step of an 8-bit colour)

    @unittest.skipUnless(importlib.util.find_spec("slangpy"), "needs slangpy (pip install slangpy), an HLSL compiler")
    def test_the_code_compiles(self):
        import slangpy
        device = slangpy.create_device(type=slangpy.DeviceType.cpu)
        codes = {}
        for material in {i.parent for i in self.instances.values()}:
            for node in branches(material):
                codes[node.props["code"]] = wrapped(node)
        self.assertGreater(len(codes), 2)
        for i, code in enumerate(codes.values()):
            device.load_module_from_source(f"branch{i}", AROUND + code)
        with self.assertRaises(Exception):
            device.load_module_from_source("wrong", AROUND + code.replace("Uv,", "Uvv,", 1).replace("MaterialFloat2 Uv,", "MaterialFloat2 U,"))


class CostTests(unittest.TestCase):
    def test_a_pixel_stays_as_cheap_as_it_is(self):
        """If more is meant: look at Tools/worldtest/pixels.py, then change the limits."""
        import pixels
        made = pixels.measure()
        limits = {"M_DA_Terrain": 22.0, "M_DA_Water": 15.0, "M_DA_River": 13.0, "M_DA_Road": 15.0, "M_DA_Master": 4.0,
                  "M_DA_PBRFoliage": 3.0, "M_DA_PBR": 3.0}
        for master, limit in limits.items():
            with self.subTest(master):
                self.assertLessEqual(made[master]["reads"], limit)
        self.assertLessEqual(sum(m["share"] * m["reads"] for m in made.values()), 12.0)


if __name__ == "__main__":
    unittest.main()
