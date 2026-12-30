"""What the game's own code does on the island: rules over gamehost.Game, each a function that answers a list of
(rule, what, detail) for findings.Findings.

Everything that decides - when a door opens, where a portal puts the player, how a student strolls, what the interact key takes -
is the game's compiled C++; here is only what a player would call wrong about the outcome.
"""

from __future__ import annotations

import re

import numpy as np

import engine
import island
from findings import Nearly, said

UP = np.array([0.0, 0.0, 1.0])
SOLID = island.BUILDING | island.PROP | island.GROUND
SOURCE = island.HERE.parents[1] / "DuelAcademyIsland/Source/DuelAcademyIsland"


def number(pattern, *path):
    """A number of the game's source; the check stops if the source says it another way now."""
    text = SOURCE.joinpath(*path).read_text(encoding="utf-8")
    m = re.search(pattern, text)
    if not m:
        raise AssertionError(f"{path[-1]} has no '{pattern}' any more; the check has to be told how it says so now")
    return float(m[1])


def spot(a):
    return np.array([a.location.x, a.location.y, a.location.z])


# --------------------------------------------------------------------------------- doors
REVEAL = 86.0  # (at the end of its way a leaf turns a little past 90 degrees and lies in the reveal of the wall: meant)
WIDE = 75.0  # (and it gets this far at least)


def door_name(isle, d):
    return f"door at {isle.where(spot(d))}"


def doors_work(game, doors):
    """Every door opens for someone who comes from either side, soon enough not to be waited for, and shuts behind them."""
    late = number(r"OpenTime = ([\d.]+)f", "Public", "DAWorldActors.h") * 2
    tried = game.call("try_doors", ids=[game.number(d) for d in doors], every=1)
    out = []
    for d, sides in zip(doors, tried):
        for side, opened, shut, _ in sides:
            way = "from outside" if side > 0 else "from inside"
            if not 0 <= opened <= late:
                out.append(
                    (
                        "door stays shut",
                        f"{door_name(game.isle, d)}, {way}",
                        "never opens" if opened < 0 else f"takes {opened:.1f} s",
                    )
                )
            elif not 0 <= shut <= late:
                out.append(
                    ("door stays open", f"{door_name(game.isle, d)}, {way}", "never shuts" if shut < 0 else f"takes {shut:.1f} s")
                )
    return out, tried


def doors_swing(game, doors, tried, scene=None):
    """The outer two thirds of every leaf, on its whole way, against walls, furniture and ground; and it turns away from who
    comes. (It lets one through while it moves, so that one it hardly opens for would only look wrong.)"""
    isle = game.isle
    low, high, whose, out = [], [], [], []
    for k, d in enumerate(doors):
        if not str(d.props["mode"]).endswith("SWING"):
            continue
        lo, hi = isle.meshes.bounds(d.props["leaf_mesh"].name)
        axes = engine.axes(d.rotation)
        for side, _, _, poses in tried[k]:
            leaves = np.array(poses, float)  # (tick, leaf, 4, 3)
            if leaves.size == 0:
                continue
            x = leaves[:, :, 1] / np.linalg.norm(leaves[:, :, 1], axis=2, keepdims=True)
            shut = axes[0] * np.where(np.arange(leaves.shape[1]) == 0, 1, -1)[:, None]
            turned = np.degrees(np.arccos(np.clip((x * shut).sum(2), -1, 1)))
            if ((x[-1] @ axes[1]) * side > 0.1).any() and not d.props["swing_side"]:
                out.append(
                    ("door swings at who comes", f"{door_name(isle, d)}, {'from outside' if side > 0 else 'from inside'}", "")
                )
            if turned.max(0).min() < WIDE:
                out.append(("door hardly opens", f"{door_name(isle, d)}, {'from outside' if side > 0 else 'from inside'}", f"only {turned.max(0).min():.0f} degrees"))
            t, leaf = np.nonzero((turned > 3) & (turned < REVEAL))
            z = np.arange(lo[2] + 12, hi[2] - 11, 16)
            pose = leaves[t, leaf]
            middle = pose[:, 0] + pose[:, 2] * (lo[1] + hi[1]) / 2
            row = middle[:, None] + pose[:, 3][:, None] * z[None, :, None]
            low.append((row + pose[:, 1][:, None] * max(40, hi[0] * 0.35)).reshape(-1, 3))
            high.append((row + pose[:, 1][:, None] * (hi[0] - 3)).reshape(-1, 3))
            whose += [(k, a, h) for a in turned[t, leaf] for h in z]
    met = (scene or isle.scene).closest(np.concatenate(low), np.concatenate(high), 1.0, SOLID)
    first = {}
    for i in np.nonzero(met.hit)[0]:
        k, angle, h = whose[i]
        key = (k, re.sub(r"\[\d+\]| hull", "", isle.name(met.item[i])))
        first[key] = min(first.get(key, (999, 0)), (angle, h))
    return out + [
        ("door swings through something", f"{door_name(isle, doors[k])}: {what}", f"at {a:.0f} degrees, {h:.0f} cm up")
        for (k, what), (a, h) in first.items()
    ]


def doors_pass(game, doors):
    """The player walks straight at every door and is through it, both ways. Someone who gets caught at a chair beside the way
    steps aside, so three lines and two starting points count, any of them."""
    left, best = list(range(len(doors))), np.zeros((len(doors), 2))
    for aside, start in ((0, 110), (0, 75), (0.22, 110), (-0.22, 110), (0.22, 75), (-0.22, 75)):
        if not left:
            break
        for k, ways in zip(
            left, game.call("pass_doors", ids=[game.number(doors[k]) for k in left], aside=aside, **{"from": start})
        ):
            best[k] = np.maximum(best[k], [w[1] for w in ways])
        left = [k for k in left if best[k].min() < 0.7]
    return [
        (
            "door cannot be passed",
            f"{door_name(game.isle, doors[k])}, {'going in' if way == 0 else 'going out'}",
            f"stops after {best[k, way]:.0%} of the way",
        )
        for k in left
        for way in (0, 1)
        if best[k, way] < 0.7
    ]


# --------------------------------------------------------------------------------- portals
def portals_carry(game, portals):
    """Walk into every portal, or use it where it waits for the key: the game puts the player on a free floor beside the other
    end, and leaves them there. An exit leads back to where the player came in, so the list has to give the two ends of a way one
    after the other, as the level does."""
    isle, out = game.isle, []
    by_id = {p.props["portal_id"]: p for p in portals}
    for p in portals:
        name = f"portal {p.props['portal_id']}"
        other = by_id.get(p.props["target_portal_id"])
        if other is None:
            out.append(("portal leads nowhere", name, p.props["target_portal_id"]))
            continue
        z = spot(p)
        floor = isle.scene.rays(z + UP * 60, -UP, 300, mask=island.WALK)
        game.place(game.me, floor.point[0] if floor.hit[0] else z, engine_yaw(p))
        if not p.props.get("auto_trigger", True):  # (one that waits for the interact key)
            game.tick(1 / 20, 4)
            game.call("focus")
            game.call("input", action="Interact", event="started")
        way = [np.array(s[0][0]) for s in game.call("watch", ids=[game.me], names=["location"], dt=1 / 20, count=120, every=5)]
        gone = [k for k, q in enumerate(way) if np.linalg.norm(q - z) > 1000]
        if not gone:
            out.append(("portal does not carry", name, "still there after 6 s"))
            continue
        landed, last = way[gone[0]], way[-1]
        if np.linalg.norm(landed - spot(other)) > 1000:
            out.append(("portal misses its target", name, isle.where(landed)))
        elif landed[2] - last[2] > 60:
            out.append(("portal drops the player", name, f"{landed[2] - last[2]:.0f} cm at {isle.where(last)}"))
        elif np.linalg.norm(last - landed) > 100:
            out.append(("portal does not leave the player there", name, f"{isle.where(landed)}, then {isle.where(last)}"))
        else:
            out += [
                ("portal arrives in something", name, f"{isle.where(landed)}: {why}")
                for why in in_the_way(isle, last[None], game.get(game.me, "half_height"), game.get(game.me, "capsule_radius"))[0]
            ]
        game.tick(1 / 20, 40)  # (its cooldown)
    return out


def engine_yaw(a):
    return a.rotation.yaw


# --------------------------------------------------------------------------------- people
def in_the_way(isle, centres, half, radius, scene=None):
    """For bodies at these places: what they are in (a hand's breadth is only Nearly), and whether they are off the floor."""
    scene = scene or isle.scene
    centres = np.asarray(centres, float)
    step = number(r"FootStepHeight = ([\d.]+)f", "Private", "DAStudentCharacter.cpp")
    a, b = centres + UP * (step - half + radius - 6), centres + UP * (half - radius)
    a[:, 2] = np.minimum(a[:, 2], b[:, 2])
    near = scene.closest(a, b, radius - 6, island.WALK)
    ring = np.array([[0, 0, 0]] + [[np.cos(t) * radius * 0.6, np.sin(t) * radius * 0.6, 0] for t in np.arange(8) * np.pi / 4])
    down = scene.rays((centres[:, None] + ring).reshape(-1, 3), -UP, half + 400, mask=island.WALK)
    gap = np.where(down.hit, down.distance, 999).reshape(-1, len(ring)).min(1) - half
    return [
        ([said(near.distance[k] < radius - 12, f"in {isle.name(near.item[k])}")] if near.hit[k] else []) + ([f"{gap[k]:.0f} cm above the floor"] if gap[k] > 12 else [])
        for k in range(len(centres))
    ]


def people_stroll(game, people, seconds=60):
    """Everyone out on the island for a while: feet on the ground, never in something, never off their way, never stuck."""
    ids = [game.number(a) for a in people]
    isle = game.isle
    half, radius = game.get(ids[0], "half_height", "capsule_radius")
    steps = game.call("watch", ids=ids, names=["location", "mode"], dt=1 / 12, count=12 * seconds, every=12)
    at = np.array([[o[0] for o in s] for s in steps], float)
    walking = np.array([[o[1] for o in s] for s in steps]) == 1
    n = at.shape[1]
    wrong = in_the_way(isle, at.reshape(-1, 3), half, radius)
    # (one who brushes past a corner is clear of it a second later; the way itself hangs on the last digit of the numbers)
    brief = [[w.startswith("in ") and w not in (wrong[i + n] if i + n < len(wrong) else ()) and w not in (wrong[i - n] if i >= n else ())
              for w in ws] for i, ws in enumerate(wrong)]
    wrong = [[Nearly(w) if b else w for w, b in zip(ws, bs)] for ws, bs in zip(wrong, brief)]
    out = []
    for k, a in enumerate(people):
        name = f"{a.props.get('display_name', 'student')} at {isle.where(spot(a))}"
        out += [
            (
                "student in something" if why.startswith("in ") else "student off the floor",
                f"{name}: {why}" if why.startswith("in ") else name,
                type(why)(f"after {t + 1} s {why}, {isle.where(at[t, k])}"),
            )
            for t, why in {
                re.sub(r"\d+ cm", "", w): (t, w)
                for brief in (True, False)
                for t in range(len(at) - 1, -1, -1)
                for w in wrong[t * n + k]
                if isinstance(w, Nearly) == brief
            }.values()
        ]
        if not walking[-5:, k].all():
            out.append(("student does not stand", name, isle.where(at[-1, k])))
        off = at[0, k] - spot(a)
        if not a.props.get("wander_points") and np.linalg.norm(off[:2]) > 25 or abs(off[2]) > 30:
            out.append(
                (
                    "student pushed off their mark",
                    name,
                    f"{np.linalg.norm(off[:2]):.0f} cm aside, {off[2]:+.0f} cm in height: the mark is inside something or over no floor",
                )
            )
        if a.props.get("wander_points") and float(a.props.get("wander_radius") or 0) > 1:
            home = np.linalg.norm(at[:, k, :2] - spot(a)[:2], axis=1)
            if home.max() > float(a.props["wander_radius"]) + 100:
                out.append(("student leaves their place", name, f"{home.max():.0f} cm away"))
            if np.ptp(at[:, k, :2], axis=0).max() < 40:
                out.append(("student never strolls", name, f"{len(a.props['wander_points'])} points"))
    return out


def people_scheduled(game, points, seconds=8):
    """Whoever the timetable can put somewhere, at any hour and in every event, stands free on a floor and not in someone else."""
    isle, out, seen = game.isle, {}, set()
    director = game.number(isle.of("DANpcDirector")[0])
    half = radius = None
    placed = [(a.props.get("display_name"), spot(a)) for a in isle.of("DAStudentNPC") if not a.props.get("wander_points")]
    queries = {(t, "") for p in points for t in map(str, p.props["schedule_tags"])} | {
        ("default", str(p.props["event_override"])) for p in points if p.props.get("event_override")
    }
    names = {p.props["spawn_point_id"]: p for p in points}
    for tag, event in sorted(queries):
        here = game.call("schedule", id=director, event=event, schedule=tag, weekday="", period="")
        ids = [n for i, n in here.items() if i not in seen]
        if not ids:
            continue
        new = [i for i in here if i not in seen]
        seen |= set(new)
        if half is None:
            half, radius = game.get(ids[0], "half_height", "capsule_radius")
        steps = game.call("watch", ids=ids, names=["location", "mode"], dt=1 / 12, count=12 * seconds, every=24)
        at = np.array([[o[0] for o in s] for s in steps], float)
        for (t, k), wrong in zip(np.ndindex(at.shape[:2]), in_the_way(isle, at.reshape(-1, 3), half, radius)):
            for why in wrong:
                rule = "spawned student in something" if why.startswith("in ") else "spawned student off the floor"
                out.setdefault((rule, f"spawn {new[k]}" + (f": {why}" if why.startswith("in ") else "")), isle.where(at[t, k]))
        for k, i in enumerate(new):
            mark = np.array(game.get(names[i], "location"))
            if steps[-1][k][1] != 1:
                out.setdefault(("spawned student does not stand", f"spawn {i}"), isle.where(at[-1, k]))
            for who, q in placed:
                if np.linalg.norm(mark[:2] - q[:2]) < 2 * radius - 10 and abs(mark[2] - q[2]) < 150:
                    out.setdefault(("two students in one place", f"spawn {i} and {who}"), isle.where(q))
    for i in sorted(set(names) - seen):
        out[("spawn point never used", f"spawn {i}")] = ""
    return [(rule, what, detail) for (rule, what), detail in out.items()]


# --------------------------------------------------------------------------------- interactables
def things_reached(game, leave=()):
    """For everything the interact key can take there is a place to stand from which it does, and sees it."""
    things = [t for t in game.call("interactables") if t["id"] not in leave]
    at, out = np.array([t["at"] for t in things], float), []
    for t, (stand, focused, seen, _) in zip(things, game.call("reach", ids=[t["id"] for t in things])):
        # (of two in one place the last digit decides which one is taken: they are one finding, under both names)
        same = [things[k] for k in np.flatnonzero(np.linalg.norm(at - t["at"], axis=1) < 15)]
        where = game.isle.where(np.mean([q["at"] for q in same], 0))
        name = " and ".join(sorted(f"{q['class'][3:]} '{q['name']}'" for q in same)) + f" at {where}"
        if not stand:
            out.append(("nowhere to stand at it", name, f"within {t['radius']:.0f} cm"))
        elif len(same) > 1:
            out.append(("the interact key takes something else", name, "they are in one place, one cannot choose between them"))
        elif not focused:
            out.append(("the interact key takes something else", name, f"at all {stand} places around it"))
        elif not seen:
            out.append(("it is behind something", name, f"at all {focused} places"))
    return out, things


# --------------------------------------------------------------------------------- day and night
def lamps(isle):
    return [a for a in isle.actors if "DA_NightOnly" in [str(t) for t in a.props.get("tags", [])]]


def day_and_night(game):
    """Round the clock: the lamps burn when it is dark and only then, the sun shines down by day and the moon by night."""
    lights = lamps(game.isle)
    hours = np.arange(0, 24, 0.5)
    states = game.call("hours", id=game.manager, hours=hours.tolist(), lights=[game.number(a) for a in lights])
    out = []
    for h, s in zip(hours, states):
        (sun, bright), (moon, pale) = s["sun"], s["moon"]
        on = np.array([c == "1" for c in s["on"]])
        dark = bright < 1
        if 7 <= h <= 17 and dark or (h <= 5 or h >= 19) and not dark:
            out.append(("the hour has the wrong light", f"{h:04.1f}", f"sun {bright:.1f}"))
        if on.any() and not dark or dark and not on.all():
            out.append(("lamps at the wrong time", f"{h:04.1f}", f"{on.sum()} of {len(on)} burn, sun {bright:.1f}"))
        if bright > 0.05 and sun[2] > 0.02 or pale > 0.25 and moon[2] > 0.02:
            out.append(
                ("light from below the horizon", f"{h:04.1f}", f"sun {bright:.1f} {sun[2]:.2f}, moon {pale:.1f} {moon[2]:.2f}")
            )
        if bright + pale < 0.15:
            out.append(("pitch dark", f"{h:04.1f}", f"sun {bright:.2f}, moon {pale:.2f}"))
    return out, states


def lighthouse(game):
    """By night the beams start in the lamp room and sweep over the island without being cut off at the tower itself."""
    isle, out = game.isle, []
    beacon = isle.of("DALighthouseBeam")[0]
    game.call("manager", id=game.manager, call="set_hour", hour=12.0)
    game.tick(0.1, 100)
    if any(b["visible"] and b["intensity"] > 0 for b in game.call("beam", id=game.number(beacon))):
        out.append(("beam by day", "lighthouse", ""))
    game.call("manager", id=game.manager, call="set_hour", hour=0.0)
    game.tick(0.1, 100)
    seen, cut = set(), []
    for _ in range(72):
        for b in game.call("beam", id=game.number(beacon)):
            if b["intensity"] <= 0:
                out.append(("no beam by night", "lighthouse", ""))
                return out
            along = np.array(b["along"])
            seen.add(int(np.degrees(np.arctan2(along[1], along[0])) // 30))
            # (the glowing lamp itself, 80 cm round, does not count)
            hit = isle.scene.rays(np.array(b["at"]) + along * 90, along, 6000, mask=island.SEEN, opaque=True)
            cut.append(isle.name(hit.item[0]) if hit.hit[0] else "")
        game.tick(0.1, 5)
    # (the bars of the lantern's glazing cross the way now and then)
    if sum(map(bool, cut)) > len(cut) / 4:
        out.append(
            (
                "the beam ends at the tower",
                f"lighthouse: {max(cut, key=cut.count)}",
                f"in {sum(map(bool, cut))} of {len(cut)} directions",
            )
        )
    if len(seen) < 12:
        out.append(("the beam does not turn round", "lighthouse", f"{len(seen)} of 12 directions"))
    return out


# --------------------------------------------------------------------------------- afloat, in the air
def afloat(game, boats, seconds=40):
    """Hulls ride the waves: the keel stays in the water and off the ground, the top stays above it."""
    isle, out = game.isle, {}
    poses, water = [], []
    for _ in range(seconds):
        game.tick(0.1, 10)
        poses.append(game.calls({"do": "hull", "id": game.number(b)} for b in boats))
        water.append(game.call("water", points=[p[0] for p in poses[-1]]))
    poses, water = np.array(poses, float), np.array(water, float).reshape(len(poses), len(boats), 7)
    for k, b in enumerate(boats):
        lo, hi = map(np.asarray, isle.meshes.bounds(game._mesh(b)))
        name = f"{game._mesh(b)} at {isle.where(spot(b))}"
        corners = np.array([[x, y, z] for z in (lo[2], hi[2]) for x in (lo[0], hi[0]) for y in (lo[1], hi[1])])
        t = poses[:, k]
        world = t[:, None, 0] + np.einsum("cj,njk->nck", corners, t[:, 1:])
        middle = world.mean(1)
        keel, top = middle[:, 2] - np.ptp(world[:, :, 2], axis=1) / 2, middle[:, 2] + np.ptp(world[:, :, 2], axis=1) / 2
        bed = isle.scene.rays(poses[0, k, 0] + UP * 2000, -UP, 9000, mask=island.GROUND)
        if water[:, k, 1].max() < poses[0, k, 0, 2] - 1000 or bed.hit[0] and bed.point[0, 2] > water[0, k, 1]:
            out[("boat without water", name)] = f"the water is at {water[0, k, 1]:.0f}"
            continue
        level = water[:, k, 2]
        draught = float(np.median(level - keel))
        if draught < 0.1 * np.median(top - keel):
            out[("boat stands on the water", name)] = (
                f"only {draught:.0f} of its {np.median(top - keel):.0f} cm are under the surface"
            )
        if (top < level).any():
            out[("boat under the water", name)] = f"{(level - top).max():.0f} cm"
        inner = np.array(
            [[lo[0] * u + hi[0] * (1 - u), lo[1] * v + hi[1] * (1 - v)] for u in (0.2, 0.5, 0.8) for v in (0.35, 0.5, 0.65)]
        )
        flat = np.c_[inner, np.zeros(len(inner))]
        lowest = poses[keel.argmin(), k]
        q = lowest[0] + flat @ lowest[1:]
        ground = isle.scene.rays(np.c_[q[:, :2], np.full(len(q), top.max() + 50)], -UP, 5000, mask=island.GROUND)
        bed = np.where(ground.hit, ground.point[:, 2], -1e9).max()
        if bed > keel.min() + 5:
            out[("boat aground", name)] = f"the bed is {bed - keel.min():.0f} cm above the keel"
    return [(r, w, d) for (r, w), d in out.items()], poses


MANY = 64  # ADABirdFlock::BeginPlay takes no more


def birds_fly(game, flocks, seconds=60, few=8, again=()):
    """Birds come round hills and houses, not through them. Where each bird circles is drawn by lot; `few` of the many that are let
    fly here may graze something. again: functions that make another world, with other lots, for the flocks one cannot be sure of."""
    met = birds_meet(game, flocks, seconds)
    count = {key: [len(m)] for key, m in met.items()}
    unsure = {k for (k, _), n in count.items() if few / 2 < n[0] < 2 * few}
    if unsure:
        for world in again:
            more = birds_meet(world(), [flocks[k] for k in sorted(unsure)], seconds)
            for (j, rule), m in more.items():
                count[sorted(unsure)[j], rule].append(len(m))
    out = []
    for (k, rule), n in count.items():
        if np.mean(n) > few / 2:
            f = flocks[k]
            name = f"{str(f.props['kind']).split('.')[-1].lower()} flock at {game.isle.where(spot(f))}"
            detail = f"{np.mean(n):.0f} of {MANY}, one {next(iter(met[k, rule].values()), '')}"
            out.append((rule, name, detail if np.mean(n) > few else Nearly(detail)))
    return out


def birds_meet(game, flocks, seconds):
    """{(number of the flock, rule): {bird: where it was wrong first}}."""
    isle, out = game.isle, {}
    for i, f in enumerate(flocks):
        home = game.get(f, "location")
        before = None
        under, through = out[i, "birds under the ground"], out[i, "birds through a building"] = {}, {}
        for _ in range(seconds * 2):
            game.call("place", id=game.me, location=home, yaw=0)
            game.tick(0.1, 5)
            now = np.array(game.call("birds", id=game.number(f)), float).reshape(-1, 3)
            floor = isle.scene.rays(np.c_[now[:, :2], np.full(len(now), 60000.0)], -UP, 90000, mask=island.GROUND)
            for k in np.nonzero(np.where(floor.hit, floor.point[:, 2] - now[:, 2], -1) > 20)[0]:
                under.setdefault(k, f"{floor.point[k, 2] - now[k, 2]:.0f} cm deep at {isle.where(now[k])}")
            if before is not None:
                way = now - before
                far = np.linalg.norm(way, axis=1)
                hit = isle.scene.rays(before, way / np.maximum(far, 1e-6)[:, None], far, mask=island.BUILDING)
                for k in np.nonzero(hit.hit)[0]:
                    through.setdefault(k, f"{isle.name(hit.item[k])} at {isle.where(hit.point[k])}")
            before = now
    return out


# --------------------------------------------------------------------------------- places, camera, bike
def places_work(game, zones):
    """Fast travel to every place of the map: a free floor, dry, inside the place itself, with music of its own."""
    isle, out = game.isle, []
    for z in zones:
        name = f"place {z.props['location_id']}"
        game.call("travel", id=game.number(z))
        game.tick(1 / 20, 40)
        at, mode = game.get(game.me, "location", "mode")
        at, want = np.array(at), np.array(list(z.props["spawn_location"]), float)
        if mode != 1:
            out.append(("arrival does not stand", name, f"mode {mode}, {isle.where(at)}"))
        if np.linalg.norm(at[:2] - want[:2]) > 60 or abs(at[2] - want[2]) > 200:
            out.append(("arrival moves off", name, f"from {isle.where(want)} to {isle.where(at)}"))
        out += [
            ("arrival in something", name, w)
            for w in in_the_way(isle, at[None], *game.get(game.me, "half_height", "capsule_radius"))[0]
        ]
        if (here := game.call("zone")) != z.props["location_id"]:
            parents = {str(q.props["location_id"]): str(q.props.get("parent_id") or "") for q in zones}
            out.append(
                (
                    "arrival in another place",
                    name,
                    f"the game says {here}" + (" (its parent)" if parents.get(name[6:]) == here else ""),
                )
            )
        if not game.call("track", zone=z.props["location_id"]):
            out.append(("place without music", name, ""))
    return out


def camera_free(game, feet, yaws=(0, 90, 180, 270)):
    """From these places, looking every way: the camera's eye is not in or behind a wall, seen from the head."""
    isle, out, eyes, heads = game.isle, {}, [], []
    for f in feet:
        for yaw in yaws:
            game.place(game.me, f, yaw, -10)
            game.tick(1 / 20, 12)
            c = game.call("camera")
            eyes.append(c["eye"])
            heads.append(c["origin"])
    eyes, heads = np.array(eyes, float), np.array(heads, float)
    way = eyes - heads
    far = np.linalg.norm(way, axis=1)
    hit = isle.scene.rays(heads, way / np.maximum(far, 1e-6)[:, None], far, mask=island.CAMERA)
    near = isle.scene.closest(eyes, reach=4.0, mask=island.CAMERA)
    for k in np.nonzero(hit.hit | near.hit)[0]:
        f = feet[k // len(yaws)]
        rule, item = ("camera behind something", hit.item[k]) if hit.hit[k] else ("camera in something", near.item[k])
        out.setdefault((rule, f"{isle.where(f)}: {isle.name(item)}"), f"looking {yaws[k % len(yaws)]}")
    return [(r, w, d) for (r, w), d in out.items()], far


def bike_rides(game, zones, seconds=3):
    """The bike can be mounted wherever fast travel ends out of doors, moves off, stays on the ground and lets the rider down."""
    isle, out, rode = game.isle, [], 0
    for z in zones:
        name = f"bike at {z.props['location_id']}"
        game.call("ride", on=False)
        game.call("travel", id=game.number(z))
        game.tick(1 / 20, 30)
        start = np.array(game.get(game.me, "location"))
        if isle.scene.rays(start, UP, 1500, mask=island.BUILDING).hit[0]:
            continue  # (indoors: nobody rides there)
        rode += 1
        if not game.call("ride", on=True):
            out.append(("bike cannot be mounted", name, isle.where(start)))
            continue
        best = 0
        for turn in (0, 90, 180, 270):
            game.place(game.me, start - UP * game.get(game.me, "half_height"), z.props["spawn_yaw"] + turn)
            for _ in range(seconds * 20):
                game.call("input", action="MoveForward", event="triggered", x=1)
                game.tick(1 / 20)
            at = np.array(game.get(game.me, "location"))
            best = max(best, np.linalg.norm((at - start)[:2]))
            if at[2] < start[2] - 3000:
                out.append(("bike falls", name, isle.where(at)))
        if best < 300:
            out.append(("bike does not get away", name, f"{best:.0f} cm in {seconds} s"))
        game.call("ride", on=False)
        game.tick(1 / 20, 20)
        if game.get(game.me, "riding"):
            out.append(("bike cannot be left", name, ""))
    return out, rode
