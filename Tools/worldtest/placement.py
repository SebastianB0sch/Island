"""Where things stand: what the checks of Tools/tests/test_world_placement.py measure.

    place = Place(island.load())
    place.standing(place.group("SM_Bench"))      # how far each bench is over, or under, what carries it

Every check takes the matrices of its items as an argument, so that a test can move one away and see that it is noticed;
the world the rays run through stays as it is, and an item never hits itself. Lengths are Unreal cm.
"""

from __future__ import annotations

import functools
import re

import numpy as np

import engine
import island
import kernel
from findings import said
from kernel import cxx

UP, DOWN = np.array((0.0, 0.0, 1.0)), np.array((0.0, 0.0, -1.0))
PLANT = re.compile(r"SM_(?!FlowerTub).*(Tree|Bush|Fern|Grass|Flower)")
STONE = re.compile(r"SM_(\w*Rock_|Pebbles|Driftwood|Stump)")
FEET = 14                                           # places under a thing that are measured
NEAR = 0.8                                          # this part of a limit keeps an accepted finding (findings.Nearly)


def number(pattern, *path):
    """A number of the game's source; fails when the line is not there any more."""
    text = engine.REPO.joinpath(*path).read_text(encoding="utf-8")
    m = re.search(pattern, text)
    if not m:
        raise LookupError(f"{path[-1]}: no {pattern!r}; the check has to learn how the source says it now")
    return float(m.group(1))


def spread(points, n):
    """n of the points, far from one another; the same ones whatever the order of the triangles. (Rounded between the round
    numbers, so that the last digit of an export does not tip many of them.)"""
    points = np.unique(np.round(points + 0.0137, 1), axis=0)
    points = points[:: len(points) // 3000 + 1]
    if len(points) <= n:
        return points
    chosen = [int(np.argmax(np.linalg.norm(points - (points.min(0) + points.max(0)) / 2, axis=1).round(1)))]
    gap = np.full(len(points), np.inf)
    for _ in range(n - 1):
        gap = np.minimum(gap, ((points - points[chosen[-1]]) ** 2).sum(1))
        chosen.append(int(gap.argmax()))
    return points[chosen]


def slots(world, hits):
    """The material slot each ray met, by name."""
    code = hits.item.astype(np.int64) * 64 + hits.slot
    kinds, where = np.unique(code, return_inverse=True)
    return np.array([world.slot_name(c // 64, c % 64) if c >= 0 else "" for c in kinds])[where]


class Shape:
    """A mesh in its own space: its box and the places that touch what carries it."""

    def __init__(self, tris):
        self.tris = tris                                       # (T, 3, 3)
        flat = tris.reshape(-1, 3)
        self.lo, self.hi = flat.min(0).astype(float), flat.max(0).astype(float)
        self.size = self.hi - self.lo
        lo, hi = self.lo, self.hi
        self.kind = ("hanging" if lo[2] < -0.6 * self.size[2] and hi[2] < 3 else
                     "wall" if lo[1] > -1.1 and hi[1] < 30 and self.size[2] > 20 else "standing")

    def _near(self, distance, reach):
        """Corners and centres of the triangles that lie within reach of a side of the box."""
        points = np.concatenate([self.tris.reshape(-1, 3), self.tris.mean(1)])
        return spread(points[distance(points) <= reach].astype(float), FEET)

    @functools.cached_property
    def feet(self):
        # (what is built to go into the ground starts below the pivot: it stands on what is under its lowest part)
        # (drawn in by half a centimetre: a crate that ends flush with the one below it has its feet on that, not beside it)
        feet, middle = self._near(lambda p: p[:, 2] - max(self.lo[2], 0.0), max(3.0, 0.02 * self.size[2])), (self.lo + self.hi) / 2
        way = middle[:2] - feet[:, :2]
        feet[:, :2] += np.sign(way) * np.minimum(np.abs(way), 0.5)
        return feet

    @functools.cached_property
    def top(self):
        return self._near(lambda p: self.hi[2] - p[:, 2], 3.0)

    @functools.cached_property
    def back(self):
        return self._near(lambda p: p[:, 1] - self.lo[1], 1.5)

    @functools.cached_property
    def face(self):
        return self._near(lambda p: self.hi[1] - p[:, 1], 1.5)

    @functools.cached_property
    def skin(self):
        return spread(self.tris.mean(1).astype(float), 24)


class Place:
    def __init__(self, world):
        self.world, self.matrix = world, world.matrix
        self.mesh = np.array([it.mesh for it in world.items])
        seen = (world.mask & island.SEEN) != 0
        self.seen = seen
        self.prop = seen & ((world.mask & island.PROP) != 0)
        names, self.number = np.unique(self.mesh, return_inverse=True)
        self.plant = np.isin(self.mesh, [n for n in names if PLANT.match(n)])
        self.stone = np.isin(self.mesh, [n for n in names if STONE.match(n)])
        # paper, cloth, books: what a building's own mesh without collision holds gives way
        self.loose = np.append(np.char.endswith(self.mesh.astype(str), "_NoCol"), False)
        # everything firm that is drawn: what may carry a thing
        self.firm = self.part(seen & ~self.plant & ((world.mask & (island.WATER | island.LEAF)) == 0))

    def part(self, chosen):
        """The scene of some of the items, answering with the numbers all of them have."""
        return Part(self.world, np.flatnonzero(chosen))

    @functools.lru_cache(maxsize=None)  # noqa: B019 - one object per process
    def shape(self, mesh):
        ink = any("InkOutline" in s for s in self.world.meshes.info[mesh]["slots"])
        return Shape(triangles(bare_block(self.world.meshes, mesh) if ink else self.world.meshes.block(mesh))[0])

    def group(self, mesh):
        """The drawn items of a mesh."""
        return np.flatnonzero(self.seen & (self.mesh == mesh))

    def groups(self, chosen):
        """(mesh, items) of the chosen items."""
        items = np.flatnonzero(chosen)
        number = self.number[items]
        order = np.argsort(number, kind="stable")
        for some in np.split(items[order], np.flatnonzero(np.diff(number[order])) + 1) if len(items) else ():
            yield str(self.mesh[some[0]]), some

    def name(self, item, matrix=None):
        """What a finding calls an item: it stays while the item does."""
        at = self.matrix[item, 0] if matrix is None else matrix[0]
        return f"{self.mesh[item]} at {self.world.where(at)}"

    # ------------------------------------------------------------------ what carries a thing
    def points(self, local, matrix):
        """(N, K, 3): points of a mesh in the world."""
        return np.einsum("kj,njc->nkc", local, matrix[:, 1:]) + matrix[:, None, 0]

    def under(self, items, matrix=None, local=None):
        """Signed gap (N, K) between the feet of things of one mesh and the first firm surface under them; less than 0: that
        deep in it, inf: nothing there. And the item its lowest foot stands on."""
        matrix = self.matrix[items] if matrix is None else matrix
        shape = self.shape(self.mesh[items[0]])
        local = shape.feet if local is None else local
        feet = self.points(local, matrix).reshape(-1, 3)
        skip = np.repeat(items, len(local))
        # A foot in the ground sees the back of the surface over it; one under a table or a mattress sees a front.
        tall = np.repeat(shape.size[2] * np.linalg.norm(matrix[:, 3], axis=1), len(local))
        over = self.firm.rays(feet, UP, skip=skip, far=5000.0)
        below = self.firm.rays(feet + 2.0 * UP, DOWN, skip=skip, far=20000.0)
        # (where nothing at all is below, the foot is under a hill, whatever is over it)
        deep = over.hit & ((over.back & (over.distance <= tall)) | ~below.hit)
        gap = np.where(deep, -over.distance, below.distance - 2.0).reshape(len(items), -1)
        on = np.where(deep, over.item, below.item).reshape(gap.shape)
        return gap, on[np.arange(len(items)), gap.argmin(1)]

    def beside(self, items, local, direction, matrix=None, reach=400.0, before=12.0):
        """Distance (N, K) from local points of things to the first firm surface in a local direction, seen from some way
        before the point (less than 0: the point is that deep in the surface)."""
        matrix = self.matrix[items] if matrix is None else matrix
        d = np.einsum("j,njc->nc", np.asarray(direction, float), matrix[:, 1:])
        d /= np.linalg.norm(d, axis=1)[:, None]
        p = self.points(local, matrix) - before * d[:, None]
        r = self.firm.rays(p.reshape(-1, 3), np.repeat(d, len(local), 0), skip=np.repeat(items, len(local)), far=reach)
        return r.distance.reshape(len(items), -1) - before

    def standing(self, items, matrix=None):
        """(rule, number in items, what is wrong) of things of one mesh, by what kind of thing it is."""
        matrix = self.matrix[items] if matrix is None else matrix
        shape = self.shape(self.mesh[items[0]])
        if shape.kind != "standing":
            # (hanging: up to the ceiling, wall: back to the wall; built into it is fine, as far as the thing still shows)
            local, way = (shape.top, UP) if shape.kind == "hanging" else (shape.back, (0, -1, 0))
            gap = self.beside(items, local, way, matrix, before=0.6 * shape.size[2] if shape.kind == "hanging" else 12)
            most = 6 if shape.kind == "hanging" else 5
            loose = gap.min(1) > NEAR * most
            if shape.kind == "hanging":
                share, enough = -np.median(gap, 1) / shape.size[2], 0.35    # (its rose may be in a beam or a stucco ring)
            else:                                                     # looked at from 15 cm before it, there is wall
                d = matrix[:, 2] / np.linalg.norm(matrix[:, 2], axis=1)[:, None]
                eye = self.points(shape.face, matrix) + 15 * d[:, None]
                n = len(shape.face)
                r = self.firm.rays(eye.reshape(-1, 3), np.repeat(-d, n, 0), skip=np.repeat(items, n), far=14.5)
                share, enough = r.hit.reshape(-1, n).mean(1), 0.5
            if loose.any():
                # what belongs on a wall may as well stand or lean somewhere
                low = self.under(items[loose], matrix[loose], local=self._lowest(shape))[0]
                loose[np.flatnonzero(loose)[low.min(1) < 6]] = False
            for k in np.flatnonzero(loose):
                yield "off its wall or ceiling", k, said(gap[k].min() > most, f"{gap[k].min():.0f} cm away")
            for k in np.flatnonzero(share > NEAR * enough):
                yield "sunk into its wall or ceiling", k, said(share[k] > enough, f"{-np.median(gap[k]):.0f} cm")
            return
        gap, on = self.under(items, matrix)
        if self.stone[items[0]]:                                      # (a rock may be as deep in the ground as it likes)
            for k in np.flatnonzero(gap.min(1) > NEAR * 4):
                yield "floating", k, said(gap[k].min() > 4, f"{gap[k].min():.0f} cm over {self.world.name(on[k])}")
            return
        root = -shape.lo[2] if shape.lo[2] < -2 else 0.0              # what is made to go into the ground
        lowest, middle = gap.min(1), -(np.median(gap, 1) + root) / max(8.0, 0.2 * shape.size[2])
        floats, sunk = lowest > 5, middle > 1
        juts = ((gap > 12).mean(1) > 0.5) & ~floats
        for rule, bad, nearly in (("floating", floats, lowest > NEAR * 5), ("sunk", sunk, middle > NEAR),
                                  ("half in the air", juts, ((gap > NEAR * 12).mean(1) > NEAR * 0.5) & ~floats)):
            for k in np.flatnonzero(bad | nearly):
                yield rule, k, said(bad[k], f"{gap[k].min():.0f} to {gap[k].max():.0f} cm over {self.world.name(on[k])}")

    @staticmethod
    def _lowest(shape):
        points = shape.tris.reshape(-1, 3).astype(float)
        return spread(points[points[:, 2] < shape.lo[2] + 2], 6)

    def growing(self, items, matrix=None):
        """The same for plants (of any mesh), by the place of their pivot; and what they grow on: (rule, number, detail)."""
        matrix = self.matrix[items] if matrix is None else matrix
        world, size = self.world, np.linalg.norm(matrix[:, 3], axis=1)
        tall = size * np.array([world.meshes.bounds(m)[1][2] for m in self.mesh[items]])
        r = self.firm.rays(matrix[:, 0] + 60 * UP, DOWN, far=2000)
        top = self.firm.rays(matrix[:, 0] + (0.8 * tall)[:, None] * UP, UP, far=3000)
        gap = r.distance - 60
        for by in ((12, 5, 60), (-5, 12, 60), (-12, -5, 60)):             # (its pivot may be over a joint of the paving)
            high = np.flatnonzero(gap > 5)
            gap[high] = np.minimum(gap[high], self.firm.rays(matrix[high, 0] + by, DOWN, far=2000).distance - 60)
        under = self.firm.rays(matrix[:, 0], UP, far=3000)
        for k in np.flatnonzero((gap > 12 * np.maximum(size, 1)) & (r.hit | ~(under.hit & under.back))):
            yield "plant floating", k, f"{gap[k]:.0f} cm over {world.name(r.item[k])}"
        under_it = top.hit & top.back & ((world.mask[top.item] & (island.GROUND | island.BUILDING)) != 0)
        housed = np.flatnonzero(under_it & ((world.mask[top.item] & island.GROUND) == 0))
        # (a pane or a sheet with two sides shows its back as well as its front in one place: no ceiling of something closed)
        front = self.firm.rays(matrix[housed, 0] + (0.8 * tall[housed])[:, None] * UP, UP, far=3000, leave="backs").distance
        under_it[housed] = front > top.distance[housed] + 0.5
        for k in np.flatnonzero(under_it):
            yield "plant buried", k, f"its top is inside {world.name(top.item[k])}"
        wet = world.scene.rays(matrix[:, 0] + UP, UP, mask=island.WATER, far=2000)
        grass = np.char.find(self.mesh[items].astype(str), "Grass") >= 0
        for k in np.flatnonzero(wet.hit & (wet.distance > np.where(grass, 0.9 * tall, 15))):
            yield "plant under water", k, f"{wet.distance[k]:.0f} cm under {world.name(wet.item[k])}"
        ground = np.array([w not in ("M_Terrain", "M_Soil", "M_PlazaLawn") for w in slots(world, r)])
        paved = r.hit & (gap < 30) & ground & ((world.mask[r.item] & (island.GROUND | island.BUILDING)) != 0)
        for k in np.flatnonzero(paved):
            yield "plant on paving", k, f"on {world.slot_name(r.item[k], r.slot[k])} of {world.name(r.item[k])}"

    def twins(self, items, matrix=None, near=5.0):
        """Pairs of things of one mesh that stand in one place the same way round: the second only flickers in the first."""
        matrix = self.matrix[items] if matrix is None else matrix
        order = np.lexsort((matrix[:, 0, 0], self.number[items]))
        at, number = matrix[order, 0], self.number[items][order]
        ahead = matrix[order, 1] / np.linalg.norm(matrix[order, 1], axis=1)[:, None]
        found, step = [], 1
        while step < len(order):
            close = (number[step:] == number[:-step]) & (at[step:, 0] - at[:-step, 0] <= near)
            if not close.any():
                break
            a = np.flatnonzero(close)
            same = (np.linalg.norm(at[a + step] - at[a], axis=1) <= near) & ((ahead[a + step] * ahead[a]).sum(1) > 0.98)
            found += [(order[k], order[k + step]) for k in a[same]]
            step += 1
        return found

    def buried(self, items, matrix=None, part=0.45):
        """(number in items, part of its skin, the item it is in) of things of one mesh that are inside another thing."""
        matrix = self.matrix[items] if matrix is None else matrix
        skin = self.shape(self.mesh[items[0]]).skin
        if len(skin) < 4 or self.shape(self.mesh[items[0]]).kind == "wall":      # (that is standing()'s to say)
            return
        few, near = skin[::max(1, len(skin) // 12)], np.arange(len(items))
        for some, least in ((few, 0.01), (skin, NEAR * part)):                  # (a few points tell which are worth a closer look)
            inside = self.within(self.points(some, matrix[near]).reshape(-1, 3), np.repeat(items[near], len(some)), deep=0.5).reshape(len(near), -1)
            share = (inside >= 0).mean(1)                                # (NEAR: what is almost enough keeps an accepted finding)
            near, inside, share = near[share >= least], inside[share >= least], share[share >= least]
            if not len(near):
                return
        for k, by, whole in zip(near, inside, share):
            yield k, whole, int(np.bincount(by[by >= 0]).argmax())

    SIDES = np.array([(0, 0, 1), (0, 0, -1), (1, 0, 0), (-1, 0, 0), (0, 1, 0), (0, -1, 0)], float)

    def within(self, points, skip=None, reach=1500.0, deep=0.0):
        """The item each point lies inside of, or -1: at least five of six rays leave it through the back of a surface. (A ray
        may slip out where a part of a building was left open against another one.) Where one thing ends and the next begins in the
        same plane, the ray leaves the first. deep: at least so far from every surface, for points that may lie on one."""
        points = np.atleast_2d(np.asarray(points, float))
        inside = np.full(len(points), -1)
        left, backs, whose = np.arange(len(points)), np.zeros(len(points), int), np.full(len(points), -1)
        for i, d in enumerate(self.SIDES):
            r = self.firm.rays(points[left], d, skip=None if skip is None else skip[left], far=reach)
            front = np.flatnonzero(r.hit & ~r.back)
            o = left[front]
            behind = self.firm.rays(points[o], d, skip=None if skip is None else skip[o], far=r.distance[front] + 0.01, leave="fronts")
            r.item[front] = np.where(behind.hit, behind.item, r.item[front])
            back = r.hit & r.back
            back[front] = behind.hit
            backs[left] += back
            backs[left[r.hit & (r.distance < deep)]] = -9
            whose[left] = np.where(back & (whose[left] < 0), r.item, whose[left])
            left = left[backs[left] >= i]                          # (one miss is allowed: the others are out)
        inside[left] = whose[left]
        return inside


def bare_block(meshes, mesh):
    """The mesh without its ink outline (a second shell, turned inside out, round every small prop), so that a ray that
    comes from behind a surface has been inside the thing."""
    key = f"{meshes.keys[mesh]}.bare"
    path = meshes.store / key
    if not path.exists():
        corners, slots = triangles(meshes.block(mesh))
        ink = [i for i, s in enumerate(meshes.info[mesh]["slots"]) if "InkOutline" in s]
        keep = ~np.isin(slots, ink)
        block = kernel.mesh_block(corners[keep], slots[keep], max(1, len(meshes.info[mesh]["slots"])))
        cxx.publish(path, block.tofile)
    return np.memmap(path, np.uint8, "r")


def triangles(block):
    """Corners (T, 3, 3) and slot (T,) of a mesh block (Header of kernel_mesh.h)."""
    tris = int(np.frombuffer(block[8:12].tobytes(), np.int32)[0])
    corner, _, _, slot = np.frombuffer(block[24:56].tobytes(), np.int64)
    return (np.frombuffer(block, np.float32, tris * 9, int(corner)).reshape(-1, 3, 3), np.frombuffer(block, np.uint16, tris, int(slot)))


class Part:
    def __init__(self, world, items):
        self.items = items
        numbers, mesh = np.unique(world.mesh_of[items], return_inverse=True)
        names = {n: i for i, n in enumerate(world.material_names)}
        blocks, slots = [], []
        for name, hulls in (world.mesh_names[n] for n in numbers):
            has = world.meshes.info[name]["slots"] or ["None"]
            ink = not hulls and any("InkOutline" in s for s in has)
            blocks.append(bare_block(world.meshes, name) if ink else world.meshes.block(name, hulls))
            slots.append([names.get(island.palette_key(s, world.materials), -1) for s in has])
        self.scene = kernel.Scene(blocks, mesh, world.mask[items], world.matrix[items], slots,
                                  [island.material_flags(world.materials[n]) for n in world.material_names])
        self.number = np.full(len(world.items) + 1, -1, np.int32)      # (the last one answers for "none")
        self.number[items] = np.arange(len(items))

    def rays(self, origin, direction, skip=None, **more):
        r = self.scene.rays(origin, direction, skip=None if skip is None else self.number[skip], **more)
        r.item = np.where(r.item >= 0, self.items[r.item], -1)
        return r

    def closest(self, *args, **more):
        r = self.scene.closest(*args, **more)
        r.item = np.where(r.item >= 0, self.items[r.item], -1)
        return r
