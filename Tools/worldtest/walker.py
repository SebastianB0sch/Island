"""Playing without the game: a walker with the character's own numbers (walker.cpp) on the island's collision, and the graph of
every place it can stand in and what a step in each direction does there.

    game = Game(world)                                 # world: island.load(), or anything with scenes like Stage below
    game.walk([(0, -9000, 3400)], [(0, -8000, 3400)])  # .state .end .fallen .stop: does it arrive, or what is in its way
    game.drop(points)                                  # .room .fallen .floor: what is it like to be put there
    graph = game.graph()                               # .spots .edges ...: kept on disk tile by tile, so that a change of
                                                       # the island costs only the tiles it touches

Positions are the FEET, Unreal cm. The numbers of the character come from its C++ source (numbers()).
"""

from __future__ import annotations

import ctypes
import dataclasses
import functools
import os
import re
import sys
from pathlib import Path
from types import SimpleNamespace

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import island  # noqa: E402
import kernel  # noqa: E402
from kernel import cxx  # noqa: E402

SOURCE = island.engine.PROJECT / "Source" / "DuelAcademyIsland"
HULL = 0x40000000                                              # an item bit of the walking scene: a solid convex body
SOLID = 2                                                      # ... of the scene of what is seen: no door leaf
ARRIVED, BLOCKED, FELL, VOID, NO_ROOM = range(5)
STATES = ("arrives", "is stopped", "falls", "falls out of the world", "has no room to stand")
STOP_AT_FALL, JUMP_FIRST, JUMP_AT_WALLS = 1, 2, 4
NO_WAY, WALKS, DROPS, FALLS, UNSEEN = range(5)
GHOST = (1 << 16, 1 << 17, 1 << 18)      # something firm is drawn at the spot, half a cell to the east, to the south
SPOT = np.dtype([("at", "f4", 3), ("link", "u1", 4), ("layer", "u1", 4), ("flags", "u4")])
DROP = np.dtype([("spot", "i4"), ("dir", "i4"), ("at", "f4", 3), ("depth", "f4"), ("state", "i4")])
CELL, CELLS = 50.0, 32                                         # cm; cells along a tile
STEPS = np.array([(1, 0), (0, 1), (-1, 0), (0, -1)])           # east, south, west, north


# --------------------------------------------------------------------------- the game's numbers
def constant(file, pattern, text=None):
    """The number a pattern finds in a source file of the game; an error when the source was rewritten."""
    text = text if text is not None else (SOURCE / file).read_text(encoding="utf-8")
    found = re.findall(pattern, text)
    if len(set(found)) != 1:
        raise LookupError(f"{file}: /{pattern}/ matches {found}; the source changed, adapt Tools/worldtest/walker.py")
    return found[0] if isinstance(found[0], tuple) else float(found[0])


@functools.lru_cache(maxsize=None)
def numbers():
    """The player's and the students' bodies and the camera, read out of the C++ source."""
    me, head, npc = "Private/DAStudentCharacter.cpp", "Public/DAStudentCharacter.h", "Private/DAStudentNPC.cpp"
    radius, half = map(float, constant(me, r"InitCapsuleSize\((\d+)\.f, (\d+)\.f\)"))
    n_radius, n_half = map(float, constant(npc, r"InitCapsuleSize\((\d+)\.f, (\d+)\.f\)"))
    # (whatever a constant is set to must be what the movement component gets)
    for name, use in (("FootStepHeight", r"MaxStepHeight = (FootStepHeight)"), ("FootJumpZVelocity", r"JumpZVelocity = (FootJumpZVelocity)"),
                      ("FootWalkableSlope", r"SetWalkableFloorAngle\((FootWalkableSlope)\)")):
        if not re.search(use, (SOURCE / me).read_text(encoding="utf-8")):
            raise LookupError(f"{me}: the movement component no longer gets {name}")
    step, jump = constant(me, r"FootStepHeight = (\d+)\.f"), constant(me, r"FootJumpZVelocity = (\d+)\.f")
    settings = (island.engine.PROJECT / "Config" / "DefaultEngine.ini").read_text(encoding="utf-8")
    gravity = re.search(r"DefaultGravityZ=-?([\d.]+)", settings)
    # Unreal's own defaults where the game sets nothing: gravity 980, a step of 45 cm (the students)
    gravity = float(gravity.group(1)) if gravity else 980.0
    text = (SOURCE / npc).read_text(encoding="utf-8")
    if "MaxStepHeight" in text or "GravityScale" in text + (SOURCE / me).read_text(encoding="utf-8"):
        raise LookupError("the students' step height or a gravity scale is set now; read it in walker.numbers()")

    air = constant(me, r"FootAirControl = ([\d.]+)f") * constant(me, r"FootAcceleration = (\d+)\.f")

    def body(r, h, rise, slope, speed):
        return np.array([r, h, rise, np.cos(np.radians(slope)), gravity, jump, speed, air], np.float32)
    socket = constant(me, r"CameraBoom->SocketOffset = FVector\(([\d.]+), ([\d.]+), ([\d.]+)\)")
    return SimpleNamespace(
        player=body(radius, half, step, constant(me, r"FootWalkableSlope = (\d+)\.f"), constant(head, r"float JogSpeed = (\d+)\.f")),
        npc=body(n_radius, n_half, 45.0, constant(npc, r"SetWalkableFloorAngle\((\d+)\.f\)"),
                 constant("Public/DAStudentNPC.h", r"float StrollSpeed = (\d+)\.f")),
        radius=radius, half=half, step=step,
        probe=constant(me, r"CameraBoom->ProbeSize = (\d+)\.f"), socket=np.array(list(map(float, socket))),
        zoom=constant(head, r"float TargetZoom = (\d+)\.f"), indoor_zoom=constant(head, r"float IndoorZoom = (\d+)\.f"),
        swim=constant(me, r"!bSwimming && !bShallowBody && Depth > (\d+)\.f"), rescue=constant(me, r"!bInInterior && GetActorLocation\(\)\.Z < (-\d+)\.0"),
        reach_up=constant(me, r"GetInteractRadius\(\) \|\| FMath::Abs\(To\.Z\) > (\d+)\.f"),
        ceiling=constant(head, r"float IndoorCeilingCheck = (\d+)\.f"))


# --------------------------------------------------------------------------- the library
@functools.lru_cache(maxsize=None)
def library():
    lib = ctypes.CDLL(str(cxx.build_library(HERE / "walker.cpp", also=[HERE / "kernel.cpp"])))
    f8, f4, i4, u4, u1 = (np.ctypeslib.ndpointer(k, flags="C_CONTIGUOUS") for k in ("f8", "f4", "i4", "u4", "u1"))
    ptr, num, big, flt, mask = ctypes.c_void_p, ctypes.c_int32, ctypes.c_int64, ctypes.c_float, ctypes.c_uint32
    calls = {
        "wk_scene_new": ([ptr, num, i4, u4, f8, i4, num, i4, num, u4, num], ptr), "wk_scene_free": ([ptr], None),
        "ww_go": ([ptr, big, f4, f8, f8, u4, mask, flt, num, i4, f8, f4, i4, f8], None),
        "ww_drop": ([ptr, big, f4, f8, mask, num, f4, i4, f8, f4, i4], None),
        "ww_sweep": ([ptr, big, flt, flt, f8, f8, mask, num, f4, i4], None),
        "ww_touch": ([ptr, big, flt, f8, f8, mask, u1, num, i4, i4], None),
        "ww_tiles": ([ptr, ptr, f4, u1, num, f8, num, flt, num], ptr), "ww_tile_sizes": ([ptr, num, i4], None),
        "ww_tile_read": ([ptr, num, ptr, ptr, i4], None), "ww_tiles_free": ([ptr], None),
        "ww_flood": ([num, big, i4, i4, u1], None), "ww_parts": ([num, big, i4, i4, u1, i4], num),
        "ww_spot_size": ([], num)}
    for name, (args, result) in calls.items():
        getattr(lib, name).argtypes, getattr(lib, name).restype = args, result
    if lib.ww_spot_size() != SPOT.itemsize * 1000 + DROP.itemsize:
        raise RuntimeError("walker.py and walker.cpp disagree about their records")
    return lib


def _points(p):
    return np.ascontiguousarray(np.atleast_2d(np.asarray(p, np.float64)))


class Game:
    """The walker in one world (island.Island or Stage). moved: item -> new matrix, or None to take the item away - for tests
    that plant a fault."""

    def __init__(self, world, body=None, moved=None, threads=0):
        self.world, self.threads = world, threads
        self.body = numbers().player if body is None else body
        moved = moved or {}
        self.matrix = world.matrix.copy()
        for i, m in moved.items():
            if m is not None:
                self.matrix[i] = m
        gone = np.isin(np.arange(len(world.mask)), [i for i, m in moved.items() if m is None])
        hull = np.array([h for _, h in world.mesh_names], bool)[world.mesh_of]
        self.walk_mask = world.mask | np.where(hull, np.uint32(HULL), np.uint32(0))
        self.chosen = np.flatnonzero((world.mask & (island.WALK | island.CAMERA) > 0) & ~gone)
        self.gone = gone
        self.scene = self._scene(self.chosen, self.walk_mask)

    def _scene(self, chosen, mask):
        w = self.world
        return kernel.Scene([w.meshes.block(*k) for k in w.mesh_names], w.mesh_of[chosen], mask[chosen], self.matrix[chosen],
                            w.slots, w.material_flags)

    @functools.cached_property
    def seen(self):
        """(items, scene) of what is drawn and more than grass: bit SOLID on what a body should not pass through."""
        w = self.world
        firm = np.array([any(m < 0 or w.firm[m] for m in s) for s in w.slots], bool)[w.mesh_of]
        solid_props = {id(w.items[i].actor) for i in np.flatnonzero(w.mask & island.WALK)}
        owner = np.array([id(it.actor) in solid_props for it in w.items])
        chosen = np.flatnonzero((w.mask & island.SEEN > 0) & (w.mask & island.WATER == 0) & (firm | owner) & ~self.gone)
        mask = np.where(w.mask & island.LEAF, 1, 1 | SOLID).astype(np.uint32)
        return chosen, self._scene(chosen, mask)

    def item(self, k):
        """Item numbers of the world for those of the walking scene."""
        k = np.asarray(k)
        return np.where(k >= 0, self.chosen[np.maximum(k, 0)], -1)

    def walk(self, start, goal, how=0, close=4.0, body=None):
        """Bodies walk straight from start to goal (steered only by what they slide along)."""
        a, b = np.broadcast_arrays(_points(start), _points(goal))
        a, b, n = np.ascontiguousarray(a), np.ascontiguousarray(b), len(a)
        r = SimpleNamespace(state=np.empty(n, np.int32), end=np.empty((n, 3)), fallen=np.empty(n, np.float32),
                            stop=np.empty(n, np.int32), stop_at=np.empty((n, 3)))
        library().ww_go(self.scene._handle, n, self.body if body is None else body, a, b,
                        np.ascontiguousarray(np.broadcast_to(np.asarray(how, np.uint32), (n,))), island.WALK, close, self.threads,
                        r.state, r.end, r.fallen, r.stop, r.stop_at)
        r.stop = self.item(r.stop)
        return r

    def drop(self, feet, body=None):
        """What it is like to appear at these feet positions."""
        p = _points(feet)
        n = len(p)
        r = SimpleNamespace(room=np.empty(n, np.float32), item=np.empty(n, np.int32), end=np.empty((n, 3)),
                            fallen=np.empty(n, np.float32), floor=np.empty(n, np.int32))
        library().ww_drop(self.scene._handle, n, self.body if body is None else body, p, island.WALK, self.threads,
                          r.room, r.item, r.end, r.fallen, r.floor)
        # (a body wholly inside a solid convex thing touches none of its sides: the first one over its head is seen from within)
        n_half = float((self.body if body is None else body)[1])
        out = self.scene.rays(p + (0, 0, n_half), (0, 0, 1), mask=HULL, far=5000.0)
        inside = out.hit & (out.normal[:, 2] > 0)
        r.room[inside], r.item[inside] = np.minimum(r.room, -out.distance)[inside], out.item[inside]
        r.item, r.floor = self.item(r.item), self.item(r.floor)
        return r

    def sweep(self, start, end, radius, half=None, mask=island.CAMERA):
        """The free share of the way of a sphere (or an upright capsule), and what stops it."""
        a, b = np.broadcast_arrays(_points(start), _points(end))
        share, item = np.empty(len(a), np.float32), np.empty(len(a), np.int32)
        library().ww_sweep(self.scene._handle, len(a), radius, half or radius, np.ascontiguousarray(a), np.ascontiguousarray(b), mask,
                           self.threads, share, item)
        return share, self.item(item)

    def touch(self, a, b, radius):
        """The firm drawn thing within radius of each rod a - b: item of the world and slot, or -1."""
        a, b = _points(a), _points(b)
        item, slot = np.empty(len(a), np.int32), np.empty(len(a), np.int32)
        items, scene = self.seen
        library().ww_touch(scene._handle, len(a), radius, a, b, SOLID, self.world.firm.astype(np.uint8), self.threads, item, slot)
        return np.where(item >= 0, items[np.maximum(item, 0)], -1), slot

    # ------------------------------------------------------------------ the graph
    def graph(self, tiles=None):
        """The graph over the given tiles (default: wherever something is built)."""
        return Graph(self, self.built_tiles() if tiles is None else tiles)

    def built_tiles(self, ring=8 * CELL):
        """(x, y) numbers of the tiles with a building, a bridge, a door or a mark (marks()) in them or close by."""
        w, size = self.world, CELL * CELLS
        box = w.scene.bounds
        names = np.array(["Bridge" in m for m, _ in w.mesh_names], bool)[w.mesh_of]
        want = ((w.mask & (island.BUILDING | island.LEAF) > 0) | names) & ~self.gone
        out = set()
        spots = np.array([m.feet for m in marks(w)]).reshape(-1, 3)
        for lo, hi in [*box[want], *np.stack([spots, spots], 1)]:
            a, b = np.floor((lo[:2] - ring) / size).astype(int), np.floor((hi[:2] + ring) / size).astype(int)
            out.update((x, y) for x in range(a[0], b[0] + 1) for y in range(a[1], b[1] + 1))
        return np.array(sorted(out), np.int64).reshape(-1, 2)


def _joined(edges):
    """Both ends of the edges, without those of nearest() that found no spot (-1: a portal in a wall leads nowhere)."""
    edges = np.asarray(edges)
    return [np.ascontiguousarray(e, np.int32) for e in edges[:, (edges >= 0).all(0)]]


class Graph:
    """spots: (N,) SPOT with .at in the world; edges: (from, to) numbers of spots; drops: DROP with .at in the world."""

    KEPT = ("spots", "drops", "count", "start", "rim", "walks", "landing", "leaps")

    def __init__(self, game, tiles):
        self.game, self.tiles = game, np.asarray(tiles)
        self.number = {tuple(t): i for i, t in enumerate(self.tiles.tolist())}
        self.built = 0
        self._load()

    def _keys(self):
        """A key per tile: of everything within reach of it."""
        game, w, size, pad = self.game, self.game.world, CELL * CELLS, 250.0
        content = [[] for _ in self.tiles]
        for which, (items, scene) in enumerate(((game.chosen, game.scene), game.seen)):
            box = scene.bounds
            lo, hi = np.floor((box[:, 0, :2] - pad) / size).astype(int).tolist(), np.floor((box[:, 1, :2] + pad) / size).astype(int).tolist()
            for i, (x0, y0), (x1, y1) in zip(items.tolist(), lo, hi):
                name = None
                for x in range(x0, x1 + 1):
                    for y in range(y0, y1 + 1):
                        t = self.number.get((x, y))
                        if t is not None:
                            name = name or f"{which}|{self.mesh_key[w.mesh_of[i]]}|{int(game.walk_mask[i])}|".encode() + game.matrix[i].tobytes()
                            content[t].append(name)
        return [cxx.digest(self.base, str(t), b"\n".join(sorted(c)))[:40] for t, c in zip(self.tiles.tolist(), content)]

    def _load(self):
        game, w = self.game, self.game.world
        self.base = cxx.digest(HERE / "walker.cpp", HERE / "kernel.cpp", HERE / "kernel_mesh.h", game.body.tobytes(), f"{CELL}|{CELLS}")
        keys = getattr(w.meshes, "keys", None)
        self.mesh_key = [f"{keys[m] if keys else m}{h}{[bool(w.firm[k]) if k >= 0 else None for k in s]}" for (m, h), s in zip(w.mesh_names, w.slots)]
        # (two keys: one over everything, which is quick to tell, and those of the tiles, which say what has to be built again)
        self.key = cxx.digest(self.base, "1", self.tiles.tobytes(), "\n".join(self.mesh_key), w.mesh_of.tobytes(), game.walk_mask.tobytes(),
                              game.matrix.tobytes(), game.chosen.tobytes(), game.seen[0].tobytes())[:40]
        store = cxx.cache_dir("walk")
        whole = store / f"all_{self.key}.npz" if store else None

        def ready():
            if whole and whole.exists():
                os.utime(whole)                                # (the ones used last are the ones that stay)
                with np.load(whole) as z:
                    for name in self.KEPT:
                        setattr(self, name, z[name])
                return True
        if ready():
            return
        with cxx.alone(store, "building"):
            if ready():
                return
            self._gather(store)
            self._join()
            if whole:
                cxx.trim(store.glob("all_*"), 1 << 30)
                self._store(whole, {name: getattr(self, name) for name in self.KEPT})

    @staticmethod
    def _store(path, arrays):
        def write(tmp):
            with open(tmp, "wb") as f:
                np.savez(f, **arrays)
        cxx.publish(path, write)

    def remember(self, name, work):
        """What work() makes of this graph (a dictionary of arrays), kept beside it. name: of the work and of all it depends on."""
        store = cxx.cache_dir("walk")
        path = store / f"all_{cxx.digest(self.key, HERE / 'walker.py', name)[:40]}.npz" if store else None
        if path and path.exists():
            os.utime(path)
            with np.load(path) as z:
                return dict(z)
        made = work()
        if path:
            self._store(path, made)
        return made

    def _gather(self, store):
        """Every tile, from the cache or built."""
        keys = self._keys()
        parts, todo = {}, []
        for i, k in enumerate(keys):
            path = store / f"{k}.npz" if store else None
            if path and path.exists():
                with np.load(path) as z:
                    parts[i] = z["spots"], z["drops"], z["start"]
            else:
                todo.append(i)
        self.built = len(todo)
        for i, part in zip(todo, self._build(todo)):
            parts[i] = part
            if store:
                self._store(store / f"{keys[i]}.npz", dict(zip(("spots", "drops", "start"), part)))
        self.count = np.array([len(parts[i][0]) for i in range(len(keys))], np.int64)
        base = np.concatenate([[0], np.cumsum(self.count)])
        self.spots = np.concatenate([parts[i][0] for i in range(len(keys))] or [np.empty(0, SPOT)])
        self.drops = np.concatenate([parts[i][1] for i in range(len(keys))] or [np.empty(0, DROP)])
        self.drops["spot"] += np.repeat(base[:-1], [len(parts[i][1]) for i in range(len(keys))]).astype(np.int32)
        self.start = np.stack([parts[i][2] + base[i] for i in range(len(keys))]) if keys else np.empty((0, CELLS * CELLS + 1), np.int64)
        corner = np.zeros((len(keys), 3), np.float32)
        corner[:, :2] = self.tiles * CELL * CELLS
        tile = np.repeat(np.arange(len(keys)), self.count)
        self.spots["at"] += corner[tile]
        self.drops["at"] += corner[tile[self.drops["spot"]]] if len(self.drops) else 0
        if store and todo:
            used = set(keys)
            cxx.trim((p for p in store.glob("[0-9a-f]*.npz") if not p.name.startswith("all_") and p.stem not in used), 1 << 29)

    def _build(self, todo):
        if not todo:
            return
        game, lib = self.game, library()
        corner = np.zeros((len(todo), 3))
        corner[:, :2] = self.tiles[todo] * CELL * CELLS
        handle = lib.ww_tiles(game.scene._handle, game.seen[1]._handle, game.body, game.world.firm.astype(np.uint8), len(todo),
                              corner, CELLS, CELL, game.threads)
        try:
            for i in range(len(todo)):
                size = np.zeros(2, np.int32)
                lib.ww_tile_sizes(handle, i, size)
                s, d, c = np.empty(size[0], SPOT), np.empty(size[1], DROP), np.empty(CELLS * CELLS + 1, np.int32)
                lib.ww_tile_read(handle, i, s.ctypes.data, d.ctypes.data, c)
                yield s, d, c
        finally:
            lib.ww_tiles_free(handle)

    def _cell_start(self, cell):
        """(first spot, one past the last) of cells (N, 2), -1 where there is no tile."""
        tile = cell // CELLS
        if len(self.tiles) == 0:
            return np.full(len(cell), -1), np.full(len(cell), -1)
        lo = self.tiles.min(0)
        table = np.full(tuple(np.ptp(self.tiles, axis=0) + 1), -1, np.int64) if np.prod(np.ptp(self.tiles, axis=0) + 1.0) < 5e7 else None
        table[tuple((self.tiles - lo).T)] = np.arange(len(self.tiles))
        t = tile - lo
        ok = np.all((t >= 0) & (t < table.shape), axis=1)
        number = np.where(ok, table[tuple(np.where(ok[:, None], t, 0).T)], -1)
        k = (cell[:, 1] % CELLS) * CELLS + cell[:, 0] % CELLS
        return np.where(number >= 0, self.start[number, k], -1), np.where(number >= 0, self.start[number, k + 1], -1)

    @functools.cached_property
    def cell(self):
        """The cell of each spot."""
        cells = CELLS * CELLS
        per = np.diff(self.start, axis=1).ravel()
        column = np.repeat(np.arange(len(per)), per)
        tile, k = column // cells, column % cells
        return np.stack([self.tiles[tile, 0] * CELLS + k % CELLS, self.tiles[tile, 1] * CELLS + k // CELLS], 1)

    def _join(self):
        n = len(self.spots)
        self.rim = np.zeros(n, bool)                           # next to country that was not looked at
        after = np.full((n, 4), -1, np.int32)
        for d in range(4):
            first, last = self._cell_start(self.cell + STEPS[d])
            self.rim |= first < 0
            go = self.spots["link"][:, d] == WALKS
            to = first + self.spots["layer"][:, d]
            go &= (first >= 0) & (to < last)
            after[go, d] = to[go]
        a, d = np.nonzero(after >= 0)
        self.walks = np.stack([a.astype(np.int32), after[a, d]])
        landing = self.nearest(self.drops["at"], 30.0, 60.0)
        self.landing = np.where(self.drops["state"] == VOID, -1, landing)
        ok = self.landing >= 0
        self.leaps = np.stack([self.drops["spot"][ok], self.landing[ok]]).astype(np.int32)

    def nearest(self, points, dz=60.0, reach=60.0):
        """The spot nearest to each point (in its cell and those around it), or -1."""
        points = np.atleast_2d(points)
        out, best = np.full(len(points), -1, np.int64), np.full(len(points), np.inf)
        cell = np.floor(np.asarray(points, np.float64)[:, :2] / CELL).astype(np.int64)
        r = int(np.ceil(reach / CELL))
        for dx in range(-r, r + 1):
            for dy in range(-r, r + 1):
                first, last = self._cell_start(cell + (dx, dy))
                for layer in range(int((last - first).max(initial=0))):
                    k = first + layer
                    ok = np.flatnonzero((first >= 0) & (k < last))
                    d = self.spots["at"][k[ok]].astype(np.float64) - points[ok]
                    far = np.hypot(d[:, 0], d[:, 1])
                    score = far + np.abs(d[:, 2])
                    good = (np.abs(d[:, 2]) <= dz) & (far <= reach) & (score < best[ok])
                    best[ok[good]], out[ok[good]] = score[good], k[ok[good]]
        return out

    def flood(self, seeds, edges, back=False):
        """Marks of the spots that the edges lead to from the seeds (back: from which they lead there)."""
        seen, seeds = np.zeros(len(self.spots), np.uint8), np.asarray(seeds)
        seen[seeds[seeds >= 0]] = 1
        a, b = _joined(edges)
        library().ww_flood(len(seen), len(a), *((b, a) if back else (a, b)), seen)
        return seen.astype(bool)

    def parts(self, inside, edges):
        """The number of the connected part each marked spot belongs to (-1: not marked), and how many there are."""
        part = np.empty(len(self.spots), np.int32)
        a, b = _joined(edges)
        count = library().ww_parts(len(part), len(a), a, b,
                                   np.ascontiguousarray(inside, np.uint8), part)
        return part, count

    def looked_at(self, points):
        """Whether each point is over a tile of the graph."""
        return self._cell_start(np.floor(np.asarray(points, float)[:, :2] / CELL).astype(np.int64))[0] >= 0

    def escapes(self, points, good, rounds=8):
        """Whether a player who tries - walking, jumping at walls, running jumps in eight directions, again from wherever that
        led - gets from the points to a good spot, out of the tiles, or into swimming water."""
        points = np.asarray(points, float).reshape(-1, 3)
        turn = np.arange(8) * np.pi / 4
        way = np.stack([np.cos(turn), np.sin(turn), 0 * turn], 1) * 250.0
        number, safe, leads = {}, [], []                       # places, 40 cm apart, each tried once; what leads to what

        def places(at):
            """Their numbers, and which of them are new."""
            key, first = [tuple(k) for k in np.round(at / 40.0).astype(int).tolist()], []
            fine = self._safe(at, good)
            for i, k in enumerate(key):
                if k not in number:
                    number[k] = len(number)
                    safe.append(False)
                    if not fine[i]:
                        first.append(i)
                safe[number[k]] |= bool(fine[i])
            return np.array([number[k] for k in key], int), at[first]
        mine, where = places(points)
        for step in range(rounds):
            if not len(where):
                break
            origin, _ = places(where)
            r = self.game.walk(np.repeat(where, 16, 0), (where[:, None, None] + way[None, :, None]).repeat(2, 2).reshape(-1, 3),
                               how=np.tile([JUMP_AT_WALLS, JUMP_FIRST | JUMP_AT_WALLS], 8 * len(where)))
            to, where = places(r.end)
            for i in to[r.state == VOID]:                      # (the void is another rule's)
                safe[i] = True
            leads.append(np.stack([np.repeat(origin, 16), to]))
            a, b = np.concatenate(leads, 1)
            out, open_ = np.array(safe, bool), np.zeros(len(safe), bool)
            for _ in range(step + 1):
                np.logical_or.at(out, a, out[b])
            safe = out.tolist()
            open_[mine[~out[mine]]] = True
            for _ in range(step + 1):                          # (only from where someone is still caught)
                np.logical_or.at(open_, b, open_[a])
            where = where[open_[places(where)[0]]][:4000] if len(where) else where
        return np.array(safe, bool)[mine]

    def _safe(self, points, good):
        k = self.nearest(points, 30.0, 60.0)
        return ((k >= 0) & good[np.maximum(k, 0)]) | ~self.looked_at(points) | (points[:, 2] < -numbers().swim)


def overland(game, start, goal, hop=600.0, most=6000):
    """Whether one can walk from start to goal and back over open country, without jumping: hops over a grid, each walked both
    ways, those nearest to the goal first. Good for some hundred metres; `most` places are looked at."""
    start, goal = np.asarray(start, float), np.asarray(goal, float)
    turn = np.arange(8) * np.pi / 4
    grid = np.round(np.stack([np.cos(turn), np.sin(turn)], 1))
    place, todo = {(0, 0): start}, {(0, 0): np.hypot(*(goal - start)[:2])}
    while todo and len(place) < most:
        best = sorted(todo, key=todo.get)[:12]
        for k in best:
            del todo[k]
        a = np.array([place[k] for k in best])
        near = np.hypot(*(a - goal)[:, :2].T) < 2 * hop
        r = game.walk(a[near], goal, how=STOP_AT_FALL, close=20.0) if near.any() else None
        there = np.flatnonzero((r.state == ARRIVED) & (np.abs(r.end[:, 2] - goal[2]) < 60)) if r else ()
        if len(there):
            home = game.walk(r.end[there], a[near][there], how=STOP_AT_FALL, close=20.0)
            if ((home.state == ARRIVED) & (np.abs(home.end[:, 2] - a[near][there, 2]) < 60)).any():
                return True
        cell = (np.array(best)[:, None] + grid[None]).reshape(-1, 2).astype(int)
        origin = np.repeat(np.arange(len(best)), 8)
        new = np.array([tuple(c) not in place for c in cell.tolist()], bool)
        cell, origin = cell[new], origin[new]
        if not len(cell):
            continue
        out = game.walk(a[origin], np.column_stack([start[:2] + cell * hop, np.zeros(len(cell))]), how=STOP_AT_FALL, close=20.0)
        ok = np.flatnonzero(out.state == ARRIVED)
        home = game.walk(out.end[ok], a[origin[ok]], how=STOP_AT_FALL, close=20.0)
        ok = ok[(home.state == ARRIVED) & (np.abs(home.end[:, 2] - a[origin[ok], 2]) < 60)]
        for i in ok:
            k = tuple(cell[i].tolist())
            if k not in place:
                place[k], todo[k] = out.end[i], np.hypot(*(goal - out.end[i])[:2])
    return False


# --------------------------------------------------------------------------- what is wrong with a world
CHEST = 13.0                               # cm; walker.cpp: Chest
PLANTS = re.compile(r"Bush|Tree|Flower|Fern|VegBed|Hedge")     # one may brush through leaves (a trunk that is solid stops the body itself)


def explore(graph, seeds, links=()):
    """What can be reached from the spots seeds, and from where one gets back to them (or away into open country): two rows of
    marks. links: pairs of spots that hang together by other means than the graph's (a portal; a road outside it)."""
    edges = np.concatenate([graph.walks, graph.leaps, np.asarray(links, np.int32).reshape(-1, 2).T], 1)
    reached = graph.flood(seeds, edges)
    back = graph.flood(np.concatenate([seeds, np.flatnonzero(reached & graph.rim)]), edges, back=True)
    return reached, back


def holes(graph, reached):
    """Where a step ends in a fall out of the world: positions."""
    d = graph.drops[(graph.drops["state"] == VOID) & reached[graph.drops["spot"]]]
    return graph.spots["at"][d["spot"]].astype(float)


def traps(graph, reached, back):
    """Places one gets into and, with every running jump, not out of: (a position, how many spots, or 0: not a spot at all but
    where a fall ends), one for each."""
    at, out = graph.spots["at"].astype(float), []
    part, count = graph.parts(reached & ~back, graph.walks)
    inside = np.flatnonzero(part >= 0)
    free = np.zeros(count, bool)
    np.logical_or.at(free, part[inside], graph.escapes(at[inside], back))
    out += [(*at[part == k].mean(0), (part == k).sum()) for k in np.flatnonzero(~free)]
    d = graph.drops
    ends = d["at"][(d["state"] != VOID) & reached[d["spot"]] & (graph.landing < 0)].astype(float)
    ends = np.unique(np.round(ends[~graph.escapes(ends, back)], -2), axis=0)
    return np.array(out + [(*e, 0) for e in ends], float).reshape(-1, 4)


def invisible(graph, reached, gap):
    """What stops a body although nothing is drawn within gap of it: (item, x, y, z, cm to what is drawn)."""
    game = graph.game
    spot, way = np.nonzero(reached[:, None] & (graph.spots["link"] == UNSEEN))
    goal = np.column_stack([(graph.cell[spot] + STEPS[way] + 0.5) * CELL, np.zeros(len(spot))])
    r = game.walk(graph.spots["at"][spot], goal, how=STOP_AT_FALL)
    held = (r.state == BLOCKED) & (r.stop >= 0)
    end, stop, touched = r.end[held], r.stop[held], r.stop_at[held]
    radius = float(game.body[0])
    low = radius + gap + 5.0                                   # (so high that the floor is no answer)
    near = game.seen[1].closest(end + (0, 0, low), end + (0, 0, 170), reach=400.0, mask=1)
    free = np.where(near.hit, near.distance, 400.0) - radius
    # (what is lower than that is looked for from above, round the place where the body was touched)
    side = np.linspace(-1, 1, 9)
    x, y = (g.ravel() * gap for g in np.meshgrid(side, side))
    disc = np.hypot(x, y) <= gap
    x, y = x[disc], y[disc]
    left = np.flatnonzero(free > gap)
    top = np.column_stack([(touched[left, :1] + x).ravel(), (touched[left, 1:2] + y).ravel(), np.repeat(end[left, 2] + 180.0, len(x))])
    items, scene = game.seen
    r = scene.rays(top, (0, 0, -1), far=174.0, mask=1)
    thing = r.hit & (game.world.mask[items[np.maximum(r.item, 0)]] & island.GROUND == 0)
    free[left[thing.reshape(len(left), -1).any(1)]] = 0.0
    return np.column_stack([stop, end, free])[free > gap]


def ghosts(graph, reached):
    """Firm things that are drawn where the chest of a body is: (item, slot, x, y, z)."""
    game = graph.game
    at = np.concatenate([graph.spots["at"][reached & (graph.spots["flags"] & bit > 0)] + np.array(step) * CELL / 2
                         for bit, step in zip(GHOST, ((0, 0, 0), (1, 0, 0), (0, 1, 0)))]).astype(float)
    item, slot = game.touch(at + (0, 0, 60), at + (0, 0, 140), CHEST)
    plant = np.array([bool(PLANTS.search(i.mesh)) for i in game.world.items] + [True])
    return np.column_stack([item, slot, at])[~plant[item]]


def camera(game, feet, yaw):
    """How far the camera gets from the middle of a body that has just appeared, and what holds it (an item, or -1)."""
    n = numbers()
    a = np.radians(np.broadcast_to(yaw, (len(feet),)))
    forward = np.stack([np.cos(a), np.sin(a), 0 * a], 1)
    middle = np.asarray(feet, float) + (0, 0, n.half)
    head = middle + (0, 0, n.half)

    def covered(p):
        return game.scene.rays(p, (0, 0, 1), far=n.ceiling, mask=island.CAMERA, any_hit=True).hit
    indoors = covered(head) & covered(head - forward * 150.0)
    arm = np.where(indoors, min(n.zoom, n.indoor_zoom), n.zoom)
    end = middle - forward * arm[:, None] + n.socket
    share, item = game.sweep(middle, end, n.probe)
    return share * np.linalg.norm(end - middle, axis=1), item


# --------------------------------------------------------------------------- where the game puts people
@dataclasses.dataclass(frozen=True)
class Mark:
    kind: str                          # start, travel, portal, npc, spawn, anchor (player, npc), interactable
    name: str
    feet: np.ndarray
    yaw: float
    actor: object


def marks(world):
    """Every place where a body is put or has to get to. Actors stand with their centre at their location; a spawn point adds
    its offset (DANpcSpawnPoint), an anchor of a scene is given at the floor or at the centre (floor() tells which)."""
    if not hasattr(world, "of"):
        return []
    n = numbers()
    out = []

    def add(kind, name, p, yaw, actor, up=0.0):
        out.append(Mark(kind, name, np.array(list(p), float) - (0, 0, up), float(yaw), actor))
    for a in world.of("PlayerStart"):
        add("start", a.label, a.location, a.rotation.yaw, a, n.half)
    for a in world.of("DALocationVolume"):
        add("travel", a.props["location_id"], a.props["spawn_location"], a.props["spawn_yaw"], a, n.half)
    for a in world.of("DAInteriorPortal"):
        add("portal", a.props["portal_id"], a.props["target_location"], a.props["target_yaw"], a, n.half)
    for a in world.of("DAStudentNPC"):
        add("npc", a.props.get("display_name") or a.label, a.location, a.rotation.yaw, a, n.half)
    for a in world.of("DANpcSpawnPoint"):
        add("spawn", a.props["spawn_point_id"], a.location, a.rotation.yaw, a, n.half - a.props["spawn_z_offset"])
    for a in world.of("DASceneAnchor"):
        kind = str(a.props.get("kind", "")).split(".")[-1].lower()
        if kind in ("player", "npc"):
            add(f"anchor {kind}", a.props["anchor_id"], a.location, a.rotation.yaw, a)
    for a in world.of("DAInteractable"):
        add("interactable", a.props.get("title") or a.label, a.location, a.rotation.yaw, a)
    return out


# --------------------------------------------------------------------------- made-up worlds
class Stage:
    """A little world of boxes for the tests of the tests: add(lo, hi) and use it like the island."""

    def __init__(self):
        self.boxes, self.mask = [], []

    def add(self, lo, hi, mask=island.SEEN | island.WALK | island.CAMERA | island.TRACE | island.BUILDING):
        lo, hi = np.array(lo, float), np.array(hi, float)
        self.boxes.append([lo, *np.diag(hi - lo)])
        self.mask.append(mask)
        return self

    def ramp(self, at, length, width, degrees):
        """A slope up along x from at."""
        c, s = np.cos(np.radians(degrees)), np.sin(np.radians(degrees))
        self.add((0, 0, 0), (1, 1, 1))
        self.boxes[-1] = [np.array(at) - np.array([-s, 0, c]) * 50.0, np.array([c, 0, s]) * length, np.array([0, width, 0]), np.array([-s, 0, c]) * 50.0]
        return self

    def stairs(self, at, rise, run, count, width=200.0, mask=None):
        """Steps up along x from at."""
        for i in range(count):
            self.add((at[0] + i * run, at[1], at[2] - 50.0), (at[0] + count * run, at[1] + width, at[2] + (i + 1) * rise),
                     *([] if mask is None else [mask]))
        return self

    def done(self):
        corners = np.array([[x, y, z] for x in (0.0, 1.0) for y in (0.0, 1.0) for z in (0.0, 1.0)])
        quads = ((0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3))
        cube = corners[np.array([t for q in quads for t in ((q[0], q[1], q[2]), (q[0], q[2], q[3]))])]
        block = kernel.mesh_block(cube, np.zeros(len(cube), np.uint16), 1)
        self.mask = np.array(self.mask, np.uint32)
        self.mesh_names, self.mesh_of = [("box", False)], np.zeros(len(self.boxes), np.int32)
        self.meshes = SimpleNamespace(block=lambda *_: block)
        self.matrix = np.array(self.boxes, float)
        self.items = [island.Item("box", object(), i, False) for i in range(len(self.boxes))]
        self.slots, self.material_flags, self.firm = [[0]], [0], np.array([True])
        self.scene = kernel.Scene([block], self.mesh_of, self.mask, self.matrix, self.slots, self.material_flags)
        return self


def of_island(world):
    """The island with what the walker wants to know of it besides."""
    if not hasattr(world, "firm"):
        number = {n: i for i, n in enumerate(world.material_names)}
        world.slots = [[number.get(island.palette_key(n, world.materials), -1) for n in world.meshes.info[m]["slots"] or ["None"]]
                       for m, _ in world.mesh_names]
        world.material_flags = [island.material_flags(world.materials[n]) for n in world.material_names]
        soft = (island.SEE_THROUGH - {"glass"}) | {"foliage", "pbr_foliage"}
        world.firm = np.array([world.materials[n]["kind"] not in soft for n in world.material_names])
    return world
