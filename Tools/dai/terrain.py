"""
Island terrain generator.

Produces (all cached in Tools/.cache and exported to SourceAssets):
  * heightfield (FIELD_RES^2 float32, metres)          -> Heightmap/T_IslandHeight16.png (UE Landscape)
  * splat weights (SPLAT_RES^2, 7 layers + implicit grass) -> Textures/T_TerrainSplatA/B.png
  * colour map (baked albedo, preview + UE macro tint)   -> Textures/T_TerrainColor.png
  * forest density map                                    (used by layout scatter)
  * path profiles (polyline + heights)                    (used by layout for lamps / ribbons)
  * terrain chunk meshes                                  -> Meshes/Terrain/SM_Terrain_XX_YY.fbx

Array convention: field[row, col]; row 0 = north edge (y = +HALF), col 0 = west edge (x = -HALF).
"""

import math
import os

import numpy as np
import scipy                    # scipy.ndimage and scipy.interpolate load on first use: half a second for whoever only
                                # samples a finished terrain

from . import atomic, cache
from . import config as C
from . import jsonio, palette
from .shoreline import inlet_q, lake_q  # noqa: F401 - the lake's field (layout asks terrain.lake_q)

# --------------------------------------------------------------------------- helpers
STAMP_NAME = "terrain_cache.json"


def cache_stamp():
    """Current cache-configuration stamp: shapes / scaling the cached arrays rely on."""
    return {"field_res": int(C.FIELD_RES), "world_size": float(C.WORLD_SIZE)}


def write_cache_stamp():
    """Publish the stamp last, after every array cache, so a stamp proves a complete run."""
    jsonio.write_json(os.path.join(C.CACHE_DIR, STAMP_NAME), cache_stamp(), indent=1, sort_keys=True)


def check_cache(*required, fix="python Tools/build_island.py terrain"):
    """Refuse (StampedCacheError) unless Tools/.cache matches this build's configuration.

    Consumers of the *.npy terrain caches lived off existence checks alone: after a
    FIELD_RES / WORLD_SIZE change or an interrupted run, layout silently mixed
    mismatched resolutions into a finished-looking layout.json.  Runs are stamped
    on write (see write_cache_stamp); reads refuse anything they cannot verify.
    """
    cache.require_stamp(C.CACHE_DIR, STAMP_NAME, cache_stamp(), required,
                        subject="terrain caches", fix=fix)


def smoothstep(e0, e1, x):
    t = (x - e0) / (e1 - e0)
    if getattr(t, "ndim", 0) == 0:
        t = np.clip(t, 0.0, 1.0)
        return t * t * (3.0 - 2.0 * t)
    np.clip(t, 0.0, 1.0, out=t)                # in place: on a whole map a new array costs more than the sum in it
    k = t * -2.0
    k += 3.0
    t *= t
    t *= k
    return t


def lerp(a, b, t):
    return a + (b - a) * t


def grid(res):
    sp = C.WORLD_SIZE / (res - 1)
    xs = -C.HALF + np.arange(res, dtype=np.float64) * sp
    ys = C.HALF - np.arange(res, dtype=np.float64) * sp
    X, Y = np.meshgrid(xs, ys)
    return X.astype(np.float32), Y.astype(np.float32), sp


def window(X, Y, cx, cy, reach):
    """The part of the grid (row slice, column slice) that holds every point within `reach` metres of (cx, cy): what
    is local - a pad, a jetty, a bridge's end - need not be worked out for the whole island."""
    xs, ys = X[0], -Y[:, 0]
    c0, c1 = np.searchsorted(xs, cx - reach), np.searchsorted(xs, cx + reach, side="right")
    r0, r1 = np.searchsorted(ys, -cy - reach), np.searchsorted(ys, -cy + reach, side="right")
    return slice(int(r0), int(r1)), slice(int(c0), int(c1))


class Noise:
    """Smooth fractal noise on a res x res grid, ~unit variance, first octave features of `feature_m` metres.
    noise[rows, columns] works out that part of it."""

    def __init__(self, res, feature_m, octaves=5, persistence=0.5, seed=0):
        rng = np.random.default_rng(seed)
        self.u = np.linspace(0, 1, res)
        self.octaves = []                        # (amplitude, cells across, spline)
        amp, total = 1.0, 0.0
        cells = max(2, int(C.WORLD_SIZE / feature_m))
        for _ in range(octaves):
            g = rng.standard_normal((cells + 4, cells + 4))
            k = np.linspace(0, 1, cells + 4)
            self.octaves.append((amp, cells, scipy.interpolate.RectBivariateSpline(k, k, g, kx=3, ky=3)))
            total += amp * amp
            amp *= persistence
            cells *= 2
            if cells > res:
                break
        self.scale = math.sqrt(total)

    def __getitem__(self, part):
        rows, cols = self.u[part[0]], self.u[part[1]]
        out = np.zeros((len(rows), len(cols)), np.float32)
        for amp, cells, spl in self.octaves:
            v, u = (rows * cells + 2) / (cells + 3), (cols * cells + 2) / (cells + 3)
            for i in range(0, len(v), 64):       # (the spline answers in float64: a band at a time stays in the cache)
                out[i:i + 64] += amp * spl(v[i:i + 64], u).astype(np.float32)
        return out / self.scale


def fbm(res, feature_m, octaves=5, persistence=0.5, seed=0, part=np.s_[:, :]):
    """The whole field of a Noise, or the `part` (row slice, column slice) of it that is wanted."""
    return Noise(res, feature_m, octaves, persistence, seed)[part]


def sea_stack(res, part, dx, dy, radius, top, seed):
    """(height above the sea, metres to its foot) of a stack the surf has cut from the coast; 0 around it and 0 on it.
    Fluted walls with ledges, a summit that has come down on one side, and beside it a needle.
    dx, dy: metres from its middle; part: that part of the grid."""
    rng = np.random.default_rng(seed)
    turn = rng.uniform(0.0, 2.0 * math.pi)
    bulge = fbm(res, 26.0, 2, seed=seed, part=part)
    flutes = 1.0 - 2.0 * np.abs(np.clip(fbm(res, 11.0, 2, seed=seed + 1, part=part), -1.0, 1.0))      # sharp ribs
    lumps = fbm(res, 7.0, 2, seed=seed + 2, part=part)

    def pillar(x, y, r, tall, ledges, low):
        u = np.hypot(x, y) / r + 0.10 * bulge - (1.0 / r) * flutes
        wall = np.clip((1.0 - u) / 0.42, 0.0, 1.0)                  # 0 at the foot, 1 at the edge of the summit
        out = np.zeros_like(u)
        edges = np.linspace(0.0, 1.0, ledges + 1)
        shares = rng.dirichlet(np.full(ledges, 8.0))
        for a, b, share in zip(edges[:-1], edges[1:], shares):      # each course: a face, then a ledge that leans outwards
            out += share * (0.82 * smoothstep(a, a + 0.55 * (b - a), wall) + 0.18 * np.clip((wall - a) / (b - a), 0.0, 1.0))
        side = (x * math.cos(turn) + y * math.sin(turn)) / r + 0.15 * bulge
        out *= 1.0 - low * smoothstep(-0.05, 0.2, side)
        return tall * out + lumps * 0.8 * smoothstep(0.1, 0.4, out), np.maximum(u - 1.0, 0.0) * r

    a = turn + rng.uniform(-0.7, 0.7)
    reach = 1.5 * radius
    needle = pillar(dx - reach * math.cos(a), dy - reach * math.sin(a), 0.4 * radius, 0.6 * top, 2, 0.0)
    stack = pillar(dx, dy, radius, top, 3, 0.34)
    return np.maximum(stack[0], needle[0]), np.minimum(stack[1], needle[1])


SPLAT_ROWS = 64          # rows of the splat grid worked on at a time


def enlarge(a, n):
    """scipy.ndimage.zoom(a, n / len(a), order=1), to the bit, for a square float32 map: two rows of `a` serve several
    rows of the result, so they are spread over its columns once."""
    m = a.shape[0]
    at = np.arange(n) * ((m - 1) / (n - 1))
    i0 = np.floor(at).astype(int)
    i1 = np.minimum(i0 + 1, m - 1)
    t1 = at - i0
    t0 = 1.0 - t1
    out = np.empty((n, n), np.float32)
    row = None
    for i, (r, below, v0, v1) in enumerate(zip(i0.tolist(), i1.tolist(), t0.tolist(), t1.tolist())):
        if r != row:
            row, north, south = r, a[r].astype(np.float64), a[below].astype(np.float64)
            nw, ne, sw, se = north[i0], north[i1], south[i0], south[i1]
        out[i] = nw * v0 * t0 + ne * v0 * t1 + sw * v1 * t0 + se * v1 * t1
    return out


def soften(a, sigma, tile=64):
    """scipy.ndimage.gaussian_filter(a, sigma, mode="nearest"), to the bit, for a square map that is mostly flat: a
    splat layer is 0 on most of the island and the sea bed is one value. A tile that is one value together with its
    neighbours stays one, whatever that is after the filter's rounding; only the others are filtered."""
    n = a.shape[0] // tile
    if a.shape != (n * tile, n * tile):
        return scipy.ndimage.gaussian_filter(a, sigma, mode="nearest")
    halo = int(4.0 * sigma + 0.5)                    # (the filter's own reach)
    tiles = a.reshape(n, tile, n, tile)
    around = np.pad(tiles.min(axis=(1, 3)), 1, mode="edge"), np.pad(tiles.max(axis=(1, 3)), 1, mode="edge")
    low = np.min([around[0][i:i + n, j:j + n] for i in range(3) for j in range(3)], axis=0)
    high = np.max([around[1][i:i + n, j:j + n] for i in range(3) for j in range(3)], axis=0)
    flat, value = low == high, {}
    out = np.empty_like(a)
    for i in range(n):
        rows = slice(i * tile, (i + 1) * tile)
        r0, r1 = max(rows.start - halo, 0), min(rows.stop + halo, n * tile)
        j = 0
        while j < n:
            k = j + 1
            while k < n and flat[i, k] == flat[i, j] and not (flat[i, j] and low[i, k] != low[i, j]):
                k += 1
            cols = slice(j * tile, k * tile)
            if flat[i, j]:
                v = low[i, j]
                if v not in value:
                    value[v] = scipy.ndimage.gaussian_filter(np.full((1, 1), v), sigma, mode="nearest")[0, 0]
                out[rows, cols] = value[v]
            else:
                c0, c1 = max(cols.start - halo, 0), min(cols.stop + halo, n * tile)
                part = scipy.ndimage.gaussian_filter(a[r0:r1, c0:c1], sigma, mode="nearest")
                out[rows, cols] = part[rows.start - r0:rows.stop - r0, cols.start - c0:cols.stop - c0]
            j = k
    return out


def periodic_spline(points):
    """points: [(deg, value)] covering [0, 360). Returns f(theta_rad_array)."""
    pts = sorted(points)
    xs = [p[0] for p in pts] + [pts[0][0] + 360.0]
    ys = [p[1] for p in pts] + [pts[0][1]]
    cs = scipy.interpolate.CubicSpline(xs, ys, bc_type="periodic")
    def f(theta):
        d = np.degrees(theta) % 360.0
        return cs(d)
    return f


def road_has_ribbon(p):
    """Paved roads get a ribbon mesh (layout.road_ribbon) that lays their stone; the breakwater is a structure
    of its own."""
    return p["surface"] == "paved" and p["id"] != "breakwater"


def _segments(X, Y, pts, max_dist):
    """[(ax, ay, bx, by, arc length at a, length, r0, r1, c0, c1)]: a polyline's segments, each with the box of the
    grid that polyline_distance looks at for it."""
    out, acc = [], 0.0
    x0g, y0g = X[0, 0], Y[0, 0]
    sp = X[0, 1] - X[0, 0]
    for (ax, ay), (bx, by) in zip(pts, pts[1:]):
        seg_len = math.hypot(bx - ax, by - ay)
        # bounding box in grid indices
        minx, maxx = min(ax, bx) - max_dist, max(ax, bx) + max_dist
        miny, maxy = min(ay, by) - max_dist, max(ay, by) + max_dist
        c0 = max(0, int((minx - x0g) / sp))
        c1 = min(X.shape[1], int((maxx - x0g) / sp) + 2)
        r0 = max(0, int((y0g - maxy) / sp))
        r1 = min(X.shape[0], int((y0g - miny) / sp) + 2)
        if c1 > c0 and r1 > r0:
            out.append((ax, ay, bx, by, acc, seg_len, r0, r1, c0, c1))
        acc += seg_len
    return out


def _extent(segments):
    """The box round all the segments' boxes: (r0, r1, c0, c1)."""
    r0, r1, c0, c1 = zip(*(s[6:] for s in segments)) if segments else ((0,), (0,), (0,), (0,))
    return min(r0), max(r1), min(c0), max(c1)


def _nearest_segment(X, Y, segments, box, arc=True):
    """(dist, s) of polyline_distance within `box` (r0, r1, c0, c1) of the grid; s is None unless `arc`."""
    top, bottom, left, right = box
    dist = np.full((bottom - top, right - left), np.inf, np.float32)
    s_out = np.zeros(dist.shape, np.float32) if arc else None
    for ax, ay, bx, by, acc, seg_len, r0, r1, c0, c1 in segments:
        r0, r1, c0, c1 = max(r0, top), min(r1, bottom), max(c0, left), min(c1, right)
        if r0 >= r1 or c0 >= c1:
            continue
        xs = X[r0:r1, c0:c1]
        ys = Y[r0:r1, c0:c1]
        dx, dy = bx - ax, by - ay
        L2 = max(dx * dx + dy * dy, 1e-9)
        t = np.clip(((xs - ax) * dx + (ys - ay) * dy) / L2, 0.0, 1.0)
        px = ax + t * dx
        py = ay + t * dy
        d = np.hypot(xs - px, ys - py)
        part = np.s_[r0 - top:r1 - top, c0 - left:c1 - left]
        sub = dist[part]
        if arc:
            np.copyto(s_out[part], acc + t * seg_len, where=d < sub)
        np.minimum(sub, d, out=sub)
    return dist, s_out


def polyline_distance(X, Y, pts, max_dist, crop=False):
    """Distance from grid points to a polyline + arc-length parameter (metres); inf farther away than max_dist or
    so. Returns (dist, s), or with crop (dist, s, (row slice, column slice)): only the part round the line."""
    segments = _segments(X, Y, pts, max_dist)
    r0, r1, c0, c1 = box = _extent(segments) if crop else (0, X.shape[0], 0, X.shape[1])
    dist, s = _nearest_segment(X, Y, segments, box)
    return (dist, s, (slice(r0, r1), slice(c0, c1))) if crop else (dist, s)


def resample_polyline(pts, step):
    out = [pts[0]]
    for i in range(len(pts) - 1):
        ax, ay = pts[i]
        bx, by = pts[i + 1]
        L = math.hypot(bx - ax, by - ay)
        n = max(1, int(L / step))
        for k in range(1, n + 1):
            t = k / n
            out.append((ax + (bx - ax) * t, ay + (by - ay) * t))
    return out


def solve_profile(raw, ds, grade, z0=None, z1=None, smooth=4, floor=0.6, lower=None):
    """Longitudinal road profile: as close to the ground `raw` (sampled every `ds` m) as the grade limit allows.

    z0 / z1 fix the ends (a pad, a quay or the road this one branches off). The old solver smoothed and
    clamped the profile freely and then blended its last 12 m onto the ground - so a road arriving 10 m below
    its pad ended in a wall (the plaza entrance of the main road was a 120 % ramp). Here the ends are hard
    constraints: the profile stays inside the cone every fixed end allows (z_end +- grade * distance), so the
    climb is spread over the approach as an embankment or a cutting, and no pitch exceeds `grade`.
    `lower`: optional per-sample minimum (bridge decks must clear the water).  Returns (profile, grade used):
    the limit is raised just enough when the two fixed ends are further apart in height than it allows."""
    n = len(raw)
    prof = np.asarray(raw, np.float64).copy()
    s = np.arange(n, dtype=np.float64) * ds
    total = max(s[-1], ds)
    g = float(grade)
    if z0 is not None and z1 is not None:
        g = max(g, abs(z1 - z0) / total * 1.04)
    for _ in range(max(int(smooth), 0)):
        prof = scipy.ndimage.uniform_filter1d(prof, size=21, mode="nearest")
    if lower is not None:
        prof = np.maximum(prof, lower)
    prof = np.maximum(prof, floor)
    step = g * ds

    def cone(p):
        if z0 is not None:
            p = np.clip(p, z0 - g * s, z0 + g * s)
        if z1 is not None:
            p = np.clip(p, z1 - g * (total - s), z1 + g * (total - s))
        return p

    def limit(p):
        # Lipschitz envelope: lower every point to what its neighbours can reach, then raise the pits. A cut is
        # preferred over a fill at a crest and the other way round in a dip, which is what a road builder does.
        up = p.copy()
        for i in range(1, n):
            up[i] = min(up[i], up[i - 1] + step)
        for i in range(n - 2, -1, -1):
            up[i] = min(up[i], up[i + 1] + step)
        lo = p.copy()
        for i in range(1, n):
            lo[i] = max(lo[i], lo[i - 1] - step)
        for i in range(n - 2, -1, -1):
            lo[i] = max(lo[i], lo[i + 1] - step)
        return 0.5 * (up + lo)

    for _ in range(6):
        prof = cone(prof)
        prof = limit(prof)
        if lower is not None:
            prof = np.maximum(prof, lower)
    # round the kinks into vertical curves (an average of g-Lipschitz profiles is g-Lipschitz), then the exact
    # pass: back into the cones of the fixed ends and one clamp along the profile
    for _ in range(2):
        prof = scipy.ndimage.uniform_filter1d(prof, size=9, mode="nearest")
    prof = cone(np.maximum(prof, floor))
    for i in range(1, n):
        prof[i] = np.clip(prof[i], prof[i - 1] - step, prof[i - 1] + step)
    if lower is not None and (prof < lower - 1e-9).any():
        # a bridge deck must clear the water: raise the profile there and let the approaches climb to it
        prof = np.maximum(prof, lower)
        for i in range(1, n):
            prof[i] = max(prof[i], prof[i - 1] - step)
        for i in range(n - 2, -1, -1):
            prof[i] = max(prof[i], prof[i + 1] - step)
    return prof, g


def segment_crossings(a_pts, b_pts):
    """Intersections of two 2D polylines: [(i, t, j, u, x, y)] - segment i of a at fraction t meets segment j
    of b at fraction u."""
    out = []
    a = np.asarray(a_pts, np.float64)[:, :2]
    b = np.asarray(b_pts, np.float64)[:, :2]
    for i in range(len(a) - 1):
        p, r = a[i], a[i + 1] - a[i]
        lo, hi = np.minimum(a[i], a[i + 1]), np.maximum(a[i], a[i + 1])
        q, e = b[:-1], b[1:] - b[:-1]
        near = ((np.maximum(q[:, 0], b[1:, 0]) >= lo[0]) & (np.minimum(q[:, 0], b[1:, 0]) <= hi[0])
                & (np.maximum(q[:, 1], b[1:, 1]) >= lo[1]) & (np.minimum(q[:, 1], b[1:, 1]) <= hi[1]))
        for j in np.nonzero(near)[0]:
            den = r[0] * e[j, 1] - r[1] * e[j, 0]
            if abs(den) < 1e-12:
                continue
            w = q[j] - p
            t = (w[0] * e[j, 1] - w[1] * e[j, 0]) / den
            u = (w[0] * r[1] - w[1] * r[0]) / den
            if 0.0 <= t < 1.0 and 0.0 <= u < 1.0:
                out.append((i, float(t), int(j), float(u), float(p[0] + r[0] * t), float(p[1] + r[1] * t)))
    return out


# River cross-section (see Terrain.carve_rivers): a flat bed half a metre wider than the nominal water
# half-width, banks rising from the bed at BANK_SLOPE - so the water's edge lies WATER_MARGIN outside it.
BANK_SLOPE = 0.6
BED_EXTRA = 0.5
BRIDGE_CLEARANCE = {"paved": 2.3, "dirt": 1.8, "boardwalk": 1.8}
# A paved road gets a ribbon mesh laid on the terrain, so its bed is level across the ribbon plus one full
# terrain mesh cell (diagonal) and the reach of the final blur: every triangle under the ribbon then lies in
# the road's plane. Trails are only painted on the ground and keep a narrow bench.
ROAD_FLAT_EXTRA = {"paved": 5.0, "dirt": 1.5, "boardwalk": 1.5}
BRIDGE_ABUTMENT = 4.6      # m a deck runs on beyond the top of the bank (> one mesh cell diagonal)


class Field:
    """Bilinear sampler over a [row, col] array covering the world domain."""

    def __init__(self, arr):
        self.a = arr
        self.res = arr.shape[0]
        self.sp = C.WORLD_SIZE / (self.res - 1)
        self._cell = memoryview(arr)

    def at(self, x, y):
        """self(x, y) for one point, as a float: the same sums without numpy, which takes ten times as long to
        handle a single number. The layout asks for hundreds of thousands of them."""
        fc = min(max((float(x) + C.HALF) / self.sp, 0.0), self.res - 1.001)
        fr = min(max((C.HALF - float(y)) / self.sp, 0.0), self.res - 1.001)
        c0, r0 = int(fc), int(fr)
        tc, tr = fc - c0, fr - r0
        a = self._cell
        return (a[r0, c0] * (1 - tc) * (1 - tr) + a[r0, c0 + 1] * tc * (1 - tr)
                + a[r0 + 1, c0] * (1 - tc) * tr + a[r0 + 1, c0 + 1] * tc * tr)

    def __call__(self, x, y):
        if isinstance(x, float) and isinstance(y, float):
            return np.float64(self.at(x, y))
        x = np.asarray(x, np.float64)
        y = np.asarray(y, np.float64)
        fc = np.clip((x + C.HALF) / self.sp, 0, self.res - 1.001)
        fr = np.clip((C.HALF - y) / self.sp, 0, self.res - 1.001)
        c0 = np.floor(fc).astype(int)
        r0 = np.floor(fr).astype(int)
        tc = fc - c0
        tr = fr - r0
        a = self.a
        v = (a[r0, c0] * (1 - tc) * (1 - tr) + a[r0, c0 + 1] * tc * (1 - tr)
             + a[r0 + 1, c0] * (1 - tc) * tr + a[r0 + 1, c0 + 1] * tc * tr)
        return v

    def grid(self, x, y):
        """self() at every (row's y, column's x) of a grid, as float32, from one row of x and one column of y."""
        x, y = np.asarray(x, np.float64), np.asarray(y, np.float64)
        fc = np.clip((x + C.HALF) / self.sp, 0, self.res - 1.001)
        fr = np.clip((C.HALF - y) / self.sp, 0, self.res - 1.001)
        c0, r0 = np.floor(fc).astype(int), np.floor(fr).astype(int)
        tc, tr = fc - c0, fr - r0
        out = np.empty((len(y), len(x)), np.float32)
        west, east = 1 - tc, tc
        for i, (r, t) in enumerate(zip(r0.tolist(), tr.tolist())):
            north, south = self.a[r], self.a[r + 1]
            out[i] = (north[c0] * west * (1 - t) + north[c0 + 1] * east * (1 - t)
                      + south[c0] * west * t + south[c0 + 1] * east * t)
        return out

    def normal(self, x, y, eps=1.5):
        hx = (self(x + eps, y) - self(x - eps, y)) / (2 * eps)
        hy = (self(x, y + eps) - self(x, y - eps)) / (2 * eps)
        n = np.stack([-hx, -hy, np.ones_like(hx)], axis=-1)
        return n / np.linalg.norm(n, axis=-1, keepdims=True)


def mesh_step():
    """Heightfield samples per terrain mesh quad (the mesh is coarser than the field)."""
    return (C.FIELD_RES - 1) // C.MESH_QUADS


def mesh_diagonals(hs):
    """Which way every terrain quad is split: True = north-west -> south-east, False = north-east ->
    south-west. hs[row, col] are the mesh vertex heights (row 0 = north). The diagonal joins the two corners
    closer in height, so a crease (a road edge, a river bank, a pad rim) runs along the triangles instead of
    being sawn into teeth across them. terrain_mesh.build_chunks exports exactly these triangles and
    MeshField samples them, so "the ground" means the same surface everywhere."""
    nw, ne, sw, se = hs[:-1, :-1], hs[:-1, 1:], hs[1:, :-1], hs[1:, 1:]
    return np.abs(nw - se) <= np.abs(ne - sw)


class MeshField:
    """The terrain as it is drawn and walked on: the triangles of the exported mesh, not the finer
    heightfield behind it. Everything that must sit *on the ground* (roads, bridges, props, plinths, people)
    samples this; between mesh vertices the heightfield and the mesh differ by decimetres at any crisp edge.
    `a` is the full-resolution heightfield (maps, statistics)."""

    def __init__(self, h):
        self.a = h
        st = mesh_step()
        self.hs = np.ascontiguousarray(h[::st, ::st]).astype(np.float64)
        self.n = self.hs.shape[0] - 1
        self.sp = C.WORLD_SIZE / self.n
        self.diag = mesh_diagonals(self.hs)
        self._corner, self._split = memoryview(self.hs), memoryview(self.diag)

    def at(self, x, y):
        """self(x, y) for one point, as a float (see Field.at)."""
        fc = min(max((float(x) + C.HALF) / self.sp, 0.0), self.n - 1e-9)
        fr = min(max((C.HALF - float(y)) / self.sp, 0.0), self.n - 1e-9)
        c, r = int(fc), int(fr)
        u, v = fc - c, fr - r
        hs = self._corner
        nw, ne, sw, se = hs[r, c], hs[r, c + 1], hs[r + 1, c], hs[r + 1, c + 1]
        if self._split[r, c]:
            return nw + (sw - nw) * v + (se - sw) * u if v >= u else nw + (ne - nw) * u + (se - ne) * v
        return (nw + (ne - nw) * u + (sw - nw) * v if u + v <= 1.0
                else se + (sw - se) * (1.0 - u) + (ne - se) * (1.0 - v))

    def __call__(self, x, y):
        if isinstance(x, float) and isinstance(y, float):
            return np.array(self.at(x, y))
        x = np.asarray(x, np.float64)
        y = np.asarray(y, np.float64)
        fc = np.clip((x + C.HALF) / self.sp, 0.0, self.n - 1e-9)
        fr = np.clip((C.HALF - y) / self.sp, 0.0, self.n - 1e-9)
        c = np.floor(fc).astype(int)
        r = np.floor(fr).astype(int)
        u, v = fc - c, fr - r                     # u: west -> east, v: north -> south
        hs = self.hs
        nw, ne, sw, se = hs[r, c], hs[r, c + 1], hs[r + 1, c], hs[r + 1, c + 1]
        # diagonal NW-SE: triangles (NW, SW, SE) below it and (NW, SE, NE) above it
        a = np.where(v >= u, nw + (sw - nw) * v + (se - sw) * u, nw + (ne - nw) * u + (se - ne) * v)
        # diagonal NE-SW: triangles (NW, SW, NE) and (SW, SE, NE)
        b = np.where(u + v <= 1.0, nw + (ne - nw) * u + (sw - nw) * v,
                     se + (sw - se) * (1.0 - u) + (ne - se) * (1.0 - v))
        return np.where(self.diag[r, c], a, b)


# --------------------------------------------------------------------------- pads

def pad_specs():
    L = C.LOCATIONS
    hx, hy, hhx, hhy = C.HARBOR_RECT
    return {
        "academy": dict(center=L["academy"]["pos"], r=(178.0, 140.0), yaw=0.0, h=34.0, falloff=70.0, shape="ellipse", paving=0.0),
        "plaza": dict(center=L["plaza"]["pos"], r=(100.0, 55.0), yaw=0.0, h=34.0, falloff=40.0, shape="rect", paving=1.0),
        "harbor": dict(center=(hx, hy), r=(hhx, hhy), yaw=0.0, h=3.0, falloff=40.0, shape="rect", land_mask=False, paving=1.0),
        "slifer": dict(center=L["slifer"]["pos"], r=(32.0, 52.0), yaw=0.0, h=None, falloff=22.0, shape="ellipse", dirt=0.7),
        "ra": dict(center=L["ra"]["pos"], r=(70.0, 55.0), yaw=L["ra"]["yaw"], h=None, falloff=45.0, shape="ellipse"),
        "obelisk_boys": dict(center=L["obelisk_boys"]["pos"], r=(105.0, 92.0), yaw=L["obelisk_boys"]["yaw"], h=None, h_add=8.0, falloff=70.0, shape="ellipse"),
        "obelisk_girls": dict(center=L["obelisk_girls"]["pos"], r=(80.0, 65.0), yaw=L["obelisk_girls"]["yaw"], h=33.0, falloff=50.0, shape="ellipse"),
        "abandoned": dict(center=L["abandoned"]["pos"], r=(55.0, 50.0), yaw=L["abandoned"]["yaw"], h=None, falloff=40.0, shape="ellipse", dirt=0.6),
        "gym": dict(center=L["gym"]["pos"], r=(78.0, 66.0), yaw=L["gym"]["yaw"], h=None, falloff=50.0, shape="ellipse", turf=1.0),
        "hotsprings": dict(center=L["hotsprings"]["pos"], r=(46.0, 40.0), yaw=L["hotsprings"]["yaw"], h=None, falloff=30.0, shape="ellipse", dirt=0.5),
        "waterfall": dict(center=L["waterfall"]["pos"], r=(26.0, 22.0), yaw=0.0, h=None, falloff=12.0, shape="ellipse"),
        # the volcano trail's end: a terrace cut into the 45 deg upper slope for the viewpoint deck and the foot
        # of the summit stair (the deck used to be half buried in the hillside)
        "volcano_view": dict(center=C.VOLCANO_VIEW, r=(7.0, 9.0), yaw=C.VOLCANO_VIEW_YAW, h=None, falloff=5.0,
                             shape="rect", dirt=0.6),
        # the villages: a levelled green with trodden ground between the cottages
        # Millbrook's green is level with the forest path that runs through it and with the bridge beside it
        "millbrook": dict(center=L["millbrook"]["pos"], r=L["millbrook"]["pad"], yaw=0.0, h=None, h_add=4.5,
                          falloff=34.0, shape="ellipse", dirt=0.35),
        "willow_pond": dict(center=L["willow_pond"]["pos"], r=L["willow_pond"]["pad"], yaw=0.0, h=None, h_add=5.0,
                            falloff=44.0, shape="ellipse", dirt=0.3),
        "fishers_cove": dict(center=L["fishers_cove"]["pos"], r=L["fishers_cove"]["pad"], yaw=0.0, h=None,
                             falloff=22.0, shape="ellipse", dirt=0.25),
    }


def pad_weight(X, Y, spec):
    cx, cy = spec["center"]
    rx, ry = spec["r"]
    a = math.radians(spec.get("yaw", 0.0))
    dx, dy = X - cx, Y - cy
    lx = dx * math.cos(a) + dy * math.sin(a)
    ly = -dx * math.sin(a) + dy * math.cos(a)
    f = spec["falloff"]
    if spec.get("shape") == "rect":
        ex = np.maximum(np.abs(lx) - rx, 0.0)
        ey = np.maximum(np.abs(ly) - ry, 0.0)
        d = np.hypot(ex, ey)
        core = 1.0 - smoothstep(0.0, f, d)
        inner = (d <= 0).astype(np.float32)
    else:
        q = np.sqrt((lx / rx) ** 2 + (ly / ry) ** 2)
        # convert normalised radius to an approximate metric distance outside the ellipse
        d = np.maximum(q - 1.0, 0.0) * min(rx, ry)
        core = 1.0 - smoothstep(0.0, f, d)
        inner = (q <= 1.0).astype(np.float32)
    return core.astype(np.float32), inner


def pad_window(X, Y, spec):
    """The part of the grid outside of which pad_weight is 0."""
    (rx, ry), f = spec["r"], spec["falloff"]
    reach = math.hypot(rx, ry) + f if spec.get("shape") == "rect" else max(rx, ry) * (1.0 + f / min(rx, ry))
    return window(X, Y, *spec["center"], reach + 1.0)


# --------------------------------------------------------------------------- main build

class Terrain:
    def __init__(self):
        self.res = C.FIELD_RES
        self.X, self.Y, self.sp = grid(self.res)
        self.h = None
        self.info = {}

    # ------------------------------------------------------------------ base shape
    def build(self, log=print):
        X, Y, sp = self.X, self.Y, self.sp
        res = self.res
        r = np.hypot(X, Y)
        th = np.arctan2(Y, X)

        coast_R = periodic_spline([
            (0, 1250), (12, 1215), (25, 1290), (40, 1420), (55, 1390), (70, 1265), (85, 1195),
            (100, 1180), (115, 1105), (130, 1015), (145, 1075), (160, 1220), (172, 1250), (185, 1125),
            (195, 1130), (205, 1065), (220, 1000), (232, 1085), (245, 1140), (258, 1065), (270, 1030),
            (282, 1050), (295, 1165), (310, 1110), (325, 1060), (340, 1150), (352, 1235)])
        cliff_f = periodic_spline([
            (0, 0.5), (25, 0.75), (55, 0.9), (85, 0.7), (110, 0.55), (130, 0.25), (150, 0.8), (172, 1.0),
            (200, 1.0), (220, 0.9), (240, 0.8), (255, 0.35), (270, 0.15), (285, 0.2), (295, 0.55),
            (310, 0.05), (325, 0.0), (340, 0.05), (352, 0.3)])
        cliff_h = periodic_spline([
            (0, 18), (45, 30), (90, 26), (135, 30), (180, 30), (200, 28), (225, 22), (260, 8),
            (300, 3), (330, 6)])

        log("  coast + base profile")
        n_coast = fbm(res, 260.0, octaves=5, seed=C.SEED + 1) * 48.0 + fbm(res, 60.0, 3, seed=C.SEED + 11) * 12.0
        R = coast_R(th) + n_coast
        land0 = r < R
        # guarantee solid ground around every location so coastline noise never eats a building
        for key, rad in (("slifer", 48.0), ("ra", 80.0), ("gym", 85.0), ("hotsprings", 60.0), ("cliffs", 40.0),
                         ("beach", 20.0), ("abandoned", 70.0)):
            px, py = C.LOCATIONS[key]["pos"]
            land0 |= np.hypot(X - px, Y - py) < rad
        d_in = scipy.ndimage.distance_transform_edt(land0).astype(np.float32) * sp
        d_out = scipy.ndimage.distance_transform_edt(~land0).astype(np.float32) * sp
        self.d_in, self.d_out = d_in, d_out
        cf = np.clip(cliff_f(th) + fbm(res, 300.0, 3, seed=C.SEED + 2) * 0.12, 0.0, 1.0).astype(np.float32)
        ch = cliff_h(th).astype(np.float32)
        self.cliff_factor = cf

        hills = (fbm(res, 420.0, 4, seed=C.SEED + 3) * 12.0 + fbm(res, 90.0, 3, seed=C.SEED + 4) * 2.8
                 + fbm(res, 22.0, 2, seed=C.SEED + 5) * 0.5)
        plateau = 20.0 + 16.0 * smoothstep(0.0, 650.0, d_in) + hills * smoothstep(0.0, 160.0, d_in)
        plateau_c = lerp(plateau, np.maximum(plateau, ch), cf)
        ramp = lerp(230.0, 16.0, cf)
        s = smoothstep(0.0, ramp, d_in)
        h_land = -0.2 + (plateau_c + 0.2) * s

        L = lerp(170.0, 30.0, cf)
        h_sea = C.SEA_FLOOR * (1.0 - np.exp(-d_out / L)) + fbm(res, 120.0, 3, seed=C.SEED + 6) * 2.5 * smoothstep(0, 80, d_out)
        h = np.where(land0, h_land, h_sea).astype(np.float32)

        # ------------------------------------------------------------------ volcano
        log("  volcano")
        vx, vy = C.VOLCANO_CENTER
        rv = np.hypot(X - vx, Y - vy)
        av = np.arctan2(Y - vy, X - vx)
        t = np.clip(rv / C.VOLCANO_RADIUS, 0.0, 1.0)
        ridges = 1.0 - np.abs(fbm(res, 70.0, 4, seed=C.SEED + 7))
        gully = np.sin(av * 14.0 + fbm(res, 200.0, 2, seed=C.SEED + 8) * 3.0) * 0.5 + 0.5
        hv = C.VOLCANO_PEAK * (1.0 - t) ** 1.7
        hv *= 1.0 + (0.10 * gully + 0.06 * ridges - 0.08) * smoothstep(0.12, 0.3, t)
        signed = d_in - d_out
        hv *= smoothstep(-25.0, 45.0, signed)
        h = h + hv.astype(np.float32)

        # crater
        ring = (rv > C.CRATER_RADIUS - 3) & (rv < C.CRATER_RADIUS + 3)
        rim = float(np.mean(h[ring]))
        floor = rim - C.CRATER_DEPTH
        h_c = floor + (rim - floor) * smoothstep(0.30, 1.0, rv / C.CRATER_RADIUS) ** 1.5
        h = np.where(rv < C.CRATER_RADIUS, np.minimum(h, h_c), h)
        h += 4.0 * np.exp(-((rv - C.CRATER_RADIUS) / 10.0) ** 2)
        lava = floor + 5.0
        self.info["volcano"] = dict(rim=rim + 4.0, floor=floor, lava=lava,
                                    lava_radius=float(C.CRATER_RADIUS * 0.30 + (C.CRATER_RADIUS * 0.70) * ((lava - floor) / (rim - floor)) ** (1 / 3.0)))
        log(f"    rim {rim:.1f}  floor {floor:.1f}  lava {lava:.1f}")

        # ------------------------------------------------------------------ sea stacks
        for (sx, sy, sr, stop) in C.SEA_STACKS:
            near = window(X, Y, sx, sy, sr * 3.5 + 1.0)
            dx, dy = X[near] - sx, Y[near] - sy
            rock, away = sea_stack(res, near, dx, dy, sr, stop, seed=int(abs(sx)))
            base = C.SEA_FLOOR * 0.6 * smoothstep(0.0, 2.0, away / sr)       # the shallows at its foot, where the surf breaks
            h[near] = np.where(np.hypot(dx, dy) < sr * 3.5, np.maximum(h[near], np.where(rock > 0, rock, base)), h[near])

        # ------------------------------------------------------------------ lake
        log("  lake")
        lcx, lcy = C.LAKE_CENTER
        a = math.radians(C.LAKE_ROT)
        dx, dy = X - lcx, Y - lcy
        lx = dx * math.cos(a) + dy * math.sin(a)
        ly = -dx * math.sin(a) + dy * math.cos(a)
        q = np.sqrt((lx / C.LAKE_RADII[0]) ** 2 + (ly / C.LAKE_RADII[1]) ** 2)
        noise = fbm(res, 150.0, 3, seed=C.SEED + 9) * 0.07
        q = q + noise
        bottom = C.LAKE_LEVEL - 0.6 - 7.0 * np.clip(1.0 - q * q, 0, 1) ** 0.6
        # the lake's arms: shallower, with banks of their own width, merged into the same q (one shoreline)
        qa, depth = inlet_q(X, Y)
        qa = (qa + noise).astype(np.float32)
        self.inlet_q = qa
        bottom = np.minimum(bottom, C.LAKE_LEVEL - 0.6 - depth * np.clip(1.0 - qa * qa, 0, 1) ** 0.6)
        # an arm has the bed it is given, not whatever hollow it was cut into (a jetty's piles reach that bed);
        # where it runs into the lake proper, the lake's own bed (keep what is deeper) takes over
        arm_bed = (qa < 1.0) * smoothstep(0.9, 1.0, q)
        q = np.minimum(q, qa)
        self.lake_q = q
        shore_target = C.LAKE_LEVEL + 0.4 + (q - 1.0) * 14.0
        w_shore = (1.0 - smoothstep(1.0, 1.55, q)) * (q >= 1.0)
        h = np.where(q < 1.0, lerp(np.minimum(h, bottom), bottom, arm_bed), lerp(h, shore_target, w_shore))

        # ------------------------------------------------------------------ pads (first pass)
        log("  pads")
        specs = pad_specs()
        heights = {}
        self.pad_masks = {}                  # key -> (part of the grid, weight there, 1 on the pad proper)
        for key, spec in specs.items():
            near = pad_window(X, Y, spec)
            w, inner = pad_weight(X[near], Y[near], spec)
            if spec.get("h") is None:
                sel = inner > 0
                ph = float(np.median(h[near][sel])) + spec.get("h_add", 0.0)
                ph = round(ph * 2.0) / 2.0
            else:
                ph = spec["h"]
            heights[key] = ph
            if spec.get("land_mask", True):
                w = w * smoothstep(0.0, 25.0, d_in[near])
            # a pad's apron does not fill an arm of the lake (the pad proper is never in one)
            w = np.where(inner > 0, w, w * smoothstep(0.98, 1.08, self.inlet_q[near])).astype(np.float32)
            if key == "harbor":
                # ... nor does the quay's: the quay wall drops straight into the dredged basin (its apron put a
                # 3 m shelf in front of the wall, where the moored boats sat in the ground); beyond the ends of
                # the wall the pad slopes into the sea as before
                hx, hy, hhx, hhy = C.HARBOR_RECT
                beyond = np.maximum(np.maximum((hx - hhx) - X[near], X[near] - (hx + hhx)), 0.0)
                w = (w * (1.0 - (Y[near] < hy - hhy) * (1.0 - smoothstep(0.0, 15.0, beyond)))).astype(np.float32)
            levelled = lerp(h[near], ph, w)
            h = h.astype(np.float32, copy=False)
            h[near] = levelled
            self.pad_masks[key] = (near, w, inner)
        self.pad_heights = heights
        log("    " + ", ".join(f"{k}={v:.1f}" for k, v in heights.items()))

        # ------------------------------------------------------------------ jetty landings on the lake's arms
        # (before the paths: a path down to a landing ends at this height)
        h = self.pin_landings(h)

        # ------------------------------------------------------------------ harbor basin & breakwater
        x0, x1, y0, y1 = C.HARBOR_BASIN
        ex = np.maximum(np.maximum(x0 - X, X - x1), 0.0)
        ey = np.maximum(np.maximum(y0 - Y, Y - y1), 0.0)
        wb = 1.0 - smoothstep(0.0, 40.0, np.hypot(ex, ey))
        # flat: the natural floor falls to -35 m within 50 m of the quay; the basin is dredged (or filled) level
        h = np.where(wb > 0, lerp(h, C.HARBOR_DEPTH, wb), h)

        # ------------------------------------------------------------------ rivers (water level from this ground)
        self.river_profiles(h, log)

        # ------------------------------------------------------------------ paths
        log("  paths")
        self.paths = []
        self.bridges = []
        path_paved = np.zeros_like(h)
        path_dirt = np.zeros_like(h)
        path_bed = np.zeros(h.shape)         # 1 on a road bed and its verge: the pads must not re-level it
        ds = 2.0
        road_lock = np.zeros_like(h)         # 1 on the carriageway of every road laid so far
        for p in C.PATHS:
            pts = p["pts"]
            hw = p["width"] / 2.0
            flat = hw + p.get("flat", ROAD_FLAT_EXTRA[p["surface"]])
            samples = resample_polyline(pts, ds)
            arr = np.array(samples)
            arc = np.concatenate([[0.0], np.cumsum(np.hypot(np.diff(arr[:, 0]), np.diff(arr[:, 1])))])
            crossings = self.path_crossings(p, arr, arc)
            if crossings:
                # a bridge is straight: straighten the road over each crossing (the span and its abutments)
                for cr in crossings:
                    reach = cr["half_span"] + 2.0 * BRIDGE_ABUTMENT + 14.0
                    i0 = int(np.searchsorted(arc, cr["s"] - reach))
                    i1 = int(np.searchsorted(arc, cr["s"] + reach))
                    i0, i1 = max(i0, 0), min(i1, len(arr) - 1)
                    if i1 - i0 >= 2:
                        t = ((arc[i0:i1 + 1] - arc[i0]) / max(arc[i1] - arc[i0], 1e-9))[:, None]
                        arr[i0:i1 + 1] = arr[i0] * (1.0 - t) + arr[i1] * t
                samples = [(float(x), float(y)) for x, y in arr]
                arc = np.concatenate([[0.0], np.cumsum(np.hypot(np.diff(arr[:, 0]), np.diff(arr[:, 1])))])
                crossings = self.path_crossings(p, arr, arc)
            hf = Field(h)
            raw = hf(arr[:, 0], arr[:, 1]).astype(np.float64)
            if p.get("fixed_z") is not None:
                prof = np.full(len(raw), float(p["fixed_z"]))
                used = 0.0
            else:
                lower = None
                if crossings:
                    lower = np.full(len(raw), -1e9)
                    for cr in crossings:
                        # over the deck, its abutments and the straight run-out beyond them (see below)
                        near = np.abs(arc - cr["s"]) <= cr["half_span"] + 2.0 * BRIDGE_ABUTMENT + 6.0
                        lower[near] = cr["water"] + cr["clearance"]
                grade = p.get("grade", C.ROAD_GRADE[p["surface"]])
                # Fixed points: both ends (a pad, a quay or the road this one branches off - already in h),
                # every stretch on a pad proper, which stays level whatever the road would like, and every
                # stretch on the carriageway of a road laid earlier (a junction is on the main road's plane).
                # The profile is solved separately for each free stretch between two of them.
                on_pad = Field(road_lock)(arr[:, 0], arr[:, 1]) > 0.5
                tang = np.gradient(arr, axis=0)
                tang /= np.maximum(np.hypot(tang[:, 0], tang[:, 1]), 1e-9)[:, None]
                for off in (0.0, hw + 1.0, -(hw + 1.0)):      # a pad under either edge of the road counts
                    ox, oy = arr[:, 0] - tang[:, 1] * off, arr[:, 1] + tang[:, 0] * off
                    for key, spec in specs.items():
                        pw, _inner = pad_weight(ox.astype(np.float32), oy.astype(np.float32), spec)
                        if spec.get("land_mask", True):
                            pw = pw * smoothstep(0.0, 25.0, Field(d_in)(ox, oy))
                        on_pad |= pw >= 0.995
                on_pad[0] = on_pad[-1] = True
                prof = raw.copy()
                used = grade
                idx = np.nonzero(on_pad)[0]
                for i0, i1 in zip(idx[:-1], idx[1:]):
                    if i1 - i0 < 2:
                        continue
                    seg, g_seg = solve_profile(raw[i0:i1 + 1], ds, grade, z0=raw[i0], z1=raw[i1],
                                               smooth=p.get("smooth", 4), floor=0.6,
                                               lower=None if lower is None else lower[i0:i1 + 1])
                    prof[i0:i1 + 1] = seg
                    used = max(used, g_seg)
                if used > grade + 1e-6:
                    log(f"    {p['id']}: its fixed points need {used * 100:.1f} % (limit {grade * 100:.0f} %)")
                # a deck is a straight line from bank to bank: so is the profile under it (abutments included)
                # ... and for one terrain mesh cell beyond each end, so the change of grade between road and
                # deck is not at the joint (the 3 m mesh rounds a kink off by several centimetres)
                for cr in crossings:
                    s0, s1 = self.bridge_span(cr, arc, prof)
                    c0, c1 = max(s0 - BRIDGE_ABUTMENT, 0.0), min(s1 + BRIDGE_ABUTMENT, float(arc[-1]))
                    inside = (arc >= c0) & (arc <= c1)
                    z0, z1 = float(np.interp(c0, arc, prof)), float(np.interp(c1, arc, prof))
                    prof[inside] = z0 + (z1 - z0) * (arc[inside] - c0) / max(c1 - c0, 1e-9)
                    cr["s0"], cr["s1"] = s0, s1
                    deck = float(np.interp(cr["s"], arc, prof))
                    if deck < cr["water"] + cr["clearance"] - 0.05:
                        log(f"    !! {p['id']}: bridge deck only {deck - cr['water']:.2f} m over the water")
            # level bed per sample: a trail's narrow bench widens to a road's at the abutments of its bridges,
            # so the deck ends on ground that is exactly the path's height across its whole width
            flat_s = np.full(len(prof), flat)
            for cr in crossings:
                near = 1.0 - smoothstep(6.0, 22.0, np.maximum(np.maximum(cr["s0"] - arc, arc - cr["s1"]), 0.0))
                flat_s = np.maximum(flat_s, flat + (hw + ROAD_FLAT_EXTRA["paved"] - flat) * near)
            dev = np.abs(prof - raw)
            dike = bool(p.get("dike"))
            # cut / fill slopes: the shoulder widens with the height of the embankment or the depth of the cutting
            # (a 6 m fill on a 9 m shoulder was a 34 degree wall beside the road)
            shoulder = np.full(len(prof), 30.0) if dike \
                else np.clip(6.0 + 2.6 * scipy.ndimage.maximum_filter1d(dev, 9), 9.0, 46.0)
            reach = float(flat_s.max()) + float(shoulder.max()) + 2.0
            dist, sarc, near = polyline_distance(X, Y, samples, reach, crop=True)
            sel = np.isfinite(dist)
            ground = h[near]
            ph = np.interp(sarc[sel], arc, prof).astype(np.float32)
            if dike:
                top = ph
                slope_h = top - np.maximum(dist[sel] - hw, 0.0) * 0.7
                ground[sel] = np.where(dist[sel] <= hw + 0.5, top, np.maximum(ground[sel], slope_h))
            else:
                sh = np.interp(sarc[sel], arc, shoulder).astype(np.float32)
                fl = np.interp(sarc[sel], arc, flat_s).astype(np.float32)
                w = 1.0 - smoothstep(fl, fl + sh, dist[sel])
                # never reshape the carriageway of a road that is already there (a branch's wide shoulder
                # used to drag the main road's bed towards its own profile for tens of metres)
                w = w * (1.0 - road_lock[near][sel])
                # ... nor fill an arm of the lake round the end of a path that runs down to its jetty
                w = w * smoothstep(0.98, 1.08, self.inlet_q[near][sel])
                ground[sel] = lerp(ground[sel], ph, w)
            core = 1.0 - smoothstep(hw - 0.5, hw + 1.5, dist)
            core = np.where(np.isfinite(core), core, 0.0)
            fl_all = np.interp(np.where(np.isfinite(dist), sarc, 0.0), arc, flat_s)
            bed = 1.0 - smoothstep(fl_all + 1.0, fl_all + 6.0, dist)
            np.maximum(path_bed[near], np.where(np.isfinite(bed), bed, 0.0), out=path_bed[near])
            # the whole level bed is the road's from now on: a later road may join it, not reshape it
            lock = 1.0 - smoothstep(fl_all, fl_all + 3.0, dist)
            road_lock = road_lock.astype(np.float64, copy=False)
            np.maximum(road_lock[near], np.where(np.isfinite(lock), lock, 0.0), out=road_lock[near])
            laid = path_paved if p["surface"] == "paved" else path_dirt
            np.maximum(laid[near], core, out=laid[near])
            for cr in crossings:
                self.add_bridge(p, cr, arr, arc, prof)
            g = np.abs(np.diff(prof)) / ds
            self.paths.append(dict(id=p["id"], width=p["width"], surface=p["surface"], lamps=p.get("lamps", False),
                                   extend=C.path_extension(p["id"]),
                                   grade=float(g.max()) if len(g) else 0.0,
                                   pts=[[float(a), float(b)] for a, b in pts],
                                   samples=[[float(a), float(b), float(c)] for (a, b), c in zip(samples, prof)]))
        self.path_paved_lr = path_paved
        self.path_dirt_lr = path_dirt
        self.path_bed = path_bed
        log("    grades: " + ", ".join(f"{p['id']} {p['grade'] * 100:.0f}%" for p in self.paths))

        # lighthouse platform at the end of the breakwater
        lx_, ly_ = C.LOCATIONS["lighthouse"]["pos"]
        dl = np.hypot(X - lx_, Y - ly_)
        h = np.where(dl < 40, np.maximum(h, 4.0 - np.maximum(dl - 15.0, 0.0) * 0.7), h)
        h = np.where(dl < 15, 4.0, h)

        # ------------------------------------------------------------------ pads (re-flatten cores)
        # A road keeps its graded bed through a pad's apron (the fall-off band): re-levelling it there put the
        # approach ramps back on the old ground - up to 7 m under the road ribbon. The pad proper (w ~ 1) is
        # still flattened everywhere; the road's profile ends on it at pad height.
        def flatten_pads(h, a, b):
            for key, (near, w, _inner) in self.pad_masks.items():
                core = np.clip(w * a - b, 0.0, 1.0) * (1.0 - path_bed[near] * (1.0 - smoothstep(0.99, 0.999, w)))
                h[near] = lerp(h[near], heights[key], core)

        flatten_pads(h, 1.6, 0.6)

        # ------------------------------------------------------------------ domain edge + smoothing
        edge = C.HALF - np.maximum(np.abs(X), np.abs(Y))
        we = smoothstep(0.0, 160.0, edge)
        h = lerp(C.SEA_FLOOR, h, we)
        h = scipy.ndimage.gaussian_filter(h, 0.7).astype(np.float32)
        # keep pads perfectly flat after blur
        flatten_pads(h, 2.0, 1.0)
        h = np.where(dl < 15, 4.0, h).astype(np.float32)
        h = self.pin_landings(h)          # (again: the blur rounds them off by a few centimetres)

        # ------------------------------------------------------------------ rivers (cut last: crisp beds)
        h = self.carve_rivers(h, log)
        h = self.foreshore(h)

        self.h = h
        self.field = Field(h)
        # slope in degrees
        gy, gx = np.gradient(h, sp)
        self.slope = np.degrees(np.arctan(np.hypot(gx, gy))).astype(np.float32)
        self.vol_r = rv.astype(np.float32)
        self.info["pads"] = heights
        self.info["lake_level"] = C.LAKE_LEVEL
        self.info["height_range"] = [float(h.min()), float(h.max())]
        log(f"  height range {h.min():.1f} .. {h.max():.1f}")
        return self

    # ------------------------------------------------------------------ rivers
    def river_profiles(self, h, log=print):
        """Centre line, width and water level of every river in config.RIVERS, from the ground as it is now.

        The water level is the highest profile a river can have: 0.45 m below the (smoothed) ground along its
        centre line and never rising downstream - so it pools on flats, runs down slopes as rapids and only
        cuts a gorge where a ridge is in the way. Samples every 2 m."""
        hf = Field(h)
        self.rivers = []
        for r in C.RIVERS:
            ctrl = np.array(r["pts"], np.float64)
            for _ in range(3):                       # Chaikin: round the corners into bends (ends stay)
                a, b = ctrl[:-1], ctrl[1:]
                mid = np.empty((2 * len(a), ctrl.shape[1]))
                mid[0::2] = a * 0.75 + b * 0.25
                mid[1::2] = a * 0.25 + b * 0.75
                ctrl = np.vstack([ctrl[:1], mid, ctrl[-1:]])
            seg = np.hypot(np.diff(ctrl[:, 0]), np.diff(ctrl[:, 1]))
            arc_c = np.concatenate([[0.0], np.cumsum(seg)])
            arc = np.arange(0.0, arc_c[-1], 2.0)
            x = np.interp(arc, arc_c, ctrl[:, 0])
            y = np.interp(arc, arc_c, ctrl[:, 1])
            hw = np.interp(arc, arc_c, ctrl[:, 2])
            ground = scipy.ndimage.uniform_filter1d(hf(x, y).astype(np.float64), size=9, mode="nearest")
            level = ground - 0.45
            lq = Field(self.lake_q)(x, y)
            in_lake = lq < 1.08
            if r.get("source") == "lake":
                level = np.where(in_lake, C.LAKE_LEVEL - 0.03, np.minimum(level, C.LAKE_LEVEL - 0.03))
            level = np.minimum.accumulate(level)
            level = np.minimum(level, scipy.ndimage.uniform_filter1d(level, size=15, mode="nearest"))
            level = np.minimum(level, level[0] - 0.0008 * arc)        # it always runs, however slightly
            level = np.maximum(level, C.SEA_LEVEL)
            pond = hw >= C.POND_MIN_HALF_WIDTH
            depth = np.where(pond, 1.25, float(r.get("depth", 1.0)))
            depth = scipy.ndimage.uniform_filter1d(depth, size=9, mode="nearest")
            self.rivers.append(dict(id=r["id"], name=r["name"], x=x, y=y, arc=arc, hw=hw, level=level, depth=depth,
                                    in_lake=in_lake, pond=pond))
            fresh = level > 0.05
            log(f"    {r['id']}: {arc[-1]:.0f} m, {level[0]:.1f} m -> sea, deepest cut "
                f"{float((ground - level)[fresh & ~in_lake].max()):.1f} m")

    def path_crossings(self, p, arr, arc):
        """Where a path crosses a river: [(s along the path, river, river sample, water level, ...)]."""
        out = []
        for rv in self.rivers:
            rxy = np.stack([rv["x"], rv["y"]], -1)
            for (i, t, j, u, x, y) in segment_crossings(arr, rxy):
                if rv["in_lake"][j] or rv["level"][j] <= 0.05:
                    continue
                dpx, dpy = arr[i + 1] - arr[i]
                drx, dry = rxy[j + 1] - rxy[j]
                sin_a = abs(dpx * dry - dpy * drx) / (math.hypot(dpx, dpy) * math.hypot(drx, dry) + 1e-9)
                sin_a = max(sin_a, 0.5)
                clearance = BRIDGE_CLEARANCE[p["surface"]]
                bed_half = rv["hw"][j] + BED_EXTRA
                # the banks reach deck height this far from the centre line (measured along the path)
                half_span = (bed_half + (clearance + rv["depth"][j]) / BANK_SLOPE) / sin_a
                out.append(dict(s=float(arc[i] + t * (arc[i + 1] - arc[i])), river=rv["id"], j=int(j), x=x, y=y,
                                water=float(rv["level"][j]), hw=float(rv["hw"][j]), depth=float(rv["depth"][j]),
                                clearance=clearance, half_span=float(half_span), sin=float(sin_a),
                                half_width=p["width"] / 2.0 + 1.0))
        return out

    @staticmethod
    def bridge_span(cr, arc, prof):
        """Arc range (s0, s1) of the deck over a crossing: from where the bank reaches the level of the road
        on one side to the same on the other, plus an abutment that carries it one terrain mesh cell on."""
        deck = float(np.interp(cr["s"], arc, prof))
        # a skew crossing: the bank's top edge runs across the deck at an angle, so one side of the deck
        # reaches it later than the centre line does - by half the deck's width times cot(angle)
        skew = cr["half_width"] * math.sqrt(max(1.0 - cr["sin"] ** 2, 0.0)) / cr["sin"]
        half = ((cr["hw"] + BED_EXTRA + (deck - cr["water"] + cr["depth"]) / BANK_SLOPE) / cr["sin"]
                + skew + BRIDGE_ABUTMENT)
        return max(cr["s"] - half, 0.0), min(cr["s"] + half, float(arc[-1]))

    def add_bridge(self, p, cr, arr, arc, prof):
        """Bridge record for the layout stage: a straight deck between the two abutments of the crossing."""
        s0, s1 = cr.get("s0"), cr.get("s1")
        if s0 is None:
            s0, s1 = self.bridge_span(cr, arc, prof)
        deck = float(np.interp(cr["s"], arc, prof))
        a = [float(np.interp(s0, arc, arr[:, 0])), float(np.interp(s0, arc, arr[:, 1])), float(np.interp(s0, arc, prof))]
        b = [float(np.interp(s1, arc, arr[:, 0])), float(np.interp(s1, arc, arr[:, 1])), float(np.interp(s1, arc, prof))]
        stone = p["surface"] == "paved" or p["id"] in ("to_abandoned",)
        self.bridges.append(dict(path=p["id"], river=cr["river"], kind="stone" if stone else "wood", a=a, b=b,
                                 center=[cr["x"], cr["y"], deck], water=cr["water"], bed=cr["water"] - cr["depth"],
                                 half_water=(cr["hw"] + BED_EXTRA + cr["depth"] / BANK_SLOPE) / cr["sin"],
                                 s0=s0, s1=s1,
                                 width=float(p["width"]), surface=p["surface"]))

    def carve_rivers(self, h, log=print):
        """Cut every river's channel and fill in `self.water` (water surface height per cell, NaN where dry:
        sea, lake, rivers and ponds). Cross-section: a flat bed BED_EXTRA wider than the nominal half-width
        (so the 3 m terrain mesh always has a vertex in it), banks rising at BANK_SLOPE (a little rougher
        with noise), a low levee where the ground beside the channel lies below the water."""
        X, Y = self.X, self.Y
        lake = (self.lake_q < 1.0) & (h < C.LAKE_LEVEL)
        water = np.where(h < C.SEA_LEVEL, C.SEA_LEVEL, np.nan).astype(np.float32)
        water = np.where(lake, C.LAKE_LEVEL, water).astype(np.float32)
        self.river_wet = np.zeros(h.shape, np.float32)
        self.river_bank = np.zeros(h.shape, np.float32)
        rough = np.clip(fbm(self.res, 35.0, 3, seed=C.SEED + 50), -1.5, 1.5)
        for rv in self.rivers:
            pts = list(zip(rv["x"].tolist(), rv["y"].tolist()))
            reach = float(rv["hw"].max()) + 48.0
            dist, sarc = polyline_distance(X, Y, pts, reach)
            sel = np.isfinite(dist)
            d = dist[sel]
            s = sarc[sel]
            w = np.interp(s, rv["arc"], rv["level"]).astype(np.float32)
            hw = np.interp(s, rv["arc"], rv["hw"]).astype(np.float32)
            dep = np.interp(s, rv["arc"], rv["depth"]).astype(np.float32)
            # banks are a little rougher away from the bridges; at a crossing they are exactly BANK_SLOPE, the
            # slope the bridge spans were measured with
            calm = np.ones(d.shape, np.float32)
            for b in self.bridges:
                if b["river"] == rv["id"]:
                    calm = np.minimum(calm, smoothstep(18.0, 40.0, np.hypot(X[sel] - b["center"][0],
                                                                             Y[sel] - b["center"][1])))
            k = BANK_SLOPE * (1.0 + 0.3 * rough[sel] * calm)
            bed_half = hw + BED_EXTRA
            edge = bed_half + dep / k                       # where the bank comes out of the water
            target = (w - dep) + np.maximum(d - bed_half, 0.0) * k
            cur = h[sel]
            fresh = (w > 0.05) & ~lake[sel]
            new = np.where(fresh | (w <= 0.05), np.minimum(cur, target), cur)
            new = np.where(lake[sel], cur, new)
            # levee: ground lower than the water just outside the channel is raised to hold it in
            lev = w + 0.3 * np.clip((d - edge) / 0.8, 0.0, 1.0) - np.clip(d - edge - 3.0, 0.0, None) * 0.35
            hold = fresh & (d >= edge) & (d < edge + 3.9) & (new < lev)
            new = np.where(hold, lev, new)
            h[sel] = new
            wet = fresh & (d <= edge + 0.4) & (new < w - 0.03)
            lvl = water[sel]
            lvl[wet] = w[wet]
            # the mouth: ground the channel cuts below sea level is under the sea, all the way out to it
            lvl[(w <= 0.05) & (new < C.SEA_LEVEL) & ~np.isfinite(lvl)] = C.SEA_LEVEL
            water[sel] = lvl
            rw = self.river_wet[sel]
            rw[wet] = 1.0
            self.river_wet[sel] = rw
            bank = fresh & (cur - new > 0.25) & ~wet
            rb = self.river_bank[sel]
            rb[bank] = 1.0
            rb[fresh & (d <= edge + 4.0) & ~wet] = 1.0
            self.river_bank[sel] = rb
            changed = np.zeros(h.shape, bool)
            changed[sel] = np.abs(new - cur) > 0.05
            for key, (near, pw, _inner) in self.pad_masks.items():
                if (changed[near] & (pw > 0.6)).any():
                    log(f"    !! {rv['id']} cuts into the {key} pad")
        self.water = water
        return h.astype(np.float32)

    # ------------------------------------------------------------------ the bed of the sea near the shore
    def foreshore(self, h):
        """Lets the sea bed fall away evenly from the waterline. The base profile leaves a shelf of 10 - 30 cm of
        water up to 50 m wide in front of flat coasts that ends in a step: from the beach the sea showed a second,
        angular shoreline out there. Only ground under the sea changes, and only the first 90 m of it (a step may be
        filled by up to 1.2 m). In front of beaches - not of cliffs - it then runs out gently to 200 m: at 8 m of water
        35 - 75 m out the whole passage from sand to deep blue was a line as seen from the beach. The waterline and all land stay as they are, and so do the harbour basin and the rivers
        down to the sea's level. Runs after carve_rivers, which marks them."""
        X, Y, sp = self.X, self.Y, self.sp
        sea = (h < C.SEA_LEVEL) & (self.lake_q > 1.6) & (np.hypot(X, Y) > 700.0) & (self.river_wet < 0.5)
        d = scipy.ndimage.distance_transform_edt(sea).astype(np.float32) * sp
        x0, x1, y0, y1 = C.HARBOR_BASIN
        away = np.hypot(np.maximum(np.maximum(x0 - X, X - x1), 0.0), np.maximum(np.maximum(y0 - Y, Y - y1), 0.0))
        w = smoothstep(45.0, 90.0, away) * (1.0 - smoothstep(60.0, 90.0, d)) * sea
        depth = np.maximum(C.SEA_LEVEL - h, 0.0)
        # 1 : 18 at the waterline, steeper farther out
        even = 0.055 * d + 0.0011 * d * d
        deeper = np.maximum(depth, even)
        # the step at the shelf's end is rounded off over some 12 m, by averaging within the sea alone
        near = sea.astype(np.float32)
        mean = scipy.ndimage.gaussian_filter(deeper * near, 8.0 / sp) \
            / np.maximum(scipy.ndimage.gaussian_filter(near, 8.0 / sp), 1e-3)
        smooth = lerp(deeper, np.maximum(mean, 0.7 * even), smoothstep(3.0, 14.0, d))
        # (at most 1.2 m off what was there, but for the slope itself: the foot of a cliff is not smoothed into a pit)
        smooth = np.clip(smooth, depth - 1.2, np.maximum(even, depth + 1.2))
        h = np.where(w > 0.0, lerp(h, C.SEA_LEVEL - smooth, w), h).astype(np.float32)
        # beaches: 1 : 20, 1.6 m deep at 30 m, 4 m at 75 m, 7.6 m at 140 m. By the highest ground within 25 m of the shore
        size = max(3, int(round(50.0 / sp)) | 1)
        high = scipy.ndimage.maximum_filter(np.where(sea, C.SEA_LEVEL, h), size=size)
        iy, ix = scipy.ndimage.distance_transform_edt(sea, return_distances=False, return_indices=True)
        beach = 1.0 - smoothstep(5.0, 11.0, high[iy, ix] - C.SEA_LEVEL)
        beach = scipy.ndimage.gaussian_filter(beach.astype(np.float32), 14.0 / sp)
        # (sand lies in tongues and hollows: an even slope draws the passage to deep water as a ruled contour)
        # (bounded: with the noise as it comes, hollows far out rose above the water as islands)
        far = d * np.clip(1.0 + 0.45 * fbm(self.res, 110.0, 3, seed=C.SEED + 77), 0.7, 1.4)
        gentle = 0.050 * far + 0.00004 * far * far
        for mx, my in C.MOORINGS:
            beach *= smoothstep(35.0, 80.0, np.hypot(X - mx, Y - my))
        fill = beach * smoothstep(45.0, 90.0, away) * (1.0 - smoothstep(130.0, 230.0, far)) * smoothstep(4.0, 16.0, d) * sea
        return lerp(h, np.maximum(h, C.SEA_LEVEL - np.maximum(gentle, 0.035 * d)), fill).astype(np.float32)

    # ------------------------------------------------------------------ forest density
    def forest_density(self):
        X, Y, res = self.X, self.Y, self.res
        h = self.h
        n = fbm(res, 160.0, 4, seed=C.SEED + 20)
        dens = smoothstep(-0.1, 0.6, n) * 0.6
        # core forest regions
        regions = [((560.0, 230.0), 330.0, 1.0), ((870.0, 120.0), 220.0, 1.0), ((380.0, 470.0), 180.0, 0.9),
                   ((-330.0, 700.0), 200.0, 0.6), ((-820.0, 120.0), 230.0, 0.55), ((-400.0, -420.0), 200.0, 0.5),
                   ((300.0, -400.0), 230.0, 0.7), ((-850.0, -480.0), 150.0, 0.5), ((1080.0, 0.0), 120.0, 0.7)]
        for (cx, cy), rr, s in regions:
            d = np.hypot(X - cx, Y - cy)
            dens = np.maximum(dens, s * (1.0 - smoothstep(rr * 0.5, rr, d)) * (0.75 + 0.25 * smoothstep(-0.5, 0.5, n)))
        # exclusions
        dens *= smoothstep(1.0, 8.0, h)                       # no trees on beaches / water
        dens *= 1.0 - smoothstep(30.0, 42.0, self.slope)      # no trees on cliffs
        dens *= 1.0 - smoothstep(140.0, 190.0, h)              # volcano upper slopes bare
        dens *= smoothstep(1.03, 1.2, self.lake_q)             # not in the lake
        dens *= 1.0 - np.clip(scipy.ndimage.maximum_filter(self.river_wet, size=5), 0, 1)   # nor in the rivers
        for key, (near, w, inner) in self.pad_masks.items():
            if key in ("abandoned",):
                dens[near] *= 1.0 - inner * 0.85
                continue
            dens[near] *= 1.0 - np.clip(w * 1.3, 0, 1)
        dens *= 1.0 - np.clip((self.path_paved_lr + self.path_dirt_lr) * 1.5, 0, 1)
        self.forest = np.clip(dens, 0.0, 1.0).astype(np.float32)
        return self.forest

    # ------------------------------------------------------------------ splat maps
    SPLAT_SOFT = 1.1                # sigma (texels) of the final smoothing of the layer weights

    LAYERS = ("Paving", "Dirt", "Rock", "Ash", "Sand", "WetSand", "ForestFloor", "Grass")   # by priority, grass the rest

    def splat(self, res=None, log=print):
        ndimage = scipy.ndimage
        res = res or C.SPLAT_RES
        log(f"  splat {res}x{res}")
        X, Y, sp = grid(res)

        def fine(a):
            return enlarge(a, res)
        # the slope of a cliff's edge jumps from one height sample to the next: ease it over a few metres, so
        # rock runs out into the grass instead of switching to it from texel to texel
        eased = ndimage.gaussian_filter(self.slope, 1.2)
        # the trees stop where a slope gets steep, but their litter does not: it lies on up to the bare rock
        # (or a rim of grass, brighter than either, would outline every crag in the woods)
        litter = ndimage.maximum_filter(self.forest, size=int(round(26.0 / (C.WORLD_SIZE / self.res))) | 1)
        litter = ndimage.gaussian_filter(litter, 2.0) * smoothstep(24.0, 31.0, eased)
        maps = dict(H=self.field.grid(X[0], Y[:, 0]), slope=fine(eased), forest=fine(np.maximum(self.forest, litter)),
                    d_in=fine(self.d_in), cf=fine(self.cliff_factor), lake_q=fine(self.lake_q),
                    r_wet=np.clip(fine(self.river_wet), 0, 1), r_bank=np.clip(fine(self.river_bank), 0, 1),
                    n1=fbm(res, 60.0, 4, seed=C.SEED + 30), n2=fbm(res, 15.0, 3, seed=C.SEED + 31))
        n3 = Noise(res, 4.0, 3, seed=C.SEED + 32)
        shapes = self._splat_shapes(X, Y, float(np.abs(maps["n2"]).max()))
        layers = {name: np.empty((res, res), np.float32) for name in self.LAYERS}
        self.road_cover = np.empty((res, res), np.float32)
        # a band of rows at a time: its arrays stay in the processor's cache, where whole maps - 60 MB each, and some
        # forty of them on the way to one layer - would all go through main memory
        for r0 in range(0, res, SPLAT_ROWS):
            rows = slice(r0, min(r0 + SPLAT_ROWS, res))
            band, cover = self._splat_band(X, Y, rows, {k: m[rows] for k, m in maps.items()}, n3, shapes)
            self.road_cover[rows] = cover
            for name, w in band.items():
                layers[name][rows] = w
        del maps
        # no weight goes from nothing to all within one texel (75 cm): what the GPU's bilinear filter makes of
        # such a step is a row of diamonds. One kernel for every layer, so the weights still add up to 1.
        for name in layers:
            layers[name] = soften(layers[name], self.SPLAT_SOFT)
        self.splat_layers = layers
        self.splat_res = res
        return layers

    def _splat_shapes(self, X, Y, noise):
        """What is painted along lines and round places, each with the box of the splat grid it can reach:
        `noise` is the farthest the edge noise n2 goes."""
        from . import strips

        def line(pts, reach):
            segments = _segments(X, Y, pts, reach)
            return segments, _extent(segments)

        def spot(cx, cy, reach):
            (rows, cols) = window(X, Y, cx, cy, reach)
            return rows.start, rows.stop, cols.start, cols.stop

        def pad(spec):
            (rows, cols) = pad_window(X, Y, spec)
            return spec, (rows.start, rows.stop, cols.start, cols.stop)

        paths = []
        for p in self.paths:
            pts = [tuple(q[:2]) for q in p["samples"][::2]] + [tuple(p["samples"][-1][:2])]
            ext = p.get("extend") or {}
            # the last stretch to a door (config.PATH_EXTENSIONS) is painted like the path itself, on the curve
            # the road's ribbon takes into it (layout.ribbon_line)
            if ext.get("start") or ext.get("end"):
                pts = strips.round_joints(*strips.extended_line(pts, ext), strips.ROAD_JOINT_RADIUS)
            paths.append((p, *line(pts, p["width"] / 2.0 + 4.0)))
        # a stone bridge on an earth path: its paving runs out onto the approaches and breaks up there
        ends = [(b["path"], ex, ey, spot(ex, ey, 8.0)) for b in getattr(self, "bridges", [])
                if b.get("kind") == "stone" and b.get("surface") != "paved" for ex, ey in (b["a"][:2], b["b"][:2])]
        ax_, ay_ = C.LOCATIONS["academy"]["pos"]
        margin = 1.0 + 0.5 * noise
        return dict(
            paths=paths, ends=ends, pads=[pad(spec) for spec in pad_specs().values()],
            lawns=[(box, spot((box[0] + box[1]) / 2.0, (box[2] + box[3]) / 2.0,
                              max(box[1] - box[0], box[3] - box[2]) / 2.0 + margin)) for box in C.LAWNS],
            aprons=[pad(spec) for spec in C.APRONS],
            footways=[(width, *line(pts, width / 2.0 + 4.0)) for pts, width in C.FOOTWAYS],
            # academy apron: paving around the building footprint only (lawns elsewhere)
            academy=pad(dict(center=(ax_, ay_ - 10.0), r=(128.0, 92.0), yaw=0.0, falloff=4.0, shape="rect")))

    def _splat_band(self, X, Y, rows, m, n3, shapes):
        """The layers' weights (before their smoothing) and the stone that road ribbons lay, in a slice of rows of the
        splat grid; m: the maps of splat(), cut to these rows; n3: the finest noise, only wanted beside paved roads."""
        H, slope, cf, d_in, lake_q, r_wet, n1, n2 = (m[k] for k in ("H", "slope", "cf", "d_in", "lake_q", "r_wet", "n1",
                                                                    "n2"))
        BX, BY = X[rows], Y[rows]

        def here(box):
            """A box of the grid cut to these rows, and the same as slices of the band; None where it misses them."""
            r0, r1 = max(box[0], rows.start), min(box[1], rows.stop)
            if r0 >= r1 or box[2] >= box[3]:
                return None, None
            return (r0, r1, box[2], box[3]), np.s_[r0 - rows.start:r1 - rows.start, box[2]:box[3]]

        rv = np.hypot(BX - C.VOLCANO_CENTER[0], BY - C.VOLCANO_CENTER[1])
        beach_w = lerp(70.0, 6.0, cf)
        # (under a cliff the beach is a few metres wide: the noise may not pull its outer edge past the inner one)
        beach_e = np.maximum(beach_w * 1.2 + n1 * 10, beach_w * 0.6 + 6.0)
        sand = (1.0 - smoothstep(beach_w * 0.6, beach_e, d_in)) * (1.0 - smoothstep(4.0, 9.0, H))
        sand = np.maximum(sand, (1.0 - smoothstep(-1.5, 0.3, H)) * 0.9)        # sea floor
        sand = np.maximum(sand, (1.0 - smoothstep(0.98, 1.08, lake_q)) * 0.8)  # lake bed / shore
        wet = (1.0 - smoothstep(0.2, 1.4, np.abs(H - 0.3))) * smoothstep(-1, 1, beach_w - 20) \
            * (1.0 - smoothstep(beach_w * 1.1, beach_w * 1.7, d_in))
        rock = smoothstep(29.0 + n2 * 4, 43.0 + n2 * 4, slope)
        ash = (1.0 - smoothstep(170.0, 320.0, rv + n1 * 40.0)) * smoothstep(60.0, 120.0, H)
        ash = np.maximum(ash, (1.0 - smoothstep(130.0, 180.0, rv)) * 1.0)
        forest_floor = smoothstep(0.25, 0.7, m["forest"] + n2 * 0.1)
        # rivers: a gravelly wet bed, bare earth on the cut banks (rock where they are steep comes from `rock`)
        wet = np.maximum(wet, r_wet * 0.85)
        rock = np.maximum(rock, r_wet * np.clip(0.35 + n2 * 0.5, 0, 0.7))
        river_dirt = m["r_bank"] * (1.0 - r_wet) * np.clip(0.55 + n1 * 0.3, 0.2, 0.8)
        # paths at full resolution
        paved = np.zeros_like(H)
        dirt = np.zeros_like(H)
        road = np.zeros_like(H)                  # stone a road ribbon lays (colour map only, see below)
        cores = {}

        def lay(layer, at, w):
            np.maximum(layer[at], w, out=layer[at])

        for p, segments, box in shapes["paths"]:
            box, at = here(box)
            if box is None:
                continue
            hw = p["width"] / 2.0
            dist, _ = _nearest_segment(X, Y, segments, box, arc=False)
            dist[np.isinf(dist)] = 1e9
            edge_noise = n2[at] * 0.7
            core = 1.0 - smoothstep(hw - 0.4 + edge_noise, hw + 0.9 + edge_noise, dist)
            wear = (1.0 - smoothstep(hw, hw + 3.5, dist)) * 0.5
            cores[p["id"]] = box, core
            if road_has_ribbon(p):
                # The stone of these roads is laid by their ribbon mesh (layout.road_ribbon: the terrain's own
                # Paving layer by vertex colour, with an edge no splat texel could hold). The ground carries
                # the road's bed instead - bare earth under the ribbon and a verge beside it - which is what
                # the ribbon's rim breaks up into and what the grass then grows over: stone -> earth -> grass
                # without a line anywhere.
                # (here the verge is wide, there grass reaches the stones)
                ragged = edge_noise + n3[box[0]:box[1], box[2]:box[3]] * 0.45
                bed = 1.0 - smoothstep(hw - 0.1 + ragged, hw + 1.5 + ragged, dist)
                lay(dirt, at, np.maximum(bed * 0.92, wear * 0.5))
                lay(road, at, 1.0 - smoothstep(hw - 0.75, hw + 0.75, dist))
            elif p["surface"] == "paved":
                lay(paved, at, core)
                lay(dirt, at, wear * 0.5)
            else:
                lay(dirt, at, np.maximum(core, wear))
        for path, ex, ey, box in shapes["ends"]:
            if path not in cores:
                continue
            (r0, r1, c0, c1), core = cores[path]
            box, at = here((max(box[0], r0), min(box[1], r1), max(box[2], c0), min(box[3], c1)))
            if box is not None:
                part = core[box[0] - r0:box[1] - r0, box[2] - c0:box[3] - c0]
                lay(paved, at, part * (1.0 - smoothstep(1.5, 7.0, np.hypot(BX[at] - ex, BY[at] - ey))))
        dirt = np.maximum(dirt, river_dirt)
        paved = paved * (1.0 - r_wet)            # a road ends at the water; the bridge carries it over
        cover = np.clip(road * (1.0 - r_wet), 0, 1)
        # pads
        for spec, box in shapes["pads"]:
            box, at = here(box)
            if box is None:
                continue
            w = np.clip(pad_weight(BX[at], BY[at], spec)[0] * 1.4 - 0.4, 0, 1)
            if spec.get("paving"):
                lay(paved, at, w * spec["paving"])
            if spec.get("dirt"):
                lay(dirt, at, w * spec["dirt"] * smoothstep(-0.3, 0.3, n1[at]))
            if spec.get("turf"):
                sand[at] *= 1.0 - w * spec["turf"]
        # lawns in the paving, with aprons and footways on them; the edge is trodden, not ruled
        for (x0, x1, y0, y1), box in shapes["lawns"]:
            box, at = here(box)
            if box is None:
                continue
            x, y = BX[at], BY[at]
            inside = np.minimum(np.minimum(x - x0, x1 - x), np.minimum(y - y0, y1 - y))
            w = 1.0 - smoothstep(-0.6, 0.6, inside + n2[at] * 0.5)
            for layer in (paved, sand, dirt):
                layer[at] *= w
        for spec, box in shapes["aprons"]:
            box, at = here(box)
            if box is not None:
                lay(paved, at, np.clip(pad_weight(BX[at], BY[at], spec)[0] * 1.4 - 0.4, 0, 1))
        for width, segments, box in shapes["footways"]:
            box, at = here(box)
            if box is not None:
                dist, _ = _nearest_segment(X, Y, segments, box, arc=False)
                dist[np.isinf(dist)] = 1e9
                lay(paved, at, 1.0 - smoothstep(width / 2.0 - 0.4, width / 2.0 + 0.6, dist + n2[at] * 0.4))
        spec, box = shapes["academy"]
        box, at = here(box)
        if box is not None:
            lay(paved, at, pad_weight(BX[at], BY[at], spec)[0])

        # Priority: paving > dirt > rock > ash > sand > wet > forest > grass(implicit)
        layers = {}
        remaining = np.ones_like(H)
        for name, w in zip(self.LAYERS, (paved, dirt, rock, ash, sand, wet, forest_floor * 0.9)):
            layers[name] = np.clip(w, 0, 1) * remaining
            remaining = remaining - layers[name]
        layers["Grass"] = remaining
        return layers, cover

    # ------------------------------------------------------------------ outputs
    def colour_map(self, res=None):
        """Baked albedo used for previews / minimap / UE far-distance tint (sRGB float). The layers are mixed
        in linear light, as the terrain material and the texture filter mix them: the tint the ground fades
        into with distance is then the average of the ground itself."""
        layers = self.splat_layers
        res = self.splat_res
        tints = dict(palette.TERRAIN_LAYERS)
        # the photo layers' own mean colours: from this machine's textures stage, else the committed ones (a
        # fresh checkout has no cache; with the palette's stand-in colours the ground would change colour with
        # distance)
        info_path = next((p for p in (os.path.join(C.CACHE_DIR, "terrain_layers.json"),
                                      os.path.join(C.OUT_DATA, "terrain_layers.json")) if os.path.exists(p)), None)
        if info_path:
            for k, v in jsonio.read_json(info_path).items():
                tints[k] = tuple(v["mean_srgb"])
        rng_n = fbm(res, 25.0, 3, seed=C.SEED + 40)
        linear = {name: np.array(palette.srgb_to_linear(tints[name]), np.float32) for name in layers}
        # the roads whose stone is a ribbon mesh: on the map (and in the far-distance tint, which the ribbons
        # share with the ground) they are paved like any other
        cover = getattr(self, "road_cover", None)
        out = np.empty((res, res, 3), np.float32)
        for r0 in range(0, res, SPLAT_ROWS):
            rows = slice(r0, r0 + SPLAT_ROWS)
            col = np.zeros(out[rows].shape, np.float32)
            for name, w in layers.items():
                col += w[rows][..., None] * linear[name]
            if cover is not None:
                col += (cover[rows] * (1.0 - layers["Paving"][rows]))[..., None] * (linear["Paving"] - col)
            col = np.clip(col * (1.0 + rng_n[rows][..., None] * 0.1), 0.0, 1.0)
            out[rows] = np.where(col <= 0.0031308, col * 12.92, 1.055 * np.power(col, 1.0 / 2.4) - 0.055)
        return out

    def save_outputs(self, log=print):
        from PIL import Image
        os.makedirs(C.OUT_TEXTURES, exist_ok=True)
        os.makedirs(C.OUT_HEIGHTMAP, exist_ok=True)
        os.makedirs(C.OUT_DATA, exist_ok=True)

        h = self.h
        # UE Landscape heightmap (16 bit)
        v = np.clip((h - C.HEIGHT_MIN) / (C.HEIGHT_MAX - C.HEIGHT_MIN), 0, 1) * 65535.0
        atomic.update_image(Image.fromarray(v.astype(np.uint16)),
                            os.path.join(C.OUT_HEIGHTMAP, "T_IslandHeight16.png"))
        # splats
        L = self.splat_layers
        def u8(a):
            return (np.clip(a, 0, 1) * 255.0 + 0.5).astype(np.uint8)
        A = np.stack([u8(L["Sand"]), u8(L["Rock"]), u8(L["Dirt"]), u8(L["Paving"])], axis=-1)
        B = np.stack([u8(L["Ash"]), u8(L["ForestFloor"]), u8(L["WetSand"]), np.full_like(u8(L["Ash"]), 255)], axis=-1)
        atomic.update_image(Image.fromarray(A, "RGBA"), os.path.join(C.OUT_TEXTURES, "T_TerrainSplatA.png"), optimize=True)
        atomic.update_image(Image.fromarray(B, "RGBA"), os.path.join(C.OUT_TEXTURES, "T_TerrainSplatB.png"), optimize=True)
        col = self.colour_map()
        col_img = Image.fromarray((col * 255 + 0.5).astype(np.uint8), "RGB")
        atomic.update_image(col_img.resize((2048, 2048), Image.LANCZOS),
                            os.path.join(C.OUT_TEXTURES, "T_TerrainColor.png"), optimize=True)
        self.colour = col
        # water maps + water.json (wave sets, wave mask, rivers) for the engine
        from . import water as W
        rivers = self.river_records()
        mask = W.save_maps(h, self.water, self.sp, C.OUT_TEXTURES, rivers)
        jsonio.write_json(os.path.join(C.OUT_DATA, "water.json"),
                          W.water_json(mask, [(r["id"], r["name"], r["points"][::2]) for r in rivers],
                                       [(a["id"], a["name"], [(x, y, C.LAKE_LEVEL, hw) for (x, y), hw
                                                              in zip(a["pts"], a["half"])])
                                        for a in C.lake_inlets()]),
                          separators=(",", ":"))
        self.save_caches()
        log(f"  saved heightmap, splats, colour map, water maps, caches ({len(rivers)} rivers, "
            f"{len(self.bridges)} bridges)")

    def save_caches(self):
        """What the later stages and the tests read (Tools/.cache); needs neither splat() nor anything in SourceAssets."""
        os.makedirs(C.CACHE_DIR, exist_ok=True)

        def save_npy(path, array):
            # numpy.save appends ".npy" unless the filename already ends with it;
            # the atomic temp path keeps the real suffix for that reason.
            with atomic.atomic_path(path) as temp_path:
                np.save(temp_path, array)

        save_npy(os.path.join(C.CACHE_DIR, "height.npy"), self.h)
        save_npy(os.path.join(C.CACHE_DIR, "forest.npy"), self.forest)
        save_npy(os.path.join(C.CACHE_DIR, "slope.npy"), self.slope)
        occ = np.clip(self.path_paved_lr + self.path_dirt_lr, 0, 1)
        # ... and the last stretches to a door (config.PATH_EXTENSIONS), which no path sample covers: a boulder
        # stood in the middle of the Academy's east road
        from . import strips
        for p in self.paths:
            ext = p.get("extend") or {}
            if ext.get("start") or ext.get("end"):
                line = [tuple(q[:2]) for q in p["samples"]]
                line = strips.round_joints(*strips.extended_line(line, ext), strips.ROAD_JOINT_RADIUS)
                dist, _ = polyline_distance(self.X, self.Y, line, p["width"] / 2.0 + 4.0)
                occ = np.maximum(occ, (np.where(np.isfinite(dist), dist, 1e9) < p["width"] / 2.0 + 1.5).astype(occ.dtype))
        occ = scipy.ndimage.maximum_filter(occ, size=3)
        for near, _w, inner in self.pad_masks.values():
            occ[near] = np.maximum(occ[near], inner)
        occ = np.maximum(occ, (self.lake_q < 1.04).astype(np.float32))
        occ = np.maximum(occ, scipy.ndimage.maximum_filter(self.river_wet, size=5))     # nothing grows in the rivers
        save_npy(os.path.join(C.CACHE_DIR, "occupied.npy"), occ.astype(np.float32))
        save_npy(os.path.join(C.CACHE_DIR, "d_in.npy"), self.d_in.astype(np.float32))
        save_npy(os.path.join(C.CACHE_DIR, "water.npy"), self.water.astype(np.float32))
        jsonio.write_json(os.path.join(C.CACHE_DIR, "terrain_info.json"),
                          dict(info=self.info, paths=self.paths, rivers=self.river_records(), bridges=self.bridges))
        write_cache_stamp()

    def pin_landings(self, h):
        """The ground where a path meets a jetty's landing (config.LAKE_INLETS "landing") lies just under the
        landing's deck - by the 6 cm a road's ribbon lies over the ground (layout.Layout.RIBBON_LIFT) - so the
        paving ends level with the deck and the grass stays under the planks; level over a terrain mesh cell
        round the joint (3 m), and never in the water."""
        X, Y = self.X, self.Y
        for rec in C.lake_inlets():
            if rec["landing"]:
                (jx, jy), jz = rec["landing"]
                wl = (1.0 - smoothstep(3.2, 7.5, np.hypot(X - jx, Y - jy))) * smoothstep(0.98, 1.08, self.inlet_q)
                h = lerp(h, jz - 0.06, wl).astype(np.float32)
        return h

    def river_records(self):
        """Rivers as the later stages need them: samples every 2 m from where the water leaves the lake /
        the spring to where it meets the sea: [x, y, water level, half-width of the water, depth]."""
        out = []
        for rv in self.rivers:
            keep = (~rv["in_lake"]) & (rv["level"] > 0.05)
            idx = np.nonzero(keep)[0]
            if len(idx) == 0:
                continue
            i0, i1 = max(int(idx[0]) - 4, 0), min(int(idx[-1]) + 5, len(rv["arc"]))     # overlap lake and sea
            pts = []
            for i in range(i0, i1):
                half = float(rv["hw"][i] + BED_EXTRA + rv["depth"][i] / BANK_SLOPE)
                pts.append([float(rv["x"][i]), float(rv["y"][i]), float(rv["level"][i]), half,
                            float(rv["depth"][i])])
            out.append(dict(id=rv["id"], name=rv["name"], points=pts))
        return out

    def minimap(self, size=2048):
        """Stylised top-down map (no labels; the HUD draws names). Returns float RGB array."""
        h = scipy.ndimage.zoom(self.h, size / self.res, order=1)[:size, :size]
        col = scipy.ndimage.zoom(self.colour, (size / self.splat_res, size / self.splat_res, 1), order=1)[:size, :size]
        sp = C.WORLD_SIZE / size
        gy, gx = np.gradient(h, sp)
        # hillshade, light from north-west
        lx, ly, lz = -0.6, 0.6, 0.55
        nz = 1.0 / np.sqrt(gx * gx + gy * gy + 1.0)
        shade = np.clip((-gx * nz * lx + gy * nz * ly + nz * lz) / math.sqrt(lx * lx + ly * ly + lz * lz), 0, 1)
        img = col * (0.55 + 0.6 * shade[..., None])
        # water
        X, Y, _ = grid(size)
        lake_mask = None
        sea = h < 0.0
        depth = np.clip(-h / 45.0, 0, 1)
        sea_col = np.stack([lerp(0.35, 0.05, depth), lerp(0.75, 0.25, depth), lerp(0.85, 0.50, depth)], -1)
        img = np.where(sea[..., None], sea_col, img)
        lake_q = scipy.ndimage.zoom(self.lake_q, size / self.res, order=1)[:size, :size]
        lake = (lake_q < 1.0) & (h < C.LAKE_LEVEL)
        img = np.where(lake[..., None], np.array([0.2, 0.55, 0.65]), img)
        fresh = scipy.ndimage.zoom(self.river_wet, size / self.res, order=1)[:size, :size] > 0.3
        img = np.where(fresh[..., None], np.array([0.2, 0.55, 0.65]), img)
        # shoreline outline
        coast = scipy.ndimage.binary_dilation(sea, iterations=2) & ~sea
        img = np.where(coast[..., None], img * 0.75 + 0.25, img)
        # contour lines every 25 m
        c = (np.floor(h / 25.0) != np.floor(scipy.ndimage.uniform_filter(h, 3) / 25.0)) & (h > 2)
        img = np.where(c[..., None], img * 0.85, img)
        return np.clip(img, 0, 1).astype(np.float32)


def build_terrain(log=print):
    t = Terrain()
    t.build(log)
    t.forest_density()
    t.splat(log=log)
    t.save_outputs(log)
    return t


def build_caches(log=print):
    """The terrain stage without its pictures: only Tools/.cache, in a fifth of the time and with SourceAssets left as it
    is. Enough for the layout stage's audits and the tests that are skipped without a terrain:

        python -c "import sys; sys.path.insert(0, 'Tools'); from dai import terrain; terrain.build_caches()"
    """
    t = Terrain()
    t.build(log)
    t.forest_density()
    t.save_caches()
    return t


def load_cached():
    """Lightweight access for later stages (layout) without regenerating.

    Raises cache.StampedCacheError when the caches are missing / partial / were
    written with a different FIELD_RES / WORLD_SIZE (see check_cache).
    """
    check_cache("height.npy", "forest.npy", "slope.npy", "terrain_info.json")
    h = np.load(os.path.join(C.CACHE_DIR, "height.npy"))
    forest = np.load(os.path.join(C.CACHE_DIR, "forest.npy"))
    slope = np.load(os.path.join(C.CACHE_DIR, "slope.npy"))
    meta = jsonio.read_json(os.path.join(C.CACHE_DIR, "terrain_info.json"))
    # the height sampler is the drawn mesh (MeshField): whatever the later stages put "on the ground" stands
    # on the triangles the player sees
    return MeshField(h), Field(forest), Field(slope), meta


def load_water():
    """Water surface height per heightfield cell (NaN where dry) as a [row, col] array."""
    check_cache("water.npy")
    return np.load(os.path.join(C.CACHE_DIR, "water.npy"))


def load_extra():
    check_cache("occupied.npy", "d_in.npy")
    occ = np.load(os.path.join(C.CACHE_DIR, "occupied.npy"))
    d_in = np.load(os.path.join(C.CACHE_DIR, "d_in.npy"))
    return Field(occ), Field(d_in)
