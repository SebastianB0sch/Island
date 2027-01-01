"""The level builder, run without Unreal: it builds the island without a complaint, twice the same, with nothing left out, and
every id in it leads somewhere. And the stand-in for the engine (worldtest/engine.py) is as strict as these tests need."""

import copy
import hashlib
import importlib
import json
import os
import subprocess
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "worldtest")]
import cxx  # noqa: E402
import engine  # noqa: E402
import references  # noqa: E402
from duel_academy_loader import scripts  # noqa: E402
from findings import Findings  # noqa: E402

if cxx.compiler():
    import island
    import masters


def world_data():
    def read(name, key):
        return json.loads((references.CONTENT / "World" / f"{name}.json").read_text(encoding="utf-8"))[key]
    return {"anchors": read("anchors", "anchors"), "portals": read("portals", "portals"), "spawns": read("spawns", "spawns"),
            "cells": read("interiors", "cells")}


def merged_layout():
    """layout.json with the dressing on top, as build.py merges it."""
    with scripts(engine._module()):
        common, dressing = (importlib.import_module(f"duel_academy.{m}") for m in ("common", "dressing"))
        return dressing.merge(common.load_json("layout.json"), dressing.load(str(references.SOURCE / "Data")),
                              {e["name"] for e in common.load_json("assets.json")})


def fingerprint(actors):
    """One line per actor with everything the builder set."""
    def plain(v):
        if isinstance(v, (list, tuple)) and v and isinstance(v[0], engine.Transform):          # (100,000 of them)
            return repr([(*t.translation, *t.rotation, *t.scale3d) for t in v])
        if isinstance(v, engine.Object):
            return [v.name, plain(v.props), plain(v.calls)]
        if isinstance(v, dict):
            return sorted((str(k), plain(x)) for k, x in v.items())
        if isinstance(v, (list, tuple)):
            return [plain(x) for x in v]
        if hasattr(v, "__slots__"):
            return [plain(getattr(v, s)) for s in v.__slots__]
        return plain(vars(v)) if hasattr(v, "__dict__") and not isinstance(v, type) else repr(v)
    return [repr([a.kind, a.label, a.folder, a.hidden, *map(plain, (a.location, a.rotation, a.scale, a.props, a.calls, a.instances,
                                                                    a.parts))]) for a in actors]


@unittest.skipUnless(cxx.compiler(), "no C++ compiler")
class LevelBuildTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.world, cls.data, cls.layout = island.load(), world_data(), merged_layout()

    def test_the_builder_has_nothing_to_complain_about(self):
        """What it cannot place it leaves out with a line in the editor's log, which nobody reads."""
        b = self.world.build
        self.assertEqual((b.warnings, b.errors, b.problems), ([], [], []))
        self.assertTrue(b.saved)

    def test_nothing_of_the_layout_is_lost(self):
        """Some things are skipped without even that line: a sound, a boat, a person whose dormitory is misspelt."""
        found = Findings("engine", references.LOST)
        for f in references.lost(self.layout, self.data, self.world.actors):
            found.add(*f)
        found.verify(self)

    def test_every_id_leads_somewhere(self):
        found = Findings("engine", references.RULES)
        for f in references.faults(self.world.actors, references.data(), references.cpp_rooms()):
            found.add(*f)
        found.verify(self)


@unittest.skipUnless(cxx.compiler(), "no C++ compiler")
class PlantedFaultTests(unittest.TestCase):
    """The same questions to the same level with one thing wrong in it."""

    @classmethod
    def setUpClass(cls):
        cls.world, cls.data, cls.layout = island.load(), world_data(), merged_layout()
        cls.names, cls.rooms = references.data(), references.cpp_rooms()
        cls.base = {f[:2] for f in references.faults(cls.world.actors, cls.names, cls.rooms)}

    def lost(self, actors=None, layout=None):
        got = {(r, w) for r, w, _ in references.lost(layout or self.layout, self.data, actors or self.world.actors)}
        return got - {(r, w) for r, w, _ in references.lost(self.layout, self.data, self.world.actors)}

    def test_a_lost_actor_is_noticed(self):
        for kind in ("DAAmbientSound", "DAFloatingActor", "DAStudentNPC", "DADoor", "DASpinner", "NavMeshBoundsVolume", "PointLight"):
            with self.subTest(kind=kind):
                last = max(i for i, a in enumerate(self.world.actors) if a.kind == kind)
                self.assertEqual(self.lost([a for i, a in enumerate(self.world.actors) if i != last]), {("lost", kind)})
        short = dict(self.layout, instances={k: dict(g, items=g["items"][1:]) for k, g in self.layout["instances"].items()})
        self.assertEqual(self.lost(layout=short), {("lost", "scattered props")})

    def test_a_kind_nobody_knows_is_noticed(self):
        for key, field in (("emitters", "kind"), ("npcs", "dorm"), ("interacts", "kind")):
            with self.subTest(key=key):
                items = [dict(self.layout[key][0], **{field: "purple"}), *self.layout[key][1:]]
                self.assertEqual([r for r, _ in self.lost(layout={**self.layout, key: items})], ["kind"])
        self.assertEqual(self.lost(layout={**self.layout, "specials": self.layout["specials"] + [{"kind": "comet"}]}),
                         {("kind", "special comet")})

    def faults(self, change=None, edit=None):
        """New findings after change(actors by class) on copies, or edit(data)."""
        d = copy.deepcopy(self.names) if edit else self.names
        if edit:
            edit(d)
        actors = [a for a in self.world.actors if a.kind in references.IDS or a.props.get("cast_mesh")]
        if change:
            actors = [copy.copy(a) for a in actors]
            for a in actors:
                a.props = dict(a.props)
            change({k: [a for a in actors if a.kind == k] for k in {a.kind for a in actors}})
        return {r for r, w, _ in references.faults(actors, d, self.rooms) if (r, w) not in self.base}

    def test_a_broken_reference_is_noticed(self):
        self.assertEqual(self.faults(), set())

        def put(kind, i, **props):
            return lambda by: by[kind][i].props.update(props)
        first = self.world.of("DASceneAnchor")[0].props["anchor_id"]
        cases = [("id", put("DASceneAnchor", 1, anchor_id=first.upper())), ("id", put("DANpcSpawnPoint", 0, spawn_point_id="")),
                 ("portal", put("DAInteriorPortal", 0, target_portal_id="nowhere")),
                 ("portal", put("DAInteriorPortal", 0, interior_id="another_room")),
                 ("portal", put("DAInteriorPortal", 0, target_location=engine.Vector(0, 0, 0))),
                 ("zone", put("DALocationVolume", 0, parent_id="atlantis")),
                 ("zone", put("DALocationVolume", 0, parent_id=self.world.of("DALocationVolume")[0].props["location_id"])),
                 ("cast", put("DANpcSpawnPoint", 0, cast_mesh="SK_Nobody"))]
        for rule, change in cases:
            self.assertIn(rule, self.faults(change))
        scene = next(iter(self.names["scenes"]))
        edits = [("anchor", lambda d: d["scenes"][scene].update(camera_anchor="nowhere")),
                 ("anchor", lambda d: d["scenes"][scene]["commands"].append({"type": "camera", "anchor": "nowhere"})),
                 ("anchor", lambda d: d["rooms"]["ra"].update(anchor="nowhere")),
                 ("place", lambda d: d["scenes"][scene].update(location="atlantis")),
                 ("place", lambda d: d["rooms"]["ra"].update(interior_id="atlantis")),
                 ("place", lambda d: d["spawns"][0].update(event_override="E99")),
                 ("music", lambda d: d["music"]["zones"].update(atlantis="M_Title")), ("music", lambda d: d["music"]["zones"].pop("beach")),
                 ("music", lambda d: d["music"]["cues"].update(X="M_None")), ("music", lambda d: d["sounds"].remove("M_Title"))]
        for rule, edit in edits:
            self.assertEqual(self.faults(edit=edit), {rule})
        with self.assertRaises(ValueError):
            references.cpp_rooms("nothing of the kind")


@unittest.skipUnless(cxx.compiler(), "no C++ compiler")
class SameLevelTwiceTests(unittest.TestCase):
    """A level that comes out differently every time cannot be compared with the one before, and moves things nobody touched."""

    CODE = ("import gc, sys, json; gc.disable(); sys.path[:0] = sys.argv[1:]; import engine, island, test_world_engine as t\n"
            "m = island.Meshes(json.loads((island.SOURCE / 'Data' / 'assets.json').read_text(encoding='utf-8')))\n"
            "print('\\n'.join(t.hashlib.md5(s.encode()).hexdigest() for s in t.fingerprint(engine.build_level(m.bounds).actors)))")

    def test_two_builds_are_alike(self):
        runs = [subprocess.Popen([sys.executable, "-c", self.CODE, str(HERE), str(HERE.parent / "worldtest")], text=True,
                                 stdout=subprocess.PIPE, env={**os.environ, "PYTHONHASHSEED": seed}) for seed in ("1", "2")]
        a, b = (r.communicate()[0].splitlines() for r in runs)
        self.assertGreater(len(a), 5000)
        self.assertEqual(len(a), len(b))
        self.assertEqual([i for i, (x, y) in enumerate(zip(a, b)) if x != y], [],
                         "\ntwo builds of the same level differ in these actors: some script goes through a set, or draws numbers without a seed")

    def test_the_fingerprint_sees_every_change(self):
        def actor():
            a = engine.Actor("StaticMeshActor", engine.Vector(1, 2, 3), engine.Rotator())
            a.static_mesh_component.set_static_mesh(engine.StaticMesh("SM_A", {}))
            return a
        same = fingerprint([actor()])
        self.assertEqual(fingerprint([actor()]), same)
        changes = [lambda a: setattr(a.location, "z", 3.001), lambda a: a.set_actor_hidden_in_game(True), lambda a: a.set_actor_label("x"),
                   lambda a: a.static_mesh_component.set_static_mesh(engine.StaticMesh("SM_B", {})),
                   lambda a: a.set_editor_property("tags", ["x"]), lambda a: setattr(a, "instances", (engine.Transform(),))]
        for change in changes:
            a = actor()
            change(a)
            self.assertNotEqual(fingerprint([a]), same)


@unittest.skipUnless(cxx.compiler(), "no C++ compiler")
class MaterialTableTests(unittest.TestCase):
    """What the tests see through and see from behind (island.py) is what materials.py builds."""

    def test_the_materials_are_built_without_a_complaint(self):
        made = masters.built()
        self.assertEqual((made["warnings"], made["errors"], made["problems"]), ([], [], []))
        palette = json.loads((masters.DATA / "materials.json").read_text(encoding="utf-8"))
        self.assertEqual(set(made["materials"]), set(palette))

    def test_the_tables_of_island_py(self):
        palette = json.loads((masters.DATA / "materials.json").read_text(encoding="utf-8"))
        self.assertEqual(self.wrong(palette, masters.built()["materials"]), [],
                         "\nthe tables at the top of Tools/worldtest/island.py and materials.py disagree")
        self.assertTrue(self.wrong({"M": {"kind": "opaque"}}, {"M": {"two_sided": True, "see_through": False, "masked": False}}))
        self.assertTrue(self.wrong({"M": {"kind": "glass"}}, {"M": {"two_sided": True, "see_through": False, "masked": False}}))
        self.assertTrue(self.wrong({"M": {"kind": "opaque"}}, {"M": {"two_sided": False, "see_through": False, "masked": True}}))

    def test_what_is_meant_to_be_cut_out_is(self):
        """Grass and nets are cards with a cut-out picture; without the cut one sees the whole card."""
        palette, made = json.loads((masters.DATA / "materials.json").read_text(encoding="utf-8")), masters.built()["materials"]
        found = Findings("engine", ["cut-out"])
        for name in self.uncut(palette, made):
            found.add("cut-out", name, "is masked in materials.json, its master is not")
        found.verify(self)
        self.assertEqual(self.uncut({"M": {"kind": "pbr", "masked": True}}, {"M": {"masked": False}}), ["M"])

    @staticmethod
    def uncut(palette, made):
        return [n for n, m in palette.items() if m.get("masked") and m.get("holes") is not False and not made[n]["masked"]]

    @staticmethod
    def wrong(palette, made):
        import kernel
        out = []
        for name, spec in palette.items():
            flags = island.material_flags(spec)
            for mine, key in ((flags & kernel.TWO_SIDED, "two_sided"), (flags & kernel.TRANSLUCENT, "see_through"),
                              (island.cut_out(spec), "masked")):
                if bool(mine) != made[name][key]:
                    out.append(f"{name} ({spec['kind']}): {key} is {made[name][key]}")
        return out


class StrictEngineTests(unittest.TestCase):
    """The stand-in reports what the editor would only log, or a typo in the level scripts would pass every other test."""

    def setUp(self):
        kept = engine.STATE
        self.addCleanup(setattr, engine, "STATE", kept)
        engine.STATE = engine._World(lambda name: ((-50, -50, 0), (50, 50, 100)))
        self.unreal = engine._module()

    def actor(self, kind):
        return self.unreal.get_editor_subsystem(self.unreal.EditorActorSubsystem).spawn_actor_from_class(
            getattr(self.unreal, kind), engine.Vector())

    def refused(self, error, actor, name, value):
        engine.STATE.problems.clear()
        with self.assertRaises(error):
            actor.set_editor_property(name, value)
        self.assertEqual(len(engine.STATE.problems), 1, f"{name} = {value!r}")

    def test_properties(self):
        door = self.actor("DADoor")
        door.set_editor_property("width", 100.0)
        door.set_editor_property("mode", self.unreal.DADoorMode.SLIDE)
        self.assertEqual(engine.STATE.problems, [])
        self.refused(AttributeError, door, "widht", 100.0)
        for name, value in (("width", "100"), ("width", True), ("width", float("nan")), ("double", 1), ("swing_side", 1.5),
                            ("mode", self.unreal.DADorm.SLIFER), ("mode", "SLIDE")):
            self.refused(TypeError, door, name, value)
        self.refused(TypeError, self.actor("DAStudentNPC"), "lines", ["a", 2])
        self.refused(TypeError, self.actor("DAStudentNPC"), "wander_points", [(1, 2, 3)])
        self.refused(AttributeError, self.actor("StaticMeshActor").static_mesh_component, "cast_shadows", True)

    def test_names(self):
        for call in (lambda: self.unreal.DADor, lambda: self.unreal.DADoorMode.SLIDING, lambda: self.unreal.ComponentMobility.FIXED,
                     lambda: self.actor("DADoor").refresh_doors(), lambda: self.actor("PointLight").parts["PointLightComponent"].set_lumens(1)):
            with self.assertRaises(AttributeError):
                call()
        for value in (300, -1, 1.5):
            with self.assertRaises(TypeError):
                self.unreal.Color(r=value)

    def test_a_faulty_layout(self):
        """The real builder on a tiny layout with one fault of each sort."""
        with scripts(self.unreal):
            level, common = (importlib.import_module(f"duel_academy.{m}") for m in ("level", "common"))
            entry = {"name": "SM_A", "folder": "Props", "collision": "simple"}
            engine._register([entry], {})
            place = {"loc": [0, 0, 0], "yaw": 0.0}
            layout = {"static": [{"mesh": "SM_A", **place}, {"mesh": "SM_Typo", **place}],
                      "doors": [{"mesh": "SM_Typo", "width": 1, "height": 1, "double": False, **place}],
                      "instances": {"SM_Typo": {"items": [[0, 0, 0, 0, 1]], "cull": [0, 0], "collision": True, "shadow": True}}}
            placer = level.Placer(layout, {}, {}, 1.0)
            placer.statics()
            self.assertEqual(engine.STATE.warnings, ["[DuelAcademy] missing mesh SM_Typo"])
            placer.doors()
            placer.instances()
            self.assertEqual(len(engine.STATE.warnings), 3)
            self.assertEqual([a.kind for a in engine.STATE.actors], ["StaticMeshActor"])
            self.assertIsNone(common.load("/Game/DuelAcademy/Meshes/Props/SM_Typo"))
            common.set_props(engine.STATE.actors[0], no_such_thing=1)
            self.assertEqual((len(engine.STATE.warnings), len(engine.STATE.problems)), (4, 1))


if __name__ == "__main__":
    unittest.main()
