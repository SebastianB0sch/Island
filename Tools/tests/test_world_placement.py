"""Whether things on the island stand where they should, measured on the exported meshes at the places the level scripts give
them, without the engine: nothing hovers over, or is sunk into, what carries it, doors open onto a way through, texts can be
read, lights come from lamps, effects from their source, people are put on a floor and water ends at its banks.

What is known and may stay is in Tools/worldtest/accepted/placement.json, each with its reason; "Known defect" marks what is
wrong and waits to be put right. Every check is also shown a fault made for it: a thing moved away, which it has to report.
"""

import sys
import unittest
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import cxx  # noqa: E402

if cxx.compiler():
    sys.path.insert(0, str(HERE.parent / "worldtest"))
    import findings
    import fixtures
    import island
    import placement
    from placement import DOWN, UP, said


@unittest.skipIf(cxx.compiler() is None, "no C++ compiler: the geometry kernel cannot be built")
class Placed(unittest.TestCase):
    """The island once per process."""

    @classmethod
    def setUpClass(cls):
        cls.world = island.load()
        if "place" not in Placed.__dict__:
            Placed.place = placement.Place(cls.world)
        cls.body = fixtures.Body()

    def check(self, rules, found):
        """found: (rule, what, detail), or (what, detail) for a single rule. The rules are named so that accepted findings that
        are gone show even when nothing is found."""
        if isinstance(rules, str):
            rules, found = [rules], [(rules, *f) for f in found]
        ledger = findings.Findings("placement", rules)
        for f in found:
            ledger.add(*f)
        ledger.verify(self)

    def spots(self, kind):
        actors = self.world.of(kind)
        self.assertTrue(actors, f"the level has no {kind} any more")
        return actors, np.array([list(a.location) for a in actors], float)

    def some(self, items, n=20):
        """n of the items from all over the island, the same ones whatever their order."""
        items = items[np.lexsort(self.place.matrix[items, 0].round(0).T)]
        return items[:: max(1, len(items) // n)][:n]

    def moved(self, items, by):
        """The matrices of items, moved in the world."""
        matrix = self.place.matrix[items].copy()
        matrix[:, 0] += by
        return matrix


def whole(found):
    """Without what is only near a limit."""
    return [f for f in found if not isinstance(f[-1], findings.Nearly)]


def rules(found):
    return {f[0] for f in found}


class StandingTests(Placed):
    """Furniture, crates, rocks, lamps, pictures: the first things a player sees when a room or a terrace was moved."""

    RULES = ("floating", "half in the air", "sunk", "off its wall or ceiling", "sunk into its wall or ceiling")

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.props = cls.place.prop & ~cls.place.plant & ~np.isin(cls.place.mesh, [
            m for m in np.unique(cls.place.mesh[cls.place.prop]) if cls.floats(str(m))])

    @classmethod
    def floats(cls, mesh):
        """Boats and the mill wheel are carried by something else."""
        if "moving" not in cls.__dict__:
            cls.moving = {i.mesh for i in cls.world.items if i.actor.kind in ("DAFloatingActor", "DASpinner")}
        return mesh in cls.moving

    def test_everything_stands_hangs_or_leans_on_something(self):
        """No crate hovers over its stack, no bench ends in mid-air or sinks into a flower bed, no lamp hangs from nothing,
        no picture floats before its wall or has gone into it."""
        self.check(self.RULES, ((rule, self.place.name(items[k]), detail) for _, items in self.place.groups(self.props)
                                  for rule, k, detail in self.place.standing(items)))

    def one(self, mesh):
        """Items of a mesh the check has nothing against."""
        items = self.place.group(mesh)
        bad = {k for _, k, _ in self.place.standing(items)}
        items = np.delete(items, sorted(bad))
        self.assertTrue(len(items), f"no {mesh} left to move")
        return self.some(items)

    def test_a_thing_that_was_moved_is_noticed(self):
        for mesh, by, rule in (("SM_Bench", (0, 0, 30), "floating"), ("SM_Bench", (0, 0, -60), "sunk"), ("SM_Rock_A", (0, 0, 900), "floating"),
                               ("SM_LampPost", (0, 0, 30), "floating"), ("SM_Int_CeilingLamp", (0, 0, -40), "off its wall or ceiling"),
                               ("SM_Int_CeilingLamp", (0, 0, 40), "sunk into its wall or ceiling")):
            with self.subTest(mesh=mesh, by=by):
                items = self.one(mesh)
                found = [f for f in whole(self.place.standing(items, self.moved(items, by))) if f[0] == rule]
                self.assertGreaterEqual(len(found), 0.8 * len(items), f"{rule}: only {len(found)} of {len(items)}")

    def test_a_picture_that_left_its_wall_is_noticed(self):
        items = self.one("SM_Int_Painting")
        for by, rule in ((25, "off its wall or ceiling"), (-9, "sunk into its wall or ceiling")):
            matrix = self.place.matrix[items].copy()
            matrix[:, 0] += by * matrix[:, 2]                             # +y leads into the room
            self.assertGreaterEqual(len([f for f in whole(self.place.standing(items, matrix)) if f[0] == rule]), 0.6 * len(items), rule)

    def test_a_thing_pushed_over_an_edge_is_noticed(self):
        """A crate moved until only a corner of it is left on the crate or pallet that carries it."""
        shape, seen = self.place.shape("SM_Crate"), 0
        items = self.one("SM_Crate")
        for by in ((0.8, 0.0), (0.0, 0.8)):
            matrix = self.place.matrix[items].copy()
            matrix[:, 0] += by[0] * shape.size[0] * matrix[:, 1] + by[1] * shape.size[1] * matrix[:, 2]
            matrix[:, 0, 2] += 0.5
            seen += len([f for f in whole(self.place.standing(items, matrix)) if f[0] in ("half in the air", "floating")])
        self.assertTrue(seen, "no crate of the stacks was missed")


class CrowdedTests(Placed):
    """Two things in one place: they flicker, or one of them is never seen."""

    def test_nothing_stands_twice_in_one_place(self):
        items = np.flatnonzero(self.place.seen)
        self.check("twice in one place", ((self.place.name(items[a]), "") for a, _ in self.place.twins(items)))

    def test_texts_lights_and_people_do_not_share_a_place(self):
        found = []
        for kind, near in (("PointLight", 5), ("TextRenderActor", 2), ("DAStudentNPC", 60), ("DAEmitter", 5), ("DAInteractable", 40)):
            actors, at = self.spots(kind)
            # (two sides of one sign, a mist and a spray at one nozzle)
            mark = [f"{a.props.get('kind')} {a.props.get('ring')} " + f"{fixtures.frame(a)[1].round()}" * (kind == "TextRenderActor")
                    for a in actors]
            found += self.pairs(kind, at, mark, near, actors)
        self.check(["actors in one place"], found)

    def pairs(self, kind, at, mark, near, actors):
        order = np.argsort(at[:, 0])
        for n, a in enumerate(order):
            for b in order[n + 1:]:
                if at[b, 0] - at[a, 0] > near:
                    break
                if mark[a] == mark[b] and np.linalg.norm(at[a] - at[b]) < near:
                    yield "actors in one place", f"{kind} at {self.world.where(at[min(a, b)])}", f"{actors[a].label} and {actors[b].label}"

    def test_trees_keep_their_distance(self):
        """Two trunks in one another look like a fault of the trunk."""
        trees = np.flatnonzero(self.place.seen & (np.char.find(self.place.mesh.astype(str), "Tree") >= 0))
        at = self.place.matrix[trees, 0] * (1, 1, 0)
        self.assertGreater(len(trees), 1000)
        near = [self.place.name(trees[a]) for a, b in self.close(at, 60)]
        self.assertFalse(near, f"\ntrees whose trunks stand less than 60 cm from another one: {near[:20]}")
        at[1, :2] = at[0, :2] + 30
        self.assertEqual(len(self.close(at, 60)), 1)

    @staticmethod
    def close(at, near):
        order = np.argsort(at[:, 0])
        at, found = at[order], []
        for step in range(1, len(at)):
            beside = np.flatnonzero(at[step:, 0] - at[:-step, 0] < near)
            if not len(beside):
                return found
            found += [(order[k], order[k + step]) for k in beside if np.linalg.norm(at[k + step] - at[k]) < near]

    def test_a_copy_is_noticed(self):
        items = self.place.group("SM_Bench")
        matrix = self.place.matrix[items].copy()
        self.assertFalse(self.place.twins(items, matrix))
        matrix[5] = matrix[2]
        matrix[5, 0] += 1.5
        self.assertEqual({frozenset(p) for p in self.place.twins(items, matrix)}, {frozenset((2, 5))})
        actors, at = self.spots("PointLight")
        at[7] = at[3]
        self.assertEqual(len(list(self.pairs("PointLight", at, [""] * len(at), 5, actors))), 1)


class InsideTests(Placed):
    """Things that ended up in a cupboard, a wall or another crate."""

    def test_nothing_is_inside_another_thing(self):
        """Half of the thing's skin or more is inside something solid."""
        found, place = [], self.place
        for mesh, items in place.groups(place.prop & ~place.plant & ~place.stone):
            for k, share, host in place.buried(items):
                # the bedding is made with the room and wraps the bed frame that stands in it
                if not (mesh == "SM_Int_OldBed" and place.loose[host]):
                    found.append((place.name(items[k]), placement.said(share >= 0.45, f"{share:.0%} in {self.world.name(host)}")))
        self.check("inside another thing", found)

    def test_a_thing_put_into_another_is_noticed(self):
        barrels, crates = self.place.group("SM_Barrel")[:10], self.place.group("SM_Crate")[:10]
        matrix = self.place.matrix[barrels].copy()
        matrix[:, 1:] *= 0.5
        matrix[:, 0] = self.place.matrix[crates, 0] + 20 * UP
        self.assertGreaterEqual(len(list(self.place.buried(barrels, matrix))), 9)
        self.assertEqual(list(self.place.buried(barrels, self.moved(barrels, 100000 * UP))), [])


class PlantTests(Placed):
    """Grass, bushes and trees are scattered by rule; a rule that forgot a road or a new house shows here."""

    RULES = ("plant floating", "plant buried", "plant on paving", "plant under water", "plant in a doorway")

    def found(self, items, matrix=None, doors=None):
        at = self.place.matrix[items] if matrix is None else matrix
        yield from self.place.growing(items, matrix)
        for k in np.flatnonzero((doors or fixtures.Doors(self.place)).holds(at[:, 0]) >= 0):
            yield "plant in a doorway", k, ""

    def test_plants_grow_where_plants_can(self):
        """On soil, at its level, not on roads and floors, in a doorway or at the bottom of a river, nor walled in below a
        house, where they only cost time."""
        items = np.flatnonzero(self.place.prop & self.place.plant)
        self.assertGreater(len(items), 100000)
        found = []
        for rule, k, detail in self.found(items):
            what = self.place.name(items[k])
            if rule == "plant buried":                                  # one entry for all that are under the same thing
                zone = what.split(" at ")[1].split(" (")[0]
                what, detail = f"{self.place.mesh[items[k]]} in {zone}, {detail}", what
            found.append((rule, what, detail))
        self.check(self.RULES, found)

    def test_a_plant_out_of_place_is_noticed(self):
        items, doors = self.some(self.place.group("SM_Fern_A"), 40), fixtures.Doors(self.place)
        items = np.delete(items, [k for _, k, _ in self.found(items, doors=doors)])[:20]
        inside = self.place.matrix[items].copy()
        inside[:, 0] = doors.matrix[: len(items), 0]
        road = self.place.matrix[items].copy()
        road[:, 0] = self.on_the_road(len(items))
        wet = self.place.matrix[items].copy()
        wet[:, 0] = self.place.matrix[self.place.group("SM_Rowboat")[0], 0] - 60 * UP
        for matrix, rule in ((self.moved(items, 40 * UP), "plant floating"), (self.moved(items, -300 * UP), "plant buried"),
                             (road, "plant on paving"), (inside, "plant in a doorway"), (wet, "plant under water")):
            some = [f for f in self.found(items, matrix, doors) if f[0] == rule]
            self.assertGreaterEqual(len(some), 0.9 * len(items), rule)

    def on_the_road(self, n):
        """n points on the main road."""
        item = self.place.group("SM_Road_main_road")[:1]
        tris = placement.triangles(self.world.meshes.block("SM_Road_main_road"))[0].mean(1).astype(float)
        at = self.place.points(tris[:: len(tris) // (4 * n)], self.place.matrix[item])[0]
        r = self.place.firm.rays(at + 60 * UP, DOWN, far=100)
        return at[r.item == item[0]][:n]


class DoorTests(Placed):
    """Every door of the island: whether it stands in an opening and whether the player gets through."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.doors = fixtures.Doors(cls.place)

    def test_doors_fill_an_opening_that_is_free(self):
        """No wall behind the leaf, no gap between leaf and frame, no hole in the floor under it."""
        doors, found = self.doors, []
        share, by = doors.covered(doors.matrix)
        for k in np.flatnonzero(share > 0.2):
            found.append(("door before a wall", doors.name(k), f"{share[k]:.0%} of the opening filled by {self.world.name(by[k])}"))
        gap = doors.frames(doors.matrix)
        for k in np.flatnonzero((gap > 6).any(1)):
            found.append(("gap beside a door", doors.name(k), "left {:.0f}, right {:.0f}, above {:.0f} cm".format(*gap[k])))
        found += [("crack in the floor of a door", doors.name(k), "") for k in np.flatnonzero(doors.cracks(doors.matrix))]
        self.check(["door before a wall", "gap beside a door", "crack in the floor of a door"], found)

    def test_one_can_walk_through_every_door(self):
        """The player's own body, with his step height, gets from the threshold into both rooms."""
        done, by = self.doors.passable(self.doors.matrix, self.body)
        self.check("no way through a door", ((self.doors.name(k), f"{' and '.join(np.array(['inside', 'outside'])[~done[k]])}"
                                               f": {self.world.name(by[k])}") for k in np.flatnonzero(~done.all(1))))

    def test_door_leaves_swing_free(self):
        """A leaf that swings through a cupboard or a railing; it stops nobody but looks broken."""
        met = self.doors.swept(self.doors.matrix)
        self.check("door swings through something", ((self.doors.name(k), self.world.name(met[k]))
                                                      for k in np.flatnonzero(met >= 0)))

    def test_a_door_in_the_wrong_place_is_noticed(self):
        doors, some = self.doors, slice(0, None)
        aside = doors.matrix[some].copy()
        aside[:, 0] += 25 * aside[:, 1]
        self.assertGreater((doors.frames(aside) > 6).any(1).mean(), 0.8)
        turned = doors.matrix.copy()
        turned[:, 1], turned[:, 2] = doors.matrix[:, 2], -doors.matrix[:, 1]
        self.assertGreater((doors.swept(turned)[~doors.slides] >= 0).mean(), 0.6)
        walled = doors.matrix.copy()
        walled[:, 0] += (doors.width + 30)[:, None] * walled[:, 1]
        self.assertGreater((doors.covered(walled)[0] > 0.2).mean(), 0.8)
        self.assertLess(doors.passable(walled[:60], self.body)[0].all(1).mean(), 0.2)
        high = doors.matrix.copy()
        high[:, 0, 2] += 200
        self.assertGreater(doors.cracks(high).mean(), 0.9)


class ReadingTests(Placed):
    """Signs and lamps."""

    TEXT = ("text in its board", "text without a board", "text wider than its board", "text behind something")

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.texts = fixtures.Texts(cls.place)
        cls.shine = np.concatenate([fixtures.glowing(cls.place), fixtures.lamp_points(cls.place)[0]])

    def test_every_text_can_be_read(self):
        """It lies on the face of its board, not in it, before thin air, over its edges or behind a shelf; it is seen from
        one side only, so that one turned round has its board before it."""
        self.check(self.TEXT, ((rule, self.texts.name(k), detail) for rule, k, detail in self.texts.faults(self.texts.matrix)))

    def test_a_misplaced_text_is_noticed(self):
        texts = self.texts
        bad = {k for _, k, _ in texts.faults(texts.matrix)}
        good = np.array([k for k in range(len(texts.text)) if k not in bad])

        def share(matrix, *names):
            return len({k for r, k, _ in texts.faults(matrix) if r in names} - bad) / len(good)
        for by, rule in ((-6, "text in its board"), (40, "text without a board")):
            matrix = texts.matrix.copy()
            matrix[:, 0] += by * matrix[:, 1]
            self.assertGreater(share(matrix, rule), 0.7, rule)
        turned = texts.matrix.copy()
        turned[:, 1:3] *= -1
        self.assertGreater(share(turned, *self.TEXT), 0.9)
        width, texts.width = texts.width, texts.width * 6
        try:
            self.assertGreater(share(texts.matrix, "text wider than its board", "text in its board"), 0.3)
        finally:
            texts.width = width

    def lights(self):
        actors, at = self.spots("PointLight")
        return actors, at, [a.parts["PointLightComponent"].calls for a in actors]

    def test_light_comes_from_something(self):
        """A pool of light on the ground at night without a lamp, a window or a fire near it. The lights of one place are
        one entry: most of them light a hall or a facade as a whole."""
        _, at, _ = self.lights()
        dark, found = np.flatnonzero(np.isinf(fixtures.nearest(at, self.shine, 300.0))), {}
        for k in dark:
            found.setdefault(self.world.where(at[k]).split(" (")[0], []).append(k)
        self.check("light from nothing", ((f"{len(ks)} in {zone}", ", ".join(self.world.where(at[k]).split(" (")[1][:-1] for k in ks[:4]))
                                          for zone, ks in found.items()))

    def test_every_lamp_has_its_light(self):
        """The lamps the asset scripts give a light: posts, lanterns, chandeliers, buoys."""
        points, items = fixtures.lamp_points(self.place)
        known = np.isin(self.place.mesh[items], list(fixtures.lamps()))
        self.assertGreater(known.sum(), 500)
        _, at, _ = self.lights()
        away = fixtures.nearest(points[known], at, 40.0)
        self.check("lamp without light", ((self.place.name(i), "") for i in items[known][np.isinf(away)]))

    def test_no_light_with_shadows_sits_in_something(self):
        """It would light nothing but the inside of a wall."""
        actors, at, calls = self.lights()
        casts = np.array([bool(c["set_cast_shadows"][0]) for c in calls])
        inside = self.place.within(at)
        self.assertGreater((inside >= 0).sum(), 100, "the lights of the lamp posts sit in their lanterns")
        self.check("light shut in", ((self.world.where(at[k]), self.world.name(inside[k]))
                                      for k in np.flatnonzero(casts & (inside >= 0))))

    def test_a_light_without_a_lamp_is_noticed(self):
        _, at, _ = self.lights()
        self.assertGreater(np.isinf(fixtures.nearest(at + 1500 * UP, self.shine, 300.0)).mean(), 0.8)
        self.assertLess(np.isinf(fixtures.nearest(at, self.shine, 300.0)).mean(), 0.25)
        points, _ = fixtures.lamp_points(self.place)
        self.assertGreater(np.isinf(fixtures.nearest(points + 150 * UP, at, 40.0)).mean(), 0.8)


class EffectTests(Placed):
    """Smoke, spray, fireflies, wet stones and the sound of water."""

    RULES = ("effect under the ground", "smoke from nothing", "mist without water", "spray beside the water", "fireflies too high")

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.wet = fixtures.Wet(cls.place)

    def test_effects_are_at_their_source(self):
        """Smoke over a chimney or a fire, jets that come down in the basin, mist over water, fireflies over the grass."""
        actors, at = self.spots("DAEmitter")
        self.check(self.RULES, ((rule, f"{str(actors[k].props['kind']).split('.')[-1].lower()} at {self.world.where(at[k])}", detail)
                                  for rule, k, detail in fixtures.effects(self.place, self.wet, actors, at)))

    def test_an_effect_away_from_its_source_is_noticed(self):
        actors, at = self.spots("DAEmitter")
        kind = np.array([str(a.props["kind"]).split(".")[-1] for a in actors])

        def share(by, rule, *kinds):
            hit = {k for r, k, _ in fixtures.effects(self.place, self.wet, actors, at + by) if r == rule}
            return len(hit & set(np.flatnonzero(np.isin(kind, kinds)))) / np.isin(kind, kinds).sum()
        self.assertGreater(share(-600 * UP, "effect under the ground", "FIREFLIES"), 0.9)
        self.assertGreater(share(900 * UP, "fireflies too high", "FIREFLIES"), 0.9)
        self.assertGreater(share(800 * UP, "smoke from nothing", "SMOKE", "SPARKS"), 0.9)
        self.assertGreater(share((2500, 0, 0), "spray beside the water", "SPRAY", "JET"), 0.9)
        self.assertGreater(share((0, 6000, 0), "mist without water", "MIST"), 0.6)

    def decals(self):
        actors, _ = self.spots("DecalActor")
        size = np.array([list(a.parts["DecalComponent"].props["decal_size"]) for a in actors], float)
        return np.array([fixtures.frame(a) for a in actors]), size

    def test_decals_reach_a_surface(self):
        matrix, size = self.decals()
        share = fixtures.decals(self.place, matrix, size)
        self.check("decal on nothing", ((self.world.where(matrix[k, 0]), "") for k in np.flatnonzero(share < 0.1)))
        matrix[:, 0, 2] += 5000
        self.assertGreater((fixtures.decals(self.place, matrix, size) < 0.1).mean(), 0.9)

    def test_water_is_heard_where_it_is(self):
        actors, at = self.spots("DAAmbientSound")
        names = [a.props["sound"].name for a in actors]
        self.assertTrue(set(fixtures.HEARD) <= set(names), "the sounds of water have other names now")
        found = list(fixtures.sounds(self.place, self.wet, names, at))
        self.check("water heard far from it", ((f"{names[k]} at {self.world.where(at[k])}", "") for k in found))
        self.assertGreater(len(list(fixtures.sounds(self.place, self.wet, names, at + 9000 * UP))), 25)


class PeopleTests(Placed):
    """Where the game puts people and what they use."""

    def stands(self, rule, names, at, least=-30.0, most=145.0):
        """A place to stand is on a floor within these heights under the point, with room for the body."""
        drop, stuck = fixtures.stand(self.place, self.body, at)
        for k, name in enumerate(names):
            what = f"{name} at {self.world.where(at[k])}"
            if not least <= drop[k] <= most:
                yield rule, what, "no floor under it" if np.isinf(drop[k]) else f"{drop[k]:.0f} cm over the floor"
            elif stuck[k] >= 0:
                yield rule, what, f"stuck in {self.world.name(stuck[k])}"

    def test_people_are_put_on_a_floor_with_room_to_stand(self):
        """The student in the water beside the jetty, the shopkeeper in his counter; also where they walk to."""
        npcs, at = self.spots("DAStudentNPC")
        walks = [(a.label, list(p)) for a in npcs for p in a.props["wander_points"]]
        self.assertGreater(len(walks), 100)
        spawns, home = self.spots("DANpcSpawnPoint")
        self.check(["person", "walk"], [
            *self.stands("person", [a.label for a in npcs], at), *self.stands("person", [a.label for a in spawns], home),
            *self.stands("walk", [n for n, _ in walks], np.array([p for _, p in walks], float))])

    def test_the_story_and_the_portals_set_the_player_down_safely(self):
        """The first steps after a scene, a portal or the start of the game: on the floor, neither in a wall nor in the air."""
        anchors, at = self.spots("DASceneAnchor")
        stand = [k for k, a in enumerate(anchors) if str(a.props["kind"]).split(".")[-1] in ("PLAYER", "NPC")]
        self.assertGreater(len(stand), 50)
        start, first = self.spots("PlayerStart")
        doors, here = self.spots("DAInteriorPortal")
        there = np.array([list(a.props["target_location"]) for a in doors], float)
        self.check(["anchor", "player start", "portal", "arrival"], [
            *self.stands("anchor", [anchors[k].label for k in stand], at[stand]),
            *self.stands("player start", [a.label for a in start], first),
            *self.stands("portal", [a.label for a in doors], here), *self.stands("arrival", [a.label for a in doors], there)])

    def test_cameras_of_the_story_are_in_the_open(self):
        anchors, at = self.spots("DASceneAnchor")
        eyes = [k for k, a in enumerate(anchors) if str(a.props["kind"]).endswith("CAMERA")]
        self.assertTrue(eyes)
        inside = self.place.within(at[eyes], deep=0.5)
        self.check("camera in something", ((anchors[k].label, self.world.name(i)) for k, i in zip(eyes, inside) if i >= 0))
        crates = self.place.matrix[self.place.group("SM_Crate")[:20], 0]
        self.assertTrue((self.place.within(crates + 40 * UP) >= 0).all())

    def test_what_can_be_used_can_be_reached(self):
        """Signs, card shop, duel fields: somewhere within their radius the player can stand."""
        actors, at = self.spots("DAInteractable")
        radius = np.array([a.props["radius"] for a in actors], float)
        ok = fixtures.reach(self.place, self.body, at, radius)
        self.check("out of reach", ((f"{actors[k].label} at {self.world.where(at[k])}", "") for k in np.flatnonzero(~ok)))
        self.assertLess(fixtures.reach(self.place, self.body, at + 1500 * UP, radius).mean(), 0.1)

    def test_a_person_in_the_air_or_in_a_wall_is_noticed(self):
        npcs, at = self.spots("DAStudentNPC")
        names = [a.label for a in npcs]
        self.assertGreater(len(list(self.stands("person", names, at + 300 * UP))), 0.9 * len(at))
        crates = self.place.matrix[self.place.group("SM_Container_Blue"), 0]
        self.assertEqual(len(list(self.stands("person", ["x"] * len(crates), crates + 5 * UP))), len(crates))


class WaterTests(Placed):
    """The sea, the lake, rivers and pools, and what floats on them."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.keel = 100 * placement.number(r"BOAT_KEEL = ([\d.]+)", "Tools", "alignment_check.py")
        cls.afloat = np.array([i for i, it in enumerate(cls.world.items) if it.actor.kind == "DAFloatingActor" and not it.collision])

    def test_water_ends_at_its_banks(self):
        """The edge of every river, lake and pool is under the ground or at a wall: no sheet of water in the air beside it."""
        rims = list(fixtures.rims(self.place))
        at = np.array([e for _, e in rims]).reshape(-1, 3)
        self.check("water ends in the air", ((f"{self.place.mesh[rims[f[0]][0]]} at {self.world.where(fixtures.middle(at, f))}",
                                               said(len(f) > 3, f"{len(f)} edges")) for f in fixtures.flocks(at, 1000.0) if len(f) > 1))

    def test_boats_float(self):
        """At the level of their water, with some of it under the keel, and not in the quay."""
        self.assertGreater(len(self.afloat), 20)
        found = fixtures.boats(self.place, self.afloat, self.place.matrix[self.afloat], self.keel)
        self.check(["boat off the water", "boat aground", "boat in something"],
                   ((rule, self.place.name(self.afloat[k]), detail) for rule, k, detail in found))

    def test_a_hole_in_the_water_is_an_edge(self):
        """Two triangles share an edge although the last digit of their corners differs, across a round number as well."""
        a = np.array([[(0, 0, 0), (100.5, 0, 0), (100.5, 100.5, 0)], [(0, 0, 0), (100.4999, 100.5001, 0), (0, 100, 0)]], float)
        self.assertEqual(len(fixtures.rim(a)), 4)
        a[1, 1] += (3, 3, 0)
        self.assertEqual(len(fixtures.rim(a)), 6)

    def test_moved_water_and_boats_are_noticed(self):
        self.assertGreater(len(list(fixtures.rims(self.place, down=-120.0))), 1000)
        matrix = self.place.matrix[self.afloat]
        for by, rule in (((0, 0, 40), "boat off the water"), ((0, 0, -60), "boat off the water")):
            found = fixtures.boats(self.place, self.afloat, self.moved(self.afloat, by), self.keel)
            self.assertEqual({k for r, k, _ in found if r == rule}, set(range(len(matrix))))
        shore = matrix[:1].copy()
        shore[0, 0, :2] = self.at_the_shore()
        shore[0, 0, 2] = 0
        self.assertIn("boat aground", rules(fixtures.boats(self.place, self.afloat[:1], shore, self.keel)))

    def at_the_shore(self):
        """A place where the sea is a few centimetres deep: down the beach from the land into the water."""
        ground = self.place.part((self.world.mask & island.GROUND) != 0)
        way = np.stack([np.linspace(86000, 112000, 4000), np.full(4000, 66000.0), np.full(4000, 5000.0)], 1)
        height = 5000 - ground.rays(way, DOWN, far=20000).distance
        return way[np.flatnonzero((height < -2) & (height > -15))[0], :2]


class GroundTests(Placed):
    """The ground under and in the buildings."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.feet = fixtures.Footprint(cls.place)

    def flocks(self, low, by):
        """Low points in one entry per place, named after the building."""
        for f in fixtures.flocks(self.feet.at[low], 100.0):
            yield f"{self.place.mesh[by[low[f[0]]]]} at {self.world.where(fixtures.middle(self.feet.at[low], f))}", len(f)

    def test_no_floor_hangs_over_the_ground(self):
        """A house on a slope whose floor one can look under. (The wells and steps of single walls: test_alignment.py.)"""
        # (one open way of 16, or a few round a single point, may be a gap in a hedge or between two planks: no finding of its own)
        wide = {what for what, _ in self.flocks(*self.feet.open_below(self.feet.at, 5))}
        self.check("open under the floor", ((what, said(ways > 1 and (size > 1 or what in wide), f"{size} m2"))
                                            for ways in (2, 1) for what, size in self.flocks(*self.feet.open_below(self.feet.at, ways))))

    def test_no_ground_in_the_rooms(self):
        """Terrain that comes up through the floor of a room."""
        self.check("ground in a room", ((what, f"{size} m2") for what, size in self.flocks(*self.feet.ground_inside(self.feet.at))))

    def test_moved_ground_is_noticed(self):
        lower = self.feet.at - 60 * UP
        self.assertGreater(len(self.feet.open_below(lower)[0]), len(self.feet.open_below(self.feet.at)[0]) + 200)
        self.assertGreater(len(self.feet.ground_inside(self.feet.at + 90 * UP)[0]), 200)


if __name__ == "__main__":
    unittest.main()
