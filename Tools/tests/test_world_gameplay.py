"""The game's own C++ at work on the exported island, without Unreal: Tools/worldtest/gamehost.py compiles the actors, the player
and the subsystems as they are (against Tools/tests/world/WorldShim.h), puts the level's actors where the level script puts them
and lets time pass; walls, floors and water are the exported meshes. What the player would notice is judged by
Tools/worldtest/gameplay.py; what is known and may stay is in Tools/worldtest/accepted/gameplay.json.

Every rule is also shown a fault made for it, which it has to report.
"""

import re
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import cxx  # noqa: E402

NO_HOST = None if cxx.compiler() else "no C++ compiler: the game's code cannot be built"
if NO_HOST is None and Path(str(cxx.compiler())).stem.lower() == "cl":
    NO_HOST = "the host of the game's code needs clang++ or g++ (MSVC's own compiler is not supported)"
if NO_HOST is None:
    sys.path.insert(0, str(HERE.parent / "worldtest"))
    import findings
    import gamehost
    import gameplay as rules
    import island

UP = np.array([0.0, 0.0, 1.0])


@unittest.skipIf(NO_HOST, NO_HOST)
class Played(unittest.TestCase):
    KINDS = gamehost.Game.PLACED if NO_HOST is None else ()

    @classmethod
    def setUpClass(cls):
        cls.isle = island.load()

    def game(self, *kinds, edit=None, player=True, **how):
        """A new world. edit: {actor or kind: properties, or a function of the row} - the faults planted in it."""
        edit = edit or {}

        def change(kind, actor, row):
            for key, new in edit.items():
                if key is actor or key == kind:
                    if callable(new):
                        return new(row)
                    row["props"].update(new)

        game = gamehost.Game(self.isle, kinds or self.KINDS, edit=change, **how)
        if player:
            start = self.of("PlayerStart")[0]
            game.player(rules.spot(start) - UP * 95, start.rotation.yaw)
        return game

    def of(self, kind):
        actors = self.isle.of(kind)
        self.assertTrue(actors, f"the level has no {kind} any more")
        return actors

    def check(self, names, found):
        ledger = findings.Findings("gameplay", names)
        for f in found:
            ledger.add(*f)
        ledger.verify(self)

    def caught(self, rule, found, what=""):
        self.assertTrue(
            [f for f in found if f[0] == rule and what in f[1] and not isinstance(f[2], findings.Nearly)],
            f"'{rule}' does not see the fault made for it; found: {found[:5]}",
        )


def moved(by):
    def change(row):
        row["location"] = [a + b for a, b in zip(row["location"], by)]

    return change


class HostTests(Played):
    """The stand-in for the engine itself: what it answers is the geometry's own answer."""

    def test_turns_as_the_engine_turns(self):
        """A mirrored or swapped axis here would put every door leaf and every camera on the wrong side."""
        import engine

        game = self.game("DAIslandManager", player=False)
        for pitch, yaw, roll in ((0, 90, 0), (30, 0, 0), (0, 0, 40), (-20, 130, 15)):
            got = game.call("transform", rotation=[pitch, yaw, roll], location=[0, 0, 0])
            np.testing.assert_allclose(got["axes"], engine.axes(engine.Rotator(pitch=pitch, yaw=yaw, roll=roll)), atol=1e-5)
            np.testing.assert_allclose(got["rotator"], [pitch, yaw, roll], atol=1e-3)

    def test_sweeps_stop_where_rays_say(self):
        """A capsule that falls on flat ground stops its own height above it; one that starts in a wall says so."""
        game = self.game("DAIslandManager")
        at = rules.spot(self.of("PlayerStart")[0])
        floor = self.isle.scene.rays(at, -UP, 500, mask=island.WALK).point[0, 2]
        hit = game.call(
            "query", shape="capsule", radius=36, half=92, **{"from": (at + UP * 100).tolist(), "to": (at - UP * 200).tolist()}
        )
        self.assertTrue(hit["hit"])
        self.assertAlmostEqual(hit["location"][2], floor + 92, delta=1.0)
        self.assertTrue(
            game.call(
                "query", shape="capsule", radius=36, half=92, **{"from": [at[0], at[1], floor], "to": [at[0], at[1], floor - 9]}
            )["inside"]
        )

    def test_player_walks_and_falls(self):
        """The stick moves the player on the ground at the speed the game says; without ground they fall."""
        game = self.game("DAIslandManager")
        game.tick(1 / 60, 30)
        start = np.array(game.get(game.me, "location"))
        for _ in range(60):
            game.call("input", action="MoveForward", event="triggered", x=1)
            game.tick(1 / 60)
        way = np.linalg.norm((np.array(game.get(game.me, "location")) - start)[:2])
        self.assertGreater(way, 0.5 * game.get(game.me, "max_walk_speed"))
        self.assertLess(way, 1.05 * game.get(game.me, "max_walk_speed"))
        game.call("place", id=game.me, location=(start + UP * 2000).tolist(), yaw=0)
        game.tick(1 / 60, 30)
        self.assertLess(game.get(game.me, "location")[2], start[2] + 1950)


class DoorTests(Played):
    """A door that sticks, hits a cupboard or opens on a wall shuts the player out of a room of the story."""

    def world(self, **how):
        return self.game("DADoor", "DAIslandManager", **how)

    def test_open_shut_and_swing_free(self):
        game, doors = self.world(), self.of("DADoor")
        found, tried = rules.doors_work(game, doors)
        found += rules.doors_swing(game, doors, tried)
        self.check(["door stays shut", "door stays open", "door swings at who comes", "door hardly opens", "door swings through something"], found)

    def test_faults_are_caught(self):
        doors = [d for d in self.of("DADoor") if "SWING" in str(d.props["mode"]) and not d.props["swing_side"]][:3]
        deaf, aside, good = doors
        wall = np.array([-np.sin(np.radians(aside.rotation.yaw)), np.cos(np.radians(aside.rotation.yaw)), 0])
        game = self.world(edit={deaf: {"trigger_radius": 60.0}, aside: lambda row: row.update(location=self.beside_wall(wall))})
        found, tried = rules.doors_work(game, doors)
        self.caught("door stays shut", found, rules.door_name(self.isle, deaf))
        self.assertFalse([f for f in found if rules.door_name(self.isle, good) in f[1]])
        tried[0] = [[s, o, c, []] for s, o, c, _ in tried[0]]
        self.caught("door swings through something", rules.doors_swing(game, doors, tried), rules.door_name(self.isle, aside))
        wrong = [[[-s, o, c, p] for s, o, c, p in tried[2]]]
        self.caught("door swings at who comes", rules.doors_swing(game, [good], wrong))
        early = [[[s, o, c, p[:4]] for s, o, c, p in tried[2]]]
        self.caught("door hardly opens", rules.doors_swing(game, [good], early))
        slow = SimpleNamespace(isle=self.isle, number=game.number, call=lambda *a, **k: [[[1, 0.5, -1, []], [-1, 0.5, 0.5, []]]])
        self.caught("door stays open", rules.doors_work(slow, [good])[0])

    def beside_wall(self, across):
        """A place where a wall runs across the leaf's way: 50 cm before the next thing it could meet from some doorway."""
        for d in self.of("DADoor"):
            at = rules.spot(d) + UP * 100
            hit = self.isle.scene.rays(at + across * 60, across, 1500, mask=island.BUILDING)
            if hit.hit[0] and abs(hit.normal[0] @ across) > 0.99:
                return (hit.point[0] - UP * 100 - across * 50).tolist()
        self.fail("no door with a wall opposite")


class DoorwayTests(Played):
    """Through every door, both ways, as the player walks: a threshold too high or a plinth in the way is a locked door."""

    def test_every_door_lets_through(self):
        self.check(["door cannot be passed"], rules.doors_pass(self.game("DADoor", "DAIslandManager"), self.of("DADoor")))

    def test_faults_are_caught(self):
        for door in self.of("DADoor"):
            a = np.radians(door.rotation.yaw)
            along, out = np.array([np.cos(a), np.sin(a), 0]), np.array([-np.sin(a), np.cos(a), 0])
            beside = rules.spot(door) + along * 1.6 * float(door.props["width"]) + UP * 100
            wall = [self.isle.scene.rays(beside + along * k - out * 60, out, 120, mask=island.WALK).hit[0] for k in range(-60, 61, 20)]
            if all(wall):
                break
        self.assertTrue(all(wall), "no door with a whole wall beside it")
        game = self.game("DADoor", "DAIslandManager", edit={door: moved(along * 1.6 * float(door.props["width"]))})
        self.caught("door cannot be passed", rules.doors_pass(game, [door]))


class PortalTests(Played):
    """The way into the interiors and back: a player who is dropped, stuck or thrown back at once cannot go on."""

    OPEN = {"DAInteriorPortal": {"required_flag": ""}}
    RULES = [
        "portal leads nowhere",
        "portal does not carry",
        "portal misses its target",
        "portal drops the player",
        "portal does not leave the player there",
        "portal arrives in something",
    ]

    def world(self, edit=()):
        return self.game("DAInteriorPortal", "DAIslandManager", edit={**self.OPEN, **dict(edit)})

    def test_carry_there_and_back(self):
        self.check(self.RULES, rules.portals_carry(self.world(), self.of("DAInteriorPortal")))

    def test_faults_are_caught(self):
        portals = {p.props["portal_id"]: p for p in self.of("DAInteriorPortal")}
        way = [p for p in portals.values() if "exit" not in p.props["portal_id"]][:5]
        ends = [portals[p.props["target_portal_id"]] for p in way]

        def aim(p, by):
            return {"required_flag": "", "target_location": [*(np.array(list(p.props["target_location"])) + by)]}

        game = self.world(
            {
                way[1]: {"required_flag": "", "auto_trigger": False, "interactable": False},
                way[2]: aim(way[2], [0, 0, 150]),
                way[3]: aim(way[3], [400, -300, 0]),
                way[4]: aim(way[4], [0, 3000, 0]),
            }
        )
        found = rules.portals_carry(game, [p for pair in zip(way, ends) for p in pair])
        self.caught("portal does not carry", found, way[1].props["portal_id"])
        self.caught("portal drops the player", found, way[2].props["portal_id"])
        self.caught("portal misses its target", found, way[4].props["portal_id"])
        self.caught("portal drops the player", found, way[3].props["portal_id"])  # (beside the room, into the void)
        self.assertFalse([f for f in found if way[0].props["portal_id"] in f[1]])
        lost = SimpleNamespace(
            props={**way[0].props, "target_portal_id": "nowhere"}, location=way[0].location, rotation=way[0].rotation
        )
        self.caught("portal leads nowhere", rules.portals_carry(game, [lost]))

    def test_arrivals_that_do_not_hold_are_caught(self):
        """What the rule makes of a player who is thrown back, and of one who arrives in a wall."""
        a, b = self.of("DAInteriorPortal")[:2]
        a, b = (
            SimpleNamespace(props={"portal_id": n, "target_portal_id": m}, location=x.location, rotation=x.rotation)
            for n, m, x in (("a", "b", a), ("b", "a", b))
        )
        here, there = rules.spot(a), rules.spot(b)

        def fake(way):
            return SimpleNamespace(
                isle=self.isle,
                me=1,
                place=lambda *k: None,
                tick=lambda *k: None,
                call=lambda *k, **n: [[[q.tolist()]] for q in way],
                get=lambda who, *n: {"half_height": 92.0, "capsule_radius": 36.0}[n[0]],
            )

        self.caught(
            "portal does not leave the player there",
            rules.portals_carry(fake([there, here]), [a, b])[:1] if np.linalg.norm(there - here) > 1000 else [],
        )
        wall = self.isle.scene.rays(there, np.array([1.0, 0, 0]), 5000, mask=island.WALK)
        self.assertTrue(wall.hit[0])
        self.caught(
            "portal arrives in something",
            (
                rules.portals_carry(fake([wall.point[0], wall.point[0]]), [a, b])
                if np.linalg.norm(wall.point[0] - there) < 1000
                else []
            ),
        )


class StudentTests(Played):
    """The students of the island, a minute of their strolls: none in a wall, over the ground, stuck or gone."""

    RULES = [
        "student in something",
        "student off the floor",
        "student does not stand",
        "student leaves their place",
        "student never strolls",
        "student pushed off their mark",
    ]

    def test_strolls(self):
        self.check(self.RULES, rules.people_stroll(self.game("DAStudentNPC", "DAIslandManager"), self.of("DAStudentNPC")))

    def test_faults_are_caught(self):
        walkers = [a for a in self.of("DAStudentNPC") if a.props.get("wander_points")][:4]
        lost, still, high, _ = walkers
        home = rules.spot(still)
        game = self.game(
            "DAStudentNPC",
            "DAIslandManager",
            edit={still: {"wander_points": [home.tolist()] * 2}, high: moved(UP * 9000), "DAStudentNPC": lambda row: None},
        )
        lost.props["wander_radius"], old = 2.0, lost.props["wander_radius"]  # (the rule's idea of it, not the game's)
        try:
            found = rules.people_stroll(game, walkers, 25)
        finally:
            lost.props["wander_radius"] = old
        self.caught("student leaves their place", found)
        self.caught("student never strolls", found, still.props["display_name"])
        self.caught("student pushed off their mark", found, high.props["display_name"])
        found = rules.people_stroll(self.game("DAStudentNPC", "DAIslandManager", edit={high: moved(UP * 60000)}), [high], 6)
        self.caught("student does not stand", found)
        self.caught("student off the floor", found)

    def test_bodies_in_things_are_caught(self):
        at = rules.spot(self.of("PlayerStart")[0])
        floor = self.isle.scene.rays(at, -UP, 500, mask=island.WALK).point[0] + UP * 94
        wall = next(
            r.point[0]
            for r in (
                self.isle.scene.rays(floor, np.array([np.cos(a), np.sin(a), 0]), 20000, mask=island.WALK)
                for a in np.arange(0, 6.3, 0.2)
            )
            if r.hit[0]
        )
        fine, over, inside = rules.in_the_way(self.isle, [floor, floor + UP * 50, wall], 92, 36)
        self.assertEqual(fine, [])
        self.assertRegex(" ".join(over), "above the floor")
        self.assertRegex(" ".join(inside), "^in ")


class TimetableTests(Played):
    """Whoever the timetable puts somewhere has room there, at every hour and in every event of the story."""

    RULES = [
        "spawned student in something",
        "spawned student off the floor",
        "spawned student does not stand",
        "two students in one place",
        "spawn point never used",
    ]

    def world(self, **how):
        return self.game("DANpcSpawnPoint", "DANpcDirector", "DAIslandManager", **how)

    def test_every_hour(self):
        self.check(self.RULES, rules.people_scheduled(self.world(), self.of("DANpcSpawnPoint")))

    def test_faults_are_caught(self):
        points = self.of("DANpcSpawnPoint")
        wall, high, off, twin = points[1], points[8], points[9], points[10]
        nurse = next(a for a in self.of("DAStudentNPC") if not a.props.get("wander_points"))
        ray = self.isle.scene.rays(rules.spot(wall) + UP * 95, np.array([1.0, 0, 0]), 5000, mask=island.WALK)
        self.assertTrue(ray.hit[0])
        game = self.world(
            edit={
                wall: moved([ray.distance[0], 0, 0]),
                high: moved(UP * 60000),
                off: {"enabled": False},
                twin: lambda row: row.update(location=(rules.spot(nurse) - UP * 95).tolist()),
            }
        )
        found = rules.people_scheduled(game, points)
        self.caught("spawned student in something", found, wall.props["spawn_point_id"])
        self.caught("spawned student does not stand", found, high.props["spawn_point_id"])
        self.caught("spawned student off the floor", found, high.props["spawn_point_id"])
        self.caught("two students in one place", found, twin.props["spawn_point_id"])
        self.caught("spawn point never used", found, off.props["spawn_point_id"])


class InteractTests(Played):
    """Signs, duel fields, beds, portals and people: the interact key has to take the one the player stands at."""

    RULES = ["nowhere to stand at it", "the interact key takes something else", "it is behind something"]

    def test_everything_can_be_used(self):
        found, things = rules.things_reached(self.game())
        self.assertGreater(len(things), 200)
        self.check(self.RULES, found)

    def test_faults_are_caught(self):
        signs = [a for a in self.of("DAInteractable") if "SIGN" in str(a.props["kind"])]
        deep, twin = signs[0], signs[1]
        game = self.game(
            "DAInteractable",
            "DAIslandManager",
            edit={
                deep: moved(-UP * 3000),
                twin: lambda row: row.update(location=[*np.array(rules.spot(signs[2])) + [1, 0, 0]])
                or row["props"].update(radius=9.0),
                "DAInteractable": lambda row: None,
            },
        )
        found, _ = rules.things_reached(game)
        self.caught("nowhere to stand at it", found, deep.props["title"])
        self.caught("the interact key takes something else", found, twin.props["title"])
        fake = SimpleNamespace(
            isle=self.isle,
            call=lambda do, **k: (
                [dict(id=1, name="x", at=[0, 0, 0], radius=9, **{"class": "ADAX"})] if do == "interactables" else [[5, 5, 0, 0]]
            ),
        )
        self.caught("it is behind something", rules.things_reached(fake)[0])


class DayTests(Played):
    """Night with the lamps out, or a sun that shines up through the ground, spoils every place at once."""

    RULES = ["the hour has the wrong light", "lamps at the wrong time", "light from below the horizon", "pitch dark"]

    def test_round_the_clock(self):
        found, _ = rules.day_and_night(self.game())
        self.assertGreater(len(rules.lamps(self.isle)), 100)
        self.check(self.RULES, found)

    def test_faults_are_caught(self):
        lamp = rules.lamps(self.isle)[0]
        found, states = rules.day_and_night(self.game(edit={lamp: lambda row: row.update(tags=[])}))
        self.caught("lamps at the wrong time", found)
        self.assertTrue(states)
        for rule, state in (
            ("the hour has the wrong light", dict(on="0", sun=[[0, 0, -1], 0], moon=[[0, 0, -1], 1])),
            ("light from below the horizon", dict(on="0", sun=[[0, 0, 1], 9], moon=[[0, 0, 1], 0])),
            ("pitch dark", dict(on="1", sun=[[0, 0, 1], 0], moon=[[0, 0, 1], 0])),
        ):
            fake = SimpleNamespace(
                isle=self.isle, manager=1, number=lambda a: 1, call=lambda do, hours, state=state, **k: [state] * len(hours)
            )
            self.caught(rule, rules.day_and_night(fake)[0])

    def test_lighthouse(self):
        self.check(
            ["beam by day", "no beam by night", "the beam ends at the tower", "the beam does not turn round"],
            rules.lighthouse(self.game("DALighthouseBeam", "DAIslandManager")),
        )

    def test_lighthouse_faults_are_caught(self):
        beacon = self.of("DALighthouseBeam")[0]
        found = rules.lighthouse(
            self.game(
                "DALighthouseBeam",
                "DAIslandManager",
                edit={beacon: lambda row: moved(-UP * 900)(row) or row["props"].update(rotation_speed=0.0)},
            )
        )
        self.caught("the beam ends at the tower", found)
        self.caught("the beam does not turn round", found)
        for rule, power in (("beam by day", 9.0), ("no beam by night", 0.0)):
            fake = SimpleNamespace(
                isle=self.isle,
                manager=1,
                number=lambda a: 1,
                tick=lambda *k: None,
                call=lambda do, power=power, **k: (
                    [dict(visible=True, intensity=power, at=[0, 0, 90000], along=[0, 0, 1])] if do == "beam" else None
                ),
            )
            self.caught(rule, rules.lighthouse(fake))


class AfloatTests(Played):
    """Boats lie in the water, not on it, under it or on the beach; birds and butterflies keep out of hills and houses."""

    BOATS = ["boat without water", "boat stands on the water", "boat under the water", "boat aground"]
    BIRDS = ["birds under the ground", "birds through a building"]

    def test_boats(self):
        self.check(self.BOATS, rules.afloat(self.game("DAFloatingActor", "DAIslandManager"), self.of("DAFloatingActor"))[0])

    def test_boats_move_with_the_waves(self):
        _, poses = rules.afloat(self.game("DAFloatingActor", "DAIslandManager"), self.of("DAFloatingActor"), 15)
        self.assertGreater(np.ptp(poses[:, :, 0, 2], axis=0).min(), 0.5)
        self.assertLess(np.ptp(poses[:, :, 0, 2], axis=0).max(), 250)

    def test_boat_faults_are_caught(self):
        ships = [b for b in self.of("DAFloatingActor") if "FishingBoat" in str(gamehost.Game._mesh(b))][:3]
        start = np.array(
            list(next(z for z in self.of("DALocationVolume") if z.props["location_id"] == "plaza").props["spawn_location"]), float
        )
        game = self.game(
            "DAFloatingActor",
            "DAIslandManager",
            edit={
                ships[0]: moved(UP * 140),
                ships[1]: moved(-UP * 900),
                ships[2]: lambda row: row.update(location=start.tolist()),
            },
        )
        found, _ = rules.afloat(game, ships, 10)
        self.caught("boat stands on the water", found)
        self.caught("boat under the water", found)
        self.caught("boat without water", found)
        self.caught("boat aground", self.stranded(ships[0]))

    def stranded(self, ship):
        """The same ship in water that is only a metre deep."""
        at = rules.spot(ship)
        around = at + np.stack(np.meshgrid(np.arange(-40000, 40001, 500), np.arange(-20000, 20001, 500), [0]), -1).reshape(-1, 3)
        beds = self.isle.scene.rays(around + UP * 3000, -UP, 9000, mask=island.GROUND)
        for spot, z in zip(around[beds.hit], beds.point[beds.hit, 2]):
            if -90 < z < -60:
                return rules.afloat(
                    self.game("DAFloatingActor", "DAIslandManager", edit={ship: lambda row: row.update(location=spot.tolist())}),
                    [ship],
                    5,
                )[0]
        self.fail("no shallow water round the ship")

    def test_birds(self):
        def world(seed=1):
            many = {"DABirdFlock": lambda row: row["props"].update(count=rules.MANY)}
            return self.game("DABirdFlock", "DAIslandManager", edit=many, seed=seed)

        flocks = self.of("DABirdFlock")
        self.check(self.BIRDS, rules.birds_fly(world(), flocks, again=[lambda: world(2), lambda: world(3)]))

    def test_bird_faults_are_caught(self):
        flock = min(self.of("DABirdFlock"), key=lambda f: float(f.props["radius"]) if "SONGBIRD" in str(f.props["kind"]) else 1e9)
        hall = rules.spot(next(a for a in self.of("DALocationVolume") if a.props["location_id"] == "academy_hall"))
        for rule, spot in (("birds under the ground", rules.spot(flock) - UP * 4000), ("birds through a building", hall)):
            game = self.game(
                "DABirdFlock",
                "DAIslandManager",
                edit={flock: lambda row, spot=spot: row.update(location=list(spot)) or row["props"].update(count=rules.MANY)},
            )
            self.caught(rule, rules.birds_fly(game, [flock], 20))


class PlaceTests(Played):
    """The places of the map: fast travel puts the player there, on their feet, and the game says so and plays its music."""

    RULES = [
        "arrival does not stand",
        "arrival moves off",
        "arrival in something",
        "arrival in another place",
        "place without music",
    ]

    def world(self, edit=None):
        return self.game("DALocationVolume", "DAIslandManager", edit=edit)

    def test_fast_travel(self):
        self.check(self.RULES, rules.places_work(self.world(), self.of("DALocationVolume")))

    def test_faults_are_caught(self):
        zones = {z.props["location_id"]: z for z in self.of("DALocationVolume")}
        harbor, plaza, gym = zones["harbor"], zones["plaza"], zones["beach"]
        up = [*np.array(list(harbor.props["spawn_location"])) + UP * 9000]
        spot = np.array(list(gym.props["spawn_location"]), float)
        game = self.world(
            {harbor: {"spawn_location": up}, plaza: {"spawn_location": spot.tolist()}, gym: {"location_id": "nowhere_at_all"}}
        )
        found = rules.places_work(game, [harbor, plaza, gym])
        self.caught("arrival does not stand", found, "harbor")
        self.caught("arrival moves off", found, "harbor")
        self.caught("arrival in another place", found, "plaza")
        fake = SimpleNamespace(
            isle=self.isle,
            me=1,
            number=lambda a: 1,
            tick=lambda *k: None,
            call=lambda do, **k: "" if do == "track" else "x",
            get=lambda who, *n: (
                {"location": spot.tolist(), "mode": 1, "half_height": 92.0, "capsule_radius": 36.0}[n[0]]
                if len(n) == 1
                else [{"location": self.wall(spot), "mode": 1, "half_height": 92.0, "capsule_radius": 36.0}[k] for k in n]
            ),
        )
        found = rules.places_work(fake, [gym])
        self.caught("place without music", found)
        self.caught("arrival in something", found)

    def wall(self, spot):
        rays = (
            self.isle.scene.rays(spot, np.array([np.cos(a), np.sin(a), 0]), 60000, mask=island.WALK)
            for a in np.arange(0, 6.3, 0.1)
        )
        return next(r.point[0] for r in rays if r.hit[0]).tolist()

    def test_ambience_plays(self):
        """The sounds of sea, birds and machines run where they are placed."""
        game = self.game("DAAmbientSound", "DAIslandManager")
        silent = [
            a
            for a in self.of("DAAmbientSound")
            if not (s := game.call("audio", id=game.number(a)))["playing"] or s["volume"] <= 0 or s["falloff"] <= 0
        ]
        self.assertEqual([self.isle.where(rules.spot(a)) for a in silent], [],
                         "\nsounds that do not play, or play at no volume, where they are placed")

    def test_bike(self):
        found, rode = rules.bike_rides(self.world(), self.of("DALocationVolume"))
        self.assertGreater(rode, 15)
        self.check(["bike cannot be mounted", "bike falls", "bike does not get away", "bike cannot be left"], found)

    def test_bike_faults_are_caught(self):
        zone = next(z for z in self.of("DALocationVolume") if z.props["location_id"] == "plaza")
        for rule, mounts, riding, falls in (
            ("bike cannot be mounted", False, False, 0),
            ("bike cannot be left", True, True, 0),
            ("bike falls", True, False, 5000),
            ("bike does not get away", True, False, -1),
        ):
            at = iter([[0, 0, 90000]] + [[0, 900 if falls >= 0 else 9, 90000 - falls]] * 9)
            fake = SimpleNamespace(
                isle=self.isle,
                me=1,
                number=lambda a: 1,
                tick=lambda *k: None,
                place=lambda *k: None,
                call=lambda do, mounts=mounts, **k: mounts,
                get=lambda who, name, at=at, riding=riding: (
                    {"half_height": 92.0, "riding": riding}[name] if name != "location" else next(at)
                ),
            )
            self.caught(rule, rules.bike_rides(fake, [zone], 1)[0])


class CameraTests(Played):
    """The picture the player sees: an eye inside a wall or behind it shows the island from within."""

    RULES = ["camera behind something", "camera in something"]

    def feet(self, every):
        return [rules.spot(a) - UP * 95 for a in self.of("DAStudentNPC")][::every]

    def test_eye_is_free(self):
        """Behind the player at every place where a student stands, indoors and out, looking four ways."""
        found, far = rules.camera_free(self.game("DAIslandManager"), self.feet(1))
        self.assertGreater(far.max(), 400)
        self.assertLess(far.min(), 300, "no wall was ever near enough to shorten the camera's arm")
        self.check(self.RULES, found)

    def test_faults_are_caught(self):
        """The game is shown an empty world: its camera then goes through the walls of the real one."""
        game = self.game("DAIslandManager")
        game.tick(1 / 60, 5)
        empty = self.isle._scene(np.nonzero(self.isle.mask & island.GROUND)[0])
        game.look(empty)
        found, _ = rules.camera_free(game, self.feet(4))
        self.caught("camera behind something", found)
        head = rules.spot(self.of("PlayerStart")[0])
        rays = [
            self.isle.scene.rays(head, np.array([np.cos(a), np.sin(a), 0]), 60000, mask=island.CAMERA)
            for a in np.arange(0, 6.3, 0.1)
        ]
        eye = next(head + (r.point[0] - head) * (1 - 2 / r.distance[0]) for r in rays if r.hit[0])  # (2 cm before it)
        fake = SimpleNamespace(
            isle=self.isle,
            me=1,
            place=lambda *k: None,
            tick=lambda *k: None,
            call=lambda do: {"eye": eye.tolist(), "origin": head.tolist()},
        )
        self.caught("camera in something", rules.camera_free(fake, [head], (0,))[0])


FAILED = re.compile(r"\bFAIL(ED|URES)?\b")              # (in capitals: "0 failed" and "0 failure(s)" are good news)


@unittest.skipIf(NO_HOST, NO_HOST)
class SelfTests(Played):
    """The tests the game brings along (run in the game by a switch or a console command), run here on the same code."""

    def run_flag(self, flag, last, seconds=120, **how):
        game = self.game(flags=flag, begin=False, **how)
        game.call("begin")
        lines = []
        for _ in range(seconds):
            game.tick(1 / 30, 30)
            lines += game.call("log")
            if any(last in text for _, text in lines):
                return lines
        self.fail(f"{flag} did not end within {seconds} s of the game; its last line: {lines[-1:]}")

    def run_command(self, command, *args):
        game = self.game(cards=True)
        game.tick(1 / 30, 5)
        game.call("log")
        game.call("console", command=command, args=[str(a) for a in args])
        return game.call("log")

    def passed(self, lines, summary, at_least):
        """No line of a failure, the summary says so, and the test has not become empty."""
        bad = [text for _, text in lines if FAILED.search(text)]
        self.assertEqual(bad[:20], [], f"the game's own self-test reports {len(bad)} failure(s)")
        self.assertTrue([t for _, t in lines if summary in t], f"no '{summary}' among the last lines: {lines[-3:]}")
        self.assertGreaterEqual(sum("PASS" in t for _, t in lines), at_least)


class SelfTestLines(SelfTests):
    def test_a_failure_among_the_lines(self):
        """Each way in which the game's self-tests say FAIL is noticed, also where the line speaks of failures or ends in 0 failed."""
        good = [("Log", "PASS  door 1"), ("Log", "x: 1 passed, 0 failed, ALL PASS")]
        self.passed(good, "ALL PASS", 1)
        for bad in ("FAIL  door 2", "[FAIL] DASaveFuzz a batch 1/2: 3 case(s), 1 failure(s)", "DASaveFuzz FAILED.", "FAILED CHECKS:", " FAILURES PRESENT",
                    "RESULT FAIL, 0 failed"):
            with self.assertRaises(AssertionError, msg=bad):
                self.passed(good + [("Log", bad)], "ALL PASS", 1)
        for summary, least in (("ALL DONE", 1), ("ALL PASS", 5)):
            with self.assertRaises(AssertionError):
                self.passed(good, summary, least)


class PortalSelfTest(SelfTests):
    def test_portals(self):
        """-DAPortalTest: every pair of portals, there and back, with locks, fades and cooldowns."""
        lines = self.run_flag("-DAPortalTest", " passed, ")
        self.passed(lines, "ALL PASS", 300)

    def test_timetable(self):
        """-DANpcScheduleTest: who is where at which hour, nobody twice, nobody left over."""
        lines = self.run_flag("-DANpcScheduleTest", " passed, ")
        self.passed(lines, "ALL PASS", 600)

    def test_a_failure_is_seen(self):
        """The same with a portal that leads nowhere: the test says so and this one does not swallow it."""
        portal = next(p for p in self.of("DAInteriorPortal") if "exit" in p.props["portal_id"])
        lines = self.run_flag("-DAPortalTest", " passed, ", edit={portal: {"target_portal_id": "nowhere"}})
        self.assertTrue([t for _, t in lines if t.startswith("FAIL")])
        with self.assertRaises(AssertionError):
            self.passed(lines, "ALL PASS", 300)


class StorySelfTest(SelfTests):
    def test_opening(self):
        """da.StorySelfTest: the opening up to the first free roam, the starter deck, three duels to the next day."""
        self.passed(self.run_command("da.StorySelfTest"), "StorySelfTest: PASS in", 15)

    def test_campaign(self):
        """da.FullStorySelfTest: all 35 events can be reached and carried out."""
        self.passed(self.run_command("da.FullStorySelfTest"), "FullStorySelfTest: PASS in", 20)

    def test_playthrough(self):
        """da.StoryPlaythroughTest: the campaign from New Game to its end, with duels won and saves between."""
        self.passed(self.run_command("da.StoryPlaythroughTest"), "StoryPlaythroughTest: PASS", 100)


class SaveSelfTest(SelfTests):
    def test_profile(self):
        """da.ProfileSelfTest: profile, calendar, settings, and saves that come back whole or from their backup."""
        lines = self.run_command("da.ProfileSelfTest")
        self.passed(lines, "DAProfileSelfTest PASSED", 0)
        self.assertTrue([t for _, t in lines if " 0 failure(s)" in t])

    def test_year(self):
        """da.TwelveMonthTest: a school year day by day, saved and loaded on the way."""
        self.passed(self.run_command("da.TwelveMonthTest"), "DATwelveMonthTest PASSED", 0)

    def test_fuzz(self):
        """da.SaveFuzz: random states survive saving; damaged files are noticed; old formats are carried over."""
        self.passed(self.run_command("da.SaveFuzz", 200), "DASaveFuzz PASSED", 0)

    def test_economy(self):
        """-DAEconomySelfTest: booster packs, ownership limits, deck rules, prices."""
        lines = self.run_flag("-DAEconomySelfTest", "requesting exit", cards=True)
        self.passed(lines, ", 0 failed", 1)


if __name__ == "__main__":
    unittest.main()
