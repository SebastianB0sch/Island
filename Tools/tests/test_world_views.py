"""What the player sees, without starting the game: every view of the camera tour, every scene camera, every arrival, every
place with buildings from outside, the inside of every room from both sides of its doors, and every road.

What is known and accepted stands in Tools/worldtest/accepted/views.json. A fault is keyed by mesh and material, with the place
that shows most of it; look at one with

    python Tools/worldtest/render.py --at X Y Z --yaw A --show faults
"""

import math
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import cxx  # noqa: E402

if cxx.compiler():
    sys.path.insert(0, str(HERE.parent / "worldtest"))
    import engine
    import golden
    import island
    import kernel
    import render
    import sight
    import uvs
    import views
    from findings import Findings, Nearly

BUILT = unittest.skipUnless(cxx.compiler(), "no C++ compiler: the geometry kernel of the world tests cannot be built")


def yaw_pitch(d):
    return f"yaw {math.degrees(math.atan2(d[1], d[0])):.0f} pitch {math.degrees(math.asin(np.clip(d[2], -1, 1))):.0f}"


def place_name(world, point):
    """(Not the mesh: which of two surfaces in one plane is in front is a matter of rounding.)"""
    return world.where(point).split(" (")[0]


def report(found, rule, world, shots, key, enough, place):
    """Add groups of pixels to the ledger: a new one counts from `enough` steradian on, a known one as long as it is there at
    all, so that a fault at the limit does not come and go with every bush."""
    for what, (size, view, d) in sight.groups(world, shots, key).items():
        detail = f"{size:.3f} sr in all, most from {place(view)} looking {yaw_pitch(d)}"
        found.add(rule, what, detail if size >= enough else Nearly(detail))


MEANS = {
    "vanishes": "a one-sided surface is seen from behind, where the engine does not draw it: one looks through it. "
                "Turn the faces, or make the material two-sided",
    "flickers": "two surfaces of different material lie in one plane and fight for every pixel. "
                "Move one by half a centimetre, or cut the hidden one away",
    "no material": "a surface whose slot is not in materials.json is a grey checker in the game",
    "void": "one looks out of the world: below or behind this place there is neither ground, sea nor wall",
    "camera": "the camera of a scene or of a view stands in something, or right in front of it",
    "inside": "the eyes of somebody who comes through this door are in a wall or a cupboard",
    "open": "from this room one sees the outdoors where there is no window: a wall or a ceiling is missing",
    "sun": "the sun shines through a ceiling or wall into the room, as nothing there has a face to the outside. Close it with a roof or a two-sided material",
}


def meaning(rule):
    """The rule with what it means, for the message."""
    return {rule: MEANS[rule.rsplit(" (", 1)[0]]}


# --------------------------------------------------------------------------- the pictures of views.py
class ViewChecks:
    """GROUP: a group of golden.GROUPS."""
    GROUP = ""
    MISSING, FLICKER = 0.004, 0.004                            # steradian; a whole picture has 1.05

    @classmethod
    def setUpClass(cls):
        cls.world = island.load()
        # (a camera that touches a surface sees the one or the other side of it, as the rounding goes: test_no_camera_is_inside_
        # something reports it, and its picture says nothing)
        cls.all_views = golden.GROUPS[cls.GROUP](cls.world)
        cls.near = sight.touching(cls.world, cls.all_views)
        cls.views = [v for v, t in zip(cls.all_views, cls.near.hit) if not t]
        cls.pictures = {v: golden.take(cls.world, v, sun=False) for v in cls.views}
        cls.shots = sight.join([SimpleNamespace(
            px=px.ravel(), dir=(d := sight.directions(v.axes, v.fov, golden.SIZE)).reshape(-1, 3), view=np.full(px.size, i),
            solid=((2 * math.tan(math.radians(v.fov) / 2) / golden.SIZE[0]) ** 2 * (d @ v.axes[0]) ** 3).ravel(),
            eye=np.broadcast_to(v.eye, (px.size, 3))) for i, (v, px) in enumerate(cls.pictures.items())])

    def check(self, rule, shots, key, enough):
        rule = f"{rule} ({self.GROUP})"
        found = Findings("views", meaning(rule))
        report(found, rule, self.world, shots, key, enough, lambda i: f"{self.views[i].name} {self.world.where(self.views[i].eye)}")
        found.verify(self)

    def test_nothing_vanishes(self):
        """The engine does not draw a one-sided surface from behind: a wall, an awning or a box is simply not there, and one
        sees through it."""
        gone = sight.vanishing(self.world, self.shots)
        self.check("vanishes", gone, sight.surface(self.world, gone), self.MISSING)

    def test_nothing_flickers(self):
        """Two surfaces of different material in one plane: they fight for every pixel and flicker when the camera moves."""
        s = sight.flicker(self.world, self.shots)
        self.check("flickers", s, lambda i: f"{s.pair[i]} at {place_name(self.world, s.eye[i])}", self.FLICKER)

    def test_everything_has_a_material(self):
        s = sight.bare(self.shots)
        self.check("no material", s, sight.surface(self.world, s), 0.0)

    def test_no_view_ends_in_the_void(self):
        """Below the horizon there is always land or water: no gap between tiles, roads and sea, no end of the world."""
        s = sight.void(self.world, self.shots)
        self.check("void", s, lambda i: self.views[s.view[i]].name, 0.0)

    def test_no_camera_is_inside_something(self):
        """Inside a wall the picture shows the world through the backs of things, and what is closer than the near clipping
        plane is cut open."""
        rule = f"camera ({self.GROUP})"
        found = Findings("views", meaning(rule))
        self.assertGreater(len(self.views), 0.8 * len(self.all_views))
        for v, close, item, far in zip(self.all_views, self.near.hit, self.near.item, self.near.distance):
            if close:
                found.add(rule, v.name, f"{self.world.name(item)} is within {far:.1f} cm of {self.world.where(v.eye)}")
        gone = sight.vanishing(self.world, self.shots)
        share = np.bincount(gone.view, gone.solid, len(self.views)) / np.bincount(self.shots.view, self.shots.solid)
        for v, inside in zip(self.views, share):
            if inside > 0.5:
                found.add(rule, v.name, f"{100 * inside:.0f} % of the picture are backs of things, seen from {self.world.where(v.eye)}")
        found.verify(self)

    def test_views_look_as_they_did(self):
        """Compared with Tools/worldtest/golden: which view changed, and what appeared or disappeared in it."""
        changed = golden.changes(self.world, self.GROUP, self.pictures)
        if changed:
            by_name = {v.name: v for v in self.views}
            shown = [golden.show(self.world, by_name[n], self.GROUP) for n in list(changed)[:12] if n in by_name]
            self.fail("\n".join([f"{len(changed)} view(s) changed since somebody last looked:"] + [f"  {n}: {'; '.join(c)}" for n, c in list(changed.items())[:40]]
                                + ([f"Pictures of before, now, and faults side by side: {shown[0].parent}"] if shown else [])
                                + ["If the island is meant to look like this: python Tools/worldtest/golden.py --accept"]))


@BUILT
class TourViews(ViewChecks, unittest.TestCase):
    GROUP = "tour"


@BUILT
class SceneViews(ViewChecks, unittest.TestCase):
    GROUP = "scenes"

    def test_cameras_see_what_they_are_meant_to_show(self):
        """A story scene is staged around the camera's look_at point: from the camera one must see it, not a roof or a wall."""
        found = Findings("views", ["scene camera"])
        for v, share, item in staged(self.world, self.world.of("DASceneAnchor")):
            if share < 0.85:
                found.add("scene camera", v, f"{self.world.name(item)} stands in the way after {100 * share:.0f} % of the distance")
        found.verify(self)


def staged(world, anchors):
    """(name, how far the view to the look_at point is clear: 1 = all the way, the item in the way) of every scene camera. A
    target may stand inside of a building that is shown from outside: hence a share of the distance."""
    cameras = [a for a in anchors if a.props.get("kind") == "DASceneAnchorKind.CAMERA"]
    eye = np.array([list(a.location) for a in cameras])
    way = np.array([list(a.props["look_at_target"]) for a in cameras]) - eye
    far = np.linalg.norm(way, axis=1)
    first = sight.drawn(world, eye, way / far[:, None])
    return [(a.props["anchor_id"], min(1.0, d / f), i) for a, d, f, i in zip(cameras, first.distance, far, first.item)]


@BUILT
class ArrivalViews(ViewChecks, unittest.TestCase):
    GROUP = "arrivals"


@BUILT
class ArrivalViewsIndoors(ViewChecks, unittest.TestCase):
    GROUP = "arrivals_rooms"


@BUILT
class ViewsFromOutside(ViewChecks, unittest.TestCase):
    GROUP = "around"
    MISSING = 0.01                                             # (furniture behind windows shows its back everywhere)


# --------------------------------------------------------------------------- all round, from where people walk
class RoundChecks:
    """NAME of the set of eyes, and which(): the eyes."""
    NAME = ""

    @classmethod
    def setUpClass(cls):
        cls.world = island.load()
        cls.eyes = cls.which()
        cls.seen = sight.survey(cls.world, cls.NAME, cls.eyes.point)

    def place(self, i):
        x, y, z = self.eyes.point[i]
        return f"{self.world.where(self.eyes.point[i])} [--at {x:.0f} {y:.0f} {z:.0f}]"

    def check(self, rule, shots, key, enough):
        rule = f"{rule} ({self.NAME})"
        found = Findings("views", meaning(rule))
        report(found, rule, self.world, shots, key, enough, self.place)
        found.verify(self)

    def test_there_is_something_to_look_at(self):
        self.assertGreater(len(self.eyes.point), 50)
        self.assertGreater(len(self.seen["lit"].view), 20 * len(self.eyes.point))

    def test_nothing_vanishes(self):
        """As in the views: shelves, windows, lamps and umbrellas that are only there from one side."""
        gone = sight.vanishing(self.world, self.seen["odd"])
        self.check("vanishes", gone, sight.surface(self.world, gone), 0.04)

    def test_nothing_flickers(self):
        s = sight.flicker(self.world, self.seen["odd"])
        self.check("flickers", s, lambda i: f"{s.pair[i]} at {place_name(self.world, s.eye[i])}", 0.04)

    def test_everything_has_a_material(self):
        s = sight.bare(self.seen["odd"])
        self.check("no material", s, sight.surface(self.world, s), 0.0)

    def test_no_eye_is_inside_something(self):
        """Where a door leads into a wall or a cupboard, most of what one sees are the backs of things."""
        rule = f"inside ({self.NAME})"
        found = Findings("views", meaning(rule))
        gone = sight.vanishing(self.world, self.seen["odd"])
        share = np.bincount(gone.view, gone.solid, len(self.eyes.point)) / (4 * math.pi)
        for i in np.flatnonzero(share > 0.2):
            name = self.eyes.name[i].rstrip("0123456789")
            found.add(rule, f"{name} {self.world.where(self.eyes.point[i])}", f"{100 * share[i]:.0f} % of what one sees are backs")
        found.verify(self)

    def test_no_view_ends_in_the_void(self):
        s = sight.void(self.world, self.seen["void"])
        self.check("void", s, lambda i: self.world.where(self.eyes.point[s.view[i]]), 0.0)


class RoomChecks(RoundChecks):
    GROUPS = ()                                                # the doors' groups, as in Door_<group>_<number>
    RUIN = "Door_abandoned"                                    # its windows are broken and boarded up: gaps up to this size
    GAPS = 0.2

    @classmethod
    def which(cls):
        eyes = sight.rooms(cls.world)
        group = [n.split("_", 1)[1].rsplit("_", 1)[0] if n.startswith("Door_") else "cell" for n in eyes.name]
        mine = [i for i, g in enumerate(group) if g in cls.GROUPS]
        return SimpleNamespace(point=eyes.point[mine], name=[eyes.name[i] for i in mine])

    def test_rooms_are_closed(self):
        """Under a roof one sees the sky and the land only through glass: anything else is a hole in a wall, a window without a
        pane or a missing roof (or a porch, which is in the list)."""
        rule = f"open ({self.NAME})"
        found = Findings("views", meaning(rule))
        for i in np.flatnonzero(sight.roofed(self.world, self.eyes.point)):
            size, (x, y, z) = self.seen["open"][i], self.eyes.point[i]
            what = f"{self.eyes.name[i].split('_', 1)[-1].rstrip('0123456789').rstrip('_')} ({x / 100:.0f}, {y / 100:.0f}, {z / 100:.0f}) m"
            limit = self.GAPS if self.eyes.name[i].startswith(self.RUIN) else 0.02
            if size > 0:
                detail = f"{size:.2f} sr of the outdoors without glass, seen from {self.place(i)}"
                found.add(rule, what, detail if size > limit else Nearly(detail))
        found.verify(self)

    def test_no_sun_through_ceilings(self):
        """A ceiling that is only there from below casts no shadow: with no roof over it, the sun lights the room."""
        # (each eye draws its own suns, three for every point: what changes at one place does not deal new ones to all others)
        lit = self.seen["lit"]
        lit = SimpleNamespace(**{k: np.repeat(v, 3, 0) for k, v in vars(lit).items()})
        draw = np.concatenate([np.random.default_rng([5, i]).uniform(size=(n, 2)) for i, n in enumerate(np.bincount(lit.view))])
        draw = draw[np.argsort(np.argsort(lit.view, kind="stable"), kind="stable")]
        turn, up = draw[:, 0] * 2 * math.pi, 0.15 + 0.8 * draw[:, 1]
        flat = np.sqrt(1 - up ** 2)
        sun = np.stack([np.cos(turn) * flat, np.sin(turn) * flat, up], 1)
        chosen = sight.roofed(self.world, self.eyes.point)[lit.view] & ((lit.normal * sun).sum(1) > 0.1)
        point = (lit.point + lit.normal)[chosen]
        item, mat = sight.leaks(self.world, point, sun[chosen])
        leaking = item >= 0
        found = Findings("views", meaning(rule := f"sun ({self.NAME})"))
        names = np.array([f"{self.world.items[i].mesh}, {self.world.material_names[m]}" for i, m in zip(item[leaking], mat[leaking])])
        for what in np.unique(names):
            rows = np.flatnonzero(names == what)
            detail = f"{len(rows)} of {len(point)} rays, one to {self.world.where(point[leaking][rows[0]])}"
            found.add(rule, what, detail if len(rows) >= 12 else Nearly(detail))
        found.verify(self)


@BUILT
class AcademyRooms(RoomChecks, unittest.TestCase):
    NAME, GROUPS = "academy rooms", ("academy",)


@BUILT
class DormRooms(RoomChecks, unittest.TestCase):
    NAME, GROUPS = "dorm rooms", ("slifer", "ra", "obelisk_boys", "obelisk_girls")


@BUILT
class OtherRooms(RoomChecks, unittest.TestCase):
    NAME, GROUPS = "other rooms", ("abandoned", "gym", "harbor", "lighthouse", "hotsprings", "cell")

    def test_every_door_belongs_to_a_class(self):
        mine = {g for c in (AcademyRooms, DormRooms, OtherRooms) for g in c.GROUPS} | {"cell"}
        self.assertEqual({d.label.split("_", 1)[1].rsplit("_", 1)[0] for d in self.world.of("DADoor")} - mine, set(),
                         "\ndoors of a building whose rooms no class of this file looks at: add its name to GROUPS of one of them")


@BUILT
class Roads(RoundChecks, unittest.TestCase):
    NAME = "roads"

    @classmethod
    def which(cls):
        return sight.roads(cls.world)


# --------------------------------------------------------------------------- textures
def overturned(matrix):
    """Rows of item matrices (position, x, y and z axis) that lie on their side, hang upside down or are mirrored."""
    up = matrix[:, 3, 2] / np.linalg.norm(matrix[:, 3], axis=1)
    return np.flatnonzero((up < 0.5) | (np.linalg.det(matrix[:, 1:]) <= 0))


@BUILT
class Textures(unittest.TestCase):
    """The pictures on the props: fine enough at the size they are placed with, not smeared, not mirrored."""
    COARSE, FINE = 0.4, 150.0                                  # texels per cm; most props have 2 to 50

    @classmethod
    def setUpClass(cls):
        cls.world = island.load()
        cls.found = Findings("views", ["texture coarse", "texture fine", "texture pulled", "texture mirrored", "texture without uvs"])
        cls.count = 0
        for mesh, material, lay, scale in uvs.textured(cls.world):
            cls.count += 1
            what = f"{mesh}, {material}"
            if lay is None:
                cls.found.add("texture without uvs", what)
                continue
            if lay.dense / scale < cls.COARSE:
                cls.found.add("texture coarse", what, f"{lay.dense / scale:.2f} texels per cm at scale {scale:.2f}")
            if lay.dense / scale > cls.FINE and lay.area > 200:
                cls.found.add("texture fine", what, f"{lay.dense / scale:.0f} texels per cm")
            if lay.pulled > 0.5:
                cls.found.add("texture pulled", what, f"{100 * lay.pulled:.0f} % of it is stretched over 4 times in one direction")
            if lay.mirrored > 0.95:
                cls.found.add("texture mirrored", what, "writing on it would be mirrored")

    def test_textures_lie_well_on_the_meshes(self):
        self.assertGreater(self.count, 200)
        self.found.verify(self)

    def test_nothing_is_placed_mirrored_or_on_its_side(self):
        """A picture hung upside down or a prop turned inside out: every prop of the level stands upright, and no scale is
        negative."""
        wrong = overturned(self.world.matrix)
        self.assertEqual([f"{self.world.name(i)} {self.world.where(self.world.matrix[i, 0])}" for i in wrong[:20]], [],
                         "\nthings that hang upside down, lie on their side or are mirrored by a negative scale (their rotation or scale in layout.json)")
        planted = self.world.matrix[:4].copy()
        planted[1, 2:] *= -1                                   # turned upside down
        planted[3, 1] *= -1                                    # scale -1 along x
        self.assertEqual(overturned(planted).tolist(), [1, 3])

    def test_faults_are_noticed(self):
        square = np.array([[[0, 0, 0], [100, 0, 0], [100, 100, 0]], [[0, 0, 0], [100, 100, 0], [0, 100, 0]]], float)
        front = np.cross(square[0, 1] - square[0, 0], square[0, 2] - square[0, 0])[2]
        self.assertGreater(front, 0)                           # seen from above; x is east, y is south: x x y points up here
        uv = square[:, :, :2] / 100
        self.assertAlmostEqual(uvs.laid(square, uv, (512, 512)).dense, 5.12, places=5)
        self.assertEqual(uvs.laid(square, uv, (512, 512)).pulled, 0)
        self.assertAlmostEqual(uvs.laid(square, uv * (1, 0.1), (512, 512)).pulled, 1)
        self.assertNotEqual(uvs.laid(square, uv, (512, 512)).mirrored, uvs.laid(square, uv * (-1, 1), (512, 512)).mirrored)

    def test_mirrored_is_told_from_right(self):
        """On a mesh whose texture is known to read right: the postcards of the souvenir stand, painted with their sky up."""
        right = {mesh: lay for mesh, _, lay, _ in uvs.textured(self.world) if mesh in ("SM_Int_Postcards", "SM_Int_Painting")}
        self.assertEqual(len(right), 2)
        self.assertTrue(all(lay.mirrored < 0.5 for lay in right.values()), {k: v.mirrored for k, v in right.items()})


# --------------------------------------------------------------------------- planted faults
class Toy:
    """A world of boxes and sheets with the interface of island.Island that sight and golden use."""

    def __init__(self, things, kinds=("opaque", "opaque", "glass")):
        """things: (name, corners (T, 3, 3), material number, mask)."""
        self.material_names = [f"M_{i}" for i in range(len(kinds))]
        self.materials = {n: {"kind": k, "color_linear": [0.5, 0.5, 0.5]} for n, k in zip(self.material_names, kinds)}
        self.mesh_names = [(t[0], False) for t in things]
        slots = [["M_%d" % t[2]] for t in things]
        self.meshes = SimpleNamespace(info={t[0]: {"slots": s} for t, s in zip(things, slots)})
        self.items = [island.Item(t[0], None, 0, False) for t in things]
        self.mesh_of = np.arange(len(things), dtype=np.int32)
        self.mask = np.array([t[3] | island.SEEN for t in things], np.uint32)
        self.scene = kernel.Scene([kernel.mesh_block(t[1], np.zeros(len(t[1])), 1) for t in things], self.mesh_of, self.mask,
                                  np.tile(np.vstack([np.zeros(3), np.eye(3)]), (len(things), 1, 1)), [[t[2]] for t in things],
                                  [island.material_flags(self.materials[n]) for n in self.material_names])


def sheet(z, half=200.0, down=False):
    a = np.array([(-half, -half, z), (half, -half, z), (half, half, z), (-half, half, z)], float)
    return np.array([a[[0, 1, 2]], a[[0, 2, 3]]])[:, ::-1 if down else 1]


def room(outward=False, open_side=False):
    """The inside of a box 4 x 4 x 3 m around the origin, floor at 0; outward: seen from outside."""
    x = 200.0
    c = np.array([(-x, -x, 0), (x, -x, 0), (x, x, 0), (-x, x, 0), (-x, -x, 300), (x, -x, 300), (x, x, 300), (-x, x, 300)], float)
    sides = [(3, 2, 1, 0), (4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)]
    if open_side:
        sides = sides[:-1]
    t = np.array([c[[a, b, d]] for s in sides for a, b, d in ((s[0], s[1], s[2]), (s[0], s[2], s[3]))])
    return t if outward else t[:, ::-1]


@BUILT
class PlantedFaults(unittest.TestCase):
    """Every rule above sees the fault it is made for."""
    EYE = (3.0, 5.0, 160.0)

    def look(self, *things, **more):
        world = Toy(things, **more)
        return world, sight.look(world, [np.array(self.EYE)], 12)

    def test_a_wall_from_behind(self):
        world, s = self.look(("Room", room(), 0, island.BUILDING))
        self.assertEqual(len(sight.vanishing(world, s).px), 0)
        self.assertAlmostEqual(s.solid.sum() / (4 * math.pi), 1.0, delta=0.02)
        world, s = self.look(("Room", room(outward=True), 0, island.BUILDING))
        gone = sight.vanishing(world, s)
        self.assertAlmostEqual(gone.solid.sum() / (4 * math.pi), 1.0, delta=0.02)
        (what, (_, view, _)), = sight.groups(world, gone, sight.surface(world, gone)).items()
        self.assertEqual((what, view), ("Room, M_0", 0))

    def test_a_bottom_on_the_floor_is_no_hole(self):
        """A box standing on the floor has its bottom in the floor's plane: the floor is drawn, nothing is missing."""
        world, s = self.look(("Room", room(), 0, island.BUILDING), ("Bottom", sheet(0.0, 90, down=True), 1, island.PROP))
        self.assertEqual(len(sight.vanishing(world, s).px), 0)
        world, s = self.look(("Room", room(), 0, island.BUILDING), ("Lid", sheet(60.0, 90, down=True), 1, island.PROP))
        self.assertEqual(set(sight.vanishing(world, s).px["item"].tolist()), {1})

    def test_two_floors_in_one_plane(self):
        for gap, glass, seen in ((0.01, False, True), (2.0, False, False), (0.01, True, False)):
            world, s = self.look(("Room", room(), 0, island.BUILDING), ("Tiles", sheet(gap, 90), 2 if glass else 1, island.BUILDING))
            pair = set(sight.flicker(world, s).pair)
            self.assertEqual(pair, {"M_0 / M_1"} if seen else set(), (gap, glass))

    def test_a_slot_without_material(self):
        world, s = self.look(("Room", room(), 0, island.BUILDING), ("Grey", sheet(50, 60), -1, island.PROP))
        self.assertEqual(set(sight.bare(s).px["item"].tolist()), {1})

    def test_an_open_wall_and_a_window(self):
        def outdoors(*more):
            world, s = self.look(("Room", room(open_side=True), 0, island.BUILDING), *more)
            self.assertTrue(sight.roofed(world, np.array([self.EYE]))[0])
            return sight.outdoors_seen(world, s).solid.sum()
        self.assertGreater(outdoors(), 1.5)
        pane = room()[-2:]
        self.assertEqual(outdoors(("Pane", pane, 2, island.BUILDING)), 0)

    def test_a_ceiling_without_a_roof(self):
        point, up = np.array([[0.0, 0.0, 10.0]]), np.array([[0.1, 0.0, 0.995]])
        roof = ("Roof", sheet(330.0), 1, island.BUILDING)
        self.assertEqual(sight.leaks(Toy([("Room", room(), 0, island.BUILDING)]), point, up)[0].tolist(), [0])
        self.assertEqual(sight.leaks(Toy([("Room", room(), 0, island.BUILDING), roof]), point, up)[0].tolist(), [-1])
        self.assertEqual(sight.leaks(Toy([roof]), point + (0, 0, 400), up)[0].tolist(), [-1])          # (out of doors)

    def test_a_crack_in_the_land(self):
        left, right = sheet(300.0), sheet(300.0)
        left[:, :, 0] -= 203                                   # a crack of 6 cm
        right[:, :, 0] += 203
        sea = ("SM_Ocean", sheet(0.0, 9000), 1, island.WATER)
        for shift, seen in ((0, True), (3, False)):
            world = Toy([("SM_Terrain_0", left + (shift, 0, 0), 0, island.GROUND),
                         ("SM_Terrain_1", right - (shift, 0, 0), 0, island.GROUND), sea])
            s = sight.shot(world, np.array([20.0, 5.0, 330.0]), render.camera(180, -70), 60.0, (64, 36))
            self.assertEqual(len(sight.void(world, s).px) > 0, seen)
        world = Toy([("SM_Terrain_0", sheet(0.0), 0, island.GROUND)])      # no sea at all
        s = sight.shot(world, np.array([0, 0, 160.0]), render.camera(0, 0), 75.0, (64, 36))
        self.assertTrue(len(sight.void(world, s).px))

    def test_a_camera_in_a_wall(self):
        world = Toy([("Room", room(), 0, island.BUILDING)])
        seen = sight.touching(world, [SimpleNamespace(eye=e) for e in ((200.0, 0, 100), (195.0, 0, 100), (0.0, 0, 100))])
        self.assertEqual(seen.hit.tolist(), [True, True, False])

    def test_a_board_before_the_scene_camera(self):
        def camera(x):
            props = {"kind": "DASceneAnchorKind.CAMERA", "anchor_id": "c", "look_at_target": engine.Vector(150, 0, 100)}
            world = Toy([("Room", room(), 0, island.BUILDING), ("Outside", room(outward=True) * 1.05, 0, island.BUILDING)])
            return staged(world, [SimpleNamespace(props=props, location=engine.Vector(x, 0, 100))])[0]
        self.assertEqual(camera(-150)[:2], ("c", 1.0))
        self.assertLess(camera(-900)[1], 0.85)

    def test_known_faults_stay_known_below_the_limit(self):
        world, s = self.look(("Room", room(), 0, island.BUILDING), ("Lid", sheet(60.0, 9, down=True), 1, island.PROP))
        s = sight.vanishing(world, s)
        found = Findings("toy", ["vanishes (toy)"])                # (no list of that name: --accept leaves it alone)
        report(found, "vanishes (toy)", world, s, sight.surface(world, s), 9.0, str)
        self.assertIsInstance(found.found["vanishes (toy) | Lid, M_1"], Nearly)
        found.verify(self)
        found.accepted = {"vanishes (toy) | Lid, M_1": "known to be open"}
        found.verify(self)
        report(found, "vanishes (toy)", world, s, sight.surface(world, s), 0.001, str)
        self.assertNotIsInstance(found.found["vanishes (toy) | Lid, M_1"], Nearly)


@BUILT
class PlantedChanges(unittest.TestCase):
    """The golden pictures notice what a person would, and nothing that another compiler's rounding moves."""

    @classmethod
    def setUpClass(cls):
        cls.world = island.load()
        cls.view = next(v for v in views.arrivals(cls.world) if v.name == "arrive_slifer_0")
        cls.near = sight.piece(cls.world, cls.view.eye, 12000.0)
        cls.before = cls.record(cls.near, cls.view)

    @staticmethod
    def record(world, view):
        return golden.signature(world, golden.take(world, view))

    def said(self, **change):
        world = sight.piece(self.world, self.view.eye, 12000.0, **change)
        return golden.compare(self.before, golden.take(world, self.view), world)

    def test_the_same_again(self):
        self.assertEqual(self.said(), [])

    def test_rounding_is_no_change(self):
        rng = np.random.default_rng(3)
        for k in range(4):
            ahead = self.view.axes[0]
            turn = np.degrees([math.atan2(ahead[1], ahead[0]), math.asin(ahead[2])]) + rng.uniform(-0.01, 0.01, 2)
            nudged = views.View(self.view.name, self.view.eye + rng.uniform(-0.5, 0.5, 3), render.camera(*turn), self.view.fov)
            self.assertEqual(golden.compare(self.before, golden.take(self.near, nudged), self.near), [])

    def test_a_house_that_is_gone_moved_or_turned(self):
        said = self.said(drop=("SM_Slifer_Main",))
        self.assertTrue(any(s.startswith("SM_Slifer_Main disappeared") for s in said), said)
        said = self.said(shift={"SM_Slifer_Main": (0.0, 0.0, 600.0)})
        self.assertTrue(any("cells differ" in s for s in said), said)
        self.assertTrue(self.said(turn={"SM_Slifer_Main": 40.0}))

    def test_something_new(self):
        without = sight.piece(self.world, self.view.eye, 12000.0, drop=("SM_Slifer_Dining",))
        said = golden.compare(self.record(without, self.view), golden.take(self.near, self.view), self.near)
        self.assertTrue(any(s.startswith("SM_Slifer_Dining appeared") for s in said), said)

    def test_views_that_come_and_go(self):
        px = golden.take(self.near, self.view)
        self.assertEqual(golden.changes(self.near, "tour", {self.view: px}, {}), {self.view.name: ["is new"]})
        self.assertEqual(golden.changes(self.near, "tour", {}, {self.view.name: self.before}), {self.view.name: ["is gone"]})

    def test_faults_of_the_real_island_are_seen(self):
        """Without its panes a room of the Ra dorm is open."""
        eyes = sight.rooms(self.world)
        mine = [i for i, n in enumerate(eyes.name) if n.startswith("Door_ra_")]
        lit = np.array([sight.outdoors_seen(self.world, sight.look(self.world, [eyes.point[i]], 10)).solid.sum() for i in mine[::12]])
        closed = [i for i, s in zip(mine[::12], lit) if s == 0][:4]
        self.assertGreater(len(closed), 1)
        glass = tuple(m for m, _ in self.world.mesh_names if m.startswith("SM_Ra_") and "Glass" in m)
        opened = []
        for i in closed:
            world = sight.piece(self.world, eyes.point[i], 6000.0, drop=glass)
            opened.append(sight.outdoors_seen(world, sight.look(world, [eyes.point[i]], 10)).solid.sum())
        self.assertGreater(max(opened), 0.02)


if __name__ == "__main__":
    unittest.main()
