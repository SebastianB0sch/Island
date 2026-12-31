"""Facts about every exported mesh, one file at a time: what is wrong with its numbers, its triangles, its normals, its
texture coordinates, its shell and its collision hulls. test_world_assets.py decides which of them are faults.

    facts = meshfacts.of(world)                    # {mesh name: facts}, kept in the test cache while nothing changed
    meshfacts.measure(parts, palette)              # the same of a mesh made up for a test

    python Tools/worldtest/meshfacts.py --budget   # write today's triangle counts to mesh_budget.json

Lengths in cm, areas in cm2, as in fbx.py.
"""

from __future__ import annotations

import concurrent.futures
import json
import sys
from pathlib import Path

import numpy as np

import island
import kernel
from kernel import cxx

BUDGET = Path(__file__).resolve().parent / "mesh_budget.json"
WELD = 0.01                                                    # corners closer than this are one point
THIN = 1e-3                                                    # a triangle lower than this is a line to every eye
KNEE, HEAD, EYES = 20.0, 184.0, 150.0                          # what a walking student touches and sees, above the ground
SKIN = 12.0                                                    # a wall thinner than this has two faces that belong together
SOFT = island.SEE_THROUGH - {"glass"} | {"foliage", "pbr_foliage"}


def _hash(ints):
    """One number per row of integers."""
    h = np.zeros(ints.shape[:-1], np.uint64)
    for k in range(ints.shape[-1]):
        h = (h ^ ints[..., k].astype(np.int64).astype(np.uint64)) * np.uint64(0x9E3779B97F4A7C15)
        h ^= h >> np.uint64(29)
    return h


def _triangles(p):
    """(corners as numbers of welded points, area, height, unit normal) of a part's triangles."""
    corners = p.verts[p.tris].astype(np.float64)
    e1, e2 = corners[:, 1] - corners[:, 0], corners[:, 2] - corners[:, 0]
    cross = np.cross(e1, e2)
    twice = np.linalg.norm(cross, axis=1)
    longest = np.sqrt(np.maximum(np.maximum((e1 * e1).sum(1), (e2 * e2).sum(1)), ((e2 - e1) ** 2).sum(1)))
    points = _hash(np.round(p.verts.astype(np.float64) / WELD).astype(np.int64))[p.tris]
    with np.errstate(divide="ignore", invalid="ignore"):
        return points, twice / 2, np.where(longest > 0, twice / longest, 0.0), cross / twice[:, None]


def _repeats(points, slot, keep):
    """Triangles that lie exactly on another one: [facing the same way with the same material, the same way with another
    material (they flicker), the other way]."""
    at = points[keep]
    order = np.argsort(at, axis=1)
    turn = np.isin(order @ np.array([1, 3, 9]), (21, 7, 11))                 # (an even order of the corners)
    h = _hash(np.take_along_axis(at, order, 1))
    by = np.lexsort((slot[keep], turn, h))
    h, turn, slot = h[by], turn[by], slot[keep][by]
    same, way, stuff = h[1:] == h[:-1], turn[1:] == turn[:-1], slot[1:] == slot[:-1]
    return [int((same & way & stuff).sum()), int((same & way & ~stuff).sum()), int((same & ~way).sum())]


def _open_edges(points, keep):
    """Number of edges that belong to one triangle only."""
    t = points[keep]
    a, b = t.ravel(), np.roll(t, -1, 1).ravel()
    e = np.where(a < b, a, b) * np.uint64(3) ^ np.where(a < b, b, a)
    _, count = np.unique(e, return_counts=True)
    return int((count == 1).sum())


def _box(points):
    return [points.min(0).tolist(), points.max(0).tolist()] if len(points) else None


def _part(p):
    """Facts of a visible part."""
    f = {"tris": len(p.tris), "verts": len(p.verts)}
    f["bad_numbers"] = [n for n in ("verts", "normals", "uvs", "colours") if not np.isfinite(getattr(p, n)).all()]
    f["bad_index"] = bool(len(p.tris)) and bool(p.tris.min() < 0 or p.tris.max() >= len(p.verts))
    f["bad_slot"] = bool(len(p.slot)) and bool(p.slot.min() < 0 or p.slot.max() >= max(1, len(p.slots)))
    if not len(p.tris) or "verts" in f["bad_numbers"] or f["bad_index"] or f["bad_slot"]:
        return f
    points, area, height, front = _triangles(p)
    solid = height > THIN
    f["thin"] = int((~solid).sum())
    f["repeats"] = _repeats(points, p.slot, solid)
    f["area"] = float(area.sum())
    share = np.bincount(p.slot, area, len(p.slots) or 1)
    f["slot_area"], f["slot_tris"] = share.tolist(), np.bincount(p.slot, minlength=len(p.slots) or 1).tolist()
    if len(p.normals):
        length = np.linalg.norm(p.normals, axis=2)
        f["short_normals"] = int(((np.abs(length - 1) > 0.05).any(1) & solid).sum())
        against = solid & (np.einsum("tkc,tc->t", p.normals, np.where(solid[:, None], front, 0)) < 0)
        f["against"] = np.bincount(p.slot[against], area[against], len(p.slots) or 1).tolist()
    if len(p.uvs):
        uv = p.uvs.astype(np.float64)
        d1, d2 = uv[:, 1] - uv[:, 0], uv[:, 2] - uv[:, 0]
        dense = np.where(solid, np.abs(d1[:, 0] * d2[:, 1] - d1[:, 1] * d2[:, 0]) / np.maximum(2 * area, 1e-9), 0.0)
        flat = solid & (dense <= 1e-6 * (np.median(dense[solid]) if solid.any() else 0.0))
        f["flat_uv"] = np.bincount(p.slot[flat], area[flat], len(p.slots) or 1).tolist()
        # what 16-bit floats, in which Unreal keeps them unless told otherwise, make of the triangle's texture
        off = p.uvs.astype(np.float16).astype(np.float64) - uv
        edge = np.sqrt(np.minimum(np.minimum((d1 ** 2).sum(1), (d2 ** 2).sum(1)), ((d2 - d1) ** 2).sum(1)))
        shift = np.sqrt(((off - off[:, [1, 2, 0]]) ** 2).sum(2)).max(1)
        torn = solid & ~flat & (shift > 0.25 * edge) & (shift > 0.01)
        f["torn_uv"] = np.bincount(p.slot[torn], area[torn], len(p.slots) or 1).tolist()
    f["box"] = _box(p.verts[np.unique(p.tris)])
    return f


def _hull(p):
    """Facts of a UCX_ hull."""
    f = {"name": p.name, "tris": len(p.tris), "bad": not np.isfinite(p.verts).all() or not len(p.tris)}
    if f["bad"]:
        return f
    points, _, height, front = _triangles(p)
    solid = height > THIN
    corners = p.verts[p.tris].astype(np.float64)
    f["open_edges"] = _open_edges(points, solid)
    f["volume"] = float(np.einsum("tc,tc->t", corners[:, 0], np.cross(corners[:, 1], corners[:, 2])).sum() / 6)
    f["box"] = _box(p.verts[np.unique(p.tris)])
    # Unreal makes the convex hull of the corners, whatever faces the exporter gave it: a point between two corners that is
    # outside of these faces is in a dent that only exists here
    if f["open_edges"] == 0 and f["volume"] > 0:
        rng = np.random.default_rng(2)
        a, b = p.verts[p.tris[rng.integers(0, len(p.tris), (2, 1500)), rng.integers(0, 3, (2, 1500))]].astype(np.float64)
        f["dent"] = float(_outside(_scene(corners), a + (b - a) * rng.uniform(0.05, 0.95, (1500, 1))).max())
    return f


def _outside(scene, points):
    """How far points are outside of a closed mesh; 0 inside."""
    hit = scene.rays(points, (0.267, 0.535, 0.802), threads=1)
    out = np.where(hit.hit & hit.back, 0.0, np.inf)
    out[out > 0] = scene.closest(points[out > 0], reach=1e5, threads=1).distance
    return out


def _samples(tris, count, seed=1):
    """Points spread evenly over triangles (T, 3, 3), with the triangle of each."""
    rng = np.random.default_rng(seed)
    e1, e2 = tris[:, 1] - tris[:, 0], tris[:, 2] - tris[:, 0]
    area = np.linalg.norm(np.cross(e1, e2), axis=1)
    if not area.sum():
        return np.zeros((0, 3)), np.zeros(0, int)
    at = np.searchsorted(np.cumsum(area), (np.arange(count) + rng.random(count)) / count * area.sum()).clip(max=len(area) - 1)
    u, v = rng.random((2, count))
    over = u + v > 1
    u, v = np.where(over, 1 - u, u), np.where(over, 1 - v, v)
    return tris[at, 0] + e1[at] * u[:, None] + e2[at] * v[:, None], at


def _scene(tris, slots=None, flags=(0,)):
    slots = np.zeros(len(tris), int) if slots is None else slots
    block = kernel.mesh_block(tris, slots, len(flags))
    return kernel.Scene([block], [0], [1], np.vstack([np.zeros(3), np.eye(3)])[None], [list(range(len(flags)))], list(flags))


def _corners(parts):
    return np.concatenate([p.verts[p.tris] for p in parts]).astype(np.float64)


def _fit(seen, hulls, soft):
    """How well the hulls stand for what is seen where a body meets it (KNEE to HEAD over the lowest point): [distance the
    visible surface sticks out of them, distance of their own surface from anything visible], each as (median, 95 %, most).
    soft: slot names one may walk through (leaves, light, water)."""
    tris = np.concatenate([p.verts[p.tris][~np.isin(p.slot, [i for i, s in enumerate(p.slots) if s in soft])] for p in seen]).astype(np.float64)
    if not len(tris):
        return None
    low = float(min(p.verts[p.tris][..., 2].min() for p in seen))

    def reached(points):
        z = points[:, 2] - low
        return points[(z > KNEE) & (z < HEAD)]
    points, around = reached(_samples(tris, 4000)[0]), reached(_samples(_corners(hulls), 4000)[0])
    out = np.full(len(points), np.inf)
    for h in hulls:
        out = np.minimum(out, _outside(_scene(_corners([h])), points))
    away = _scene(_corners(seen)).closest(around, reach=1e5, threads=1).distance if len(around) else np.zeros(0)
    return [[float(np.percentile(d, q)) if len(d) else 0.0 for q in (50, 95, 100)] for d in (out, away)]


def _shell(parts, palette):
    """What the engine leaves out because it is a one-sided face seen from behind, as shares of the outline: [holes: nothing
    of the mesh is drawn there, or only something more than SKIN behind; inside out: the far side of a thin wall is drawn in
    place of its near side], the worst view from the side and above and the worst from below, of which only what is over a
    standing student's eyes counts, or all of what hangs."""
    names = [s for p in parts for s in p.slots or ["None"]]
    kinds = [palette.get(s, {"kind": "opaque"}) for s in names]
    tris = _corners(parts)
    slots = np.concatenate([p.slot + n for p, n in zip(parts, np.cumsum([0] + [len(p.slots) or 1 for p in parts]))])
    drawn = ~np.isin(slots, [i for i, k in enumerate(kinds) if k["kind"] == "outline"])        # (ink is only its far side)
    if not drawn.any():
        return None
    tris, slots, flags = tris[drawn], slots[drawn], np.array([island.material_flags(k) for k in kinds])
    one_sided = flags & kernel.TWO_SIDED == 0
    front = np.cross(tris[:, 1] - tris[:, 0], tris[:, 2] - tris[:, 0])
    scene = _scene(tris, slots, flags)
    lo, hi = tris.min((0, 1)), tris.max((0, 1))
    over = -np.inf if hi[2] < 2.0 and lo[2] < -20.0 else lo[2] + EYES
    centre, r = (lo + hi) / 2, float(np.linalg.norm(hi - lo)) / 2 + 1.0
    grid = (np.stack(np.meshgrid(*[(np.arange(48) + 0.5) / 24 - 1] * 2), -1) * r).reshape(-1, 2)
    worst = [[0.0, 0.0], [0.0, 0.0]]
    views = [(yaw, pitch) for pitch in (5.0, 40.0) for yaw in np.arange(8) * 45.0 + 11.0]
    views += [(11.0, 88.0), (11.0, -40.0), (191.0, -40.0), (11.0, -75.0)]
    for yaw, pitch in views:
        y, e = np.radians(yaw), np.radians(pitch)
        look = -np.array([np.cos(y) * np.cos(e), np.sin(y) * np.cos(e), np.sin(e)])
        right = np.array([-np.sin(y), np.cos(y), 0.0])
        eye = centre - look * 2 * r + grid[:, :1] * right + grid[:, 1:] * np.cross(right, look)
        hit = scene.rays(eye, look, threads=1)
        away = hit.hit & hit.back & one_sided[np.maximum(hit.slot, 0)]
        if pitch < 0:
            away &= hit.point[:, 2] > over
        n = int(hit.hit.sum())
        if n < 20 or away.sum() < 0.01 * n:
            continue
        # what is left when the faces turned away are gone (a sheet with a face for either side is whole)
        kept = (front @ look < 0) | ~one_sided[slots]
        behind = _scene(tris[kept], slots[kept], flags).rays(eye[away], look, threads=1).distance - hit.distance[away] if kept.any() \
            else np.full(away.sum(), np.inf)
        shares = [float((behind > SKIN).sum() / n), float(((behind > 0.05) & (behind <= SKIN)).sum() / n)]
        worst[pitch < 0] = [max(a, b) for a, b in zip(worst[pitch < 0], shares)]
    return worst


def measure(parts, palette, shell=True):
    """Everything about a mesh. palette: materials.json; shell: whether to look for holes in it."""
    seen, hulls = [p for p in parts if not p.hull], [p for p in parts if p.hull]
    f = {"seen": [_part(p) for p in seen], "hulls": [_hull(p) for p in hulls],
         "slots": [s for p in seen for s in p.slots], "colours": any(len(p.colours) for p in seen),
         "normals": all(len(p.normals) for p in seen), "uv_sets": min([p.uv_sets for p in seen], default=0),
         "names": [p.name for p in parts]}
    sound = all("box" in s for s in f["seen"]) and bool(seen)
    soft = {n for n, m in palette.items() if m["kind"] in SOFT}
    f["fit"] = _fit(seen, hulls, soft) if sound and hulls and not any(h["bad"] for h in f["hulls"]) else None
    f["shell"] = _shell(seen, palette) if sound and shell else None
    return f


def of(world):
    """measure() of every mesh of the manifest."""
    looks = {n: [m["kind"], island.material_flags(m)] for n, m in world.materials.items()}
    store = cxx.cache_dir("meshfacts")
    mark = cxx.digest(Path(__file__), *(Path(kernel.__file__).with_name(n) for n in ("kernel.cpp", "kernel_mesh.h")), json.dumps(looks, sort_keys=True))[:16]
    path = store / "facts.json"
    try:
        known = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        known = {}
    known = known if known.get("mark") == mark else {}
    keys = world.meshes.keys
    old = known.get("facts", {})
    todo = [n for n in keys if keys[n] not in old]

    def work(name):
        # (a hole in a building is seen from inside: the pictures look for those)
        folder = world.meshes.entry[name]["folder"].split("/")[0]
        return measure(world.meshes.parts(name), world.materials, shell=folder in ("Props", "Doors", "Characters"))
    if todo:
        kernel.library()
        with concurrent.futures.ThreadPoolExecutor(2) as pool:
            old = {**{keys[n]: old[keys[n]] for n in keys if keys[n] in old}, **dict(zip([keys[n] for n in todo], pool.map(work, todo)))}
        cxx.publish(path, lambda tmp: Path(tmp).write_text(json.dumps({"mark": mark, "facts": old}), encoding="utf-8"))
    return {n: old[k] for n, k in keys.items()}


if __name__ == "__main__":
    if sys.argv[1:] != ["--budget"]:
        raise SystemExit(__doc__)
    counts = {n: sum(s["tris"] for s in f["seen"]) for n, f in sorted(of(island.load()).items())}
    BUDGET.write_text(json.dumps(counts, indent=0) + "\n", encoding="utf-8", newline="\n")
    print(f"{len(counts)} meshes, {sum(counts.values())} triangles")
