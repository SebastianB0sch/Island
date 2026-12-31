"""What a player's eye meets: many small pictures from many places at once, and what is wrong in them.

    eyes = sight.rooms(world)                                  # a person's eye on both sides of every door ...
    shots = sight.look(world, eyes.point)                      # ... all round (six faces of a cube each)
    gone = sight.vanishing(world, shots)                       # surfaces the engine does not draw from here

shots are flat arrays with one entry per pixel: px (kernel.PIXEL), dir, solid (steradian), eye and view (number of the
picture or of the eye). survey() keeps what the checks need of a big set of pictures until the island changes.
"""

from __future__ import annotations

import copy
import functools
import json
import math
import re
from types import SimpleNamespace

import numpy as np

import engine
import island
import kernel
import render
from kernel import cxx

import derived  # noqa: E402 - Tools/tests, on the path since kernel.py

EYE = 160.0                                                    # cm over the floor, of a person
CUBE = [np.array(engine.axes(r)) for r in ((0, 0, 0), (0, 90, 0), (0, 180, 0), (0, 270, 0), (90, 0, 0), (-90, 0, 0))]


# --------------------------------------------------------------------------- pictures as lists of rays
def directions(axes, fov, size):
    """Unit direction of every pixel of Scene.picture(): (H, W, 3)."""
    w, h = size
    tan = math.tan(math.radians(fov) / 2)
    x, y = (2 * (np.arange(w) + 0.5) / w - 1) * tan, (1 - 2 * (np.arange(h) + 0.5) / h) * tan * h / w
    d = axes[0] + x[None, :, None] * axes[1] + y[:, None, None] * axes[2]
    return d / np.linalg.norm(d, axis=2, keepdims=True)


def shot(world, eye, axes, fov, size, number=0, fight=0.05, sun=None):
    """One picture as flat arrays: px (kernel.PIXEL), dir, solid (steradian of the pixel), and view: the number given."""
    d = directions(axes, fov, size)
    px = world.scene.picture(eye, axes, fov, size, mask=island.SEEN, sun=sun, fight=fight)
    side = 2 * math.tan(math.radians(fov) / 2) / size[0]
    return SimpleNamespace(px=px.ravel(), dir=d.reshape(-1, 3), solid=(side * side * (d @ axes[0]) ** 3).ravel(),
                           view=np.full(px.size, number, np.int32), eye=np.broadcast_to(np.asarray(eye, float), (px.size, 3)))


def join(shots):
    return SimpleNamespace(**{k: np.concatenate([getattr(s, k) for s in shots]) for k in ("px", "dir", "solid", "view", "eye")})


def look(world, points, size=16, fight=0.05, faces=range(6)):
    """All round from every point; view is the point's number."""
    return join([shot(world, p, CUBE[f], 90.0, (size, size), i, fight) for i, p in enumerate(points) for f in faces])


def pick(shots, chosen):
    return SimpleNamespace(**{k: v[chosen] for k, v in vars(shots).items()})


# --------------------------------------------------------------------------- what is drawn
def material_table(world):
    """[mesh number, slot] -> material number, -1: none."""
    if not hasattr(world, "_material_table"):
        number = {n: i for i, n in enumerate(world.material_names)}
        rows = [[number.get(island.palette_key(n, world.materials), -1) for n in world.meshes.info[m]["slots"] or ["None"]]
                for m, _ in world.mesh_names]
        world._material_table = np.full((len(rows), max(map(len, rows))), -1, np.int32)
        for i, r in enumerate(rows):
            world._material_table[i, :len(r)] = r
    return world._material_table


def flags(world, mats):
    """material_flags() of an array of material numbers; none: 0."""
    table = np.array([island.material_flags(world.materials[n]) for n in world.material_names] + [0], np.uint32)
    return table[mats]


def drawn(world, origin, direction, scene=None):
    """Nearest solid surface the engine really draws along each ray, through glass: a one-sided surface is not there from
    behind."""
    return (scene or world.scene).rays(origin, direction, mask=island.SEEN, opaque=True, leave="backs")


def _wide(world, s, degrees=0.12):
    """Which pixels show the same item from behind a little to every side as well (three of four): not the ray that slips
    through the joint of two boards and meets the back of one of them."""
    side = np.cross(s.dir, np.where(np.abs(s.dir[:, 2:]) < 0.9, [[0.0, 0.0, 1.0]], [[1.0, 0.0, 0.0]]))
    side /= np.linalg.norm(side, axis=1)[:, None]
    seen = np.zeros(len(s.px))
    for a in (side, -side, np.cross(s.dir, side), -np.cross(s.dir, side)):
        d = s.dir + a * math.tan(math.radians(degrees))
        hit = world.scene.rays(s.eye, d / np.linalg.norm(d, axis=1)[:, None], mask=island.SEEN, opaque=True)
        seen += (hit.item == s.px["item"]) & hit.back
    return seen >= 3


def vanishing(world, shots, gap=2.0):
    """The pixels whose first surface is seen from behind and therefore missing in the game, with `through`: how far
    behind it the next drawn surface is. Two surfaces in one plane (a box on a floor) hide nothing: left out."""
    s = pick(shots, (shots.px["flags"] & kernel.BEHIND) != 0)
    if len(s.px):
        depth = s.px["depth"].astype(float)
        s.through = drawn(world, s.eye + s.dir * (depth - 0.05)[:, None], s.dir).distance
        s = pick(s, s.through * np.abs((s.px["normal"] * s.dir).sum(1)).clip(0.1) > gap)
        s = pick(s, _wide(world, s))
    else:
        s.through = np.zeros(0)
    return s


def flicker(world, shots):
    """Pixels where two solid surfaces of different material lie in one plane, with pair: both materials' names."""
    s = pick(shots, (shots.px["flags"] & kernel.FIGHTS) != 0)
    # (glass writes no depth: a pane on a board does not flicker, its tint is just drawn over it)
    s = pick(s, flags(world, s.px["second_mat"]) & kernel.TRANSLUCENT == 0)
    # (a ray along the very edge of a strip meets it or not as the last digit goes: a little to the sides it has to flicker as well)
    wide = np.zeros(len(s.px), bool)
    for i, d in enumerate(s.dir):
        side = np.cross(d, (0.0, 0.0, 1.0) if abs(d[2]) < 0.9 else (1.0, 0.0, 0.0))
        side /= np.linalg.norm(side)
        near = world.scene.picture(s.eye[i], np.array([d, side, np.cross(side, d)]), 0.2, (2, 2), mask=island.SEEN, threads=1)
        wide[i] = (near["flags"] & kernel.FIGHTS != 0).sum() >= 3
    s = pick(s, wide)
    names = [*world.material_names, "no material"]
    s.pair = [" / ".join(sorted((names[a], names[b]))) for a, b in zip(s.px["mat"], s.px["second_mat"])]
    return s


def bare(shots):
    """Pixels whose surface has no material of the palette (grey squares in the game)."""
    return pick(shots, (shots.px["depth"] > 0) & (shots.px["mat"] < 0))


def sea_items(world):
    if not hasattr(world, "_sea"):
        world._sea = [i for i, t in enumerate(world.items) if t.mesh.startswith(("SM_Ocean", "SM_SeaFloor"))]
    return world._sea


def void(world, shots, below=0.02):
    """Pixels that look down past the edge of everything, or through a crack of the land at the sea under it."""
    px = shots.px
    out = (px["depth"] == 0) & (shots.dir[:, 2] < -below)
    sea = np.flatnonzero((px["depth"] > 0) & np.isin(px["item"], sea_items(world)))
    if len(sea):
        hit = shots.eye[sea] + shots.dir[sea] * px["depth"][sea, None].astype(float)
        up = world.scene.rays(hit + (0, 0, 1), (0, 0, 1), mask=island.GROUND)
        tile = np.array([t.mesh.startswith("SM_Terrain") for t in (world.items[i] for i in up.item)], bool) if len(up.item) else up.hit
        # (the sea bed under the beach is the land's own slope: only a clear height above the water counts)
        out[sea[up.hit & tile & (up.distance > 100) & (hit[:, 2] > -100)]] = True
    return pick(shots, out)


def leaks(world, point, to_sun, scene=None):
    """Where the sun comes in although something is in its way: the engine draws a one-sided surface into the shadow map only
    if it faces the sun, so a ceiling without a roof over it casts no shadow. Returns the item and the material that should
    have stopped the light at each point (N, 3), else -1."""
    rays = functools.partial((scene or world.scene).rays, point + to_sun * 0.5, to_sun, mask=island.SEEN, opaque=True)
    ceiling, shadow = rays(leave="backs"), rays(leave="fronts", any_hit=True)
    leaking = ceiling.hit & ~shadow.hit
    item = np.where(leaking, ceiling.item, -1)
    mat = material_table(world)[world.mesh_of[item], ceiling.slot]
    leaking &= flags(world, mat) & kernel.FRONT_ONLY == 0      # (an ink hull is no body of its own)
    return np.where(leaking, item, -1), np.where(leaking, mat, -1)


def touching(world, views):
    """closest() of every camera: hit where a surface is so near that the near clipping plane cuts it open."""
    return world.scene.closest([v.eye for v in views], reach=2 * ini_number("NearClipPlane"), mask=island.SEEN)


def outdoors_seen(world, shots):
    """Pixels that see the sky or the land without a pane in between."""
    px = shots.px
    land = (px["depth"] > 0) & (world.mask[px["item"]] & (island.GROUND | island.WATER) != 0) & (px["second"] > 5)
    return pick(shots, (px["glass"] == 1) & ((px["depth"] == 0) | land))


# --------------------------------------------------------------------------- where people stand
def rooms(world):
    """A person's eye on both sides of every door, up to 3.5 m into the room, and in the middle of every interior cell:
    point (N, 3), name (the door it belongs to)."""
    base, way, name = [], [], []
    for d in world.of("DADoor"):
        side = render.camera(d.rotation.yaw)[1]
        for s in (1, -1):
            base.append(np.array(list(d.location)) + side * s * 60 + (0, 0, EYE))
            way.append(side * s)
            name.append(d.label)
    base, way = np.array(base), np.array(way)
    # (a chair or a rail stops a person as well as a wall: the clear way counts at three heights)
    clear = np.min([world.scene.rays(base + (0, 0, h), way, far=450.0, mask=island.SEEN | island.WALK).distance for h in (-120, -60, 0)], 0)
    point = base + way * np.clip(clear - 60, 0, 290)[:, None]
    down = world.scene.rays(point, (0, 0, -1), mask=island.WALK).distance
    point[:, 2] += np.where(np.isfinite(down), np.clip(EYE - down, -100, 100), 0)
    cells = json.loads((engine.PROJECT / "Content" / "Data" / "World" / "interiors.json").read_text(encoding="utf-8"))["cells"]
    for c in cells:
        x, y, z = c["origin_ue"]
        point = np.vstack([point, [(x, y, z + EYE), (*c["arrival_ue"][:2], z + EYE)]])
        name += ["cell " + c["id"]] * 2
    order = np.lexsort(np.round(point / 10 + 0.137).T)         # (by place, not as layout.json happens to list the doors)
    return SimpleNamespace(point=point[order], name=[name[i] for i in order])


def roads(world, step=2500.0):
    """A person's eye every step cm of every road: found by looking down on the road meshes."""
    pts = []
    for i in np.flatnonzero(world.mask & island.GROUND):
        if world.meshes.entry[world.items[i].mesh]["folder"].split("/")[0] != "Roads":
            continue
        lo, hi = world.scene.bounds[i]
        x, y = np.meshgrid(np.arange(lo[0], hi[0], step / 8), np.arange(lo[1], hi[1], step / 8))
        p = np.stack([x.ravel(), y.ravel(), np.full(x.size, hi[2] + 1000.0)], 1)
        r = world.scene.rays(p, (0, 0, -1), mask=island.GROUND)
        p = r.point[r.item == i]
        keep = []
        for q in p:                                            # (thinned to one per step)
            if all(np.abs(q - k).max() > step for k in keep[-60:]):
                keep.append(q)
        pts += keep
    return SimpleNamespace(point=np.array(pts) + (0, 0, EYE), name=["road"] * len(pts))


def roofed(world, points, height=1200.0):
    """Which points have a building's ceiling over them: three of five rays, as one alone may slip through the ridge of a roof."""
    votes = np.zeros(len(points), int)
    for x, y in ((0.4, 0.3), (9.4, 5.3), (-5.6, 9.3), (-9.6, -5.3), (5.4, -9.3)):
        up = world.scene.rays(np.asarray(points, float) + (x, y, 0), (0, 0, 1), far=height, mask=island.SEEN)
        votes += up.hit & (world.mask[up.item] & island.BUILDING != 0)
    return votes >= 3


@functools.lru_cache(maxsize=None)
def ini_number(name, file="DefaultEngine.ini"):
    """A number of the project's Config."""
    m = re.search(rf"^{re.escape(name)}=([-\d.]+)", (engine.PROJECT / "Config" / file).read_text(encoding="utf-8"), re.M)
    if not m:
        raise LookupError(f"{name} is not in {file}")
    return float(m.group(1))


# --------------------------------------------------------------------------- kept pictures
def _state(world):
    """Everything a picture depends on, as one hash."""
    if not hasattr(world, "_state"):
        here = island.HERE
        world._state = cxx.digest(*[here / f for f in ("kernel.cpp", "kernel_mesh.h", "kernel.py", "fbx.py", "island.py", "sight.py", "render.py", "golden.py")],
                                  world.mask.tobytes(), world.mesh_of.tobytes(), world.matrix.tobytes(), repr(world.mesh_names),
                                  repr(sorted(world.meshes.keys.items())), repr(world.materials))
    return world._state


def survey(world, name, points, size=14, every=7):
    """look() from many points, reduced to what the checks of rooms and roads use:
    odd: the pixels with a flag or without a material; void; open: steradian of unglazed outdoors per point;
    lit: every few pixels a surface point (point, normal, view) for leaks()."""
    def make():
        odd, voids, lit, open_ = [], [], [], np.zeros(len(points))
        for i, p in enumerate(points):
            s = look(world, [p], size)
            s.view[:] = i
            px = s.px
            odd.append(pick(s, (px["flags"] & (kernel.BEHIND | kernel.FIGHTS) != 0) | (px["depth"] > 0) & (px["mat"] < 0)))
            sea = (px["depth"] > 0) & np.isin(px["item"], sea_items(world))
            voids.append(pick(s, np.flatnonzero((px["depth"] == 0) & (s.dir[:, 2] < 0) | sea)))
            open_[i] = outdoors_seen(world, s).solid.sum()
            lit.append(pick(s, np.flatnonzero((px["depth"] > 0) & (px["flags"] & kernel.BEHIND == 0))[i % every::every]))
        lit = join(lit)
        return {"odd": join(odd), "void": join(voids), "open": open_,
                "lit": SimpleNamespace(point=lit.eye + lit.dir * lit.px["depth"][:, None].astype(float), view=lit.view,
                                       normal=lit.px["normal"].astype(float))}
    return derived.kept("survey-" + name, [_state(world), np.asarray(points).tobytes(), size, every], make)


# --------------------------------------------------------------------------- grouping what was found
def groups(world, shots, key):
    """{key(i): (steradian in all pictures together, number of the picture that shows most of it, its direction there)}."""
    found = {}
    for i in range(len(shots.px)):
        found.setdefault(key(i), []).append(i)
    out = {}
    for k, rows in found.items():
        rows = np.array(rows)
        per = np.bincount(shots.view[rows], weights=shots.solid[rows])
        best = int(per.argmax())
        d = (shots.dir[rows] * shots.solid[rows, None])[shots.view[rows] == best].sum(0)
        out[k] = (float(per.sum()), best, d / max(np.linalg.norm(d), 1e-9))
    return out


def surface(world, shots):
    """key for groups(): "mesh, material"."""
    names = [*world.material_names, "none"]
    return lambda i: f"{world.items[shots.px['item'][i]].mesh}, {names[shots.px['mat'][i]]}"


# --------------------------------------------------------------------------- a piece of the island, changed (for planted faults)
def piece(world, centre, radius, drop=(), shift=None, turn=None):
    """A copy of the island around a point: only items whose box comes within radius. drop: mesh names left out; shift:
    {mesh: (dx, dy, dz)}; turn: {mesh: degrees about the vertical through its own origin}."""
    lo, hi = world.scene.bounds[:, 0], world.scene.bounds[:, 1]
    near = np.linalg.norm(np.clip(centre, lo, hi) - centre, axis=1) <= radius
    chosen = np.array([i for i in np.flatnonzero(near) if world.items[i].mesh not in drop])
    out = copy.copy(world)
    for a in ("_sea", "_state"):
        out.__dict__.pop(a, None)
    out.matrix = world.matrix.copy()
    for i in chosen:
        mesh = world.items[i].mesh
        if shift and mesh in shift:
            out.matrix[i, 0] += shift[mesh]
        if turn and mesh in turn:
            out.matrix[i, 1:] = out.matrix[i, 1:] @ np.array(engine.axes((0.0, turn[mesh], 0.0)))
    out.scene = out._scene(chosen)
    out.items, out.mask, out.mesh_of, out.matrix = [world.items[i] for i in chosen], world.mask[chosen], world.mesh_of[chosen], out.matrix[chosen]
    return out
