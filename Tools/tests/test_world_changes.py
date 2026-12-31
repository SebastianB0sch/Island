"""Tools/worldtest/changes.py tells the truth about a change.

It is what somebody looks at instead of booting the game after moving a bench, so it must name exactly what changed - not
less, not more, and not a thousand benches because the layout lists them in another order. Every check here plants one
change, in a copy of what was built or in a copy of the files, and reads what the report says of it.
"""

import contextlib
import copy
import dataclasses
import io
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "worldtest")]
import cxx  # noqa: E402

if cxx.compiler():
    import changes
    import island
    import render
    import worlddiff

needs_kernel = unittest.skipIf(cxx.compiler() is None, cxx.NO_COMPILER)


@needs_kernel
class Matching(unittest.TestCase):
    """What was placed: planted in a copy of the island's rows."""

    @classmethod
    def setUpClass(cls):
        cls.whole = worlddiff.Snapshot.of(island.load())
        # (the plants are nine tenths of the rows and only cost time in most of these tests)
        mesh = np.array([c == "mesh" for c, _ in cls.whole.names])[cls.whole.name]
        many = np.bincount(cls.whole.name)[cls.whole.name] > 700
        cls.a = cls.only(cls.whole, ~(mesh & many) | (cls.whole.name == cls.whole.names.index(("mesh", "SM_BroadTree_C"))))

    @staticmethod
    def only(snapshot, rows):
        b = copy.copy(snapshot)
        for f in ("name", "setting", "place", "item", "size"):
            setattr(b, f, getattr(b, f)[rows])
        return b

    def change(self, edit=None, keep=None, order=None):
        """The changes after edit(copy), with only the rows of keep, in another order."""
        b = self.only(self.a, np.arange(len(self.a.name)))
        b.names, b.settings = list(b.names), list(b.settings)
        if edit:
            edit(b)
        rows = np.arange(len(b.name)) if keep is None else np.flatnonzero(keep)
        if order is not None:
            rows = order.permutation(rows)
        return worlddiff.compare(self.a, self.only(b, rows))

    def row(self, category, name="", nth=0):
        found = [i for i, n in enumerate(self.a.names) if n[0] == category and name in n[1]]
        return int(np.flatnonzero(np.isin(self.a.name, found))[nth])

    def test_everything_placed_is_a_row(self):
        """Every actor the level builder spawns is there, every instance of a group too, and each knows its item."""
        w = island.load()
        want = sum(len(a.instances[1]) if a.instances else 1 for a in w.actors) + 1            # (and the world settings)
        self.assertEqual(len(self.whole.name), want)
        for i in np.random.default_rng(0).choice(np.flatnonzero(self.whole.item >= 0), 500, replace=False):
            it, (category, name) = w.items[self.whole.item[i]], self.whole.names[self.whole.name[i]]
            self.assertIn(category, ("mesh", "door"))
            self.assertEqual(it.mesh, name)
            np.testing.assert_allclose(w.matrix[self.whole.item[i]][0], self.whole.place[i, :3], atol=1e-6 if category == "mesh" else 200)

    def test_another_order_is_no_change(self):
        self.assertEqual(self.change(), [])
        n = len(self.whole.name)
        self.assertEqual(worlddiff.compare(self.whole, self.only(self.whole, np.random.default_rng(1).permutation(n))), [])

    def test_a_moved_and_turned_prop(self):
        """In one of 200 benches, whatever the order; and nothing else is named."""
        i = self.row("mesh", "SM_Bench", 3)

        def edit(b):
            b.place[i, 0] += 350
            b.place[i, 4] += 90
        found = self.change(edit, order=np.random.default_rng(2))
        self.assertEqual([(c.what, c.name, c.before) for c in found], [("moved", "SM_Bench", i)])
        self.assertEqual(found[0].detail, "350 cm east, turned 90 degrees clockwise")

    def test_small_things_and_noise(self):
        """A millimetre is noise; a centimetre is a move; half a degree and one percent of size are told."""
        i = self.row("mesh", "SM_Bench")
        for column, by, want in ((2, 0.1, None), (2, 1.0, "1.0 cm up"), (1, -4.0, "4.0 cm north"), (4, 0.5, "turned 0.5 degrees clockwise"),
                                 (4, 0.02, None), (4, 360.0, None)):
            def edit(b, column=column, by=by):
                b.place[i, column] += by
            self.assertEqual([c.detail for c in self.change(edit)], [want] if want else [], (column, by))

        def grow(b):
            b.place[i, 6:] *= 1.01
        self.assertEqual([c.detail for c in self.change(grow)], ["scaled by 1.01"])

    def test_removed_and_added(self):
        door = self.row("door", nth=7)
        keep = np.ones(len(self.a.name), bool)
        keep[door] = False
        found = self.change(keep=keep, order=np.random.default_rng(3))
        self.assertEqual([(c.category, c.what, c.before) for c in found], [("door", "removed", door)])
        found = worlddiff.compare(self.only(self.a, keep), self.a)              # the other way round
        self.assertEqual([(c.what, c.after) for c in found], [("added", door)])

    def test_settings_words_and_another_thing_in_its_place(self):
        lamp, sign, bench = self.row("lamp"), self.row("text", nth=9), self.row("mesh", "SM_Bench", 5)

        def edit(b):
            b.settings.append({**b.settings[b.setting[lamp]], "intensity": 1.0})
            b.setting[lamp] = len(b.settings) - 1
            b.names += [("text", "SALE"), ("mesh", "SM_Throne")]
            b.name[sign], b.name[bench] = len(b.names) - 2, len(b.names) - 1
        found = {c.category: c for c in self.change(edit)}
        self.assertEqual({k: (c.what, c.name) for k, c in found.items()},
                         {"lamp": ("changed", "PointLight"), "text": ("replaced", "SALE"), "mesh": ("replaced", "SM_Throne")})
        self.assertRegex(found["lamp"].detail, r"^intensity: \d[\d.]* -> 1.0$")
        self.assertIn('"SM_Bench" -> "SM_Throne"', found["mesh"].detail)

    def test_a_forest_that_moved(self):
        """1 000 trees each a little off are 1 000 moves, not 1 000 trees felled and planted; a few lines of the report."""
        trees = np.flatnonzero(self.a.name == self.a.names.index(("mesh", "SM_BroadTree_C")))
        self.assertGreater(len(trees), 700)
        off = np.random.default_rng(4).normal(0, 20, (len(trees), 2)) + 30

        def edit(b):
            b.place[trees, :2] += off
        found = self.change(edit, order=np.random.default_rng(5))
        self.assertEqual({(c.what, c.name) for c in found}, {("moved", "SM_BroadTree_C")})
        self.assertGreater(len(found), 0.98 * len(trees))
        self.assertGreater(sum(c.before == c.after for c in self.change(edit)), 0.97 * len(trees))
        events = changes.placed_events(self.a, self.a, [dataclasses.replace(c, after=c.before) for c in found])
        self.assertLess(len(events), 60)
        self.assertEqual(sum(e.count for e in events), len(found))

    def test_far_away_is_another_one(self):
        """A bench gone here and a new one a kilometre off were not carried there; but the one lighthouse beam was."""
        bench, beam = self.row("mesh", "SM_Bench"), self.row("environment", "DALighthouseBeam")

        def edit(b):
            b.place[bench, 0] += 100000
            b.place[beam, 0] += 100000
        # (two benches, so that the name is not unique among what is left)
        other = self.row("mesh", "SM_Bench", 1)

        def both(b):
            edit(b)
            b.place[other, 1] += 100000
        self.assertEqual(sorted((c.what, c.name) for c in self.change(both)),
                         [("added", "SM_Bench")] * 2 + [("moved", "DALighthouseBeam")] + [("removed", "SM_Bench")] * 2)


@needs_kernel
class MeshesAndMaterials(unittest.TestCase):
    """What the things are made of."""

    @classmethod
    def setUpClass(cls):
        w = cls.world = island.load()
        info = {n: {"key": w.meshes.keys[n], **w.meshes.info[n], **{k: e.get(k) for k in ("file", "folder", "collision", "nanite")}}
                for n, e in w.meshes.entry.items()}
        cls.a = mock.Mock(meshes=info, materials=w.materials)

    def meshes(self, name, other, change=None):
        """What is said when the file of a mesh holds the parts of other, changed."""
        b = mock.Mock(meshes={**self.a.meshes, name: {**self.a.meshes[other], "key": "new", "folder": self.a.meshes[name]["folder"]}})
        read = worlddiff.fbx.read

        def reading(path):
            parts = read(island.SOURCE / self.a.meshes[path.split(" ")[0]]["file"])
            return change(parts) or parts if change and path.endswith("after") else parts
        with mock.patch.object(worlddiff.fbx, "read", reading):
            return worlddiff.compare_meshes(self.a, b, lambda n: n, lambda n: f"{other} after")

    def test_the_same_mesh_exported_again(self):
        """An FBX holds the time it was written, its triangles come in another order and the last digits differ: other bytes, the
        same bench. A corner moved by a millimetre and a half is another one."""
        rng = np.random.default_rng(7)

        def again(parts, by=1e-4):
            for p in parts:
                order = rng.permutation(len(p.tris))
                p.verts = (p.verts + rng.uniform(-by, by, p.verts.shape)).astype(np.float32)
                p.tris, p.slot = p.tris[order], p.slot[order]
                for what in ("normals", "uvs", "colours"):
                    if len(getattr(p, what)):
                        setattr(p, what, getattr(p, what)[order])
        for name in ("SM_Bench", "SM_VendingMachine", "SM_HandCart"):
            self.assertEqual(self.meshes(name, name), {})
            self.assertEqual(self.meshes(name, name, again), {})

        def dent(parts):
            again(parts)
            parts[0].verts[0, 2] += 0.15
        self.assertRegex(self.meshes("SM_Bench", "SM_Bench", dent)["SM_Bench"]["text"][0], r"new, [1-9]\d* gone")

    def test_another_mesh(self):
        found = self.meshes("SM_VendingMachine", "SM_HandCart")["SM_VendingMachine"]
        text = "; ".join(found["text"])
        tris = [f"{self.a.meshes[n]['seen']:,}" for n in ("SM_VendingMachine", "SM_HandCart")]
        self.assertIn(f"{tris[0]} -> {tris[1]} triangles", text)
        for word in ("size ", "collision hull: ", "materials: +"):
            self.assertIn(word, text)

    def test_a_dent_in_a_big_building(self):
        """One wall of the academy pushed in by 20 cm: the report goes there and not to the middle of the building."""
        name = "SM_Academy_Interior"
        spot = {}

        def dent(parts):
            p = max((p for p in parts if not p.hull), key=lambda p: len(p.verts))
            p.verts = p.verts.copy()
            spot["at"] = p.verts[len(p.verts) // 3].copy()
            near = np.linalg.norm(p.verts - spot["at"], axis=1) < 5
            p.verts[near] += (20, 0, 0)
        found = self.meshes(name, name, dent)[name]
        lo, hi = map(np.array, found["spots"][0])
        self.assertTrue(np.all((spot["at"] > lo - 30) & (spot["at"] < hi + 30)), (spot, found))
        self.assertRegex(found["text"][0], r"triangles \(\d{1,3} new, \d{1,3} gone\)")

    def test_other_faces_and_shading(self):
        def paint(parts):
            p = next(p for p in parts if len(p.slots) > 1 and not p.hull)
            p.slot = (p.slot + 1) % len(p.slots)

        def smooth(parts):
            for p in parts:
                p.normals = -p.normals
        name = next(n for n, m in self.a.meshes.items() if m["folder"] == "Props" and len(m["slots"]) == 3)
        self.assertEqual(self.meshes(name, name, paint)[name]["text"], ["faces have other materials"])
        self.assertEqual(self.meshes("SM_Bench", "SM_Bench", smooth)["SM_Bench"]["text"], ["shading normals changed"])

    def test_materials(self):
        b = mock.Mock(materials={**self.world.materials, "M_New": {}, "M_WhiteWall": {**self.world.materials["M_WhiteWall"], "color": [1, 0, 0], "color_linear": [1, 0, 0]}})
        found = worlddiff.compare_materials(self.a, b)
        self.assertEqual({k: v["what"] for k, v in found.items()}, {"M_New": "added", "M_WhiteWall": "changed"})
        self.assertRegex(found["M_WhiteWall"]["text"], r"^color: \[.*\] -> \[1, 0, 0\]$")

    def test_textures(self):
        """The same picture saved again is no change; a tint is one, with how much."""
        from PIL import Image
        with tempfile.TemporaryDirectory() as tmp:
            a, b, c = (Path(tmp) / f"{n}.png" for n in "abc")
            picture = np.random.default_rng(0).integers(0, 200, (32, 32, 3), np.uint8)
            Image.fromarray(picture).save(a)
            Image.fromarray(picture).save(b, compress_level=0)
            Image.fromarray(picture + np.array([40, 0, 0], np.uint8)).save(c)
            self.assertNotEqual(a.read_bytes(), b.read_bytes())
            self.assertEqual(changes.compare_pictures(a, b), (None, ""))
            what, text = changes.compare_pictures(a, c)
            self.assertEqual(what, "changed")
            self.assertIn("100.0 % of its pixels, by up to 40 of 255", text)
            self.assertEqual(changes.compare_pictures(a, Path(tmp) / "none.png")[0], "removed")
        missing = {t for spec in self.world.materials.values() for t in worlddiff.textures_of(spec)
                   if not any((island.SOURCE / "Textures" / f"{t}{e}").is_file() for e in (".png", ".jpg"))}
        self.assertEqual(missing, set(), "a material names a texture that is no file: the names are not read right")


@needs_kernel
class Pictures(unittest.TestCase):
    """The places the report goes to show what changed."""

    def test_the_camera_sees_what_changed(self):
        """Eighteen things of every kind, all over the island: the chosen eye is in the open, near, and sees them."""
        w, snap = island.load(), worlddiff.Snapshot.of(island.load())
        rng = np.random.default_rng(6)
        kinds = np.array([c for c, _ in snap.names])[snap.name]
        rows = np.concatenate([rng.choice(np.flatnonzero(kinds == k), n, replace=False) for k, n in
                               (("mesh", 6), ("door", 4), ("lamp", 3), ("text", 3), ("student", 2))])

        class Here:
            @staticmethod
            def ask(what, *args):
                return mock.Mock(result=lambda: what(*args))
        places = [{"lo": snap.size[r, 0], "hi": snap.size[r, 1], "events": [], "before": [], "after": [(int(snap.item[r]), *snap.size[r], "")]} for r in rows]
        shots = changes.place_shots(Here, Here, places, snap)
        unseen = []
        for r, s in zip(rows, shots):
            seen = changes.judge(s.eye[None], s.after)[0]
            far = np.linalg.norm(s.eye - snap.size[r].mean(0)) / max(250.0, np.linalg.norm(np.ptp(snap.size[r], 0)))
            self.assertLess(far, 12, snap.where(s.eye))
            if seen < 0.2:
                unseen.append((snap.names[snap.name[r]], snap.where(snap.place[r, :3]), round(float(seen), 2)))
        self.assertLessEqual(len(unseen), 2, unseen)
        # a camera in the ground, and one that looks at the back of a wall, are refused or see nothing
        ground = w.zones[-1][2] * (1, 1, 0) + (0, 0, -3000)
        self.assertLessEqual(changes.judge(ground[None], shots[0].after)[0], 0)

    def test_a_look_at_a_place(self):
        """render.py --of, which the messages of all checks name: the place is in the middle, near and not hidden."""
        w = island.load()
        for mesh in ("SM_Bench", "SM_VendingMachine", "SM_LampPost"):
            i = next(k for k, it in enumerate(w.items) if it.mesh == mesh and w.mask[k] & island.SEEN)
            place = w.scene.bounds[i].mean(0).astype(float)
            v = render.best_view(place)
            far = np.linalg.norm(place - v.eye)
            hit = w.scene.rays(v.eye, v.axes[0], mask=island.SEEN, opaque=True)
            self.assertLess(far, 1500)
            self.assertGreater(hit.distance[0], far - 150, f"{w.name(hit.item[0])} hides {mesh}")

    def test_the_marks_and_the_difference(self):
        shot = changes.Shot("", np.zeros(3), np.eye(3)[[0, 1, 2]], 60.0, [])
        blank = np.full((90, 160, 3), 100, np.uint8)
        marked = changes.mark(blank, shot, [(-1, np.array([500, -50, -50]), np.array([600, 50, 50]), "")], changes.AFTER)
        ys, xs = np.nonzero((marked != 100).any(2))
        self.assertTrue(55 < xs.min() < 80 < xs.max() < 105 and 20 < ys.min() < 45 < ys.max() < 70, (xs.min(), xs.max(), ys.min(), ys.max()))
        other = blank.copy()
        other[10:19, 10:42] = 200
        picture, share = changes.difference(blank, other)
        self.assertAlmostEqual(share, 0.02, 3)
        self.assertTrue((picture[12, 12] == (255, 110, 0)).all() and np.ptp(picture[50, 50]) == 0)


@needs_kernel
class FromTheFilesToTheReport(unittest.TestCase):
    """The whole tool on a copy of the island's files with a bench moved, a door removed, a wall painted and a mesh replaced."""

    def plant(self, root):
        data = root / changes.WORLD[0] / "Data"
        for folder in changes.WORLD:
            for at, _, files in os.walk(changes.REPO / folder):
                if "__pycache__" not in at:
                    target = root / Path(at).relative_to(changes.REPO)
                    target.mkdir(parents=True, exist_ok=True)
                    for f in files:
                        changes.link(Path(at) / f, target / f)
        def put(path, raw):
            path.unlink()                                               # (never into the file it is a link to)
            path.write_bytes(raw)
        layout = json.loads((data / "layout.json").read_text(encoding="utf-8"))
        bench = min(layout["instances"]["SM_Bench"]["items"])                    # (the westernmost, wherever it is in the list)
        bench[0] += 350
        door = layout["doors"].pop(100)
        layout["instances"] = dict(reversed(layout["instances"].items()))
        put(data / "layout.json", json.dumps(layout).encode())
        materials = json.loads((data / "materials.json").read_text(encoding="utf-8"))
        materials["M_WhiteWall"].update(color=[0.8, 0.3, 0.3], color_linear=[0.6, 0.07, 0.07])
        put(data / "materials.json", json.dumps(materials).encode())
        props = data.parent / "Meshes" / "Props"
        put(props / "SM_VendingMachine.fbx", (props / "SM_HandCart.fbx").read_bytes())
        return door["mesh"], bench[:3], [f"{changes.WORLD[0]}/{n}" for n in ("Data/layout.json", "Data/materials.json", "Meshes/Props/SM_VendingMachine.fbx")]

    def test_report(self):
        with tempfile.TemporaryDirectory(dir=cxx.cache_dir("refs")) as tmp, mock.patch.object(changes, "LOOK", (240, 135)):
            door, bench, changed = self.plant(Path(tmp))
            sides = changes.Side(changes.REPO), changes.Side(tmp)
            try:
                r, pictures = changes.examine(*sides, "before", "after", changed, places=5, usual=lambda v: "classroom" in v.name)
            finally:
                for s in sides:
                    s.pool.shutdown()
        said = {(e["what"], e["kind"], e["name"], e["count"]) for e in r["events"]}
        farther = {s for s in said if s[:3] == ("changed", "mesh", "SM_VendingMachine")}     # (of another size: drawn to another distance)
        self.assertTrue(farther)
        said -= farther
        self.assertEqual(said, {("moved", "mesh", "SM_Bench", 1), ("removed", "door", door, 1), ("changed", "material", "M_WhiteWall", 1),
                                ("changed", "mesh file", "SM_VendingMachine", 1)})
        self.assertFalse(r["same"])
        self.assertEqual(r["complaints"], [])
        cost = {metric: after - before for part, _, metric, before, after in r["cost"] if part == "totals"}
        self.assertEqual((cost["actors"], cost["instances"]), (-1, -1))
        self.assertGreater(cost["mesh_triangles"], 1000)
        self.assertIn("scene_academy_classroom_camera", r["views"])
        self.assertEqual(len(pictures), 5)                               # (one of them of the machines that are drawn farther)
        for shot, _, _, _, share in pictures:
            self.assertGreater(share, 0.005, f"the picture of {shot.title} does not show {[e.name for e in shot.events]}")
        text, page = changes.as_text(r), changes.page(r, pictures)
        self.assertRegex(text, rf"moved    mesh SM_Bench at [a-z_ ]+ \({bench[0]:.0f}, {bench[1]:.0f}, -?\d+\): 350 cm east")
        self.assertEqual(page.count("data:image/jpeg;base64,"), 15)
        self.assertEqual(re.findall(r"(?:src|href)=['\"](?!data:)|https?://|url\(|@import", page), [], "the report must need nothing from outside")
        self.assertIn("prefers-color-scheme:dark", page)


@needs_kernel
class CommandLine(unittest.TestCase):
    """What git says changed, and what the caller is told."""

    def run_tool(self, *args):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            status = changes.main(list(args))
        return status, out.getvalue()

    def needs_git(self):
        if subprocess.run(["git", "-C", str(changes.REPO), "rev-parse", "HEAD"], capture_output=True).returncode:
            self.skipTest("this copy of the project is no git repository")

    def test_nothing_changed_is_said_at_once(self):
        """No file of the island differs: the answer comes without building anything."""
        with mock.patch.object(changes, "differing", lambda *_: ["README.md", f"{changes.GAME}/Source/{changes.GAME}/Private/DADoor.cpp"]), \
                mock.patch.object(changes, "Side", side_effect=AssertionError("built for nothing")):
            status, text = self.run_tool()
            self.assertEqual(status, 0)
            self.assertIn("The island is the same", text)
            self.assertIn("DADoor.cpp", text, "what only the engine can show has to be named")
            status, text = self.run_tool("--json", "-")
            self.assertTrue(json.loads(text)["same"])

    def test_a_ref_that_is_none(self):
        self.needs_git()
        status, text = self.run_tool("no-such-commit", "--json", "-")
        self.assertEqual(status, 2)
        self.assertIsNone(json.loads(text)["same"])
        self.assertIn("no-such-commit", json.loads(text)["text"])

    def test_the_files_of_a_commit(self):
        """A checkout has the commit's own content for what the working tree changed, and leaves nothing behind."""
        self.needs_git()
        name = f"{changes.WORLD[0]}/Data/terrain_layers.json"
        with mock.patch.object(changes, "differing", lambda *_: [name]), changes.checkout("HEAD") as root:
            self.assertEqual((root / name).read_bytes(), changes.git("show", f"HEAD:{name}"))
            self.assertFalse((root / name).is_symlink())
            self.assertTrue((root / changes.WORLD[0] / "Data" / "layout.json").is_file())
            self.assertGreater(len(list((root / changes.WORLD[0] / "Meshes").rglob("*.fbx"))), 500)
        self.assertFalse(root.exists())


if __name__ == "__main__":
    unittest.main()
