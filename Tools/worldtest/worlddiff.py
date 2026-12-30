"""What two builds of the island have that differs, in the words of somebody who walks through it.

    before, after = Snapshot.of(world_a), Snapshot.of(world_b)       # plain data: goes from one process to another
    for c in compare(before, after): print(c.what, c.name, c.detail)

Everything the level builder places becomes a row: what it is (category, name), its settings, and its transform. Rows are
matched by what they are and where they stand, never by their order: a layout that lists its benches the other way round is
the same layout.
"""

from __future__ import annotations

import hashlib
import json
import math
from dataclasses import dataclass, field

import numpy as np

import engine
import fbx
import island

SAME_CM, SAME_DEG, SAME_SCALE = 0.5, 0.1, 0.001        # below this a thing has not moved, turned or grown
NEAR_CM = 5000.0                                       # farther away it is another one, unless there is only one of it
LONG = 160                                             # characters of a setting that are kept as text

# actor class -> (category, the property that names it)
NAMED = {
    "DAStudentNPC": ("student", "display_name"), "DANpcSpawnPoint": ("spawn point", "spawn_point_id"),
    "DALocationVolume": ("area", "location_id"), "DAInteriorPortal": ("portal", "portal_id"), "DASceneAnchor": ("scene mark", "anchor_id"),
    "DAEmitter": ("effect", "kind"), "DAAmbientSound": ("sound", "sound"), "DAInteractable": ("interaction", "title"),
    "DABirdFlock": ("birds", "kind"), "DADoor": ("door", "leaf_mesh"),
}
WITH_MESH = {"StaticMeshActor", "DAFloatingActor", "DASpinner", "DAInstancedScatter"}


# --------------------------------------------------------------------------- one world as rows
def plain(value):
    """A property value as JSON has it."""
    if isinstance(value, bool) or value is None:
        return value
    if isinstance(value, (int, float)):
        return float(f"{value:.7g}")
    if isinstance(value, str):
        return value if len(value) <= LONG else f"{len(value)} characters #{hashlib.sha256(value.encode()).hexdigest()[:10]}"
    if isinstance(value, engine.Actor):
        return f"<{value.kind}>"
    if isinstance(value, engine.Object):
        # (settings of the post process hold values of their own)
        return {k: plain(v) for k, v in value.props.items()} if value.props else value.name
    if isinstance(value, engine._Kind):
        return value.kind
    if isinstance(value, engine.WeightedBlendable):
        return [value.weight, plain(value.object)]
    if isinstance(value, engine.Transform):
        return [plain(v) for v in (value.translation, value.rotation, value.scale3d)]
    if isinstance(value, (engine.Color, engine.LinearColor)):
        return [plain(v) for v in (value.r, value.g, value.b, value.a)]
    if isinstance(value, dict):
        return {str(k): plain(v) for k, v in value.items()}
    if hasattr(value, "__iter__"):
        rows = [plain(v) for v in value]
        text = json.dumps(rows)
        return rows if len(text) <= LONG else f"{len(rows)} values #{hashlib.sha256(text.encode()).hexdigest()[:10]}"
    return str(value)


def _settings(a):
    """What is set on an actor besides its place and its mesh."""
    out = {k: plain(v) for k, v in a.props.items() if not (k == "tags" and [str(t) for t in v] == ["DA_Generated"])}
    out.update({k: plain(v) for k, v in a.calls.items() if k != "refresh_door"})
    for part in a.parts.values():
        out.update({f"{k}": plain(v) for k, v in part.props.items()})
        for k, args in part.calls.items():
            if k != "set_static_mesh":
                name = k if isinstance(k, str) else f"{k[0]} {k[1]}"
                out[name.removeprefix("set_")] = plain(args[0] if len(args) == 1 or name == "set_light_color" else args[1:] if name != k else args)
    if a.hidden:
        out["hidden"] = True
    for k in [k for k, v in out.items() if isinstance(v, dict)]:
        out.update({f"{k}.{inner}": v for inner, v in out.pop(k).items()})
    return out


def sign_extent(text, height, yaw):
    """Half the size of a text in the world (about: a letter is a little over half as wide as it is high)."""
    w, y = height * 0.28 * max(map(len, text.split("\n"))), math.radians(yaw + 90.0)
    return np.array([abs(math.cos(y)) * w + 1, abs(math.sin(y)) * w + 1, height / 2])


@dataclass
class Snapshot:
    names: list                     # (category, name)
    settings: list                  # dicts
    name: np.ndarray                # per row: number in names,
    setting: np.ndarray             # in settings,
    place: np.ndarray               # (N, 9) location, pitch yaw roll, scale,
    item: np.ndarray                # and the number of its item in the scene, or -1
    size: np.ndarray                # (N, 2, 3) its box in the world
    meshes: dict
    materials: dict
    zones: list
    complaints: list
    counts: dict = field(default_factory=dict)

    @classmethod
    def of(cls, world):
        names, settings, rows = {}, {}, ([], [], [], [])

        def put(what, setting, places, items):
            n = names.setdefault(what, len(names))
            s = settings.setdefault(json.dumps(setting, sort_keys=True, ensure_ascii=False), len(settings))
            rows[0].extend([n] * len(places))
            rows[1].extend([s] * len(places))
            rows[2].append(np.asarray(places, np.float64).reshape(-1, 9))
            rows[3].extend(items)

        # the number of each actor's first item; the instances of a group follow each other
        first, only_hull, last = {}, {}, None
        for i, it in enumerate(world.items):
            if it.actor is not last or it.collision:
                (only_hull if it.collision else first).setdefault(id(it.actor), i)
                last = it.actor
        first = {**only_hull, **first}                         # (a hidden box is only there as its hull)
        for a in world.actors:
            place = [*a.location, *a.rotation, *a.scale]
            if a.kind == "DAInstancedScatter":
                mesh, transforms, near, far, collides, shadow = a.instances
                setting = {"placed as": a.kind, "fades from": near, "drawn to": far, "collides": collides, "cast_shadow": shadow, **_settings(a)}
                rows_of = [(*t.translation, *t.rotation, *t.scale3d) for t in transforms]
                put(("mesh", mesh.name), setting, rows_of, range(first[id(a)], first[id(a)] + len(transforms)) if id(a) in first else [-1] * len(transforms))
                continue
            setting = _settings(a)
            if a.kind in WITH_MESH:
                part = next(p for p in a.parts.values() if p.kind == "StaticMeshComponent")
                what = "mesh", part.calls["set_static_mesh"][0].name
                setting["placed as"] = a.kind
            elif a.kind in NAMED:
                category, key = NAMED[a.kind]
                what = category, str(plain(a.props.get(key)) or a.label).split(".")[-1]
                setting.pop(key, None)
            elif a.kind in ("PointLight", "SpotLight"):
                what = "lamp", a.kind
            elif a.kind == "TextRenderActor":
                what = "text", str(setting.pop("text", ""))
            elif a.kind == "DecalActor":
                what = "decal", str(setting.pop("decal_material", ""))
            elif a.kind == "NavMeshBoundsVolume":
                what = "walkable volume", a.label
            else:
                what = "environment", a.kind
            put(what, setting, [place], [first.get(id(a), -1)])
        if world.build.settings is not None:
            put(("environment", "WorldSettings"), {k: plain(v) for k, v in world.build.settings.props.items()},
                [[0, 0, 0, 0, 0, 0, 1, 1, 1]], [-1])
        place, item = np.concatenate(rows[2]), np.array(rows[3], np.int64)
        size = np.repeat(place[:, None, :3], 2, 1) + np.array([[-30.0] * 3, [30.0] * 3])
        size[item >= 0] = world.scene.bounds[item[item >= 0]]
        names, number, told = list(names), np.array(rows[0], np.int64), [json.loads(s) for s in settings]
        kind = np.array([category for category, _ in names])[number]
        size[(kind == "student") | (kind == "spawn point")] += [[-10, -10, -65], [10, 10, 65]]      # about a person
        for row in np.flatnonzero(kind == "text"):
            e = sign_extent(names[number[row]][1], told[rows[1][row]]["world_size"], place[row, 4])
            size[row] = place[row, :3] + np.array([-e, e])
        meshes = {n: {"key": world.meshes.keys[n], **world.meshes.info[n], **{k: e.get(k) for k in ("file", "folder", "collision", "nanite")}}
                  for n, e in world.meshes.entry.items()}
        b = world.build
        return cls(names, told, number, np.array(rows[1], np.int64), place, item, size,
                   meshes, world.materials, world.zones, [*b.problems, *b.errors, *b.warnings],
                   {"actors": len(world.actors), "placed": len(place)})

    def where(self, point):
        return island.Island.where(self, point)


# --------------------------------------------------------------------------- matching
@dataclass
class Change:
    category: str
    name: str
    what: str                       # added, removed, moved, replaced, changed
    before: int                     # row in the snapshot before, or -1
    after: int                      # row in the snapshot after, or -1
    detail: str = ""
    settings: dict = field(default_factory=dict)        # {setting: [before, after]}


def _mixed(rows):
    """One number per row of integers."""
    out = np.zeros(len(rows), np.uint64)
    for column in rows.T:
        out = (out ^ column.astype(np.uint64)) * np.uint64(0x9E3779B97F4A7C15)
        out ^= out >> np.uint64(31)
    return out


def _left_over(a, b):
    """Row numbers of a and of b that have no equal partner. Equal rows count one by one: three here and two there leave one."""
    def numbered(keys):
        order = np.argsort(keys, kind="stable")
        s = keys[order]
        first = np.ones(len(s), bool)
        first[1:] = s[1:] != s[:-1]
        at = np.arange(len(s))
        out = np.empty(len(s), np.uint64)
        out[order] = _mixed(np.column_stack([s.astype(np.int64), at - np.maximum.accumulate(np.where(first, at, 0))]))
        return out
    ka, kb = numbered(_mixed(a)), numbered(_mixed(b))
    return np.flatnonzero(~np.isin(ka, kb)), np.flatnonzero(~np.isin(kb, ka))


def _pairs(a, b, reach):
    """Pairs (i, j) of points of a and b that are each other's nearest within reach, nearest first."""
    out = []
    ia, ib = np.arange(len(a)), np.arange(len(b))
    for radius in [r for r in (1.0, 100.0, 1000.0, 5000.0) if r < reach] + [reach]:
        for _ in range(12):
            if not len(ia) or not len(ib):
                return out
            if len(ia) * len(ib) <= 4_000_000 or not math.isfinite(radius):
                p, q = np.repeat(np.arange(len(ia)), len(ib)), np.tile(np.arange(len(ib)), len(ia))
            else:                                               # only neighbours of a grid of that size
                low = np.minimum(a[ia].min(0), b[ib].min(0))[:2]
                ca, cb = ((a[ia][:, :2] - low) // radius).astype(np.int64) + 1, ((b[ib][:, :2] - low) // radius).astype(np.int64) + 1
                wide = max(ca[:, 1].max(), cb[:, 1].max()) + 2
                kb = cb[:, 0] * wide + cb[:, 1]
                order = np.argsort(kb)
                kb, p, q = kb[order], [], []
                for dx in (-1, 0, 1):
                    for dy in (-1, 0, 1):
                        want = (ca[:, 0] + dx) * wide + ca[:, 1] + dy
                        lo, hi = np.searchsorted(kb, want), np.searchsorted(kb, want, "right")
                        n = hi - lo
                        if n.sum() > 30_000_000:                # (planted anew all over: nothing to follow)
                            return out
                        p.append(np.repeat(np.arange(len(ia)), n))
                        q.append(order[np.repeat(lo - (np.cumsum(n) - n), n) + np.arange(n.sum())])
                p, q = np.concatenate(p), np.concatenate(q)
            d = np.linalg.norm(a[ia[p]] - b[ib[q]], axis=1)
            keep = d <= radius
            p, q, d = p[keep], q[keep], d[keep]
            if not len(p):
                break
            order = np.lexsort((q, p, d))
            p, q = p[order], q[order]
            best_p, best_q = np.full(len(ia), -1), np.full(len(ib), -1)
            best_p[p[::-1]], best_q[q[::-1]] = q[::-1], p[::-1]        # (the last write is the nearest)
            got = np.flatnonzero((best_p >= 0) & (best_q[best_p] == np.arange(len(ia))))
            out += zip(ia[got].tolist(), ib[best_p[got]].tolist())
            ia, ib = np.delete(ia, got), np.delete(ib, best_p[got])
    return out


def turned(a, b):
    """Degrees between two rotations (pitch, yaw, roll)."""
    m = np.array(engine.axes(a)) @ np.array(engine.axes(b)).T
    return math.degrees(math.acos(max(-1.0, min(1.0, (np.trace(m) - 1) / 2))))


def _number(v):
    return f"{v:.0f}" if abs(v) >= 10 else f"{v:.1f}"


def journey(a, b):
    """How a thing went from one place to another: "320 cm east, turned 90 degrees". Empty: it stayed."""
    d, out = b[:3] - a[:3], []
    if np.linalg.norm(d) > SAME_CM:
        ways = [f"{_number(abs(v))} cm {word[int(v > 0)]}" for v, word in zip(d, (("west", "east"), ("north", "south"), ("down", "up"))) if abs(v) > SAME_CM / 2]
        out.append(", ".join(ways))
    if (t := turned(a[3:6], b[3:6])) > SAME_DEG:
        yaw = (b[4] - a[4] + 180) % 360 - 180
        level = abs(a[3]) + abs(a[5]) + abs(b[3]) + abs(b[5]) < 1e-3
        out.append(f"turned {_number(abs(yaw))} degrees {'clockwise' if yaw > 0 else 'counterclockwise'}" if level else f"turned {_number(t)} degrees")
    ratio = b[6:9] / np.where(a[6:9] == 0, 1e-9, a[6:9])
    if np.abs(ratio - 1).max() > SAME_SCALE:
        even = np.ptp(ratio) < 1e-3
        out.append(f"scaled by {ratio[0]:.3g}" if even else "scaled by " + " x ".join(f"{r:.3g}" for r in ratio))
    return ", ".join(out)


def _differ(a, b):
    return {k: [a.get(k), b.get(k)] for k in sorted({*a, *b}) if a.get(k) != b.get(k)}


def _say(settings):
    def short(v):
        if v is None:
            return "(not set)"
        text = json.dumps(v, ensure_ascii=False) if not isinstance(v, str) else v
        return text if len(text) <= 60 else text[:57] + "..."
    return "; ".join(f"{k}: {short(x)} -> {short(y)}" for k, (x, y) in settings.items())


def compare(before, after):
    """The Changes of everything placed. (Meshes, materials and textures: see compare_meshes, compare_materials.)"""
    numbers = {}
    na = np.array([numbers.setdefault(n, len(numbers)) for n in map(tuple, before.names)])
    nb = np.array([numbers.setdefault(n, len(numbers)) for n in map(tuple, after.names)])
    known = {}
    sa = np.array([known.setdefault(json.dumps(s, sort_keys=True), len(known)) for s in before.settings])
    sb = np.array([known.setdefault(json.dumps(s, sort_keys=True), len(known)) for s in after.settings])

    def rows(s, n, p):
        return np.column_stack([n[s.name], p[s.setting], np.round(s.place * 1000).astype(np.int64)])
    ra, rb = rows(before, na, sa), rows(after, nb, sb)
    left_a, left_b = _left_over(ra, rb)
    names, out = list(numbers), []

    def note(i, j, replaced=False):
        a, b = before.place[i], after.place[j]
        moved, settings = journey(a, b), _differ(before.settings[before.setting[i]], after.settings[after.setting[j]])
        category, old = names[ra[i, 0]]
        new = names[rb[j, 0]][1]
        if replaced:
            detail = "; ".join(x for x in (f'"{old}" -> "{new}"', moved, _say(settings)) if x)
            out.append(Change(category, new, "replaced", int(i), int(j), detail, settings))
        elif moved or settings:                        # (else it is the noise of rounding)
            out.append(Change(category, new, "moved" if moved else "changed", int(i), int(j), "; ".join(x for x in (moved, _say(settings)) if x), settings))

    def settle(chosen_a, chosen_b, reach, replaced=False):
        """Pair up what lies within reach; returns what stays alone."""
        done = _pairs(before.place[chosen_a][:, :3], after.place[chosen_b][:, :3], reach)
        for i, j in done:
            note(chosen_a[i], chosen_b[j], replaced)
        return np.delete(chosen_a, [i for i, _ in done]), np.delete(chosen_b, [j for _, j in done])

    def by(column, a, b):
        ka, kb = column[ra[a, 0]], column[rb[b, 0]]
        for k in np.intersect1d(ka, kb):
            yield a[ka == k], b[kb == k]

    def through(column, a, b, reach, replaced=False):
        gone_a, gone_b = [], []
        for x, y in by(column, a, b):
            far = reach
            if reach == NEAR_CM and len(x) == len(y) == 1:      # the only one of its name went away: still the same one
                far = np.inf
            u, v = settle(x, y, far, replaced)
            gone_a.append(np.setdiff1d(x, u))
            gone_b.append(np.setdiff1d(y, v))
        return (np.setdiff1d(a, np.concatenate(gone_a)) if gone_a else a), (np.setdiff1d(b, np.concatenate(gone_b)) if gone_b else b)

    own = np.arange(len(names))
    categories = sorted({c for c, _ in names})
    kind = np.array([categories.index(c) for c, _ in names], np.int64)
    left_a, left_b = through(own, left_a, left_b, SAME_CM)                  # the same thing in the same place, set differently
    left_a, left_b = through(kind, left_a, left_b, SAME_CM, replaced=True)  # another thing in its place
    left_a, left_b = through(own, left_a, left_b, NEAR_CM)                  # the same thing, elsewhere
    out += [Change(*names[ra[i, 0]], "removed", int(i), -1) for i in left_a]
    out += [Change(*names[rb[j, 0]], "added", -1, int(j)) for j in left_b]
    return out


# --------------------------------------------------------------------------- meshes and materials
def _triangle_keys(part_corners, shift=0.0):
    """One number per triangle that does not depend on where its corners start."""
    q = np.round(part_corners * 20.0 + shift).astype(np.int64)             # half a millimetre
    k = (q * np.array([73856093, 19349663, 83492791], np.int64)).sum(2).astype(np.uint64) * np.uint64(0x9E3779B97F4A7C15)
    k ^= k >> np.uint64(31)
    return k[:, 0] + k[:, 1] + k[:, 2]


def _same_triangles(a, b, looks_a, looks_b):
    """(numbers of the triangles of a that are in b as well, which those are in b, gone from a, new in b). A corner on the border
    between two cells of the grid falls to either side with the last digit of an export, so what one grid leaves over is looked
    for in shifted ones. looks: (T, K) numbers that tell triangles in one place apart (their slot, where they face)."""
    left_a, left_b, pairs = np.arange(len(a)), np.arange(len(b)), []
    for shift in (0.0, 0.5, 0.27, 0.77, 0.11, 0.63):
        if not len(left_a) or not len(left_b):
            break
        found = []
        for corners, looks, left in ((a, looks_a, left_a), (b, looks_b, left_b)):
            keys = _triangle_keys(corners[left], shift)
            order = np.lexsort([*np.round(looks[left].T, 1), keys])
            keys = keys[order]
            first = np.r_[True, keys[1:] != keys[:-1]] if len(keys) else np.zeros(0, bool)
            nth = np.arange(len(keys)) - np.maximum.accumulate(np.where(first, np.arange(len(keys)), 0))
            found.append((keys + nth.astype(np.uint64) * np.uint64(0x9E3779B97F4A7C15), left[order]))
        _, i, j = np.intersect1d(found[0][0], found[1][0], return_indices=True)
        pairs.append((found[0][1][i], found[1][1][j]))
        left_a, left_b = np.setdiff1d(left_a, pairs[-1][0]), np.setdiff1d(left_b, pairs[-1][1])
    both = [np.concatenate([p[k] for p in pairs]) if pairs else np.zeros(0, int) for k in (0, 1)]
    return *both, left_a, left_b


def _looks(side, names):
    """What tells the triangles of _together() apart where two lie in one place."""
    corners, slots, parts = side
    normals = np.concatenate([p.normals for p in parts]).mean(1) if all(len(p.normals) for p in parts) else np.zeros((len(corners), 3))
    return np.c_[[names[str(n)] for n in slots], normals]


def _together(parts, hull):
    chosen = [p for p in parts if p.hull == hull and len(p.tris)]
    if not chosen:
        return None
    slots = np.concatenate([np.array((p.slots or ["None"]), object)[p.slot] for p in chosen])
    return np.concatenate([p.verts[p.tris] for p in chosen]), slots, chosen


def compare_meshes(before, after, file_a, file_b):
    """{mesh: {"text": [...], "spots": [(lo, hi)...]}} of every mesh whose file differs. file_a(name), file_b(name): the FBX.
    spots: boxes in the mesh's own space round what is new or gone in it, the largest first."""
    out = {}
    for name in sorted({*before.meshes, *after.meshes}):
        a, b = before.meshes.get(name), after.meshes.get(name)
        if not a or not b:
            m = a or b
            out[name] = {"what": "added" if b else "removed", "text": [f"{m['seen']:,} triangles"], "spots": []}
            continue
        text, spots = [], []
        for k, word in (("collision", "collision"), ("nanite", "Nanite"), ("folder", "folder")):
            if a[k] != b[k]:
                text.append(f"{word}: {a[k]} -> {b[k]}")
        if a["key"] != b["key"]:
            pa, pb = fbx.read(file_a(name)), fbx.read(file_b(name))
            for hull in (False, True):
                x, y = _together(pa, hull), _together(pb, hull)
                word = "collision hull: " if hull else ""
                if x is None or y is None:
                    if x is not y:
                        text.append(f"{word}{'gone' if y is None else 'new'}")
                    continue
                names = {n: i for i, n in enumerate(sorted({str(n) for side in (x, y) for n in set(side[1])}))}
                i, j, gone, new = _same_triangles(x[0], y[0], _looks(x, names), _looks(y, names))
                if len(gone) or len(new):
                    text.append(f"{word}{len(x[0]):,} -> {len(y[0]):,} triangles ({len(new):,} new, {len(gone):,} gone)")
                    sa, sb = np.ptp(x[0].reshape(-1, 3), 0), np.ptp(y[0].reshape(-1, 3), 0)
                    if np.abs(sa - sb).max() > 0.1:
                        text.append(f"{word}size " + " x ".join(f"{v / 100:.2f}" for v in sa) + " m -> " + " x ".join(f"{v / 100:.2f}" for v in sb) + " m")
                    if not hull:
                        spots = _spots(np.concatenate([x[0][gone], y[0][new]]))
                elif not hull:
                    if (x[1][i].astype(str) != y[1][j].astype(str)).any():
                        text.append("faces have other materials")
                    for what, words in (("normals", "shading normals"), ("uvs", "texture coordinates"), ("colours", "vertex colours")):
                        u, v = (np.concatenate([getattr(p, what) for p in side[2]]) for side in (x, y))
                        if u.shape != v.shape or len(u) and np.abs(u[i].mean(1) - v[j].mean(1)).max() > 0.01:
                            text.append(f"{words} changed")
            if a["slots"] != b["slots"]:
                fresh, lost = [s for s in b["slots"] if s not in a["slots"]], [s for s in a["slots"] if s not in b["slots"]]
                text.append("materials: " + (", ".join([f"+{s}" for s in fresh] + [f"-{s}" for s in lost]) or "in another order"))
            if not text:
                continue                                                    # exported again, the same mesh
        if text:
            if not spots and b["bounds"]:
                spots = [(b["bounds"][0], b["bounds"][1])]
            out[name] = {"what": "changed", "text": text, "spots": spots}
    return out


def _spots(corners, most=3):
    """Up to three boxes round the places with the most changed surface."""
    if not len(corners):
        return []
    area = np.linalg.norm(np.cross(corners[:, 1] - corners[:, 0], corners[:, 2] - corners[:, 0]), axis=1) + 1.0
    middle, out, left = corners.mean(1), [], np.ones(len(corners), bool)
    if np.ptp(corners.reshape(-1, 3), 0).max() < 1500.0:
        return [(corners.min((0, 1)).tolist(), corners.max((0, 1)).tolist())]
    while left.any() and len(out) < most:
        cells, which = np.unique((middle[left] // 400.0).astype(np.int64), axis=0, return_inverse=True)
        best = (cells[np.bincount(which.ravel(), area[left]).argmax()] + 0.5) * 400.0
        near = left & (np.abs(middle - best).max(1) < 600.0)
        spot = np.clip(corners[near], best - 900.0, best + 900.0)
        out.append((spot.min((0, 1)).tolist(), spot.max((0, 1)).tolist()))
        left &= np.abs(middle - best).max(1) >= 1500.0
    return out


def compare_materials(before, after):
    """{material: {"what", "text", "settings"}}"""
    out = {}
    for name in sorted({*before.materials, *after.materials}):
        a, b = before.materials.get(name), after.materials.get(name)
        if a is None or b is None:
            out[name] = {"what": "removed" if b is None else "added", "text": "", "settings": {}}
        elif a != b:
            settings = _differ(a, b)
            if "color" in settings:
                settings.pop("color_linear", None)              # (the same colour again)
            out[name] = {"what": "changed", "text": _say(settings), "settings": settings}
    return out


def textures_of(spec):
    """The texture files a material names."""
    detail = [f"T_{spec['detail']}_D", f"T_{spec['detail']}_N"] if spec.get("detail") else []
    return {v for k, v in spec.items() if isinstance(v, str) and k in ("base", "normal", "orm", "texture")} | set(detail)
