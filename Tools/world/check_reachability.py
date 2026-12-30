#!/usr/bin/env python3
"""Walk-in reachability audit: can the player capsule reach every interior, storey, door and mark?

Python + numpy, with a C++ kernel where a compiler is found (no Blender, no Unreal).  It reads what the editor build
imports:

  * SourceAssets/Data/layout.json + assets.json   placements, collision flags, doors, NPCs, zones
    with SourceAssets/Data/dressing.json merged in  (duel_academy/dressing.py, as the editor build does)
  * SourceAssets/Meshes/**/*.fbx                   the exported collision geometry itself
        - location / terrain / road meshes: every triangle (Unreal uses complex-as-simple for them)
        - furniture blocker meshes (hidden, collision only)
        - prop instances: their UCX_ hulls (simple collision); props without a hull do not collide.
          A hull is a solid convex body in Unreal, so floors inside one (under a container) do not count
        - *_NoCol meshes, water and door leaves (pawns ignore them) are left out
  * Content/Data/World/*.json                      portal cells, portals, anchors, spawns

For every location (and every portal cell) the collision triangles are rasterised into a voxel field
(see navgrid.py) and flooded from the outdoor arrival point with the *largest* character envelope
(ADAStudentCharacter: capsule radius 38 cm, 184 cm tall, MaxStepHeight 45 cm, walkable floor 46 deg;
the capsule does not scale with the avatar's BodyScale, so the envelope is the same for every cast
member).  Checked per location:

  doors      both sides of every automatic door are reachable; the opening measured on the collision
             mesh (exact ray casts) is wide and tall enough for the capsule
  storeys    every indoor floor level; an enclosed, walkable space of a building that the flood does not
             reach is an unreachable room (FAIL unless listed in reachability_accept.json)
  marks      NPC markers and their wander points, fast-travel arrivals, interactables, story anchors,
             schedule spawns and portal triggers stand on reachable floor

A location without collision geometry of its own (the lake) has no doors or storeys; its marks are checked on the
open terrain round them.

    python Tools/world/check_reachability.py                # everything
    python Tools/world/check_reachability.py slifer ra      # selected locations / cells
    python Tools/world/check_reachability.py --cell 0.05    # finer grid (slower)
    python Tools/world/check_reachability.py --json out.json

Exit code 0 when everything passes, 1 on any failure, 2 on bad input.

Limits: voxel resolution (see navgrid.py: passages between about 2r - 2 cells and 2r wide are decided
by grid alignment; doors are measured exactly instead); stairs are walked as geometry (step rise against
MaxStepHeight per 10 cm column), not with Unreal's step-up sweep; triangle meshes are treated as
two-sided obstacles; moving things (door leaves, floating boats) are ignored; Fab replacement props the
editor may swap in are not in the repository and are not checked.  It does not replace a navmesh bake or
a play-through.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(1, str(Path(__file__).resolve().parents[2] / "DuelAcademyIsland" / "Content" / "Python"))

import fbx_lite  # noqa: E402
import native  # noqa: E402
import navgrid  # noqa: E402
from duel_academy import dressing  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "DuelAcademyIsland" / "SourceAssets"
WORLD = ROOT / "DuelAcademyIsland" / "Content" / "Data" / "World"
ACCEPT = Path(__file__).resolve().parent / "reachability_accept.json"

# ADAStudentCharacter (DAStudentCharacter.cpp) - the larger of the two capsules; ADAStudentNPC is 36 x 92.
PLAYER = navgrid.Agent(radius=0.38, height=1.84, step=0.45, slope=46.0)
NPC_RADIUS = 0.36
DOOR_MARGIN = 0.02            # clear width / height a door must leave beyond the capsule (m)
OUTDOOR_GROUPS = {"terrain", "roads", "water", "paths"}
MARGIN = 4.0                  # metres of surroundings kept round a location
OPEN_MARGIN = 15.0            # ... and round the marks of one without buildings (the lake): room for the way round
OPEN_HEIGHT = 30.0            # ... and above / below them: the ground between two marks may dip and climb
MIN_ROOM_AREA = 4.0           # m2 of standable floor before an unreached space counts as a room (2 x 2 m)
MIN_ROOM_WIDTH = 0.5          # m: mean width of the capsule-centre area (area / longest side); under it: a strip
ROOM_WALLED = 0.7             # ... and this share of its rim must be wall (the rest: drops) to be a room
STOREY_BAND = 1.2             # floors closer than this in height are one storey
MIN_STOREY_AREA = 6.0         # m2 of level floor at one height before it is listed as a storey
NPC_Z = 0.95                  # layout.json NPC markers / wander points are this far above the feet (layout.py)
ARRIVAL_Z = 1.0               # ... and fast-travel arrival points this far
NPC_TALK = 2.4                # ADAStudentNPC::GetInteractRadius is 260 cm: the player must get this close
SEAT_REACH = 1.5              # "player" anchors in the portal cells are where a scene seats / stands the player
                              # (the exam desk): room for the capsule there, and walkable floor this close


# --------------------------------------------------------------------------- coordinates
def from_ue(p):
    """UE centimetres (Y south) -> pipeline metres (Y north)."""
    return np.array([p[0] / 100.0, -p[1] / 100.0, p[2] / 100.0])


def to_ue(p):
    return [round(float(p[0]) * 100.0, 1), round(-float(p[1]) * 100.0, 1), round(float(p[2]) * 100.0, 1)]


rot_z = navgrid.rot_z


# --------------------------------------------------------------------------- world model
class World:
    def __init__(self, src=SRC, world=WORLD, dressed=True):
        """dressed: with the overlay of Tools/dress_island.py (which itself places it on the bare layout)."""
        self.src = Path(src)
        self.layout = json.loads((self.src / "Data" / "layout.json").read_text(encoding="utf-8"))
        self.assets = {a["name"]: a for a in json.loads((self.src / "Data" / "assets.json").read_text(encoding="utf-8"))}
        if dressed:
            self.layout = dressing.merge(self.layout, dressing.load(self.src / "Data"), self.assets)
        self.world = {}
        for name in ("interiors", "portals", "anchors", "spawns"):
            path = Path(world) / f"{name}.json"
            self.world[name] = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
        self._mesh = {}
        self.statics = []
        for e in self.layout["static"]:
            if e.get("collision") == "none" or e.get("group") == "water":
                continue
            entry = self.assets.get(e["mesh"])
            if entry is None or entry.get("collision") == "none":
                continue
            if e.get("group") in OUTDOOR_GROUPS:
                cls = navgrid.SRC_TERRAIN
            elif e.get("hidden"):
                cls = navgrid.SRC_PROP
            else:
                cls = navgrid.SRC_BUILDING
            self.statics.append(dict(e, cls=cls, pos=from_ue(e["loc"]), yaw_b=-float(e["yaw"]), bounds=None))
        self.props = []
        for name, g in self.layout["instances"].items():
            mesh = g.get("mesh", name)
            if not g.get("collision") or mesh not in self.assets or g.get("rot"):
                continue
            # [x, y, z, yaw, scale(, pitch, roll)]: a boulder's lean into its slope is ignored here
            items = np.asarray([it[:5] for it in g["items"]], np.float64).reshape(-1, 5)
            if len(items):
                self.props.append((mesh, items))

    def _parts(self, name, hulls):
        """Triangles of the UCX_ hulls of a mesh asset, or of everything else in it, object by object."""
        parts = fbx_lite.read_meshes(self.src / self.assets[name]["file"], lambda n: n.startswith("UCX_") == hulls)
        return [v[t] for _, v, t in parts if len(t)]

    def mesh(self, name, hulls=False):
        """Collision triangles (T, 3, 3) of a mesh asset in its local frame (metres)."""
        key = (name, hulls)
        if key not in self._mesh:
            tris = self._parts(name, hulls)
            if hulls:
                self.__dict__.setdefault("_hull_tris", {})[name] = tris          # hull_parts wants them apart
            self._mesh[key] = np.concatenate(tris) if tris else np.zeros((0, 3, 3))
        return self._mesh[key]

    def load(self, pool):
        """Read every mesh the audit needs, in the threads of pool."""
        jobs = [pool.submit(self.mesh, m) for m in dict.fromkeys(e["mesh"] for e in self.statics)]
        jobs += [pool.submit(self.hull_parts, m) for m in dict.fromkeys(m for m, _ in self.props)]
        for job in jobs:
            job.result()

    def hull_parts(self, name):
        """The UCX_ hulls of a mesh asset as hull_planes() of each part (local frame, convex parts only)."""
        cache = self.__dict__.setdefault("_hulls", {})
        if name not in cache:
            self.mesh(name, hulls=True)
            cache[name] = [h for h in map(hull_planes, self._hull_tris[name]) if h is not None]
        return cache[name]

    def buried_floors(self, field, origin):
        """Floors of the field inside a prop's collision hull.  Unreal makes every UCX_ hull one solid convex
        body, but the field only sees its faces: the floor under a tall hull (the warehouse floor under a
        shipping container) would read as a closed room walled by the hull's sides.  Hulls lower than the
        capsule are skipped - the floor under them has the hull top as a too-low ceiling anyway."""
        out = np.zeros(field.n, bool)
        if field.n == 0:
            return out
        cs, nx = field.cs, field.nx
        for mesh, items in self.props:
            parts = [h for h in self.hull_parts(mesh) if h[3][2] - h[2][2] > 0.5]
            if not parts:
                continue
            ext = max(float(np.abs(np.concatenate([h[2], h[3]])).max()) for h in parts)
            if isinstance(field, navgrid.NativeField):
                field.bury(parts, ext, items, origin, out)
                continue
            for (ux, uy, uz, yaw, sc) in items:
                use = [h for h in parts if (h[3][2] - h[2][2]) * sc >= PLAYER.height]
                if not use:
                    continue
                pos = from_ue((ux, uy, uz)) - origin
                rr = ext * sc
                i0, i1 = max(int((pos[0] - rr) / cs), 0), min(int((pos[0] + rr) / cs) + 1, nx)
                j0, j1 = max(int((pos[1] - rr) / cs), 0), min(int((pos[1] + rr) / cs) + 1, field.ny)
                if i0 >= i1 or j0 >= j1:
                    continue
                rows = np.arange(j0, j1) * nx
                a = np.searchsorted(field.fcol, rows + i0, side="left")
                b = np.searchsorted(field.fcol, rows + i1, side="left")
                sel = np.concatenate([np.arange(p, q) for p, q in zip(a, b)]) if (b > a).any() else []
                if len(sel) == 0:
                    continue
                p = np.stack([(field.fi[sel] + 0.5) * cs, (field.fj[sel] + 0.5) * cs, field.fz[sel] + 0.05], 1)
                q = rot_z(p - pos, yaw) / sc
                for nrm, d, _, _ in use:
                    out[sel[np.all(q @ nrm.T - d < -1e-3, axis=1)]] = True
        return out

    def static_tris(self, e):
        t = self.mesh(e["mesh"])
        return rot_z(t, e["yaw_b"]) + e["pos"]

    def static_bounds(self, e):
        if e["bounds"] is None:
            t = self.mesh(e["mesh"])
            e["bounds"] = navgrid.placed_bounds(t, e["yaw_b"], e["pos"]) if len(t) else (e["pos"], e["pos"])
        return e["bounds"]

    def soup(self, lo, hi):
        """Everything that collides inside the box lo .. hi (pipeline metres), as a navgrid.Soup."""
        soup = navgrid.soup(lo, hi)
        for e in self.statics:
            mn, mx = self.static_bounds(e)
            if np.any(mx < lo) or np.any(mn > hi):
                continue
            soup.add(self.mesh(e["mesh"]), e["yaw_b"], e["pos"], e["cls"], e["mesh"])
        for mesh, items in self.props:
            hull = self.mesh(mesh, hulls=True)
            if len(hull) == 0:
                continue                                   # no UCX hull: the prop does not collide in Unreal
            reach = float(np.abs(hull).max()) * float(items[:, 4].max()) * 1.5
            x, y = items[:, 0] / 100.0, -items[:, 1] / 100.0
            near = (x > lo[0] - reach) & (x < hi[0] + reach) & (y > lo[1] - reach) & (y < hi[1] + reach)
            soup.add_props(hull, items[near], navgrid.SRC_PROP, mesh)
        return soup.finish()

    def gather(self, lo, hi):
        """Collision triangles, source classes, mesh numbers and mesh names inside the box lo .. hi."""
        soup = self.soup(lo, hi)
        return soup.tris, soup.cls, soup.ids, soup.names


def hull_planes(tris):
    """(outward unit normals (F, 3), offsets (F,), lo, hi) of the convex body the triangles (T, 3, 3) bound -
    a point p is inside when normals @ p - offsets < 0 for every face - or None when they do not bound a
    convex body (a hull that is not convex is not trusted to be solid)."""
    v = tris.reshape(-1, 3)
    nrm = np.cross(tris[:, 1] - tris[:, 0], tris[:, 2] - tris[:, 0])
    ln = np.linalg.norm(nrm, axis=1)
    ok = ln > 1e-12
    if ok.sum() < 4:
        return None
    nrm, t0 = nrm[ok] / ln[ok, None], tris[ok, 0]
    d = np.einsum("ij,ij->i", nrm, t0)
    flip = nrm @ v.mean(0) - d > 0                    # orient every face away from the centroid
    nrm[flip] *= -1.0
    d[flip] *= -1.0
    tol = 1e-4 * max(float(np.ptp(v, axis=0).max()), 1.0)
    if (v @ nrm.T - d).max() > tol or (nrm @ v.mean(0) - d).max() > -tol:
        return None
    return nrm, d, v.min(0), v.max(0)


# --------------------------------------------------------------------------- exact door measurement
def ray_hits(orig, direction, tris, tmax):
    """Nearest hit distance of one ray against triangles (Moller-Trumbore, two-sided); tmax when clear."""
    if len(tris) == 0:
        return tmax
    lib = native.load()
    if lib is not None:
        orig, direction, tris = (np.ascontiguousarray(a, np.float64) for a in (orig, direction, tris))
        return lib.ray_hit(orig.ctypes.data, direction.ctypes.data, tris.ctypes.data, len(tris), tmax)
    v0, e1, e2 = tris[:, 0], tris[:, 1] - tris[:, 0], tris[:, 2] - tris[:, 0]
    p = np.cross(direction, e2)
    det = np.einsum("ij,ij->i", e1, p)
    ok = np.abs(det) > 1e-12
    inv = np.where(ok, 1.0 / np.where(ok, det, 1.0), 0.0)
    s = orig - v0
    u = np.einsum("ij,ij->i", s, p) * inv
    q = np.cross(s, e1)
    v = (q @ direction) * inv
    t = np.einsum("ij,ij->i", e2, q) * inv
    hit = ok & (u >= -1e-9) & (v >= -1e-9) & (u + v <= 1 + 1e-9) & (t > 1e-6) & (t < tmax)
    return float(t[hit].min()) if hit.any() else tmax


def measure_door(pos, yaw_b, width, height, tris):
    """(clear width, clear height) of the opening in the collision mesh at a door socket: the narrowest /
    lowest of a fan of rays through the wall plane (and 6 cm either side of it)."""
    c, s = math.cos(math.radians(yaw_b)), math.sin(math.radians(yaw_b))
    along = np.array([c, s, 0.0])
    normal = np.array([-s, c, 0.0])
    near = tris[np.all(np.abs(tris.mean(1) - (pos + [0, 0, height / 2])) < [width + 3, width + 3, height + 3], axis=1)]
    w = None
    for off in (-0.06, 0.0, 0.06):
        for h in (0.5, 0.9, 1.3, 1.7):
            if h >= height:
                continue
            o = pos + normal * off + np.array([0, 0, h])
            d = ray_hits(o, along, near, width) + ray_hits(o, -along, near, width)
            w = d if w is None else min(w, d)
    hgt = None
    for off in (-0.06, 0.0, 0.06):
        for a in (-0.25, 0.0, 0.25):
            o = pos + normal * off + along * (a * width) + np.array([0, 0, 0.3])
            d = 0.3 + ray_hits(o, np.array([0, 0, 1.0]), near, height + 3.0)
            hgt = d if hgt is None else min(hgt, d)
    return w, hgt


# --------------------------------------------------------------------------- one region
class Region:
    def __init__(self, world, name, lo, hi, cell, log):
        self.world, self.name, self.cell, self.log = world, name, cell, log
        lo = np.asarray(lo, np.float64)
        hi = np.asarray(hi, np.float64)
        self.soup = world.soup(lo, hi)
        self.tris, self.tri_cls = self.soup.tris, self.soup.cls
        zmin = float(self.tris[:, :, 2].min()) if len(self.tris) else float(lo[2])
        self.origin = np.array([lo[0], lo[1], min(zmin, lo[2]) - 1.0])
        self.field = navgrid.build_field(self.tris, self.tri_cls, self.origin, hi - self.origin, cell, PLAYER)
        self.buried = world.buried_floors(self.field, self.origin)       # inside a solid prop hull
        self.field.stand &= ~self.buried
        self.reached = np.zeros(self.field.n, bool)
        self._loose = None
        self._npc_stand = None

    @property
    def npc_stand(self):
        """Floors where an ADAStudentNPC (capsule radius 36 cm, 2 cm less than the player) can stand."""
        if self._npc_stand is None:
            self._npc_stand = self.field.stand_mask(NPC_RADIUS) & ~self.buried
        return self._npc_stand

    @property
    def loose(self):
        """Floors where a much thinner body still fits."""
        if self._loose is None:
            self._loose = self.field.stand_mask(LOOSE_RADIUS)
        return self._loose

    def local(self, p):
        return np.asarray(p, np.float64) - self.origin

    def snap(self, p, reach=0.5, dz=0.6, standable=True, stand=None):
        q = self.local(p)
        return self.field.snap(q[0], q[1], q[2], reach, dz, standable, stand)

    def seed(self, p, reach=3.0):
        i = self.snap(p, reach=reach, dz=1.5)
        if i >= 0:
            self.reached |= self.field.flood([i])
        return i

    def status(self, p, reach=0.5, dz=0.6):
        """None when a standable, reached floor lies within reach of p, else why not."""
        i = self.snap(p, reach, dz)
        if i >= 0 and self.reached[i]:
            return None
        # any reached floor nearby?  (snap returns the nearest only)
        q = self.local(p)
        f = self.field
        near = f.window(q[0], q[1], q[2], (reach + f.cs) ** 2, dz)
        if self.reached[near].any():
            return None
        if f.stand[near].any():
            return "floor not connected to the entrance"
        if len(near):
            return "no room for the capsule (wall / furniture / low ceiling within its radius)"
        return "no floor"


def check_mark(reg, p, reach=0.5, dz=0.6, talk=0.0):
    """None when the mark at feet position p is fine.  talk > 0: an NPC *stands* there - with its own
    capsule (36 cm, ADAStudentNPC) - and the player only has to get within `talk` metres (NPCs behind a
    counter); otherwise the player walks to it."""
    if talk <= 0.0:
        return reg.status(p, reach, dz)
    if reg.snap(p, reach, dz, stand=reg.npc_stand) < 0:
        return reg.status(p, reach, dz) if reg.snap(p, reach, dz, standable=False) < 0 else \
            "no room for the NPC capsule (wall / furniture / low ceiling within its radius)"
    if reg.status(p, talk, 1.5):
        return f"cannot be approached: no reachable floor within {talk:.1f} m"
    return None


LOOSE_RADIUS = 0.20           # "a 40 cm wide body": what still connects with this is a pinch, not a wall
LOOSE_STEP = 1.0              # ... and with steps up to this high: a ledge / missing step
FINE_CELL = 0.025             # grid used to re-test narrow spots (decides to about +-2.5 cm)
FINE_PAD = 0.9                # metres of surroundings kept round a narrow spot
FINE_MAX_AREA = 150.0         # m2: larger detours are not re-tested (they are not "a narrow spot")


def obstacles(reg, p, radius=0.5):
    """What reaches into the body band round the feet position p: [(mesh, bbox min, bbox max)]."""
    lo = np.array([p[0] - radius, p[1] - radius, p[2] + PLAYER.step])
    hi = np.array([p[0] + radius, p[1] + radius, p[2] + PLAYER.height])
    hit = reg.soup.select(lo, hi)
    mn, mx, mesh = reg.tris[hit].min(1), reg.tris[hit].max(1), reg.soup.ids[hit]
    out = []
    for m in np.unique(mesh):
        sel = mesh == m
        out.append((reg.soup.names[m], np.maximum(mn[sel].min(0), lo - 0.5), np.minimum(mx[sel].max(0), hi + 0.5)))
    return out


def find_bridges(reg, kinds=("narrow", "step")):
    """Standable sheets the strict flood did not reach although a relaxed envelope gets there.  One dict
    per sheet: kind ("narrow": a thinner body walks there, "step": it also needs a higher step), near /
    far (floor index where the relaxed route leaves the reached area / enters the sheet), path (floor
    indices of that route), bad (the route's floors the real capsule cannot use), area (m2)."""
    f = reg.field
    out = []
    if f.n == 0 or not reg.reached.any():
        return out
    seen = reg.reached.copy()
    for kind in kinds:
        relaxed = f.relaxed(seen, reg.loose, LOOSE_STEP if kind == "step" else None)
        sizes = relaxed.count * f.cs * f.cs
        for k in np.argsort(-sizes):
            if sizes[k] < 0.3:
                break
            path = relaxed.route(relaxed.first[k])               # from the sheet back to the reached area
            z = f.take(path)[2]
            dz = np.abs(z[:-1] - z[1:])
            path, near = path[:-1], int(path[-1])
            wrong = ~f.stand[path] | (dz > PLAYER.step + 1e-3)
            if not wrong.any():
                continue
            out.append(dict(kind=kind, near=near, far=int(relaxed.first[k]), path=path, bad=path[wrong],
                            rise=float(dz[wrong].max()), area=float(sizes[k]), depth=int(relaxed.depth[k])))
    return out


def cell_pos(reg, i):
    """Position of a floor, or (n, 3) of a list of floors."""
    f = reg.field
    fi, fj, fz = f.take(np.atleast_1d(i))
    p = np.stack([(fi + 0.5) * f.cs, (fj + 0.5) * f.cs, fz], 1) + reg.origin
    return p if np.ndim(i) else p[0]


def refine(reg, max_rounds=8):
    """Re-test every narrow spot on a fine grid: the coarse grid cannot tell an 80 cm passage from a
    70 cm one (see navgrid.py), a FINE_CELL grid over just the spot can.  Where the capsule gets through
    on the fine grid the flood continues behind it.  Returns the number of spots that were opened."""
    f = reg.field
    opened = 0
    dead = set()
    for _ in range(max_rounds):
        todo = [b for b in find_bridges(reg, ("narrow",)) if (b["near"], b["far"]) not in dead]
        if not todo:
            break
        progress = False
        for b in sorted(todo, key=lambda b: b["depth"]):
            if reg.reached[b["far"]]:
                continue
            if not reg.reached[b["near"]]:
                continue
            pts = cell_pos(reg, np.concatenate((b["path"], [b["near"], b["far"]])))
            lo = pts.min(0) - [FINE_PAD, FINE_PAD, 0.6]
            hi = pts.max(0) + [FINE_PAD, FINE_PAD, PLAYER.height + 0.6]
            ok = False
            if (hi[0] - lo[0]) * (hi[1] - lo[1]) <= FINE_MAX_AREA:
                sel = reg.soup.select(lo, hi)
                fine = navgrid.build_field(reg.tris[sel], reg.tri_cls[sel], lo, hi - lo, FINE_CELL, PLAYER)
                pa, pb = cell_pos(reg, b["near"]) - lo, cell_pos(reg, b["far"]) - lo
                ia = fine.snap(pa[0], pa[1], pa[2], reach=0.2, dz=0.25)
                ib = fine.snap(pb[0], pb[1], pb[2], reach=0.2, dz=0.25)
                ok = ia >= 0 and ib >= 0 and bool(fine.flood([ia])[ib])
            if ok:
                f.flood([b["far"]], seen=reg.reached)       # what is reached already leads nowhere new
                opened += 1
                progress = True
            else:
                dead.add((b["near"], b["far"]))
        if not progress:
            break
    return opened


def storeys(field, mask):
    """[(z, area m2)] level floors among the masked ones: heights that carry at least MIN_STOREY_AREA."""
    if not mask.any():
        return []
    zq = np.round(field.take(np.flatnonzero(mask))[2] / 0.1).astype(np.int64)
    base = int(zq.min())
    hist = np.bincount(zq - base) * field.cs * field.cs
    out = []
    for k in np.flatnonzero(hist >= MIN_STOREY_AREA):
        z = (k + base) * 0.1
        if out and z - out[-1][0] < STOREY_BAND:
            if hist[k] > out[-1][1]:
                out[-1] = (z, float(hist[k]) + 0.0)
            continue
        out.append((z, float(hist[k])))
    return out


def location_groups(world):
    """Every location to audit: the groups with collision geometry, then the zones without any (the lake is
    lily pads and water: its marks stand on the open terrain)."""
    groups = [e.get("group") for e in world.statics]
    groups += [z["id"] for z in world.layout["zones"] if not z.get("parent")]
    return [g for g in dict.fromkeys(groups) if g and g not in OUTDOOR_GROUPS and g != "interiors"]


def mark_positions(world, group):
    """Pipeline positions of the marks of a location: arrivals, NPCs with their walks, interactables, anchors and
    portal entrances."""
    zones = [z for z in world.layout["zones"] if group in (z["id"], z.get("parent"))]
    npcs = [n for n in world.layout["npcs"] if n.get("group") == group]
    out = [z["spawn"]["loc"] for z in zones]
    out += [p for n in npcs for p in [n["loc"]] + (n.get("points") or [])]
    out += [i["loc"] for i in world.layout["interacts"] if i.get("group") == group]
    out += [a["position_ue"] for a in world.world["anchors"].get("anchors", [])
            if a.get("zone_id") == group and not a.get("interior_id") and a.get("kind") not in ("camera", "prop")]
    out += [p["location_ue"] for p in world.world["portals"].get("portals", [])
            if p.get("zone_id") == group and p.get("role") == "entrance"]
    return np.array([from_ue(p) for p in out])


def location_box(world, group):
    """(lo, hi, spawn, local frame) of the region to audit round a location, or None when nothing says where it is."""
    statics = [e for e in world.statics if e.get("group") == group]
    zone = next((z for z in world.layout["zones"] if z["id"] == group), None)
    if statics:
        origin_e = statics[0]
        lo = np.min([world.static_bounds(e)[0] for e in statics], axis=0) - MARGIN
        hi = np.max([world.static_bounds(e)[1] for e in statics], axis=0) + MARGIN
    elif zone:
        origin_e = dict(pos=from_ue(zone["center"]), yaw_b=-float(zone.get("yaw", 0.0)))
        marks = mark_positions(world, group)
        lo = marks.min(0) - [OPEN_MARGIN, OPEN_MARGIN, OPEN_HEIGHT]
        hi = marks.max(0) + [OPEN_MARGIN, OPEN_MARGIN, OPEN_HEIGHT]
    else:
        return None
    spawn = from_ue(zone["spawn"]["loc"]) if zone else None
    if spawn is not None:
        lo[:2] = np.minimum(lo[:2], spawn[:2] - MARGIN)
        hi[:2] = np.maximum(hi[:2], spawn[:2] + MARGIN)
    return lo, hi, spawn, origin_e


def audit_location(world, group, cell, log, accept):
    box = location_box(world, group)
    if box is None:
        return None
    lo, hi, spawn, origin_e = box
    t0 = time.time()
    reg = Region(world, group, lo, hi, cell, log)
    f = reg.field
    res = dict(name=group, kind="location", failures=[], warnings=[], lines=[], skipped=[], causes=[])
    fail, warn, line = res["failures"].append, res["warnings"].append, res["lines"].append
    want = []                                   # feet positions the failures are about (for explain)

    # ---- entrance: the location's outdoor arrival point
    if spawn is None or reg.seed(spawn - [0, 0, ARRIVAL_Z], reach=1.0) < 0:
        # no zone spawn (or it is not standable): start from the largest outdoor sheet
        big = f.largest(f.stand & (f.fsrc == navgrid.SRC_TERRAIN))
        if big < 0:
            big = f.largest(f.stand)
        if big < 0:
            fail("no standable floor at all")
            return res
        reg.reached |= f.flood([big])
        if spawn is not None:
            warn(f"arrival point {to_ue(spawn)} is not standable; flooded from the largest outdoor area instead")
    n_fine = refine(reg)
    if n_fine:
        line(f"info  {n_fine} narrow spots decided on the {FINE_CELL * 100:.1f} cm grid")

    def loc_local(p):
        return rot_z(np.asarray(p) - origin_e["pos"], -origin_e["yaw_b"])

    def where(p):
        q = loc_local(p)
        return f"UE {to_ue(p)} / local ({q[0]:.1f}, {q[1]:.1f}, {q[2]:.1f}) m"

    # ---- doors
    doors = [d for d in world.layout["doors"] if d.get("group") == group]
    bad_doors = 0
    for d in doors:
        pos = from_ue(d["loc"])
        yaw_b = -float(d["yaw"])
        w, h = d["width"] / 100.0, d["height"] / 100.0
        label = f"door {d['width']:.0f}x{d['height']:.0f} at {where(pos)}"
        box = np.array([w + 3.5, w + 3.5, h + 3.5])                         # what measure_door looks at, and a bit
        near = reg.soup.select(pos + [0, 0, h / 2] - box, pos + [0, 0, h / 2] + box)
        cw, chh = measure_door(pos, yaw_b, w, h, reg.tris[near])
        need_w, need_h = 2 * PLAYER.radius + DOOR_MARGIN, PLAYER.height + DOOR_MARGIN
        problems = []
        if cw < need_w:
            problems.append(f"clear width {cw * 100:.0f} cm < {need_w * 100:.0f} cm")
        if chh < need_h:
            problems.append(f"clear height {chh * 100:.0f} cm < {need_h * 100:.0f} cm")
        c, s = math.cos(math.radians(yaw_b)), math.sin(math.radians(yaw_b))
        normal = np.array([-s, c, 0.0])
        for side, sgn in (("inside", 1.0), ("outside", -1.0)):
            why = reg.status(pos + normal * sgn * 0.75, reach=0.45, dz=0.5)
            if why:
                problems.append(f"{side}: {why}")
        if problems:
            bad_doors += 1
            fail(f"{label}: " + "; ".join(problems))
            want.extend([pos + normal * 0.75, pos - normal * 0.75])
    line(f"doors: {len(doors) - bad_doors}/{len(doors)} passable from the entrance")

    # ---- storeys and rooms
    indoor = f.roofed(40.0, navgrid.SRC_TERRAIN)
    for z, area in storeys(f, reg.reached & indoor):
        zl = z + reg.origin[2] - origin_e["pos"][2]
        line(f"PASS storey at {zl:+6.2f} m: {area:8.1f} m2 of indoor floor reachable at that level")
    own, lab, n = f.sheets(f.stand & ~reg.reached & (f.fsrc == navgrid.SRC_BUILDING))
    if n:
        sizes = np.bincount(lab, minlength=n) * f.cs * f.cs
        # how much of each sheet's rim is a wall (floor goes on but the capsule does not fit) rather than a
        # drop (no floor within a step): rooms are walled in, shelf / beam / counter tops end in drops
        walled = np.zeros(n)
        rim = np.zeros(n)
        for nbd in f.links(own):
            drop = nbd < 0
            wall = ~drop
            wall[wall] = ~f.stand[nbd[wall]]
            walled += np.bincount(lab[wall], minlength=n)
            rim += np.bincount(lab[wall | drop], minlength=n)
        members = np.split(own[np.argsort(lab, kind="stable")], np.cumsum(np.bincount(lab, minlength=n))[:-1])
        for k in np.argsort(-sizes):
            if sizes[k] < 1.0:
                break
            m = members[k]
            fi, fj, fz = f.take(m)
            share = float(indoor[m].sum()) / float(len(m))
            enclosed = walled[k] / max(rim[k], 1.0)
            ci = np.array([(fi.mean() + 0.5) * f.cs, (fj.mean() + 0.5) * f.cs, np.median(fz)]) + reg.origin
            q = loc_local(ci)
            ext = ((fi.max() - fi.min() + 1) * f.cs, (fj.max() - fj.min() + 1) * f.cs)
            desc = (f"{sizes[k]:.1f} m2 at {where(ci)}, {ext[0]:.1f} x {ext[1]:.1f} m, "
                    f"{enclosed * 100:.0f} % walled")
            ok = accepted(accept, group, q) or accepted_next_door(world, accept, group, ci)
            if share <= 0.5:
                res["skipped"].append(f"outdoor surface (roof / terrace / ledge): {desc}")
            elif enclosed < ROOM_WALLED:
                res["skipped"].append(f"indoor ledge (top of furniture / beam / sill): {desc}")
            elif sizes[k] / max(ext) < MIN_ROOM_WIDTH:
                res["skipped"].append(f"strip (kerb / fender ledge / gap between walls): {desc}")
            elif sizes[k] < MIN_ROOM_AREA:
                res["skipped"].append(f"nook behind furniture / closed void under {MIN_ROOM_AREA:.0f} m2: {desc}")
            elif ok:
                line(f"info  accepted closed space ({ok}): {desc}")
            else:
                fail(f"unreachable room: {desc}")
                want.append(cell_pos(reg, int(m[0])))

    # ---- marks
    def mark(kind, name, p, reach=0.5, dz=0.6, talk=0.0):
        why = check_mark(reg, p, reach, dz, talk)
        if why:
            fail(f"{kind} {name} at {where(p)}: {why}")
            want.append(np.asarray(p, np.float64))
        return why is None

    def inside(p):
        return bool(np.all(p[:2] > lo[:2] + 1.0) and np.all(p[:2] < hi[:2] - 1.0))

    n_ok = n_all = n_out = 0
    for npc in world.layout["npcs"]:
        if npc.get("group") != group:
            continue
        nm = npc.get("name") or npc.get("roster_id") or npc.get("cast") or "student"
        home = from_ue(npc["loc"]) - [0, 0, NPC_Z]
        if not inside(home):
            n_out += 1
            continue
        n_all += 1
        n_ok += mark("npc", nm, home, talk=NPC_TALK)
        hi_ = reg.snap(home, stand=reg.npc_stand)
        walk = [(k, from_ue(pt) - [0, 0, NPC_Z]) for k, pt in enumerate(npc.get("points") or [])]
        walk = [(k, q, reg.snap(q, stand=reg.npc_stand))     # the NPC walks there with its own capsule
                for k, q in walk if inside(q)]
        sheet = [True] * len(walk)
        if hi_ >= 0 and walk:
            sheet = f.reaches(hi_, [qi for _, _, qi in walk], stand=reg.npc_stand)
        for (k, q, qi), same in zip(walk, sheet):
            n_all += 1
            if qi < 0:
                fail(f"npc wander point {nm}#{k} at {where(q)}: {reg.status(q) or 'no room for the NPC capsule'}")
                continue
            n_ok += 1
            if not same:
                warn(f"npc wander point {nm}#{k} at {where(q)}: not on the same walkable sheet as the NPC's home "
                     f"for the NPC capsule (the pipeline's straight-line check passed it)")
    for z in world.layout["zones"]:
        if z.get("parent") == group:
            n_all += 1
            n_ok += mark("fast-travel arrival", z["id"], from_ue(z["spawn"]["loc"]) - [0, 0, ARRIVAL_Z])
    for it in world.layout["interacts"]:
        if it.get("group") == group:
            p = from_ue(it["loc"])
            if not inside(p):
                n_out += 1
                continue
            n_all += 1
            r = min(float(it.get("radius", 300.0)) / 100.0, 3.0)
            n_ok += mark("interactable", it.get("title") or it.get("kind"), p, reach=r, dz=max(r, 1.2))
    for a in world.world["anchors"].get("anchors", []):
        if a.get("interior_id") or a.get("kind") in ("camera", "prop") or a.get("zone_id") != group:
            continue
        p = from_ue(a["position_ue"])
        if not inside(p):
            n_out += 1
            continue
        # exterior anchors are authored on the floor or up to a capsule centre above it
        n_all += 1
        n_ok += mark(f"anchor ({a['kind']})", a["id"], p - [0, 0, 0.5], reach=0.6, dz=1.0,
                     talk=NPC_TALK if a["kind"] == "npc" else 0.0)
    for pt in world.world["portals"].get("portals", []):
        if pt.get("role") != "entrance" or pt.get("zone_id") != group:
            continue
        p = from_ue(pt["location_ue"])
        if not inside(p):
            n_out += 1
            continue
        ext = pt.get("trigger_extent", [110, 110, 120])
        n_all += 1
        n_ok += mark("portal trigger", pt["id"], p, reach=max(ext[0], ext[1]) / 100.0 - 0.2,
                     dz=ext[2] / 100.0 + 0.9)
    if n_out:
        line(f"info  {n_out} marks of this zone lie on open terrain outside the audited box (not checked)")
    if res["failures"]:
        explain(reg, res, where, want)
    line(f"marks: {n_ok}/{n_all} reachable (NPCs, wander points, fast travel, interactables, anchors, portals)")
    res["seconds"] = round(time.time() - t0, 1)
    res["floors"] = int(f.n)
    return res


def explain(reg, res, where, want):
    """Add the spots behind the failures: where a thinner body, or a higher step, would get through."""
    f = reg.field
    own, lab, _ = f.sheets(f.stand & ~reg.reached)

    def sheet_of(floors):
        """Labels of those of the floors that are standable and not reached."""
        return lab[np.searchsorted(own, floors[f.stand[floors] & ~reg.reached[floors]])]

    wanted = set()
    for p in want:
        q = reg.local(p)
        wanted.update(sheet_of(f.window(q[0], q[1], q[2], 0.7 ** 2, 0.7)).tolist())
    found = {}
    for b in find_bridges(reg):
        if sheet_of(np.array([b["far"]]))[0] not in wanted:
            continue
        p = cell_pos(reg, int(b["bad"][-1]))           # the bad floor nearest to the reached side
        item = found.setdefault(tuple(np.round(p / 0.6).astype(int)),
                                dict(kind=b["kind"], p=p, rise=0.0, area=0.0, cells=0))
        item["area"] += b["area"]
        item["rise"] = max(item["rise"], b["rise"])
        item["cells"] = max(item["cells"], len(b["bad"]))
    for d in sorted(found.values(), key=lambda d: -d["area"])[:25]:
        obs = obstacles(reg, d["p"])
        what = "; ".join(f"{n} {np.round(a - d['p'], 2).tolist()}..{np.round(b - d['p'], 2).tolist()}" for n, a, b in obs[:4])
        if d["kind"] == "step" and d["rise"] > PLAYER.step:
            why = f"step of {d['rise'] * 100:.0f} cm (max {PLAYER.step * 100:.0f})"
        else:
            why = f"too narrow / too low for the capsule over {d['cells'] * f.cs:.1f} m"
        res["causes"].append(f"{why} at {where(d['p'])}, {d['area']:.0f} m2 behind it"
                             + (f"; in the way (offsets from that spot, m): {what}" if what else ""))


def accepted(accept, group, q):
    """Reason of the accept-list entry of the group that holds the local point q: "box" [x0, y0, z0, x1, y1, z1]
    or "ring" [cx, cy, r0, r1, z0, z1] (an annulus round a vertical axis, e.g. the hollow under round stands)."""
    for a in accept.get(group, []):
        if "ring" in a:
            cx, cy, r0, r1, z0, z1 = a["ring"]
            if r0 <= math.hypot(q[0] - cx, q[1] - cy) <= r1 and z0 <= q[2] <= z1:
                return a["reason"]
            continue
        b = a["box"]
        if b[0] <= q[0] <= b[3] and b[1] <= q[1] <= b[4] and b[2] <= q[2] <= b[5]:
            return a["reason"]
    return None


def accepted_next_door(world, accept, group, p):
    """The same for a point of the island that lies in another location: the region round the bridges reaches over whole
    villages, whose closed attics are listed under the village."""
    for other in accept:
        frame = next((e for e in world.statics if e.get("group") == other), None)
        if other in (group, "_doc") or frame is None:
            continue
        reason = accepted(accept, other, rot_z(np.asarray(p) - frame["pos"], -frame["yaw_b"]))
        if reason:
            return f"{other}: {reason}"
    return None


def audit_cell(world, cell, grid, log):
    cid = cell["id"]
    b = cell["bounds_ue"]
    lo = np.minimum(from_ue(b[:3]), from_ue(b[3:])) - 1.5
    hi = np.maximum(from_ue(b[:3]), from_ue(b[3:])) + 1.5
    t0 = time.time()
    reg = Region(world, cid, lo, hi, grid, log)
    f = reg.field
    res = dict(name=cid, kind="cell", failures=[], warnings=[], lines=[], skipped=[], causes=[])
    fail, line = res["failures"].append, res["lines"].append
    portals = [p for p in world.world["portals"].get("portals", []) if p.get("interior_id") == cid]
    entrance = next((p for p in portals if p.get("role") == "entrance"), None)
    leave = next((p for p in portals if p.get("role") == "exit"), None)
    if entrance is None or leave is None:
        fail("portal pair missing")
        return res
    arrive = from_ue(entrance["target_location_ue"]) - [0, 0, 1.0]       # arrival is the capsule centre
    if reg.seed(arrive, reach=0.4) < 0:
        fail(f"arrival point UE {entrance['target_location_ue']}: {reg.status(arrive) or 'not standable'}")
        return res
    room = f.roofed()                                           # not the top of the ceiling slab
    refine(reg)
    area = float((reg.reached & room).sum()) * f.cs * f.cs
    total = float((f.stand & room).sum()) * f.cs * f.cs
    line(f"{'PASS' if area > 0.5 * total else 'FAIL'} room: {area:.1f} m2 walkable from the arrival point "
         f"({total:.1f} m2 standable)")
    if area <= 0.5 * total:
        fail(f"only {area:.1f} of {total:.1f} m2 of the room is reachable from the arrival point")

    def mark(kind, name, p, reach=0.5, dz=0.6, talk=0.0):
        why = check_mark(reg, p, reach, dz, talk)
        if why:
            fail(f"{kind} {name} at UE {to_ue(p)}: {why}")
        return why is None

    ext = leave.get("trigger_extent", [110, 110, 120])
    n_all = 1
    n_ok = int(mark("exit portal trigger", leave["id"], from_ue(leave["location_ue"]) - [0, 0, 1.0],
                    reach=max(ext[0], ext[1]) / 100.0 - 0.2, dz=ext[2] / 100.0))
    for a in world.world["anchors"].get("anchors", []):
        if a.get("interior_id") != cid or a.get("kind") in ("camera", "prop"):
            continue
        n_all += 1
        n_ok += mark(f"anchor ({a['kind']})", a["id"], from_ue(a["position_ue"]) - [0, 0, 1.0], reach=0.4, dz=0.5,
                     talk=NPC_TALK if a["kind"] == "npc" else SEAT_REACH if a["kind"] == "player" else 0.0)
    for it in world.layout["interacts"]:
        if it.get("group") == cid:
            n_all += 1
            r = min(float(it.get("radius", 300.0)) / 100.0, 3.0)
            n_ok += mark("interactable", it.get("title") or it.get("kind"), from_ue(it["loc"]), reach=r, dz=max(r, 1.2))
    line(f"marks: {n_ok}/{n_all} reachable (exit trigger, anchors, interactables)")
    res["seconds"] = round(time.time() - t0, 1)
    res["floors"] = int(f.n)
    return res


# --------------------------------------------------------------------------- CLI
def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("names", nargs="*", help="locations (layout groups) and/or portal cell ids; default: all")
    ap.add_argument("--cell", type=float, default=0.10, help="grid cell size in metres (default 0.10)")
    ap.add_argument("--json", default=None, help="write the full result as JSON")
    ap.add_argument("--no-cells", action="store_true", help="skip the portal cells")
    ap.add_argument("--quiet", action="store_true", help="only print failures and the summary")
    args = ap.parse_args(argv)
    try:
        world = World()
    except (OSError, ValueError) as e:
        print(f"check_reachability: {e}", file=sys.stderr)
        return 2
    accept = json.loads(ACCEPT.read_text(encoding="utf-8")) if ACCEPT.exists() else {}
    groups = location_groups(world)
    cells = [] if args.no_cells else world.world["interiors"].get("cells", [])
    known = set(groups) | {c["id"] for c in cells}
    unknown = [n for n in args.names if n not in known]
    if unknown:
        print(f"check_reachability: unknown location / cell: {', '.join(unknown)}\n"
              f"known: {', '.join(sorted(known))}", file=sys.stderr)
        return 2
    log = print
    print(f"Reachability audit - capsule r={PLAYER.radius * 100:.0f} cm h={PLAYER.height * 100:.0f} cm, "
          f"step {PLAYER.step * 100:.0f} cm, slope {PLAYER.slope:.0f} deg, grid {args.cell * 100:.0f} cm")
    results = []
    t0 = time.time()

    def plan_area(g):
        lo, hi, _, _ = location_box(world, g) or (np.zeros(3),) * 4
        return float(np.prod((hi - lo)[:2]))

    # Threads, not processes: the work is in navgrid.cpp, zlib and numpy, which all let go of the interpreter lock, and
    # the meshes are shared.  The numpy version of the field needs several GB for the larger places: one at a time.
    with ThreadPoolExecutor((os.cpu_count() or 1) if native.load() else 1) as pool:
        chosen = [g for g in groups if not args.names or g in args.names]
        world.load(pool)
        jobs = {g: pool.submit(audit_location, world, g, args.cell, log, accept)       # the largest first
                for g in sorted(chosen, key=plan_area, reverse=True)}
        order = [jobs[g] for g in chosen]
        order += [pool.submit(audit_cell, world, c, args.cell, log) for c in cells
                  if not args.names or c["id"] in args.names]
        for job in order:
            r = job.result()
            if r:
                results.append(r)
                report(r, args.quiet)
    failed = [r for r in results if r["failures"]]
    n_fail = sum(len(r["failures"]) for r in results)
    print(f"\n{len(results) - len(failed)}/{len(results)} locations pass, {n_fail} failures "
          f"({time.time() - t0:.0f} s)")
    if args.json:
        Path(args.json).write_text(json.dumps(results, indent=1), encoding="utf-8")
    return 1 if failed else 0


def report(r, quiet=False):
    head = "PASS" if not r["failures"] else "FAIL"
    print(f"[{head}] {r['kind']} {r['name']}  ({r.get('seconds', 0)} s, {r.get('floors', 0)} floor cells)")
    if not quiet:
        for ln in r["lines"]:
            print(f"   {ln}")
    for w in r["warnings"]:
        print(f"   warn  {w}")
    for x in r["failures"]:
        print(f"   FAIL  {x}")
    for x in r.get("causes", []):
        print(f"   cause {x}")


if __name__ == "__main__":
    raise SystemExit(main())
