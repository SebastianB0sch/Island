"""What did my change do to the island? Without booting the game.

    python Tools/worldtest/changes.py                     # the working tree against the last commit
    python Tools/worldtest/changes.py HEAD~3              # ... against an older one
    python Tools/worldtest/changes.py main my-branch      # one commit against another
    python Tools/worldtest/changes.py --json -            # for a tool: one JSON object instead of the text

Builds both islands with their own level scripts, layout and meshes (a few seconds each; meshes seen before are cached) and
says what is different: meshes, materials and textures, everything placed that came, went, moved, turned or was set
differently, and what it costs to draw. Then it goes to the places that changed and takes their picture before and after,
into one HTML file that needs nothing else (default: Tools/.cache/tests/changes/report.html).

Exit status: 0 the island is the same, 1 it is different, 2 it could not be told.

What it cannot see: how a master material or the C++ draws and moves things. Changes to those files are listed at the end.
"""

from __future__ import annotations

import argparse
import base64
import concurrent.futures
import contextlib
import html
import io
import json
import math
import multiprocessing
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import budget  # noqa: E402
import duel_academy_loader  # noqa: E402
import engine  # noqa: E402
import island  # noqa: E402
import reflect  # noqa: E402
import render  # noqa: E402
import views  # noqa: E402
import worlddiff  # noqa: E402
from kernel import cxx  # noqa: E402

REPO = HERE.parents[1]
GAME = "DuelAcademyIsland"
# what the island is made of, and which of it only the engine can show
WORLD = [f"{GAME}/SourceAssets", f"{GAME}/Content/Python", f"{GAME}/Content/Data/World", f"{GAME}/Source/{GAME}/Public", "Tools/tour"]
ENGINE_ONLY = re.compile(rf"{GAME}/(Source/.*\.(cpp|h)|Config/.*|Content/Python/duel_academy/(materials|importer|water\w*|fab_\w+)\.py"
                         r"|SourceAssets/(Audio|Heightmap|Meshes/Characters|Textures/Characters)/.*)$")
PLACES, SPREAD = 12, 1500.0             # pictures at most; changes nearer than that share one
LOOK = (800, 450)
FOV = 60.0


class Trouble(Exception):
    """The comparison is not possible; the text says why."""


# --------------------------------------------------------------------------- the files of a commit
def git(*args, data=None):
    run = subprocess.run(["git", "-C", str(REPO), *args], input=data, capture_output=True)
    if run.returncode:
        raise Trouble(f"git {args[0]}: {run.stderr.decode('utf-8', 'replace').strip()}")
    return run.stdout


def names(raw):
    return [n for n in raw.decode("utf-8", "surrogateescape").split("\0") if n]


def differing(ref, other=None):
    """The files that differ between a commit and the working tree, or another commit."""
    changed = names(git("diff", "--name-only", "--no-renames", "-z", ref, *([other] if other else []), "--"))
    return changed + ([] if other else names(git("ls-files", "--others", "--exclude-standard", "-z", "--", *WORLD)))


def link(source, target):
    """(A hard link changes the inode's time, and git would read the whole gigabyte again to see that nothing changed;
    Windows wants special rights for the other kind.)"""
    try:
        (os.link if os.name == "nt" else os.symlink)(source, target)
    except OSError:
        shutil.copy2(source, target)


@contextlib.contextmanager
def checkout(ref):
    """A directory with the files of a commit that the island is made of. What the working tree has unchanged is linked, not
    copied: 1 GB of assets costs a moment, and the mesh cache knows the files again."""
    commit = git("rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}").decode().strip()
    entries = [e.split("\t", 1) for e in names(git("ls-tree", "-r", "-z", commit, "--", *WORLD, "Docs"))]
    if not any(p.startswith(WORLD[0]) for _, p in entries):
        raise Trouble(f"{ref} has no {WORLD[0]}")
    other = set(differing(commit))
    store = cxx.cache_dir("refs")
    for old in store.iterdir() if store else ():                # (left behind by a run that was killed)
        if old.stat().st_mtime < time.time() - 86400:
            shutil.rmtree(old, ignore_errors=True)
    root = Path(tempfile.mkdtemp(prefix="ref-", dir=store))
    try:
        wanted, folders = [], set()
        for head, path in entries:
            target = root / path
            if target.parent not in folders:
                target.parent.mkdir(parents=True, exist_ok=True)
                folders.add(target.parent)
            if path not in other and (REPO / path).is_file():
                link(REPO / path, target)
            else:
                wanted.append((head.split()[2], target))
        raw, at = git("cat-file", "--batch", data="\n".join(b for b, _ in wanted).encode() + b"\n") if wanted else b"", 0
        for blob, target in wanted:
            end = raw.index(b"\n", at)
            head = raw[at:end].split()
            if len(head) != 3:
                raise Trouble(f"{ref}: {target.relative_to(root)} is not in this repository (a shallow clone?)")
            size = int(head[2])
            target.write_bytes(raw[end + 1:end + 1 + size])
            at = end + 2 + size
        yield root
    finally:
        shutil.rmtree(root, ignore_errors=True)


def aim(root):
    """Point the world test modules of this process at another checkout."""
    engine.REPO, engine.PROJECT = Path(root), Path(root) / GAME
    engine.ASSETS_DIR = island.SOURCE = engine.PROJECT / "SourceAssets"
    reflect.PUBLIC = engine.PROJECT / "Source" / GAME / "Public"
    reflect.module.cache_clear()
    duel_academy_loader.PYTHON = engine.PROJECT / "Content" / "Python"
    views.TOUR = engine.REPO / "Tools" / "tour"
    island.load.cache_clear()
    render._texture.cache_clear()
    render._ground.cache_clear()


# --------------------------------------------------------------------------- what runs beside each world
_LOAD = None


def _load():
    global _LOAD
    if _LOAD is None or _LOAD.world is not island.load():
        _LOAD = budget.Load(island.load())
    return _LOAD


def snapshot():
    return worlddiff.Snapshot.of(island.load())


def cameras():
    return [v for make in budget.GROUPS.values() for v in make(island.load())]


def survey(chosen):
    """From every camera: its cost, and a small picture as (distance, material, normal)."""
    load, w = _load(), island.load()
    cost, seen = {}, {}
    for v in chosen:
        px = load.picture(v)
        cost[v.name] = load.view(v, px)
        seen[v.name] = px["depth"].copy(), px["mat"].astype(np.int16), np.round(px["normal"] * 100).astype(np.int8), px["glass"].astype(np.float32)
    return {"views": cost, "zones": load.zones(), "totals": {"island": load.totals()}}, seen, w.material_names


def wearing(material, most=2):
    """Boxes round surfaces of a material: [(item, lo, hi)], on the smallest meshes that have it."""
    w, out = island.load(), []
    for mesh in sorted((m for m, hulls in w.mesh_names if not hulls), key=lambda m: w.meshes.info[m]["seen"]):
        slots = [i for i, s in enumerate(w.meshes.info[mesh]["slots"]) if island.palette_key(s, w.materials) == material]
        if not slots:
            continue
        item = next((i for i, it in enumerate(w.items) if it.mesh == mesh and w.mask[i] & island.SEEN), -1)
        corners = [p.verts[p.tris[p.slot == k]] for p in w.meshes.parts(mesh) if not p.hull for k, s in enumerate(p.slots)
                   if island.palette_key(s, w.materials) == material]
        corners = np.concatenate(corners) if corners else np.zeros((0, 3, 3))
        if item < 0 or not len(corners):
            continue
        for lo, hi in worlddiff._spots(corners, 1):
            out.append((item, *world_box(w.matrix[item], lo, hi)))
        if len(out) >= most:
            break
    return out


def world_box(matrix, lo, hi):
    p = np.array([[(lo, hi)[k >> a & 1][a] for a in range(3)] for k in range(8)]) @ matrix[1:] + matrix[0]
    return p.min(0), p.max(0)


def items_of(mesh, most=2):
    """Items that show a mesh, those near a place people arrive at first, with their matrices."""
    w = island.load()
    found = np.array([i for i, it in enumerate(w.items) if it.mesh == mesh and w.mask[i] & island.SEEN], np.int64)
    if not len(found):
        return [], 0
    spawn = np.array([list(z.props["spawn_location"]) for z in w.of("DALocationVolume")]).reshape(-1, 3)
    if len(spawn):
        at = w.scene.bounds[found].mean(1)
        found = found[np.argsort(np.linalg.norm(at[:, None] - spawn[None], axis=2).min(1), kind="stable")] if len(found) < 20000 else found
    return [(int(i), w.matrix[i]) for i in found[:most]], len(found)


def _targets(item, lo, hi, count=24):
    """Points on what stands in a box: on the item's own surface, or, without one, the middle of the box."""
    w = island.load()
    lo, hi = np.asarray(lo, float), np.asarray(hi, float)
    if item < 0:
        return ((lo + hi) / 2)[None]
    block = w.meshes.block(w.items[item].mesh, w.items[item].collision)
    tris, at = int(block[8:12].view(np.int32)[0]), int(block[24:32].view(np.int64)[0])                  # (struct Header)
    m = w.matrix[item]
    corner = np.asarray(block[at:at + 36 * tris]).view(np.float32).reshape(-1, 3, 3) @ m[1:] + m[0]
    middle = corner.mean(1)
    inside = np.flatnonzero(np.all((middle >= lo - 1) & (middle <= hi + 1), 1))
    if not len(inside):
        return ((lo + hi) / 2)[None]
    area = np.linalg.norm(np.cross(corner[inside, 1] - corner[inside, 0], corner[inside, 2] - corner[inside, 0]), axis=1) + 1e-6
    pick = np.random.default_rng(1).choice(len(inside), count, p=area / area.sum())
    return middle[inside[pick]]


def judge(eyes, wanted):
    """How well each eye sees the wanted things [(item, lo, hi)]: the share of their points in plain view, or -1 for an eye in a
    wall, under the ground or right in front of something."""
    w = island.load()
    eyes = np.asarray(eyes, float)
    score = np.zeros(len(eyes))
    for item, lo, hi, *_ in wanted:
        points = _targets(item, lo, hi)
        o = np.repeat(eyes, len(points), 0)
        d = np.tile(points, (len(eyes), 1)) - o
        r = w.scene.rays(o, d, far=1.02, mask=island.SEEN, opaque=True)
        depth = 3 + float(np.min(np.asarray(hi, float) - lo)) / 2       # (a lamp in its shade, a sign on its wall)
        clear = ~r.hit | (r.distance > 0.995) | (r.item == item if item >= 0 else (1 - r.distance) * np.linalg.norm(d, axis=1) < depth)
        score += clear.reshape(len(eyes), -1).mean(1) / len(wanted)
    some = np.flatnonzero(score > 0.05)
    if not len(some):
        return score
    way = np.array([[math.cos(a) * math.cos(p), math.sin(a) * math.cos(p), math.sin(p)] for p in (-0.6, 0.1, 0.8) for a in np.arange(6) * math.pi / 3])
    r = w.scene.rays(np.repeat(eyes[some], len(way), 0), np.tile(way, (len(some), 1)), mask=island.SEEN, opaque=True)
    flags = np.array([island.material_flags(w.materials[n]) & 1 for n in w.material_names] + [0])
    one_sided = np.zeros(len(r.item), bool)
    hit = np.flatnonzero(r.hit)
    slots = [island.palette_key(w.slot_name(r.item[i], r.slot[i]), w.materials) for i in hit]
    number = {n: k for k, n in enumerate(w.material_names)}
    one_sided[hit] = [not flags[number.get(s, -1)] for s in slots]
    behind = (r.back & one_sided).reshape(len(some), -1).mean(1)
    near = w.scene.closest(eyes[some], reach=35.0, mask=island.SEEN).hit
    score[some[(behind > 0.12) | near]] = -1.0
    return score


def look(eye, axes, fov, size):
    """A picture as an (H, W, 3) array."""
    w = island.load()
    px = render.take(w, eye, axes, fov, size, fight=0.0)
    return render.shade(w, px, eye, axes, fov)


class Side:
    """One of the two worlds, alive in a process of its own."""

    def __init__(self, root):
        self.pool = concurrent.futures.ProcessPoolExecutor(1, multiprocessing.get_context("spawn"), initializer=aim, initargs=(str(root),))
        self.root = Path(root)

    def ask(self, what, *args):
        return self.pool.submit(what, *args)

    def file(self, snap):
        return lambda mesh: self.root / GAME / "SourceAssets" / snap.meshes[mesh]["file"]


# --------------------------------------------------------------------------- the changes, put together
@dataclass
class Event:
    """One line of the report: things that changed in the same way in the same area."""
    kind: str                       # mesh, material, texture, or the category of what is placed
    what: str                       # added, removed, moved, replaced, changed
    name: str
    text: str
    count: int = 1
    place: str = ""
    before: list = field(default_factory=list)          # [(item, lo, hi)] in the world before,
    after: list = field(default_factory=list)           # and after
    weight: float = 0.0
    materials: tuple = ()           # look for these rather than for a place

    def line(self):
        many = f"{self.count:,} x " if self.count > 1 else ""
        return f"{self.what:8} {self.kind} {many}{self.name or '(unnamed)'}" + (f" at {self.place}" if self.place else "") + (f": {self.text}" if self.text else "")

    def plain(self):
        return {k: getattr(self, k) for k in ("kind", "what", "name", "count", "place", "text")}


WEIGHT = {"mesh": 1.0, "door": 1.5, "student": 1.2, "lamp": 1.0, "text": 0.8, "portal": 1.2, "environment": 0.0, "walkable volume": 0.0, "area": 0.1,
          "scene mark": 0.4, "spawn point": 0.4, "sound": 0.2}


def placed_events(before, after, changes):
    groups = {}
    for c in changes:
        snap, row = (after, c.after) if c.after >= 0 else (before, c.before)
        zone = snap.where(snap.place[row, :3]).split(" (")[0]
        groups.setdefault((c.category, c.what, c.name, c.detail, zone), []).append(c)
    out = []
    for (category, what, name, detail, _), all_of in groups.items():
        e = Event(category, what, name, detail, len(all_of))
        snap, row = (after, all_of[0].after) if all_of[0].after >= 0 else (before, all_of[0].before)
        e.place = snap.where(snap.place[row, :3]) if category != "environment" else ""
        for side, snap, rows in ((e.before, before, [c.before for c in all_of]), (e.after, after, [c.after for c in all_of])):
            side += [(int(snap.item[r]), *snap.size[r], "" if snap.item[r] >= 0 else snap.names[snap.name[r]][1]) for r in rows if r >= 0]
        size = max((float(np.linalg.norm(hi - lo)) for _, lo, hi, *_ in e.before + e.after), default=0.0)
        e.weight = WEIGHT.get(category, 0.5) * min(size, 6000.0) ** 0.5 * len(all_of) ** 0.4
        out.append(e)
    # many ways of moving are one line: "500 x SM_Rock_A moved, up to 3 m"
    merged = {}
    for e in out:
        merged.setdefault((e.kind, e.what, e.name, e.place.split(" (")[0]), []).append(e)
    out = []
    for (kind, what, name, _), es in merged.items():
        if len(es) <= 4:
            out += es
            continue
        e = Event(kind, what, name, f"in {len(es)} different ways, such as: {es[0].text}", sum(x.count for x in es), es[0].place,
                  [b for x in es for b in x.before], [b for x in es for b in x.after], 1.0)
        e.weight = max(x.weight for x in es) * len(es) ** 0.4
        out.append(e)
    return sorted(out, key=lambda e: -e.weight)


def file_events(before, after, a, b, changed, skip):
    """Meshes, materials and textures. skip: meshes that came or went with everything placed of them need no picture."""
    events, asks = [], []
    for name, m in worlddiff.compare_meshes(before, after, a.file(before), b.file(after)).items():
        e = Event("mesh file", m["what"], name, "; ".join(m["text"]), weight=60.0)
        events.append(e)
        if m["what"] == "changed" and name not in skip:
            asks.append((e, m["spots"], a.ask(items_of, name), b.ask(items_of, name)))
        elif m["what"] == "added" and name not in skip:
            e.text += "; not placed anywhere"
    for e, spots, x, y in asks:
        for side, (items, count) in ((e.before, x.result()), (e.after, y.result())):
            for item, matrix in items[:1]:
                side += [(item, *world_box(np.asarray(matrix), lo, hi)) for lo, hi in spots]
        e.text += f"; placed {y.result()[1]:,} times"
        if e.after:
            e.place = after.where((np.asarray(e.after[0][1]) + e.after[0][2]) / 2)
    palette = worlddiff.compare_materials(before, after)
    for name, m in palette.items():
        events.append(Event("material", m["what"], name, m["text"], weight=50.0, materials=(name,) if m["what"] == "changed" else ()))
    folder = f"{GAME}/SourceAssets/Textures/"
    users = {}
    for name, spec in after.materials.items():
        for t in worlddiff.textures_of(spec):
            users.setdefault(t, []).append(name)
    for path in sorted(p for p in changed if p.startswith(folder) and Path(p).suffix.lower() in (".png", ".jpg", ".jpeg", ".tga")):
        name = path[len(folder):].rsplit(".", 1)[0]
        what, text = compare_pictures(a.root / path, b.root / path)
        if what:
            use = users.get(name, [])
            ground = ["M_Terrain"] if name.startswith("T_Terrain") and "M_Terrain" in after.materials else []
            text = "; ".join(x for x in (text, f"used by {', '.join(use[:6])}{' ...' if len(use) > 6 else ''}" if use else "used by no material of the palette directly") if x)
            events.append(Event("texture", what, name, text, weight=40.0, materials=tuple(use or ground)))
    return events


def compare_pictures(a, b):
    from PIL import Image
    if not a.is_file() or not b.is_file():
        return ("added" if b.is_file() else "removed"), ""
    with Image.open(a) as x, Image.open(b) as y:
        if x.size != y.size:
            return "changed", f"{x.width} x {x.height} -> {y.width} x {y.height} pixels"
        u, v = (np.asarray(i.convert("RGBA"), np.int16) for i in (x, y))
    d = np.abs(u - v).max(2)
    if not d.any():
        return None, ""                                         # saved again, the same picture
    m = [tuple(int(c) for c in i[..., :3].mean((0, 1))) for i in (u, v)]
    return "changed", f"{(d > 2).mean() * 100:.1f} % of its pixels, by up to {d.max()} of 255; mean colour {m[0]} -> {m[1]}"


# --------------------------------------------------------------------------- where to stand
@dataclass
class Shot:
    title: str
    eye: np.ndarray
    axes: np.ndarray
    fov: float
    events: list
    before: list = field(default_factory=list)          # boxes to mark
    after: list = field(default_factory=list)


def gather(events, limit=PLACES):
    """Places to go to: [(lo, hi, events, before, after)], those with the most change first."""
    spots = []
    for e in events:
        if not e.weight or e.materials:
            continue
        boxes = [("before", *b) for b in e.before] + [("after", *b) for b in e.after]
        middle = np.array([(np.asarray(lo) + hi) / 2 for _, _, lo, hi, *_ in boxes]).reshape(-1, 3)
        if len(boxes) > 40:                                                 # a crowd: go where most of them are
            cells, which, n = np.unique((middle // 2000.0).astype(np.int64), axis=0, return_inverse=True, return_counts=True)
            keep = np.flatnonzero(np.isin(which.ravel(), np.argsort(-n, kind="stable")[:2]))[:80]
            boxes = [boxes[i] for i in keep]
        for side, item, lo, hi, *label in boxes:
            spots.append((e.weight, side, item, np.asarray(lo, float), np.asarray(hi, float), *(label or [""]), e))
    out = []
    for weight, side, item, lo, hi, label, e in sorted(spots, key=lambda s: -s[0]):
        for p in out:
            both = np.minimum(p["lo"], lo), np.maximum(p["hi"], hi)
            if np.linalg.norm(both[1] - both[0]) <= max(SPREAD, 1.15 * max(np.linalg.norm(p["hi"] - p["lo"]), np.linalg.norm(hi - lo))):
                p["lo"], p["hi"] = both
                p["weight"] += 0.2 * weight
                break
        else:
            p = {"lo": lo, "hi": hi, "events": [], "before": [], "after": [], "weight": weight}
            out.append(p)
        p[side].append((item, lo, hi, label))
        if e not in p["events"]:
            p["events"].append(e)
    # every line of the report once before any of them twice
    out.sort(key=lambda p: -p["weight"])
    first, again, shown = [], [], set()
    for p in out:
        (first if any(id(e) not in shown for e in p["events"]) else again).append(p)
        shown.update(id(e) for e in p["events"])
    return (first + again)[:limit]


def stand(lo, hi, least=60.0):
    """Eyes round a box, how natural the view from each is, and the box's middle. least: cm round it that belong in the picture."""
    middle, radius = (lo + hi) / 2, max(least, float(np.linalg.norm(hi - lo)) / 2)
    fit = radius / math.sin(math.radians(FOV * 9 / 16) / 2)
    eyes, liking = [], []
    for near, like in ((1.0, 1.0), (1.7, 0.95), (0.6, 0.8), (3.0, 0.75), (0.35, 0.45)):
        for pitch, good in ((-14.0, 1.0), (-28.0, 0.96), (0.0, 0.85), (-50.0, 0.8), (18.0, 0.7), (-80.0, 0.55)):
            for yaw in range(0, 360, 30):
                away = render.camera(yaw + 7.0, pitch)[0]
                eyes.append(middle - away * max(130.0, fit * near))
                liking.append(like * good)
    eyes, liking, size = np.array(eyes), np.array(liking), hi - lo
    flat = int(size[1] < size[0])
    if size[flat] < 0.2 * size[1 - flat]:                                   # a sign, a door: from the front rather than along it
        liking *= 0.4 + 0.6 * np.abs(eyes - middle)[:, flat] / np.linalg.norm((eyes - middle)[:, :2], axis=1)
    return eyes, liking, middle


def place_shots(a, b, places, before):
    out = []
    asked = []
    for p in places:
        # what is not drawn (a lamp, a sign) is recognised by what stands round it
        eyes, liking, middle = stand(p["lo"], p["hi"], 60.0 if any(b[0] >= 0 for b in p["before"] + p["after"]) else 220.0)
        asked.append((p, eyes, liking, middle, a.ask(judge, eyes, p["before"][:6]), b.ask(judge, eyes, p["after"][:6])))
    for p, eyes, liking, middle, x, y in asked:
        x, y = x.result(), y.result()
        parts = [s for s, there in ((x, p["before"]), (y, p["after"])) if there]
        score = np.mean(parts, 0) * liking
        score[(x < 0) | (y < 0)] = -1.0
        best = int(np.argmax(score))
        if score[best] < 0.02:                                              # shut in on all sides: from above, through the roof
            best = int(np.argmax(liking))
        out.append(Shot(before.where(middle), eyes[best], render.look_at(eyes[best], middle), FOV, p["events"], p["before"], p["after"]))
    return out


def material_shots(a, b, events, chosen, seen, known, places, after):
    """For each changed material the usual view that shows most of it, or a close look where no view shows it."""
    if not places:
        return []
    out, left = [], {m for e in events for m in e.materials}
    number = {n: i for i, n in enumerate(known)}
    share = {}
    for v in chosen:
        mat = seen[v.name][1]
        for m in left:
            share[m, v.name] = float((mat == number.get(m, -9)).mean())
    order = {v.name: v for v in chosen}
    while left and len(out) < places:
        total = {n: sum(min(share[m, n], 0.25) for m in left if share[m, n] > 0.015) for n in order}
        name = max(total, key=total.get)
        if not total[name]:
            break
        found = {m for m in left if share[m, name] > 0.015}
        v = order[name]
        out.append(Shot(f"view {name}", v.eye, v.axes, v.fov, [e for e in events if found & set(e.materials)]))
        left -= found
    todo = [(m, b.ask(wearing, m, 1)) for m in sorted(left)[:max(0, places - len(out))]]
    for m, found in todo:
        mine = [e for e in events if m in e.materials]
        found = found.result()
        if not found:
            for e in mine:
                e.text += f"; {m} is on nothing that is placed" if len(e.materials) < 6 else ""
            continue
        p = [{"lo": lo, "hi": hi, "events": mine, "before": [], "after": [(item, lo, hi)]} for item, lo, hi in found]
        for s in place_shots(a, b, p, after):
            s.after = []
            out.append(s)
    return out


# --------------------------------------------------------------------------- pictures
BEFORE, AFTER = (255, 140, 0), (0, 200, 255)


def font(size):
    from PIL import ImageFont
    return ImageFont.load_default(size)


def mark(picture, shot, boxes, colour):
    """Frames round what changed: a lamp, a voice or a removed bench would not be seen otherwise."""
    from PIL import Image, ImageDraw
    im = Image.fromarray(picture)
    pen = ImageDraw.Draw(im)
    h, w = picture.shape[:2]
    zoom = w / 2 / math.tan(math.radians(shot.fov) / 2)
    for _, lo, hi, *label in boxes[:40]:
        p = np.array([[(lo, hi)[k >> i & 1][i] for i in range(3)] for k in range(8)]) - shot.eye
        z = p @ shot.axes[0]
        if z.min() < 5:
            continue
        x, y = w / 2 + p @ shot.axes[1] / z * zoom, h / 2 - p @ shot.axes[2] / z * zoom
        x0, x1, y0, y1 = x.min() - 3, x.max() + 3, y.min() - 3, y.max() + 3
        if x1 < 0 or y1 < 0 or x0 > w or y0 > h or (x1 - x0 > 0.95 * w and y1 - y0 > 0.95 * h):
            continue
        leg = max(6.0, min(x1 - x0, y1 - y0) * 0.22)
        for cx, sx in ((x0, 1), (x1, -1)):
            for cy, sy in ((y0, 1), (y1, -1)):
                for ink, wide in (((0, 0, 0), 5), (colour, 3)):
                    pen.line([(cx + sx * leg, cy), (cx, cy), (cx, cy + sy * leg)], ink, wide)
        if label and label[0]:
            at = min(max(2, x0), w - 120), max(2, y0 - 22)
            pen.text(at, label[0][:40].encode("latin-1", "replace").decode("latin-1"), colour, font(16), stroke_width=2, stroke_fill=(0, 0, 0))
    return np.asarray(im)


def difference(x, y):
    """The picture after, grey, with every pixel that is another one than before in orange."""
    d = np.abs(x.astype(np.int16) - y).max(2)
    grey = y.mean(2, keepdims=True) * 0.55 + 70
    out = np.repeat(grey, 3, 2)
    strong = np.clip(d / 60.0, 0, 1)[..., None]
    sel = d > 6
    out[sel] = (out * (0.45 - 0.45 * strong) + np.array([255, 110, 0]) * (0.55 + 0.45 * strong))[sel]
    return np.clip(out, 0, 255).astype(np.uint8), float(sel.mean())


def data_url(picture):
    from PIL import Image
    buffer = io.BytesIO()
    Image.fromarray(picture).save(buffer, "JPEG", quality=86)
    return "data:image/jpeg;base64," + base64.b64encode(buffer.getvalue()).decode()


# --------------------------------------------------------------------------- what the views and the cost say
def view_changes(x, y, names_a, names_b, materials):
    """{view: share of its picture that is another one}. materials: changed ones, whose pixels count too."""
    number = {n: i for i, n in enumerate(names_a)}
    to_a = np.array([number.get(n, -7) for n in names_b] + [-1])
    changed = np.array([n in materials for n in names_b] + [False])
    out = {}
    for name in x:
        (d0, m0, n0, g0), (d1, m1, n1, g1) = x[name], y[name]
        other = (np.abs(d0 - d1) > 2.0 + 0.002 * d0) | (to_a[m1] != m0) | (np.abs(n0.astype(np.int16) - n1).max(2) > 8) | (np.abs(g0 - g1) > 0.01) | changed[m1]
        if other.any():
            out[name] = round(float(other.mean()), 4)
    return dict(sorted(out.items(), key=lambda kv: -kv[1]))


def cost_changes(a, b):
    """[(part, name, metric, before, after)], the largest relative change first."""
    out = []
    for part in b:
        for name, metrics in b[part].items():
            old = a[part].get(name)
            for metric, value in metrics.items() if old else ():
                if value != old[metric]:
                    out.append((part, name, metric, old[metric], value))
    return sorted(out, key=lambda r: (r[0] != "totals", -abs(r[4] - r[3]) / (abs(r[3]) + 0.5 * budget.SLACK[r[2]][1] + 1e-9)))


# --------------------------------------------------------------------------- the report
CSS = """
:root{color-scheme:light dark;--back:#f6f5f2;--card:#fff;--ink:#1d2430;--soft:#5d6675;--line:#d9d7d0;--b:#b45f00;--a:#00708f}
@media(prefers-color-scheme:dark){:root{--back:#14181f;--card:#1d232d;--ink:#e6e9ee;--soft:#9aa4b3;--line:#323a47;--b:#ffb152;--a:#5fd3f0}}
body{margin:0;background:var(--back);color:var(--ink);font:15px/1.5 system-ui,sans-serif}main{max-width:1500px;margin:auto;padding:24px 16px}
h1{font-size:24px;margin:0 0 4px}h2{font-size:18px;margin:34px 0 10px}h3{font-size:15px;margin:0 0 6px}p{margin:4px 0 12px}.soft{color:var(--soft)}
section.shot{background:var(--card);border:1px solid var(--line);border-radius:8px;padding:12px;margin:0 0 16px}
.trio{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:8px}@media(max-width:900px){.trio{grid-template-columns:1fr}}
figure{margin:0}img{width:100%;display:block;border-radius:4px}figcaption{font-size:13px;color:var(--soft)}
figcaption.b{color:var(--b)}figcaption.a{color:var(--a)}ul{margin:0 0 10px;padding-left:20px}li{overflow-wrap:anywhere}
.scroll{overflow-x:auto}table{border-collapse:collapse;background:var(--card);font-size:14px}td,th{border:1px solid var(--line);padding:4px 9px;text-align:left}
td.n{text-align:right;font-variant-numeric:tabular-nums}.bad{color:#c42b1c;font-weight:600}@media(prefers-color-scheme:dark){.bad{color:#ff8a7a}}
"""


def page(r, shots):
    e = html.escape

    def table(head, rows, numbers=()):
        cells = ["<tr>" + "".join(f'<td class="n">{e(str(c))}</td>' if i in numbers else f"<td>{e(str(c))}</td>" for i, c in enumerate(row)) + "</tr>" for row in rows]
        return '<div class="scroll"><table><tr>' + "".join(f"<th>{h}</th>" for h in head) + "</tr>" + "".join(cells) + "</table></div>"
    out = [f"<!doctype html><html lang=en><meta charset=utf-8><meta name=viewport content='width=device-width'><title>Island: {e(r['before'])} to {e(r['after'])}</title>",
           f"<style>{CSS}</style><main><h1>What changed on the island</h1><p class=soft>{e(r['before'])} compared with {e(r['after'])}. {e(r['summary'])}</p>"]
    if r["complaints"]:
        out.append("<h2 class=bad>The level build now complains</h2><ul>" + "".join(f"<li>{e(c)}</li>" for c in r["complaints"]) + "</ul>")
    if r["over_budget"]:
        out.append("<h2 class=bad>Over budget</h2><ul>" + "".join(f"<li>{e(c)}</li>" for c in r["over_budget"]) + "</ul>")
    if shots:
        out.append("<h2>Places</h2><p class=soft>Orange corners: where it was. Blue corners: where it is now. In the third picture every pixel that differs is orange. "
                   "Lamps, signs, sounds and students are not drawn, only framed and named.</p>")
    for s, x, y, d, share in shots:
        lines = "".join(f"<li>{e(v.line())}</li>" for v in s.events[:8]) + (f"<li>... and {len(s.events) - 8} more</li>" if len(s.events) > 8 else "")
        where = " ".join(f"{v:.0f}" for v in s.eye)
        yaw, pitch = math.degrees(math.atan2(s.axes[0][1], s.axes[0][0])), math.degrees(math.asin(s.axes[0][2]))
        out.append(f"<section class=shot><h3>{e(s.title)}</h3><ul>{lines}</ul><div class=trio>"
                   f"<figure><img alt='before' src='{data_url(x)}'><figcaption class=b>before</figcaption></figure>"
                   f"<figure><img alt='after' src='{data_url(y)}'><figcaption class=a>after</figcaption></figure>"
                   f"<figure><img alt='difference' src='{data_url(d)}'><figcaption>{share * 100:.1f} % of the picture differs</figcaption></figure></div>"
                   f"<p class=soft>Again: python Tools/worldtest/render.py --at {where} --yaw {yaw:.0f} --pitch={pitch:.0f} --fov {s.fov:.0f}</p></section>")
    out.append("<h2>Everything that changed</h2>" + table(("", "what", "how many", "name", "where", "how"),
               [(v["what"], v["kind"], f"{v['count']:,}", v["name"], v["place"], v["text"]) for v in r["events"]], (2,)))
    if r["views"]:
        out.append("<h2>Seen from the usual views</h2>" + table(("view", "share of the picture that shows something changed (also what only the engine shows)"), [(k, f"{v * 100:.1f} %") for k, v in list(r["views"].items())[:25]], (1,)))
    if r["cost"]:
        out.append(f"<h2>What it costs to draw</h2><p class=soft>{e('The meaning of each number: Tools/worldtest/budget.py.')}</p>"
                   + table(("where", "", "what", "before", "after"), [(p, n, m, f"{a:,}", f"{b:,}") for p, n, m, a, b in r["cost"][:40]], (3, 4)))
    if r["engine_only"]:
        out.append("<h2>Not judged here</h2><p class=soft>These files changed too; what they do shows only in the engine.</p><ul>" + "".join(f"<li>{e(p)}</li>" for p in r["engine_only"]) + "</ul>")
    return "".join(out) + "</main></html>"


def summary(events):
    n = Counter()
    for e in events:
        n[e.what, e.kind] += e.count
    def many(kind, k):
        plural = {"mesh": "meshes", "mesh file": "mesh files"}.get(kind, kind if kind in ("environment", "birds") else kind + "s")
        return f"{k:,} {kind if k == 1 else plural}"
    return ", ".join(f"{many(kind, k)} {what}" for (what, kind), k in n.most_common()) or "nothing"


def as_text(r, most=60):
    out = [f"The island, {r['before']} compared with {r['after']}: {r['summary']}."]
    out += [f"  THE LEVEL BUILD NOW COMPLAINS: {c}" for c in r["complaints"][:20]]
    lines = [Event(**v).line() for v in r["events"]]
    out += [f"  {v}" for v in lines[:most]] + ([f"  ... and {len(lines) - most} more lines (all of them in the report)"] if len(lines) > most else [])
    if r["views"]:
        out.append("In sight from (share of the picture that shows something changed): " + ", ".join(f"{k} {v * 100:.1f} %" for k, v in list(r["views"].items())[:8]) + (f" and {len(r['views']) - 8} more views" if len(r["views"]) > 8 else ""))
    totals = [c for c in r["cost"] if c[0] == "totals"]
    top = [*totals[:8], *[c for c in r["cost"] if c[0] != "totals"][:6]]
    out += ["Cost:"] * bool(top) + [f"  {n if p != 'totals' else 'whole island'}: {m} {a:,} -> {b:,}" for p, n, m, a, b in top]
    out += [f"  OVER BUDGET: {c}" for c in r["over_budget"][:20]]
    if r["engine_only"]:
        out.append("Not judged here, it shows only in the engine: " + ", ".join(r["engine_only"][:12]) + (f" and {len(r['engine_only']) - 12} more" if len(r["engine_only"]) > 12 else ""))
    if r.get("report"):
        out.append(f"Pictures: {r['report']}")
    return "\n".join(out)


def examine(a, b, before_name, after_name, changed, places=PLACES, usual=lambda view: True):
    """Compare two Sides: (result for --json, [(shot, before, after, difference, share)]). usual: which of the usual views to go to."""
    waiting = a.ask(snapshot), b.ask(snapshot)
    try:
        before = waiting[0].result()
    except Exception as error:
        raise Trouble(f"the island of {before_name} cannot be built: {type(error).__name__}: {error}") from error
    try:
        after = waiting[1].result()
    except Exception as error:
        raise Trouble(f"the island of {after_name} cannot be built: {type(error).__name__}: {error}") from error
    changes = worlddiff.compare(before, after)
    events = placed_events(before, after, changes)
    placed = {before.names[n][1] for n in np.unique(before.name)} | {after.names[n][1] for n in np.unique(after.name)}
    files = file_events(before, after, a, b, changed, {n for n in {*before.meshes, *after.meshes} - (before.meshes.keys() & after.meshes.keys()) if n in placed})
    events = files + events
    old = set(before.complaints)
    r = {"before": before_name, "after": after_name, "same": not events, "summary": summary(events), "events": [], "views": {}, "cost": [],
         "complaints": [c for c in after.complaints if c not in old], "over_budget": [],
         "engine_only": [p for p in changed if ENGINE_ONLY.match(p)]}
    r["same"] = r["same"] and not r["complaints"]
    shots = []
    if events:
        chosen = [v for v in b.ask(cameras).result() if usual(v)]
        x, y = a.ask(survey, chosen), b.ask(survey, chosen)
        (cost_a, seen_a, known_a), (cost_b, seen_b, known_b) = x.result(), y.result()
        touched = {m for e in events for m in e.materials}
        r["views"] = view_changes(seen_a, seen_b, known_a, known_b, touched)
        r["cost"] = [list(c) for c in cost_changes(cost_a, cost_b)]
        if budget.TABLE.exists():
            was = set(budget.compare(budget.stored(), cost_a, complete=False)[0])
            r["over_budget"] = [t for t in budget.compare(budget.stored(), cost_b, complete=False)[0] if t not in was]
        if places:
            colours = sum(1 for e in events if e.materials)
            shots = place_shots(a, b, gather(events, places - min(4, colours)), after)
            shots += material_shots(a, b, events, chosen, seen_b, known_b, places - len(shots), after)
    asked = [(s, a.ask(look, s.eye, s.axes, s.fov, LOOK), b.ask(look, s.eye, s.axes, s.fov, LOOK)) for s in shots]
    pictures = []
    for s, x, y in asked:
        x, y = x.result(), y.result()
        d, share = difference(x, y)
        if share < 1e-4 and any(e.materials for e in s.events):      # (waves, wetness, glints: only the engine draws them)
            for e in s.events:
                e.text += "; does not show in these pictures, only in the engine" if e.materials and "only in the engine" not in e.text else ""
            continue
        pictures.append((s, mark(x, s, s.before, BEFORE), mark(y, s, s.after, AFTER), d, share))
    r["events"] = [e.plain() for e in events]
    return r, pictures


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("ref", nargs="?", default="HEAD", help="the commit before (default HEAD)")
    ap.add_argument("other", nargs="?", help="the commit after (default: the working tree)")
    ap.add_argument("--out", type=Path, help="the HTML file to write")
    ap.add_argument("--places", type=int, default=PLACES, help=f"pictures at most (default {PLACES}; 0: no report, only the text)")
    ap.add_argument("--json", metavar="FILE", help="also write the result as JSON; - prints it instead of the text")
    a = ap.parse_args(argv)
    began = time.perf_counter()
    after_name = a.other or "the working tree"

    def finish(r, status):
        r["seconds"] = round(time.perf_counter() - began, 1)
        if a.json and a.json != "-":
            Path(a.json).write_text(json.dumps(r, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
        print(json.dumps(r, indent=1, ensure_ascii=False) if a.json == "-" else r["text"])
        return status
    try:
        changed = differing(a.ref, a.other)
        inside = [p for p in changed if any(p.startswith(w + "/") for w in WORLD)]
        others = [p for p in changed if ENGINE_ONLY.match(p)]
        if not inside:
            text = f"The island is the same: no file it is made of differs between {a.ref} and {after_name}."
            if others:
                text += "\nNot judged here, it shows only in the engine: " + ", ".join(others[:12]) + (f" and {len(others) - 12} more" if len(others) > 12 else "")
            return finish({"before": a.ref, "after": after_name, "same": True, "summary": "nothing", "events": [], "engine_only": others, "text": text}, 0)
        if cxx.compiler() is None:
            raise Trouble(cxx.NO_COMPILER)
        with contextlib.ExitStack() as stack:
            first = stack.enter_context(checkout(a.ref))
            second = stack.enter_context(checkout(a.other)) if a.other else REPO
            sides = Side(first), Side(second)
            for s in sides:
                stack.callback(s.pool.shutdown)
            r, pictures = examine(*sides, a.ref, after_name, changed, a.places)
        if r["same"]:
            r["text"] = (f"The island is the same: {len(inside)} of its files differ between {a.ref} and {after_name}, but it comes out alike "
                         f"({', '.join(inside[:5])}{' ...' if len(inside) > 5 else ''}).")
            if r["engine_only"]:
                r["text"] += "\nNot judged here, it shows only in the engine: " + ", ".join(r["engine_only"][:12])
            return finish(r, 0)
        if a.places:
            out = a.out or (cxx.cache_dir("changes") or Path(tempfile.gettempdir())) / "report.html"
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_text(page(r, pictures), encoding="utf-8")
            r["report"] = str(out.resolve())
        r["text"] = as_text(r)
        return finish(r, 1)
    except Trouble as error:
        text = f"The islands cannot be compared: {error}"
        return finish({"before": a.ref, "after": after_name, "same": None, "summary": "", "events": [], "text": text}, 2)


if __name__ == "__main__":
    raise SystemExit(main())
