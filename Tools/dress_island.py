"""Dress the finished island: hand-placed scenes and procedural ground cover, written as an overlay.

    python Tools/dress_island.py                      check every item, write SourceAssets/Data/dressing.json
    python Tools/dress_island.py --check              check only, write nothing
    python Tools/dress_island.py --map out.png        also draw everything over the terrain
    python Tools/dress_island.py --window x y r out.png     a close-up with coordinates, for authoring
    python Tools/dress_island.py --suggest [text]     for scenes that fail: the nearest anchor that would pass

The scenes are the table in dressing_scenes.py: an anchor, a facing and what stands there. Every item is
checked on its own footprint against the drawn terrain, buildings, water, roads, arrivals, signs, the walks of
the islanders and its neighbours. One that does not fit is an error with its name and the run exits with 1;
nothing is moved for you, --suggest only prints. The ground cover (cover()) is drawn from noise and simply
leaves out what does not fit.

System Python with numpy and Pillow, no Blender: it reads the exported meshes and layout.json, so it has to be
run again after every terrain or layout stage. The result is deterministic, and the level build merges it
(Content/Python/duel_academy/dressing.py). See Docs/DRESSING.md.
"""

import argparse
import json
import math
import os
import sys
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np

TOOLS = Path(__file__).resolve().parent
sys.path.insert(0, str(TOOLS))
sys.path.insert(0, str(TOOLS / "world"))
sys.path.insert(0, str(TOOLS.parent / "DuelAcademyIsland" / "Content" / "Python"))

import check_reachability as R  # noqa: E402
import dressing_scenes as S  # noqa: E402
from dai import config as C  # noqa: E402
from dai import groundfit, shoreline  # noqa: E402
from duel_academy import dressing  # noqa: E402

SEED = 7719
HALF = C.WORLD_SIZE / 2.0
WALK = 1.9                    # headroom of a floor somebody can stand on
SCAN = 0.2                    # spacing of the sample points on the buildings' triangles, m
TILE = 16.0

TREES = {"SM_BroadTree_A", "SM_BroadTree_B", "SM_BroadTree_C", "SM_PineTree_A", "SM_PalmTree_A", "SM_PalmTree_B", "SM_DeadTree_A"}
CLUMPS = {"SM_GrassClump_A", "SM_Fern_A", "SM_Pebbles_A"}
ROOTED = {"SM_Stump_A", "SM_Rock_A", "SM_Rock_B"}      # what may be deep in the ground on its uphill side

# how much the ground may rise and fall under an item before it hovers or drowns, m
STEP = {"SM_PicnicTable": 0.25, "SM_Int_RoundTable": 0.15, "SM_Int_CafeTable": 0.15, "SM_Bench": 0.4, "SM_Stump_A": 0.45,
        "SM_Fence_Wood": 0.5, "SM_BeachedBoat": 0.6, "SM_LaundryLine": 0.45, "SM_LogPile": 0.4, "SM_NetRack": 0.4,
        "SM_HandCart": 0.35, "SM_VegBed": 0.35, "SM_Driftwood_A": 0.8, "SM_BroadTree_C": 1.2, "SM_Rock_B": 1.0,
        "SM_MarketStall_Fruit": 0.3, "SM_MarketStall_Bread": 0.3, "SM_MarketStall_Fish": 0.3, "SM_Container_Blue": 0.1,
        "SM_Surfboards": 0.4, "SM_FishingRod": 0.6, "SM_FlowerBush_Red": 0.6, "SM_FlowerBush_White": 0.6,
        "SM_FlowerBush_Blue": 0.6, "SM_FlowerBush_Yellow": 0.6, "SM_Bush_A": 0.8, "SM_Bush_B": 0.8, "SM_Fern_A": 0.8,
        "SM_Rock_A": 1.2}
# low things that lie on the ground follow its slope; what is left over between ground and item counts as the step
LEAN = {"SM_PicnicBlanket": 0.12, "SM_BeachTowel": 0.12, "SM_Sandcastle": 0.12, "SM_Campfire": 0.14, "SM_RopeCoil": 0.12,
        "SM_BeachedBoat": 0.25, "SM_Driftwood_A": 0.35}
LEAN_MAX = 14.0
FLAT = {"SM_PicnicBlanket", "SM_BeachTowel", "SM_Sandcastle", "SM_CardSpread", "SM_FishingRod"}      # no collision
SOFT = {"SM_FlowerBush_Red", "SM_FlowerBush_White", "SM_FlowerBush_Blue", "SM_FlowerBush_Yellow", "SM_Bush_A", "SM_Bush_B",
        "SM_Fern_A"}

# lights the props carry in the layout stage (props.PROP_LIGHTS), which the overlay has to bring itself:
# offset up, colour, intensity, radius in m
LAMPS = {"SM_LampPost": (3.8, (1.0, 0.82, 0.55), 4000, 18.0), "SM_StoneLantern": (1.08, (1.0, 0.7, 0.4), 600, 6.0),
         "SM_Int_Lantern": (0.3, (1.0, 0.7, 0.4), 450, 5.0)}
FIRE_LIGHT = (0.6, (1.0, 0.55, 0.25), 1200, 9.0)


def rot(yaw):
    a = math.radians(yaw)
    c, s = math.cos(a), math.sin(a)
    return np.array([[c, -s], [s, c]])


def ue(p):
    return [round(float(p[0]) * 100, 1), round(float(p[1]) * -100, 1) + 0.0, round(float(p[2]) * 100, 1)]


def ue_yaw(yaw):
    return round((-float(yaw) + 180.0) % 360.0 - 180.0, 1) + 0.0


def bridge_line(pts, run_out=14.0):
    """(half width, the two ends) of the straight stretch of road over a bridge, from the points of its mesh in plan."""
    c = (pts.min(0) + pts.max(0)) / 2.0
    way = np.linalg.eigh(np.cov((pts - pts.mean(0)).T))[1][:, -1]
    along, across = (pts - c) @ way, (pts - c) @ (-way[1], way[0])
    mid, half = (across.max() + across.min()) / 2.0, float(np.ptp(across)) / 2.0
    c = c + mid * np.array([-way[1], way[0]])
    return half, np.array([c + (along.min() - run_out) * way, c + (along.max() + run_out) * way])


def segment_distance(px, py, a, b):
    """Distance of points to the segment a-b."""
    dx, dy = b[0] - a[0], b[1] - a[1]
    n = dx * dx + dy * dy
    t = np.clip(((px - a[0]) * dx + (py - a[1]) * dy) / n, 0.0, 1.0) if n > 1e-12 else 0.0
    return np.hypot(px - a[0] - t * dx, py - a[1] - t * dy)


class Box:
    """An upright box over a turned rectangle: the footprint of a placed thing."""

    def __init__(self, x, y, yaw, lo, hi, scale=1.0):
        m = rot(yaw)
        c = (np.asarray(lo[:2]) + np.asarray(hi[:2])) / 2.0 * scale
        self.c = np.array([x, y]) + m @ c
        self.h = np.maximum((np.asarray(hi[:2]) - np.asarray(lo[:2])) / 2.0 * scale, 0.02)
        self.m = m
        self.r = float(np.hypot(*self.h))

    def corners(self):
        return self.c + (np.array([[-1, -1], [1, -1], [1, 1], [-1, 1]]) * self.h) @ self.m.T

    def lattice(self, step=0.45):
        nx, ny = (max(2, int(math.ceil(2 * h / step)) + 1) for h in self.h)
        u, v = np.meshgrid(np.linspace(-1, 1, nx), np.linspace(-1, 1, ny))
        return self.c + (np.stack([u.ravel(), v.ravel()], 1) * self.h) @ self.m.T

    def inside(self, pts, pad=0.0):
        q = (np.asarray(pts)[:, :2] - self.c) @ self.m
        return np.all(np.abs(q) <= self.h + pad, axis=1)

    def gap(self, pts):
        """Distance from points to the rectangle (0 inside)."""
        q = np.abs((np.atleast_2d(pts)[:, :2] - self.c) @ self.m) - self.h
        return np.hypot(*np.maximum(q, 0.0).T)

    def overlaps(self, o, pad=0.0):
        d = o.c - self.c
        if np.hypot(*d) > self.r + o.r + pad:
            return False
        for m in (self.m, o.m):
            for k in (0, 1):
                ax = m[:, k]
                ra = (np.abs(ax @ self.m) * self.h).sum()
                rb = (np.abs(ax @ o.m) * o.h).sum()
                if abs(d @ ax) > ra + rb + pad:
                    return False
        return True


class Site:
    """The finished island as the overlay sees it: drawn ground, built things, water, roads and walks."""

    def __init__(self):
        self.w = w = R.World(dressed=False)
        self.layout = w.layout
        self._bounds, self._tiles, self._near = {}, {}, {}
        self._terrain()
        self._statics()
        self._instances()
        self._water()
        self._keep_clear()

    # ------------------------------------------------------------------ ground
    def _terrain(self):
        chunks = [e for e in self.w.statics if e["group"] == "terrain"]
        n = int(round(math.sqrt(len(chunks) * len(self.w.mesh(chunks[0]["mesh"])) / 2)))
        self.cell = C.WORLD_SIZE / n
        self.H = np.full((n + 1, n + 1), np.nan)
        for e in chunks:
            v = self.w.static_tris(e).reshape(-1, 3)
            i = np.rint((v[:, 0] + HALF) / self.cell).astype(int)
            j = np.rint((HALF - v[:, 1]) / self.cell).astype(int)
            self.H[j, i] = v[:, 2]
        if np.isnan(self.H).any():
            raise SystemExit("dress_island: the terrain chunks are not the regular grid this script samples")
        from dai import terrain              # (needs scipy, which the tests of the scene table do without)

        self.split = terrain.mesh_diagonals(self.H)
        t = self.w.static_tris(chunks[0])                       # which way round a face that looks up is given
        self.winding = float(np.sign(np.median(np.cross(t[:, 1] - t[:, 0], t[:, 2] - t[:, 0])[:, 2])))

    def ground(self, x, y):
        """Height of the drawn terrain triangles (each quad is split between the corners nearer in height)."""
        fx = np.clip((np.asarray(x, float) + HALF) / self.cell, 0, self.H.shape[1] - 1.001)
        fy = np.clip((HALF - np.asarray(y, float)) / self.cell, 0, self.H.shape[0] - 1.001)
        i, j = fx.astype(int), fy.astype(int)
        u, v = fx - i, fy - j
        H = self.H
        nw, ne, sw, se = H[j, i], H[j, i + 1], H[j + 1, i], H[j + 1, i + 1]
        return np.where(self.split[j, i],
                        np.where(v >= u, nw + v * (sw - nw) + u * (se - sw), nw + u * (ne - nw) + v * (se - ne)),
                        np.where(u + v <= 1.0, nw + u * (ne - nw) + v * (sw - nw), se + (1 - u) * (sw - se) + (1 - v) * (ne - se)))

    def slope(self, x, y, d=0.8):
        """Steepness in degrees over a step's length."""
        gx = (self.ground(x + d, y) - self.ground(x - d, y)) / (2 * d)
        gy = (self.ground(x, y + d) - self.ground(x, y - d)) / (2 * d)
        return np.degrees(np.arctan(np.hypot(gx, gy)))

    # ------------------------------------------------------------------ buildings
    def _statics(self):
        """All drawn triangles outdoors besides terrain and water, those without collision too."""
        tris, sid, self.names, self.roads = [], [], [], []
        for e in self.layout["static"]:
            if e["group"] in ("terrain", "water", "interiors") or e["mesh"] not in self.w.assets:
                continue
            t = R.rot_z(self.w.mesh(e["mesh"]), -float(e["yaw"])) + R.from_ue(e["loc"])
            tris.append(t.astype(np.float32))
            sid.append(np.full(len(t), len(self.names), np.int32))
            self.names.append(e["mesh"])
            self.roads.append(e["group"] == "roads")
        self.tri, self.sid = np.concatenate(tris), np.concatenate(sid)
        self.lo, self.hi = self.tri.min(1), self.tri.max(1)
        self.roads = np.array(self.roads)
        # which triangles touch which tile: (tile key, triangle) pairs sorted by tile
        a, b = np.floor(self.lo[:, :2] / TILE).astype(int), np.floor(self.hi[:, :2] / TILE).astype(int)
        span = b - a + 1
        keys, idx = [], []
        for nx, ny in np.unique(span, axis=0):
            sel = np.flatnonzero((span[:, 0] == nx) & (span[:, 1] == ny))
            for i in range(nx):
                for j in range(ny):
                    keys.append((a[sel, 0] + i + 1000) * 10000 + a[sel, 1] + j + 1000)
                    idx.append(sel)
        keys, idx = np.concatenate(keys), np.concatenate(idx)
        o = np.lexsort((idx, keys))
        self._keys, self._idx = keys[o], idx[o]

    @staticmethod
    def _scatter(tri, sid, step):
        """Points on triangles, no further than about `step` apart, with their source."""
        e = np.stack([np.linalg.norm(tri[:, (k + 1) % 3] - tri[:, k], axis=1) for k in range(3)], 1).max(1)
        n = np.clip(np.ceil(e / step).astype(int), 1, 400)
        pts, ids = [], []
        for k in np.unique(n):
            u, v = np.meshgrid(np.arange(k + 1), np.arange(k + 1))
            m = u + v <= k
            u, v = u[m] / k, v[m] / k
            b = np.stack([1 - u - v, u, v], 1).astype(np.float32)
            sel = n == k
            pts.append(np.einsum("bk,tkc->tbc", b, tri[sel]).reshape(-1, 3))
            ids.append(np.repeat(sid[sel], len(b)))
        if not pts:
            return np.zeros((0, 3), np.float32), np.zeros(0, np.int32)
        return np.concatenate(pts), np.concatenate(ids)

    def _tile(self, i, j):
        if (i, j) not in self._tiles:
            lo = np.array([i, j]) * TILE
            key = (i + 1000) * 10000 + j + 1000
            hit = self._idx[np.searchsorted(self._keys, key):np.searchsorted(self._keys, key, side="right")]
            p, s = self._scatter(self.tri[hit], self.sid[hit], SCAN)
            keep = np.all((p[:, :2] >= lo) & (p[:, :2] < lo + TILE), axis=1)
            self._tiles[i, j] = (p[keep], s[keep], hit)
        return self._tiles[i, j]

    def _tiles_of(self, x, y, r):
        i0, i1 = int(math.floor((x - r) / TILE)), int(math.floor((x + r) / TILE))
        j0, j1 = int(math.floor((y - r) / TILE)), int(math.floor((y + r) / TILE))
        return [self._tile(i, j) for i in range(i0, i1 + 1) for j in range(j0, j1 + 1)]

    def built_near(self, x, y, r):
        t = self._tiles_of(x, y, r)
        return np.concatenate([a[0] for a in t]), np.concatenate([a[1] for a in t])

    def support(self, x, y, hint=None):
        """(height, True on a built floor) of what one stands on at (x, y): the terrain or the lowest built floor
        above it with headroom; with `hint` the floor nearest to that height (a deck over the water)."""
        g = float(self.ground(x, y))
        idx = np.concatenate([a[2] for a in self._tiles_of(x, y, 0.01)])
        near = idx[np.all(self.lo[idx, :2] <= (x, y), axis=1) & np.all(self.hi[idx, :2] >= (x, y), axis=1)]
        zs = []
        if len(near):
            t = self.tri[near].astype(np.float64)
            a, b, c = t[:, 0], t[:, 1], t[:, 2]
            d = (b[:, 0] - a[:, 0]) * (c[:, 1] - a[:, 1]) - (b[:, 1] - a[:, 1]) * (c[:, 0] - a[:, 0])
            ok = np.abs(d) > 1e-9
            a, b, c, d = a[ok], b[ok], c[ok], d[ok]
            u = ((x - a[:, 0]) * (c[:, 1] - a[:, 1]) - (y - a[:, 1]) * (c[:, 0] - a[:, 0])) / d
            v = ((b[:, 0] - a[:, 0]) * (y - a[:, 1]) - (b[:, 1] - a[:, 1]) * (x - a[:, 0])) / d
            m = (u >= -1e-6) & (v >= -1e-6) & (u + v <= 1 + 1e-6)
            zs = sorted((a[:, 2] + u * (b[:, 2] - a[:, 2]) + v * (c[:, 2] - a[:, 2]))[m])
        zs = [z for z in zs if z > g - 0.02]
        levels = [(g, False)] + [(z, True) for z in zs]
        free = [lv for k, lv in enumerate(levels) if k + 1 == len(levels) or levels[k + 1][0] - lv[0] >= WALK]
        if not free:
            return levels[-1]
        if hint is not None:
            return min(free, key=lambda lv: abs(lv[0] - hint))
        return free[0]

    # ------------------------------------------------------------------ props already there
    def bounds(self, mesh):
        """((lo, hi) of the drawn mesh, (lo, hi) of what is solid at body height or None), metres at scale 1."""
        if mesh not in self._bounds:
            t = self.w.mesh(mesh).reshape(-1, 3)
            h = self.w.mesh(mesh, hulls=True).reshape(-1, 3)
            self._bounds[mesh] = ((t.min(0), t.max(0)), (h.min(0), h.max(0)) if len(h) else None)
        return self._bounds[mesh]

    def _instances(self):
        """(mesh, Box, z0, z1) of every outdoor prop, and the centres of the grass clumps."""
        self.props, self.clumps, self.taken = [], [], defaultdict(list)
        for key, g in self.layout["instances"].items():
            mesh = g.get("mesh", key)
            it = np.array([i[:5] for i in g["items"]], float)
            it = it[it[:, 2] > -2000.0]
            x, y, z = it[:, 0] / 100, -it[:, 1] / 100, it[:, 2] / 100
            if mesh in CLUMPS:
                self.clumps.append(np.stack([x, y], 1))
                continue
            draw, solid = self.bounds(mesh)
            lo, hi = solid if mesh in TREES else draw
            if mesh in SOFT:
                lo, hi = lo * 0.75, hi * 0.75
            for k in range(len(it)):
                sc = it[k, 4]
                self.add_prop(mesh, Box(x[k], y[k], -it[k, 3], lo, hi, sc), z[k] + lo[2] * sc, z[k] + hi[2] * sc)
        self.clumps = np.concatenate(self.clumps)
        self.floating = [Box(e["loc"][0] / 100, -e["loc"][1] / 100, -e["yaw"], *self.bounds(e["mesh"])[0])
                         for e in self.layout["floating"] if e["mesh"] in self.w.assets]

    def add_prop(self, mesh, box, z0, z1):
        i = len(self.props)
        self.props.append((mesh, box, z0, z1))
        for a in range(int((box.c[0] - box.r) // TILE), int((box.c[0] + box.r) // TILE) + 1):
            for b in range(int((box.c[1] - box.r) // TILE), int((box.c[1] + box.r) // TILE) + 1):
                self.taken[a, b].append(i)

    def props_near(self, box):
        out = set()
        for a in range(int((box.c[0] - box.r) // TILE), int((box.c[0] + box.r) // TILE) + 1):
            for b in range(int((box.c[1] - box.r) // TILE), int((box.c[1] + box.r) // TILE) + 1):
                out.update(self.taken.get((a, b), ()))
        return [self.props[i] for i in sorted(out)]

    # ------------------------------------------------------------------ water, roads, people
    def _water(self):
        data = json.loads((Path(R.SRC) / "Data" / "water.json").read_text(encoding="utf-8"))
        self.river = np.array([p for r in data["rivers"] + data["inlets"] for p in r["points"]], float) / 100.0
        self.river[:, 1] *= -1

    def water_gap(self, x, y):
        """Metres to the nearest river, pond or inlet bank (the lake and the sea go by height, see wet())."""
        x, y = np.atleast_1d(x).astype(float), np.atleast_1d(y).astype(float)
        out = np.full(x.shape, np.inf)
        for q in self.river:
            m = (np.abs(x - q[0]) < q[3] + 30.0) & (np.abs(y - q[1]) < q[3] + 30.0)
            out[m] = np.minimum(out[m], np.hypot(x[m] - q[0], y[m] - q[1]) - q[3])
        return out

    def flooded(self, x, y):
        """Where the edge of a river's sheet lies over lower ground beyond its bank."""
        g, out = self.ground(x, y), np.zeros(len(x), bool)
        for q in self.river:
            out |= (np.hypot(x - q[0], y - q[1]) < q[3] + 2.5) & (g < q[2] - 0.1)
        return out

    def doubled(self, mesh, x, y, near=0.15):
        """Where the layout has already dealt a plant of this mesh: a second one in it would only flicker."""
        def cells(px, py, di=0, dj=0):
            return (np.floor(px / near).astype(np.int64) + di) * 1000003 + np.floor(py / near).astype(np.int64) + dj
        items = self.layout["instances"].get(mesh, {}).get("items", ())
        there = np.array([it[:2] for it in items], float).reshape(-1, 2) / 100
        there = np.unique(cells(there[:, 0], -there[:, 1]))
        return np.any([np.isin(cells(x, y, di, dj), there) for di in (-1, 0, 1) for dj in (-1, 0, 1)], axis=0)

    def wet(self, x, y, sea=1.6):
        """Where the terrain is under water, or low enough for the waves to reach it."""
        g = self.ground(x, y)
        return (g < sea) | ((shoreline.lake_q(np.asarray(x, float), np.asarray(y, float)) < 1.3) & (g < C.LAKE_LEVEL + 0.35))

    def _keep_clear(self):
        L = self.layout
        self.paths = [(p["id"], p["width"] / 2.0, np.array(p["pts"], float)) for p in C.PATHS]
        # a road is straightened where a bridge carries it (dai/terrain.py): the bend it would have there is metres away
        for k, name in enumerate(self.names):
            if name.startswith("SM_Bridge_") and not name.endswith("_NoCol"):
                self.paths.append((name, *bridge_line(self.tri[self.sid == k].reshape(-1, 3)[:, :2])))
        spots = [(z["spawn"]["loc"], 3.0, f"the arrival at {z['id']}") for z in L["zones"]]
        spots += [(i["loc"], 1.6, f"the sign '{i['title']}'") for i in L["interacts"]]
        spots += [(d["loc"], 2.2, f"the door {d['mesh']}") for d in L["doors"]]
        world = self.w.world
        for p in world["portals"].get("portals", []):
            spots.append((p["location_ue"], 2.2, f"the portal {p['id']}"))
        used = {s["anchor_id"] for s in world["spawns"].get("spawns", [])}
        for a in world["anchors"].get("anchors", []):
            if a["kind"] != "camera":
                spots.append((a["position_ue"], 1.2 if a["id"] in used else 1.0, f"the anchor {a['id']}"))
        spots.append((L["player_start"]["loc"], 3.0, "the player start"))
        self.spots = [(R.from_ue(loc), r, name) for loc, r, name in spots if loc[2] > -2000.0]
        self.walks = []
        for n in L["npcs"]:
            if n["loc"][2] < -2000.0:
                continue
            a = R.from_ue(n["loc"]) - (0, 0, R.NPC_Z)
            self.walks.append((a, [a] + [R.from_ue(q) for q in n.get("points") or []], n["name"]))

    def path_gap(self, x, y):
        """(metres to the nearest road edge, its id); negative on the road."""
        best = (np.full(np.shape(x), np.inf), None)
        for pid, half, pts in self.paths:
            for a, b in zip(pts, pts[1:]):
                d = segment_distance(x, y, a, b) - half
                if d.min() < best[0].min():
                    best = (d, pid)
        return float(best[0].min()), best[1]


# --------------------------------------------------------------------------- scenes
class Item:
    __slots__ = ("mesh", "x", "y", "z", "yaw", "scale", "lean", "box", "top", "scene", "what", "built")


class Person:
    __slots__ = ("x", "y", "z", "yaw", "spec", "scene")


def parse(text):
    """'Bench@0,0 TrashBin@1.8,.2,15*.9 Int_TeaSet@0,0^.75' -> [(name, dx, dy, dyaw, scale, height on the item before)]"""
    out = []
    for token in text.split():
        name, _, rest = token.partition("@")
        scale = up = None
        if "^" in rest:
            rest, _, up = rest.partition("^")
        if "*" in rest:
            rest, _, scale = rest.partition("*")
        n = [float(v) for v in rest.split(",")]
        if not name or not 2 <= len(n) <= 3:
            raise ValueError(f"dress_island: cannot read {token!r}")
        out.append((name, n[0], n[1], n[2] if len(n) > 2 else 0.0, float(scale or 1.0), None if up is None else float(up)))
    return out


class Checker:
    def __init__(self, site):
        self.s = site
        self.placed = []                      # Items of the scenes accepted so far
        self.people = []

    # -------------------------------------------------------------- one item
    def item(self, scene, mesh, x, y, yaw, scale, hint=None):
        """(Item, problem or None)"""
        s = self.s
        it = Item()
        it.mesh, it.x, it.y, it.yaw, it.scale, it.scene, it.lean = mesh, x, y, yaw, scale, scene, None
        it.what = f"{mesh[3:]} at ({x:.1f}, {y:.1f})"
        (lo, hi), solid = s.bounds(mesh)
        if mesh == "SM_FishingRod":                             # the rod's own foot: its line hangs out over the water
            lo = np.array([lo[0], -0.15, lo[2]])
        foot = solid if mesh in TREES or mesh in ("SM_BeachUmbrella", "SM_Signpost", "SM_NoticeBoard", "SM_LaundryLine") else (lo, hi)
        it.box = Box(x, y, yaw, foot[0], foot[1], scale)
        g = it.box.lattice()
        z0, built = s.support(x, y, hint)
        it.z, it.top = z0, z0 + hi[2] * scale
        if built:
            zs = np.array([s.support(px, py, z0)[0] for px, py in it.box.corners() * 0.96 + it.box.c * 0.04])
        else:
            zs = s.ground(g[:, 0], g[:, 1])
        it.built = built
        step = STEP.get(mesh, 0.3) * max(scale, 0.6)
        if built:
            if zs.max() - zs.min() > 0.06:
                return it, f"the floor under it steps {zs.max() - zs.min():.2f} m"
            it.z = float(zs.min())
        elif mesh in LEAN:
            A = np.column_stack([g, np.ones(len(g))])
            k, *_ = np.linalg.lstsq(A, zs, rcond=None)
            res = zs - A @ k
            if np.degrees(np.arctan(np.hypot(k[0], k[1]))) > LEAN_MAX:
                return it, f"the ground is too steep to lie on ({np.degrees(np.arctan(np.hypot(k[0], k[1]))):.0f} degrees)"
            if res.max() - res.min() > LEAN[mesh] * 2:
                return it, f"the ground under it is uneven by {res.max() - res.min():.2f} m"
            it.z = float(k[0] * x + k[1] * y + k[2])
            it.lean = (float(k[0]), float(k[1]))
        else:
            if zs.max() - zs.min() > step:
                return it, f"the ground falls {zs.max() - zs.min():.2f} m under it (at most {step:.2f})"
            it.z = float(zs.min()) - 0.02
            deep = float(np.median(zs)) - it.z              # (it stands level at the height of its lowest corner)
            if mesh not in TREES | SOFT | CLUMPS | ROOTED and deep > max(0.075, 0.19 * (hi[2] - lo[2]) * scale):
                return it, f"it would stand {deep:.2f} m deep in the slope"
        it.top = it.z + hi[2] * scale
        return it, self.clear(it, g)

    def clear(self, it, g):
        s, box = self.s, it.box
        x, y = g[:, 0], g[:, 1]
        if not it.built:
            if s.wet(x, y).any():
                return "it stands in the reach of the water"
            bank = float(s.water_gap(x, y).min())
            need = 0.4 if it.mesh in ("SM_FishingRod",) else 0.8 if it.mesh in ("SM_BeachedBoat", "SM_NetRack") else 1.2
            if bank < need:
                return f"the river bank is {bank:.1f} m away (at least {need})"
        gap, pid = s.path_gap(np.append(x, box.c[0]), np.append(y, box.c[1]))
        need = 0.6 if it.mesh in SOFT or it.mesh in ("SM_StoneLantern", "SM_LampPost", "SM_Cairn") else 1.0
        if gap < need and not it.scene.road:
            return f"the road {pid} is {gap:.1f} m away (at least {need})"
        for p, r, name in s.spots:
            if abs(p[0] - box.c[0]) < 12 and abs(p[1] - box.c[1]) < 12 and abs(p[2] - it.z) < 3.0 and box.gap(p[None])[0] < r:
                return f"{name} is {box.gap(p[None])[0]:.1f} m away (at least {r})"
        why = self.walks_clear(it)
        if why:
            return why
        # geometry through the item; a skirt of 0.12 m over its foot is the floor or the road's edge itself
        pts, sid = s.built_near(box.c[0], box.c[1], box.r + 0.3)
        if len(pts):
            low = it.z + (0.3 if it.built or it.lean is None else 0.15)
            m = (pts[:, 2] > low) & (pts[:, 2] < max(it.top, low + 0.4))
            m[m] = box.inside(pts[m], 0.08)
            if m.any():
                return f"{s.names[sid[np.flatnonzero(m)[0]]]} is in the way"
            if not it.built:
                m = np.abs(pts[:, 2] - it.z) < 0.6
                m[m] = box.inside(pts[m], 0.05)
                if m.any():
                    return f"it straddles {s.names[sid[np.flatnonzero(m)[0]]]}"
        for mesh, o, z0, z1 in s.props_near(box):
            if z0 < it.top and z1 > it.z and box.overlaps(o, 0.05 if mesh not in SOFT else -0.1):
                return f"{mesh[3:]} at ({o.c[0]:.1f}, {o.c[1]:.1f}) is in the way"
        if any(box.overlaps(o, 0.3) for o in s.floating):
            return "a boat is in the way"
        for o in self.placed:
            if o.z < it.top and o.top > it.z and o.scene is not it.scene and box.overlaps(o.box, 0.3):
                return f"{o.what} of '{o.scene.name}' is in the way"
        for p in self.people:
            if abs(p.z - it.z) < 2.0 and box.gap(np.array([[p.x, p.y]]))[0] < 0.4:
                return f"{p.spec['name']} stands there"
        if it.mesh in LEAN and it.mesh != "SM_Driftwood_A" and box.inside(s.clumps, 0.1).any():
            return "grass would grow through it"
        return None

    def walks_clear(self, it):
        box = it.box
        for a, line, name in self.s.walks:
            if abs(a[2] - it.z) > 3.0 or np.hypot(*(a[:2] - box.c)) > 40.0:
                continue
            for q in line:
                n = max(2, int(np.hypot(*(q[:2] - a[:2])) / 0.3) + 1)
                seg = a[None, :2] + np.linspace(0, 1, n)[:, None] * (q[:2] - a[:2])
                if box.gap(seg).min() < 0.6:
                    return f"{name} walks through it"
        return None

    def person(self, scene, spec, x, y, yaw, items):
        s = self.s
        p = Person()
        p.x, p.y, p.yaw, p.spec, p.scene = x, y, yaw, spec, scene
        p.z, built = s.support(x, y, scene.z)
        box = Box(x, y, 0, (-0.35, -0.35), (0.35, 0.35))
        if not built:
            g = box.lattice(0.35)
            zs = s.ground(g[:, 0], g[:, 1])
            if zs.max() - zs.min() > 0.45:
                return p, f"the ground is too steep to stand on ({zs.max() - zs.min():.2f} m)"
            if s.wet(x, y) or s.water_gap(x, y)[0] < 0.4:
                return p, "standing in the water"
        pts, sid = s.built_near(x, y, 0.8)
        m = (pts[:, 2] > p.z + 0.45) & (pts[:, 2] < p.z + 1.8)
        m[m] = box.inside(pts[m])
        if m.any():
            return p, f"{s.names[sid[np.flatnonzero(m)[0]]]} is in the way"
        for mesh, o, z0, z1 in s.props_near(box):
            if z0 < p.z + 1.8 and z1 > p.z + 0.1 and box.overlaps(o):
                return p, f"{mesh[3:]} is in the way"
        for o in self.placed + items:
            if o.z < p.z + 1.8 and o.top > p.z + 0.15 and o.mesh not in FLAT and o.box.gap(np.array([[x, y]]))[0] < 0.36:
                return p, f"{o.what} is in the way"
        for q, r, name in s.spots:
            if abs(q[2] - p.z) < 3 and np.hypot(q[0] - x, q[1] - y) < 1.4:
                return p, f"{name} is too close"
        for a, line, name in s.walks:
            if abs(a[2] - p.z) < 3 and np.hypot(a[0] - x, a[1] - y) < 40:
                if min(float(segment_distance(x, y, a, q)) for q in line) < 0.9:
                    return p, f"{name} walks through"
        return p, None

    # -------------------------------------------------------------- a scene
    def scene(self, sc, first_only=False, at=None):
        """(items, people, problems) of a scene at its anchor, or tried at another one."""
        ax, ay, ayaw = at or (sc.x, sc.y, sc.yaw)
        m = rot(ayaw)
        items, people, bad = [], [], []
        parent = None
        for name, dx, dy, dyaw, scale, up in parse(sc.items):
            mesh = "SM_" + ("Campfire" if name == "Fire" else name)
            if mesh not in self.s.w.assets:
                raise SystemExit(f"dress_island: {sc.name}: there is no prop {mesh}")
            x, y = np.array([ax, ay]) + m @ (dx, dy)
            if up is not None:                                  # stands on the thing before it
                it = Item()
                it.mesh, it.x, it.y, it.yaw, it.scale, it.lean, it.scene = mesh, x, y, ayaw + dyaw, scale, None, sc
                it.built, it.z = parent.built, parent.z + up
                lo, hi = self.s.bounds(mesh)[0]
                it.box, it.top = Box(x, y, it.yaw, lo, hi, scale), it.z + hi[2] * scale
                it.what = f"{name} on {parent.what}"
                if parent.lean and max(map(abs, parent.lean)) > 0.05:
                    why = f"{parent.what} leans too much to stand on"
                else:
                    why = None if parent.box.inside(it.box.c[None], 0.02).all() else "it hangs over the edge"
            else:
                it, why = self.item(sc, mesh, float(x), float(y), ayaw + dyaw, scale, sc.z)
                parent = it
                if not why:
                    for o in items:
                        if o.z < it.top and o.top > it.z and not (o.mesh in FLAT or mesh in FLAT) \
                                and it.box.overlaps(o.box, -0.3 if o.mesh in SOFT or mesh in SOFT else -0.04):
                            why = f"it runs into {o.what}"
                            break
            if name == "Fire":
                it.what = "Fire" + it.what[8:]
            items.append(it)
            if why:
                bad.append(f"{it.what}: {why}")
                if first_only:
                    return items, people, bad
        for spec in sc.people:
            dx, dy, dyaw = spec["at"]
            x, y = np.array([ax, ay]) + m @ (dx, dy)
            p, why = self.person(sc, spec, float(x), float(y), ayaw + dyaw - 90.0, items)      # people face +X at yaw 0
            people.append(p)
            if why:
                bad.append(f"{spec['name']} at ({x:.1f}, {y:.1f}): {why}")
                if first_only:
                    break
        return items, people, bad

    def accept(self, items, people):
        self.placed += items
        self.people += people


def suggest(ck, sc, reach=26.0):
    """The nearest anchor (and facing) at which the scene would pass; None when there is none near."""
    tries = []
    for r in np.arange(0.0, reach, 0.8):
        n = max(1, int(2 * math.pi * r / 1.1))
        for k in range(n):
            a = 2 * math.pi * k / n
            tries.append((r, sc.x + r * math.cos(a), sc.y + r * math.sin(a)))
    for r, x, y in tries:
        for turn in (0, 12, -12, 25, -25):
            at = (round(x, 1), round(y, 1), sc.yaw + turn)
            if not ck.scene(sc, first_only=True, at=at)[2]:
                return at
    return None


# --------------------------------------------------------------------------- pictures
def splat_weights(site, x, y):
    """(sand, rock, dirt, paving, ash, forest floor, wet sand) of the terrain at arrays of points, 0..1."""
    if not hasattr(site, "splat"):
        from PIL import Image
        Image.MAX_IMAGE_PIXELS = None
        folder = Path(R.SRC) / "Textures"
        a = np.asarray(Image.open(next(folder.rglob("T_TerrainSplatA.png"))).convert("RGBA"))
        b = np.asarray(Image.open(next(folder.rglob("T_TerrainSplatB.png"))).convert("RGB"))
        site.splat = np.concatenate([a, b], 2)
    n = site.splat.shape[0]
    i = np.clip(((np.asarray(x) + HALF) / C.WORLD_SIZE * n).astype(int), 0, n - 1)
    j = np.clip(((HALF - np.asarray(y)) / C.WORLD_SIZE * n).astype(int), 0, n - 1)
    return site.splat[j, i].astype(np.float32) / 255.0


COLOURS = np.array([(226, 205, 150), (150, 145, 140), (150, 115, 80), (190, 185, 175), (90, 85, 85), (95, 125, 70), (190, 170, 120)], float)


def ground_picture(site, x0, y1, size, w, h):
    """Splat colours with hill shading and water, size metres wide."""
    x, y = np.meshgrid(x0 + (np.arange(w) + 0.5) * size / w, y1 - (np.arange(h) + 0.5) * size / w)
    k = splat_weights(site, x, y)
    grass = np.clip(1.0 - k.sum(2, keepdims=True), 0, 1)
    img = k @ COLOURS + grass * np.array([140, 185, 85.0])
    d = max(size / w, 0.8)
    shade = np.clip(1.0 + 0.55 * ((site.ground(x - d, y) - site.ground(x + d, y)) + (site.ground(x, y + d) - site.ground(x, y - d))) / (2 * d), 0.55, 1.35)
    img *= shade[..., None]
    wet = site.wet(x, y, 0.0) | (site.water_gap(x.ravel(), y.ravel()).reshape(x.shape) < -1.5)
    img[wet] = img[wet] * 0.25 + np.array([60, 130, 180]) * 0.75
    return np.clip(img, 0, 255).astype(np.uint8)


KIND_COLOUR = {"SM_LampPost": (255, 220, 60), "SM_Bench": (120, 60, 20), "SM_Fence_Iron": (40, 40, 40), "SM_Fence_Wood": (110, 70, 30)}


def draw(site, path, x, y, r, items=(), people=(), cover=None, px=1300, label=True):
    """A close-up: what stands there in grey and brown, the overlay's own things in red, with a 10 m grid."""
    from PIL import Image, ImageDraw
    img = ground_picture(site, x - r, y + r, 2 * r, px, px)
    k = px / (2 * r)
    pts, _ = site.built_near(x, y, r)
    m = np.all(np.abs(pts[:, :2] - (x, y)) < r, axis=1)
    pts = pts[m]
    up = pts[:, 2] - site.ground(pts[:, 0], pts[:, 1])
    o = np.argsort(pts[:, 2])
    pts, up = pts[o], up[o]
    i, j = ((pts[:, 0] - x + r) * k).astype(int).clip(0, px - 1), ((y + r - pts[:, 1]) * k).astype(int).clip(0, px - 1)
    c = np.where(up[:, None] < 0.35, (205, 198, 185), np.clip(170 - up[:, None] * 9, 70, 170) * np.array([1.0, 0.95, 1.05])).astype(np.uint8)
    for a in (0, 1):
        for b in (0, 1):
            img[(j + a).clip(0, px - 1), (i + b).clip(0, px - 1)] = c
    im = Image.fromarray(img)
    d = ImageDraw.Draw(im)

    def at(p):
        return (p[0] - x + r) * k, (y + r - p[1]) * k

    if cover:
        shades = {"SM_GrassClump_A": (40, 120, 30), "SM_Fern_A": (10, 90, 50), "SM_Pebbles_A": (90, 90, 95), "SM_FlowerBush_Red": (220, 40, 40),
                  "SM_FlowerBush_Yellow": (240, 210, 30), "SM_FlowerBush_White": (255, 255, 255), "SM_FlowerBush_Blue": (60, 80, 230),
                  "SM_Bush_A": (20, 80, 20), "SM_Bush_B": (30, 90, 40)}
        for mesh, pts in cover.items():
            sel = pts[np.all(np.abs(pts[:, :2] - (x, y)) < r, axis=1)]
            q = max(1.0, k * (0.35 if mesh != "SM_Pebbles_A" else 0.2))
            for p in sel:
                a, b = at(p)
                d.ellipse((a - q, b - q, a + q, b + q), fill=shades[mesh])
    near = Box(x, y, 0, (-r, -r), (r, r))
    for mesh, box, _, _ in site.props_near(near):
        if mesh in TREES:
            a, b = at(box.c)
            d.ellipse((a - 1.6 * k, b - 1.6 * k, a + 1.6 * k, b + 1.6 * k), outline=(0, 70, 0), width=2)
        d.polygon([at(p) for p in box.corners()], fill=(60, 110, 40) if mesh in SOFT or mesh in TREES else KIND_COLOUR.get(mesh, (90, 70, 120)))
    for box in site.floating:
        d.polygon([at(p) for p in box.corners()], outline=(255, 255, 255))
    for a, line, _ in site.walks:
        for q in line[1:]:
            d.line([at(a), at(q)], fill=(230, 120, 200), width=1)
        p = at(a)
        d.ellipse((p[0] - 4, p[1] - 4, p[0] + 4, p[1] + 4), fill=(230, 60, 190))
    for p, rad, name in site.spots:
        a, b = at(p)
        d.ellipse((a - rad * k, b - rad * k, a + rad * k, b + rad * k), outline=(255, 0, 0) if "arrival" in name else (0, 60, 255), width=2)
    for it in items:
        d.polygon([at(p) for p in it.box.corners()], fill=(235, 50, 30), outline=(80, 0, 0))
        front = it.box.c + rot(it.yaw) @ (0, -it.box.h[1] - 0.3)
        d.line([at(it.box.c), at(front)], fill=(80, 0, 0), width=2)
        if label:
            d.text((at(it.box.c)[0] + 5, at(it.box.c)[1] - 5), it.mesh[3:].replace("Int_", ""), fill=(60, 0, 0))
    for p in people:
        a, b = at((p.x, p.y))
        d.ellipse((a - 5, b - 5, a + 5, b + 5), fill=(255, 140, 0), outline=(0, 0, 0))
        f = rot(p.yaw) @ (1.2, 0)
        d.line([(a, b), at((p.x + f[0], p.y + f[1]))], fill=(0, 0, 0), width=2)
    step = 10 if r <= 70 else 20 if r <= 150 else 100
    for v in range(int(math.ceil((x - r) / step)) * step, int(x + r) + 1, step):
        a = at((v, 0))[0]
        d.line([(a, 0), (a, px)], fill=(255, 255, 255), width=1)
        d.text((a + 2, 2), str(v), fill=(0, 0, 0))
    for v in range(int(math.ceil((y - r) / step)) * step, int(y + r) + 1, step):
        b = at((0, v))[1]
        d.line([(0, b), (px, b)], fill=(255, 255, 255), width=1)
        d.text((2, b + 1), str(v), fill=(0, 0, 0))
    im.save(path)


def island_map(ck, cover, path, px=3000):
    """The whole island: scenes in red with their names, people orange, cover as single coloured dots."""
    from PIL import Image, ImageDraw
    half = 1300.0
    img = ground_picture(ck.s, -half, half, 2 * half, px, px).astype(float)
    k = px / (2 * half)
    shade = {"SM_GrassClump_A": (25, 95, 20), "SM_Fern_A": (0, 70, 60), "SM_Pebbles_A": (70, 70, 80), "SM_Bush_A": (10, 50, 10), "SM_Bush_B": (10, 50, 10),
             "SM_FlowerBush_Red": (230, 30, 30), "SM_FlowerBush_Yellow": (250, 220, 20), "SM_FlowerBush_White": (255, 255, 255), "SM_FlowerBush_Blue": (50, 70, 240)}
    for mesh, pts in cover.items():
        i, j = ((pts[:, 0] + half) * k).astype(int), ((half - pts[:, 1]) * k).astype(int)
        m = (i >= 0) & (j >= 0) & (i < px) & (j < px)
        img[j[m], i[m]] = 0.35 * img[j[m], i[m]] + 0.65 * np.array(shade[mesh])
    im = Image.fromarray(img.astype(np.uint8))
    d = ImageDraw.Draw(im)
    for _, w, pts in ck.s.paths:
        d.line([((x + half) * k, (half - y) * k) for x, y in pts], fill=(240, 235, 225), width=max(2, int(2 * w * k)))
    for it in ck.placed:
        a, b = (it.x + half) * k, (half - it.y) * k
        d.ellipse((a - 2, b - 2, a + 2, b + 2), fill=(225, 30, 20))
    for p in ck.people:
        a, b = (p.x + half) * k, (half - p.y) * k
        d.ellipse((a - 4, b - 4, a + 4, b + 4), fill=(255, 150, 0), outline=(0, 0, 0))
    for sc in S.SCENES:
        d.text(((sc.x + half) * k + 8, (half - sc.y) * k - 6), sc.name, fill=(40, 0, 0))
    im.save(path)


# --------------------------------------------------------------------------- ground cover
class Noise:
    """Smooth value noise in 0..1 over the island, one grid sample every `cell` metres."""

    def __init__(self, rng, cell):
        self.cell = cell
        self.g = rng.random((int(C.WORLD_SIZE / cell) + 3,) * 2)

    def __call__(self, x, y):
        fx, fy = (np.asarray(x) + HALF) / self.cell, (np.asarray(y) + HALF) / self.cell
        i, j = fx.astype(int), fy.astype(int)
        u, v = fx - i, fy - j
        u, v = u * u * (3 - 2 * u), v * v * (3 - 2 * v)
        g = self.g
        return (g[j, i] * (1 - u) + g[j, i + 1] * u) * (1 - v) + (g[j + 1, i] * (1 - u) + g[j + 1, i + 1] * u) * v


def smooth(a, b, x):
    t = np.clip((x - a) / (b - a), 0.0, 1.0)
    return t * t * (3 - 2 * t)


def grow(mask, n):
    """The mask spread by n cells (alternating a square and a diamond step: close to round)."""
    m = mask.copy()
    for k in range(n):
        o = m.copy()
        o[1:] |= m[:-1]
        o[:-1] |= m[1:]
        o[:, 1:] |= m[:, :-1]
        o[:, :-1] |= m[:, 1:]
        if k % 2:
            o[1:, 1:] |= m[:-1, :-1]
            o[1:, :-1] |= m[:-1, 1:]
            o[:-1, 1:] |= m[1:, :-1]
            o[:-1, :-1] |= m[1:, 1:]
        m = o
    return m


class Cover:
    """Grass, ferns, flowers, bushes and pebbles where people walk: verges, building edges, banks and lawns.

    Density is a field in plants per square metre, thrown at a coarse grid and cut by a noise patch so that
    drifts and bare turf alternate; then every plant is tested where it stands. Native mesh names only: the Fab
    swap of the level build works by them."""

    FINE = 0.5
    COARSE = 2.0
    # mesh: (closest neighbour of its kind, radius of its foot, steepest ground, scale range)
    KINDS = {"SM_GrassClump_A": (0.45, 0.3, 34, (0.65, 1.3)), "SM_Fern_A": (0.7, 0.35, 34, (0.6, 1.25)),
             "SM_FlowerBush_Red": (0.6, 0.35, 22, (0.55, 1.05)), "SM_FlowerBush_Yellow": (0.6, 0.35, 22, (0.55, 1.05)),
             "SM_FlowerBush_White": (0.6, 0.35, 22, (0.55, 1.05)), "SM_FlowerBush_Blue": (0.6, 0.35, 22, (0.55, 1.05)),
             "SM_Bush_A": (1.5, 0.7, 26, (0.55, 1.0)), "SM_Bush_B": (1.2, 0.5, 26, (0.6, 1.15)),
             "SM_Pebbles_A": (0.4, 0.15, 30, (0.5, 1.9))}
    GRASS = "SM_GrassClump_A"
    FLOWERS = ("SM_FlowerBush_Red", "SM_FlowerBush_Yellow", "SM_FlowerBush_White", "SM_FlowerBush_Blue")
    TALL = ("SM_Bush_A", "SM_Bush_B") + FLOWERS

    def __init__(self, checker):
        self.ck, self.s = checker, checker.s
        self.rng = np.random.default_rng(SEED)
        self._masks()
        self._fields()
        self.out = {}

    # -------------------------------------------------------------- where not
    def _cell(self, x, y, size):
        n = int(C.WORLD_SIZE / size)
        return (np.clip(((np.asarray(y) + HALF) / size).astype(int), 0, n - 1),
                np.clip(((np.asarray(x) + HALF) / size).astype(int), 0, n - 1))

    def _masks(self):
        """built: cells with floors, walls and steps near the ground; road: cells under the paved ribbons."""
        s = self.s
        n = int(C.WORLD_SIZE / self.FINE)
        self.built, self.road = np.zeros((n, n), bool), np.zeros((n, n), bool)
        c = s.tri.mean(1)
        g = s.ground(c[:, 0], c[:, 1])
        near = np.flatnonzero((s.lo[:, 2] < g + 2.2) & (s.hi[:, 2] > g - 0.5))
        for k in range(0, len(near), 150000):
            sel = near[k:k + 150000]
            p, sid = Site._scatter(s.tri[sel], s.sid[sel], self.FINE * 0.7)
            z = p[:, 2] - s.ground(p[:, 0], p[:, 1])
            m = (z > -0.4) & (z < 2.0)
            j, i = self._cell(p[m, 0], p[m, 1], self.FINE)
            r = s.roads[sid[m]]
            self.road[j[r], i[r]] = True
            self.built[j[~r], i[~r]] = True
        self.shut = grow(self.built, 1) | grow(self.road, 1) | self._housed()

    def _housed(self):
        """Cells below a house or a rock that is closed underneath: the lowest face over the ground there looks up, so it is
        seen from its inside. A lawn under a balcony or a bridge has their underside over it."""
        s, n = self.s, int(C.WORLD_SIZE / self.FINE)
        rise = np.cross(s.tri[:, 1] - s.tri[:, 0], s.tri[:, 2] - s.tri[:, 0])[:, 2]
        low = {1: np.full((n, n), np.inf, np.float32), -1: np.full((n, n), np.inf, np.float32)}
        for side, z in low.items():
            faces = np.flatnonzero(rise * side * s.winding > 1e-4)
            for k in range(0, len(faces), 150000):
                sel = faces[k:k + 150000]
                p, _ = Site._scatter(s.tri[sel], s.sid[sel], self.FINE * 0.7)
                p = p[p[:, 2] > s.ground(p[:, 0], p[:, 1]) + 0.4]
                j, i = self._cell(p[:, 0], p[:, 1], self.FINE)
                np.minimum.at(z, (j, i), p[:, 2])
        return low[1] < low[-1] - 0.3

    # -------------------------------------------------------------- how much
    def _fields(self):
        s, size = self.s, self.COARSE
        n = int(C.WORLD_SIZE / size)
        a = -HALF + (np.arange(n) + 0.5) * size
        x, y = np.meshgrid(a, a)
        self.x, self.y = x, y
        self.g = g = s.ground(x, y)
        w = splat_weights(s, x, y)
        sand, rock, dirt, paving, ash, forest, wet = (w[..., k] for k in range(7))
        self.sand = sand + wet
        self.forest = forest
        self.turf = np.clip(1.0 - 1.4 * (sand + rock + dirt + paving + ash + wet), 0, 1)
        self.verge = np.full(x.shape, 1e3)                      # metres from the road edge
        for _, half, pts in s.paths:
            for p, q in zip(pts, pts[1:]):
                lo, hi = np.minimum(p, q) - 14.0 - half, np.maximum(p, q) + 14.0 + half
                j0, i0 = self._cell(lo[0], lo[1], size)
                j1, i1 = self._cell(hi[0], hi[1], size)
                win = np.s_[int(j0):int(j1) + 1, int(i0):int(i1) + 1]
                self.verge[win] = np.minimum(self.verge[win], segment_distance(x[win], y[win], p, q) - half)
        k = int(size / self.FINE)

        def coarse(m):
            return m.reshape(n, k, n, k).any(axis=(1, 3))
        b = self.built
        near, far = coarse(grow(b, 4)), coarse(grow(b, 9))
        self.edge = np.where(near, 1.0, np.where(far, 0.45, 0.0))  # along walls, terraces and village paths
        self.bank = np.full(x.shape, 1e3)
        for q in s.river:
            j0, i0 = self._cell(q[0] - q[3] - 14, q[1] - q[3] - 14, size)
            j1, i1 = self._cell(q[0] + q[3] + 14, q[1] + q[3] + 14, size)
            win = np.s_[int(j0):int(j1) + 1, int(i0):int(i1) + 1]
            self.bank[win] = np.minimum(self.bank[win], np.hypot(x[win] - q[0], y[win] - q[1]) - q[3])
        self.lakeside = (shoreline.lake_q(x, y) < 1.7) & (g > C.LAKE_LEVEL + 0.35) & (g < C.LAKE_LEVEL + 3.5)
        # lawns: round the arrivals and through the grounds of every location
        self.lawn = np.zeros(x.shape)
        spots = [(R.from_ue(z["spawn"]["loc"]), 42.0, 1.0) for z in s.layout["zones"] if z["spawn"]["loc"][2] > -2000]
        for z in s.layout["zones"]:
            if z["center"][2] > -2000:
                spots.append((R.from_ue(z["center"]), 85.0, 0.55))
        spots += [((sc.x, sc.y), 16.0, 1.0) for sc in S.SCENES]
        for p, r, amount in spots:
            d = np.hypot(x - p[0], y - p[1])
            self.lawn = np.maximum(self.lawn, amount * (1.0 - smooth(0.45 * r, r, d)))

    def throw(self, density):
        """Points scattered with a density per square metre given on the coarse grid."""
        k = self.rng.poisson(np.clip(density, 0, None) * self.COARSE ** 2)
        j, i = np.nonzero(k)
        k = k[j, i]
        x = np.repeat(self.x[j, i], k) + (self.rng.random(k.sum()) - 0.5) * self.COARSE
        y = np.repeat(self.y[j, i], k) + (self.rng.random(k.sum()) - 0.5) * self.COARSE
        o = self.rng.permutation(len(x))
        return x[o], y[o]

    # -------------------------------------------------------------- each plant where it stands
    def plant(self, mesh, x, y, scale=None, ground=("turf",)):
        s = self.s
        gap, foot, steep, (lo, hi) = self.KINDS[mesh]
        if scale is None:
            scale = lo + (hi - lo) * self.rng.random(len(x)) ** 1.3
        yaw = self.rng.integers(-180, 180, len(x))
        w = splat_weights(s, x, y)
        bare = w[:, 2] + w[:, 3] + (0 if "rock" in ground else w[:, 1]) + (0 if "sand" in ground else w[:, 0] + w[:, 6]) + (0 if "ash" in ground else w[:, 4])
        j, i = self._cell(x, y, self.FINE)
        ok = (bare < 0.4) & ~self.shut[j, i] & (s.slope(x, y) < steep) & ~s.wet(x, y, 1.2 if "sand" in ground else 2.0)
        x, y, scale, yaw = x[ok], y[ok], scale[ok], yaw[ok]
        ok = self.off_roads(x, y, 0.15 + foot * 0.7) & (s.water_gap(x, y) > 0.35)
        ok &= self.free(mesh, x, y, foot)
        x, y, scale, yaw = x[ok], y[ok], scale[ok], yaw[ok]
        ok = self.spaced(mesh, x, y, gap)
        x, y, scale, yaw = x[ok], y[ok], scale[ok], yaw[ok]
        ok = ~s.flooded(x, y) & ~s.doubled(mesh, x, y)
        x, y, scale, yaw = x[ok], y[ok], scale[ok], yaw[ok]
        r = foot * scale
        z = np.min([s.ground(x + a * r, y + b * r) for a, b in ((0, 0), (1, 0), (-1, 0), (0, 1), (0, -1))], axis=0) - 0.03
        self.out.setdefault(mesh, []).append(np.column_stack([x, y, z, yaw, np.round(scale, 2)]))
        return len(x)

    def off_roads(self, x, y, gap):
        ok = np.ones(len(x), bool)
        for _, half, pts in self.s.paths:
            for a, b in zip(pts, pts[1:]):
                lo, hi = np.minimum(a, b) - half - 2, np.maximum(a, b) + half + 2
                m = np.flatnonzero((x > lo[0]) & (x < hi[0]) & (y > lo[1]) & (y < hi[1]))
                ok[m] &= segment_distance(x[m], y[m], a, b) > half + gap
        return ok

    def free(self, mesh, x, y, foot):
        """Off trunks, rocks and props, the overlay's scenes, arrivals and signs; tall plants off the islanders' walks."""
        s = self.s
        if not hasattr(self, "_blocks"):
            grid = defaultdict(list)
            things = [(o, z0, z1, 0.0 if m not in SOFT else -0.25) for m, o, z0, z1 in s.props]
            things += [(it.box, it.z, it.top, 0.25 if it.mesh in LEAN else 0.05) for it in self.ck.placed]
            things += [(Box(p.x, p.y, 0, (-0.6, -0.6), (0.6, 0.6)), p.z, p.z + 1.8, 0.0) for p in self.ck.people]
            for o, z0, z1, pad in things:
                for a in range(int((o.c[0] - o.r - 1) // 8), int((o.c[0] + o.r + 1) // 8) + 1):
                    for b in range(int((o.c[1] - o.r - 1) // 8), int((o.c[1] + o.r + 1) // 8) + 1):
                        grid[a, b].append((o, pad))
            self._blocks = grid
        ok = np.ones(len(x), bool)
        P = np.column_stack([x, y])
        cells = defaultdict(list)
        for k, c in enumerate(zip((x // 8).astype(int).tolist(), (y // 8).astype(int).tolist())):
            if c in self._blocks:
                cells[c].append(k)
        for c, k in cells.items():
            k = np.array(k)
            for o, pad in self._blocks[c]:
                ok[k] &= o.gap(P[k]) > foot + pad
        for p, r, name in s.spots:
            reach = 1.6 if "arrival" in name or "start" in name else 0.9
            m = np.abs(s.ground(p[0], p[1]) - p[2]) < 3.0
            if m:
                ok &= np.hypot(x - p[0], y - p[1]) > reach
        if mesh in self.TALL:
            for a, line, _ in s.walks:
                m = np.flatnonzero(np.hypot(x - a[0], y - a[1]) < 40)
                for q in line if len(m) else ():
                    ok[m] &= segment_distance(x[m], y[m], a, q) > 0.6 + foot
        return ok

    def spaced(self, mesh, x, y, gap):
        """Greedy: a plant stays when none of its kind, older ones of the layout included, stands closer than gap."""
        if not hasattr(self, "_taken"):
            self._taken = defaultdict(list)
            for px, py in self.s.clumps:
                self._taken[int(px // 2), int(py // 2)].append((px, py))
        grid, g2 = self._taken, gap * gap
        ok = np.zeros(len(x), bool)
        for k, (px, py) in enumerate(zip(x.tolist(), y.tolist())):
            a, b = int(px // 2), int(py // 2)
            if any((px - q) ** 2 + (py - r) ** 2 < g2 for i in (a - 1, a, a + 1) for j in (b - 1, b, b + 1) for q, r in grid.get((i, j), ())):
                continue
            grid[a, b].append((px, py))
            ok[k] = True
        return ok

    def clusters(self, density, size, spread):
        """Centres thrown with `density`, then size[0]..size[1] plants round each; returns x, y and the centre's number."""
        cx, cy = self.throw(density)
        n = self.rng.integers(size[0], size[1] + 1, len(cx))
        who = np.repeat(np.arange(len(cx)), n)
        a = self.rng.random(len(who)) * 2 * math.pi
        d = np.sqrt(self.rng.random(len(who))) * spread * np.sqrt(n[who] / size[1])
        return cx[who] + np.cos(a) * d, cy[who] + np.sin(a) * d, who

    # -------------------------------------------------------------- the planting
    def grow_all(self):
        rng, x, y = self.rng, self.x, self.y
        drift, wide, tint = Noise(rng, 9.0), Noise(rng, 34.0), Noise(rng, 55.0)
        patch = smooth(0.42, 0.72, 0.62 * drift(x, y) + 0.38 * wide(x, y))
        verge = smooth(0.0, 0.9, self.verge) * (1 - smooth(3.0, 8.0, self.verge))
        bank = smooth(0.0, 0.8, self.bank) * (1 - smooth(2.5, 7.0, self.bank))
        bank = np.maximum(bank, 0.8 * self.lakeside)
        alive = (self.turf > 0.2) & (self.g > 2.0)
        open_turf = self.turf * alive

        # bushes first, then flowers, so the grass closes up round them
        d = open_turf * (0.0028 * self.lawn + 0.0045 * self.edge * (self.lawn > 0) + 0.004 * bank + 0.0035 * smooth(2.5, 4.0, self.verge) * (1 - smooth(6, 9, self.verge)))
        bx, by, who = self.clusters(d, (1, 3), 2.0)
        kind = rng.random(int(who.max()) + 1 if len(who) else 1)[who] < 0.45
        self.plant("SM_Bush_A", bx[kind], by[kind])
        self.plant("SM_Bush_B", bx[~kind], by[~kind])
        d = open_turf * (0.0062 * verge + 0.006 * self.edge * (self.lawn > 0) + 0.0048 * self.lawn + 0.0035 * bank) * (0.35 + 1.3 * wide(x, y))
        fx, fy, who = self.clusters(d, (3, 9), 2.3)
        first = np.unique(who, return_index=True)[1]
        colour = np.zeros(int(who.max()) + 1, int)              # neighbouring drifts tend to one colour
        colour[who[first]] = (tint(fx[first], fy[first]) * 7.0 + rng.random(len(first)) * 0.9).astype(int) % 4
        for k, mesh in enumerate(self.FLOWERS):
            m = colour[who] == k
            self.plant(mesh, fx[m], fy[m])

        d = alive * (0.05 + self.forest) * (0.24 * verge + 0.26 * bank + 0.14 * self.lawn) * (0.3 + 1.2 * patch)
        self.plant("SM_Fern_A", *self.throw(d))
        d = open_turf * (0.03 + 0.97 * patch) * (1.5 * verge + 0.90 * bank + 0.95 * self.edge * (self.lawn > 0) + 1.35 * self.lawn) * (1 - 0.6 * self.forest)
        self.plant(self.GRASS, *self.throw(d))
        # stones: scattered along the road edges and banks, a few on the beach and up the volcano
        d = alive * (0.030 * smooth(0, .3, self.verge) * (1 - smooth(0.8, 3.5, self.verge)) + 0.05 * bank) * (0.3 + 1.4 * wide(x, y))
        self.plant("SM_Pebbles_A", *self.throw(d), ground=("rock", "ash"))
        beach = (self.sand > 0.4) & (self.g > 1.3) & (self.g < 6.0)
        px, py, _ = self.clusters(beach * 0.0022 * (0.2 + 1.6 * wide(x, y)), (2, 6), 1.6)
        self.plant("SM_Pebbles_A", px, py, ground=("rock", "sand"))
        high = (self.verge < 9) & (self.verge > 0) & (self.turf < 0.3) & (self.sand < 0.2) & (self.g > 60)
        px, py, _ = self.clusters(high * 0.012, (2, 6), 1.8)
        self.plant("SM_Pebbles_A", px, py, ground=("rock", "ash"))
        # the last tufts before the sand
        dune = (self.sand > 0.12) & (self.sand < 0.6) & (self.g > 2.2) & (self.g < 9)
        px, py, _ = self.clusters(dune * 0.012 * (0.2 + 1.6 * patch), (3, 7), 1.5)
        self.plant(self.GRASS, px, py, ground=("sand",))
        return {k: np.concatenate(v) for k, v in self.out.items()}


# --------------------------------------------------------------------------- the overlay
def lean_angles(yaw, k):
    """Unreal (yaw, pitch, roll) of a thing turned by yaw that lies on ground rising by k = (dz/dx, dz/dy)."""
    up = np.array([-k[0], -k[1], 1.0])
    up /= np.linalg.norm(up)
    fwd = np.array([math.cos(math.radians(yaw)), math.sin(math.radians(yaw)), 0.0])
    fwd -= up * (fwd @ up)
    fwd /= np.linalg.norm(fwd)
    m = np.column_stack([fwd, np.cross(up, fwd), up])
    y, p, r = groundfit.ue_rotator(m[None])
    return round(float(y[0]), 1), round(float(p[0]), 1), round(float(r[0]), 1)


def cull_of(site, mesh):
    """Draw distances of a prop only the overlay uses, by its size."""
    lo, hi = site.bounds(mesh)[0]
    size = float(np.max(hi - lo))
    return [6000, 9000] if size < 0.7 else [9000, 14000] if size < 1.6 else [16000, 24000]


def overlay(ck, cover):
    """dressing.json's content."""
    site, layout = ck.s, ck.s.layout
    groups, lights, emitters, interacts = {}, [], [], []
    for it in ck.placed:
        native = layout["instances"].get(it.mesh)
        if it.mesh.startswith("SM_Int_") or (native and native.get("cull") == [6000, 9000]):
            key = it.mesh + "__outdoor"                          # the indoor group keeps its short draw distance
        else:
            key = it.mesh
        if key not in groups:
            groups[key] = {"items": []}
            if key not in layout["instances"]:
                flat = it.mesh in FLAT or site.bounds(it.mesh)[1] is None
                groups[key] = dict(mesh=it.mesh, folder="Props", collision=not flat, cull=cull_of(site, it.mesh), shadow=True, items=[])
        yaw, lean = ue_yaw(it.yaw), []
        if it.mesh in LEAN:
            yaw, pitch, roll = lean_angles(it.yaw, it.lean or (0.0, 0.0))
            lean = [pitch + 0.0, roll + 0.0]
        p = ue((it.x, it.y, it.z))
        groups[key]["items"].append(p + [yaw, round(it.scale, 2)] + lean)
        if it.mesh in LAMPS:
            up, colour, power, radius = LAMPS[it.mesh]
            lights.append(dict(loc=ue((it.x, it.y, it.z + up)), color=list(colour), intensity=power, radius=radius * 100, night_only=True, shadows=False))
        if it.mesh == "SM_Campfire":
            up, colour, power, radius = FIRE_LIGHT
            lights.append(dict(loc=ue((it.x, it.y, it.z + up)), color=list(colour), intensity=power, radius=radius * 100, night_only=True, shadows=False))
            emitters.append(dict(kind="sparks", loc=ue((it.x, it.y, it.z + 0.3)), scale=0.35, rate=1.0))
            emitters.append(dict(kind="smoke", loc=ue((it.x, it.y, it.z + 0.7)), scale=0.3, rate=0.6))
        if it.mesh == "SM_NoticeBoard":
            title, text = S.BOARDS[it.scene.name]
            interacts.append(dict(kind="info", loc=ue((it.x, it.y, it.z)), yaw=ue_yaw(it.yaw), title=title, text=text, radius=260.0, group=it.scene.area))
    for mesh, pts in cover.items():
        g = groups.setdefault(mesh, {"items": []})
        for x, y, z, yaw, scale in pts.tolist():
            g["items"].append([round(x * 100), round(-y * 100), round(z * 100), int(-yaw), round(scale, 2)])
    for kind, x, y, up, scale, rate in S.AIR:
        emitters.append(dict(kind=kind, loc=ue((x, y, site.support(x, y)[0] + up)), scale=scale, rate=rate))
    specials = []
    for area, kind, x, y, up, radius, height, count in S.FLOCKS:
        specials.append(dict(kind="birds", loc=ue((x, y, float(site.ground(x, y)) + up)), yaw=0.0, group=area,
                             props=dict(radius=radius * 100.0, height=height * 100.0, count=count, kind=kind)))
    npcs = []
    for p in ck.people:
        q = p.spec
        npcs.append(dict(loc=ue((p.x, p.y, p.z + R.NPC_Z)), yaw=ue_yaw(p.yaw), dorm=q["dorm"], wander=0.0, group=p.scene.area, points=[],
                         cast=q["cast"], scale=q["scale"], tint=q["tint"], name=q["name"], lines=q["lines"], hair=q["hair"]))
    return dict(version=1, units="cm, Unreal axes (as layout.json)", generator="Tools/dress_island.py", instances=dict(sorted(groups.items())),
                lights=lights, emitters=emitters, specials=specials, interacts=interacts, npcs=npcs)


def write(data, path):
    """One instance per line would make 60 000 lines and one line for all cannot be compared: a line per group."""
    parts = []
    for key, value in data.items():
        if key == "instances":
            rows = [f"  {json.dumps(k)}: {json.dumps(v, separators=(',', ':'))}" for k, v in value.items()]
            parts.append(' "instances": {\n' + ",\n".join(rows) + "\n }")
        elif isinstance(value, list):
            rows = [f"  {json.dumps(v, ensure_ascii=True)}" for v in value]
            parts.append(f" {json.dumps(key)}: [\n" + ",\n".join(rows) + "\n ]" if rows else f" {json.dumps(key)}: []")
        else:
            parts.append(f" {json.dumps(key)}: {json.dumps(value)}")
    part = Path(path).with_suffix(".part")                       # a level build may read the old file at this moment
    part.write_text("{\n" + ",\n".join(parts) + "\n}\n", encoding="utf-8", newline="\n")
    os.replace(part, path)


def density_report(site, cover, placed):
    """[(where, plantable m2, {kind: plants added}, added per 100 m2, already there per 100 m2, scene items)]: the
    grounds of each location (90 m round its centre and 40 m round its arrival), then the verges of each road (8 m)."""
    kinds = {"grass": ("SM_GrassClump_A",), "fern": ("SM_Fern_A",), "flower": Cover.FLOWERS, "bush": ("SM_Bush_A", "SM_Bush_B"), "stone": ("SM_Pebbles_A",)}
    new = {k: np.concatenate([cover[m][:, :2] for m in ms if m in cover] or [np.zeros((0, 2))]) for k, ms in kinds.items()}
    old = np.concatenate([site.clumps] + [box.c[None] for mesh, box, _, _ in site.props if mesh in SOFT])
    things = np.array([(it.x, it.y) for it in placed]).reshape(-1, 2)
    step = 2.0

    def row(name, inside, x0, y0, x1, y1):
        x, y = np.meshgrid(np.arange(x0, x1, step) + step / 2, np.arange(y0, y1, step) + step / 2)
        x, y = x[inside(x, y)], y[inside(x, y)]
        w = splat_weights(site, x, y)
        land = (w[:, 0] + w[:, 1] + w[:, 2] + w[:, 3] + w[:, 4] + w[:, 6] < 0.4) & ~site.wet(x, y) & (site.slope(x, y) < 34)
        m2 = max(float(land.sum()) * step * step, 1.0)
        n = {k: int(inside(p[:, 0], p[:, 1]).sum()) for k, p in new.items()}
        return (name, int(m2), n, 100.0 * sum(n.values()) / m2, 100.0 * int(inside(old[:, 0], old[:, 1]).sum()) / m2,
                int(inside(things[:, 0], things[:, 1]).sum()))

    rows = []
    for z in site.layout["zones"]:
        if z["id"] not in C.LOCATIONS:                            # rooms and towers inside the same grounds
            continue
        a, c = R.from_ue(z["spawn"]["loc"])[:2], R.from_ue(z["center"])[:2]
        lo, hi = np.minimum(a - 40, c - 90), np.maximum(a + 40, c + 90)
        rows.append(row(z["id"], lambda x, y, a=a, c=c: (np.hypot(x - a[0], y - a[1]) < 40) | (np.hypot(x - c[0], y - c[1]) < 90), *lo, *hi))
    for name, half, pts in site.paths:
        def verge(x, y, half=half, pts=pts):
            d = np.min([segment_distance(x, y, a, b) for a, b in zip(pts, pts[1:])], axis=0) - half
            return (d > 0) & (d < 8)
        rows.append(row(name, verge, *(pts.min(0) - half - 8), *(pts.max(0) + half + 8)))
    return rows


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--check", action="store_true", help="check only, write nothing")
    ap.add_argument("--map", default=None, metavar="PNG", help="draw the whole island with everything placed")
    ap.add_argument("--window", nargs=4, default=None, metavar=("X", "Y", "R", "PNG"), help="draw a close-up")
    ap.add_argument("--no-cover", action="store_true", help="scenes only (quick look; writes nothing)")
    ap.add_argument("--suggest", nargs="?", const="", default=None, metavar="TEXT",
                    help="print the nearest anchors that would pass for the failing scenes (those with TEXT in their name or area)")
    args = ap.parse_args(argv)
    ck = Checker(Site())
    failed = []
    for sc in S.SCENES:
        items, people, bad = ck.scene(sc)
        if bad:
            failed.append((sc, bad))
        else:
            ck.accept(items, people)
    for sc, bad in failed:
        print(f"{sc.area} / {sc.name} ({sc.x}, {sc.y}, {sc.yaw}):")
        for b in bad:
            print(f"    {b}")
        if args.suggest is not None and (args.suggest in sc.name or args.suggest in sc.area):
            at = suggest(ck, sc)
            print(f"    suggest: {at}", flush=True)
            if at:
                ck.accept(*ck.scene(sc, at=at)[:2])
    print(f"{len(S.SCENES) - len(failed)}/{len(S.SCENES)} scenes stand, {len(ck.placed)} things, {len(ck.people)} people")
    names = {n.get("name") for n in ck.s.layout["npcs"]} | {n.get("display_name") for n in ck.s.w.world["spawns"].get("spawns", [])}
    twice = [n for n, k in Counter(p.spec["name"] for p in ck.people).items() if k > 1 or n in names]
    if twice:
        print(f"dress_island: these names are taken: {', '.join(twice)}")
    boards = [sc.name for sc in S.SCENES if "NoticeBoard@" in sc.items and sc.name not in S.BOARDS]
    if boards:
        print(f"dress_island: nothing to read on the board of: {', '.join(boards)}")
    failed = failed or twice or boards
    cover = {}
    if not failed and not args.no_cover:
        cover = Cover(ck).grow_all()
        print("cover: " + ", ".join(f"{k[3:]} {len(v)}" for k, v in cover.items()) + f" = {sum(map(len, cover.values()))}")
        print("  where            plantable m2 | plants per 100 m2: before + added | added | scene items")
        for name, m2, n, per, was, things in density_report(ck.s, cover, ck.placed):
            rate = f"{was:5.1f} + {per:5.1f}" if m2 >= 200 else f"{'-':>5s} + {'-':>5s}"      # paving, sand or rock: no lawn to speak of
            print(f"  {name:15s} {m2:7d} | {rate} | {', '.join(f'{v} {k}' for k, v in n.items())} | {things}")
        data = overlay(ck, cover)
        dressing.merge(ck.s.layout, data, ck.s.w.assets)            # the editor's own check, before anything is written
        if not args.check:
            path = Path(R.SRC) / "Data" / dressing.FILE
            write(data, path)
            print(f"{path}: {path.stat().st_size / 1e6:.2f} MB, {sum(len(g['items']) for g in data['instances'].values())} instances, "
                  f"{len(data['lights'])} lights, {len(data['emitters'])} emitters, {len(data['npcs'])} people")
    if args.window:
        x, y, r = map(float, args.window[:3])
        draw(ck.s, args.window[3], x, y, r, ck.placed, ck.people, cover)
    if args.map:
        island_map(ck, cover, args.map)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
