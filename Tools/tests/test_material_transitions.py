"""Seamless material transitions.

  * the terrain layers of M_DA_Terrain are blended by height: a layer is exactly absent at weight 0 and
    exactly complete at weight 1 whatever the relief and the break-up noise say, and in between the relief
    decides where it shows first;
  * M_DA_Road (road ribbons, paved bridge decks) is the terrain's own surface function: at paving coverage 0
    it returns what M_DA_Terrain returns at that spot of the island - colour, roughness and normal - and at
    coverage 1 what a fully paved piece of ground returns, in a mirrored level too;
  * the relief maps come out of the layers' normal maps (textures.height_from_normal);
  * steep rock is projected from the side too, the shipped tiles meet themselves, no splat weight or waterline
    steps within a texel, and textures run round towers and domes without a cut (MeshBuilder.wrap_uv);
  * the pipeline's ribbons carry that coverage: a rim of 0 round every edge that meets the ground.

The material graphs are built against the recording stand-in for the `unreal` module (see
test_water_engine.py); nothing here has run in the engine.

    python -m unittest Tools.tests.test_material_transitions -v
"""

import functools
import hashlib
import importlib.util
import json
import math
import sys
import tempfile
import unittest
import unittest.mock
from pathlib import Path

import numpy as np

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "Tools"))
sys.path.insert(0, str(REPO / "Tools" / "tests"))

import derived  # noqa: E402
from test_water_engine import _EDITOR_MODULES, load_editor_module  # noqa: E402

LAYERS = ("Grass", "ForestFloor", "Sand", "WetSand", "Ash", "Rock", "Dirt", "Paving")
# layer -> (splat texture, channel index), as the terrain stage writes them
SPLAT = {"ForestFloor": ("B", 1), "Sand": ("A", 0), "WetSand": ("B", 2), "Ash": ("B", 0), "Rock": ("A", 1),
         "Dirt": ("A", 2), "Paving": ("A", 3)}
TEXTURES = (["T_Noise", "T_TerrainSplatA", "T_TerrainSplatB", "T_TerrainColor", "T_WaterShore", "T_Caustics", "T_WaterPatches"]
            + [f"T_Terrain_{layer}_{suffix}" for layer in LAYERS for suffix in ("BC", "N", "R", "H")])
TWO_PI = 2.0 * math.pi
ISLAND_MIN, ISLAND_SIZE = -153600.0, 307200.0


def wavy(name):
    """A smooth, repeatable texture: every channel its own sine pattern, values in 0.1 .. 0.9."""
    seed = np.frombuffer(hashlib.sha256(name.encode()).digest()[:24], np.uint8).astype(np.float64) / 255.0
    channels = [(3.0 + 9.0 * a, 2.0 + 11.0 * b, 6.283 * c) for a, b, c in zip(*seed[:12].reshape(3, 4).tolist())]

    def sample(u, v):
        return tuple([0.5 + 0.4 * math.sin(a * u + b * v + c) for a, b, c in channels])
    return sample


def constant(*rgba):
    return lambda u, v: tuple(float(c) for c in rgba)


def splat_textures(**weights):
    """Splat maps holding the given layer weights everywhere."""
    a, b = [0.0] * 4, [0.0] * 4
    for layer, w in weights.items():
        tex, ch = SPLAT[layer]
        (a if tex == "A" else b)[ch] = float(w)
    return {"T_TerrainSplatA": constant(*a), "T_TerrainSplatB": constant(*b)}


WAVY = {name: wavy(name) for name in TEXTURES}


@functools.lru_cache(maxsize=None)
def picture(name):
    """The bytes of a shipped map. Only for the few that several tests read: the largest are 4096 x 4096 x 4."""
    from PIL import Image
    with Image.open(SeamTests.FOLDER / name) as img:
        return np.asarray(img)


class MaterialCase(unittest.TestCase):
    """M_DA_Terrain and M_DA_Road, built once per class; every test starts from them as they were then."""

    @classmethod
    def setUpClass(cls):
        cls.materials = load_editor_module("materials")
        cls.importer = load_editor_module("importer")
        cls.unreal = _EDITOR_MODULES["unreal"]
        cls.tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.tmp.cleanup)
        (Path(cls.tmp.name) / "SourceAssets" / "Data").mkdir(parents=True, exist_ok=True)
        cls.kept = None

    def setUp(self):
        self.unreal.reset(self.tmp.name)
        if self.kept is None or not self.kept.restore():
            for name in TEXTURES:
                self.unreal.register_texture(name, self.importer.texture_kind(name))
            cls = type(self)
            cls.terrain, cls.road = self.materials.build_terrain(), self.materials.build_road()
            cls.kept = self.unreal.Kept()
        self.assertEqual(self.unreal.LOG["warning"] + self.unreal.LOG["error"] + self.unreal.PROBLEMS, [])

    def value(self, asset, prop, textures=None, **kw):
        tex = {**WAVY, **(textures or {})}
        return self.unreal.evaluate(asset, getattr(self.unreal.MaterialProperty, prop), textures=tex, **kw)

    def assertClose(self, a, b, places=9, msg=None):
        self.assertEqual(len(a), len(b), msg)
        for x, y in zip(a, b):
            self.assertAlmostEqual(x, y, places=places, msg=msg)


def without_tones(materials):
    """The ground without the slow changes of its colour, so that a colour tells how much of a layer shows."""
    return unittest.mock.patch.object(materials, "GROUND_TONES", {})


class HeightBlendTests(MaterialCase):
    """A layer's own weight still decides whether it is there; its relief only decides where it starts."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        plain = without_tones(cls.materials)
        plain.start()
        cls.addClassCleanup(plain.stop)

    def flat_colours(self):
        tex = {f"T_Terrain_{layer}_BC": constant(0.1 + 0.1 * i, 0.9 - 0.1 * i, 0.3 + 0.05 * i, 1.0)
               for i, layer in enumerate(LAYERS)}
        return tex

    def surface(self, weights, heights=None, noise=0.5):
        tex = self.flat_colours()
        tex.update(splat_textures(**weights))
        tex["T_Noise"] = constant(noise, noise, noise, 1.0)
        tex["T_WaterShore"] = constant(0.0, 0.0, 0.0, 0.0)             # dry land: wet ground has colours of its own
        for layer, h in (heights or {}).items():
            tex[f"T_Terrain_{layer}_H"] = constant(h, h, h, 1.0)
        return self.value(self.terrain, "MP_BASE_COLOR", tex, uvs={0: (0.31, 0.62)})

    def test_a_layer_at_weight_one_is_complete_and_at_zero_absent_whatever_the_relief(self):
        for layer in LAYERS[1:]:
            others = [name for name in LAYERS if name != layer]
            for noise in (0.0, 0.5, 1.0):
                # the same brightness noise on both sides: compare against the reference at this noise
                base = self.surface({}, noise=noise)
                full = self.surface({layer: 1.0}, noise=noise)
                # its relief at the bottom, everything else at the top (and the other way round)
                low = dict({name: 1.0 for name in others}, **{layer: 0.0})
                high = dict({name: 0.0 for name in others}, **{layer: 1.0})
                self.assertClose(self.surface({layer: 1.0}, low, noise), full, msg=f"{layer} complete, noise {noise}")
                self.assertClose(self.surface({layer: 0.0}, high, noise), base, msg=f"{layer} absent, noise {noise}")
            # and "complete" is that layer's own colour: the ratio to plain grass is the ratio of the albedos
            grass, own = self.flat_colours()["T_Terrain_Grass_BC"](0, 0), self.flat_colours()[f"T_Terrain_{layer}_BC"](0, 0)
            base, full = self.surface({}), self.surface({layer: 1.0})
            for c in range(3):
                self.assertAlmostEqual(full[c] / base[c], own[c] / grass[c], places=9, msg=layer)

    def test_between_zero_and_one_the_relief_decides(self):
        base, full = self.surface({}), self.surface({"Dirt": 1.0})

        def share(colour):          # how much of the dirt shows (0 grass .. 1 dirt)
            return (colour[0] - base[0]) / (full[0] - base[0])

        level = share(self.surface({"Dirt": 0.5}, {"Dirt": 0.5, "Grass": 0.5}))
        proud = share(self.surface({"Dirt": 0.5}, {"Dirt": 0.9, "Grass": 0.1}))
        sunk = share(self.surface({"Dirt": 0.5}, {"Dirt": 0.1, "Grass": 0.9}))
        self.assertAlmostEqual(level, 0.5, places=9)
        self.assertGreater(proud, 0.9)
        self.assertLess(sunk, 0.1)
        # steeper than a cross-fade: a quarter of the weight shows far less than a quarter of the layer
        self.assertLess(share(self.surface({"Dirt": 0.25}, {"Dirt": 0.5, "Grass": 0.5})), 0.1)
        # monotonic in the weight
        shares = [share(self.surface({"Dirt": w}, {"Dirt": 0.6, "Grass": 0.4})) for w in np.linspace(0.0, 1.0, 21)]
        self.assertEqual(shares, sorted(shares))
        self.assertEqual((shares[0], shares[-1]), (0.0, 1.0))

    def test_the_base_does_not_show_between_two_other_layers(self):
        # half one ground, half another: no grass (the bottom layer) in the joint, whatever the pair
        order = [name for name, _splat in self.materials.TERRAIN_LAYERS]
        self.assertEqual(tuple(order), LAYERS)
        black = {f"T_Terrain_{layer}_BC": constant(0.0, 0.0, 0.0, 1.0) for layer in LAYERS[1:]}
        black["T_Terrain_Grass_BC"] = constant(0.0, 1.0, 0.0, 1.0)
        black.update({f"T_Terrain_{layer}_H": constant(0.5, 0.5, 0.5, 1.0) for layer in LAYERS},
                     T_Noise=constant(0.5, 0.5, 0.5, 1.0), T_WaterShore=constant(0.0, 0.0, 0.0, 0.0))

        def green(**weights):
            return self.value(self.terrain, "MP_BASE_COLOR", dict(black, **splat_textures(**weights)),
                              uvs={0: (0.31, 0.62)})[1]
        self.assertGreater(green(), 0.5)
        for i, a in enumerate(LAYERS[1:]):
            for b in LAYERS[2 + i:]:
                for w in (0.1, 0.3, 0.5, 0.7, 0.9):
                    self.assertLess(green(**{a: 1.0 - w, b: w}), 1e-6, f"{a} {1 - w:.1f} / {b} {w}")

    def test_the_noise_moves_an_edge_but_never_a_pure_area(self):
        mid = {"Sand": 0.5}
        self.assertNotEqual(self.surface(mid, noise=0.1), self.surface(mid, noise=0.9))
        blend = self.materials.LAYER_BLEND
        self.assertEqual(set(blend), set(LAYERS[1:]))
        for layer, (k, soft) in blend.items():
            self.assertTrue(0.0 < k < 1.0 and soft > 0.0, layer)

    def test_every_layer_samples_its_relief_map(self):
        names = {e.props["texture"].name for e in self.terrain.expressions if e.props.get("texture")}
        self.assertLessEqual({f"T_Terrain_{layer}_H" for layer in LAYERS}, names)
        self.assertEqual(self.importer.texture_kind("T_Terrain_Grass_H"), "masks")

    def test_builds_without_the_relief_maps(self):
        # source assets from before this change: flat relief, the layers still blend
        self.unreal.reset(self.tmp.name)
        for name in TEXTURES:
            if not name.endswith("_H"):
                self.unreal.register_texture(name, self.importer.texture_kind(name))
        terrain = self.materials.build_terrain()
        self.materials.build_road()
        self.assertEqual(self.unreal.LOG["warning"] + self.unreal.LOG["error"] + self.unreal.PROBLEMS, [])
        tex = dict(self.flat_colours(), T_Noise=constant(0.5, 0.5, 0.5, 1.0), T_WaterShore=constant(0.0, 0.0, 0.0, 0.0))
        out = {w: self.value(terrain, "MP_BASE_COLOR", dict(tex, **splat_textures(Rock=w)), uvs={0: (0.2, 0.2)})
               for w in (0.0, 0.5, 1.0)}
        self.assertAlmostEqual(out[0.5][0], (out[0.0][0] + out[1.0][0]) / 2.0, places=9)


class RoadIsTheTerrainTests(MaterialCase):
    """M_DA_Road on a ribbon or a deck against M_DA_Terrain on the ground at the same spot of the island."""

    SPOTS = ((0.0, 0.0, 2400.0), (52310.0, -91247.0, 880.0), (-120033.0, 14870.0, 3125.0), (8800.0, 133000.0, 15.0))

    @staticmethod
    def island_uv(position, mirror=False):
        u = (position[0] - ISLAND_MIN) / ISLAND_SIZE
        v = (position[1] - ISLAND_MIN) / ISLAND_SIZE
        return (u, 1.0 - v) if mirror else (u, v)

    @staticmethod
    def unit(v):
        length = math.sqrt(sum(c * c for c in v))
        return tuple(c / length for c in v)

    def test_without_paving_it_is_the_ground_under_it(self):
        for p in self.SPOTS:
            uv = self.island_uv(p)
            for prop in ("MP_BASE_COLOR", "MP_ROUGHNESS"):
                ground = self.value(self.terrain, prop, uvs={0: uv}, world_position=p)
                ribbon = self.value(self.road, prop, world_position=p, vertex_color=(0.0, 0.0, 0.0, 1.0))
                self.assertClose(ribbon, ground, msg=f"{prop} at {p}")
            # the terrain's normal is in its tangent space (tangent = +X, bitangent = +Y on level ground)
            ground = self.unit(self.value(self.terrain, "MP_NORMAL", uvs={0: uv}, world_position=p))
            ribbon = self.value(self.road, "MP_NORMAL", world_position=p, vertex_color=(0.0, 0.0, 0.0, 1.0))
            self.assertClose(ribbon, ground, msg=f"normal at {p}")

    def test_fully_paved_it_is_paved_ground(self):
        paved = splat_textures(Paving=1.0)
        for p in self.SPOTS:
            uv = self.island_uv(p)
            for prop in ("MP_BASE_COLOR", "MP_ROUGHNESS"):
                ground = self.value(self.terrain, prop, paved, uvs={0: uv}, world_position=p)
                deck = self.value(self.road, prop, world_position=p)        # no vertex colours: white
                self.assertClose(deck, ground, msg=f"{prop} at {p}")
            ground = self.unit(self.value(self.terrain, "MP_NORMAL", paved, uvs={0: uv}, world_position=p))
            self.assertClose(self.value(self.road, "MP_NORMAL", world_position=p), ground, msg=f"normal at {p}")

    def test_the_tone_of_a_spot_is_the_same_near_and_far_and_on_the_path_across_it(self):
        P, grass = self.SPOTS[1], splat_textures()
        seen = []
        for field in (0.05, 0.95):                                      # lush, dry
            tex = dict(grass, T_WaterPatches=constant(field, field, field, 1.0), T_Noise=constant(0.5, 0.5, 0.5, 1.0),
                       T_TerrainColor=constant(0.2, 0.3, 0.1, 1.0), T_WaterShore=constant(0.0, 0.0, 0.0, 0.0),
                       T_Terrain_Grass_BC=constant(0.2, 0.3, 0.1, 1.0))
            colours = [self.value(asset, "MP_BASE_COLOR", tex, uvs={0: self.island_uv(P)}, world_position=P, pixel_depth=depth,
                                  vertex_color=(0, 0, 0, 1)) for asset in (self.terrain, self.road) for depth in (500.0, 90000.0)]
            for c in colours[1:]:
                self.assertClose(c, colours[0])
            seen.append(colours[0])
        (lush, dry), tones = seen, self.materials.GROUND_TONES["Grass"]
        for k in range(3):
            self.assertAlmostEqual(dry[k] / lush[k], tones[1][k] / tones[0][k], places=6)

    def test_the_rim_runs_from_one_to_the_other(self):
        with without_tones(self.materials):
            road = self.materials.build_road()
        p = self.SPOTS[1]
        verge = splat_textures(Dirt=0.7, ForestFloor=0.2)        # what the terrain stage paints beside a road
        ground = self.value(road, "MP_BASE_COLOR", verge, world_position=p, vertex_color=(0, 0, 0, 1))
        stone = self.value(road, "MP_BASE_COLOR", verge, world_position=p, vertex_color=(1, 1, 1, 1))
        self.assertNotEqual(ground, stone)
        last = None
        for cover in np.linspace(0.0, 1.0, 33):
            c = self.value(road, "MP_BASE_COLOR", verge, world_position=p, vertex_color=(cover, 0, 0, 1))
            t = [(c[k] - ground[k]) / (stone[k] - ground[k]) for k in range(3) if abs(stone[k] - ground[k]) > 1e-6]
            self.assertTrue(all(-1e-9 <= x <= 1.0 + 1e-9 for x in t))
            self.assertLess(max(t) - min(t), 1e-9, "one blend factor for the whole surface")
            if last is not None:
                self.assertGreaterEqual(t[0], last - 1e-12)
            last = t[0]

    def test_the_normal_follows_the_mesh_it_is_drawn_on(self):
        self.assertIs(self.road.props["tangent_space_normal"], False)
        self.assertIsNot(self.terrain.props.get("tangent_space_normal"), False)
        p = self.SPOTS[2]
        # (a normal-map sampler hands the graph the decoded vector: flat = +Z)
        flat = {name: constant(0.0, 0.0, 1.0, 1.0) for name in TEXTURES if name.endswith("_N")}
        for vn in ((0.0, 0.0, 1.0), self.unit((0.2, -0.1, 1.0)), self.unit((-0.35, 0.3, 0.8))):
            # a flat layer normal: the surface's own normal comes back
            self.assertClose(self.value(self.road, "MP_NORMAL", flat, world_position=p, vertex_normal=vn), vn)
            n = self.value(self.road, "MP_NORMAL", world_position=p, vertex_normal=vn)
            self.assertAlmostEqual(sum(c * c for c in n), 1.0, places=9)
            # the detail is laid into the surface: tangent along +X, bitangent = normal x tangent
            t = self.unit(tuple(a - b * vn[0] for a, b in zip((1.0, 0.0, 0.0), vn)))
            b = (vn[1] * t[2] - vn[2] * t[1], vn[2] * t[0] - vn[0] * t[2], vn[0] * t[1] - vn[1] * t[0])
            ts = self.value(self.terrain, "MP_NORMAL", uvs={0: self.island_uv(p)}, world_position=p)
            want = self.unit(tuple(t[i] * ts[0] + b[i] * ts[1] + vn[i] * ts[2] for i in range(3)))
            self.assertClose(n, want)

    def test_instances_and_a_mirrored_level(self):
        m = self.materials
        palette = {"M_RoadPaving": {"kind": "road", "color_linear": [0.3, 0.3, 0.3], "paving": 1.0},
                   "M_Terrain": {"kind": "terrain", "color_linear": [0.3, 0.5, 0.2]}}
        instances = m.build_instances(palette, {"M_DA_Road": self.road, "M_DA_Terrain": self.terrain})
        mi = instances["M_RoadPaving"]
        self.assertIs(mi.parent, self.road)
        self.assertEqual((mi.scalars["Paving"], mi.scalars["MirrorY"]), (1.0, 0.0))
        p = self.SPOTS[1]
        self.assertClose(self.value(mi, "MP_BASE_COLOR", world_position=p, vertex_color=(0, 0, 0, 1)),
                         self.value(self.terrain, "MP_BASE_COLOR", uvs={0: self.island_uv(p)}, world_position=p))
        # a level built with a mirrored Y axis: the terrain mesh's UVs run the other way in the world
        m.mirror_water_instances(palette, instances)
        self.assertEqual(mi.scalars["MirrorY"], 1.0)
        uv = self.island_uv(p, mirror=True)
        for prop in ("MP_BASE_COLOR", "MP_ROUGHNESS"):
            self.assertClose(self.value(mi, prop, world_position=p, vertex_color=(0, 0, 0, 1)),
                             self.value(self.terrain, prop, uvs={0: uv}, world_position=p), msg=prop)
        ts = self.value(self.terrain, "MP_NORMAL", uvs={0: uv}, world_position=p)
        self.assertClose(self.value(mi, "MP_NORMAL", world_position=p, vertex_color=(0, 0, 0, 1)),
                         self.unit((ts[0], -ts[1], ts[2])))
        self.assertEqual(self.unreal.LOG["warning"] + self.unreal.LOG["error"] + self.unreal.PROBLEMS, [])

    def test_green_lays_trodden_earth(self):
        # a footpath: vertex colour green = the terrain's Dirt layer, through the same blend
        base = splat_textures(ForestFloor=0.4, Sand=0.2)              # no paving, no earth in the ground itself
        earth = splat_textures(ForestFloor=0.4, Sand=0.2, Dirt=1.0)
        for p in self.SPOTS:
            uv = self.island_uv(p)
            for prop in ("MP_BASE_COLOR", "MP_ROUGHNESS"):
                want = self.value(self.terrain, prop, earth, uvs={0: uv}, world_position=p)
                path = self.value(self.road, prop, base, world_position=p, vertex_color=(0.0, 1.0, 0.0, 1.0))
                self.assertClose(path, want, msg=f"{prop} at {p}")
                rim = self.value(self.road, prop, base, world_position=p, vertex_color=(0.0, 0.0, 0.0, 1.0))
                self.assertClose(rim, self.value(self.terrain, prop, base, uvs={0: uv}, world_position=p))
            self.assertNotEqual(self.value(self.road, "MP_BASE_COLOR", base, world_position=p, vertex_color=(0, 1, 0, 1)),
                                self.value(self.road, "MP_BASE_COLOR", base, world_position=p, vertex_color=(0, 0, 0, 1)))

    def test_white_and_grey_carry_no_earth(self):
        # the road ribbons write grey (r = g = b = coverage), a mesh without colours is white: earth is G - R
        base = splat_textures(ForestFloor=0.5)
        p = self.SPOTS[0]
        for c in (0.0, 0.3, 0.6, 1.0):
            grey = self.value(self.road, "MP_BASE_COLOR", base, world_position=p, vertex_color=(c, c, c, 1.0))
            red = self.value(self.road, "MP_BASE_COLOR", base, world_position=p, vertex_color=(c, 0.0, 0.0, 1.0))
            self.assertClose(grey, red, msg=f"coverage {c}")
        palette = {"M_FootPath": {"kind": "road", "color_linear": [0.2, 0.1, 0.05], "paving": 1.0, "earth": 1.0}}
        mi = self.materials.build_instances(palette, {"M_DA_Road": self.road})["M_FootPath"]
        self.assertIs(mi.parent, self.road)
        self.assertEqual((mi.scalars["Paving"], mi.scalars["Earth"]), (1.0, 1.0))

    def test_the_far_tint_and_the_wet_band_are_shared(self):
        # beyond the macro-blend distance and on a wet bank the two still agree (one finishing function)
        p = self.SPOTS[3]
        wet = {"T_WaterShore": constant(0.0, 0.0, 0.47, 0.9)}
        ground = self.value(self.terrain, "MP_BASE_COLOR", wet, uvs={0: self.island_uv(p)}, world_position=p,
                            pixel_depth=45000.0)
        ribbon = self.value(self.road, "MP_BASE_COLOR", wet, world_position=p, pixel_depth=45000.0,
                            vertex_color=(0, 0, 0, 1))
        self.assertClose(ribbon, ground)
        near = self.value(self.road, "MP_BASE_COLOR", wet, world_position=p, vertex_color=(0, 0, 0, 1))
        self.assertNotEqual(near, ribbon)


class CliffTests(MaterialCase):
    """Rock is projected from the side as well, so a cliff does not show it smeared down its face."""

    STEEP = ((0.9, 0.0, 0.43589), (0.0, -0.95, 0.31225), (0.6, -0.55, 0.58095), (0.2, -0.1, 0.97468))

    def look(self, asset, prop, position, normal, mirror=False, **kw):
        tex = dict(splat_textures(Rock=1.0), T_Noise=constant(0.5, 0.5, 0.5, 1.0))
        if asset is self.terrain or kw.pop("ground", False):
            kw["uvs"] = {0: RoadIsTheTerrainTests.island_uv(position, mirror)}
        else:
            kw.setdefault("vertex_color", (0.0, 0.0, 0.0, 1.0))
        return self.value(asset, prop, tex, world_position=position, vertex_normal=normal, **kw)

    def test_level_ground_has_the_projection_from_above_alone(self):
        a = self.look(self.terrain, "MP_BASE_COLOR", (1200.0, 3400.0, 500.0), (0.0, 0.0, 1.0))
        b = self.look(self.terrain, "MP_BASE_COLOR", (1200.0, 3400.0, 9100.0), (0.0, 0.0, 1.0))
        self.assertClose(a, b, msg="the height does not matter on level ground")

    def test_a_wall_shows_the_rock_upright(self):
        # straight up a sheer face the splat uv stands still: only a side projection still moves
        wall = (1.0, 0.0, 0.0)
        colours = {self.look(self.terrain, "MP_BASE_COLOR", (1200.0, 3400.0, z), wall) for z in range(0, 800, 100)}
        self.assertEqual(len(colours), 8)

    def test_the_projections_cross_fade(self):
        # turning the ground slowly from level to sheer never jumps
        last = None
        for a in np.linspace(0.0, math.pi / 2.0, 181):
            c = np.array(self.look(self.terrain, "MP_BASE_COLOR", (1200.0, 3400.0, 700.0),
                                   (math.sin(a) * 0.8, math.sin(a) * 0.6, math.cos(a))))
            if last is not None:
                self.assertLess(float(np.abs(c - last).max()), 0.02)
            last = c

    def test_a_ribbon_on_a_slope_is_still_the_ground(self):
        p = (52310.0, -91247.0, 880.0)
        for vn in self.STEEP:
            vn = RoadIsTheTerrainTests.unit(vn)
            for prop in ("MP_BASE_COLOR", "MP_ROUGHNESS"):
                self.assertClose(self.look(self.road, prop, p, vn), self.look(self.terrain, prop, p, vn), msg=(prop, vn))

    def test_the_relief_of_a_face_stands_the_right_way_up(self):
        # a texel tilted towards the bottom of the texture (green > 0) looks down the cliff, wherever it faces
        p = (52310.0, -91247.0, 880.0)
        down = {"T_Terrain_Rock_N": constant(0.0, 0.6, 0.8, 1.0)}
        flat = {"T_Terrain_Rock_N": constant(0.0, 0.0, 1.0, 1.0)}
        for vn in ((0.98, 0.0, 0.199), (-0.98, 0.0, 0.199), (0.0, 0.98, 0.199), (0.0, -0.98, 0.199)):
            vn = RoadIsTheTerrainTests.unit(vn)
            tex = dict(splat_textures(Rock=1.0), T_Noise=constant(0.5, 0.5, 0.5, 1.0))
            kw = dict(world_position=p, vertex_normal=vn, vertex_color=(0.0, 0.0, 0.0, 1.0))
            tilted = self.value(self.road, "MP_NORMAL", dict(tex, **down), **kw)
            level = self.value(self.road, "MP_NORMAL", dict(tex, **flat), **kw)
            self.assertLess(tilted[2], level[2] - 0.1, vn)


class PreviewParityTests(unittest.TestCase):
    def test_the_blender_preview_uses_the_same_blend(self):
        import ast
        content = REPO / "DuelAcademyIsland" / "Content" / "Python" / "duel_academy" / "materials.py"

        def table(path):
            out = {}
            for node in ast.parse(path.read_text(encoding="utf-8")).body:
                if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
                    if node.targets[0].id in ("LAYER_BLEND", "BLEND_NOISE", "CLIFF_LAYERS", "CLIFF_VARIATION_TILES"):
                        out[node.targets[0].id] = ast.literal_eval(node.value)
            return out
        a, b = table(content), table(REPO / "Tools" / "dai" / "render.py")
        self.assertEqual(len(a), 4)
        self.assertEqual(a, b)


class SeamTests(unittest.TestCase):
    """The shipped textures and maps: no break where a tile meets itself, no step between two texels."""

    FOLDER = REPO / "DuelAcademyIsland" / "SourceAssets" / "Textures"

    def test_rivers_run_into_the_sea_without_a_dry_strip(self):
        # a strip of "land" across a mouth would draw surf and wet sand straight over the river
        water = json.loads((self.FOLDER.parent / "Data" / "water.json").read_text(encoding="utf-8"))
        a = picture("T_WaterShore.png")
        n = a.shape[0]
        lo, size = water["wave_mask"]["min"], water["wave_mask"]["max"][0] - water["wave_mask"]["min"][0]
        self.assertTrue(water["rivers"])
        for river in water["rivers"]:
            p = np.array(river["points"], np.float64)[-15:, :2]
            t = np.linspace(0, len(p) - 1, 200)
            x, y = (np.interp(t, np.arange(len(p)), p[:, i]) for i in (0, 1))
            col = np.clip(((x - lo[0]) / size * n).astype(int), 0, n - 1)
            row = np.clip(((y - lo[1]) / size * n).astype(int), 0, n - 1)
            self.assertGreater(float(a[row, col, 2].min()) / 255.0, 0.55, river["id"])

    # maps of the whole island and single pictures: these do not repeat
    NOT_TILES = ("TerrainColor", "TerrainSplat", "WaterShore", "WaveMask", "IslandMap", "CardBack", "White",
                 "FlatNormal", "DefaultMask")

    def line_steps(self, names):
        """name -> textures.line_steps of the tile along both axes, kept between runs: decoding 250 million texels is most
        of this file's time."""
        import PIL
        from PIL import Image
        from dai import textures

        def make():
            steps = {}
            for name in names:
                with Image.open(self.FOLDER / name) as img:
                    a = np.asarray(img)
                steps[name] = [textures.line_steps(a, axis) for axis in (0, 1)]
            return steps
        return derived.kept("tile_steps", [Path(textures.__file__), Path(__file__), np.__version__, PIL.__version__, *names,
                                           *(self.FOLDER / name for name in names)], make)

    def test_every_tile_meets_itself(self):
        # the step across the edge of a tile is no steeper than the steepest line inside it
        from dai import textures
        names = sorted(p.name for p in self.FOLDER.glob("T_*.*") if p.suffix in (".png", ".jpg")
                       and not any(k in p.name for k in self.NOT_TILES))
        self.assertGreater(len(names), 60)
        for name, steps in self.line_steps(names).items():
            for axis in (0, 1):
                self.assertLessEqual(textures.step_ratio(steps[axis]), 1.0, f"{name}, axis {axis}")

    @staticmethod
    def steepest(a):
        """Largest step (0..1) between two neighbouring texels of a map of bytes."""
        a, top = np.ascontiguousarray(a), 0
        for r in range(0, len(a), 64):                                 # (a few rows at a time stay in the cache)
            rows = a[r:r + 65]
            for p, q in ((rows[1:], rows[:-1]), (rows[:, 1:], rows[:, :-1])):
                top = max(top, int((np.maximum(p, q) - np.minimum(p, q)).max(initial=0)))
        return top / 255.0

    def test_no_ground_layer_switches_on_within_a_texel(self):
        for name in ("T_TerrainSplatA.png", "T_TerrainSplatB.png"):
            a = picture(name)
            for ch in range(3 if name.endswith("B.png") else 4):
                self.assertLess(self.steepest(a[..., ch]), 0.45, f"{name} channel {ch}")

    def test_the_waterline_is_a_ramp(self):
        a = picture("T_WaterShore.png")
        # (blue is a height: it runs through the waterline on every flat shore, with no step at 0.5)
        near = (np.abs(a[..., 2] / np.float32(255.0) - 0.5) < 0.02).sum()
        self.assertGreater(int(near), 2000, "cells close to the water's own height")
        self.assertLess(self.steepest(a[..., 3]), 0.45, "wet band")

    def test_the_ground_keeps_its_colour_with_distance(self):
        # the far-distance map holds the mean colour of the layer textures themselves
        info = json.loads((self.FOLDER.parent / "Data" / "terrain_layers.json").read_text(encoding="utf-8"))
        colour = picture("T_TerrainColor.png")
        splat = {k: picture(f"T_TerrainSplat{k}.png")[::2, ::2] for k in "AB"}
        for layer, (tex, ch) in SPLAT.items():
            full = splat[tex][..., ch] > 0.98 * 255.0
            if full.sum() < 2000:
                continue
            got = np.median(colour[full], axis=0) / 255.0
            for c in range(3):
                self.assertAlmostEqual(float(got[c]), info[layer]["mean_srgb"][c], delta=0.03, msg=layer)

    def test_a_broken_tile_is_sewn_up(self):
        from dai import textures
        n = 256
        y, x = np.mgrid[0:n, 0:n].astype(np.float32)
        ripple = 0.5 + 0.3 * np.sin((x * 7.4 + 9.0 * np.sin(y / 256.0 * TWO_PI)) / 256.0 * TWO_PI)   # 7.4: does not wrap
        a = np.repeat(ripple[..., None], 3, -1)
        self.assertGreater(textures.seam_ratio(a, 1), 1.5)
        out = textures.close_seams(a, axes="x", width=0.2, feather=0.055)
        out = out[0] if isinstance(out, tuple) else out
        self.assertLessEqual(textures.seam_ratio(out, 1), 1.1)
        self.assertLess(float(np.abs(out[:, n // 2 - 30:n // 2 + 30] - a[:, n // 2 - 30:n // 2 + 30]).max()), 1e-3)

    def test_sewing_leaves_the_rest_of_the_relief_alone(self):
        from dai import textures
        rng = np.random.default_rng(3)
        n = 256
        nrm = np.clip(0.5 + rng.normal(0.0, 0.1, (n, n, 3)), 0.0, 1.0).astype(np.float32)
        nrm[..., 2] = 0.85                                         # shorter than 1, as photo normals are
        out = textures.close_seams(nrm, nrm, axes="x")[1]
        middle = slice(n // 4, 3 * n // 4)
        self.assertLess(float(np.abs(out[:, middle] - nrm[:, middle]).max()), 1e-5)


class ReliefMapTests(unittest.TestCase):
    def test_height_from_normal_recovers_a_periodic_relief(self):
        from dai import textures
        n = 256
        y, x = np.mgrid[0:n, 0:n].astype(np.float64)
        w = 2.0 * math.pi / n
        height = 2.0 * np.sin(9 * w * x) * np.cos(7 * w * y) + 1.2 * np.sin(13 * w * (x + y)) + np.cos(21 * w * x)
        gx = np.gradient(height, axis=1)
        gy = np.gradient(height, axis=0)
        nrm = np.stack([-gx, -gy, np.ones_like(gx)], -1)
        nrm /= np.linalg.norm(nrm, axis=-1, keepdims=True)
        out = textures.height_from_normal((nrm * 0.5 + 0.5).astype(np.float32), size=n)
        self.assertEqual(out.shape, (n, n))
        self.assertGreaterEqual(float(out.min()), 0.0)
        self.assertLessEqual(float(out.max()), 1.0)
        self.assertGreater(float(np.corrcoef(out.ravel(), height.ravel())[0, 1]), 0.97)

    def test_the_committed_relief_maps_use_their_range(self):
        from PIL import Image
        folder = REPO / "DuelAcademyIsland" / "SourceAssets" / "Textures"
        for layer in LAYERS:
            path = folder / f"T_Terrain_{layer}_H.png"
            self.assertTrue(path.exists(), path.name)
            with Image.open(path) as img:
                a = np.asarray(img.convert("L")).astype(np.float64) / 255.0
            self.assertEqual(a.shape, (512, 512), layer)
            self.assertGreater(float(a.std()), 0.08, f"{layer}: relief has contrast")
            self.assertTrue(0.3 < float(a.mean()) < 0.7, f"{layer}: relief is centred")


# (looked for, not imported: that takes longer than all the classes above, which do not need it)
HAVE_BPY = importlib.util.find_spec("bpy") is not None
HAVE_PIPELINE = (HAVE_BPY and importlib.util.find_spec("scipy") is not None
                 and (REPO / "Tools" / ".cache" / "terrain_info.json").exists())


@unittest.skipUnless(HAVE_BPY, "needs Blender's bpy")
class RoundSurfaceTests(unittest.TestCase):
    """MeshBuilder.wrap_uv: a texture runs round a tower, a dome or a ring without a cut."""

    TILING = 0.5                 # of every material used here

    def test_builder_records_solids_only_when_asked(self):
        from dai import geo
        mb = geo.MeshBuilder("t")
        mb.box((0.0, 0.0, 0.0), (1.0, 1.0, 1.0), "M_Test")
        self.assertIsNone(mb.solids)
        mb.solids = []
        mb.box((0.0, 0.0, 0.0), (2.0, 2.0, 2.0), "M_Test")
        mb.cylinder((0.0, 0.0, 0.0), 0.5, 1.0, "M_Test")
        self.assertEqual([tuple(round(v, 6) for v in b) for b in mb.solids],
                         [(-1.0, -1.0, -1.0, 1.0, 1.0, 1.0), (-0.5, -0.5, 0.0, 0.5, 0.5, 1.0)])

    def build(self, draw):
        from dai import geo
        mb = geo.MeshBuilder("t")
        draw(mb)
        return mb

    def assertSeamless(self, mb, faces):
        self.assertEqual(len(mb.uvs), faces)
        edges = {}
        for f in mb.faces:
            own = mb.uvs.get(frozenset(f))
            if own is None:
                continue
            uv = [own[i] for i in f]
            n = len(f)
            area = sum(uv[i][0] * uv[(i + 1) % n][1] - uv[(i + 1) % n][0] * uv[i][1] for i in range(n))
            self.assertGreaterEqual(area, -1e-9, "mirrored: the normal map would light it from the wrong side")
            for i in range(n):
                a, b = sorted((f[i], f[(i + 1) % n]))
                edges.setdefault((a, b), []).append((own[a], own[b]))
        shared = [np.array(v) for v in edges.values() if len(v) == 2]
        self.assertTrue(shared)
        for v in shared:
            jump = (v[0] - v[1]) * self.TILING
            self.assertLess(float(np.abs(jump - np.round(jump)).max()), 1e-6)

    def test_no_edge_of_a_round_surface_cuts_the_texture(self):
        ring = lambda z, r=2.0: [(math.cos(a * TWO_PI / 16) * r, math.sin(a * TWO_PI / 16) * r, z)   # noqa: E731
                                 for a in range(16)]
        self.assertSeamless(self.build(lambda m: m.cylinder((0, 0, 2), 3, 8, "M_WhiteWall", 24)), 24)
        self.assertSeamless(self.build(lambda m: m.lathe([(3, 0), (1.5, 2), (0.001, 4)], "M_RaRoof", 24)), 48)
        self.assertSeamless(self.build(lambda m: m.sphere((0, 0, 5), 4, "M_WhiteWall", 24, 12, hemi=True)), 144)
        self.assertSeamless(self.build(lambda m: m.torus((0, 0, 1), 3, 0.5, "M_Wood")), 192)
        self.assertSeamless(self.build(lambda m: m.grid_faces([ring(0), ring(2), ring(4)], "M_OldStone",
                                                              closed_u=True, flip=True)), 32)

    def test_a_tower_lines_up_with_the_wall_beside_it(self):
        mb = self.build(lambda m: m.cylinder((0, 0, 2), 3, 8, "M_OldStone", 24))
        for own in mb.uvs.values():
            for i, (_u, v) in own.items():
                self.assertAlmostEqual(v, mb.verts[i].z, places=6)          # courses at their height, as on a box

    def test_roof_tiles_run_down_every_slope(self):
        from mathutils import Vector
        for draw in (lambda m: m.hip_roof((0, 0, 3), 9, 6, 2.4, "M_RaRoof"),
                     lambda m: m.gable_roof((0, 0, 3), 9, 6, 1.8, "M_SliferRoof", ridge_axis="y")):
            mb = self.build(draw)
            own = mb.own_uvs()
            self.assertGreaterEqual(len(own), 4)
            level = {}
            for f in mb.faces:
                uv = own.get(frozenset(f))
                if uv is None:
                    continue
                p = [mb.verts[i] for i in f]
                for i in range(len(f)):
                    a, b = f[i], f[(i + 1) % len(f)]
                    # lengths are true (nothing is stretched), and v is the height alone: courses lie level
                    self.assertAlmostEqual(math.dist(uv[a], uv[b]), (mb.verts[a] - mb.verts[b]).length, places=4)
                area = sum(uv[f[i]][0] * uv[f[(i + 1) % len(f)]][1] - uv[f[(i + 1) % len(f)]][0] * uv[f[i]][1]
                           for i in range(len(f)))
                self.assertGreater(area, 0.0)
                up = (p[1] - p[0]).cross(p[2] - p[1]).normalized().dot(Vector((0, 0, 1)))
                if up > 0.1:                                                  # the top side
                    for i in f:
                        level.setdefault(round(mb.verts[i].z, 4), []).append(uv[i][1])
            for z, vs in level.items():
                self.assertLess(max(vs) - min(vs), 1e-3, "the courses of two slopes meet at the hip")

    def test_flat_plain_and_thin_things_keep_the_projection(self):
        self.assertFalse(self.build(lambda m: m.box((0, 0, 0), (1, 1, 1), "M_WhiteWall")).uvs)
        self.assertFalse(self.build(lambda m: m.cylinder((0, 0, 0), 3, 8, "M_Gold")).uvs)            # no texture
        self.assertFalse(self.build(lambda m: m.cylinder((0, 0, 0), 0.05, 1, "M_Wood")).uvs)

    def test_the_uvs_reach_the_mesh_and_survive_a_merge(self):
        from dai import blend
        part = self.build(lambda m: m.cylinder((0, 0, 2), 3, 8, "M_WhiteWall", 24))
        mb = self.build(lambda m: (m.box((0, 0, 0), (1, 1, 1), "M_WhiteWall"), m.extend(part, (5, 0, 0))))
        self.assertEqual(len(mb.uvs), 24)
        obj = mb.build()
        try:
            data = obj.data.uv_layers["UVMap"].data
            seen = 0
            for poly in obj.data.polygons:
                own = mb.uvs.get(frozenset(poly.vertices))
                for loop, vert in zip(poly.loop_indices, poly.vertices):
                    if own:
                        self.assertAlmostEqual(data[loop].uv[0], own[vert][0], places=4)
                        self.assertAlmostEqual(data[loop].uv[1], own[vert][1], places=4)
                        seen += 1
            self.assertEqual(seen, 96)
        finally:
            blend.delete([obj])


@unittest.skipUnless(HAVE_PIPELINE, "needs Blender's bpy, scipy and a built terrain (Tools/.cache)")
class RibbonRimTests(unittest.TestCase):
    """The paving coverage the road ribbons hand to M_DA_Road."""

    @classmethod
    def setUpClass(cls):
        from dai import layout, terrain
        cls.terrain = terrain
        cls.lay = layout.Layout(lambda *a, **k: None)
        cls.roads = [p for p in cls.lay.meta["paths"] if terrain.road_has_ribbon(p)]

    def test_every_edge_on_the_ground_is_rim(self):
        lay = self.lay
        self.assertTrue(self.roads)
        kinds = set()
        for p in self.roads:
            _arc, runs = lay.road_runs(p)
            sections = lay.ribbon_sections(p)
            self.assertEqual(len(runs), len(sections))
            for (s0, s1, _e0, _e1, k0, k1), run in zip(runs, sections):
                kinds.update((k0, k1))
                rows = [row for _s, row in run]
                for row in rows:
                    self.assertEqual(len(row), 7)
                for row in rows[1:-1]:
                    self.assertEqual([q[3] for q in row], [0.0, 1.0, 1.0, 1.0, 1.0, 1.0, 0.0])
                    # the paved part starts RIBBON_RIM inside the edge
                    rim = math.hypot(row[1][0] - row[0][0], row[1][1] - row[0][1])
                    self.assertAlmostEqual(rim, min(lay.RIBBON_RIM, 0.4 * p["width"] / 2.0), places=6)
                for row, kind in ((rows[0], k0), (rows[-1], k1)):
                    cover = [q[3] for q in row]
                    if kind == "ground":
                        self.assertEqual(cover, [0.0] * 7, f"{p['id']}: an end on the ground is all rim")
                    elif kind in ("bridge", "slab"):
                        self.assertEqual(cover, [1.0] * 7, f"{p['id']}: paved across where it meets a deck or a walk")
                    else:
                        self.assertEqual(cover, [0.0, 1.0, 1.0, 1.0, 1.0, 1.0, 0.0])
                    for q in row:
                        lift = lay.RIBBON_LIFT if q[3] else lay.RIBBON_RIM_LIFT
                        self.assertGreaterEqual(q[2] - lay.ground(q[0], q[1]), lift - 1e-6)
        self.assertEqual(kinds, {"ground", "bridge", "road", "slab"})

    def test_the_mesh_carries_the_coverage_as_vertex_colour(self):
        lay = self.lay
        p = self.roads[0]
        mb = lay.road_ribbon(p)
        self.assertEqual(set(mb.face_mats), {"M_RoadPaving"})
        self.assertEqual(len(mb.colors), len(mb.verts))
        values = {c[0] for c in mb.colors.values()}
        self.assertEqual(values, {0.0, 1.0})
        # skirts (anything below a top vertex) are drawn as ground
        tops = np.array([q[:3] for run in lay.ribbons[p["id"]] for _s, row in run for q in row])
        skirt = 0
        verts = np.array([tuple(v) for v in mb.verts])
        near = np.concatenate([np.argmin((tops[:, 0] - v[:, :1]) ** 2 + (tops[:, 1] - v[:, 1:2]) ** 2, axis=1)
                               for v in np.array_split(verts, len(verts) // 64 + 1)])
        for i, v in enumerate(verts):
            if v[2] < tops[near[i]][2] - 0.5:
                self.assertEqual(mb.colors[i][0], 0.0)
                skirt += 1
        self.assertGreater(skirt, 100)
        # and the signature notices a change of colour alone
        sig = lay.mesh_signature(mb)
        mb.colors[next(iter(mb.colors))] = (0.5, 0.5, 0.5, 1.0)
        self.assertNotEqual(lay.mesh_signature(mb), sig)

    def test_the_ground_under_a_ribbon_is_road_bed_not_paving(self):
        splat = picture("T_TerrainSplatA.png")
        from dai import config as C
        res = splat.shape[0]
        lay = self.lay
        p = next(q for q in self.roads if q["id"] == "to_gym")
        dirt, paving, n = 0.0, 0.0, 0
        for x, y, *_ in p["samples"][40:-40:4]:
            if lay.in_any_pad(x, y, 40.0) is not None or any(          # (a pad's apron is paved ground)
                    b["path"] == p["id"] and math.hypot(x - b["center"][0], y - b["center"][1]) < 40.0
                    for b in lay.meta["bridges"]):
                continue
            c = int((x + C.HALF) / C.WORLD_SIZE * res)
            r = int((C.HALF - y) / C.WORLD_SIZE * res)
            dirt += splat[r, c, 2] / 255.0
            paving += splat[r, c, 3] / 255.0
            n += 1
        self.assertGreater(n, 20)
        self.assertGreater(dirt / n, 0.7)
        self.assertLess(paving / n, 0.02)


if __name__ == "__main__":
    unittest.main()
