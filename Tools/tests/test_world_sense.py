"""What a player sees at a glance and no rule about floors and walls covers: sizes, chairs and people that face the wrong way,
lamps, air and sound, paths that are paved and free, and the water he swims in.

Found by attacking the other world tests with faults one makes while changing the island (a barrel three times its size, a tree
planted on a trail, a road with a hole in its paving); each of those is planted here again. What is known and may stay is in
Tools/worldtest/accepted/sense.json.
"""

import sys
import unittest
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent)]
import cxx  # noqa: E402

if cxx.compiler():
    sys.path.insert(0, str(HERE.parent / "worldtest"))
    import findings
    import island
    import kernel
    import placement
    import relief
    import sense
    import sight
    import uvs
    from dai import config
    from placement import DOWN, UP


@unittest.skipIf(cxx.compiler() is None, cxx.NO_COMPILER)
class SenseCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.world = island.load()
        if "place" not in SenseCase.__dict__:
            SenseCase.place = placement.Place(cls.world)

    def check(self, rule, found):
        ledger = findings.Findings("sense", [rule])
        for what, detail in found:
            ledger.add(rule, what, detail)
        ledger.verify(self)

    def spots(self, kind):
        actors = self.world.of(kind)
        self.assertTrue(actors, f"the level has no {kind} any more")
        return actors, np.array([list(a.location) for a in actors], float)


class ThingsTests(SenseCase):
    """Props and people."""

    def test_everything_has_its_size(self):
        """No barrel as high as a house, no student half as tall as the others."""
        rows = list(sense.scales(self.world))
        self.assertGreater(len(rows), 100000)
        self.check("odd size", ((f"{mesh} at {self.world.where(list(at))}", f"scaled by {max(s, key=lambda c: abs(np.log(max(abs(c), 1e-9)))):.2f}")
                                for mesh, at, s in sense.odd_sizes(rows)))
        for mesh, scale in (("SM_Barrel", 3.0), ("SM_Bench", 0.3), ("SM_Bench", -1.0), ("SM_Int_Painting", 4.0), ("SM_BroadTree_A", 5.0), ("a person", 1.4)):
            self.assertEqual(len(list(sense.odd_sizes([(mesh, (0, 0, 0), (scale,) * 3)]))), 1, mesh)
        self.assertEqual(len(list(sense.odd_sizes([("SM_Bench", (0, 0, 0), (1, 1, 2.0))]))), 1, "one axis")

    def test_trees_are_not_sunk(self):
        """A crown that lies on the lawn. (Bushes and grass grow in slopes as they like; what floats is found by test_world_placement.py.)"""
        self.check("sunk", ((self.place.name(i), f"{cm:.0f} cm deep, {share:.0%} of its height") for i, cm, share in sense.sunk(self.world, self.place)))
        trees = self.place.group("SM_BroadTree_A")
        self.assertGreater(np.isin(trees, [i for i, *_ in sense.sunk(self.world, self.place, 400)]).mean(), 0.9)

    def test_seats_face_their_table(self):
        """The chair one sits down on with the back to the desk; its front is +y in every mesh of the kind."""
        found, turned, stood = [], 0, 0
        for mesh, seats in self.place.groups(self.place.prop):
            if sense.SEAT.match(mesh):
                matrix = self.place.matrix[seats]
                angle = sense.from_tables(self.place, seats, matrix)
                away = angle > 120
                found += [(self.place.name(seats[k]), f"turned {angle[k]:.0f} degrees from its table") for k in np.flatnonzero(away)]
                about = matrix.copy()
                about[:, 1:3] *= -1
                turned += (sense.from_tables(self.place, seats, about) > 120)[angle < 60].sum()
                stood += (angle < 60).sum()
        self.check("back to the table", found)
        self.assertGreater(stood, 1500)
        self.assertEqual(turned, stood, "every seat that is turned round is noticed")

    def test_nothing_vanishes_before_ones_eyes(self):
        """What is no longer drawn from some distance on is small by then, and fades."""
        groups = [a.instances[:4] for a in self.world.of("DAInstancedScatter")]
        groups = [(m.name, t, near, far) for m, t, near, far in groups]
        self.assertGreater(sum(far > 0 for *_, far in groups), 100)
        self.check("vanishes in view", sense.pops(self.world, groups))
        near = [(m, t, n / 6, f / 6) for m, t, n, f in groups if m in ("SM_Bush_A", "SM_Int_WoodChair", "SM_Int_Bookshelf")]
        self.assertEqual({m for m, _ in sense.pops(self.world, near)}, {"SM_Bush_A", "SM_Int_WoodChair", "SM_Int_Bookshelf"})
        self.assertTrue(list(sense.pops(self.world, [(*near[0][:2], 12000, 12000)])), "no fading")

    def test_nobody_stands_with_his_nose_to_the_wall(self):
        """The shopkeeper who was turned round. (Who strolls turns again by himself.)"""
        people, at = self.spots("DAStudentNPC")
        yaw = np.array([a.rotation.yaw for a in people])
        still = np.array([a.props["wander_radius"] < 60 for a in people])
        self.assertGreater(still.sum(), 20)
        self.check("faces the wall", ((f"{people[k].label} at {self.world.where(at[k])}", f"{cm:.0f} cm before his face")
                                      for k, cm in sense.noses(self.place, at, yaw, still)))
        front, back = (self.place.firm.rays([self.WALL], (0, y, 0)).distance[0] for y in (1, -1))
        spot = np.array(self.WALL) + (0, front - 50, -60)
        self.assertGreater(back, 100)
        self.assertEqual([k for k, _ in sense.noses(self.place, np.array([spot, spot]), np.array([90.0, -90.0]), np.array([True, True]))], [0])

    WALL = (0.0, -21600.0, 3800.0)                              # in the faculty corridor of the academy

    def test_wheels_turn_about_their_axle(self):
        """The mill wheel turns like a wheel and does not tumble, and its axle ends in the mill."""
        for a in self.world.of("DASpinner"):
            mesh = next(p for p in a.parts.values() if p.kind == "StaticMeshComponent").calls["set_static_mesh"][0].name
            box, axis = np.array(self.world.meshes.bounds(mesh)), np.array(list(a.props["axis"]), float)
            self.assertFalse(sense.wobbles(box, axis), f"{mesh} does not turn about its axle but tumbles")
            self.assertTrue(sense.wobbles(box, np.roll(axis, 1)) and sense.wobbles(box + (40, 0, 0), axis))
            item = self.place.group(mesh)[0]
            at, way = self.world.matrix[item, 0], axis @ self.world.matrix[item, 1:]

            def held(aside):
                ends = [at + aside + way * (box @ axis)[k] for k in (0, 1)]
                return self.place.part((self.world.mask & island.BUILDING != 0) & (self.place.mesh != mesh)).closest(ends[:1], ends[1:], reach=10).hit[0]
            self.assertTrue(held(np.zeros(3)), f"the axle of {mesh} at {self.world.where(at)} ends in the air")
            self.assertFalse(held(np.array([0, 0, 1500.0])))

    def test_the_rock_is_wet_where_the_falls_come_down(self):
        """The dark patch their spray leaves is placed by itself (Level.wet_falls), not with their water."""
        patch = np.array([list(a.location) for a in self.world.of("DecalActor") if a.label == "WetFalls"], float)
        self.assertEqual(len(patch), 1)
        water = self.place.part(self.place.mesh == "SM_Waterfall_Water_NoCol")
        gap = [water.closest(patch + (x, 0, 0), reach=5000).distance[0] for x in (0, -2500, 2500)]
        self.assertLess(gap[0], 1000, f"the wet patch at {self.world.where(patch[0])} is {gap[0] / 100:.0f} m from the falling water")
        self.assertGreater(min(gap[1:]), 1000)

    def test_portals_are_at_a_door(self):
        """One walks through the door of a room, not into a stretch of wall beside it. (The inner rooms have none: their way out
        is a mat on the floor.)"""
        portals, at = self.spots("DAInteriorPortal")
        cells = sense.rooms()
        out = np.array([not any(np.all((p >= lo - 50) & (p <= hi + 50)) for lo, hi in cells) for p in at])
        self.assertGreater(out.sum(), 5)
        self.assertGreater((~out).sum(), 5)
        _, doors = self.spots("DADoor")
        self.check("portal without a door", ((portals[k].props["portal_id"], f"{self.world.where(at[k])}, the nearest door {cm:.0f} cm away")
                                              for k, cm in zip(np.flatnonzero(out), sense.off_the_door(doors, at[out])) if cm > 150))
        self.assertTrue((sense.off_the_door(doors, at[out] + (0, 0, 400)) > 150).any())
        self.assertGreater((sense.off_the_door(doors, at[out] + (300, 300, 0)) > 150).mean(), 0.7)


class LightAndAirTests(SenseCase):
    """What the pictures of the geometry do not show."""

    def test_lamps_neither_dazzle_nor_fail(self):
        """A lamp given in the wrong unit burns the wall white or lights nothing."""
        rows = list(sense.lamps(self.world))
        self.assertGreater(len(rows), 1500)
        self.check("odd lamp", ((self.world.where(list(at)), detail) for at, detail in sense.odd_lamps(rows)))
        for power, colour in ((0.3, (1, 1, 1)), (300000, (1, 1, 1)), (3000, (0, 1, 0))):
            self.assertEqual(len(list(sense.odd_lamps([(None, power, 800.0, colour)]))), 1)

    def test_the_air_is_clear_and_the_sun_bearable(self):
        """Fog one sees a hundred metres through, a sun, a moon, a sky and an exposure of the usual strength."""
        now = sense.weather(self.world)
        self.assertEqual(sense.foul(now), [])
        self.assertEqual(set(now), set(sense.FAIR))
        for k, factor in (("seen through 100 m of air", 0.1), ("SunIlluminance", 100), ("MoonIlluminance", 10), ("SkyLightNight", 0.01), ("bloom", 10)):
            self.assertEqual(len(sense.foul({**now, k: now[k] * factor})), 1, k)

    def test_sun_moon_and_sky_can_move(self):
        """ADAIslandManager turns them with the hour; a light that is not movable stays where it is, and so does the day."""
        for kind, count in (("DirectionalLight", 2), ("SkyLight", 1)):
            lights = self.world.of(kind)
            self.assertEqual(len(lights), count)
            for a in lights:
                how = a.parts[f"{kind}Component"].calls.get("set_mobility")
                self.assertEqual(str(how and how[0]), "ComponentMobility.MOVABLE", f"{a.label} cannot move: there is no evening any more")

    def test_sounds_are_neither_deafening_nor_lost(self):
        sounds, _ = self.spots("DAAmbientSound")
        self.check("odd sound", ((f"{name} at {self.world.where(list(at))}", detail) for at, name, detail in sense.odd_sounds(
            [(a.location, a.props["sound"].name, a.props["radius"], a.props["volume"]) for a in sounds])))
        self.assertEqual(len(list(sense.odd_sounds([(None, "A", 50, 1.0), (None, "A", 5000, 12.0), (None, "A", 5000, 0.0), (None, "A", 5000, 1.0)]))), 3)

    def test_glass_is_clear_and_paint_no_signal(self):
        """The palette of materials.json. (Which colour is right it cannot say: Tools/worldtest/changes.py shows every change.)"""
        self.check("odd material", sense.odd_materials(self.world.materials))
        pane = next(m for m in self.world.materials.values() if m["kind"] == "glass")
        wall = self.world.materials["M_WhiteWall"]
        wrong = {"A": {**pane, "opacity": 1.0}, "B": {**wall, "color": [1, 0, 1]}, "C": wall}
        self.assertEqual([n for n, _ in sense.odd_materials(wrong)], ["A", "B"])

    def test_textures_have_their_grain(self):
        """Bricks and planks are as large on this house as on all others: a mesh unwrapped at another scale shows it."""
        rows = list(sense.grain(self.world))
        self.assertGreater(len(rows), 800)
        self.check("odd grain", sense.odd_grain(rows))
        self.assertEqual(len(list(sense.odd_grain([("A", "M", 12.0), ("B", "M", 0.1), ("C", "M", 1.1)]))), 2)

    def test_story_cameras_have_a_natural_lens(self):
        anchors, _ = self.spots("DASceneAnchor")
        self.assertEqual([a.props["anchor_id"] for a in anchors if not 25 <= a.props["fov"] <= 90], [])


class PathTests(SenseCase):
    """Roads and trails. That one gets along them is for test_world_walk.py; here is what they look like."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        import test_world_walk                                   # (it knows how the paths of config.py run)
        cls.paths = {p["id"]: sense.Path(cls.world, test_world_walk.Ways.path(p, 100.0), p["width"], p["surface"] == "paved") for p in config.PATHS}

    def test_roads_are_paved_without_a_gap(self):
        """Every metre of the middle of a paved road."""
        paved = {n: p for n, p in self.paths.items() if p.paved}
        self.assertGreater(len(paved), 5)
        self.check("unpaved", ((f"{n} from metre {a // 10 * 10}", f"{b - a} m, at {self.world.where((*p.line[a], 0))}")
                               for n, p in paved.items() for a, b in p.bare()))
        road = np.flatnonzero(self.place.mesh == "SM_Road_to_ra")
        rest = self.place.part(~np.isin(np.arange(len(self.place.mesh)), road))
        self.assertGreater(sum(b - a for a, b in paved["to_ra"].bare(rest)), 300, "a road that was taken away")

    def test_paths_are_even(self):
        """No spike, pit or ledge of the land in a road or trail; one can walk round it, so test_world_walk.py is content."""
        self.check("uneven", ((f"{n} at metre {k // 10 * 10}", f"{cm:.0f} cm out of line at {self.world.where((*p.line[k], 0))}")
                              for n, p in self.paths.items() for k, cm in p.bumps()))
        for name in ("main_road", "forest_trail"):
            path = self.paths[name]
            spot = path.line[len(path.line) // 2]
            self.assertEqual([abs(k - len(path.line) // 2) <= 4 for k, _ in path.bumps(_Spike(self.world.scene, spot))][:1], [True], name)

    def test_nothing_stands_on_a_path(self):
        """A tree or a cart in the way: one can walk round it, but nobody would have put it there."""
        self.check("on a path", ((f"{self.world.items[i].mesh} at {self.world.where(self.place.matrix[i, 0])}", n)
                                 for n, p in self.paths.items() for i in p.in_the_way()))
        for name in ("forest_trail", "main_road"):
            path = self.paths[name]
            tree = np.flatnonzero((self.place.mesh == "SM_BroadTree_A") & np.array([i.collision for i in self.world.items]))[:1]
            moved = self.world.matrix[tree].copy()
            spot = np.array([*path.line[len(path.line) // 2], 60000.0])
            moved[0, 0] = self.world.scene.rays([spot], DOWN, mask=island.GROUND).point[0]
            self.assertIn(int(tree[0]), path.in_the_way(_Moved(self.world, int(tree[0]), moved[0])), name)

    def test_the_water_of_the_game_is_the_water_one_sees(self):
        """Data/water.json tells the game where one swims and how high boats float, the meshes what is drawn."""
        def wrong(up=0.0, scene=None):
            for name, line in sense.channels(self.world).items():
                off = sense.beside_the_drawn(self.world, line + up * UP)
                for k in range(0, len(line), 10):                # (over rapids the two are smoothed differently)
                    part = off[k:k + 10]
                    if np.isnan(part).mean() > 0.3 or abs(np.nanmedian(part)) > 15:
                        yield f"{name} at {self.world.where(line[k])}", f"drawn {np.nanmedian(part):.0f} cm over the game's"
        self.assertGreater(sum(map(len, sense.channels(self.world).values())), 300)
        self.check("water apart", wrong())
        for up in (60, -60):
            self.assertGreater(len(list(wrong(up))), 50)
        manager = self.world.of("DAIslandManager")[0].props
        for mesh, key in (("SM_Ocean", "sea_level"), ("SM_LakeSurface", "lake_level")):
            item = np.flatnonzero(np.char.startswith(self.place.mesh.astype(str), mesh + "_"))
            self.assertGreater(len(item), 3)
            self.assertLess(np.abs(self.world.scene.bounds[item, 1, 2] - manager[key]).max(), 5, mesh)


class WallsTests(SenseCase):
    """Houses seen from the garden, which neither the roads nor the views from afar show."""
    ENOUGH = 0.2                                                 # steradian from all eyes together

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.eyes = sense.round_houses(cls.world)
        cls.odd = sight.survey(cls.world, "houses", cls.eyes)["odd"]

    def test_one_does_not_see_through_walls(self):
        """A wall, roof or hull whose face is missing or turned inwards is not drawn: one looks into the hollow house."""
        self.assertGreater(len(self.eyes), 500)
        ledger = findings.Findings("sense", ["seen through"])
        for what, size, eye, d in sense.seen_through(self.world, self.eyes, self.odd):
            text = f"{size:.2f} sr, most from {self.world.where(eye)} looking ({d[0]:.1f}, {d[1]:.1f}, {d[2]:.1f})"
            ledger.add("seen through", what, text if size > self.ENOUGH else findings.Nearly(text))
        ledger.verify(self)

    def test_a_wall_turned_inwards_is_noticed(self):
        house = next(i for i, t in enumerate(self.world.items) if t.mesh == "SM_WillowPond_House3")
        middle = self.world.scene.bounds[house].mean(0)
        near = self.eyes[np.linalg.norm(self.eyes - middle, axis=1) < 2000]
        self.assertGreater(len(near), 3)
        open_ = sight.piece(self.world, middle, 3000)

        def through():
            return [w for w, size, *_ in sense.seen_through(open_, near, sight.look(open_, near, 14)) if "House3" in w and size > self.ENOUGH]
        self.assertFalse(through())
        k = next(i for i, t in enumerate(open_.items) if t.mesh == "SM_WillowPond_House3")
        points, slots, wall = one_side(self.world, "SM_WillowPond_House3")
        points[wall] = points[wall][:, ::-1]
        table, number = sight.material_table(open_), open_.mesh_of.copy()
        number[k] = len(open_.mesh_names)
        open_.scene = kernel.Scene([*(open_.meshes.block(*m) for m in open_.mesh_names), kernel.mesh_block(points, slots, int(slots.max()) + 1)],
                                   number, open_.mask, open_.matrix, [*table, table[open_.mesh_of[k]]],
                                   [island.material_flags(open_.materials[m]) for m in open_.material_names])
        self.assertTrue(through())


def one_side(world, mesh):
    """(corners, slots, which triangles are the wall towards -y) of a mesh."""
    points, slots, _ = uvs.corners(world, mesh)
    n = np.cross(points[:, 1] - points[:, 0], points[:, 2] - points[:, 0])
    away = points[..., 1].mean(1)
    return points.copy(), slots, (np.abs(n[:, 1]) > 0.9 * np.linalg.norm(n, axis=1)) & (away < away.min() + 300)


@unittest.skipIf(cxx.compiler() is None, cxx.NO_COMPILER)
class ReliefTests(unittest.TestCase):
    """The shape of every mesh as somebody last looked at it (Tools/worldtest/relief.py)."""

    def test_no_mesh_lost_a_part_unnoticed(self):
        """Half a wall, a roof or the seat of a chair that an export forgot. After a change that is meant:
        python Tools/worldtest/relief.py --accept"""
        world = island.load()
        now = relief.measure(world, relief.meshes(world))
        self.assertGreater(len(now), 400)
        for mesh in ("SM_Int_EnamelPot", "SM_Fence_Wood"):
            points = np.concatenate([p.verts[p.tris].reshape(-1, 3) for p in world.meshes.parts(mesh) if not p.hull and len(p.tris)])
            np.testing.assert_allclose(now[mesh][0], np.ptp(points, 0), atol=0.2, err_msg=f"{mesh} is not measured as it is")
        self.assertEqual(relief.differences(now, relief.load()), [], "\nmeshes of another shape than when somebody last looked. If that is meant: "
                         "python Tools/worldtest/relief.py --accept")

    def test_missing_and_turned_faces_are_noticed(self):
        world = island.load()
        for mesh in ("SM_WillowPond_House3", "SM_Millbrook_House1"):
            chosen = [(k, m) for k, m in relief.meshes(world) if m == mesh]
            whole = relief.measure(world, chosen)
            self.assertEqual(relief.differences(whole, whole), [])
            points, slots, wall = one_side(world, mesh)
            turned = points.copy()
            turned[wall] = turned[wall][:, ::-1]
            for p, s in ((points[~wall], slots[~wall]), (turned, slots)):
                block = kernel.mesh_block(p, s, int(slots.max()) + 1)
                found = relief.differences(relief.measure(world, chosen, {mesh: block}), whole)
                self.assertRegex("".join(found), "from -y.*missing", mesh)
            self.assertRegex(relief.differences({mesh: (whole[mesh][0] * 1.2, whole[mesh][1])}, whole)[0], "was")
            self.assertEqual(relief.differences({}, whole), [f"{mesh}: gone"])


class _Spike:
    """The scene with a cone of 3 m of land at a place, as far as rays straight down go."""

    def __init__(self, scene, spot):
        self.scene, self.spot = scene, spot

    def rays(self, origin, direction, **more):
        r = self.scene.rays(origin, direction, **more)
        r.point[:, 2] += np.maximum(0, 300 - 100 * np.linalg.norm(origin[:, :2] - self.spot, axis=1) / 100)
        return r


class _Moved:
    """The world's scene with one item somewhere else, as far as closest() goes."""

    def __init__(self, world, item, matrix):
        self.world, self.item = world, item
        self.alone = kernel.Scene([world.meshes.block(world.items[item].mesh, True)], [0], world.mask[[item]], matrix[None], [[-1]], [0])

    def rays(self, *args, **more):
        return self.world.scene.rays(*args, **more)

    def closest(self, *args, **more):
        r = self.alone.closest(*args, **more)
        r.item = np.where(r.hit, self.item, -1)
        return r


if __name__ == "__main__":
    unittest.main()
