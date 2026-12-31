"""The exported meshes, their materials and textures, looked at one by one before anybody sees them in the game: nothing
empty, inside out, without a texture, flickering or untouchable. What each rule protects the player from stands in
Tools/worldtest/meshfaults.py; the measuring is in meshfacts.py, and fbx.py, which reads the files, is tested here too."""

import json
import struct
import sys
import tempfile
import textwrap
import unittest
import zlib
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "worldtest")]
import cxx  # noqa: E402
import fbx  # noqa: E402

if cxx.compiler():
    import island
    import masters
    import meshfacts
    import meshfaults
    from findings import Findings, Nearly

SOURCE = HERE.parents[1] / "DuelAcademyIsland" / "Source"


def game_code():
    return "\n".join(p.read_text(encoding="utf-8-sig") for p in SOURCE.rglob("*.cpp"))


@unittest.skipUnless(cxx.compiler(), "no C++ compiler")
class IslandMeshTests(unittest.TestCase):
    """Every mesh of assets.json."""

    @classmethod
    def setUpClass(cls):
        cls.world = island.load()
        cls.facts = meshfacts.of(cls.world)
        cls.entry = cls.world.meshes.entry
        cls.placed = {i.mesh for i in cls.world.items}
        cls.drawn = {i.mesh for i in cls.world.items if not i.actor.hidden}
        cls.stops = {a.instances[0].name for a in cls.world.of("DAInstancedScatter") if a.instances[4]}

    def test_no_mesh_has_a_fault_nobody_knows_of(self):
        from duel_academy import mesh_rules           # (island.palette_key has put the scripts on the path)
        made, found = masters.built()["materials"], Findings("assets", meshfaults.RULES)
        for name, facts in self.facts.items():
            for rule, what, detail in meshfaults.faults(
                    name, self.entry[name], facts, made, self.world.materials, collides=name in self.stops,
                    seen=name in self.drawn or name not in self.placed, exact_uvs=mesh_rules.needs_exact_uvs(self.entry[name])):
                found.add(rule, what, detail)
        found.verify(self)

    def test_every_mesh_is_used_somewhere(self):
        """A mesh nobody places is work that got lost, or 20 MB of dead weight in the package."""
        found, code = Findings("assets", {"unused": "it is work that got lost, or dead weight in the package"}), game_code()
        for name in self.entry:
            if name not in self.placed and f'"{name}"' not in code:
                found.add("unused", name, "no actor has it and no C++ names it")
        found.verify(self)

    def test_no_mesh_grew_or_shrank_unnoticed(self):
        """A modifier applied twice makes the frame rate, half a building that is gone makes the player, suffer. After a
        change that is meant: python Tools/worldtest/meshfacts.py --budget"""
        budget = json.loads(meshfacts.BUDGET.read_text(encoding="utf-8"))
        now = {n: sum(s["tris"] for s in f["seen"]) for n, f in self.facts.items()}
        self.assertEqual(over_budget(now, budget), [], "\nmeshes that grew or shrank by more than 15 %, came or went. If that is meant: "
                         "python Tools/worldtest/meshfacts.py --budget")


def over_budget(now, budget):
    """What changed by more than 15 % and 200 triangles, and what is on one side only."""
    out = [f"{n}: {budget[n]} -> {now[n]} triangles" for n in now if n in budget
           and abs(now[n] - budget[n]) > max(200, 0.15 * budget[n])]
    return out + [f"{n}: new, not in the table" for n in now if n not in budget] + [f"{n}: gone" for n in budget if n not in now]


# --------------------------------------------------------------------------- planted faults
def box(name="SM_Box", size=(100.0, 80.0, 120.0), at=(0.0, 0.0, 60.0), slot="M_Wall", cut=()):
    """A box as fbx.read() returns one, faces outwards; cut: faces left out (0 .. 5: -x +x -y +y -z +z)."""
    c = np.array([[(i >> k & 1) - 0.5 for k in range(3)] for i in range(8)]) * size + at
    quads = [(0, 4, 6, 2), (1, 3, 7, 5), (0, 1, 5, 4), (2, 6, 7, 3), (0, 2, 3, 1), (4, 5, 7, 6)]
    tris, uvs, normals = [], [], []
    for i, (a, b, d, e) in enumerate(quads):
        if i not in cut:
            tris += [(a, b, d), (a, d, e)]
            uvs += [[(0, 0), (1, 0), (1, 1)], [(0, 0), (1, 1), (0, 1)]]
            n = np.zeros(3)
            n[i // 2] = 1 if i % 2 else -1
            normals += [[n] * 3] * 2
    return fbx.Part(name, c.astype(np.float32), np.array(tris, np.int32), np.array(normals, np.float32), np.array(uvs, np.float32),
                    np.zeros((0, 3, 4), np.float32), np.zeros(len(tris), np.int32), [slot], 1)


@unittest.skipUnless(cxx.compiler(), "no C++ compiler")
class PlantedFaultTests(unittest.TestCase):
    """Every rule sees its fault, and nothing else, in a box that is otherwise in order."""

    PALETTE = {"M_Wall": {"kind": "opaque", "detail": "Plaster"}, "M_Other": {"kind": "opaque"}, "M_Road": {"kind": "road"},
               "M_Glass": {"kind": "glass"}, "M_Leaf": {"kind": "foliage"}}
    PLAIN = {"two_sided": False, "see_through": False, "uv": [0], "colours": False}
    MADE = {"M_Wall": PLAIN, "M_Other": {**PLAIN, "uv": []}, "M_Road": {**PLAIN, "uv": [], "colours": True},
            "M_Glass": {**PLAIN, "two_sided": True, "see_through": True, "uv": []}, "M_Leaf": {**PLAIN, "two_sided": True, "uv": []}}

    def rules(self, parts, name="SM_Box", folder="Props", **more):
        entry = {"folder": folder, "collision": "simple", "nanite": more.pop("nanite", False)}
        facts = meshfacts.measure(parts, self.PALETTE)
        return {r for r, _, d in meshfaults.faults(name, entry, facts, self.MADE, self.PALETTE, **more) if not isinstance(d, Nearly)}

    def assertFault(self, rule, parts, *also, **more):
        self.assertEqual(self.rules(parts, **more), {rule, *also})

    def hull(self, name="UCX_SM_Box_00", **more):
        return box(name, slot="None", **more)

    def test_a_sound_box_has_none(self):
        self.assertEqual(self.rules([box(), self.hull()], collides=True), set())
        self.assertEqual(self.rules([box(at=(0, 0, -60)), ]), set(), "a lamp hangs from its origin")
        self.assertEqual(self.rules([box("SM_Door_x_100x120", (100, 8, 119), (50, 0, 60))], "SM_Door_x_100x120", "Doors"), set())

    def test_numbers_and_empty_parts(self):
        for field, value in (("verts", np.nan), ("normals", np.inf), ("uvs", np.nan)):
            p = box()
            getattr(p, field).reshape(-1)[5] = value
            self.assertFault("numbers", [p])
        p = box()
        p.tris[3, 1] = 8
        self.assertFault("numbers", [p])
        p = box()
        p.slot[2] = 1
        self.assertFault("numbers", [p])
        self.assertFault("empty", [box(cut=range(6))])
        self.assertFault("empty", [self.hull()])
        p = box()
        p.slots.append("M_Other")
        self.assertFault("empty", [p])

    def test_triangles(self):
        p = box()
        p.tris[:10, 2] = p.tris[:10, 1]
        self.assertIn("thin", self.rules([p]))

        def twice(slot, turned):
            p = box()
            extra = p.tris[:2][:, [0, 2, 1]] if turned else p.tris[:2][:, [1, 2, 0]]
            p.tris = np.concatenate([p.tris, extra])
            p.normals = np.concatenate([p.normals, p.normals[:2] * (-1 if turned else 1)])
            p.uvs = np.concatenate([p.uvs, p.uvs[:2][:, [0, 2, 1] if turned else [1, 2, 0]]])
            p.slot = np.append(p.slot, [slot] * 2).astype(np.int32)
            p.slots = ["M_Wall", "M_Other"][:slot + 1]
            return self.rules([p])
        self.assertEqual(twice(1, False), {"flicker"})
        self.assertEqual(twice(1, True), set(), "a sheet with a face for either side")
        self.assertEqual(twice(0, False), set(), "the same material twice is seen by nobody")
        p = box()
        k = 420
        p.tris, p.normals, p.uvs, p.slot = (np.concatenate([a] * k) for a in (p.tris, p.normals, p.uvs, p.slot))
        self.assertFault("triangles", [p], folder="Characters")

    def test_normals(self):
        p = box()
        p.normals[:2] *= -1
        self.assertFault("normals", [p])
        p.slots = ["M_Leaf"]
        self.assertEqual(self.rules([p]), set(), "leaves are lit from both sides")
        p = box()
        p.normals = np.zeros((0, 3, 3), np.float32)
        self.assertFault("normals", [p])

    def test_texture_coordinates_and_colours(self):
        p = box()
        p.uvs, p.uv_sets = np.zeros((0, 3, 2), np.float32), 0
        self.assertFault("uv missing", [p])
        p.slots = ["M_Other"]
        self.assertEqual(self.rules([p]), set(), "a plain colour needs none")
        p = box()
        p.uvs[:, :, 1] = 0.5
        self.assertFault("uv collapsed", [p])
        p = box(size=(400, 400, 400), at=(0, 0, 200))
        p.uvs = p.uvs * 0.11 + 300.03
        self.assertFault("uv torn", [p])
        self.assertEqual(self.rules([p], exact_uvs=True), set())
        self.assertEqual(self.rules([p], nanite=True), set())
        self.assertEqual(self.rules([p], seen=False), set())
        p = box(slot="M_Road")
        self.assertFault("colours missing", [p])
        p.colours = np.ones((12, 3, 4), np.float32)
        self.assertEqual(self.rules([p]), set())

    def test_slots_and_names(self):
        self.assertFault("slot", [box(slot="M_Wahl")])
        self.assertFault("nanite", [box(slot="M_Glass")], nanite=True)
        self.assertFault("names", [box(), self.hull("UCX_SM_Bocks_00")])
        self.assertFault("names", [box(), self.hull("UCX_SM_Box_collision")])
        p = box()
        p.slots = [f"M_{i}" for i in range(70)]
        self.assertIn("slots", self.rules([p]))

    def test_hulls(self):
        self.assertFault("hull", [box(), self.hull(cut=[3])])
        p = self.hull()
        p.tris = p.tris[:, ::-1].copy()
        self.assertFault("hull", [box(), p])
        p = self.hull()                                                      # one side pulled into the middle
        p.verts = np.vstack([p.verts, [(0, 0, 60)]]).astype(np.float32)
        p.tris = np.array([t for i, t in enumerate(p.tris.tolist()) if i not in (2, 3)]
                          + [(1, 3, 8), (3, 7, 8), (7, 5, 8), (5, 1, 8)], np.int32)
        self.assertIn("hull", self.rules([box(), p]))
        self.assertFault("hull missing", [box()], collides=True)
        self.assertFault("walk through", [box(size=(300, 80, 120)), self.hull(size=(60, 80, 120))])
        self.assertFault("invisible wall", [box(), self.hull(size=(400, 80, 120))])
        # the post stands beside its hull
        self.assertFault("walk through", [box(size=(20, 20, 180), at=(0, 0, 90)), self.hull(size=(20, 20, 180), at=(70, 0, 90))],
                         "invisible wall")

    def test_shell(self):
        self.assertFault("hole", [box(cut=[1])])
        self.assertEqual(self.rules([box(cut=[4])]), set(), "nobody looks at the foot of what stands on the ground")
        roof, post = box(size=(200, 200, 60), at=(0, 0, 200), cut=[4]), box(size=(8, 8, 200), at=(0, 0, 100))
        roof.verts, roof.tris = np.vstack([roof.verts, post.verts]), np.vstack([roof.tris, post.tris + 8])
        roof.normals, roof.uvs = np.concatenate([roof.normals, post.normals]), np.concatenate([roof.uvs, post.uvs])
        roof.slot = np.zeros(len(roof.tris), np.int32)
        self.assertFault("hole", [roof])                                     # an umbrella without an underside
        p = box(size=(100, 4, 120))
        p.tris, p.normals = p.tris[:, ::-1].copy(), -p.normals
        self.assertIn("inside out", self.rules([p]))

    def test_place_and_size(self):
        self.assertFault("pivot", [box(at=(300, 0, 60))])
        self.assertFault("pivot", [box(at=(0, 0, 0))])
        self.assertFault("pivot", [box(at=(0, 0, 90))])
        self.assertFault("size", [box(size=(1, 0.8, 1.2), at=(0, 0, 0.6))])
        self.assertFault("pivot", [box("SM_Door_x_100x120", (100, 8, 119), (0, 0, 60))], name="SM_Door_x_100x120", folder="Doors")

    def test_the_triangle_table(self):
        budget = {"a": 1000, "b": 1000, "c": 1000, "d": 50}
        self.assertEqual(over_budget({"a": 1150, "b": 850, "c": 1100, "d": 200}, budget), [])
        self.assertEqual([t.split(":")[0] for t in over_budget({"a": 1300, "b": 700, "e": 5, "d": 50}, budget)], ["a", "b", "e", "c"])

    def test_no_rule_is_left_untested(self):
        source = Path(__file__).read_text(encoding="utf-8").split("class PlantedFaultTests")[1]
        for rule in meshfaults.RULES:
            self.assertRegex(source, rf'(assertFault\(|assertIn\(|\{{)"{rule}"', rule)


# --------------------------------------------------------------------------- textures
def texture_names(palette):
    """{texture a palette entry asks for: entries}, as materials.build_instances() spells it."""
    out = {}
    for name, m in palette.items():
        asked = [m[k] for k in ("base", "normal", "orm", "texture") if m.get(k) and isinstance(m[k], str)]
        if m.get("detail"):
            asked += [f"T_{m['detail']}_D", f"T_{m['detail']}_N"]
        for t in asked:
            out.setdefault(t, []).append(name)
    return out


def bad_picture(path, size=None):
    """What is wrong with a texture file, or None."""
    from PIL import Image
    if size is None:
        try:
            with Image.open(path) as im:
                size = im.size
        except OSError as e:
            return f"unreadable: {e}"
    if any(n & (n - 1) for n in size):
        return f"{size[0]} x {size[1]} is no power of two: no mip maps, so it glitters far away and is never streamed"
    if max(size) > 4096 or min(size) < 4:
        return f"{size[0]} x {size[1]}"
    return None


@unittest.skipUnless(cxx.compiler(), "no C++ compiler")                       # (masters.py keeps its answer with the kernel's)
class TextureTests(unittest.TestCase):
    """A texture that is missing is no error in the editor's log: the surface is only plain, or grey."""

    @classmethod
    def setUpClass(cls):
        cls.files = masters.texture_files()
        cls.palette = json.loads((masters.DATA / "materials.json").read_text(encoding="utf-8"))

    def test_every_texture_a_material_names_is_there(self):
        asked = texture_names(self.palette)
        self.assertGreater(len(asked), 100)
        self.assertEqual({t: m[:3] for t, m in asked.items() if t not in self.files}, {},
                         "\nmaterials.json names textures that are no file below SourceAssets/Textures: {texture: materials that want it}")
        self.assertEqual(texture_names({"M": {"detail": "Bark", "base": "x/T"}}), {"x/T": ["M"], "T_Bark_D": ["M"], "T_Bark_N": ["M"]})

    def test_textures_have_a_sound_size(self):
        found = Findings("assets", ["texture"])
        for name, path in self.files.items():
            if wrong := bad_picture(path):
                found.add("texture", name, wrong)
        found.verify(self)
        self.assertIsNone(bad_picture("", (1024, 512)))
        for size in ((1000, 512), (8192, 8192), (2, 2)):
            self.assertTrue(bad_picture("", size))

    def test_a_damaged_picture_is_noticed(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "T.png"
            path.write_bytes(b"\x89PNG\r\n\x1a\n" + bytes(20))
            self.assertIn("unreadable", bad_picture(path))


# --------------------------------------------------------------------------- the FBX reader
def fbx_file(version=7400, packed=True, mapping=b"ByPolygonVertex", move=(0.0, 0.0, 0.0)):
    """A binary FBX of a square and a triangle, written by the published layout of the format, not by fbx.py."""
    head = "<QQQ" if version >= 7500 else "<III"

    def prop(v):
        if isinstance(v, np.ndarray):
            raw = v.tobytes()
            body = zlib.compress(raw) if packed else raw
            return {"d": b"d", "i": b"i"}[v.dtype.char] + struct.pack("<III", len(v), packed, len(body)) + body
        if isinstance(v, bytes):
            return b"S" + struct.pack("<I", len(v)) + v
        return b"D" + struct.pack("<d", v) if isinstance(v, float) else b"L" + struct.pack("<q", v)

    def write(at, name, *props, kids=()):
        body = b"".join(map(prop, props))
        start = struct.calcsize(head) + 1 + len(name)
        inner = b""
        for k in kids:
            inner += write(at + start + len(body) + len(inner), k[0], *k[1], kids=k[2])
        if kids:
            inner += bytes(struct.calcsize(head) + 1)
        return struct.pack(head, at + start + len(body) + len(inner), len(props), len(body)) + bytes([len(name)]) + name + body + inner

    def n(name, *props, kids=()):
        return name, props, kids
    points = np.array([(0, 0, 0), (1, 0, 0), (1, 2, 0), (0, 2, 0), (.5, 3, 0)], float)
    square = [0, 1, 2, ~3]
    corners = np.array(square + [3, 2, ~4], np.int32)                         # a square and a triangle on top of it
    count = len(corners) if mapping == b"ByPolygonVertex" else len(points)
    normals = np.tile([0.0, 0.0, 1.0], count)
    uv = np.array([(0, 0), (1, 0), (1, 1), (0, 1), (.5, 1.5)], float)
    layers = [
        n(b"LayerElementNormal", 0, kids=[n(b"MappingInformationType", mapping), n(b"ReferenceInformationType", b"Direct"),
                                          n(b"Normals", normals)]),
        n(b"LayerElementUV", 0, kids=[n(b"MappingInformationType", b"ByPolygonVertex"), n(b"ReferenceInformationType", b"IndexToDirect"),
                                      n(b"UV", uv.ravel()), n(b"UVIndex", np.array([0, 1, 2, 3, 3, 2, 4], np.int32))]),
        n(b"LayerElementMaterial", 0, kids=[n(b"MappingInformationType", b"ByPolygon"), n(b"ReferenceInformationType", b"IndexToDirect"),
                                            n(b"Materials", np.array([1, 0], np.int32))])]
    place = [n(b"Properties70", kids=[n(b"P", b"Lcl Translation", b"Lcl Translation", b"", b"A", *move)])]
    objects = [
        n(b"Geometry", 11, b"SM_T\x00\x01Geometry", b"Mesh", kids=[n(b"Vertices", points.ravel()), n(b"PolygonVertexIndex", corners), *layers]),
        n(b"Geometry", 12, b"UCX\x00\x01Geometry", b"Mesh", kids=[n(b"Vertices", points.ravel()), n(b"PolygonVertexIndex", corners)]),
        n(b"Model", 21, b"SM_T\x00\x01Model", b"Mesh", kids=place), n(b"Model", 22, b"UCX_SM_T_00\x00\x01Model", b"Mesh"),
        n(b"Material", 31, b"M_A\x00\x01Material", b""), n(b"Material", 32, b"M_B\x00\x01Material", b"")]
    links = [n(b"C", b"OO", a, b) for a, b in ((21, 0), (22, 0), (11, 21), (12, 22), (31, 21), (32, 21))]
    out = b"Kaydara FBX Binary  \x00\x1a\x00" + struct.pack("<I", version)
    for name, kids in ((b"Objects", objects), (b"Connections", links)):
        out += write(len(out), name, kids=kids)
    return out + bytes(struct.calcsize(head) + 1) + bytes(160)


class FbxReaderTests(unittest.TestCase):
    """Everything the tests say about the meshes rests on this reader."""

    def read(self, data):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "t.fbx"
            path.write_bytes(data)
            return fbx.read(path)

    def test_a_file_written_by_hand(self):
        for version in (7400, 7700):
            for packed in (True, False):
                for mapping in (b"ByPolygonVertex", b"ByVertice"):
                    with self.subTest(version=version, packed=packed, mapping=mapping):
                        seen, hull = self.read(fbx_file(version, packed, mapping))
                        self.assertEqual((seen.name, hull.name, seen.hull, hull.hull), ("SM_T", "UCX_SM_T_00", False, True))
                        np.testing.assert_allclose(seen.verts[2], (100, -200, 0))                   # metres north to cm south
                        self.assertEqual(sorted(map(sorted, seen.tris.tolist())), [[0, 1, 2], [0, 2, 3], [2, 3, 4]])
                        c = seen.verts[seen.tris]
                        self.assertTrue((np.cross(c[:, 1] - c[:, 0], c[:, 2] - c[:, 0])[:, 2] > 0).all(), "faces still look up")
                        np.testing.assert_allclose(seen.normals, np.broadcast_to((0, 0, 1), (3, 3, 3)))
                        self.assertEqual([seen.slots[s] for s in seen.slot], ["M_B", "M_B", "M_A"])
                        want = {0: (0, 0), 1: (1, 0), 2: (1, 1), 3: (0, 1), 4: (.5, 1.5)}
                        for t, uv in zip(seen.tris, seen.uvs):
                            for v, got in zip(t, uv):
                                np.testing.assert_allclose(got, want[int(v)])
                        self.assertEqual((seen.uv_sets, hull.uv_sets, len(hull.normals), len(seen.colours)), (1, 0, 0, 0))

    def test_a_file_that_stops_short_is_an_error(self):
        data = fbx_file()
        end = len(data) - 160 - 13                                            # (what follows is only the footer)
        for cut in [0, 10, 26, 30, *range(40, end, 37), end - 1]:
            with self.subTest(cut=cut), self.assertRaises(fbx.FbxError):
                self.read(data[:cut])
        self.assertEqual(len(self.read(data)), 2)

    def test_damage_and_a_moved_object_are_errors(self):
        data = bytearray(fbx_file())
        at = data.index(b"\x78\x9c") + 6
        data[at:at + 8] = bytes(8)
        with self.assertRaises(fbx.FbxError):
            self.read(bytes(data))
        with self.assertRaisesRegex(fbx.FbxError, "Lcl Translation"):
            self.read(fbx_file(move=(1.0, 0.0, 0.0)))
        with self.assertRaises(fbx.FbxError):
            self.read(b"; FBX 7.4.0 project file" + bytes(100))


@cxx.needs_bpy("that the FBX reader returns what Blender exported")
class FbxFromBlenderTests(unittest.TestCase):
    """The same through the island's real exporter."""

    SCRIPT = """
        import sys, bpy
        out = sys.argv[-1]
        sys.path.insert(0, sys.argv[-2])
        from dai import blend
        def add(name, verts, faces, mats, slot=None):
            me = bpy.data.meshes.new(name); me.from_pydata(verts, [], faces); o = bpy.data.objects.new(name, me)
            bpy.context.scene.collection.objects.link(o)
            for m in mats: me.materials.append(bpy.data.materials.new(m))
            if slot: me.polygons.foreach_set("material_index", slot)
            uv = me.uv_layers.new(name="UVMap")
            for l in me.loops: uv.data[l.index].uv = me.vertices[l.vertex_index].co[:2]
            return o
        v = [(0, 0, 0), (3, 0, 0), (3, 2, 0), (0, 2, 0), (1, 1, 4)]
        a = add("SM_Probe", v, [(3, 2, 1, 0), (0, 1, 4), (1, 2, 4), (2, 3, 4), (3, 0, 4)], ["M_A", "M_B"], [0, 1, 1, 1, 1])
        b = add("UCX_SM_Probe_00", v, [(3, 2, 1, 0), (0, 1, 4), (1, 2, 4), (2, 3, 4), (3, 0, 4)], [])
        blend.export_fbx([a, b], out)
    """

    def test_what_blender_exports_is_what_is_read(self):
        with tempfile.TemporaryDirectory() as tmp:
            script, out = Path(tmp) / "probe.py", Path(tmp) / "probe.fbx"
            script.write_text(textwrap.dedent(self.SCRIPT), encoding="utf-8")
            run = cxx.run_bpy(script, HERE.parent, out)
            self.assertTrue(out.exists(), run.stdout + run.stderr)
            parts = {p.name: p for p in fbx.read(out)}
        self.assertEqual(set(parts), {"SM_Probe", "UCX_SM_Probe_00"})
        p = parts["SM_Probe"]
        np.testing.assert_allclose(np.ptp(p.verts, axis=0), (300, 200, 400), atol=0.01)
        np.testing.assert_allclose(p.verts[p.verts[:, 2] > 399][0], (100, -100, 400), atol=0.01)
        c = p.verts[p.tris].astype(float)
        self.assertAlmostEqual(np.einsum("tc,tc->t", c[:, 0], np.cross(c[:, 1], c[:, 2])).sum() / 6, 3 * 2 * 4 / 3 * 1e6, delta=10)
        front = np.cross(c[:, 1] - c[:, 0], c[:, 2] - c[:, 0])
        self.assertTrue((np.einsum("tkc,tc->tk", p.normals, front) > 0).all())
        np.testing.assert_allclose(p.uvs, c[..., :2] * (0.01, -0.01), atol=1e-4)
        self.assertEqual([p.slots[s] for s in p.slot], ["M_A"] * 2 + ["M_B"] * 4)


if __name__ == "__main__":
    unittest.main()
