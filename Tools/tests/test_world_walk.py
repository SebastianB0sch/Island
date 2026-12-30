"""Playing the island without the engine: a body with the character's own size, step, slope, jump and gravity (read from its C++
source) walks the exported collision, so that nobody has to boot the game to find out whether one can get about in it.

What it protects the player from: appearing in the air, inside a thing or with the camera in the face; falling through the
ground or out of the world; doors, paths, stairs and rooms one cannot pass or not come back from; pits without a way out; walls
that nobody sees and things one walks through; islanders that walk into walls.

The walker is Tools/worldtest/walker.py (numbers(), Game, Graph). What is known and may stay is in
Tools/worldtest/accepted/walk.json, each with its reason; "Known defect" marks what is wrong and waits to be put right. Every
check is also shown a fault made for it, which it has to report. The graph of all standing places is built once (two to four
minutes of one core) and kept in Tools/.cache/tests; after a change only the places near it are built again, and what is found
in them is looked for anew (half a minute).
"""

import sys
import types
import unittest
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.append(str(HERE.parent))
import cxx  # noqa: E402

if cxx.compiler():
    sys.path.insert(0, str(HERE.parent / "worldtest"))
    import findings
    import island
    import walker
    from walker import Stage
    from dai import config as C

THREADS = 1                                 # (run.py gives every class a core)
IN_THE_AIR = 45.0                           # cm: a drop of one step is not noticed
IN_A_THING = 10.0                           # cm a body may overlap: Unreal pushes it out without a visible jump
CAMERA_NEAR = 90.0                          # cm from the middle of the body: nearer, its back fills the picture
UNSEEN_GAP = 50.0                           # cm of plain air between a body and what is drawn where it is stopped (the depth of a
                                            # seat: hulls close the hollows of benches, boats and branches)
BRUSHED = 3                                 # places: fewer, and one only brushes past the edge of a thing


@unittest.skipIf(cxx.compiler() is None, "no C++ compiler: the walker cannot be built")
class OnStage(unittest.TestCase):
    """The walker itself, and the finders of faults, in little worlds of boxes where the right answer is known."""

    @classmethod
    def setUpClass(cls):
        cls.n = walker.numbers()
        cls.jump = float(cls.n.player[5] ** 2 / (2 * cls.n.player[4]))

    def goes(self, stage, start, goal, how=0):
        r = walker.Game(stage.done(), threads=THREADS).walk([start], [goal], how=how)
        return walker.STATES[r.state[0]], r.end[0], float(r.fallen[0])

    def floor(self, lo=(-500, -500), hi=(500, 500)):
        return Stage().add((*lo, -50), (*hi, 0))

    def test_steps_slopes_and_jumps_end_where_the_character_ends(self):
        """If the walker were more able than the character, it would call a blocked way open, and the other way round."""
        step, slope = self.n.step, float(np.degrees(np.arccos(self.n.player[3])))
        for height, how, can in ((step - 1, 0, True), (step + 2, 0, False), (self.jump - 5, walker.JUMP_AT_WALLS, True),
                                 (self.jump + self.n.radius, walker.JUMP_AT_WALLS, False)):
            with self.subTest(height=height, how=how):
                state, end, _ = self.goes(self.floor().add((0, -500, -50), (500, 500, height)), (-300, 0, 0), (300, 0, 0), how)
                self.assertEqual((state == "arrives", end[2] > height - 1), (can, can), (state, end))
        for degrees in (slope - 1, slope + 2):
            with self.subTest(degrees=degrees):
                state, end, _ = self.goes(self.floor().ramp((0, -500, 0), 600, 1000, degrees), (-300, 0, 0), (200, 0, 0))
                self.assertEqual(state == "arrives", degrees < slope, (state, end))

    def test_gaps_and_ceilings(self):
        """A body passes what it fits through, not less."""
        wide, tall = 2 * self.n.radius, 2 * self.n.half
        for gap, height, can in ((wide + 3, 400, True), (wide - 3, 400, False), (wide + 60, tall + 4, True), (wide + 60, tall - 4, False)):
            with self.subTest(gap=gap, height=height):
                stage = self.floor().add((0, -500, 0), (40, -gap / 2, 500)).add((0, gap / 2, 0), (40, 500, 500))
                stage.add((0, -gap / 2, height), (40, gap / 2, 500))
                self.assertEqual(self.goes(stage, (-300, 0, 0), (300, 0, 0))[0] == "arrives", can)

    def test_stairs_falls_and_the_void(self):
        stage = self.floor((-900, -500), (900, 500)).stairs((0, -100, 0), 18, 28, 15)
        state, end, _ = self.goes(stage, (-300, 0, 0), (400, 0, 0))
        self.assertEqual((state, round(end[2] / 270)), ("arrives", 1))
        state, end, fallen = self.goes(stage, (400, 0, 270), (-300, 0, 0))
        self.assertEqual((state, fallen < 1, end[2] < 5), ("arrives", True, True), "down the stairs, not off them")
        state, end, fallen = self.goes(stage, (400, 0, 270), (600, 0, 0))
        self.assertAlmostEqual(fallen, 268, delta=15)
        self.assertEqual(self.goes(stage, (0, 300, 0), (0, 3000, 0))[0], "falls out of the world")

    def test_the_numbers_come_from_the_source(self):
        """A rewritten source must stop these tests, not leave them walking with old numbers."""
        with self.assertRaises(LookupError):
            walker.constant("DAStudentCharacter.cpp", r"FootStepHeight = (\d+)\.f", text="FootStepHeight = Config->Step;")
        self.assertEqual(walker.constant("", r"A = (\d+)", text="A = 5; A = 5;"), 5)
        with self.assertRaises(LookupError):
            walker.constant("", r"A = (\d+)", text="A = 5; A = 6;")

    def test_the_finders_find_what_is_wrong_and_nothing_else(self):
        """One floor with a hole, a pit, an unseen wall and a pillar without collision; and with harmless neighbours of each."""
        here = island.SEEN | island.WALK | island.CAMERA | island.TRACE | island.BUILDING
        stage = Stage()
        hole, pit, low = (400, 400), (1000, 400), (400, 1000)            # corners of openings of 200 x 200 cm
        ground = np.arange(0, 1600, 200)
        up = 1000                                                            # (well over the sea, in which one could swim)
        for x in ground:
            for y in ground:
                if (x, y) == hole:
                    continue
                deep = {pit: self.jump + 80, low: self.jump - 30}.get((x, y), 0)
                stage.add((x, y, up - 400), (x + 200, y + 200, up - deep))
        for lo, hi in (((-50, -50), (0, 1650)), ((1600, -50), (1650, 1650)), ((0, -50), (1600, 0)), ((0, 1600), (1600, 1650))):
            stage.add((*lo, up - 400), (*hi, up + 400))
        stage.add((1000, 1000, up), (1200, 1040, up + 200), here & ~island.SEEN)                         # nobody sees this wall ...
        stage.add((1000, 1300, up), (1200, 1340, up + 200))
        stage.add((990, 1310, up), (1210, 1330, up + 200), here & ~island.SEEN)                          # ... this one is a wall's own
        stage.add((700, 1200, up), (760, 1260, up + 200), here & ~island.WALK)                           # a ghost
        stage.add((700, 1400, up), (760, 1460, up + 200))
        stage.add((200, 1400, up), (260, 1460, up + 30), here & ~island.WALK)                            # a doormat is none
        game = walker.Game(stage.done(), threads=THREADS)
        graph = game.graph()
        seeds = graph.nearest([(100, 100, up)])
        reached, back = walker.explore(graph, seeds)
        # a portal in a wall: its spot is -1, which once made the kernel write outside of its memory
        for links in ([(int(seeds[0]), -1)] * 50, [(-1, int(seeds[0]))] * 50):
            again = walker.explore(graph, np.append(seeds, -1), links)
            self.assertTrue(np.array_equal(again, (reached, back)))
            self.assertTrue(np.array_equal(graph.parts(reached, np.array(links).T)[0] >= 0, reached))
        void = walker.holes(graph, reached)
        self.assertTrue(len(void) and np.all(np.abs(void[:, :2] - (500, 500)).max(1) < 160), void)
        trap = walker.traps(graph, reached, back)
        self.assertTrue(len(trap) and np.all(np.abs(trap[:, :2] - (1100, 500)).max(1) < 110), trap)
        wall = walker.invisible(graph, reached, UNSEEN_GAP)
        self.assertEqual(set(wall[:, 0].astype(int)), {len(stage.items) - 6})
        ghost = walker.ghosts(graph, reached)
        self.assertEqual(set(ghost[:, 0].astype(int)), {len(stage.items) - 3})


@unittest.skipIf(cxx.compiler() is None, "no C++ compiler: the walker cannot be built")
class OnTheIsland(unittest.TestCase):
    """The island once per process."""

    @classmethod
    def setUpClass(cls):
        cls.world = walker.of_island(island.load())
        cls.game = walker.Game(cls.world, threads=THREADS)
        cls.n = walker.numbers()

    def check(self, rules, found):
        """found: (rule, what, detail). The rules are named so that accepted findings that are gone show too."""
        ledger = findings.Findings("walk", rules)
        for f in found:
            ledger.add(*f)
        ledger.verify(self)

    def name(self, item):
        return self.world.name(int(item))

    def block(self, at, size):
        """A Game in which one crate stands at `at` (its middle) instead of where it is, size cm along each axis."""
        i = next(k for k in np.flatnonzero(self.world.mask & island.WALK)
                 if self.world.items[k].mesh == "SM_Crate" and self.world.items[k].collision)
        lo, hi = np.array(self.world.meshes.bounds("SM_Crate"))
        scale = np.asarray(size, float) / (hi - lo)
        return walker.Game(self.world, moved={i: np.array([np.asarray(at, float) - (lo + hi) / 2 * scale, *np.diag(scale)])}, threads=THREADS)


class Arrivals(OnTheIsland):
    """Where the game puts the player and the islanders."""

    HIGH = ("arrives in the air", "arrives in a thing", "arrives nowhere")

    def standing(self, marks, feet, body=None):
        r = self.game.drop(feet, body=body)
        for m, p, room, item, end, fallen in zip(marks, feet, r.room, r.item, r.end, r.fallen):
            what, where = f"{m.kind} {m.name}", self.world.where(p)
            if fallen < 0:
                yield "arrives nowhere", what, f"{where}: nothing to stand on"
            elif fallen > IN_THE_AIR:
                yield "arrives in the air", what, f"{where}: {fallen:.0f} cm above the floor"
            if room < -IN_A_THING:
                yield ("arrives in a thing", what,
                       f"{where}: {-room:.0f} cm deep in {self.name(item)}, pushed {np.hypot(*(end - p)[:2]):.0f} cm aside")

    def test_everyone_arrives_on_a_floor_with_room_to_stand(self):
        """Start, fast travel, portals, wake-up and scene places, islanders and their timetable: nobody drops from the air, is
        spat out of a piece of furniture or falls out of the world."""
        marks = [m for m in walker.marks(self.world) if m.kind != "interactable"]
        count = {k: sum(m.kind == k for m in marks) for k in {m.kind for m in marks}}
        for kind in ("start", "travel", "portal", "npc", "spawn", "anchor player", "anchor npc"):
            self.assertIn(kind, count, "the level has none of these any more, or walker.marks() no longer knows them")
        found = []
        for npc in (False, True):
            some = [m for m in marks if (m.kind in ("npc", "spawn", "anchor npc")) == npc]
            found += self.standing(some, np.array([m.feet for m in some]), self.n.npc if npc else self.n.player)
        self.check(self.HIGH, found)

    def test_a_wrong_arrival_is_noticed(self):
        start = next(m for m in walker.marks(self.world) if m.kind == "start")
        for by, rule in (((0, 0, 200), "arrives in the air"), ((0, 0, -60), "arrives in a thing"), ((5e5, 0, 0), "arrives nowhere")):
            with self.subTest(rule=rule):
                self.assertIn(rule, [f[0] for f in self.standing([start], np.array([start.feet + by]))])
        self.assertEqual(list(self.standing([start], start.feet[None])), [])

    def sent_back(self, portals, moved=(0, 0, 0)):
        """Portals that put the player into the trigger of the portal that leads back."""
        known = {p.props["portal_id"]: p for p in portals}
        for p in portals:
            to = known.get(p.props["target_portal_id"])
            if to is None:
                yield p.props["portal_id"]
                continue
            d = np.array(list(p.props["target_location"]), float) - list(to.location) + moved
            a = np.radians(to.rotation.yaw)
            d = np.array([d[0] * np.cos(a) + d[1] * np.sin(a), d[1] * np.cos(a) - d[0] * np.sin(a), d[2]])
            if np.all(np.abs(d) < np.array(list(to.props["trigger_extent"]), float) + (self.n.radius, self.n.radius, self.n.half)):
                yield p.props["portal_id"]

    def test_a_portal_does_not_send_its_guest_straight_back(self):
        """One who arrives inside the trigger of the way back is sent to and fro."""
        portals = self.world.of("DAInteriorPortal")
        self.assertGreater(len(portals), 10)
        self.assertEqual(list(self.sent_back(portals)), [])
        p = portals[0]
        back = next(q for q in portals if q.props["portal_id"] == p.props["target_portal_id"])
        into = np.array(list(back.location), float) - list(p.props["target_location"])
        self.assertIn(p.props["portal_id"], list(self.sent_back(portals, into)))

    def squeezed(self, game, marks):
        feet = self.game.drop([m.feet for m in marks]).end
        far, item = walker.camera(game, feet, [m.yaw for m in marks])
        for m, d, i in zip(marks, far, item):
            if d < CAMERA_NEAR:
                yield ("camera squeezed", f"{m.kind} {m.name}",
                       f"{self.world.where(m.feet)}: {d:.0f} cm behind the player, held by {self.name(i)}")

    def test_the_camera_has_room_where_one_arrives(self):
        """The first picture of a place is not the back of one's own head."""
        marks = [m for m in walker.marks(self.world) if m.kind in ("start", "travel", "portal", "anchor player")]
        self.check(["camera squeezed"], self.squeezed(self.game, marks))
        start = [m for m in marks if m.kind == "start"]
        self.assertEqual(list(self.squeezed(self.game, start)), [])
        a = np.radians(start[0].yaw)
        wall = self.block(start[0].feet - (90 * np.cos(a), 90 * np.sin(a), -150), (60, 60, 300))
        self.assertEqual(len(list(self.squeezed(wall, start))), 1)

    def test_the_camera_has_room_in_every_room(self):
        """In a room one enters through a portal the camera gets away from the head in most directions."""
        marks = [m for m in walker.marks(self.world) if m.kind == "portal"]
        feet = np.repeat(self.game.drop([m.feet for m in marks]).end, 16, 0)
        turn = np.tile(np.arange(16) * 22.5, len(marks))
        near = (walker.camera(self.game, feet, turn)[0].reshape(-1, 16) < CAMERA_NEAR).mean(1)
        self.assertEqual([(m.name, x) for m, x in zip(marks, near) if x > 0.5], [],
                         "\nrooms in which the camera is pressed to the player's head in more than half of all directions: (portal, share)")
        beside = self.block(feet[0] + (0, 160, 150), (400, 200, 300))
        self.assertGreater((walker.camera(beside, feet[:16], turn[:16])[0] < CAMERA_NEAR).sum(), 16 * near[0] + 4)


class Doors(OnTheIsland):
    """Every door, by walking through it."""

    @staticmethod
    def door(d):
        """(Not its label: that is its number in layout.json, which a door more or less shifts for all behind it.)"""
        return f"door at {island.load().where(list(d.location))}"

    def shut(self, game, doors):
        """The doors that a body does not get through, with the way it fails. It may try the middle and either side."""
        at = np.array([list(d.location) for d in doors], float)
        a = np.radians([d.rotation.yaw for d in doors])
        along, out = np.stack([np.cos(a), np.sin(a), 0 * a], 1), np.stack([-np.sin(a), np.cos(a), 0 * a], 1)
        aside = np.maximum(np.array([d.props["width"] for d in doors], float) / 2 - self.n.radius - 7, 0)
        done, why = np.zeros((len(doors), 2), bool), {}
        for far in (110.0, 80.0, 60.0):                        # (furniture may stand a little way behind a door)
            for lane in (0.0, -1.0, 1.0, -0.5, 0.5):
                for k, side in enumerate((-1.0, 1.0)):
                    t = np.flatnonzero(~done[:, k])
                    if len(t):
                        middle = at[t] + along[t] * (lane * aside[t])[:, None] + (0, 0, 3)
                        r = game.walk(middle + out[t] * side * far, middle - out[t] * side * far, close=20.0)
                        done[t, k] = (r.state == walker.ARRIVED) & (np.abs(r.end[:, 2] - at[t, 2]) < 60)
                        for j, d in enumerate(t):
                            why.setdefault((d, k), f"{walker.STATES[r.state[j]]} at {self.name(r.stop[j])}, {self.world.where(r.end[j])}")
        for d, k in np.argwhere(~done):
            way = "in" if k else "out"
            yield "door not passable", f"{self.door(doors[d])} {way}", why[(d, k)]

    def test_every_door_lets_one_in_and_out(self):
        doors = self.world.of("DADoor")
        self.assertGreater(len(doors), 100)
        self.check(["door not passable"], self.shut(self.game, doors))

    def test_a_blocked_door_is_noticed(self):
        door = next(d for d in self.world.of("DADoor") if d.props["width"] <= 110)
        self.assertEqual(list(self.shut(self.game, [door])), [])
        game = self.block(np.array(list(door.location)) + (0, 0, 80), (120, 120, 160))
        self.assertEqual([f[1] for f in self.shut(game, [door])], [f"{self.door(door)} out", f"{self.door(door)} in"])


class Ways(OnTheIsland):
    """The open country: ground, roads, and the walks of the islanders."""

    def missing_ground(self, game, spacing=300.0):
        """Where a line from the sky meets nothing at all, all over the island and along the seams of its tiles."""
        edge = np.abs(self.world.scene.bounds[self.tiles()][..., :2]).max() - 50.0
        s = np.arange(-edge, edge, spacing) + 0.37
        x, y = (g.ravel() for g in np.meshgrid(s, s))
        seam = np.unique(np.round(self.world.scene.bounds[self.tiles()][:, 0, :2]))
        # (half a centimetre to either side: a ray along the seam itself falls between two edges that differ in the last digit)
        seam = np.concatenate([seam - 0.5, seam + 0.5])
        u, v = (g.ravel() for g in np.meshgrid(seam[np.abs(seam) < edge], np.arange(-edge, edge, 60.0) + 0.37))
        x, y = np.concatenate([x, u, v]), np.concatenate([y, v, u])
        r = game.scene.rays(np.column_stack([x, y, np.full(len(x), 60000.0)]), (0, 0, -1), mask=island.WALK, any_hit=True, threads=THREADS)
        return np.column_stack([x, y])[~r.hit]

    def tiles(self):
        terrain = np.array([m.startswith("SM_Terrain_") for m, _ in self.world.mesh_names])[self.world.mesh_of]
        return np.flatnonzero(terrain & (self.world.mask & island.WALK > 0))

    def test_the_ground_has_no_holes(self):
        """Nobody falls through the land or the sea bed: every 3 m, and every 60 cm where two tiles of terrain meet."""
        self.assertGreater(len(self.tiles()), 50)
        self.assertEqual(self.missing_ground(self.game)[:20].tolist(), [], "\nplaces (x, y) in cm where nothing is under one's feet: a hole in the terrain or between two tiles of it")
        i = self.tiles()[len(self.tiles()) // 2]
        torn = walker.Game(self.world, moved={i: None}, threads=THREADS)
        self.assertGreater(len(self.missing_ground(torn, 1500.0)), 50)

    def test_whoever_falls_is_caught(self):
        """The rescue height lies under all land and over the height at which the engine deletes things; and the inner rooms,
        which lie deeper than that, do too."""
        level = (island.engine.PROJECT / "Content" / "Python" / "duel_academy" / "level.py").read_text(encoding="utf-8")
        kill = walker.constant("level.py", r"kill_z=(-?[\d.]+)", text=level)
        box = self.world.scene.bounds[self.world.mask & island.WALK > 0]
        middle = box.mean(1)
        land = np.abs(middle[:, :2]).max(1) < 200000
        self.assertGreater(box[land, 0, 2].min(), self.n.rescue + 500)
        self.assertGreater(self.n.rescue, kill + 5000)
        self.assertTrue((~land).any())
        self.assertGreater(box[~land, 0, 2].min(), kill + 5000)

    @staticmethod
    def path(p, hop=600.0):
        """The middle line of a path of Tools/dai/config.py in hops of about 6 m, Unreal cm."""
        more = C.PATH_EXTENSIONS.get(p["id"], {})
        points = [C._local(*q) if isinstance(q[0], str) else q for q in (*more.get("start", []), *p["pts"], *more.get("end", []))]
        line = []
        for a, b in zip(np.array(points), np.array(points[1:])):
            n = max(1, int(np.hypot(*(b - a)) * 100 / hop))
            line += [a + (b - a) * k / n for k in range(n)]
        return np.array([*line, points[-1]]) * (100.0, -100.0)

    def broken(self, game, p):
        """The hops of a path that cannot be walked, one way or the other, in the middle or on either side of it."""
        line = self.path(p)
        way = np.gradient(line, axis=0)
        side = np.stack([-way[:, 1], way[:, 0]], 1) / np.linalg.norm(way, axis=1)[:, None]
        done, why = np.zeros((2, len(line) - 1), bool), {}
        for lane in (0, 0.25, -0.25, 0.4, -0.4):
            q = np.column_stack([line + side * lane * p["width"] * 100, np.full(len(line), 60000.0)])
            # (two lines of sight: a single one can slip between two triangles whose corners differ in the last digit)
            q[:, 2] = np.fmax(*(self.game.scene.rays(q + aside, (0, 0, -1), mask=island.WALK).point[:, 2] for aside in ((0, 0, 0), (0.7, 0.4, 0))))
            for k, (a, b) in enumerate(((q[:-1], q[1:]), (q[1:], q[:-1]))):
                t = np.flatnonzero(~done[k])
                if len(t):
                    r = game.walk(a[t], b[t], close=20.0)
                    done[k, t] = (r.state == walker.ARRIVED) & (np.abs(r.end[:, 2] - b[t, 2]) < 60) & (r.fallen < 150)
                    for j, h in enumerate(t):
                        why.setdefault((k, h), f"{walker.STATES[r.state[j]]} at {self.name(r.stop[j])}, {self.world.where(r.end[j])}")
        for k, h in np.argwhere(~done):
            yield "path not passable", f"{p['id']} hop {h} {'back' if k else 'on'}", why[(k, h)]

    def test_every_path_can_be_walked_both_ways(self):
        """All roads, trails and bridges from end to end: no kerb, step, landslide or thing on them that stops one who does not
        jump."""
        self.assertGreater(len(C.PATHS), 10)
        self.check(["path not passable"], [f for p in C.PATHS for f in self.broken(self.game, p)])

    def test_a_blocked_path_is_noticed(self):
        p = next(p for p in C.PATHS if p["id"] == "to_ra")
        line = self.path(p)
        middle = (line[20] + line[21]) / 2
        z = self.game.scene.rays([(*middle, 60000.0)], (0, 0, -1), mask=island.WALK).point[0, 2]
        game = self.block((*middle, z), (300, 300, 2 * self.n.step + 10))
        self.assertEqual(list(self.broken(game, p)), [], "a thing on the road that one can walk round")
        game = self.block((*middle, z), (5000, 150, 5000))
        found = [f[1] for f in self.broken(game, p)]
        self.assertTrue(found and all(any(f"hop {h}" in f for h in (19, 20, 21)) for f in found), found)

    def strolls(self, game, homes, goals, names):
        """ADAStudentNPC::PickNewTarget sends an islander straight to a place and straight home again; it is there at 60 cm."""
        go = {"close": 55.0, "body": self.n.npc, "how": walker.STOP_AT_FALL}
        out = game.walk(homes, goals, **go)
        home = game.walk(np.where((out.state == walker.ARRIVED)[:, None], out.end, homes), homes, **go)
        for k, r in enumerate((out, home)):
            for i in np.flatnonzero(r.state != walker.ARRIVED):
                yield ("islander stuck", f"{names[i]} {'home from' if k else 'to'} ({goals[i][0]:.0f}, {goals[i][1]:.0f})",
                       f"{walker.STATES[r.state[i]]} at {self.name(r.stop[i])}, {self.world.where(r.end[i])}")

    def routes(self):
        rows = [(list(a.location), list(p), a.props.get("display_name") or a.label)
                for a in self.world.of("DAStudentNPC") for p in a.props["wander_points"]]
        lift = (0, 0, self.n.npc[1])
        return np.array([r[0] for r in rows], float) - lift, np.array([r[1] for r in rows], float) - lift, [r[2] for r in rows]

    def test_islanders_get_where_they_stroll_and_home_again(self):
        homes, goals, names = self.routes()
        self.assertGreater(len(homes), 100)
        self.check(["islander stuck"], self.strolls(self.game, homes, goals, names))
        # one without prepared places only ever strolls along sweeps of its own (IsClearWalk); that must stay the exception
        self.assertEqual([a.label for a in self.world.of("DAStudentNPC") if not a.props["wander_points"]
                          and not a.props["wander_points_only"] and a.props["wander_radius"] > 1], [],
                         "\nislanders that stroll without prepared places, where this test cannot follow them: give them wander_points")
        i = int(np.argmax(np.hypot(*(goals - homes)[:, :2].T)))
        game = self.block((homes[i] + goals[i]) / 2 + (0, 0, 100), (150, 150, 300))
        self.assertTrue(list(self.strolls(game, homes[i:i + 1], goals[i:i + 1], names[i:i + 1])))


class Everywhere(OnTheIsland):
    """All standing places round everything that is built, inside and out, and every step between them."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.graph = cls.game.graph()
        cls.marks = walker.marks(cls.world)
        arrive = [m for m in cls.marks if m.kind in ("start", "travel", "portal")]
        end = cls.game.drop([m.feet for m in arrive]).end
        cls.arrive, cls.seeds = arrive, cls.graph.nearest(end, 30.0, 60.0)
        cls.roads, cls.portals = cls.links()
        known = f"{cxx.digest(np.array(cls.roads).tobytes())}|{cls.seeds.tolist()}|{C.PATHS}"
        country = cls.graph.remember(known, lambda: {"links": np.array(cls.country(), np.int64).reshape(-1, 2)})
        cls.roads += [tuple(k) for k in country["links"].tolist()]
        links = np.array(cls.roads + cls.portals, np.int32)

        def work():
            reached, back = walker.explore(cls.graph, cls.seeds[cls.seeds >= 0], links)
            return {"reached": reached, "back": back, "holes": walker.holes(cls.graph, reached), "traps": walker.traps(cls.graph, reached, back),
                    "invisible": walker.invisible(cls.graph, reached, UNSEEN_GAP), "ghosts": walker.ghosts(cls.graph, reached)}
        # (all of it follows from the graph and where one starts)
        cls.found = types.SimpleNamespace(**cls.graph.remember(f"{cls.seeds.tolist()}|{UNSEEN_GAP}|{cxx.digest(links.tobytes())}", work))

    @classmethod
    def links(cls):
        """What hangs together besides the steps from cell to cell, as pairs of spots: the paths and the doors, which the classes
        Ways and Doors walk, and the portals."""
        near, roads = cls.graph.nearest, []
        cls.path = {}                                          # name: (points on the ground, a spot of the graph on it or -1)
        for p in C.PATHS:
            line = Ways.path(p, 100.0)
            ground = cls.game.scene.rays(np.column_stack([line, np.full(len(line), 60000.0)]), (0, 0, -1), mask=island.WALK).point
            k = near(ground, 40.0, 60.0)
            k = k[k >= 0]
            roads += [*zip(k[:-1].tolist(), k[1:].tolist()), *zip(k[1:].tolist(), k[:-1].tolist())]
            cls.path[p["id"]] = ground, int(k[0]) if len(k) else -1
        at = cls.world.of("DADoor")
        name = {f"door not passable | {Doors.door(d)} {way}": id(d) for d in at for way in ("in", "out")}
        shut = {name[k] for k in findings.moved(name, findings.Findings("walk").accepted)}
        at = [d for d in at if id(d) not in shut]
        a = np.radians([d.rotation.yaw for d in at])
        out = np.stack([-np.sin(a), np.cos(a), 0 * a], 1) * 75.0
        middle = np.array([list(d.location) for d in at], float)
        k = np.stack([near(middle + out, 50.0, 60.0), near(middle - out, 50.0, 60.0)], 1)
        roads += [q for i, j in k[(k >= 0).all(1)].tolist() for q in ((i, j), (j, i))]
        portals = cls.world.of("DAInteriorPortal")
        ends = near(cls.game.drop(np.array([list(p.location) for p in portals], float) - (0, 0, cls.n.half)).end, 60.0, 100.0)
        target = {m.name: k for m, k in zip(cls.arrive, cls.seeds) if m.kind == "portal"}
        return roads, [(k, target[p.props["portal_id"]]) for p, k in zip(portals, ends)]

    @classmethod
    def country(cls):
        """What hangs together over the open country, where the graph has no spots: from every path and place that is not joined to
        the harbour yet a way is walked to the nearest that is."""
        joints = np.array(cls.roads, np.int32).T
        part, _ = cls.graph.parts(np.ones(len(cls.graph.spots), bool), np.concatenate([cls.graph.walks, joints], 1))
        nodes = {f"path {k}": v for k, v in cls.path.items()}
        nodes.update((f"{m.kind} {m.name}", (cls.graph.spots["at"][[k]].astype(float), int(k)))
                     for m, k in zip(cls.arrive, cls.seeds) if m.kind != "portal" and k >= 0)
        group = {n: int(part[k]) if k >= 0 else n for n, (_, k) in nodes.items()}
        spot = {group[n]: k for n, (_, k) in nodes.items()}
        first = group[next(n for n in nodes if n.startswith("start "))]
        links, tried = [], {}
        while True:
            pairs = []
            for a in nodes:
                if group[a] == first:
                    continue
                for b in nodes:
                    if group[b] == first and (a, b) not in tried and sum(t[0] == a for t in tried) < 4:
                        d = np.hypot(*np.moveaxis(nodes[a][0][:, None, :2] - nodes[b][0][None, :, :2], 2, 0))
                        i, j = np.unravel_index(d.argmin(), d.shape)
                        pairs.append((d[i, j], a, b, i, j))
            if not pairs:
                return links
            _, a, b, i, j = min(pairs)
            tried[a, b] = True
            if walker.overland(cls.game, nodes[a][0][i], nodes[b][0][j]):
                old = group[a]
                if spot[old] >= 0:
                    links += [(spot[old], spot[first]), (spot[first], spot[old])]
                group = {n: first if g == old else g for n, g in group.items()}

    def test_most_of_the_island_was_walked(self):
        """The other checks of this class say nothing about places that were not reached."""
        self.assertEqual([m.name for m, k in zip(self.arrive, self.seeds) if k < 0], [])
        self.assertTrue(all(min(pair) >= 0 for pair in self.portals), "nobody can step into a portal")
        self.assertGreater(self.found.reached.sum(), 1_000_000)

    def test_nobody_falls_out_of_the_world(self):
        """In reach of every arrival, inside and out: no step ends in a fall through the ground, off a floor's end into nothing or
        out of an inner room."""
        self.assertEqual([self.world.where(p) for p in self.found.holes[:20]], [])

    def test_there_is_a_way_out_of_everywhere(self):
        """Up every stair and down again, into every room and out again; and no pit, gap behind a thing or cleft that lets one in
        and not out, whatever one tries."""
        groups = []                                            # (one staircase is one finding)
        for *p, count in sorted(self.found.traps.tolist()):
            near = [g for g in groups if min(np.linalg.norm(np.subtract(p, q)) for q, _ in g) < 500]
            groups = [g for g in groups if g not in near] + [sum(near, []) + [(p, count)]]
        found, number = [], {}
        for g in groups:
            p = max(g, key=lambda q: q[1])[0]
            under = self.game.scene.rays([np.array(p) + (0, 0, 20)], (0, 0, -1), mask=island.WALK)
            what = f"{self.name(self.game.item(under.item)[0]) if under.hit[0] else 'nothing'} at {self.world.where(p).split(' (')[0]}"
            number[what] = number.get(what, 0) + 1
            found.append(("no way out", f"{what}, no. {number[what]}", f"{self.world.where(p)}, {sum(n for _, n in g):.0f} spots"))
        self.check(["no way out"], found)

    def test_nothing_stops_one_that_is_not_there_to_see(self):
        """No invisible walls: where a body is stopped, something is drawn within arm's reach."""
        worst = {}
        for item, x, y, z, free in self.found.invisible:
            mesh = self.world.items[int(item)].mesh
            worst[mesh] = max(worst.get(mesh, (0,)), (free, self.world.where((x, y, z))))
        self.check(["invisible wall"], [("invisible wall", m, f"{free:.0f} cm of air before it at {at}") for m, (free, at) in worst.items()])

    def test_one_does_not_walk_through_things(self):
        """What looks solid at the height of the chest is solid (leaves are not)."""
        seen = {}
        for item, slot, *p in self.found.ghosts:
            it = self.world.items[int(item)]
            what = it.mesh if it.actor.instances else f"{it.mesh}, {self.world.slot_name(int(item), int(slot))}"
            seen.setdefault(what, []).append(self.world.where(p))
        self.check(["walked through"], [("walked through", k, f"{len(v)} places, one at {v[0]}") for k, v in seen.items() if len(v) >= BRUSHED])

    def test_all_places_hang_together(self):
        """From the harbour one can walk to every place of the map, and back: over the ground round the buildings, the roads (each
        of which the class Ways walks from end to end) and the portals."""
        graph = self.graph
        def apart(links):
            start = self.seeds[[m.kind for m in self.arrive].index("start")]
            there, back = walker.explore(graph, np.array([start]), links)
            # (from the edge of the country that was looked at one is not yet home)
            home = graph.flood(np.array([start]), np.concatenate([graph.walks, graph.leaps, np.array(links, np.int32).T], 1), back=True)
            return [("cut off", f"{m.kind} {m.name}", self.world.where(m.feet))
                    for m, k in zip(self.arrive, self.seeds) if not (there[k] and home[k])]
        self.check(["cut off"], apart(self.roads + self.portals) + list(self.behind_doors()))
        self.assertGreaterEqual(len(apart(self.roads)), len(self.portals) // 2, "without portals the inner rooms are cut off")

    def barred(self, feet, extent=None):
        """Which of the places one reaches the harbour from only by stepping into a portal that takes one along: the player leaves
        a room, turns to the stairs and is back in the room."""
        graph, at = self.graph, self.graph.spots["at"].astype(float)
        taken = np.zeros(len(at), bool)
        for p in self.world.of("DAInteriorPortal"):
            if p.props["auto_trigger"]:
                a, d = np.radians(p.rotation.yaw), at + (0, 0, self.n.half) - list(p.location)
                d = np.stack([d[:, 0] * np.cos(a) + d[:, 1] * np.sin(a), d[:, 1] * np.cos(a) - d[:, 0] * np.sin(a), d[:, 2]], 1)
                taken |= (np.abs(d) < np.array(extent or list(p.props["trigger_extent"]), float) + (self.n.radius, self.n.radius, self.n.half)).all(1)
        edges = np.concatenate([graph.walks, graph.leaps, np.array(self.roads, np.int32).T], 1)
        start = self.seeds[[[m.kind for m in self.arrive].index("start")]]
        home, free = (graph.flood(start, e, back=True) for e in (edges, edges[:, ~taken[edges].any(0)]))
        # (one arrives close before the trigger: the nearest spot may be in it already, the one beside it not)
        near = [(np.abs(at - p) < (50, 50, 30)).all(1) for p in self.game.drop(feet).end]
        return [bool(home[k].any() and not free[k & ~taken].any()) for k in near]

    def test_one_who_leaves_a_room_is_not_taken_back_on_the_way_down(self):
        out = [m for m in self.arrive if m.kind == "portal"]
        self.assertEqual([m.name for m, shut in zip(out, self.barred(np.array([m.feet for m in out]))) if shut], [])
        # the far end of the gallery before Jaden's door, when the trigger was as wide as the gallery
        self.assertEqual(self.barred(np.array([[-106890.0, 24700.0, 3203.0]]), (110, 110, 120)), [True])

    def behind_doors(self):
        """Storeys and wings that have doors, but no way there from the harbour (nor back)."""
        edges = np.concatenate([self.graph.walks, np.array(self.roads + self.portals, np.int32).T], 1)
        part, _ = self.graph.parts(np.ones(len(self.graph.spots), bool), edges)
        size = np.bincount(part)
        start = self.seeds[[m.kind for m in self.arrive].index("start")]
        there = self.graph.flood(np.array([start]), np.concatenate([edges, self.graph.leaps], 1))
        doors = self.world.of("DADoor")
        spot = self.graph.nearest(np.array([list(d.location) for d in doors], float), 50.0, 100.0)
        shut = {}
        for d, k in zip(doors, spot):
            if k >= 0 and not there[k] and size[part[k]] > 200:
                shut.setdefault(part[k], []).append(d)
        for k, d in shut.items():
            yield ("cut off", f"behind the {Doors.door(min(d, key=lambda q: tuple(np.round(list(q.location), -1)[::-1])))}",
                   f"{size[k]} standing places, {len(d)} doors, one at {self.world.where(list(d[0].location))}")

    def test_everything_of_use_is_within_reach(self):
        """Signs, terminals and shops can be used from a place one gets to and away from (ADAStudentCharacter::UpdateFocus)."""
        good = np.flatnonzero(self.found.reached & self.found.back)
        at = self.graph.spots["at"][good] + np.array((0, 0, self.n.half), np.float32)
        at = at[np.argsort(at[:, 0])]

        def out_of_reach(things):
            for label, p, radius in things:
                d = np.abs(at[np.searchsorted(at[:, 0], p[0] - radius):np.searchsorted(at[:, 0], p[0] + radius)] - np.asarray(p, np.float32))
                if not ((d[:, 2] < self.n.reach_up) & (np.hypot(d[:, 0], d[:, 1]) < radius)).any():
                    yield "out of reach", label, self.world.where(p)
        things = [(f"{m.name} at {self.world.where(m.feet).split(' (')[0]}", m.feet, m.actor.props.get("radius", 200.0))
                  for m in self.marks if m.kind == "interactable"]
        self.assertGreater(len(things), 20)
        self.check(["out of reach"], out_of_reach(things))
        self.assertTrue(list(out_of_reach([("moved", np.array(things[0][1]) + (0, 0, 3000), 300.0)])))


if __name__ == "__main__":
    unittest.main()
