"""Doors, texts, lamps, effects, people, water and buildings: the measurements behind Tools/tests/test_world_placement.py
that go beyond "what carries this thing" (placement.py). As there, whatever a check is about comes in as an argument or an
array of its own, so that a test can move it and see the fault noticed.
"""

from __future__ import annotations

import re

import numpy as np

import engine
import island
from placement import DOWN, UP, number, slots, triangles

SOURCE = ("DuelAcademyIsland", "Source", "DuelAcademyIsland")
CHARACTER = (*SOURCE, "Private", "DAStudentCharacter.cpp")


class Body:
    """The player's capsule, as DAStudentCharacter.cpp sets it."""

    def __init__(self):
        self.radius = number(r"InitCapsuleSize\((\d+)\.?\d*f?,", *CHARACTER)
        self.half = number(r"InitCapsuleSize\([\d.]+f?, (\d+)", *CHARACTER)
        self.step = number(r"FootStepHeight = (\d+)", *CHARACTER)

    def fits(self, scene, floor, slack=0.0):
        """Whether the body stands free over each floor point: what is lower than a step does not count."""
        r = self.radius - slack
        low, high = floor + UP * (self.step + r), floor + UP * (2 * self.half - r)
        return scene.closest(low, high, reach=r, mask=island.WALK)


def frame(a):
    """The matrix (4, 3) of an actor, without its scale."""
    return np.array(island._matrix(a.location, a.rotation, (1, 1, 1)))


def out(local, matrix):
    """(N, K, 3): local points, the same for all (K, 3) or of each (N, K, 3), in the world."""
    return (np.einsum("nkj,njc->nkc", local, matrix[:, 1:]) if local.ndim == 3 else np.einsum("kj,njc->nkc", local, matrix[:, 1:])) \
        + matrix[:, None, 0]


class Doors:
    """Every ADADoor: the pivot is the middle of the threshold, local x runs along the leaf, local +y leads outside."""

    def __init__(self, place):
        self.place, self.world = place, place.world
        self.actors = self.world.of("DADoor")
        self.matrix = np.array([frame(a) for a in self.actors])
        p = [a.props for a in self.actors]
        self.width, self.height = np.array([d["width"] for d in p], float), np.array([d["height"] for d in p], float)
        self.double = np.array([d["double"] for d in p], bool)
        self.slides = np.array(["SLIDE" in str(d["mode"]) for d in p])
        self.side = np.array([d["swing_side"] for d in p])
        self.angle = number(r"OpenAngle = (\d+)", *SOURCE, "Public", "DAWorldActors.h")

    def name(self, k):
        return f"{self.actors[k].props['leaf_mesh'].name} at {self.world.where(self.matrix[k, 0])}"

    def covered(self, matrix):
        """The part of each doorway that something firm stands in, from 60 cm before the leaf to 60 cm behind it."""
        n = len(matrix)
        u, v = np.meshgrid(np.linspace(-1, 1, 5), np.linspace(0, 1, 6), indexing="ij")
        local = np.stack([(self.width / 2 - 8)[:, None] * u.ravel(), np.full((n, 30), -60.0),
                          15 + (self.height - 25)[:, None] * v.ravel()], 2)
        r = self.place.firm.rays(out(local, matrix).reshape(-1, 3), np.repeat(matrix[:, 2], 30, 0), far=120)
        return r.hit.reshape(n, 30).mean(1), r.item.reshape(n, 30).max(1)

    def frames(self, matrix):
        """How far the wall is from the edges of each leaf: left, right, above (cm; inf: no wall)."""
        middle = matrix[:, 0] + UP * (self.height * 0.45)[:, None]
        rays = self.place.firm.rays
        return np.stack([rays(middle, -matrix[:, 1]).distance - self.width / 2, rays(middle, matrix[:, 1]).distance - self.width / 2,
                         rays(middle, UP).distance - self.height * 0.55], 1)

    def passable(self, matrix, body, scene=None):
        """Whether a body gets from the threshold into the room behind and out in front: (N, 2), and what it touches most.
        Spread like a walk over a grid of standing places, a second time finer where the first found no way."""
        done = np.zeros((len(matrix), 2), bool)
        blame = np.full(len(matrix), -1)
        todo = np.arange(len(matrix))
        for dx, dy in ((20.0, 15.0), (5.0, 7.5)):
            done[todo], blame[todo] = self._spread(matrix[todo], self.width[todo], body, scene or self.world.scene, dx, dy)
            todo = np.flatnonzero(~done.all(1))
        return done, blame

    def _spread(self, matrix, width, body, scene, dx, dy):
        n, xs, ys = len(matrix), np.arange(-140, 141, dx), np.arange(-135, 136, dy)
        x, y = (g.ravel() for g in np.meshgrid(xs, ys, indexing="ij"))
        # (a little beside the round numbers: a ray exactly on the seam of two floors falls between them)
        local = np.tile(np.stack([x + 0.37, y + 0.41, np.full(len(x), 70.0)], 1), (n, 1, 1))
        r = scene.rays(out(local, matrix).reshape(-1, 3), DOWN, mask=island.WALK, far=140)
        ground = np.where(r.hit, 70 - r.distance, -1e6).reshape(n, len(xs), len(ys))
        for step in (1, -1, 2, -2, 3, -3):                          # (a crack narrower than the body is no hole for it)
            if abs(step) * dy < body.radius:
                beside = np.roll(ground, step, 2)
                ground = np.where(ground < -1e5, beside, ground)
        solid, floor = (ground > -1e5).reshape(n, -1), np.maximum(ground, -1e3).reshape(n, -1)
        local[:, :, 2] = floor
        hit = body.fits(scene, out(local, matrix).reshape(-1, 3), slack=1.0)
        shape = (n, len(xs), len(ys))
        free, floor = solid.reshape(shape) & ~hit.hit.reshape(shape), floor.reshape(shape)
        middle = len(ys) // 2
        been = np.zeros_like(free)
        been[:, :, middle] = free[:, :, middle] & (np.abs(xs)[None] <= np.maximum(width / 2 - body.radius, 1)[:, None])
        count = -1
        while been.sum() != count:
            count = been.sum()
            for axis, step in ((1, 1), (1, -1), (2, 1), (2, -1)):
                before, level = np.roll(been, step, axis), np.roll(floor, step, axis)
                edge = [slice(None)] * 3
                edge[axis] = 0 if step == 1 else -1
                before[tuple(edge)] = False
                been |= before & free & (np.abs(level - floor) <= body.step)
        side = been & ((np.abs(ys) >= 110)[None, None] | ((np.abs(xs) == 140)[None, :, None] & (np.abs(ys) > 40)[None, None]))
        met = np.where(hit.hit, hit.item, -1).reshape(n, -1)
        blame = np.array([np.bincount(m[m >= 0]).argmax() if (m >= 0).any() else -1 for m in met])
        return np.stack([side[:, :, ys < 0].any((1, 2)), side[:, :, ys > 0].any((1, 2))], 1), blame

    def cracks(self, matrix):
        """Which thresholds have no floor within 40 cm before or behind the leaf: one looks down beside the door."""
        local = np.array([(0.37, y + 0.41, 40.0) for y in range(-40, 41, 5)])
        r = self.world.scene.rays(out(local, matrix).reshape(-1, 3), DOWN, mask=island.WALK, far=130)
        return ~r.hit.reshape(len(matrix), -1).all(1)

    def holds(self, points, before=100.0):
        """For each point the door whose way it stands in, or -1."""
        found, order = np.full(len(points), -1), np.argsort(points[:, 0])
        x = points[order, 0]
        for k, m in enumerate(self.matrix):
            far = np.hypot(self.width[k] / 2, before)
            some = order[np.searchsorted(x, m[0, 0] - far): np.searchsorted(x, m[0, 0] + far)]
            local = np.abs((points[some] - m[0]) @ m[1:].T)
            found[some[(local[:, 0] < self.width[k] / 2) & (local[:, 1] < before) & (local[:, 2] < 60)]] = k
        return found

    def swept(self, matrix):
        """What the leaves of each swinging door run into on their way (N,), or -1. A door that opens away from who comes
        needs the room on both sides. The leaf is a line from its hinge, at three heights and three angles. (Fully open it lies
        against the reveal of a thick wall, so the last angle stops short of that.)"""
        met = np.full(len(matrix), -1)
        for k in np.flatnonzero(~self.slides):
            half, leaf = self.width[k] / 2, self.width[k] / (2 if self.double[k] else 1)
            hinges = ((-half, 1.0), (half, -1.0)) if self.double[k] else ((-half, 1.0),)
            turn = np.radians(self.angle * np.array([0.3, 0.55, 0.8]))
            start, way = [], []
            for x, s in hinges:
                for sign in ((1, -1) if self.side[k] == 0 else (np.sign(self.side[k]),)):
                    for t in turn:
                        d = np.array([s * np.cos(t), sign * np.sin(t), 0.0])
                        for z in (25.0, 0.5 * self.height[k], self.height[k] - 25.0):
                            start.append(d * 12 + (x, 0, z))
                            way.append(d)
            start, way = np.array(start) @ matrix[k, 1:] + matrix[k, 0], np.array(way) @ matrix[k, 1:]
            r = self.place.firm.rays(start, way, far=leaf - 22)
            r.hit &= ~self.place.loose[r.item]
            if r.hit.any():
                met[k] = r.item[r.hit][0]
        return met


# Advance widths of Roboto, the font of a TextRender component, in 1/2048 em; a line is 2400 high and its capitals 1456.
WIDE = dict(zip("ABCDEFGHIJKLMNOPQRSTUVWXYZ", (1336, 1275, 1333, 1343, 1164, 1132, 1395, 1460, 557, 1130, 1284, 1102, 1788, 1460, 1408,
                                               1292, 1408, 1261, 1215, 1222, 1328, 1303, 1817, 1284, 1230, 1226)))
WIDE |= dict.fromkeys("ijl.,:;!'|", 500) | {" ": 507, "m": 1795, "w": 1538, "f": 711, "t": 669, "r": 693, "&": 1273, "-": 565, "(": 700, ")": 700}


class Texts:
    """Every TextRender actor: the text is read from its local +x side, runs along local y and is centred on the pivot."""

    def __init__(self, place):
        self.place, self.world = place, place.world
        self.actors = self.world.of("TextRenderActor")
        self.matrix = np.array([frame(a) for a in self.actors])
        calls = [a.parts["TextRenderComponent"].calls for a in self.actors]
        self.text = [c["set_text"][0] for c in calls]
        size = np.array([c["set_world_size"][0] for c in calls], float)
        self.width = size * [sum(WIDE.get(ch, 1110) for ch in t) / 2400 for t in self.text]
        self.tall = size * 1456 / 2400

    def name(self, k):
        return f"'{self.text[k]}' at {self.world.where(self.matrix[k, 0])}"

    def behind(self, matrix):
        """For 5 x 3 places of each text: the way to what is behind it (cm; from 6 cm before the text, so less than 0 means
        the text is in its board), the way that is free before it, and the items there."""
        n = len(matrix)
        u, v = np.meshgrid(np.array([-0.98, -0.5, 0.0, 0.5, 0.98]) / 2, np.array([-0.9, 0.0, 0.9]) / 2, indexing="ij")
        local = np.stack([np.full((n, 15), 6.0), self.width[:, None] * u.ravel(), self.tall[:, None] * v.ravel()], 2)
        start, d = out(local, matrix).reshape(-1, 3), np.repeat(matrix[:, 1], 15, 0)
        rays = self.place.firm.rays
        back = rays(start, -d, far=120)
        front = rays(start - 5.7 * d, d, far=60)
        return (back.distance - 6).reshape(n, 15), front.distance.reshape(n, 15), back.item.reshape(n, 15), front.item.reshape(n, 15)

    def faults(self, matrix):
        """(rule, text number, what is wrong) of every text a player cannot read."""
        back, front, on, before = self.behind(matrix)
        for k in range(len(matrix)):
            b, f = back[k].reshape(5, 3), front[k].reshape(5, 3)
            if (b < -0.3).sum() >= 2:
                yield "text in its board", k, f"{-b.min():.1f} cm behind the face of {self.world.name(on[k].reshape(5, 3)[np.unravel_index(b.argmin(), b.shape)])}"
            elif b[2, 1] > 8:
                turned = f"; it faces {self.world.name(before[k][7])} {f[2, 1]:.0f} cm before it, is it turned round?" if f[2, 1] < 30 else ""
                yield "text without a board", k, f"nearest surface behind it {b[2, 1]:.0f} cm away{turned}"
            elif (b[1:4] > 8).sum() >= 3 or (b[[0, 4]] > 8).sum() >= 3:
                sides = (("one end", b[0]), ("the other end", b[4]), ("its lower edge", b[1:4, 0]), ("its upper edge", b[1:4, 2]))
                yield ("text wider than its board", k, f"about {self.width[k]:.0f} x {self.tall[k]:.0f} cm, nothing is behind "
                       + (" and ".join(n for n, q in sides if (q > 8).all()) or "parts of it"))
            elif (f < 15).sum() >= 3:
                yield "text behind something", k, f"{(f < 15).mean():.0%} covered, at {f.min():.0f} cm"


def glowing(place):
    """Points (N, 3) of everything drawn that shines by itself: lamps, screens, fire, lava."""
    world = place.world
    shines = {n for n, s in world.materials.items() if s["kind"] in ("emissive", "lava")}
    found = []
    for mesh, items in place.groups(place.seen):
        slots = world.meshes.info[mesh]["slots"]
        mine = [i for i, s in enumerate(slots) if island.palette_key(s, world.materials) in shines]
        if mine:
            tris, slot = triangles(world.meshes.block(mesh))
            tris = tris[np.isin(slot, mine)].astype(float)
            if len(tris):
                grid = np.round(np.concatenate([tris.mean(1), tris.reshape(-1, 3)]) / 10).astype(np.int64)
                _, one = np.unique((grid + (1 << 20)) @ np.array((1 << 42, 1 << 21, 1)), return_index=True)
                local = grid[one] * 10.0
                found.append(place.points(local, place.matrix[items]).reshape(-1, 3))
    return np.concatenate(found)


def nearest(points, among, reach):
    """Distance from each point to the nearest of many others; inf beyond reach."""
    cell = lambda p: np.floor(p / reach).astype(np.int64)  # noqa: E731
    key = lambda c: (c[:, 0] * 73856093) ^ (c[:, 1] * 19349663) ^ (c[:, 2] * 83492791)  # noqa: E731
    code = key(cell(among))
    order = np.argsort(code)
    code, among = code[order], among[order]
    best = np.full(len(points), np.inf)
    for shift in np.stack(np.meshgrid(*[[-1, 0, 1]] * 3), -1).reshape(-1, 3):
        want = key(cell(points) + shift)
        lo, hi = np.searchsorted(code, want), np.searchsorted(code, want, side="right")
        many = hi - lo
        who = np.repeat(np.arange(len(points)), many)
        other = np.repeat(lo - np.concatenate([[0], np.cumsum(many)[:-1]]), many) + np.arange(many.sum())
        np.minimum.at(best, who, np.linalg.norm(points[who] - among[other], axis=1))
    return np.where(best <= reach, best, np.inf)


def lamps():
    """{mesh: where its light sits (local cm)} of the props that come with a light (PROP_LIGHTS of the asset scripts)."""
    text = "".join(engine.REPO.joinpath("Tools", "dai", "assets", n).read_text(encoding="utf-8") for n in ("props.py", "furniture.py"))
    found = {n: np.array([float(x) * 100 * s for x, s in zip(at.split(","), (1, -1, 1))])
             for n, at in re.findall(r'"(SM_\w+)": dict\(offset=\(([^)]*)\)', text)}
    if not {"SM_LampPost", "SM_Int_CeilingLamp"} <= set(found):
        raise LookupError("props.py / furniture.py: the lamps are no longer listed as they were")
    return found


# Things that burn or shine without a surface of their own for it.
BURNS = re.compile(r"SM_\w*(Lantern|Candl|Candelabra|OilLamp|Lamp|Torch|Campfire|Stove|Sconce)")


def lamp_points(place):
    """(points, items) where the light of every lamp prop belongs; for the lamps without a light of their own the middle."""
    known, points, items = lamps(), [], []
    for mesh, some in place.groups(place.prop):
        if mesh in known or BURNS.match(mesh):
            shape = place.shape(mesh)
            points.append(place.points(np.array([known.get(mesh, (shape.lo + shape.hi) / 2)]), place.matrix[some])[:, 0])
            items.append(some)
    return np.concatenate(points), np.concatenate(items)


# ------------------------------------------------------------------------------ water and ground
def welded(points):
    """For each point the number of the first one that lies in its place, to within half a centimetre. (Two grids, half a cell
    apart: two points the last digit keeps apart in the one are together in the other.)"""
    same = np.arange(len(points))
    grids = [np.unique((np.floor(points + shift).astype(np.int64) + (1 << 20)) @ np.array((1 << 42, 1 << 21, 1)), return_inverse=True)[1].ravel()
             for shift in (0.0, 0.5)]
    while True:
        before = same
        for cell in grids:
            least = np.full(cell.max() + 1, len(points))
            np.minimum.at(least, cell, same)
            same = least[cell]
        if (same == before).all():
            return same


def rim(tris, whose=False):
    """Middles of the outer edges (N, 3) of a surface: those only one of its triangles has; whose: with the numbers of those."""
    points = tris.reshape(-1, 3).astype(float)
    corner = welded(points).reshape(-1, 3)
    edges = np.sort(np.concatenate([corner[:, [0, 1]], corner[:, [1, 2]], corner[:, [2, 0]]]), axis=1)
    of = np.tile(np.arange(len(tris)), 3)
    of, edges = of[edges[:, 0] != edges[:, 1]], edges[edges[:, 0] != edges[:, 1]]
    _, one, many = np.unique(edges[:, 0].astype(np.int64) * len(points) + edges[:, 1], return_index=True, return_counts=True)
    a, b = edges[one[many == 1]].T
    middle = (points[a] + points[b]) / 2
    return (middle, of[one[many == 1]]) if whose else middle


def sheet(mesh):
    """SM_River_AcademyRiver_17_22 -> SM_River_AcademyRiver: water lies in tiles (dai/terrain_mesh.py), and is one surface."""
    return re.sub(r"_\d\d_\d\d$", "", str(mesh))


def sheets(place, kinds):
    """(triangles in the world, item of each triangle) of every surface of waters(), its tiles put together."""
    whole = {}
    for i, tris in waters(place, kinds):
        name = sheet(place.mesh[i])
        whole.setdefault(name if name != place.mesh[i] else (name, i), []).append((i, tris))
    for tiles in whole.values():
        yield np.concatenate([t for _, t in tiles]), np.concatenate([np.full(len(t), i) for i, t in tiles])


def waters(place, kinds):
    """(item, triangles in the world) of every drawn surface of these material kinds."""
    world = place.world
    wanted = {n for n, s in world.materials.items() if s["kind"] in kinds}
    for mesh, items in place.groups(place.seen):
        mine = [i for i, s in enumerate(world.meshes.info[mesh]["slots"]) if island.palette_key(s, world.materials) in wanted]
        if mine:
            tris, slot = triangles(world.meshes.block(mesh))
            tris = tris[np.isin(slot, mine)].astype(float)
            for i in items if len(tris) else ():
                yield i, place.points(tris.reshape(-1, 3), place.matrix[[i]])[0].reshape(-1, 3, 3)


def rims(place, down=0.0):
    """Places (item, point) where a water surface ends in the air: its edge neither goes into the ground nor meets a wall,
    another water or the sea. down: lower every surface by that much first (for the planted fault)."""
    ground = place.part(place.seen & np.char.startswith(place.mesh.astype(str), "SM_Terrain"))
    water = place.part(place.seen & ((place.world.mask & island.WATER) != 0))
    sides = [(np.cos(a), np.sin(a), 0.0) for a in np.arange(8) * np.pi / 4]
    for tris, item in sheets(place, ("water", "river", "pool", "lava")):
        edge, of = rim(tris, whose=True)
        edge, item = edge - down * UP, item[of]

        def without(gone):
            return edge[~gone], item[~gone]
        edge, item = without(edge[:, 2] <= 12)                        # (the sea takes the rest)
        r = ground.rays(edge - 0.5 * UP, UP, far=3000)
        edge, item = without(r.hit & r.back)
        for d in (UP, DOWN):
            if len(edge):
                edge, item = without(water.rays(edge, d, skip=item, far=120).hit)
        if len(edge):
            edge, item = without(place.firm.rays(edge + UP, DOWN, far=16).hit)
        for d in sides:
            for z in (0.5, 3.0):
                if len(edge):
                    edge, item = without(place.firm.rays(edge - z * UP, d, far=15).hit)
        yield from zip(item, edge)


def flocks(points, step):
    """Points (N, 3) in groups that lie within step of one another (seen from above): lists of numbers."""
    cell = np.round(points[:, :2] / step).astype(int)
    left, found = {}, []
    for k, c in enumerate(map(tuple, cell)):
        left.setdefault(c, []).append(k)
    while left:
        todo, mine = [next(iter(left))], []
        while todo:
            c = todo.pop()
            if c in left:
                mine += left.pop(c)
                todo += [(c[0] + dx, c[1] + dy) for dx in (-1, 0, 1) for dy in (-1, 0, 1)]
        found.append(sorted(mine))
    return found


def middle(points, flock):
    """The one of a flock nearest to its middle: it gives the flock its name, whatever the order of the points."""
    some = points[flock]
    return some[np.linalg.norm(some - some.mean(0), axis=1).round(1).argmin()]


class Footprint:
    """The ground under and in the buildings, every metre."""

    def __init__(self, place):
        self.place, world = place, place.world
        self.house = place.part(place.seen & ((world.mask & island.BUILDING) != 0) & ((world.mask & (island.WATER | island.LEAF)) == 0))
        ground = place.part(place.seen & (np.char.startswith(place.mesh.astype(str), "SM_Terrain")))
        codes = []
        for i in self.house.items:
            box = np.array(world.meshes.bounds(place.mesh[i]))
            corners = place.points(np.stack(np.meshgrid(*box.T, indexing="ij"), -1).reshape(-1, 3), place.matrix[[i]])[0]
            lo, hi = np.floor(corners.min(0) / 100).astype(int), np.ceil(corners.max(0) / 100).astype(int)
            if (hi - lo)[:2].max() < 600:                                             # (lily pads and the quay are no house)
                x, y = np.meshgrid(np.arange(lo[0], hi[0] + 1), np.arange(lo[1], hi[1] + 1))
                codes.append((x.ravel() + 5000) * 100000 + y.ravel() + 5000)
        self.code = np.unique(np.concatenate(codes))
        at = np.stack([(self.code // 100000 - 5000) * 100 + 13.0, (self.code % 100000 - 5000) * 100 + 17.0, np.full(len(self.code), 40000.0)], 1)
        r = ground.rays(at, DOWN, far=60000)
        self.code, self.at = self.code[r.hit], at[r.hit]
        self.at[:, 2] -= r.distance[r.hit]

    def open_below(self, at, open_ways=2):
        """Numbers of the ground points with a floor hanging 8 to 130 cm over them that one can look under from outside: the
        floor covers the neighbours as well, and two of 16 directions lead out into the open."""
        r = self.house.rays(at + UP, UP, far=200)
        gap = r.distance + 1
        low = r.hit & ~r.back & (gap > 8) & (gap < 130)
        some = self.code[low]
        for step in (100000, -100000, 1, -1):
            low &= np.isin(self.code + step, some)
        low = np.flatnonzero(low)
        ways = np.zeros(len(low), int)
        for a in np.arange(16) * np.pi / 8:
            ways += ~self.place.firm.rays(at[low] + (gap[low] * 0.4)[:, None] * UP, (np.cos(a), np.sin(a), 0.0), far=4000).hit
        return low[ways >= open_ways], r.item

    def ground_inside(self, at):
        """Numbers of the ground points that lie on top of a floor in a room: a floor under them, a ceiling over them and
        walls in five of eight directions."""
        over = self.house.rays(at + UP, UP, far=1500)
        room = np.flatnonzero(over.hit & ~over.back & (over.distance > 180))
        below = self.house.rays(at[room] - UP, DOWN, far=100)
        room = room[below.hit & ~below.back]
        walls = np.zeros(len(room), int)
        for a in np.arange(8) * np.pi / 4:
            walls += self.house.rays(at[room] + 60 * UP, (np.cos(a), np.sin(a), 0.0), far=2500).hit
        return room[walls >= 5], over.item


# ------------------------------------------------------------------------------ people and what they use
def stand(place, body, points, up=100.0, down=400.0, slack=8.0):
    """For places a person is put at: how far the floor is under each (cm; less than 0: over it, inf: none), and the item the
    body is stuck in there, or -1."""
    scene = place.world.scene
    drop = np.full(len(points), np.inf)
    for x, y in ((0, 0), (9, 5), (-5, 9), (-9, -5), (5, -9)):          # (one ray alone falls between the planks of a jetty)
        at = points + (x, y, 0)
        high = scene.rays(at + up * UP, DOWN, mask=island.WALK, far=up + down)
        # (from inside a wall or under a ceiling: the floor nearest to the point counts)
        low = scene.rays(at + 5 * UP, DOWN, mask=island.WALK, far=down + 5)
        drop = np.minimum(drop, np.where(low.hit, low.distance - 5, high.distance - up))
    floor = points - np.where(np.isfinite(drop), drop, 0)[:, None] * UP
    hit = body.fits(scene, floor, slack)
    # (in the middle of something big its walls are out of reach: the ways out all end at the back of them)
    backs = np.zeros(len(points), int)
    for d in place.SIDES[[0, 2, 3, 4, 5]]:
        r = scene.rays(floor + body.half * UP, d, mask=island.WALK, far=2000, opaque=True)
        backs += r.hit & r.back
        hit.item[(backs == 4) & ~hit.hit] = r.item[(backs == 4) & ~hit.hit]
    return drop, np.where(hit.hit | (backs >= 4), hit.item, -1)


def reach(place, body, points, radius):
    """Whether a body finds a place to stand within the radius of each point (seen from above) on a floor near its height."""
    ok = np.zeros(len(points), bool)
    for part in (0.35, 0.65, 0.95):
        for a in np.arange(12) * np.pi / 6:
            left = np.flatnonzero(~ok)
            if len(left):
                at = points[left] + (radius[left] * part)[:, None] * (np.cos(a), np.sin(a), 0.0)
                drop, stuck = stand(place, body, at, up=60, down=250)
                ok[left] = np.isfinite(drop) & (stuck < 0)
    return ok


# ------------------------------------------------------------------------------ effects, sounds, decals
WET = ("water", "river", "pool", "waterfall", "flow")


class Wet:
    """Everything wet that is drawn, fountains and pools of the buildings as well."""

    def __init__(self, place):
        world = place.world
        kinds = {n for n, s in world.materials.items() if s["kind"] in WET}
        have = {m for m in np.unique(place.mesh[place.seen]) if any(island.palette_key(s, world.materials) in kinds
                                                                  for s in world.meshes.info[m]["slots"])}
        self.place, self.kinds = place, kinds
        self.part = place.part(place.seen & np.isin(place.mesh, list(have)))
        self.wet = np.array([m in kinds for m in world.material_names] + [False])

    def below(self, points, far):
        """The way down from each point to a wet surface; inf when the first thing there is dry."""
        r = self.part.rays(points, DOWN, far=far)
        wet = np.isin([island.palette_key(s, self.place.world.materials) if s else "" for s in slots(self.place.world, r)], list(self.kinds))
        return np.where(wet, r.distance, np.inf)


def effects(place, wet, emitters, points):
    """(rule, number, what is wrong) of the DAEmitter actors, standing at points."""
    world = place.world
    kind = np.array([str(a.props["kind"]).split(".")[-1] for a in emitters])
    size = np.array([a.props.get("effect_scale", 1.0) for a in emitters], float)
    ground = place.part((world.mask & island.GROUND) != 0)
    under, over = place.firm.rays(points + 5 * UP, DOWN, far=3000), ground.rays(points, UP, far=5000)
    water = wet.below(points + 5 * UP, 3000) - 5
    water[wet.part.closest(points, points + 0.01, reach=250).hit] = 0        # (beside a fall)
    for k in np.flatnonzero(over.hit & over.back):
        yield "effect under the ground", k, f"{kind[k].lower()} {over.distance[k]:.0f} cm deep"
    for k in np.flatnonzero(np.isin(kind, ("SMOKE", "SPARKS")) & ~(under.distance - 5 < np.maximum(40, 100 * size))):
        yield "smoke from nothing", k, f"{under.distance[k] - 5:.0f} cm over {world.name(under.item[k])}"
    for k in np.flatnonzero((kind == "MIST") & ~(water < 170 * np.maximum(size, 1))):
        yield "mist without water", k, f"over {world.name(under.item[k])}"
    for k in np.flatnonzero(np.isin(kind, ("SPRAY", "JET"))):
        a = emitters[k].props
        if kind[k] == "JET":                                      # where the stream comes down (ADAEmitter: g = 980)
            v = np.array(list(a["jet_velocity"]), float)
            t = (v[2] + np.sqrt(max(v[2] ** 2 - 2 * 980 * (a["floor_z"] - points[k, 2]), 0))) / 980
            ends = np.array([[points[k, 0] + v[0] * t, points[k, 1] + v[1] * t, points[k, 2] + a["floor_z"] - list(emitters[k].location)[2]]])
        else:
            n = a.get("ring_points") or 8
            turn = np.radians(a.get("ring_angle", 0.0)) + np.arange(n) * 2 * np.pi / n
            ends = points[k] + a.get("ring", 0.0) * np.stack([np.cos(turn), np.sin(turn), 0 * turn], 1)
        gap = wet.below(ends + 25 * UP, 60) - 25
        if (np.abs(gap) > 15).mean() > 0.3:
            yield "spray beside the water", k, f"comes down {np.abs(gap).max():.0f} cm off the water"
    for k in np.flatnonzero((kind == "FIREFLIES") & (under.distance > 505) & ~(over.hit & over.back)):
        yield "fireflies too high", k, f"{under.distance[k] - 5:.0f} cm over {world.name(under.item[k])}"


def boats(place, items, matrix, keel):
    """(rule, number, what is wrong) of things that float: at the water's level, with water under the hull, clear of piers."""
    ground = place.part((place.world.mask & island.GROUND) != 0)
    at = matrix[:, 0]
    level = 300 - place.world.scene.rays(at + 300 * UP, DOWN, mask=island.WATER, far=2000).distance
    for k, i in enumerate(items):
        shape = place.shape(place.mesh[i])
        hull = place.points(shape.feet, matrix[[k]])[0]
        depth, over = ground.rays(hull + UP, DOWN, far=20000), ground.rays(hull, UP, far=2000)
        inside = place.within(place.points(shape.skin, matrix[[k]])[0], np.full(len(shape.skin), i))
        if not abs(level[k]) < 10:
            yield "boat off the water", k, f"the water is {level[k]:.0f} cm from its waterline"
        elif (over.hit & over.back).any() or depth.distance.min() < keel:
            yield "boat aground", k, f"{depth.distance.min():.0f} cm under the hull"
        if (inside >= 0).mean() > 0.1:
            yield "boat in something", k, place.world.name(inside.max())


def decals(place, matrix, size):
    """The part (N,) of each decal's face that meets something firm within its depth."""
    u, v = (g.ravel() for g in np.meshgrid([-0.6, -0.3, 0, 0.3, 0.6], [-0.6, -0.3, 0, 0.3, 0.6]))
    local = np.stack([np.tile(-size[:, :1], (1, 25)), size[:, 1:2] * u, size[:, 2:] * v], 2)
    r = place.firm.rays(out(local, matrix).reshape(-1, 3), np.repeat(matrix[:, 1], 25, 0), far=2 * size.max())
    return (r.distance.reshape(-1, 25) <= 2 * size[:, :1]).mean(1)


# How near its source a sound has to be (cm); the others (wind, birds, a crowd) have none that is drawn.
HEARD = {"A_Waterfall": 250.0, "A_HotSpring": 250.0, "A_Ocean": 6000.0}


def sounds(place, wet, names, points):
    """Numbers of the ambient sounds of water that play where there is none."""
    sea = place.part(np.char.startswith(place.mesh.astype(str), "SM_Ocean"))
    for k, name in enumerate(names):
        if name in HEARD:
            part = sea if name == "A_Ocean" else wet.part
            if not part.closest(points[[k]], points[[k]] + 0.01, reach=HEARD[name]).hit[0]:
                yield k
