"""The Unreal side of the water upgrade, checked outside the engine.

Three implementations must agree on the wave surface: the C++ gameplay maths
(Source/DuelAcademyIsland/Public/DAWaterWaves.h - buoyancy, swimming, wading), the node graph of the
M_DA_Water master material (Content/Python/duel_academy/materials.py) and the reference in this file, written
straight from the formulas of the water contract:

    k = 2 pi / L, omega = k c, theta = k dot(D, p) - omega t + phi
    offset.xy = sum(D s A m cos theta), offset.z = sum(A m sin theta)
    normal = normalize(-sum(D.x k A m cos), -sum(D.y k A m cos), 1 - sum(k s A m sin))
    m = wave mask (bilinear, clamped) * far fade; height at a fixed XY = 3 fixed-point inversions

* WaterWavesCppTests compiles the real header against a stand-in CoreMinimal.h (Tools/tests/water) and compares
  its numbers with the reference. Needs a C++ compiler: clang++ / g++ on PATH or Visual Studio's (Tools/tests/cxx.py);
  without one it is skipped, and says so.
* WaterMaterialTests builds the water masters and their instances against a strict fake ``unreal`` module
  (Tools/tests/water/fake_unreal.py: unknown expression classes, pins, properties and instance parameters are
  errors), then evaluates the recorded M_DA_Water graph numerically against the reference.
* WaterDataTests covers the level-side packing of water.json and the numbers both sides must share.

    python -m unittest Tools.tests.test_water_engine -v
"""

import base64
import importlib
import json
import math
import os
import random
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent / "water"
sys.path.insert(0, str(Path(__file__).resolve().parent))
import cxx  # noqa: E402
SOURCE = REPO / "DuelAcademyIsland" / "Source" / "DuelAcademyIsland"
EDITOR_PY = REPO / "DuelAcademyIsland" / "Content" / "Python"
REAL_WATER_JSON = REPO / "DuelAcademyIsland" / "SourceAssets" / "Data" / "water.json"
REAL_PALETTE_JSON = REPO / "DuelAcademyIsland" / "SourceAssets" / "Data" / "materials.json"
REAL_TEXTURES = REPO / "DuelAcademyIsland" / "SourceAssets" / "Textures"

TWO_PI = 2.0 * math.pi
MAX_WAVES = 12       # DAWater::MaxWaves = WAVE_SLOTS = level.py pack_waves = Tools/dai/water.py MAX_WAVES
ISLAND_MIN, ISLAND_MAX = -153600.0, 153600.0

# A sea and a lake wave set in water.json form (UE units: cm, cm/s, radians).
OCEAN_WAVES = [
    {"dir": [-0.173648, -0.984808], "wavelength": 7800.0, "amplitude": 30.0, "steepness": 0.7, "speed": 1103.55, "phase": 0.0},
    {"dir": [0.34202, -0.939693], "wavelength": 5200.0, "amplitude": 21.0, "steepness": 0.65, "speed": 901.0, "phase": 1.3},
    {"dir": [-0.5, -0.866025], "wavelength": 4100.0, "amplitude": 16.0, "steepness": 0.6, "speed": 800.1, "phase": 2.1},
    {"dir": [0.642788, -0.766044], "wavelength": 3300.0, "amplitude": 13.0, "steepness": 0.55, "speed": 717.8, "phase": 4.4},
    {"dir": [-0.766044, -0.642788], "wavelength": 2800.0, "amplitude": 11.0, "steepness": 0.5, "speed": 661.2, "phase": 0.7},
    {"dir": [0.087156, -0.996195], "wavelength": 2400.0, "amplitude": 10.0, "steepness": 0.5, "speed": 0.0, "phase": 5.5},
]
LAKE_WAVES = [
    {"dir": [-0.906308, 0.422618], "wavelength": 1100.0, "amplitude": 4.0, "steepness": 0.6, "speed": 414.42, "phase": 0.0},
    {"dir": [-0.642788, 0.766044], "wavelength": 780.0, "amplitude": 3.0, "steepness": 0.5, "speed": 349.0, "phase": 2.0},
    {"dir": [-0.984808, -0.173648], "wavelength": 620.0, "amplitude": 2.0, "steepness": 0.5, "speed": 311.1, "phase": 4.0},
]


# --------------------------------------------------------------------------- reference implementation
def deep_water_speed(wavelength):
    return math.sqrt(981.0 * wavelength / TWO_PI)


def ref_mask(mask, x, y):
    """Bilinear, clamped lookup of mask = (size, min_x, min_y, max_x, max_y, values 0..255 row-major) -> 0..1."""
    if mask is None:
        return 1.0
    size, x0, y0, x1, y1, data = mask
    fx = min(max((x - x0) / (x1 - x0) * size - 0.5, 0.0), size - 1.0)
    fy = min(max((y - y0) / (y1 - y0) * size - 0.5, 0.0), size - 1.0)
    ix, iy = min(int(fx), size - 1), min(int(fy), size - 1)
    jx, jy = min(ix + 1, size - 1), min(iy + 1, size - 1)
    tx, ty = fx - ix, fy - iy
    top = data[iy * size + ix] * (1 - tx) + data[iy * size + jx] * tx
    bottom = data[jy * size + ix] * (1 - tx) + data[jy * size + jx] * tx
    return (top * (1 - ty) + bottom * ty) / 255.0


def ref_scale(mask, fade, x, y):
    m = ref_mask(mask, x, y)
    if fade and fade[1] > 0.0:
        t = min(max((max(abs(x), abs(y)) - fade[0]) / max(fade[1] - fade[0], 1e-9), 0.0), 1.0)
        m *= 1.0 - t * t * (3.0 - 2.0 * t)
    return m


def ref_eval(waves, x, y, t, m):
    """(offset x, y, z, unnormalised normal x, y, z, fold) of the wave set at the undisplaced position."""
    ox = oy = oz = sx = sy = fold = 0.0
    for w in waves[:MAX_WAVES]:
        dx, dy = w["dir"]
        norm = math.hypot(dx, dy)
        dx, dy = dx / norm, dy / norm
        length, amp, steep = w["wavelength"], w["amplitude"] * m, w["steepness"]
        speed = w["speed"] if w["speed"] > 0.0 else deep_water_speed(length)
        k = TWO_PI / length
        theta = k * (dx * x + dy * y) - k * speed * t + w["phase"]
        s, c = math.sin(theta), math.cos(theta)
        ox += dx * steep * amp * c
        oy += dy * steep * amp * c
        oz += amp * s
        sx += dx * k * amp * c
        sy += dy * k * amp * c
        fold += k * steep * amp * s
    return ox, oy, oz, -sx, -sy, 1.0 - fold, fold


def ref_height(waves, mask, fade, x, y, t, iterations=3):
    qx, qy = x, y
    for _ in range(iterations):
        ox, oy = ref_eval(waves, qx, qy, t, ref_scale(mask, fade, qx, qy))[:2]
        qx, qy = x - ox, y - oy
    return ref_eval(waves, qx, qy, t, ref_scale(mask, fade, qx, qy))[2]


def ref_river(points, x, y):
    """(inside, surface z, edge distance, flow x, flow y) of the closest point of a river centre line."""
    best = None
    for a, b in zip(points, points[1:]):
        dx, dy = b[0] - a[0], b[1] - a[1]
        len2 = dx * dx + dy * dy
        t = min(max(((x - a[0]) * dx + (y - a[1]) * dy) / len2, 0.0), 1.0) if len2 > 1e-9 else 0.0
        px, py = a[0] + dx * t, a[1] + dy * t
        edge = math.hypot(x - px, y - py) - (a[3] + (b[3] - a[3]) * t)
        if best is None or edge < best[2]:
            length = math.sqrt(len2)
            best = (edge <= 0.0, a[2] + (b[2] - a[2]) * t, edge, dx / length, dy / length)
    return best


def synthetic_mask(size):
    """A wave mask with structure: calm in the south-west, open towards the north-east, zero on the rim."""
    data = []
    for row in range(size):
        for col in range(size):
            v = int(255 * (0.15 + 0.85 * (col + row) / (2.0 * (size - 1))))
            data.append(0 if row in (0, size - 1) or col in (0, size - 1) else v)
    return data


# --------------------------------------------------------------------------- C++ wave maths
class WaterWavesCppTests(unittest.TestCase):
    """DAWaterWaves.h compiled as-is against Tools/tests/water/CoreMinimal.h."""

    @classmethod
    def setUpClass(cls):
        if cxx.compiler() is None:
            raise unittest.SkipTest(cxx.announce("DAWaterWaves.h against the reference", cxx.NO_COMPILER))
        cls.tmp = tempfile.TemporaryDirectory()
        cls.exe = os.path.join(cls.tmp.name, "test_waves.exe")
        cls.build = cxx.build(HERE / "test_waves.cpp", cls.exe, [HERE, SOURCE / "Public"],
                              ("-Wall", "-Wextra", "-Werror"))

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def run_cases(self, lines):
        self.assertEqual(self.build.returncode, 0, self.build.stderr)
        path = os.path.join(self.tmp.name, "cases.txt")
        with open(path, "w", encoding="utf-8") as fp:
            fp.write("\n".join(lines) + "\n")
        run = subprocess.run([self.exe, path], capture_output=True, text=True, timeout=120)
        self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
        out = run.stdout.strip().splitlines()
        self.assertEqual(out[-1], "WAVES OK")
        return [[float(v) for v in line.split()] for line in out[:-1]]

    @staticmethod
    def wave_lines(waves):
        """The plain FDAWave the header works on: unit direction and an explicit speed, which is what
        ADAIslandManager's ConvertWave hands it."""
        lines = [f"waves {len(waves)}"]
        for w in waves:
            speed = w["speed"] if w["speed"] > 0.0 else deep_water_speed(w["wavelength"])
            norm = math.hypot(*w["dir"])
            lines.append(" ".join(repr(float(v)) for v in (w["dir"][0] / norm, w["dir"][1] / norm, w["wavelength"],
                                                           w["amplitude"], w["steepness"], speed, w["phase"])))
        return lines

    def assertClose(self, got, want, tol=1e-9, msg=""):
        self.assertEqual(len(got), len(want), msg)
        for g, w in zip(got, want):
            self.assertLessEqual(abs(g - w), tol * max(1.0, abs(w)), f"{msg}: {got} != {want}")

    def test_constants_match_the_material_and_the_manager(self):
        consts = self.run_cases([])[0]
        materials = load_editor_module("materials")
        self.assertEqual(int(consts[0]), materials.WAVE_SLOTS)
        self.assertEqual(consts[1], materials.WAVE_FADE_START)
        self.assertEqual(consts[2], materials.WAVE_FADE_END)
        self.assertEqual(int(consts[4]), 3, "the contract fixes 3 inverse-displacement iterations")
        header = (SOURCE / "Public" / "DAIslandManager.h").read_text(encoding="utf-8")
        self.assertIn(f"WaveFadeStart = {consts[1]:.0f}.f", header)
        self.assertIn(f"WaveFadeEnd = {consts[2]:.0f}.f", header)
        self.assertIn("WaveMaskMin = FVector2D(-153600.0, -153600.0)", header)
        self.assertIn("WaveMaskMax = FVector2D(153600.0, 153600.0)", header)
        self.assertEqual((materials.ISLAND_MIN_CM, materials.ISLAND_MIN_CM + materials.ISLAND_SIZE_CM),
                         (ISLAND_MIN, ISLAND_MAX))

    def test_wave_sum_and_surface_height_match_the_reference(self):
        size = 8
        data = synthetic_mask(size)
        mask = (size, -90000.0, -70000.0, 110000.0, 120000.0, data)
        fade = (100000.0, 140000.0)
        points = [(0.0, 0.0, 0.0), (1234.5, -987.6, 3.25), (-45000.0, 30000.0, 17.5), (88000.0, 101000.0, 40.0),
                  (-200000.0, 5000.0, 12.0), (109999.0, 119999.0, 9.0), (120000.0, -3000.0, 77.7),
                  (300.0, 139000.0, 1.0), (15000.0, -150000.0, 2.0)]
        lines = self.wave_lines(OCEAN_WAVES)
        lines += [f"mask {size} {mask[1]!r} {mask[2]!r} {mask[3]!r} {mask[4]!r}", " ".join(str(v) for v in data)]
        lines += [f"fade {fade[0]!r} {fade[1]!r}"]
        for x, y, t in points:
            lines += [f"scale {x!r} {y!r}", f"eval {x!r} {y!r} {t!r}", f"height {x!r} {y!r} {t!r}"]
        out = self.run_cases(lines)
        max_fold = sum(TWO_PI / w["wavelength"] * w["steepness"] * w["amplitude"] for w in OCEAN_WAVES)
        self.assertClose(out[1], [max_fold], msg="MaxFold")
        rows = iter(out[2:])
        moved = 0
        for x, y, t in points:
            m = ref_scale(mask, fade, x, y)
            self.assertClose(next(rows), [m], msg=f"scale at {x}, {y}")
            self.assertClose(next(rows), list(ref_eval(OCEAN_WAVES, x, y, t, m)), msg=f"eval at {x}, {y}")
            height = next(rows)
            self.assertClose(height, [ref_height(OCEAN_WAVES, mask, fade, x, y, t)], msg=f"height at {x}, {y}")
            moved += abs(height[0]) > 1.0
        self.assertGreaterEqual(moved, 4, "the test points should sit in moving water")

    def test_no_mask_no_fade_and_wave_cap(self):
        # one wave too many: only as many count as the material has slots
        many = LAKE_WAVES + OCEAN_WAVES + LAKE_WAVES + OCEAN_WAVES[:1]
        self.assertEqual(len(many), MAX_WAVES + 1)
        lines = self.wave_lines(many) + ["mask 0 0 0 0 0", "fade 0 0", "scale 5.0 -7.0", "eval 5.0 -7.0 3.5",
                                          "height 5.0 -7.0 3.5"]
        out = self.run_cases(lines)
        self.assertClose(out[2], [1.0])
        self.assertClose(out[3], list(ref_eval(many[:MAX_WAVES], 5.0, -7.0, 3.5, 1.0)))
        self.assertClose(out[4], [ref_height(many[:MAX_WAVES], None, None, 5.0, -7.0, 3.5)])

    def test_inverse_displacement_lands_on_the_displaced_sheet(self):
        # The height at a fixed XY is the height of the sheet point that was moved there: q + offset(q) = (x, y).
        x, y, t = 4321.0, -2500.0, 11.0
        out = self.run_cases(self.wave_lines(OCEAN_WAVES) + [f"height {x!r} {y!r} {t!r}"])
        qx, qy = x, y
        for _ in range(60):
            ox, oy = ref_eval(OCEAN_WAVES, qx, qy, t, 1.0)[:2]
            qx, qy = x - ox, y - oy
        exact = ref_eval(OCEAN_WAVES, qx, qy, t, 1.0)[2]
        self.assertLessEqual(abs(out[2][0] - exact), 0.05, "3 iterations are within half a millimetre of the limit")

    def test_river_queries_match_the_reference(self):
        river = [(0.0, 0.0, 3000.0, 400.0), (400.0, 50.0, 2990.0, 420.0), (800.0, 300.0, 2975.0, 900.0),
                 (1000.0, 700.0, 2960.0, 500.0), (1000.0, 700.0, 2960.0, 500.0), (1300.0, 1500.0, 2900.0, 300.0)]
        queries = [(0.0, 0.0), (-500.0, 0.0), (420.0, 480.0), (900.0, 1900.0), (1300.0, 1500.0), (5000.0, 5000.0),
                   (850.0, -700.0), (1100.0, 950.0)]
        lines = [f"river {len(river)}"] + [" ".join(repr(v) for v in p) for p in river] + ["bounds"]
        lines += [f"query {x!r} {y!r}" for x, y in queries]
        out = self.run_cases(lines)
        self.assertClose(out[1], [1.0, min(p[0] - p[3] for p in river), min(p[1] - p[3] for p in river),
                                  max(p[0] + p[3] for p in river), max(p[1] + p[3] for p in river)])
        inside = 0
        for (x, y), got in zip(queries, out[2:]):
            want = ref_river(river, x, y)
            self.assertClose(got, [1.0 if want[0] else 0.0, *want[1:]], msg=f"river at {x}, {y}")
            inside += want[0]
        self.assertTrue(0 < inside < len(queries), "queries should cover both banks")

    def test_empty_inputs_are_flat_water(self):
        out = self.run_cases(["waves 0", "eval 1.0 2.0 3.0", "height 1.0 2.0 3.0", "river 0", "query 1.0 2.0", "bounds"])
        self.assertClose(out[2], [0.0, 0.0, 0.0, 0.0, 0.0, 1.0, 0.0])
        self.assertClose(out[3], [0.0])
        self.assertEqual(out[4][0], 0.0, "no river: never inside")
        self.assertEqual(out[5][0], 0.0)


# --------------------------------------------------------------------------- editor scripts against a fake unreal
_EDITOR_MODULES = {}


def load_editor_module(name):
    """duel_academy.<name> imported against Tools/tests/water/fake_unreal.py (kept out of sys.modules afterwards,
    so no other test ever sees a module called ``unreal``)."""
    if name in _EDITOR_MODULES:
        return _EDITOR_MODULES[name]
    saved = {k: sys.modules.get(k) for k in list(sys.modules) if k == "unreal" or k.startswith("duel_academy")}
    for k in saved:
        sys.modules.pop(k, None)
    sys.path[:0] = [str(HERE), str(EDITOR_PY)]
    try:
        fake = _EDITOR_MODULES.get("unreal") or importlib.import_module("fake_unreal")
        sys.modules["unreal"] = fake
        _EDITOR_MODULES["unreal"] = fake
        for mod in ("common", "materials", "importer", "level"):
            _EDITOR_MODULES[mod] = importlib.import_module(f"duel_academy.{mod}")
    finally:
        del sys.path[:2]
        for k in [k for k in sys.modules if k == "unreal" or k == "fake_unreal" or k.startswith("duel_academy")]:
            sys.modules.pop(k, None)
        sys.modules.update({k: v for k, v in saved.items() if v is not None})
    return _EDITOR_MODULES[name]


OLD_TEXTURES = ["T_WaterNormal", "T_WaterStreaks", "T_Noise", "T_TerrainSplatA", "T_TerrainSplatB", "T_TerrainColor"] + [
    f"T_Terrain_{layer}_{suffix}" for layer in ("Grass", "ForestFloor", "Sand", "WetSand", "Ash", "Rock", "Dirt", "Paving")
    for suffix in ("BC", "N", "R")]
RIPPLE_TEXTURES = ["T_WaterRippleL_N", "T_WaterRippleM_N", "T_WaterRippleS_N"]
NEW_TEXTURES = ["T_WaterDetailN", "T_WaterFoam", "T_WaterPatches", "T_Caustics", "T_Ripples", "T_WaveMask", "T_WaterShore"] + RIPPLE_TEXTURES

SAMPLE_PALETTE = {
    "M_Ocean": {"kind": "water", "color_linear": [0.004, 0.1, 0.21], "waves": "ocean", "mask": True, "shore": True,
                "foam": 0.9, "crest": 0.7},
    "M_LakeWater": {"kind": "water", "color_linear": [0.01, 0.17, 0.17], "waves": "lake", "shore": True, "foam": 0.3},
    "M_LegacyWater": {"kind": "water", "color_linear": [0.1, 0.2, 0.2], "wave_scale": 0.004, "wave_speed": 6.0,
                      "wave_strength": 0.6},
    "M_FountainWater": {"kind": "pool", "color_linear": [0.02, 0.32, 0.42], "ripple": 0.7, "ripple_scale": 0.6,
                        "ripple_speed": 1.2, "wave_scale": 0.0045, "wave_speed": 6.0, "wave_strength": 0.6,
                        "some_future_key": 1},
    "M_HotWater": {"kind": "pool", "color_linear": [0.17, 0.52, 0.48]},
    "M_River": {"kind": "river", "color_linear": [0.02, 0.2, 0.2], "flow": 1.4, "foam": 0.8, "wave_strength": 0.5},
    "M_Waterfall": {"kind": "waterfall", "color_linear": [0.69, 0.89, 1.0], "opacity": 0.8},
    "M_FountainFall": {"kind": "flow", "color_linear": [0.7, 0.89, 1.0], "opacity": 0.55, "flow": 2.4, "streak": 1.6,
                       "stretch": 4.0, "base": 0.22, "contrast": 1.8, "sparkle": 0.5, "wobble": 1.0},
    "M_Terrain": {"kind": "terrain", "color_linear": [0.3, 0.5, 0.2]},
    "M_SurfSpray": {"kind": "surfspray", "color_linear": [0.85, 0.93, 1.0]},
    "M_RapidSpray": {"kind": "rapidspray", "color_linear": [0.85, 0.93, 1.0]},
}

# what the tests that evaluate a graph let every texture read unless they say otherwise: a flat normal / mid-grey data
FLAT_TEXTURES = {name: (lambda u, v: (0.5, 0.5, 1.0, 1.0)) for name in OLD_TEXTURES + NEW_TEXTURES}

WATER_MASTERS = ("M_DA_Water", "M_DA_PoolWater", "M_DA_River", "M_DA_Waterfall", "M_DA_WaterFlow", "M_DA_Spray",
                 "M_DA_Terrain", "M_DA_SurfSpray", "M_DA_RapidSpray", "M_DA_WetStone", "M_DA_WetFalls")


class WaterMaterialTests(unittest.TestCase):
    """The water masters and instances built against the strict fake editor."""

    MASK_SIZE = 16
    BUILDS = {}          # what once() was given -> (fake_unreal.Kept, what it made)

    def setUp(self):
        self.materials = load_editor_module("materials")
        self.importer = load_editor_module("importer")
        self.unreal = _EDITOR_MODULES["unreal"]
        self.addCleanup(self.empty_data)
        self.mask = synthetic_mask(self.MASK_SIZE)

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.tmp.cleanup)
        cls.addClassCleanup(cls.BUILDS.clear)
        cls.data = Path(cls.tmp.name) / "SourceAssets" / "Data"
        cls.data.mkdir(parents=True)

    def empty_data(self):
        for path in self.data.iterdir():
            path.unlink()

    def project(self, with_water=True, textures=OLD_TEXTURES + NEW_TEXTURES):
        """A fresh fake project: textures registered the way importer.texture_kind would import them."""
        self.unreal.reset(self.tmp.name)
        water = self.data / "water.json"
        if with_water:
            water.write_text(json.dumps({
                "version": 1, "sea_level": 0.0, "ocean": {"waves": OCEAN_WAVES}, "lake": {"level": 3000.0, "waves": LAKE_WAVES},
                "wave_mask": {"texture": "T_WaveMask", "size": self.MASK_SIZE, "min": [ISLAND_MIN, ISLAND_MIN],
                              "max": [ISLAND_MAX, ISLAND_MAX], "data": base64.b64encode(bytes(self.mask)).decode("ascii")},
                "rivers": []}), encoding="utf-8")
        elif water.exists():
            water.unlink()
        for name in textures:
            self.unreal.register_texture(name, self.importer.texture_kind(name))

    def once(self, make):
        """make(), or what it made for an earlier test out of the same files and textures, with everything put back that
        was changed since: a build takes longer than most of the checks of it."""
        given = (make.__name__, tuple((path, a.name, getattr(a, "kind", None)) for path, a in self.unreal.ASSETS.items()),
                 tuple((p.name, p.read_bytes()) for p in sorted(self.data.iterdir())))
        kept, made = self.BUILDS.get(given, (None, None))
        if kept is None or not kept.restore():
            made = make()
            kept = self.unreal.Kept()
            if all(kind for _path, _name, kind in given[1]):            # (from textures alone, not on top of other assets)
                self.BUILDS[given] = kept, made
        return made

    def build(self):
        """Every water master, and the instances of SAMPLE_PALETTE."""
        masters, instances = self.once(self.build_water)
        return dict(masters), dict(instances)

    def build_water(self):
        m = self.materials
        mpc = m.build_mpc()
        masters = {"M_DA_Water": m.build_water(mpc), "M_DA_PoolWater": m.build_pool_water(mpc),
                   "M_DA_River": m.build_river(mpc),
                   "M_DA_Waterfall": m.build_waterfall(mpc), "M_DA_WaterFlow": m.build_water_flow(mpc=mpc),
                   "M_DA_Spray": m.build_spray(), "M_DA_Terrain": m.build_terrain(mpc),
                   "M_DA_SurfSpray": m.build_surf_spray(mpc), "M_DA_RapidSpray": m.build_rapid_spray(mpc),
                   "M_DA_WetStone": m.build_wet_stone(mpc), "M_DA_WetFalls": m.build_wet_falls(mpc)}
        instances = m.build_instances(SAMPLE_PALETTE, masters)
        return masters, instances

    def assertCleanBuild(self):
        self.assertEqual(self.unreal.LOG["warning"], [])
        self.assertEqual(self.unreal.LOG["error"], [])
        self.assertEqual(self.unreal.PROBLEMS, [])

    def mask_texture(self, u, v):
        size = self.MASK_SIZE
        value = ref_mask((size, 0.0, 0.0, 1.0, 1.0, self.mask), u, v)
        return (value, value, value, 1.0)

    def evaluate(self, asset, prop, position, time, **overrides):
        textures = {**FLAT_TEXTURES, "T_WaveMask": self.mask_texture, **overrides.pop("textures", {})}
        overrides.setdefault("packed_normals", True)
        return self.unreal.evaluate(asset, getattr(self.unreal.MaterialProperty, prop), world_position=position,
                                    time=time, textures=textures, **overrides)

    def evaluate_named(self, instance, output, position, time, **kw):
        """An output of the material that is not one of its properties."""
        return self.unreal.evaluate(instance, output, world_position=position, time=time, textures=FLAT_TEXTURES,
                                    packed_normals=True, **kw)

    def look_of(self, name, **extra):
        """The sea's or the lake's real palette entry, as this run's materials.json holds it."""
        return dict(json.loads(REAL_PALETTE_JSON.read_text(encoding="utf-8"))[name], **extra)

    def slw_pin(self, instance, pin, **kw):
        """What an instance feeds into one pin of its single layer water output."""
        mat = instance.parent
        slw = next(e for e in mat.expressions if type(e).__name__.endswith("SingleLayerWaterMaterialOutput"))
        mat.outputs["probe"] = slw.inputs[pin]
        textures = {**FLAT_TEXTURES, **kw.pop("textures", {})}
        try:
            return self.unreal.evaluate(instance, "probe", textures=textures, packed_normals=True, **kw)
        finally:
            del mat.outputs["probe"]

    # ------------------------------------------------------------------ builds
    def test_every_water_master_and_instance_builds_without_warnings(self):
        self.project()
        masters, instances = self.build()
        self.assertCleanBuild()
        self.assertEqual(set(masters), set(WATER_MASTERS))
        self.assertEqual(set(instances), set(SAMPLE_PALETTE))
        mp = self.unreal.MaterialProperty
        slw = self.unreal.MaterialShadingModel.MSM_SINGLE_LAYER_WATER
        for name in ("M_DA_Water", "M_DA_PoolWater", "M_DA_River"):
            mat = masters[name]
            self.assertEqual(mat.props["shading_model"], slw, name)
            self.assertEqual(mat.props["refraction_method"], self.unreal.RefractionMode.RM_PIXEL_NORMAL_OFFSET, name)
            self.assertIs(mat.props["has_pixel_animation"], True, name)
            for prop in (mp.MP_NORMAL, mp.MP_ROUGHNESS, mp.MP_BASE_COLOR, mp.MP_OPACITY, mp.MP_SPECULAR,
                         mp.MP_REFRACTION):
                self.assertIn(prop, mat.outputs, f"{name}: {prop}")
            outputs = [e for e in mat.expressions if type(e).__name__.endswith("SingleLayerWaterMaterialOutput")]
            self.assertEqual(len(outputs), 1, name)
            pins = {"Scattering Coefficients", "Absorption Coefficients", "Phase G"}
            if name == "M_DA_PoolWater":
                pins.add("Color Scale Behind Water")        # its caustics
            if name == "M_DA_Water":
                pins.add("Color Scale Behind Water")        # the bare plate beyond the bed
            self.assertEqual(set(outputs[0].inputs), pins, name)
        ocean = masters["M_DA_Water"]
        self.assertIn(mp.MP_WORLD_POSITION_OFFSET, ocean.outputs)
        self.assertIs(ocean.props["tangent_space_normal"], False, "the wave normal is a world-space normal")
        self.assertIs(masters["M_DA_PoolWater"].props["tangent_space_normal"], True)
        # kinds resolve to the right masters
        self.assertIs(instances["M_FountainWater"].parent, masters["M_DA_PoolWater"])
        self.assertIs(instances["M_River"].parent, masters["M_DA_River"])
        self.assertIs(instances["M_Waterfall"].parent, masters["M_DA_Waterfall"])
        self.assertIs(instances["M_Ocean"].parent, ocean)
        self.assertIs(instances["M_LakeWater"].parent, ocean)
        # plain still water of the old "water" kind (no waves, no shoreline) rides the pool master, rings off
        legacy = instances["M_LegacyWater"]
        self.assertIs(legacy.parent, masters["M_DA_PoolWater"])
        self.assertEqual((legacy.scalars["Ripple"], legacy.scalars["WaveScale"]), (0.0, 0.004))
        self.assertEqual(instances["M_FountainWater"].scalars["Ripple"], 0.7)
        self.assertEqual(instances["M_River"].scalars["Flow"], 1.4)
        self.assertEqual(instances["M_Waterfall"].scalars, {"Opacity": 0.8})

    @unittest.skipUnless(REAL_PALETTE_JSON.exists(), "generated materials.json not present")
    def test_the_generated_palette_and_textures_build_cleanly(self):
        # The real hand-over: Data/materials.json + Data/water.json + whatever textures are on disk right now.
        palette = json.loads(REAL_PALETTE_JSON.read_text(encoding="utf-8"))
        kinds = ("water", "pool", "river", "waterfall", "flow", "terrain")
        palette = {name: spec for name, spec in palette.items() if spec.get("kind") in kinds}
        self.assertTrue(palette, "the palette has water materials")
        on_disk = sorted(p.stem for p in REAL_TEXTURES.glob("T_*.*") if p.suffix.lower() in (".png", ".jpg"))
        self.project(with_water=False, textures=on_disk)
        if REAL_WATER_JSON.exists():
            shutil.copy(REAL_WATER_JSON, self.data / "water.json")
        m = self.materials
        mpc = m.build_mpc()
        masters = {"M_DA_Water": m.build_water(mpc), "M_DA_PoolWater": m.build_pool_water(mpc),
                   "M_DA_River": m.build_river(mpc),
                   "M_DA_Waterfall": m.build_waterfall(mpc), "M_DA_WaterFlow": m.build_water_flow(mpc=mpc),
                   "M_DA_Terrain": m.build_terrain(mpc)}
        instances = m.build_instances(palette, masters)
        self.assertCleanBuild()
        self.assertEqual(set(instances), set(palette))
        for name, spec in palette.items():
            if spec.get("kind") == "water" and spec.get("waves") and REAL_WATER_JSON.exists():
                self.assertAlmostEqual(instances[name].scalars["FoldRef"],
                                       json.loads(REAL_WATER_JSON.read_text(encoding="utf-8"))[spec["waves"]]["fold_ref"])

    def test_island_wide_maps_use_a_clamping_sampler(self):
        # outside the island the lookups must hold the edge value, not repeat the island's shoreline at sea
        self.project()
        masters, _ = self.build()
        clamp = self.unreal.SamplerSourceMode.SSM_CLAMP_WORLD_GROUP_SETTINGS
        seen = set()
        for mat in masters.values():
            for e in mat.expressions:
                tex = e.props.get("texture") if hasattr(e, "props") else None
                if tex is not None and tex.name in ("T_WaveMask", "T_WaterShore"):
                    if type(e).__name__.startswith("MaterialExpressionTextureObject"):       # (read in a branch, Graph.reads)
                        codes = [n.props["code"] for n in mat.expressions if any(src is e for src, _ in n.inputs.values())]
                        self.assertEqual(["ClampedSampler" in c and "Wraped" not in c for c in codes], [True], f"{mat.name}: {tex.name}")
                        continue
                    self.assertEqual(e.props.get("sampler_source"), clamp, f"{mat.name}: {tex.name}")
                    seen.add((mat.name, tex.name))
        self.assertEqual(seen, {("M_DA_Water", "T_WaveMask"), ("M_DA_Water", "T_WaterShore"),
                                ("M_DA_River", "T_WaterShore"), ("M_DA_River", "T_WaveMask"),
                                ("M_DA_Terrain", "T_WaterShore"),
                                ("M_DA_Terrain", "T_WaveMask"),
                                ("M_DA_SurfSpray", "T_WaterShore"), ("M_DA_SurfSpray", "T_WaveMask")})

    def test_builds_against_source_assets_from_before_the_upgrade(self):
        # no water.json, none of the new textures: everything still builds, the sea is simply flat
        self.project(with_water=False, textures=OLD_TEXTURES)
        masters, instances = self.build()
        self.assertCleanBuild()
        for position in ((0.0, 0.0, 0.0), (52000.0, -91000.0, 0.0)):
            self.assertEqual(self.evaluate(instances["M_Ocean"], "MP_WORLD_POSITION_OFFSET", position, 12.5),
                             (0.0, 0.0, 0.0))
        self.assertEqual(instances["M_Ocean"].scalars["Crest"], 0.0, "no waves: no whitecaps")
        self.assertIs(instances["M_LegacyWater"].parent, masters["M_DA_PoolWater"])
        # the optional graph parts are simply absent
        names = {e.props["texture"].name for e in masters["M_DA_Terrain"].expressions if e.props.get("texture")}
        self.assertNotIn("T_WaterShore", names)

    def test_pool_and_river_fall_back_to_still_water_without_their_masters(self):
        self.project()
        m = self.materials
        instances = m.build_instances({k: SAMPLE_PALETTE[k] for k in ("M_FountainWater", "M_River")},
                                      {"M_DA_Water": m.build_water()})
        self.assertCleanBuild()
        self.assertEqual({i.parent.name for i in instances.values()}, {"M_DA_Water"})

    def far_sea(self, x, y):
        a, b = self.materials.FAR_SEA_START, self.materials.FAR_SEA_END
        t = min(max((max(abs(x), abs(y)) - a) / (b - a), 0.0), 1.0)
        return t * t * (3.0 - 2.0 * t)

    # ------------------------------------------------------------------ the graph computes the contract
    def test_ocean_displacement_and_normal_match_the_reference(self):
        self.project()
        _, instances = self.build()
        ocean = instances["M_Ocean"]
        ocean.scalars["ReflectLift"] = 0.0           # (it rounds the normal off by a hair where nothing is to be lifted)
        mask = (self.MASK_SIZE, ISLAND_MIN, ISLAND_MIN, ISLAND_MAX, ISLAND_MAX, self.mask)
        fade = (self.materials.WAVE_FADE_START, self.materials.WAVE_FADE_END)
        moved = 0
        for x, y, t in ((0.0, 0.0, 0.0), (31234.5, -48987.6, 3.25), (-95000.0, 30000.0, 17.5), (120000.0, 101000.0, 40.0),
                        (-150000.0, 5000.0, 12.0), (165000.0, 1000.0, 9.0), (-400000.0, 250000.0, 5.0)):
            m = ref_scale(mask, fade, x, y)
            want = ref_eval(OCEAN_WAVES, x, y, t, m)
            got = self.evaluate(ocean, "MP_WORLD_POSITION_OFFSET", (x, y, 0.0), t)
            for g, w in zip(got, want[:3]):
                self.assertAlmostEqual(g, w, delta=1e-6 * max(1.0, abs(w)) + 1e-7, msg=f"offset at {x}, {y}")
            # the shading keeps its waves where the surface has to lie flat because the mesh is too coarse
            want = ref_eval(OCEAN_WAVES, x, y, t, min(m + self.far_sea(x, y), 1.0))
            length = math.sqrt(sum(c * c for c in want[3:6]))
            normal = self.evaluate(ocean, "MP_NORMAL", (x, y, 0.0), t)
            for g, w in zip(normal, want[3:6]):
                self.assertAlmostEqual(g, w / length, delta=1e-6, msg=f"normal at {x}, {y}")
            moved += abs(want[2]) > 1.0
        self.assertGreaterEqual(moved, 3)

    def test_the_far_sea_has_waves_in_its_shading_only(self):
        self.project()
        _, instances = self.build()
        far = (300000.0, 250000.0, 0.0)
        self.assertEqual(self.evaluate(instances["M_Ocean"], "MP_WORLD_POSITION_OFFSET", far, 5.0), (0.0, 0.0, 0.0))
        self.assertGreater(max(abs(c) for c in self.evaluate(instances["M_Ocean"], "MP_NORMAL", far, 5.0)[:2]), 0.01)
        # the domain edge itself is where the mask of Tools/dai/water.py has died away
        self.assertEqual(self.far_sea(0.0, 0.0), 0.0)

    def test_lake_ignores_the_wave_mask_and_pads_unused_slots(self):
        self.project()
        _, instances = self.build()
        lake = instances["M_LakeWater"]
        self.assertEqual(lake.scalars["MaskAmount"], 0.0)
        x, y, t = 13000.0, -78000.0, 6.0
        want = ref_eval(LAKE_WAVES, x, y, t, 1.0)
        got = self.evaluate(lake, "MP_WORLD_POSITION_OFFSET", (x, y, 3000.0), t)
        for g, w in zip(got, want[:3]):
            self.assertAlmostEqual(g, w, delta=1e-6)
        for slot in range(len(LAKE_WAVES) + 1, self.materials.WAVE_SLOTS + 1):
            self.assertEqual(lake.vectors[f"Wave{slot}B"].rgba(), (0.0, 0.0, 0.0, 0.0), f"slot {slot} must not move")

    def test_fold_is_normalised_by_the_wave_set(self):
        slots, fold_max = self.materials.wave_slots(OCEAN_WAVES)
        self.assertEqual(len(slots), self.materials.WAVE_SLOTS)
        want = sum(TWO_PI / w["wavelength"] * w["steepness"] * w["amplitude"] for w in OCEAN_WAVES)
        self.assertAlmostEqual(fold_max, want, places=12)
        self.project()
        _, instances = self.build()
        self.assertAlmostEqual(instances["M_Ocean"].scalars["FoldRef"], want * 0.6, places=12)    # no fold_ref in the file
        self.assertAlmostEqual(instances["M_Ocean"].scalars["FoldRefTrail"], want * 0.6, places=12)
        self.assertEqual(instances["M_Ocean"].scalars["Crest"], 0.7)
        # a missing speed is the deep-water speed (same rule as ADAIslandManager's ConvertWave)
        a = slots[5][0]
        self.assertAlmostEqual(a[2], deep_water_speed(2400.0) / 2400.0, places=12)
        if REAL_WATER_JSON.exists():        # the pipeline's own bound, when the generated data is present
            real = json.loads(REAL_WATER_JSON.read_text(encoding="utf-8"))
            for body in ("ocean", "lake"):
                if "max_fold" in real.get(body, {}):
                    self.assertAlmostEqual(self.materials.wave_slots(real[body]["waves"])[1], real[body]["max_fold"],
                                           delta=2e-4, msg=body)

    def test_mirrored_level_mirrors_the_waves_and_the_mask_lookup(self):
        self.project()
        _, instances = self.build()
        self.assertEqual(self.materials.mirror_water_instances(SAMPLE_PALETTE, instances), 7)   # sea, lake, river, terrain, falls, both sprays
        self.assertCleanBuild()
        ocean = instances["M_Ocean"]
        self.assertEqual(ocean.scalars["MirrorY"], 1.0)
        mask = (self.MASK_SIZE, ISLAND_MIN, ISLAND_MIN, ISLAND_MAX, ISLAND_MAX, self.mask)
        x, y, t = 31234.5, -48987.6, 3.25
        # the mirrored level shows at (x, -y) what the unmirrored one shows at (x, y), with offset.y negated
        want = ref_eval(OCEAN_WAVES, x, y, t, ref_scale(mask, None, x, y))
        got = self.evaluate(ocean, "MP_WORLD_POSITION_OFFSET", (x, -y, 0.0), t)
        for g, w in zip(got, (want[0], -want[1], want[2])):
            self.assertAlmostEqual(g, w, delta=1e-6 * max(1.0, abs(w)))

    def test_crest_foam_only_on_the_peaks_and_shore_foam_only_near_the_shore(self):
        self.project()
        _, instances = self.build()
        ocean = instances["M_Ocean"]
        ocean.scalars["Trail"] = 0.0                       # the crests of this moment only
        fold_max = self.materials.wave_slots(OCEAN_WAVES)[1]
        open_sea = lambda u, v: (1.0, 1.0, 1.0, 0.0)       # noqa: E731 - T_WaterShore far from any shore
        at_shore = lambda u, v: (0.0, 0.0, 1.0, 0.0)       # noqa: E731 - at the waterline
        full = lambda u, v: (1.0, 1.0, 1.0, 1.0)           # noqa: E731
        open_mask = lambda u, v: (1.0, 1.0, 1.0, 1.0)      # noqa: E731 - unsheltered water everywhere
        # rank many points of open water by the reference fold, then ask the graph about both ends of the range
        ranked = []
        for i in range(6000):
            x, y, t = 20000.0 + 137.0 * i, 30000.0 - 211.0 * i, 0.37 * i
            if max(abs(x), abs(y)) < self.materials.WAVE_FADE_START:
                ranked.append((ref_eval(OCEAN_WAVES, x, y, t, 1.0)[6] / fold_max, x, y, t))
        ranked.sort()
        self.assertGreater(ranked[-1][0], 0.7, "the sample should contain steep crests")
        folds = []
        for fold, x, y, t in ranked[:40] + ranked[len(ranked) // 2 - 20:len(ranked) // 2 + 20] + ranked[-40:]:
            foam = self.evaluate(ocean, "MP_OPACITY", (x, y, 0.0), t,
                                 textures={"T_WaterShore": open_sea, "T_WaterFoam": full, "T_WaveMask": open_mask})[0]
            folds.append((fold, foam))
        self.assertTrue(all(foam == 0.0 for f, foam in folds if f < 0.5), "no whitecaps below the top of the range")
        self.assertTrue(all(foam > 0.0 for f, foam in folds if f > 0.7), "the highest crests carry foam")
        self.assertTrue(all(0.0 <= foam <= 1.0 for _, foam in folds))
        # sheltered water (wave mask 0) never whitecaps
        calm = lambda u, v: (0.0, 0.0, 0.0, 1.0)           # noqa: E731
        _, x, y, t = ranked[-1]
        self.assertEqual(self.evaluate(ocean, "MP_OPACITY", (x, y, 0.0), t,
                                       textures={"T_WaterShore": open_sea, "T_WaterFoam": full, "T_WaveMask": calm})[0], 0.0)
        shore = self.evaluate(ocean, "MP_OPACITY", (-150000.0, 5000.0, 0.0), 1.0,
                              textures={"T_WaterShore": at_shore, "T_WaterFoam": full})[0]
        self.assertGreater(shore, 0.5, "a solid rim of foam at the waterline")

    def test_the_foam_tears_where_the_sheet_of_the_sea_ends_on_the_sand(self):
        self.project()
        _, instances = self.build()
        ocean = instances["M_Ocean"]
        ocean.scalars["Crest"] = 0.0

        def cover(cm, relief):
            """Foam in the middle of the rim, where the ground lies cm under the still water of a sheltered shore."""
            return self.evaluate(ocean, "MP_OPACITY", (0.0, 0.0, 0.0), 0.0, textures={
                "T_WaterShore": lambda u, v: (0.0, 0.0, 0.5 + cm / 250.0, 0.0),
                "T_WaveMask": lambda u, v: (0.0, 0.0, 0.0, 1.0),
                "T_WaterFoam": lambda u, v: (relief, relief, 0.5, 1.0)})[0]

        def share(cm):                                     # the relief is spread evenly: this is the area under foam
            return sum(cover(cm, (i + 0.5) / 20.0) for i in range(20)) / 20.0
        self.assertLess(share(0.0), 0.05, "no white sheet along the cut")
        self.assertGreater(share(4.0), share(0.0) + 0.05)
        self.assertLess(share(4.0), share(20.0) - 0.05, "threads first")
        self.assertAlmostEqual(share(20.0), share(60.0), places=6)

    def test_the_foam_bands_run_ashore_steep_side_first(self):
        self.project()
        _, instances = self.build()
        ocean = instances["M_Ocean"]
        ocean.scalars["Crest"] = 0.0
        # the thin bands of a cove show in thick foam only; the breakers of an open beach in half as much
        for openness, relief in ((0.0, 0.97), (1.0, 0.6)):
            def cover(metres, clock):
                return self.evaluate(ocean, "MP_OPACITY", (0.0, 0.0, 0.0), clock / ocean.scalars["ShoreSpeed"], textures={
                    "T_WaterShore": lambda u, v: (0.5, metres / 40.0, 1.0, 0.0),
                    "T_WaveMask": lambda u, v, o=openness: (0.0, o, 0.0, 1.0),
                    "T_WaterFoam": lambda u, v, r=relief: (r, r, 0.5, 1.0)})[0]
            steps = [2.0 + 0.1 * i for i in range(70)]     # off the rim at the waterline
            peaks = []
            for clock in (0.3, 0.45, 0.6):
                line = [cover(d, clock) for d in steps]
                top = max(line)
                self.assertGreater(top, 0.2)
                first = next(i for i, c in enumerate(line) if c > 0.05 * top)
                last = max(i for i, c in enumerate(line) if c > 0.05 * top)
                at = line.index(top)
                peaks.append(steps[at])
                self.assertLess(2 * (at - first), last - at, "the steep front faces the beach, the foam lies behind it")
            self.assertTrue(peaks[0] > peaks[1] > peaks[2], peaks)

    def test_river_foam_follows_uv1_and_the_flow_moves_downstream(self):
        self.project()
        _, instances = self.build()
        river = instances["M_River"]
        full = {"T_WaterFoam": lambda u, v: (1.0, 1.0, 1.0, 1.0)}
        # UV1 after the FBX import: (foam, 1 - bank)
        calm = self.evaluate(river, "MP_OPACITY", (0.0, 0.0, 1500.0), 2.0, uvs={0: (2.0, 30.0), 1: (0.0, 1.0)}, textures=full)[0]
        rapids = self.evaluate(river, "MP_OPACITY", (0.0, 0.0, 1500.0), 2.0, uvs={0: (2.0, 30.0), 1: (1.0, 1.0)}, textures=full)[0]
        bank = self.evaluate(river, "MP_OPACITY", (0.0, 0.0, 1500.0), 2.0, uvs={0: (0.0, 30.0), 1: (0.0, 0.0)}, textures=full)[0]
        self.assertEqual(calm, 0.0)
        self.assertGreater(rapids, 0.5)
        self.assertGreater(bank, 0.3)
        # The pattern seen at V now is the one that was at V + Flow * dt (the import flipped V: downstream = -V).
        ramp = {"T_WaterNormal": lambda u, v: (0.5, v % 1.0, 1.0, 1.0), "T_WaterDetailN": lambda u, v: (0.5, 0.5, 1.0, 1.0)}
        river.scalars["WaveStrength"] = 1.0
        now = self.evaluate(river, "MP_NORMAL", (0.0, 0.0, 1500.0), 1.0, uvs={0: (1.0, 10.0), 1: (0.0, 1.0)}, textures=ramp)
        later = self.evaluate(river, "MP_NORMAL", (0.0, 0.0, 1500.0), 1.5, uvs={0: (1.0, 10.0 - 1.4 * 0.5), 1: (0.0, 1.0)},
                              textures=ramp)
        for a, b in zip(now, later):
            self.assertAlmostEqual(a, b, places=9)

    def water_colour(self, instance, position, shore):
        """What an instance feeds into its single layer water output: scattering + absorption coefficients."""
        mat = instance.parent
        slw = next(e for e in mat.expressions if type(e).__name__.endswith("SingleLayerWaterMaterialOutput"))
        out = []
        for pin in ("Scattering Coefficients", "Absorption Coefficients"):
            mat.outputs["probe"] = slw.inputs[pin]
            try:
                out += self.unreal.evaluate(instance, "probe", world_position=position, time=0.0,
                                            textures={**FLAT_TEXTURES, "T_WaterShore": shore})
            finally:
                del mat.outputs["probe"]
        return out

    def test_a_river_becomes_the_water_it_runs_into(self):
        self.project()
        _, instances = self.build()
        self.assertCleanBuild()
        river = instances["M_River"]
        for depth in (0.0, 0.1, 0.6):
            shore = lambda u, v, d=depth: (d, 0.2, 1.0, 0.0)        # noqa: E731
            for other, z in (("M_Ocean", 0.0), ("M_LakeWater", 3000.0), ("M_LakeWater", 2994.0)):
                p = (31234.5, -48987.6, z)
                for a, b in zip(self.water_colour(river, p, shore), self.water_colour(instances[other], p, shore)):
                    self.assertAlmostEqual(a, b, places=9, msg=f"{other} at depth {depth}")
            own = self.water_colour(river, (0.0, 0.0, 1500.0), shore)
            self.assertAlmostEqual(own[1], 0.2 * 0.35 * 0.01, places=9, msg="its own colour in between")
            # and no step on the way
            last = None
            for z in range(0, 121):
                c = self.water_colour(river, (0.0, 0.0, float(z)), shore)
                if last is not None:
                    self.assertLess(max(abs(a - b) for a, b in zip(c, last)), 0.00006)
                last = c

    def test_a_river_mouth_has_the_ripples_foam_and_gloss_of_the_open_water(self):
        self.project()
        _, instances = self.build()
        river = instances["M_River"]
        wavy = {"T_WaterNormal": lambda u, v: (0.5 + 0.3 * math.sin(6.3 * u), 0.5 + 0.2 * math.cos(6.3 * v), 1.0, 1.0),
                "T_WaterDetailN": lambda u, v: (0.5 + 0.2 * math.cos(6.3 * v), 0.5 + 0.1 * math.sin(6.3 * u), 1.0, 1.0),
                "T_WaterRippleM_N": lambda u, v: (0.5 + 0.2 * math.cos(6.3 * v), 0.5 + 0.1 * math.sin(6.3 * u), 1.0, 1.0),
                "T_WaterFoam": lambda u, v: (0.5 + 0.5 * math.sin(6.3 * u), 0.5 + 0.5 * math.cos(6.3 * v), 0.5, 1.0),
                "T_WaterShore": lambda u, v: (0.1, 0.03, 1.0, 0.0),
                "T_WaveMask": lambda u, v: (0.0, 0.0, 0.0, 1.0)}
        stream = ((0.6, 0.8, 0.0), (-0.8, 0.6, 0.0))                 # a ribbon lying across the axes
        args = dict(uvs={0: (2.0, 30.0), 1: (0.0, 0.1)}, textures=wavy, tangents=stream)
        for other, z in (("M_Ocean", 0.0), ("M_LakeWater", 3000.0), ("M_LakeWater", 2994.0)):
            open_water = instances[other]
            open_water.scalars["WaveAmount"] = 0.0                   # the swell itself moves the lake, not the river
            for x, t in ((31234.5, 0.0), (-9120.0, 7.3)):
                for prop in ("MP_NORMAL", "MP_ROUGHNESS", "MP_OPACITY", "MP_BASE_COLOR", "MP_SPECULAR", "MP_REFRACTION"):
                    a = self.evaluate(river, prop, (x, -48987.6, z), t, **args)
                    b = self.evaluate(open_water, prop, (x, -48987.6, z), t, textures=wavy)
                    for p, q in zip(a, b):
                        self.assertAlmostEqual(p, q, places=9, msg=f"{other}: {prop}")
        # up the river the ripples follow the ribbon
        far = self.evaluate(river, "MP_NORMAL", (0.0, 0.0, 1500.0), 0.0, **args)
        straight = self.evaluate(river, "MP_NORMAL", (0.0, 0.0, 1500.0), 0.0, **dict(args, tangents=((1.0, 0.0, 0.0), (0.0, 1.0, 0.0))))
        self.assertAlmostEqual(far[0], 0.6 * straight[0] - 0.8 * straight[1], places=9)
        # a cascade that falls through the lake's level stays a cascade
        rapids = dict(args, uvs={0: (2.0, 30.0), 1: (1.0, 0.1)})
        at, above = (self.evaluate(river, "MP_OPACITY", (0.0, 0.0, z), 0.0, **rapids)[0] for z in (3000.0, 3100.0))
        self.assertAlmostEqual(at, above, places=9)

    # ------------------------------------------------------------------ the look
    @unittest.skipUnless(REAL_PALETTE_JSON.exists(), "generated materials.json not present")
    def test_the_bed_shows_through_shallow_water_and_not_through_deep(self):
        # The engine dims the bed over the way of the light down and the way back up: exp(-2 sigma depth) seen from
        # above, sigma in 1/cm. (With per-metre numbers in there the bed was gone within a hand's breadth.)
        def seen(name, metres, channel):
            scatter, absorb = self.materials._water_body(self.look_of(name))
            return math.exp(-2.0 * (scatter[channel] + absorb[channel]) * metres * 100.0)
        green, blue = 1, 2
        self.assertGreater(seen("M_Ocean", 1.5, green), 0.6)
        self.assertGreater(seen("M_Ocean", 4.5, green), 0.2)
        self.assertGreater(seen("M_Ocean", 4.5, blue), seen("M_Ocean", 4.5, 0) * 5.0, "what is left is turquoise")
        self.assertLess(seen("M_Ocean", 15.0, green), 0.05)
        self.assertLess(seen("M_Ocean", 20.0, blue), 0.03)
        self.assertGreater(seen("M_LakeWater", 2.0, green), 0.4)
        self.assertLess(seen("M_LakeWater", 8.0, green), 0.05)
        self.assertGreater(seen("M_River", 0.8, green), 0.6)
        self.assertGreater(seen("M_FountainWater", 0.6, green), 0.5, "its blue tiles show, tinted turquoise")
        self.assertLess(seen("M_HotWater", 1.0, green), 0.3, "mineral water is milky")
        self.assertLess(seen("M_MurkyWater", 0.1, green), 0.35, "a tub nobody has emptied")
        # deep water keeps the hue it has always had: scatter / (scatter + absorb)
        scatter, absorb = self.materials._water_body(self.look_of("M_Ocean"))
        deep = [s / (s + a) for s, a in zip(scatter, absorb)]
        for got, want in zip(deep, (0.003, 0.242, 0.521)):
            self.assertAlmostEqual(got, want, delta=0.005)

    def test_grazing_views_see_the_bent_way_through_the_water(self):
        self.project()
        _, instances = self.build()
        pool = instances["M_FountainWater"]
        base = self.materials._water_body(SAMPLE_PALETTE["M_FountainWater"])[0][1]
        for vz in (1.0, 0.6, 0.17, 0.05):
            cam = (math.sqrt(1.0 - vz * vz), 0.0, vz)
            got = self.slw_pin(pool, "Scattering Coefficients", camera_vector=cam)[1] / base
            bent = math.sqrt(1.0 - (1.0 - vz * vz) / 1.777)
            # the engine makes depth * (1 / vz + 1) of it
            self.assertAlmostEqual(got * (1.0 / vz + 1.0), 1.0 / bent + 1.0, places=9, msg=f"view {vz}")
        side = self.slw_pin(pool, "Scattering Coefficients", camera_vector=(1.0, 0.0, 0.1), vertex_normal=(1.0, 0.0, 0.0))
        self.assertAlmostEqual(side[1], base, places=12, msg="the side of a glass is not a level surface")

    def test_foam_and_reflectance(self):
        self.project()
        masters, instances = self.build()
        ocean = instances["M_Ocean"]
        at_shore = {"T_WaterShore": lambda u, v: (0.0, 0.0, 1.0, 0.0), "T_WaterFoam": lambda u, v: (1.0, 1.0, 1.0, 1.0)}
        away = {"T_WaterShore": lambda u, v: (1.0, 1.0, 1.0, 0.0), "T_WaterFoam": lambda u, v: (0.0, 0.0, 0.0, 1.0)}
        thick, none = (self.evaluate(ocean, "MP_BASE_COLOR", (0.0, 0.0, 0.0), 1.0, textures=t) for t in (at_shore, away))
        self.assertGreater(min(none), 0.4, "the engine multiplies the base colour by the opacity: foam's own colour, not black")
        self.assertGreater(min(thick), max(none), "thick foam is whiter than a film of bubbles")
        self.assertAlmostEqual(self.evaluate(ocean, "MP_SPECULAR", (0.0, 0.0, 0.0), 1.0, textures=away)[0], 0.255)
        self.assertGreater(self.evaluate(ocean, "MP_SPECULAR", (0.0, 0.0, 0.0), 1.0, textures=at_shore)[0], 0.4)
        self.assertAlmostEqual(self.evaluate(instances["M_FountainWater"], "MP_SPECULAR", (0.0, 0.0, 0.0), 1.0)[0], 0.255)

    def test_refraction_follows_depth_and_distance(self):
        self.project()
        _, instances = self.build()
        ocean = instances["M_Ocean"]

        def strength(depth01, distance, instance=ocean):
            return self.evaluate(instance, "MP_REFRACTION", (0.0, 0.0, 0.0), 0.0, pixel_depth=distance,
                                 textures={"T_WaterShore": lambda u, v: (depth01, 0.5, 1.0, 0.0)})[0]
        self.assertEqual(strength(0.0, 500.0), 1.0, "no water, no shift")
        self.assertGreater(strength(0.25, 1000.0), strength(0.25, 4000.0))
        self.assertGreater(strength(0.5, 4000.0), strength(0.1, 4000.0))
        self.assertAlmostEqual(strength(0.25, 1000.0), 1.0 + 0.07 * 200.0 / 1000.0)
        for inst in (ocean, instances["M_FountainWater"], instances["M_River"]):
            for depth, distance in ((1.0, 1.0), (1.0, 100.0), (0.2, 300.0)):
                self.assertLessEqual(strength(depth, distance, inst), 1.06 + 1e-12, "more tears the picture apart")

    def test_ripples_run_at_the_speed_of_their_waves(self):
        # A tile that is flat but for one band, seen at a moving point, must not change: the pattern travels
        # along each copy's direction with the deep-water speed of the waves in it.
        self.project()
        _, instances = self.build()
        ocean = instances["M_Ocean"]
        for band, texture, tile, length in self.materials.RIPPLE_TILES:
            for copy, k in (("A", 1.0), ("B", self.materials.RIPPLE_SECOND)):
                x, y, inv_tile, rate = ocean.vectors[f"Ripple{band}{copy}"].rgba()
                self.assertAlmostEqual(math.hypot(x, y), 1.0, places=9)
                self.assertAlmostEqual(1.0 / inv_tile, tile * k, places=6)
                self.assertAlmostEqual(rate / inv_tile, deep_water_speed(length * k), places=6)
                self.assertGreater(x * math.cos(math.radians(100.0)) - y * math.sin(math.radians(100.0)), 0.9,
                                   "both copies run with the wind (Unreal's Y points south)")
        # one copy alone: riding along with it, the slope stays the same
        for other in self.materials.RIPPLE_DEFAULTS:
            ocean.scalars[f"Ripple{other}"] = 0.1 if other == "M" else 0.0
        ocean.scalars["WaveAmount"] = 0.0
        a = ocean.vectors["RippleMA"].rgba()
        ocean.vectors["RippleMB"] = self.unreal.LinearColor(*a)      # (the fixed uv shift between the copies stays)
        wavy = {"T_WaterRippleM_N": lambda u, v: (0.5 + 0.1 * math.sin(TWO_PI * u), 0.5 + 0.1 * math.sin(TWO_PI * (u + 2 * v)),
                                                  1.0, 1.0)}
        speed = a[3] / a[2]
        start = self.evaluate(ocean, "MP_NORMAL", (1000.0, 2000.0, 0.0), 4.0, textures=wavy)
        there = (1000.0 + a[0] * speed * 0.7, 2000.0 + a[1] * speed * 0.7, 0.0)
        for p, q in zip(start, self.evaluate(ocean, "MP_NORMAL", there, 4.7, textures=wavy)):
            self.assertAlmostEqual(p, q, places=6)
        moved = self.evaluate(ocean, "MP_NORMAL", (1000.0, 2000.0, 0.0), 4.7, textures=wavy)
        self.assertGreater(max(abs(p - q) for p, q in zip(start, moved)), 1e-3)

    def test_a_ripple_normal_leans_the_way_its_tile_is_turned(self):
        # r = -dh/du, g = -dh/dv of the tile; u runs along the copy's direction, v across it
        self.project()
        _, instances = self.build()
        ocean = instances["M_Ocean"]
        ocean.scalars["WaveAmount"] = 0.0
        ocean.scalars["ReflectLift"] = 0.0
        for other in self.materials.RIPPLE_DEFAULTS:
            ocean.scalars[f"Ripple{other}"] = 0.1 if other == "L" else 0.0
        for copy in "AB":
            ocean.vectors[f"RippleL{copy}"] = self.unreal.LinearColor(0.6, 0.8, 1.0 / 4000.0, 0.0)
        lean = {"T_WaterRippleL_N": lambda u, v: (0.6, 0.5, 1.0, 1.0)}
        x, y, _ = self.evaluate(ocean, "MP_NORMAL", (0.0, 0.0, 0.0), 0.0, textures=lean)
        self.assertGreater(x, 0.0)
        self.assertAlmostEqual(y / x, 0.8 / 0.6, places=9)
        lean = {"T_WaterRippleL_N": lambda u, v: (0.5, 0.6, 1.0, 1.0)}
        x, y, _ = self.evaluate(ocean, "MP_NORMAL", (0.0, 0.0, 0.0), 0.0, textures=lean)
        self.assertAlmostEqual(y / x, 0.6 / -0.8, places=9)
        self.assertGreater(y, 0.0, "v runs a quarter turn on from u, towards +Y here: the ratio alone cannot tell")

    def test_water_over_a_sloping_bed_is_as_deep_as_it_is_there_however_flat_one_looks(self):
        # Seen from a beach the straight ray misses the bed: green water met navy blue along a ruled line.
        self.project()
        ocean = self.build()[1]["M_Ocean"]
        ocean.scalars["ShoreAmount"] = 1.0
        flat = (-0.998, 0.0, 0.06)

        def dimming(depth01, drop_cm):
            """Absorption along the ray (green) down to something `drop_cm` below a surface seen from 6 m up."""
            far = 10000.0 * (1.0 + drop_cm / 600.0)
            per_cm = self.slw_pin(ocean, "Absorption Coefficients", world_position=(0.0, 0.0, 0.0), camera_position=(0.0, 0.0, 600.0),
                                  camera_vector=flat, pixel_depth=10000.0, depth_behind=far,
                                  textures={"T_WaterShore": lambda u, v: (depth01, 1.0, 1.0, 0.0)})[1]
            return per_cm * drop_cm
        here = dimming(0.3, 240.0)
        self.assertAlmostEqual(dimming(0.3, 800.0), here, delta=0.05 * here)
        self.assertAlmostEqual(dimming(0.3, 90000.0), here, delta=0.05 * here)
        self.assertLess(dimming(0.3, 60.0), 0.3 * here, "a boat's hull is no farther away for it")
        steps = [dimming(d / 20.0, 90000.0) for d in range(1, 21)]
        self.assertEqual(steps, sorted(steps))
        self.assertGreater(steps[-1], 5.0 * steps[9])

        def from_above(depth01):
            return self.slw_pin(ocean, "Absorption Coefficients", world_position=(0.0, 0.0, 0.0), camera_position=(0.0, 0.0, 600.0),
                                camera_vector=(-0.8, 0.0, 0.6), pixel_depth=1000.0, depth_behind=1000.0 * (1.0 + 500.0 / 600.0),
                                textures={"T_WaterShore": lambda u, v: (depth01, 1.0, 1.0, 0.0)})[1]
        ocean.scalars["ShallowAbsorption"] = 1.0
        self.assertAlmostEqual(from_above(0.3), from_above(0.9), places=12, msg="a wave higher than still water keeps its body")

        def behind(drop_cm):
            return self.slw_pin(ocean, "Color Scale Behind Water", world_position=(0.0, 0.0, 0.0), camera_position=(0.0, 0.0, 600.0),
                                camera_vector=flat, pixel_depth=10000.0, depth_behind=10000.0 * (1.0 + drop_cm / 600.0))
        self.assertEqual(tuple(behind(800.0)), (1.0, 1.0, 1.0), "the bed near the beach keeps its light")
        self.assertLess(max(behind(4800.0)), 0.6, "the plate under the open sea is not a sunny bed")

    def test_a_crest_glows_against_the_sun_and_only_there(self):
        self.project()
        _, instances = self.build()
        ocean = instances["M_Ocean"]
        ocean.scalars["CrestGlow"] = 2.0
        ocean.scalars["PathCorrection"] = 0.0           # (depends on the camera's height only, but keep to one thing)
        mpc = self.unreal.ASSETS[f"{load_editor_module('common').MAT_DIR}/MPC_DuelAcademy"]
        towards = (0.6, -0.78, 0.1779)                   # a low sun; the vector points to it
        for q in mpc.props["vector_parameters"]:
            q.set_editor_property("default_value", (*towards, 1.0))
        spots = [(250.0 * i, 0.0, 0.0) for i in range(60)]
        height = {xy: self.evaluate(ocean, "MP_WORLD_POSITION_OFFSET", xy, 3.0)[2] for xy in spots}
        crest, trough = max(spots, key=height.get), min(spots, key=height.get)
        self.assertGreater(height[crest], 15.0)

        def body(position, to_camera):
            return self.slw_pin(ocean, "Scattering Coefficients", world_position=position, time=3.0, camera_vector=to_camera,
                                textures={"T_WaveMask": self.mask_texture})[1]
        into_the_sun, sun_behind = (-0.6, 0.78, 0.1779), (0.6, -0.78, 0.1779)
        self.assertGreater(body(crest, into_the_sun), 1.2 * body(crest, sun_behind))
        self.assertAlmostEqual(body(trough, into_the_sun), body(crest, sun_behind), places=12)

    def test_the_palettes_ripples_reach_every_water_that_shows_them(self):
        self.project()
        sea = dict(SAMPLE_PALETTE["M_Ocean"], ripples=(0.01, 0.02, 0.03, 0.04))
        _masters, instances = self.materials.build_water_only(dict(SAMPLE_PALETTE, M_Ocean=sea))
        for band, want in zip(("L", "M", "S", "Micro"), sea["ripples"]):
            self.assertEqual(instances["M_Ocean"].scalars[f"Ripple{band}"], want)
            self.assertEqual(instances["M_River"].scalars[f"SeaRipple{band}"], want)

    def test_waves_too_small_to_see_become_roughness(self):
        # What leaves the normal with distance comes back as the width of the reflection: alpha^2 = mean-square slope
        self.project()
        _, instances = self.build()
        ocean = instances["M_Ocean"]
        ocean.scalars["WaveAmount"] = 0.0
        ocean.scalars["RoughMax"] = 1.0
        dry = {"T_WaterShore": lambda u, v: (1.0, 1.0, 1.0, 0.0), "T_WaterFoam": lambda u, v: (0.0, 0.0, 0.0, 1.0)}
        rough = [self.evaluate(ocean, "MP_ROUGHNESS", (0.0, 0.0, 0.0), 0.0, pixel_depth=d, textures=dry)[0]
                 for d in (50.0, 3e3, 1e4, 3e4, 1e5, 3e5, 1e6)]
        self.assertEqual(rough, sorted(rough), "never smoother farther away")
        self.assertLess(rough[0], 0.12)
        slopes = list(self.materials.RIPPLE_DEFAULTS.values())
        want = (0.065 ** 4 + sum(s * s for s in slopes)) ** 0.25
        self.assertAlmostEqual(rough[-1], want, places=6)
        # the whole of it, waves included, is the slope a wind of 6 - 7 m/s gives the sea (Cox and Munk)
        self.assertTrue(0.003 + 0.00512 * 5.0 < want ** 4 < 0.003 + 0.00512 * 7.0)
        # and the ripples are gone from the normal there, so the slope is not counted twice
        tilted = {f"T_WaterRipple{b}_N": lambda u, v: (0.7, 0.4, 1.0, 1.0) for b in "LMS"}
        ocean.scalars["ReflectLift"] = 0.0
        near, far = (self.evaluate(ocean, "MP_NORMAL", (0.0, 0.0, 0.0), 0.0, pixel_depth=d, textures=tilted)
                     for d in (100.0, 1e6))
        self.assertGreater(math.hypot(*near[:2]), 0.02)
        self.assertAlmostEqual(math.hypot(*far[:2]), 0.0, places=9)

    def test_gerstner_waves_blur_with_distance_too(self):
        self.project()
        _, instances = self.build()
        ocean = instances["M_Ocean"]
        for i, w in enumerate(OCEAN_WAVES, 1):
            self.assertAlmostEqual(ocean.vectors[f"Wave{i}C"].rgba()[2], 1.0 / w["wavelength"], places=12)
        ocean.scalars.update(RoughMax=1.0, WaveStrength=0.0, ReflectLift=0.0)
        full = {"T_WaterShore": lambda u, v: (1.0, 1.0, 1.0, 0.0), "T_WaterFoam": lambda u, v: (0.0, 0.0, 0.0, 1.0),
                "T_WaveMask": lambda u, v: (1.0, 1.0, 1.0, 1.0)}
        at = ((31234.5, -48987.6, 0.0), 3.25)
        near, far = (self.evaluate(ocean, "MP_NORMAL", *at, pixel_depth=d, textures=full) for d in (1000.0, 1e7))
        self.assertGreater(math.hypot(*near[:2]), 0.02)
        self.assertAlmostEqual(math.hypot(*far[:2]), 0.0, places=9)
        slope2 = sum(0.5 * (TWO_PI / w["wavelength"] * w["amplitude"]) ** 2 for w in OCEAN_WAVES)
        self.assertAlmostEqual(self.evaluate(ocean, "MP_ROUGHNESS", *at, pixel_depth=1e7, textures=full)[0],
                               (0.065 ** 4 + slope2) ** 0.25, places=6)
        self.assertEqual(self.evaluate(ocean, "MP_WORLD_POSITION_OFFSET", *at, pixel_depth=1000.0, textures=full),
                         self.evaluate(ocean, "MP_WORLD_POSITION_OFFSET", *at, pixel_depth=1e7, textures=full))

    def test_from_low_down_the_ripples_that_lean_this_way_are_seen(self):
        # else half the sea mirrors the white sky at the horizon, and shallows and distance turn to milk
        self.project()
        _, instances = self.build()
        lake = instances["M_LakeWater"]
        lake.scalars["ReflectLift"] = 0.0
        calm = {"T_WaveMask": lambda u, v: (0.0, 0.0, 0.0, 1.0), "T_WaterShore": lambda u, v: (1.0, 1.0, 1.0, 0.0)}

        def lean(vz, angle=0.0):
            h = math.sqrt(1.0 - vz * vz)
            c, s = math.cos(angle), math.sin(angle)
            n = self.evaluate(lake, "MP_NORMAL", (0.0, 0.0, 3000.0), 0.0, camera_vector=(h * c, h * s, vz), textures=calm)
            return (n[0] * c + n[1] * s) / n[2]
        total = sum(lake.scalars[f"Ripple{b}"] ** 2 for b in ("L", "M", "S", "XL", "Micro")) * lake.scalars["WaveStrength"] ** 2
        s = math.sqrt(total / 2.0)
        self.assertAlmostEqual(lean(0.9999999), 0.0, delta=0.002)
        level = lean(0.7071067811865476)
        self.assertAlmostEqual(level, s * s / math.sqrt(1.0 + 0.64 * s * s), delta=0.002)
        self.assertAlmostEqual(lean(0.02), 1.25 * s, delta=0.03 * s)
        self.assertAlmostEqual(lean(0.1, 2.1), lean(0.1), delta=0.1 * s, msg="from every side alike")

    def test_the_bed_has_no_gloss_and_no_meadow(self):
        self.project()
        _, instances = self.build()
        terrain = instances["M_Terrain"]
        terrain.scalars["CausticStrength"] = 0.0

        def ground(prop, metres):
            """Ground this far above (> 0) or below the water of a river."""
            tex = {"T_WaterShore": lambda u, v: (0.0, 0.0, 0.5 - metres / 2.5, 0.0), "T_Caustics": lambda u, v: (0.5,) * 4}
            tex.update({name: (lambda u, v: (0.2, 0.4, 0.05, 1.0)) for name in self.unreal_textures("_BC")})
            return self.evaluate(terrain, prop, (0.0, 0.0, 1000.0), 0.0, uvs={0: (0.5, 0.5)}, textures=tex)
        self.assertAlmostEqual(ground("MP_SPECULAR", 1.0)[0], 0.5)
        self.assertLess(ground("MP_SPECULAR", -1.0)[0], 0.05)
        self.assertAlmostEqual(ground("MP_ROUGHNESS", -1.0)[0], 1.0)
        dry, wet, bed = (ground("MP_BASE_COLOR", m) for m in (1.0, 0.02, -1.0))
        self.assertGreater(dry[1], 1.5 * dry[0], "a meadow")
        for name, colour in (("the wet rim", wet), ("the bed", bed)):
            self.assertLess(colour[1], 1.15 * colour[0], f"{name} is mud")
            self.assertLess(sum(colour), 0.7 * sum(dry), f"{name} is dark")

    def test_caustics_live_in_the_shallows(self):
        self.project()
        _, instances = self.build()
        terrain = instances["M_Terrain"]

        def play(metres):
            """How much the net changes the bed this deep: brightest over darkest."""
            seen = []
            for net in (0.0, 1.0):
                tex = {"T_WaterShore": lambda u, v: (min(metres / 8.0, 1.0), 0.5, min(0.5 + metres / 2.5, 1.0), 0.0),
                       "T_Caustics": lambda u, v, net=net: (net,) * 4, "T_WaterPatches": lambda u, v: (0.8,) * 4}
                seen.append(sum(self.evaluate(terrain, "MP_BASE_COLOR", (0.0, 0.0, -100.0 * metres), 0.0,
                                              uvs={0: (0.5, 0.5)}, textures=tex)))
            return seen[1] / seen[0]
        self.assertAlmostEqual(play(0.0), 1.0, msg="no lens, no net")
        self.assertGreater(play(0.8), 1.8)
        self.assertGreater(play(0.8), play(2.5))
        self.assertGreater(play(2.5), play(5.0))
        self.assertAlmostEqual(play(8.0), 1.0, places=6, msg="too deep for lines")
        for q in self.unreal.ASSETS[f"{load_editor_module('common').MAT_DIR}/MPC_DuelAcademy"].props["vector_parameters"]:
            if str(q.get_editor_property("parameter_name")) == "SunDirection":
                q.set_editor_property("default_value", self.unreal.LinearColor(0.995, 0.0, 0.1, 0.0))
        self.assertAlmostEqual(play(0.8), 1.0, places=6, msg="a low sun draws none")

    def unreal_textures(self, ending):
        return [f"T_Terrain_{layer}{ending}" for layer in
                ("Grass", "ForestFloor", "Sand", "WetSand", "Ash", "Rock", "Dirt", "Paving")]

    def test_the_falls_are_torn_at_the_foot_and_whole_at_the_lip(self):
        self.project()
        masters, instances = self.build()
        for name in ("M_DA_WaterFlow", "M_DA_Waterfall"):
            self.assertIs(masters[name].props["enable_responsive_aa"], True, name)
        falls = instances["M_Waterfall"]
        falls.scalars.update(FootZ=0.0, FallHeight=20.0, Wobble=0.0)

        def swing(z):
            """How far the sheet moves in and out over a second at this height (m), in cm."""
            offs = [self.evaluate(falls, "MP_WORLD_POSITION_OFFSET", (0.0, 0.0, 100.0 * z), t / 20.0,
                                  vertex_normal=(1.0, 0.0, 0.0))[0] for t in range(40)]
            return max(offs) - min(offs)
        self.assertLess(swing(20.0), 1.0, "it leaves the rock in one piece")
        self.assertGreater(swing(2.0), 40.0)
        self.assertLess(swing(2.0), 100.0)

    def test_a_jet_pinches_into_beads_and_a_sheet_does_not(self):
        self.project()
        _, instances = self.build()
        sheet = instances["M_FountainFall"]
        sheet.scalars["Wobble"] = 0.0

        def thickness():
            return [self.evaluate(sheet, "MP_WORLD_POSITION_OFFSET", (0.0, 0.0, z * 7.0), 0.0,
                                  vertex_normal=(1.0, 0.0, 0.0))[0] for z in range(60)]
        self.assertEqual(sheet.scalars["Neck"], 0.0)
        self.assertLess(max(map(abs, thickness())), 1e-9)
        sheet.scalars["Neck"] = 2.0
        beads = thickness()
        self.assertTrue(all(-2.0 - 1e-9 <= t <= 1e-9 for t in beads), "it pinches, it does not swell")
        self.assertGreater(max(beads) - min(beads), 1.5)
        turns = sum((b - a) * (c - b) < 0 for a, b, c in zip(beads, beads[1:], beads[2:]))
        self.assertGreater(turns, 8, "several beads over 4 m")

    def test_no_reflection_looks_into_the_water(self):
        # Seen flat over the sea the far side of a wave would mirror the sea bed: bright sand in the middle of the sea
        self.project()
        _, instances = self.build()
        ocean = instances["M_Ocean"]
        steep = {f"T_WaterRipple{b}_N": lambda u, v: (0.9, 0.3, 1.0, 1.0) for b in "LMS"}
        lifted = 0
        for angle in range(0, 360, 30):
            for vz in (0.02, 0.1, 0.3, 0.8):
                h = math.sqrt(1.0 - vz * vz)
                v = (h * math.cos(math.radians(angle)), h * math.sin(math.radians(angle)), vz)
                normals = []
                for lift in (0.05, 0.0):
                    ocean.scalars["ReflectLift"] = lift
                    n = self.evaluate(ocean, "MP_NORMAL", (31234.5, -48987.6, 0.0), 3.25, camera_vector=v, textures=steep)
                    self.assertAlmostEqual(sum(c * c for c in n), 1.0, places=9)
                    d = sum(a * b for a, b in zip(n, v))
                    self.assertGreater(d, 0.0, "it still faces the camera")
                    self.assertGreaterEqual(2.0 * d * n[2] - v[2], -1e-9, f"view {v}")
                    normals.append(n)
                lifted += abs(normals[0][2] - normals[1][2]) > 1e-4
        self.assertGreater(lifted, 0)

    def test_foam_stays_behind_when_the_crest_runs_on(self):
        self.project()
        _, instances = self.build()
        ocean = instances["M_Ocean"]
        sea = {"T_WaterShore": lambda u, v: (1.0, 1.0, 1.0, 0.0), "T_WaterFoam": lambda u, v: (1.0, 1.0, 1.0, 1.0),
               "T_WaveMask": lambda u, v: (1.0, 1.0, 1.0, 1.0)}
        best = max(((ref_eval(OCEAN_WAVES, 137.0 * i, -211.0 * i, 0.37 * i, 1.0)[6], 137.0 * i, -211.0 * i, 0.37 * i)
                    for i in range(500)))
        _, x, y, t = best

        def foam(after, trail):
            ocean.scalars["Trail"] = trail
            return self.evaluate(ocean, "MP_OPACITY", (x, y, 0.0), t + after, textures=sea)[0]
        age = self.materials.TRAIL_AGES[0]
        self.assertGreater(foam(0.0, 0.0), 0.1, "a whitecap")
        self.assertGreater(foam(age, 1.0), foam(age, 0.0), "what is left of it a moment later")
        self.assertEqual(foam(-3.0, 0.0), 0.0)

    # ------------------------------------------------------------------ gusts, rapids, smoke
    OPEN_SEA = {"T_WaterShore": lambda u, v: (1.0, 1.0, 1.0, 0.0), "T_WaterFoam": lambda u, v: (1.0, 1.0, 1.0, 1.0),
                "T_WaveMask": lambda u, v: (1.0, 1.0, 1.0, 1.0)}

    def sea_foam(self, ocean, place, gust, **textures):
        """Foam of the open sea at place = (x, y, t) where the gust noise reads `gust`."""
        x, y, t = place
        noise = dict(self.OPEN_SEA, T_WaterPatches=lambda u, v: (0.5, 0.5, gust, 1.0), **textures)
        return self.evaluate(ocean, "MP_OPACITY", (x, y, 0.0), t, textures=noise)[0]

    def test_whitecaps_gather_in_the_gusts(self):
        self.project()
        _, instances = self.build()
        ocean = instances["M_Ocean"]
        self.assertEqual(ocean.parent.parameters(self.unreal.MaterialExpressionScalarParameter)["Gusts"].prop("default_value"), 0.8)
        ref = ocean.scalars["FoldRef"]
        places = [(137.0 * i, -211.0 * i, 0.37 * i) for i in range(700)]
        crests = [p for p in places if 1.0 < ref_eval(OCEAN_WAVES, *p, 1.0)[6] / ref < 1.25][:12]
        self.assertGreaterEqual(len(crests), 8)
        for trail in (0.0, 1.0):                           # the crest itself, and with what it leaves behind
            ocean.scalars["Trail"] = trail
            for p in crests:
                calm, usual, gusty = (self.sea_foam(ocean, p, g) for g in (0.02, 0.5, 0.98))
                self.assertEqual(calm, 0.0, "bare sea between the gusts")
                self.assertGreater(gusty, 0.3)
                self.assertGreaterEqual(gusty, usual)
        # 0 switches them off, for the crest and for its trail
        ocean.scalars["Gusts"] = 0.0
        for p in crests:
            self.assertEqual(self.sea_foam(ocean, p, 0.02), self.sea_foam(ocean, p, 0.98))
        # a gust raises no foam on water without waves, however strong the palette makes it (more than the docs suggest)
        ocean.scalars["Gusts"] = 2.5
        for p in crests:
            self.assertEqual(self.sea_foam(ocean, p, 1.0, T_WaveMask=lambda u, v: (0.0, 0.0, 0.0, 1.0)), 0.0)

    @unittest.skipUnless((REAL_TEXTURES / "T_WaterPatches.png").exists(), "generated T_WaterPatches.png not present")
    def test_gusts_move_the_whitecaps_about_and_keep_their_number(self):
        try:
            from PIL import Image
        except ImportError:
            self.skipTest("needs Pillow")
        with Image.open(REAL_TEXTURES / "T_WaterPatches.png") as picture:
            noise = sorted(picture.convert("RGB").getchannel(2).tobytes())
        self.assertAlmostEqual(sum(noise) / len(noise) / 255.0, 0.5, delta=0.01, msg="build_water's 0.5 is this mean")
        levels = [noise[int(len(noise) * (i + 0.5) / 8)] / 255.0 for i in range(8)]     # equal shares of the sea
        self.project()
        _, instances = self.build()
        ocean = instances["M_Ocean"]
        rng = random.Random(3)
        places = [(rng.uniform(-1e5, 1e5), rng.uniform(-1e5, 1e5), rng.uniform(0.0, 600.0)) for _ in range(20000)]
        folds = sorted(ref_eval(OCEAN_WAVES, *p, 1.0)[6] for p in places[:5000])
        ocean.scalars.update(FoldRef=folds[4900], FoldRefTrail=folds[4900], CrestStart=0.98)    # as Tools/dai/water.py does
        places = places[:260]
        with_gusts = [sum(self.sea_foam(ocean, p, g) for p in places) / len(places) for g in levels]
        ocean.scalars["Gusts"] = 0.0
        without = sum(self.sea_foam(ocean, p, 0.5) for p in places) / len(places)
        self.assertGreater(without, 0.005)
        self.assertEqual(with_gusts, sorted(with_gusts))
        self.assertGreater(with_gusts[-1], 5.0 * max(with_gusts[0], 1e-3))
        self.assertTrue(0.6 < sum(with_gusts) / len(with_gusts) / without < 2.0, (with_gusts, without))

    def test_gusts_travel_with_the_wind(self):
        self.project()
        _, instances = self.build()

        def lookup(ocean, x, y, t):
            """Where the gust noise is read: the T_WaterPatches lookup that changes the least over the sea."""
            seen = []

            def noise(u, v):
                seen.append((u, v))
                return 0.5, 0.5, 0.5, 1.0
            self.evaluate(ocean, "MP_OPACITY", (x, y, 0.0), t, textures=dict(self.OPEN_SEA, T_WaterPatches=noise))
            return seen

        def velocity(ocean):
            at, east, south, later = (lookup(ocean, *p) for p in ((0, 0, 0), (1e4, 0, 0), (0, 1e4, 0), (0, 0, 10)))
            i = min(range(len(at)), key=lambda k: abs(east[k][0] - at[k][0]))
            du, dv = (east[i][0] - at[i][0]) / 1e4, (south[i][1] - at[i][1]) / 1e4
            self.assertTrue(20000.0 < 1.0 / du < 200000.0, "hundreds of metres wide")
            # the pattern stands still for someone who moves so that u and v stay the same
            return -(later[i][0] - at[i][0]) / 10.0 / du, -(later[i][1] - at[i][1]) / 10.0 / dv
        for mirrored in (False, True):
            if mirrored:
                self.materials.mirror_water_instances(SAMPLE_PALETTE, instances)
            vx, vy = velocity(instances["M_Ocean"])
            speed = math.hypot(vx, vy)
            self.assertTrue(200.0 < speed < 1000.0, f"{speed} cm/s")
            heading = math.radians(100.0)                  # the palette's: counter-clockwise from east; Unreal's Y points south
            along = vx * math.cos(heading) + vy * math.sin(heading) * (1.0 if mirrored else -1.0)
            self.assertGreater(along, 0.95 * speed)

    @unittest.skipUnless(REAL_PALETTE_JSON.exists(), "generated materials.json not present")
    def test_a_rapid_is_never_closed_white(self):
        self.project()
        masters, _ = self.build()
        for spec in (SAMPLE_PALETTE["M_River"], self.look_of("M_River")):
            river = self.materials.build_instances({"M_River": spec}, masters)["M_River"]

            def white(relief, rapid=1.0):                  # mid-stream; the relief's values are spread evenly over 0..1
                return self.evaluate(river, "MP_OPACITY", (0.0, 0.0, 1500.0), 2.0, uvs={0: (2.0, 30.0), 1: (rapid, 1.0)},
                                     textures={"T_WaterFoam": lambda u, v: (relief, 0.0, 0.0, 1.0)})[0]
            steps = [white(i / 20.0) for i in range(21)]
            self.assertEqual(steps, sorted(steps))
            self.assertEqual(max(steps[:6]), 0.0, "dark water in a quarter of it, in the wildest rapid")
            self.assertGreater(steps[-1], 0.5, "and white water in the rest")
            self.assertTrue(0.2 < sum(steps) / len(steps) < 0.6)
            self.assertLess(white(0.5), 0.6, "nor from far off, where the texture is down to its mean")
            self.assertLess(white(0.6, 0.6), white(0.6), "a tamer one has less")
            self.assertEqual(white(1.0, 0.0), 0.0)

    def smoke(self):
        """M_DA_Smoke as the full build makes it, with the real parameter collection."""
        self.project()
        return self.once(self.build_smoke)

    def build_smoke(self):
        m = self.materials
        self.addCleanup(m.COMPILE_ERRORS.clear)
        with mock.patch.object(m, "build_instances", lambda *a, **k: {}):
            mpc, masters, _ = m.build_all(SAMPLE_PALETTE)
        self.assertNotIn("M_DA_Smoke", m.COMPILE_ERRORS)
        self.assertIn("M_DA_Smoke", masters)
        return masters["M_DA_Smoke"], mpc

    def puff(self, smoke, facing, noise, density=1.0, position=(100.0, 200.0, 300.0), time=0.0):
        """Opacity where the surface of a puff is turned `facing` (1 = its middle .. 0 = its outline) to the camera."""
        read = noise if callable(noise) else lambda u, v: (noise, noise, noise, 1.0)
        return self.evaluate(smoke, "MP_OPACITY", position, time, camera_vector=(0.6, 0.0, 0.8), custom_data=(density,),
                             vertex_normal=(0.6 * facing - 0.8 * math.sqrt(1.0 - facing ** 2), 0.0,
                                            0.8 * facing + 0.6 * math.sqrt(1.0 - facing ** 2)),
                             textures={"T_Noise": read})[0]

    def test_a_puff_of_smoke_has_no_outline(self):
        smoke, _ = self.smoke()
        for noise in (i / 20.0 for i in range(21)):
            self.assertAlmostEqual(self.puff(smoke, 0.0, noise), 0.0, places=9, msg=f"noise {noise}")
            self.assertLess(self.puff(smoke, 0.1, noise), 0.02, f"noise {noise}")
            self.assertEqual(self.puff(smoke, -0.5, noise), 0.0, "nothing of its far side")
            line = [self.puff(smoke, f / 10.0, noise) for f in range(11)]
            self.assertEqual(line, sorted(line), "densest in the middle")
            self.assertLessEqual(line[-1], 1.0)
        self.assertGreater(self.puff(smoke, 1.0, 0.52), 0.9)
        self.assertGreater(self.puff(smoke, 0.7, 0.7), 1.5 * self.puff(smoke, 0.7, 0.35), "the noise frays it")
        self.assertAlmostEqual(self.puff(smoke, 1.0, 0.52, 0.3), 0.3 * self.puff(smoke, 1.0, 0.52), places=9)

    def test_smoke_curls_upwards(self):
        smoke, _ = self.smoke()

        def wavy(u, v):
            value = 0.5 + 0.2 * math.sin(TWO_PI * v)
            return value, value, value, 1.0
        start = self.puff(smoke, 0.7, wavy, position=(0.0, 0.0, 300.0))
        rises = [w for w in (-50.0, -25.0, 0.0, 25.0, 50.0)
                 if abs(self.puff(smoke, 0.7, wavy, position=(0.0, 0.0, 300.0 + 4.0 * w), time=4.0) - start) < 1e-9]
        self.assertEqual(rises, [25.0], "cm/s the pattern climbs")

    def test_smoke_does_not_glow_at_night(self):
        smoke, mpc = self.smoke()

        def glow(night):
            for q in mpc.props["scalar_parameters"]:
                if str(q.get_editor_property("parameter_name")) == "NightFactor":
                    q.set_editor_property("default_value", night)
            return self.evaluate(smoke, "MP_EMISSIVE_COLOR", (0.0, 0.0, 0.0), 0.0)
        day, dusk, night = glow(0.0), glow(0.5), glow(1.0)
        for a, b, c in zip(day, dusk, night):
            self.assertGreater(a, b)
            self.assertGreater(b, c)
            self.assertTrue(0.0 <= c < 0.1 * a)

    def test_the_displacement_knows_nothing_of_the_camera(self):
        # PixelDepth and the camera vector exist per pixel only; the vertex shader and the floating things on the
        # CPU must see the same surface from everywhere.
        self.project()
        masters, _ = self.build()
        mat = masters["M_DA_Water"]
        todo, seen = [mat.outputs[self.unreal.MaterialProperty.MP_WORLD_POSITION_OFFSET][0]], set()
        while todo:
            node = todo.pop()
            if id(node) not in seen:
                seen.add(id(node))
                self.assertNotIn(type(node).__name__, ("MaterialExpressionPixelDepth", "MaterialExpressionCameraVectorWS",
                                                       "MaterialExpressionTextureSampleParameter2D"))
                todo += [src for src, _out in node.inputs.values()]

    def test_breakers_have_the_height_their_shading_shows(self):
        self.project()
        _, instances = self.build()
        ocean = instances["M_Ocean"]
        wide = 1.0 / 40.0                                             # T_WaterShore.G: 1 in 40 m
        def sea(stand, away=lambda x: x / 100.0 * wide):              # the shore lies west, at x = 0
            lo, size = ISLAND_MIN, -2.0 * ISLAND_MIN
            shore = lambda u, v: (0.2, min(max(away(lo + u * size), 0.0), 1.0), 1.0, 0.0)       # noqa: E731
            flat = lambda u, v: (0.5, 0.5, 1.0, 1.0)                  # noqa: E731
            return {"T_WaterShore": shore, "T_WaveMask": lambda u, v: (0.0, 1.0, stand, 1.0), "T_WaterNormal": flat,
                    "T_WaterDetailN": flat, "T_WaterRippleM_N": flat, "T_Ripples": flat,
                    "T_WaterPatches": lambda u, v: (0.5, 0.5, 0.5, 1.0)}
        def lift(x, stand=1.0, t=3.0):
            return self.evaluate(ocean, "MP_WORLD_POSITION_OFFSET", (x, 700.0, 0.0), t, textures=sea(stand))
        spots = [25.0 * k for k in range(1, 104)]
        up = [lift(x)[2] for x in spots]
        self.assertGreater(max(up), 35.0, "cm: seen from the beach")
        self.assertLess(max(up), 90.0)
        self.assertGreaterEqual(min(up), -1e-6, "the trough is the level of the sea")
        self.assertLess(lift(10.0)[2], 1.5, "nothing is left of them at the sand")
        self.assertEqual(max(abs(c) for x in spots for c in lift(x, 0.0)), 0.0, "and none where the mesh is coarse")
        self.assertGreater(-min(lift(x)[0] for x in spots), 10.0, "the crest leans to the beach")
        # the slope of that height is the slope in the normal (away from the ends, where the wave also grows)
        seen = 0
        for k in range(120):
            x, t = 900.0, 0.25 * k
            n = self.evaluate(ocean, "MP_NORMAL", (x, 700.0, 0.0), t, textures=sea(1.0))
            slope, true = -n[0] / n[2], (lift(x + 1.0, t=t)[2] - lift(x - 1.0, t=t)[2]) / 2.0
            self.assertAlmostEqual(slope, true, delta=0.12, msg=f"{t} s")
            seen = max(seen, abs(true))
        self.assertGreater(seen, 0.4, "a breaker passed")

    def test_the_upscaler_is_told_how_the_water_moves(self):
        self.project()
        masters, _ = self.build()
        for name in ("M_DA_Water", "M_DA_River", "M_DA_PoolWater"):
            kinds = [type(e).__name__ for e in masters[name].expressions]
            self.assertEqual(sum(k.endswith("TemporalResponsivenessOutput") for k in kinds), 1, name)
            self.assertEqual(sum(k.endswith("MotionVectorWorldOffsetOutput") for k in kinds), name != "M_DA_PoolWater", name)
        ini = (REPO / "DuelAcademyIsland" / "Config" / "DefaultEngine.ini").read_text(encoding="utf-8")
        for line in ("r.Velocity.PixelShaderMotionVectorWorldOffset.Supported=1", "r.Velocity.TemporalResponsiveness.Supported=1"):
            self.assertIn(line, ini)

    def test_a_river_reports_the_way_its_foam_runs(self):
        # the point the vector leads to showed, one picture ago, the foam that is here now
        self.project()
        _, instances = self.build()
        river = instances["M_River"]
        seen = []

        def foam(u, v):
            seen.append((u, v))
            return (0.5, 0.5, 0.5, 1.0)
        mat = river.parent
        mat.outputs["moved"] = next(e for e in mat.expressions if type(e).__name__.endswith("MotionVectorWorldOffsetOutput")).inputs["Input"]
        try:
            x, y, dt = 400.0, 300.0, 1.0 / 30.0
            at = dict(tangents=((1.0, 0.0, 0.0), (0.0, 1.0, 0.0)))
            back = self.evaluate_named(river, "moved", (x, y, 1500.0), 2.0, delta_time=dt, **at)
        finally:
            del mat.outputs["moved"]
        self.assertAlmostEqual(back[1], SAMPLE_PALETTE["M_River"]["flow"] * 100.0 * dt, places=4)
        self.assertAlmostEqual(back[0], 0.0, places=6)
        for t, uv in ((2.0, (4.0, 3.0)), (2.0 - dt, (4.0 + back[0] / 100.0, 3.0 + back[1] / 100.0))):
            seen.append(None)
            self.evaluate(river, "MP_OPACITY", (x, y, 1500.0), t, uvs={0: uv, 1: (0.8, 1.0)}, textures={"T_WaterFoam": foam}, **at)
        first, second = "".join("|" if q is None else "." for q in seen).split("|")[1:]
        self.assertEqual(len(first), len(second))
        n = len(first)
        here, before = seen[-2 * n - 1:-n - 1], seen[-n:]
        own = [(a, b) for a, b in zip(here, before) if math.dist(a, b) < 0.01]
        self.assertGreaterEqual(len(own), 2, "both layers of the river's foam keep their place in the picture")

    def test_drops_of_a_rapid_fly_downstream_and_come_down_again(self):
        self.project()
        _, instances = self.build()
        spray, eye = instances["M_RapidSpray"], (-1500.0, 700.0, 170.0)

        def middle(t, luck, way=0.25):                          # a quarter of a turn: the current runs towards +y
            a, b = (self.evaluate(spray, "MP_WORLD_POSITION_OFFSET", (900.0, 700.0, 3.0), t, camera_position=eye,
                                  uvs={0: c, 1: (way, luck)}) for c in ((0.0, 0.5), (1.0, 0.5)))
            return [(p + q) / 2.0 for p, q in zip(a, b)], math.dist(a, b)
        high, thrown = 0.0, 0
        for luck in (0.1, 0.35, 0.6, 0.85):
            for k in range(60):
                at, wide = middle(0.05 * k, luck)
                self.assertAlmostEqual(at[0], 0.0, delta=0.01)
                self.assertGreaterEqual(at[1], -0.01, "never upstream")
                self.assertGreaterEqual(at[2], -0.01, "never into the water")
                high, thrown = max(high, at[2]), thrown + (wide > 1.0)
        self.assertTrue(15.0 < high < 45.0, high)
        self.assertTrue(60 < thrown < 200, f"now and then, not always: {thrown} of 240")

    def test_a_stone_is_wet_up_to_a_hand_above_the_water(self):
        self.project()
        wet = self.build()[0]["M_DA_WetStone"]

        def dark(above, uv=(0.5, 0.5)):
            return self.evaluate(wet, "MP_OPACITY", (900.0, 700.0, 500.0 + above), 0.0, object_position=(900.0, 700.0, 500.0),
                                 uvs={0: uv}, textures={"T_WaterPatches": lambda u, v: (0.5, 0.5, 0.5, 1.0)})[0]
        self.assertGreater(dark(-60.0), 0.5)
        self.assertGreater(dark(10.0), 0.5)
        self.assertEqual(dark(45.0), 0.0)
        self.assertEqual(dark(10.0, (1.0, 0.5)), 0.0, "the ground round it shows no square")

    def test_the_falls_soak_the_bank_metres_high_and_it_dries_out_gradually(self):
        self.project()
        wet = self.build()[0]["M_DA_WetFalls"]

        def dark(above):
            return self.evaluate(wet, "MP_OPACITY", (900.0, 700.0, 500.0 + above), 0.0, object_position=(900.0, 700.0, 500.0),
                                 uvs={0: (0.5, 0.5)}, textures={"T_WaterPatches": lambda u, v: (0.5, 0.5, 0.5, 1.0)})[0]
        self.assertGreater(dark(100.0), 0.5)
        self.assertTrue(0.0 < dark(400.0) < dark(100.0))
        self.assertEqual(dark(900.0), 0.0)
        self.assertEqual(dark(-60.0), 0.0, "the stones in the pool are not wetted twice")

    def test_spray_flies_only_while_a_crest_passes(self):
        self.project()
        _, instances = self.build()
        spray, ocean = instances["M_SurfSpray"], instances["M_Ocean"]
        lo, size = ISLAND_MIN, -2.0 * ISLAND_MIN
        def sea(stand):
            return {"T_WaterShore": lambda u, v: (0.2, min(max((lo + u * size) / 4000.0, 0.0), 1.0), 1.0, 0.0),
                    "T_WaveMask": lambda u, v: (0.0, 1.0, stand, 1.0),
                    "T_WaterPatches": lambda u, v: (0.5, 0.5, 0.5, 1.0)}
        at, eye = (900.0, 700.0, 3.0), (-1500.0, 700.0, 170.0)
        def corner(u, v, t, stand=1.0):
            return self.evaluate(spray, "MP_WORLD_POSITION_OFFSET", at, t, textures=sea(stand), camera_position=eye,
                                 uvs={0: (u, v), 1: (0.3, 0.6)})
        times = [0.1 * k for k in range(84)]                            # a whole wave at 0.12 per second
        def wide(t, **kw):
            return math.dist(corner(0.0, 0.5, t, **kw), corner(1.0, 0.5, t, **kw))
        flying = [t for t in times if wide(t) > 1.0]
        self.assertTrue(5 < len(flying) < 25, len(flying))
        self.assertGreater(max(wide(t) for t in times), 40.0)
        self.assertEqual(max(wide(t, stand=0.0) for t in times), 0.0, "none where no breaker stands")
        # it starts from the crest: that is where the sea itself stands highest just then
        level = {t: self.evaluate(ocean, "MP_WORLD_POSITION_OFFSET", (900.0, 700.0, 0.0), t, textures=sea(1.0))[2] for t in times}
        top = max(level, key=level.get)
        gap = min(abs((t - top + 1 / 0.24) % (1 / 0.12) - 1 / 0.24) for t in flying)
        self.assertLess(gap, 0.5)
        self.assertGreater(max(corner(0.5, 0.5, t)[2] for t in flying), 0.6 * level[top])

    def test_texture_lookups_stay_within_reason(self):
        self.project()
        masters, _ = self.build()
        for name, limit in (("M_DA_Water", 27), ("M_DA_River", 29),        # (5 of the water's in the vertex shader; 2 of the river's for the light on its foam)
                             ("M_DA_PoolWater", 10)):
            lookups = [e for e in masters[name].expressions if type(e).__name__.startswith("MaterialExpressionTextureSample")]
            self.assertLessEqual(len(lookups), limit, name)
            for e in lookups:                      # shared samplers: 16 textures are not the limit
                self.assertIn("WORLD_GROUP_SETTINGS", str(e.props.get("sampler_source")), name)

    def test_breakers_stand_on_an_open_coast_only(self):
        self.project()
        _, instances = self.build()
        ocean = instances["M_Ocean"]
        ocean.scalars.update(Crest=0.0, WaveAmount=0.0, ReflectLift=0.0, ShoreReach=0.65, ShoreBands=3.0)
        for band in self.materials.RIPPLE_DEFAULTS:
            ocean.scalars[f"Ripple{band}"] = 0.0

        def look(prop, metres, openness, clock=0.0):
            # a coast in the west: the distance from it grows with u, 307.2 m over a tenth of the island's map
            per_u = 3072.0 / 40.0
            shore = lambda u, v: (0.5, metres / 40.0 + (u - 0.5) * per_u, 1.0, 0.0)     # noqa: E731
            return self.evaluate(ocean, prop, (0.0, 0.0, 0.0), clock / ocean.scalars["ShoreSpeed"], textures={
                "T_WaterShore": shore, "T_WaterFoam": lambda u, v: (0.75, 0.75, 0.5, 1.0),
                "T_WaterPatches": lambda u, v: (0.5, 0.5, 0.5, 1.0), "T_WaveMask": lambda u, v: (0.0, openness, openness, 1.0)})
        spots = [2.0 + 0.25 * i for i in range(100)]
        tilt = [look("MP_NORMAL", d, 1.0)[0] for d in spots]
        self.assertLess(min(tilt), -0.2, "the steep face looks towards the beach")
        self.assertGreater(max(tilt), 0.03, "the long back looks out to sea")
        self.assertTrue(all(abs(look("MP_NORMAL", d, 0.0)[0]) < 1e-9 for d in spots), "a cove has none")
        self.assertAlmostEqual(look("MP_NORMAL", 30.0, 1.0)[0], 0.0, places=9)
        surf, cove = (sum(look("MP_OPACITY", d, o)[0] for d in spots) for o in (1.0, 0.0))
        self.assertGreater(surf, 2.0 * cove)

    @unittest.skipUnless((REAL_TEXTURES / "T_WaterPatches.png").exists(), "generated T_WaterPatches.png not present")
    def test_what_varies_slowly_reads_a_smooth_picture(self):
        # T_Noise changes from texel to texel: read as "patches of 30 m" it tore every breaker into flecks of a metre
        try:
            from PIL import Image
        except ImportError:
            self.skipTest("needs Pillow")
        with Image.open(REAL_TEXTURES / "T_WaterPatches.png") as picture:
            size, pixels = picture.size[0], [c.tobytes() for c in picture.convert("RGB").split()]
        for channel in pixels:
            step = max(abs(channel[y * size + (x + 1) % size] - channel[y * size + x])
                       for y in range(0, size, 7) for x in range(size))
            self.assertLess(step / 255.0, 0.06)
        self.project()
        masters, _ = self.build()
        for name in ("M_DA_Water", "M_DA_River"):
            read = {e.props["texture"].name for e in masters[name].expressions if e.props.get("texture")}
            self.assertIn("T_WaterPatches", read)
            self.assertNotIn("T_Noise", read)

    def test_the_falls_stand_in_a_mirrored_level_too(self):
        self.project()
        layout = self.data / "layout.json"
        layout.write_text(json.dumps({"specials": [{"kind": "waterfall", "loc": [30000.0, -88000.0, 3000.0], "yaw": 150.0,
                                                    "props": {"lip": [32000.0, -89000.0, 6500.0], "height": 3500.0}}]}), encoding="utf-8")
        _, instances = self.build()

        def seen(mirror):
            side = -1.0 if mirror else 1.0
            fall = instances["M_Waterfall"].vectors["Across"].rgba()
            lateral = (31000.0 * fall[0] - side * 88500.0 * fall[1]) * 0.01 - fall[2]
            foam = self.evaluate(instances["M_LakeWater"], "MP_OPACITY", (30100.0, -side * 88000.0, 3000.0), 1.0)[0]
            return lateral, foam
        plain = seen(False)
        self.assertGreater(plain[1], 0.3, "white water where the falls come down")
        self.materials.mirror_water_instances(SAMPLE_PALETTE, instances)
        for a, b in zip(plain, seen(True)):
            self.assertAlmostEqual(a, b, places=6)

    def test_the_threads_of_the_falls_do_not_cross(self):
        self.project()
        masters, _ = self.build()
        fall = masters["M_DA_Waterfall"]
        seen = {}
        for normal in ((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.6, 0.7, 0.39)):
            spots = []

            def threads(u, v):
                spots.append((round(u, 9), round(v, 9)))
                return 0.5, 0.5, 0.5, 1.0
            self.evaluate(fall, "MP_BASE_COLOR", (120.0, -340.0, 4000.0), 1.5, vertex_normal=normal,
                          textures={"T_WaterStreaks": threads})
            seen[normal] = sorted(set(spots))
        self.assertEqual(len({tuple(v) for v in seen.values()}), 1, "whichever way the sheet leans")

    def test_the_sea_bed_is_pale_sand_and_the_wet_edge_keeps_to_its_height(self):
        self.project()
        _, instances = self.build()
        terrain = instances["M_Terrain"]
        sand = (0.78, 0.53, 0.38, 1.0)

        def ground(prop, metres_under, patch=0.5, z=-30.0):
            b = 0.5 + metres_under / 2.5                 # T_WaterShore.B, see SHORE_GROUND_M
            return self.evaluate(terrain, prop, (0.0, 0.0, z), 0.0, uvs={0: (0.5, 0.5)}, textures={
                "T_WaterShore": lambda u, v: (0.05, 0.0, b, 1.0), "T_WaveMask": lambda u, v: (0.0, 0.0, 0.0, 1.0),
                "T_TerrainColor": lambda u, v: sand, "T_Caustics": lambda u, v: (0.25, 0.25, 0.25, 1.0),
                "T_WaterPatches": lambda u, v: (patch, patch, patch, 1.0)})

        bed, damp = ground("MP_BASE_COLOR", 0.4), ground("MP_BASE_COLOR", -0.05, z=5.0)
        light = lambda c: 0.3 * c[0] + 0.6 * c[1] + 0.1 * c[2]           # noqa: E731
        self.assertGreater(light(bed), 1.15 * light(damp), "the bed is paler than damp sand")
        self.assertLess(bed[0] / bed[2], 0.85 * sand[0] / sand[2], "and less orange than the beach: brown shallows")

        def edge(patch):                                 # height above the water, cm, at which the ground is half dry
            rough = [ground("MP_ROUGHNESS", -h / 100.0, patch, z=float(h))[0] for h in range(0, 60)]
            middle = (rough[0] + rough[-1]) / 2
            return next(h for h, r in enumerate(rough) if r > middle)
        self.assertLess(abs(edge(1.0) - edge(0.0)), 8, "cm of height; on a flat beach that is metres of sand")

    def test_the_ground_mirrors_what_the_engine_fades_from_the_waterline(self):
        self.project()
        _, instances = self.build()

        def gloss(cm_under, z=3000.0):
            uvs, textures = {0: (0.5, 0.5)}, {"T_WaterShore": lambda u, v: (0.0, 0.0, 0.5 + cm_under / 250.0, 1.0),
                                              "T_WaveMask": lambda u, v: (0.0, 0.0, 0.0, 1.0)}
            return [self.evaluate(instances["M_Terrain"], p, (0.0, 0.0, z), 0.0, uvs=uvs, textures=textures)[0]
                    for p in ("MP_ROUGHNESS", "MP_SPECULAR")]
        rough, specular = gloss(4.0)
        self.assertLess(rough, 0.35)
        self.assertGreater(specular, 0.2)
        rough, specular = gloss(80.0)                         # there the water has its own reflection
        self.assertGreater(rough, 0.95)
        self.assertLess(specular, 0.05)
        self.assertGreater(gloss(-3.0)[0], 0.35, "nothing above the water")
        self.assertGreater(gloss(4.0, 1500.0)[0], 0.35, "nor along a river: a pale line up the bank")

    def test_wet_sand_reaches_past_the_foam(self):
        self.project()
        _, instances = self.build()
        terrain = instances["M_Terrain"]
        top = 1.0 - terrain.scalars.get("SwashReach", 0.75)

        def rough(wet):
            return self.evaluate(terrain, "MP_ROUGHNESS", (0.0, 0.0, 30.0), 0.25 / terrain.scalars["ShoreSpeed"], uvs={0: (0.5, 0.5)},
                                 textures={"T_WaterShore": lambda u, v: (0.0, 0.0, 0.1, wet), "T_WaveMask": lambda u, v: (0.0, 1.0, 0.0, 1.0),
                                           "T_WaterFoam": lambda u, v: (0.5, 0.0, 0.5, 1.0)})[0]
        just_past, higher, dry = rough(top - 0.03), rough(top - 0.12), rough(0.0)
        self.assertLess(just_past, 0.25, "wet sand in front of the foam")
        self.assertLess(just_past, higher, "it dries out over its last stretch, without an edge")
        self.assertLess(higher, dry)
        self.assertGreater(dry, 0.35)

    def test_a_river_bank_is_dark_as_high_as_its_waves_lap(self):
        self.project()
        _, instances = self.build()

        def bank(prop, above):                            # cm above the water, 15 m above the sea
            return self.evaluate(instances["M_Terrain"], prop, (0.0, 0.0, 1500.0), 0.0, uvs={0: (0.5, 0.5)}, textures={
                "T_WaterShore": lambda u, v: (0.0, 0.0, 0.5 - above / 250.0, 1.0),
                "T_WaveMask": lambda u, v: (0.0, 0.0, 0.0, 1.0)})
        for h in (3.0, 28.0):
            self.assertGreater(bank("MP_ROUGHNESS", h)[0], 0.35, "a damp bank is no puddle: a pale streak of sky")
            self.assertLess(sum(bank("MP_BASE_COLOR", h)), 0.75 * sum(bank("MP_BASE_COLOR", 60.0)))

    def test_the_upscaler_takes_the_shallow_bed_and_foam_for_still(self):
        self.project()
        _, instances = self.build()
        ocean = instances["M_Ocean"]
        mat = ocean.parent
        mat.outputs["moved"] = next(e for e in mat.expressions if type(e).__name__.endswith("MotionVectorWorldOffsetOutput")).inputs["Input"]

        def run(depth_m):
            textures = dict(FLAT_TEXTURES, T_WaterShore=lambda u, v: (depth_m / 8.0, 0.0, 1.0, 1.0),
                            T_WaterFoam=lambda u, v: (0.0, 0.0, 0.0, 1.0), T_WaveMask=lambda u, v: (0.0, 0.0, 0.0, 1.0))
            back = self.unreal.evaluate(ocean, "moved", world_position=(31234.5, -48987.6, 0.0), time=3.25, textures=textures,
                                        packed_normals=True)
            return math.hypot(back[0], back[1])
        try:
            self.assertEqual(run(1.5), 0.0)
            self.assertGreater(run(7.0), 0.5)
        finally:
            del mat.outputs["moved"]

    def test_the_wash_runs_up_an_open_beach_and_nowhere_else(self):
        self.project()
        _, instances = self.build()
        terrain = instances["M_Terrain"]
        frothy = lambda u, v: (1.0, 1.0, 1.0, 1.0)         # noqa: E731

        def height(wet):
            return 0.5 - (1.0 - wet) * 0.4             # up a gentle beach: 1 m above the water where the run-up ends

        def ground(prop, wet, clock, open_coast=1.0, z=30.0, under=0.0):
            t = clock / terrain.scalars["ShoreSpeed"]
            return self.evaluate(terrain, prop, (0.0, 0.0, z), t, uvs={0: (0.5, 0.5)}, textures={
                "T_WaterShore": lambda u, v: (0.0, 0.0, height(wet) if not under else 1.0, wet), "T_WaveMask": lambda u, v: (0.0, open_coast, 0.0, 1.0),
                "T_WaterFoam": frothy if prop == "MP_BASE_COLOR" else (lambda u, v: (0.5, 0.0, 0.5, 1.0))})
        up, down = 0.25, 0.75
        self.assertLess(ground("MP_ROUGHNESS", 0.6, up)[0], ground("MP_ROUGHNESS", 0.6, down)[0] - 0.05, "a film of water")
        dry = ground("MP_ROUGHNESS", 0.0, down)[0]
        self.assertLess(ground("MP_ROUGHNESS", 0.6, down)[0], dry - 0.2, "the sand it left is still damp")
        band = [ground("MP_ROUGHNESS", w / 50.0, down, open_coast=0.0)[0] for w in range(51)]
        self.assertEqual(band, sorted(band, reverse=True))
        between = [r for r in band if band[-1] + 0.02 < r < dry - 0.02]
        self.assertLessEqual(len(between), 6, "wet sand ends at an edge, it does not fade up the beach")
        for kw in (dict(open_coast=0.0), dict(z=3000.0), dict(under=1.0)):
            self.assertEqual(ground("MP_ROUGHNESS", 0.6, up, **kw), ground("MP_ROUGHNESS", 0.6, down, **kw), str(kw))
        self.assertEqual(ground("MP_ROUGHNESS", 0.0, up), ground("MP_ROUGHNESS", 0.0, down), "it does not come this far")
        # foam along its edge: somewhere on the way up the sand turns white
        whitest = max(min(ground("MP_BASE_COLOR", w / 40.0, up)) for w in range(41))
        self.assertGreater(whitest, 0.6)
        # the same clock as the foam on the water
        self.assertEqual(terrain.scalars["ShoreSpeed"], instances["M_Ocean"].scalars["ShoreSpeed"])

    def test_pool_caustics_only_by_day_and_on_level_water(self):
        self.project()
        _, instances = self.build()
        pool = instances["M_FountainWater"]
        bright = {"T_Caustics": lambda u, v: (1.0, 1.0, 1.0, 1.0)}
        dark = {"T_Caustics": lambda u, v: (0.0, 0.0, 0.0, 1.0)}
        pin = "Color Scale Behind Water"
        self.assertGreater(self.slw_pin(pool, pin, textures=bright)[0], 1.5)
        self.assertLess(self.slw_pin(pool, pin, textures=dark)[0], 0.9)
        self.assertEqual(self.slw_pin(pool, pin, textures=bright, vertex_normal=(1.0, 0.0, 0.0))[0], 1.0)
        for q in self.unreal.ASSETS[f"{load_editor_module('common').MAT_DIR}/MPC_DuelAcademy"].props["scalar_parameters"]:
            if str(q.get_editor_property("parameter_name")) == "NightFactor":
                q.set_editor_property("default_value", 1.0)
        self.assertEqual(self.slw_pin(pool, pin, textures=bright)[0], 1.0)

    def test_mirrored_ripples_and_river_ends(self):
        self.project()
        _, instances = self.build()
        before = {n: instances[n].vectors[p].rgba() for n, p in (("M_Ocean", "RippleLA"), ("M_River", "SeaRippleLA"))}
        self.materials.mirror_water_instances(SAMPLE_PALETTE, instances)
        self.assertCleanBuild()
        for (n, p) in (("M_Ocean", "RippleLA"), ("M_River", "SeaRippleLA")):
            got, was = instances[n].vectors[p].rgba(), before[n]
            self.assertEqual(got, (was[0], -was[1], was[2], was[3]), n)

    def test_every_water_key_of_the_palette_reaches_a_parameter(self):
        # A misspelt key would be ignored without a word, and the lead would tune a number nobody reads.
        sys.path.insert(0, str(REPO / "Tools"))
        try:
            from dai import palette
        finally:
            sys.path.pop(0)
        m = self.materials
        shared = {"kind", "color", "color_linear", "rough", "detail", "metallic", "tiling", "strength", "opacity"}
        body = {"scatter", "absorb", "turbidity"}

        def keys(table):
            return {row[0] for row in table}
        known = {"water": body | keys(m.OPEN_LOOK) | keys(m.WATER_PARAMS) | {"waves", "mask", "shore", "ripples", "wind", "foam_color",
                                                                             "ripple_fan", "ripple_size"},
                 "pool": body | keys(m.POOL_PARAMS), "river": body | keys(m.RIVER_PARAMS) | {"foam_color"},
                 "flow": keys(m.FLOW_PARAMS), "waterfall": keys(m.FLOW_PARAMS), "terrain": keys(m.TERRAIN_PARAMS)}
        for name, spec in palette.MATERIALS.items():
            if spec["kind"] in known:
                self.assertLessEqual(set(spec), shared | known[spec["kind"]], name)

    def test_every_look_parameter_of_the_water_has_a_palette_key(self):
        # ... and the other way round: a parameter without a key can be tuned on the instance, but not kept
        self.project()
        masters, _ = self.build()
        m = self.materials
        derived = {"ScatterColor", "Absorption", "FoamColor", "MaskAmount", "ShoreAmount", "MirrorY", "FoldRef",
                   "FoldRefTrail", "WaveFadeStart", "WaveFadeEnd", "BankFlip", "Plunge"}      # colour keys, water.json, the level
        derived |= {f"Wave{i}{c}" for i in range(1, m.WAVE_SLOTS + 1) for c in "ABC"}
        ripples = {f"Ripple{band}" for band in m.RIPPLE_DEFAULTS} | set(m.RIPPLE_VECTORS)
        shared = {row[1] for row in m.OPEN_LOOK} | ripples
        ends = {body + p for body in ("Lake", "Sea") for p in shared | {"Scatter", "Absorption", "FoamColor"}} | {"LakeLevel", "SeaSurfHeight"}
        keyed = {"M_DA_Water": shared | {row[1] for row in m.WATER_PARAMS}, "M_DA_PoolWater": {row[1] for row in m.POOL_PARAMS},
                 "M_DA_River": {row[1] for row in m.RIVER_PARAMS} | ends}
        for name, known in keyed.items():
            have = {str(e.props["parameter_name"]) for e in masters[name].expressions
                    if type(e).__name__.endswith(("ScalarParameter", "VectorParameter"))}
            self.assertEqual(have - known - derived, set(), name)
            self.assertEqual(known - have, set(), name)

    def test_the_foam_keeps_its_colour_where_a_river_meets_the_sea(self):
        self.project()
        m = self.materials
        palette = dict(SAMPLE_PALETTE, M_Ocean=dict(SAMPLE_PALETTE["M_Ocean"], foam_color=(0.7, 0.8, 0.9)))
        _masters, instances = m.build_water_only(palette)
        for got, want in ((instances["M_Ocean"].vectors["FoamColor"], (0.7, 0.8, 0.9)),
                          (instances["M_River"].vectors["SeaFoamColor"], (0.7, 0.8, 0.9)),
                          (instances["M_River"].vectors["LakeFoamColor"], m.FOAM_COLOR)):
            self.assertEqual(got.rgba()[:3], want)
        mouth = self.evaluate(instances["M_River"], "MP_BASE_COLOR", (0.0, 0.0, -1.0), 0.0, uvs={0: (0.5, 0.5), 1: (0.0, 0.0)})
        shade = mouth[0] / 0.7                             # thin foam is darker, but of the same hue
        self.assertTrue(0.5 < shade < 1.01)
        for got, want in zip(mouth, (0.7, 0.8, 0.9)):
            self.assertAlmostEqual(got / shade, want, places=6)

    # ------------------------------------------------------------------ rebuilding a part
    def test_the_parameter_collection_is_not_written_twice(self):
        # its parameters get new ids when they are written, and every material on disk still holds the old ones
        self.project()
        m = self.materials
        first = m.build_mpc()
        kept = first.props["scalar_parameters"]
        self.assertIs(m.build_mpc(), first)
        self.assertIs(first.props["scalar_parameters"], kept)
        first.props["scalar_parameters"] = kept[:1]                  # an older collection is brought up to date
        self.assertEqual(len(m.build_mpc().props["scalar_parameters"]), len(m.MPC_SCALARS))

    def test_a_full_build_renews_the_collections_file_and_a_water_build_does_not(self):
        # Tools/build_freshness.py reads the materials' age off that file. Kept as it is, the collection is not dirty,
        # so only a forced save writes it.
        self.project()
        m = self.materials
        m.build_mpc()                                                # it exists from an earlier build
        forced = []

        def save(asset, only_if_is_dirty=True):
            if not only_if_is_dirty:
                forced.append(asset)
            return True
        with mock.patch.object(self.unreal.EditorAssetLibrary, "save_loaded_asset", save), \
                mock.patch.object(m, "build_instances", lambda *a, **k: {}):
            m.build_water_only(SAMPLE_PALETTE)
            self.assertEqual(forced, [])
            mpc, _masters, _instances = m.build_all(SAMPLE_PALETTE)
        self.addCleanup(m.COMPILE_ERRORS.clear)
        self.assertEqual(forced, [mpc])

    def test_a_material_that_does_not_compile_is_an_error(self):
        self.project()
        m = self.materials
        self.addCleanup(m.COMPILE_ERRORS.clear)
        g = m.Graph("M_DA_Broken")
        g.out(g.node(self.unreal.MaterialExpressionSaturate), self.unreal.MaterialProperty.MP_ROUGHNESS)
        g.finish()
        self.assertIn("M_DA_Broken", m.COMPILE_ERRORS)
        self.assertTrue(any("M_DA_Broken" in line for line in self.unreal.LOG["error"]))

    def test_the_partial_rebuild_covers_all_of_the_water(self):
        self.project()
        m = self.materials
        palette = dict(SAMPLE_PALETTE, M_Wood={"kind": "opaque", "color_linear": [0.2, 0.1, 0.05]})
        masters, instances = m.build_water_only(palette)
        self.assertCleanBuild()
        self.assertEqual(set(masters), {name for name, _ in m.WATER_MASTERS})
        self.assertEqual(set(instances), set(SAMPLE_PALETTE), "and nothing else")
        self.assertLessEqual({m.KIND_PARENT[k] for k in m.WATER_KINDS}, set(masters))
        # a value taken out of the palette leaves the instance as well
        instances["M_HotWater"].scalars["PoolCaustics"] = 9.0
        again = m.build_instances(SAMPLE_PALETTE, masters, only=("pool",))
        self.assertNotIn("PoolCaustics", again["M_HotWater"].scalars)

    def run_rebuild_script(self):
        """Content/Python/rebuild_water_cli.py as the editor runs it, with the texture import left out."""
        import runpy
        names = {k: sys.modules.get(k) for k in ("unreal", "duel_academy", "duel_academy.common", "duel_academy.importer",
                                                 "duel_academy.materials")}
        package = type(sys)("duel_academy")
        package.common, package.importer, package.materials = (load_editor_module(k) for k in ("common", "importer", "materials"))
        real_import = package.importer.import_textures
        package.importer.import_textures = lambda slow=None, only=None: sorted(only)
        sys.modules.update({"unreal": self.unreal, "duel_academy": package, "duel_academy.common": package.common,
                            "duel_academy.importer": package.importer, "duel_academy.materials": package.materials})
        try:
            runpy.run_path(str(EDITOR_PY / "rebuild_water_cli.py"))
        finally:
            package.importer.import_textures = real_import
            for k, v in names.items():
                sys.modules.pop(k, None)
                if v is not None:
                    sys.modules[k] = v

    def test_the_rebuild_script_reports_success_and_failure(self):
        self.project()
        palette = self.data / "materials.json"
        palette.write_text(json.dumps(SAMPLE_PALETTE), encoding="utf-8")
        self.run_rebuild_script()
        self.assertEqual(self.unreal.LOG["error"], [])
        self.assertTrue(any("water rebuild succeeded" in line for line in self.unreal.LOG["log"]))
        self.assertTrue(any("M_DA_Water:" in line and "samplers" in line for line in self.unreal.LOG["log"]), "costs logged")
        # a texture with the wrong import settings is a shader that does not compile
        self.unreal.register_texture("T_WaterFoam", "normal")
        self.addCleanup(self.materials.COMPILE_ERRORS.clear)
        with self.assertRaises(SystemExit) as stop:
            self.run_rebuild_script()
        self.assertEqual(stop.exception.code, 1)
        self.assertTrue(any("T_WaterFoam" in line for line in self.unreal.LOG["error"]))

    def test_shaders_that_never_came_out_of_the_compiler_are_an_error(self):
        # the translator is content, the shader compiler is not: only the missing instruction count tells
        self.project()
        m = self.materials
        palette = self.data / "materials.json"
        palette.write_text(json.dumps(SAMPLE_PALETTE), encoding="utf-8")
        self.addCleanup(m.COMPILE_ERRORS.clear)
        real = self.unreal.MaterialEditingLibrary.get_statistics

        def statistics(material):
            stats = real(material)
            if material.name == "M_DA_River":
                stats.props["num_pixel_shader_instructions"] = 0
            return stats
        with mock.patch.object(self.unreal.MaterialEditingLibrary, "get_statistics", statistics), \
                self.assertRaises(SystemExit) as stop:
            self.run_rebuild_script()
        self.assertEqual(stop.exception.code, 1)
        self.assertEqual(set(m.COMPILE_ERRORS), {"M_DA_River"})

    def test_pool_rings_are_finite_and_switch_off(self):
        self.project()
        _, instances = self.build()
        pool = instances["M_FountainWater"]
        ring = {"T_Ripples": lambda u, v: (0.8, 0.9, 0.2, 0.35)}
        with_rings = self.evaluate(pool, "MP_NORMAL", (120.0, 340.0, 3400.0), 2.2, textures=ring)
        self.assertAlmostEqual(math.sqrt(sum(c * c for c in with_rings)), 1.0, places=9)
        self.assertNotEqual(with_rings[:2], (0.0, 0.0))
        pool.scalars["Ripple"] = 0.0
        pool.scalars["WaveStrength"] = 0.0
        self.assertEqual(self.evaluate(pool, "MP_NORMAL", (120.0, 340.0, 3400.0), 2.2, textures=ring), (0.0, 0.0, 1.0))

    def test_waterfall_shares_the_flow_graph_with_its_own_defaults(self):
        self.project()
        masters, _ = self.build()
        flow = masters["M_DA_WaterFlow"].parameters(self.unreal.MaterialExpressionScalarParameter)
        fall = masters["M_DA_Waterfall"].parameters(self.unreal.MaterialExpressionScalarParameter)
        self.assertEqual(set(fall) - set(flow), {"HalfWidth", "HalfWidthLow", "FallHeight", "FootZ"})
        self.assertLess(set(flow), set(fall))
        self.assertEqual(set(flow), {param for _, param, _ in self.materials.FLOW_PARAMS})
        for key, param, default in self.materials.FLOW_PARAMS:      # the fountain defaults did not move
            self.assertEqual(flow[param].props["default_value"], default, param)
        self.assertGreater(fall["FlowSpeed"].props["default_value"], flow["FlowSpeed"].props["default_value"])
        self.assertGreater(fall["Opacity"].props["default_value"], flow["Opacity"].props["default_value"])
        mp = self.unreal.MaterialProperty
        for name in ("M_DA_WaterFlow", "M_DA_Waterfall"):
            self.assertIn(mp.MP_SPECULAR, masters[name].outputs)
            white = lambda u, v: (1.0, 1.0, 1.0, 1.0)      # noqa: E731
            colour = self.evaluate(masters[name], "MP_BASE_COLOR", (100.0, 0.0, 300.0), 0.0, vertex_normal=(1.0, 0.0, 0.0),
                                   textures={"T_WaterStreaks": white, "T_Noise": white})
            self.assertLessEqual(max(colour), 1.0, "nothing reflects more light than it gets")


class WaterDataTests(unittest.TestCase):
    """water.json -> ADAIslandManager (level.py) and the texture import rules."""

    def setUp(self):
        self.level = load_editor_module("level")
        self.importer = load_editor_module("importer")

    def test_new_textures_import_with_the_contract_settings(self):
        kinds = {name: self.importer.texture_kind(name) for name in NEW_TEXTURES + ["T_WaterNormal", "T_WaterStreaks"]}
        self.assertEqual(kinds, {"T_WaterDetailN": "normal", "T_WaterFoam": "linear", "T_WaterPatches": "linear", "T_Caustics": "linear",
                                 "T_Ripples": "linear", "T_WaveMask": "masks", "T_WaterShore": "masks",
                                 "T_WaterNormal": "normal", "T_WaterStreaks": "linear",
                                 **{name: "normal" for name in RIPPLE_TEXTURES}})
        # the island-wide maps are clamped (the MASKS set drives the address mode in import_textures)
        self.assertLessEqual({"T_WaveMask", "T_WaterShore"}, self.importer.MASKS)

    def test_wave_packing_matches_the_manager(self):
        packed = self.level.Placer.pack_waves(OCEAN_WAVES + [{"dir": [1, 0]}, {"oops": 1}])
        self.assertEqual(len(packed), 6 * 7, "7 floats each, bad entries skipped")
        self.assertEqual(len(self.level.Placer.pack_waves(OCEAN_WAVES * 3)), MAX_WAVES * 7)
        header = (SOURCE / "Public" / "DAWaterWaves.h").read_text(encoding="utf-8")
        self.assertIn(f"MaxWaves = {MAX_WAVES};", header)
        self.assertEqual(load_editor_module("materials").WAVE_SLOTS, MAX_WAVES)
        w = OCEAN_WAVES[1]
        self.assertEqual(packed[7:14], [w["dir"][0], w["dir"][1], w["wavelength"], w["amplitude"], w["steepness"],
                                        w["speed"], w["phase"]])
        mirrored = self.level.Placer.pack_waves(OCEAN_WAVES, -1.0)
        self.assertEqual(mirrored[8], -w["dir"][1])
        self.assertEqual(mirrored[7], w["dir"][0])
        cpp = (SOURCE / "Private" / "DAIslandManager.cpp").read_text(encoding="utf-8")
        self.assertIn("constexpr int32 Stride = 7;", cpp)
        order = re.search(r"W\.Direction = FVector2D\(Packed\[i\], Packed\[i \+ 1\]\);\s*W\.Wavelength = Packed\[i \+ 2\];"
                          r"\s*W\.Amplitude = Packed\[i \+ 3\];\s*W\.Steepness = Packed\[i \+ 4\];"
                          r"\s*W\.Speed = Packed\[i \+ 5\];\s*W\.Phase = Packed\[i \+ 6\];", cpp)
        self.assertIsNotNone(order, "SetWaveSet must unpack dir, wavelength, amplitude, steepness, speed, phase")
        self.assertEqual(self.level.Placer.pack_waves(None), [])

    def test_mask_mirroring_reverses_the_rows(self):
        size = 4
        raw = bytes(range(size * size))
        flipped = base64.b64decode(self.level.Placer.mirror_mask(base64.b64encode(raw).decode("ascii"), size))
        self.assertEqual(flipped, bytes([12, 13, 14, 15, 8, 9, 10, 11, 4, 5, 6, 7, 0, 1, 2, 3]))
        self.assertIsNone(self.level.Placer.mirror_mask(base64.b64encode(raw).decode("ascii"), 5))

    @unittest.skipUnless(REAL_WATER_JSON.exists(), "generated water.json not present")
    def test_generated_water_json_has_the_shape_the_engine_reads(self):
        data = json.loads(REAL_WATER_JSON.read_text(encoding="utf-8"))
        for body in ("ocean", "lake"):
            waves = data[body]["waves"]
            self.assertTrue(1 <= len(waves) <= MAX_WAVES, body)
            self.assertEqual(len(self.level.Placer.pack_waves(waves)), 7 * len(waves), body)
            for w in waves:
                self.assertAlmostEqual(math.hypot(*w["dir"]), 1.0, places=3)
        mask = data["wave_mask"]
        self.assertEqual(len(base64.b64decode(mask["data"])), mask["size"] ** 2)
        self.assertEqual((mask["min"], mask["max"]), ([ISLAND_MIN, ISLAND_MIN], [ISLAND_MAX, ISLAND_MAX]),
                         "M_DA_Water looks T_WaveMask up over the island domain")
        for river in data.get("rivers", []):
            self.assertTrue(all(len(p) == 4 and p[3] > 0.0 for p in river["points"]), river.get("id"))

    def test_engine_names_the_level_script_relies_on_exist_in_the_headers(self):
        manager = (SOURCE / "Public" / "DAIslandManager.h").read_text(encoding="utf-8")
        for fn in ("void ClearWaterData();", "void SetWaveSet(bool bLake, const TArray<float>& Packed);",
                   "bool SetWaveMaskBase64(const FString& Data, int32 Size, FVector2D Min, FVector2D Max);",
                   "void AddRiver(FName Id, const TArray<float>& PackedPoints);", "float WaveFadeStart", "float WaveFadeEnd"):
            self.assertIn(fn, manager)
        actors = (SOURCE / "Public" / "DAWorldActors.h").read_text(encoding="utf-8")
        for name in ("FVector JetVelocity", "float FloorZ", "float JetSpread", "\tJet,", "\tFireflies"):
            self.assertIn(name, actors)
        life = (SOURCE / "Public" / "DALifeActors.h").read_text(encoding="utf-8")
        for name in ("class DUELACADEMYISLAND_API ADASpinner", "FVector Axis", "float Rpm",
                     "class DUELACADEMYISLAND_API ADABirdFlock", "EDABirdKind Kind", "int32 Count", "float Radius",
                     "float Height", "\tGull,", "\tSongbird"):
            self.assertIn(name, life)
        level = (EDITOR_PY / "duel_academy" / "level.py").read_text(encoding="utf-8")
        for name in ("set_wave_set", "set_wave_mask_base64", "add_river", "clear_water_data", "jet_velocity=",
                     "floor_z=", "jet_spread=", 'native_class("DASpinner")', 'native_class("DABirdFlock")'):
            self.assertIn(name, level)


if __name__ == "__main__":
    unittest.main()
