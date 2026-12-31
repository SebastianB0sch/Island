"""Tests for the material overrides of the Fab meshes (duel_academy/fab_materials.py) and the group swap of the level
builder. The tables are plain data; the editor side runs against a small stand-in for the unreal module.
"""

from __future__ import annotations

import importlib
import os
import sys
import tempfile
import unittest
from pathlib import Path
from types import ModuleType, SimpleNamespace
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
TOOLS = ROOT / "Tools"
EDITOR_PY = ROOT / "DuelAcademyIsland" / "Content" / "Python"
CONTENT = ROOT / "DuelAcademyIsland" / "Content"
sys.path.insert(0, str(TOOLS))

from dai import fab_nature, fab_props, fab_swap  # noqa: E402


def load(name):
    """A duel_academy module with a stand-in for unreal, leaving no trace in sys.modules."""
    kept = {k: sys.modules.pop(k) for k in list(sys.modules) if k == "unreal" or k.split(".")[0] == "duel_academy"}
    package = ModuleType("duel_academy")              # not the real __init__: it adds editor menus
    package.__path__ = [str(EDITOR_PY / "duel_academy")]
    sys.modules.update(unreal=mock.MagicMock(name="unreal"), duel_academy=package)
    try:
        return importlib.import_module(f"duel_academy.{name}")
    finally:
        for k in [k for k in sys.modules if k == "unreal" or k.split(".")[0] == "duel_academy"]:
            del sys.modules[k]
        sys.modules.update(kept)


F = load("fab_materials")
SPECS = list(F.OVERRIDES.items()) + [item for look in F.LOOKS.values() for item in look.items()]


class TableTests(unittest.TestCase):
    def test_instance_names_are_unique_and_recognisable(self) -> None:
        names = [spec["name"] for _, spec in SPECS]
        self.assertEqual(len(names), len(set(names)))
        self.assertTrue(all(n.startswith(F.PREFIX) for n in names))     # prune() deletes by this

    def test_no_pack_file_is_written(self) -> None:
        source = (EDITOR_PY / "duel_academy" / "fab_materials.py").read_text(encoding="utf-8")
        for call in ("set_base_material_usage", "set_material_usage", "recompile_material"):
            self.assertNotIn(call, source)
        self.assertEqual(source.count("save_loaded_asset("), 1)
        self.assertIn("save_loaded_asset(mi)", source)

    def test_colours_are_colours(self) -> None:
        for path, spec in SPECS:
            for name, value in spec["vector"].items():
                self.assertEqual(len(value), 3, f"{path} {name}")
                self.assertTrue(all(0.0 <= v < 16.0 for v in value), f"{path} {name} {value}")

    def test_lawn_plants_match_the_lawn(self) -> None:
        grass = F.OVERRIDES[f"{F._FOREST}/Mat_Foliage/MI_Fol_Grass_Atlas"]
        mean = [(a + b) / 2 for a, b in zip(grass["vector"]["Base Color"], grass["vector"]["Top Color"])]
        pbr = [m * t for m, t in zip(F.OVERRIDES[f"{F._PBR}/MI_Grass"]["vector"]["Diffuse_Colour_Multiply"], F._GRASS_LEAF)]
        lux = F.OVERRIDES[f"{F._LUX}/MI_Grass_B"]["vector"]["Color Grass"]
        self.assertEqual(pbr[2], 0.0)                       # that texture has no blue to tint
        for colour in (mean, pbr[:2], lux):
            for value, want in zip(colour, F.LAWN):
                self.assertAlmostEqual(value, want, delta=0.1 * want)
        # the runtime virtual texture this switch reads is not in the level: black grass
        self.assertIs(grass["switch"]["Use RVT as Base Color?"], False)

    def test_the_grass_leaf_is_the_colour_unreal_builds(self) -> None:
        """T_Grass_D is one flat colour, so its mean can be worked out here: saturation 1.1747 and RGB curve 1.1527 as in
        TextureCompressorModule.cpp (AdjustColorsNew), on the linear colour."""
        raw = [((c / 255.0 + 0.055) / 1.055) ** 2.4 for c in (106, 137, 39)]
        top = max(raw)
        saturation = (top - min(raw)) / top
        scale = min(saturation * 1.1747, 1.0) / saturation          # the hue stays, so every channel's gap to the top scales
        for got, want in zip(F._GRASS_LEAF, ((top - (top - c) * scale) ** 1.1527 for c in map(float, raw))):
            self.assertAlmostEqual(got, want, delta=0.001)

    def test_every_pbr_rock_gets_a_material_that_may_be_instanced(self) -> None:
        for path in (f"{F._ROCKS}/Materials/MI_{n}" for n in ("R_Rock_1-5", "S_Rock_1-6", "S_Rock_7-11")):
            self.assertEqual(F.override(path)["parent"], F._DA_PBR)

    def test_luxart_does_not_glow(self) -> None:
        for path, spec in SPECS:
            if path.startswith(F._LUX):
                self.assertEqual(spec["scalar"], {"Emissive Intensity": 0.0}, path)
                if "Color Grass" in spec["vector"]:
                    self.assertIs(spec["switch"]["Use Gradient?"], False, path)

    def test_stylehex_leaves_do_not_take_their_colour_from_the_altitude(self) -> None:
        """The pack's gradient spans the component; for a scatter actor that is the island from beach to summit."""
        for name in ("Mat_Trees/MI_Tree_Leaves_Broadleaf", "Mat_Trees/MI_Tree_Leaves_Birch_A", "Mat_Foliage/MI_Fol_Bushes"):
            spec = F.OVERRIDES[f"{F._FOREST}/{name}"]
            self.assertIs(spec["switch"]["Use Gradient Color Blend?"], False, name)
            self.assertNotIn("Color Top", spec["vector"], name)     # without the gradient it does nothing
            self.assertGreater(spec["vector"]["Color Base"][1], 0.7 * F.LAWN[1], name)      # no black trees

    def test_looks(self) -> None:
        rock = f"{F._ROCKS}/Materials/MI_R_Rock_1-5"
        self.assertEqual(F.override(f"{rock}.MI_R_Rock_1-5")["name"], "MI_Fab_RRock")
        self.assertEqual(F.override(rock, "volcanic")["name"], "MI_Fab_RRock_Volcanic")
        self.assertEqual(F.override(rock, "no such look")["name"], "MI_Fab_RRock")
        self.assertIsNone(F.override("/Game/Somewhere/MI_Else.MI_Else", "volcanic"))
        used = {spec.get("look", "") for m in (fab_nature, fab_props) for spec in m.REPLACE.values()}
        self.assertEqual(used, {"", *F.LOOKS})

    def test_palms_are_green_and_red_flowers_red(self) -> None:
        old = f"{F._TROPICAL}/Materials/M_Leaf_OLD"
        crown, straw = ([m * t for m, t in zip(F._LEAF_OLD, F.override(old, look)["vector"]["Diffuse_Colour_Multiply"])]
                        for look in ("palm", ""))
        self.assertGreater(crown[1], crown[0])
        self.assertGreater(straw[0], straw[1])              # dry beach grass wears the same material
        red = F.override(f"{F._FOREST}/Mat_Foliage/MI_Fol_Flower_Atlas", "red")
        colour = [m * t for m, t in zip(F._CREAM_FLOWER, red["vector"]["Custom Color"])]
        self.assertGreater(colour[0], 5.0 * max(colour[1:]))
        self.assertIs(red["switch"]["Use Custom Color for Mask?"], True)    # without it the colour is ignored

    @unittest.skipUnless(fab_props.installed() and fab_nature.installed(), "the Fab packs are not on this machine")
    def test_every_path_exists_in_the_installed_packs(self) -> None:
        roots = {p.name for p in CONTENT.iterdir() if p.is_dir()}
        for path, spec in SPECS:
            for asset in (path, spec["parent"], *spec["texture"].values()):
                if asset and asset.split("/")[2] in roots - {"DuelAcademy"}:
                    self.assertTrue(os.path.isfile(fab_swap.asset_file(asset, str(ROOT))), asset)


class Asset(SimpleNamespace):
    def get_path_name(self):
        return self.path

    def get_name(self):
        return self.path.rsplit(".", 1)[-1]


class DresserTests(unittest.TestCase):
    GRASS = Asset(path=f"{F._FOREST}/Mat_Foliage/MI_Fol_Grass_Atlas.MI_Fol_Grass_Atlas")
    OTHER = Asset(path="/Game/Somewhere/MI_Else.MI_Else")

    def dress(self, build, *materials):
        component = mock.Mock()
        mesh = SimpleNamespace(static_materials=[SimpleNamespace(material_interface=m) for m in materials])
        dresser = F.Dresser()
        dresser._build = build
        common = SimpleNamespace(warn=mock.Mock())
        with mock.patch.dict(sys.modules, {"duel_academy": SimpleNamespace(common=common, __path__=[]),
                                           "duel_academy.common": common}):
            count = [dresser.dress(component, mesh) for _ in range(2)][0]
        return count, component.set_material.call_args_list, dresser, common.warn

    def test_only_known_slots_change_and_an_instance_is_built_once(self) -> None:
        build = mock.Mock(return_value="MI")
        count, calls, dresser, _ = self.dress(build, self.OTHER, self.GRASS, None, self.GRASS)
        self.assertEqual(count, 2)
        self.assertEqual(calls[:2], [mock.call(1, "MI"), mock.call(3, "MI")])
        build.assert_called_once()
        self.assertEqual(dresser.done, {"MI_Fab_Grass": "MI"})

    def test_a_failure_leaves_the_packs_own_material(self) -> None:
        count, calls, _, warn = self.dress(mock.Mock(side_effect=RuntimeError("no such parameter")), self.GRASS)
        self.assertEqual((count, calls), (0, []))
        warn.assert_called_once()


class LevelTests(unittest.TestCase):
    """level.py: which groups are swapped, with which packs."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.level = load("level")

    def swap(self, groups, installed):
        with tempfile.TemporaryDirectory() as tmp:
            for asset in installed:
                path = Path(fab_swap.asset_file(asset["path"], tmp))
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(b"x")
            with mock.patch.object(self.level.C, "project_dir", lambda: os.path.join(tmp, "DuelAcademyIsland")), \
                    mock.patch.object(self.level, "_fab_module", {"fab_nature": fab_nature, "fab_props": fab_props}.get):
                return self.level.Placer._fab_groups(groups)

    GROUPS = {"SM_LampPost": dict(collision=True, cull=[0, 0], shadow=True, items=[[0.0, 0.0, 0.0, 0.0, 1.0]]),
              "SM_PalmTree_A": dict(collision=True, cull=[0, 0], shadow=True, items=[[0.0, 0.0, 0.0, 0.0, 1.0]]),
              "SM_Bench": dict(collision=True, cull=[0, 0], shadow=True, items=[[0.0, 0.0, 0.0, 0.0, 1.0]])}

    def test_without_packs_the_layout_is_unchanged(self) -> None:
        self.assertEqual(self.swap(dict(self.GROUPS), []), self.GROUPS)

    def test_one_pack_swaps_only_what_it_has(self) -> None:
        out = self.swap(dict(self.GROUPS), [fab_nature.ASSETS["SM_PlamTree"]])
        self.assertEqual(set(out), {"SM_LampPost", "SM_Bench", "SM_PlamTree"})

    def test_an_already_translated_group_is_not_placed_twice(self) -> None:
        old = dict(self.GROUPS, SM_PlamTree=dict(mesh=fab_nature.ASSETS["SM_PlamTree"]["path"], items=[]))
        self.assertNotIn("SM_PlamTree", self.swap(old, []))


class Mesh(str):
    """A mesh of 2 m that is told by its path."""

    def get_bounds(self):
        return SimpleNamespace(origin=SimpleNamespace(x=0.0, y=0.0, z=0.0), box_extent=SimpleNamespace(x=100.0, y=100.0, z=100.0))


class ScatterTests(unittest.TestCase):
    """level.py, Placer.instances(): what a swapped group's rotation, look and flags come to on the scatter actor."""

    PATH = "/Game/Pack/SM_X.SM_X"

    @classmethod
    def setUpClass(cls) -> None:
        cls.level = load("level")

    def place(self, groups, ysign=1.0):
        level, actor, dresser = self.level, mock.Mock(), mock.Mock(done={"MI_Fab_X": "MI"})
        placer = level.Placer(dict(instances=groups), {}, {}, ysign)
        with mock.patch.object(level.unreal, "Rotator", lambda roll, pitch, yaw: (pitch, yaw, roll)), \
                mock.patch.object(level.unreal, "Vector", lambda x, y, z: (x, y, z)), \
                mock.patch.object(level.unreal, "Transform", lambda where, turn, scale: (where, turn, scale)), \
                mock.patch.object(level.unreal.MathLibrary, "compose_rotators", lambda first, then: (first, then)), \
                mock.patch.object(level.C, "native_class", lambda name: name), \
                mock.patch.object(level.fab_materials, "Dresser", lambda: dresser), \
                mock.patch.object(placer, "_fab_groups", lambda g: g), \
                mock.patch.object(placer, "mesh", Mesh), \
                mock.patch.object(placer, "spawn", lambda *a, **k: actor):
            placer.instances()
        return actor, dresser

    def group(self, *item, **more):
        return dict(dict(mesh=self.PATH, collision=True, cull=[10, 20], shadow=False, items=[list(item)]), **more)

    def test_the_upright_rotation_reaches_the_instance(self) -> None:
        """Ignored, the lamp posts lie down again."""
        actor, _ = self.place({"SM_X": self.group(1.0, 2.0, 3.0, 40.0, 1.5, rot=[0.0, 0.0, 90.0])})
        mesh, xforms, *flags = actor.set_instances.call_args.args
        self.assertEqual(mesh, self.PATH)
        self.assertEqual(xforms, [((1.0, 2.0, 3.0), (0.0, 40.0, 90.0), (1.5, 1.5, 1.5))])
        self.assertEqual(flags, [10, 20, True, False])

    def test_a_leaning_instance_is_stood_up_before_it_leans(self) -> None:
        actor, _ = self.place({"SM_X": self.group(1.0, 2.0, 3.0, 40.0, 1.0, 5.0, 6.0, rot=[0.0, 0.0, 90.0])}, ysign=-1.0)
        where, turn, _ = actor.set_instances.call_args.args[1][0]
        self.assertEqual(where, (1.0, -2.0, 3.0))
        self.assertEqual(turn, ((0.0, 0.0, 90.0), (5.0, -40.0, -6.0)))      # the pack's mesh is not mirrored, its place is

    def test_only_fab_meshes_are_dressed_and_with_their_look(self) -> None:
        actor, dresser = self.place({"SM_Bench": self.group(0.0, 0.0, 0.0, 0.0, 1.0, mesh="SM_Bench"),
                                     "SM_X": self.group(0.0, 0.0, 0.0, 0.0, 1.0, look="volcanic")})
        dresser.dress.assert_called_once_with(actor.get_component_by_class.return_value, self.PATH, "volcanic")
        dresser.prune.assert_called_once_with()

    def test_a_stone_is_wet_where_the_mesh_that_was_drawn_sticks_out(self) -> None:
        """The layout knows its own rocks only; a pack's is twice as tall."""
        level = self.level
        box = SimpleNamespace(origin=SimpleNamespace(x=0.0, y=0.0, z=50.0), box_extent=SimpleNamespace(x=40.0, y=60.0, z=50.0))
        rock = SimpleNamespace(get_bounds=lambda: box)
        placer = level.Placer(dict(instances={"SM_R_Rock_01": dict(items=[[10.2, 20.4, 0.0, 0.0, 2.0], [500.0, 0.0, 0.0, 0.0, 1.0]],
                                                                   cull=[0, 0], collision=True, shadow=True)}), {}, {})
        made = []

        def spawn(cls, where, yaw=0.0, label=None, folder=None, pitch=0.0):
            made.append((where, label))
            return mock.Mock()
        with mock.patch.object(level.unreal, "Vector", lambda x, y, z: (x, y, z)), \
                mock.patch.object(level.C, "native_class", lambda name: name), \
                mock.patch.object(level.C, "load_json", lambda name: dict(
                    stones=[[10.2, 20.4, 150.0, 30.0], [500.0, 0.0, 150.0, 30.0], [900.0, 0.0, 10.0, 30.0]],
                    piers=[[7.0, 8.0, 9.0, 100.0]])), \
                mock.patch.object(level.fab_materials, "Dresser", lambda: mock.Mock(done={})), \
                mock.patch.object(placer, "_fab_groups", lambda g: g), \
                mock.patch.object(placer, "mesh", lambda name: rock), \
                mock.patch.object(placer, "spawn", spawn), \
                mock.patch.object(level.C, "set_props") as props:
            placer.instances()
            made.clear()
            props.reset_mock()
            placer.wet_stones()
        # the pier, and the rock whose top is at 200 cm; not the one that ends at 100, nor one that was never placed
        self.assertEqual([where for where, _ in made], [(7.0, 8.0, 9.0), (10.2, 20.4, 150.0)])
        self.assertEqual(props.call_args.kwargs["decal_size"], (150.0, 1.25 * 120.0, 1.25 * 120.0))

    def test_the_wet_ground_of_the_falls_lies_behind_the_foot_not_out_in_the_lake(self) -> None:
        level = self.level
        placer = level.Placer(dict(specials=[dict(kind="waterfall", loc=[1000.0, 2000.0, 30.0], yaw=90.0)]), {}, {})
        with mock.patch.object(level.unreal, "Vector", lambda x, y, z: (x, y, z)), \
                mock.patch.object(level.C, "set_props"), mock.patch.object(placer, "spawn") as spawn:
            placer.wet_falls()
        self.assertEqual([round(v, 3) for v in spawn.call_args.args[1]], [1000.0, 1300.0, 30.0])

    def test_prune_deletes_only_what_this_build_did_not_use(self) -> None:
        folder = "/Game/DuelAcademy/Materials/Fab"
        names = ("MI_Fab_Used", "MI_Fab_Failed", "MI_Fab_Old", "MI_ByHand")
        unreal, dresser = mock.MagicMock(), F.Dresser()
        unreal.EditorAssetLibrary.list_assets.return_value = [f"{folder}/{n}.{n}" for n in names]
        dresser.done = {"MI_Fab_Used": "MI", "MI_Fab_Failed": None}
        common = SimpleNamespace(MAT_DIR="/Game/DuelAcademy/Materials")
        with mock.patch.dict(sys.modules, {"unreal": unreal, "duel_academy": SimpleNamespace(common=common, __path__=[]),
                                           "duel_academy.common": common}):
            dresser.prune()
        self.assertEqual([c.args[0].rsplit(".", 1)[-1] for c in unreal.EditorAssetLibrary.delete_asset.call_args_list],
                         ["MI_Fab_Failed", "MI_Fab_Old"])
        self.assertEqual(unreal.EditorAssetLibrary.list_assets.call_args.args, (folder,))


if __name__ == "__main__":
    unittest.main()
