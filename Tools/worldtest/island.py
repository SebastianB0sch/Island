"""The island as the engine holds it: what the editor scripts spawned (engine.py) with the geometry of the exported meshes
(fbx.py), ready for rays, distances and pictures (kernel.py).

    world = island.load()                        # 1 s once the meshes are cached, some 15 s the first time
    world.actors                                 # the spawned actors
    world.items[i]                               # what a hit's item number stands for: mesh, actor, transform
    world.scene.rays(points, (0, 0, -1), mask=island.WALK)

Lengths are Unreal cm: x east, y south, z up; angles are Unreal degrees.
"""

from __future__ import annotations

import concurrent.futures
import functools
import gc
import itertools
import json
import os
import sys
from pathlib import Path
from typing import NamedTuple

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import engine  # noqa: E402
import fbx  # noqa: E402
import kernel  # noqa: E402
from kernel import cxx  # noqa: E402

SOURCE = engine.ASSETS_DIR

# What an item is to a query (bits of its mask)
SEEN = 1                # drawn
WALK = 2                # blocks a pawn
CAMERA = 4              # blocks the camera's spring arm
TRACE = 8               # blocks ECC_Visibility (feet, footstep sounds)
WATER = 16              # a water surface
GROUND = 32             # terrain, roads and bridges
LEAF = 64               # a door leaf (closed)
BUILDING = 128          # a location's own meshes
PROP = 256              # an instance of a catalogue prop, a boat, a wheel

# Material kinds of materials.json that let light through, and those drawn from both sides (materials.py: blend mode and
# two_sided of the kind's master; test_world_engine.py compares).
SEE_THROUGH = {"glass", "pool", "flow", "waterfall", "surfspray", "rapidspray", "smoke", "beam", "hologram", "water", "river"}
BOTH_SIDES = {"glass", "emissive", "foliage", "pbr_foliage", "flow", "waterfall", "surfspray", "rapidspray", "beam", "hologram"}


class Item(NamedTuple):
    mesh: str
    actor: object               # engine.Actor
    index: int                  # number of the instance in its actor, or 0
    collision: bool             # the collision shape of a prop: never seen


def cut_out(spec):
    """Whether holes are cut by the texture's alpha: `masked` chooses another master only for toon and cel (materials.py)."""
    return _thin(spec) and not (spec.get("holes") is False and spec["kind"] != "cel")


def _thin(spec):
    """Whether it is one of the masters for leaves, sheets and cards, which are seen from both sides."""
    return spec["kind"] == "pbr_foliage" or bool(spec.get("masked")) and spec["kind"] in ("toon", "cel")


def material_flags(spec):
    kind = spec["kind"]
    return (kernel.TWO_SIDED if kind in BOTH_SIDES or _thin(spec) else 0) | (kernel.TRANSLUCENT if kind in SEE_THROUGH else 0) \
        | (kernel.FRONT_ONLY if kind == "outline" else 0)


# --------------------------------------------------------------------------- meshes
_VERSION = "1"


def _prepare(path):
    """Write the blocks of one FBX file: what is seen, and the convex hulls if there are any. Returns its record."""
    data = path.read_bytes()
    key = cxx.digest(_VERSION, HERE / "kernel_mesh.h", HERE / "fbx.py", data)[:32]
    store = cxx.cache_dir("meshes")
    record = store / f"{key}.json"
    if not record.exists():
        parts = fbx.read(path)
        info = {"parts": [p.name for p in parts], "slots": [], "seen": 0, "hulls": 0, "bounds": None}
        for what, chosen in (("seen", [p for p in parts if not p.hull]), ("hulls", [p for p in parts if p.hull])):
            chosen = [p for p in chosen if len(p.tris)]
            info[what] = sum(len(p.tris) for p in chosen)
            if not chosen:
                continue
            slots, names = [], info["slots"]
            for p in chosen:
                for s in p.slots or ["None"]:
                    if what == "seen" and s not in names:
                        names.append(s)
                slots.append(np.array([names.index(s) if s in names else 0 for s in p.slots or ["None"]])[p.slot])
            corners = np.concatenate([p.verts[p.tris] for p in chosen])
            if what == "seen":
                flat = corners.reshape(-1, 3)
                info["bounds"] = [flat.min(0).tolist(), flat.max(0).tolist()]

            def all_of(name):
                have = [getattr(p, name) for p in chosen]
                return np.concatenate(have) if what == "seen" and all(len(h) for h in have) else None
            block = kernel.mesh_block(corners, np.concatenate(slots), max(1, len(names)), all_of("normals"), all_of("uvs"),
                                      all_of("colours"))
            cxx.publish(store / f"{key}.{what}", block.tofile)
        cxx.publish(record, lambda tmp: Path(tmp).write_text(json.dumps(info), encoding="utf-8"))
    return key


class Meshes:
    """The exported meshes by name, read and prepared once per content."""

    def __init__(self, manifest):
        self.entry = {e["name"]: e for e in manifest}
        self.temporary = None
        if cxx.cache_dir("meshes") is None:                    # caching is off: a store of this process's own
            import tempfile
            self.temporary = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)      # (Windows: the mapped files are still open)
            os.environ["DAI_TEST_CACHE"] = self.temporary.name
        self.store = cxx.cache_dir("meshes")
        self.info = self._records()

    def _records(self):
        # an unchanged file is known by its size and time; what it holds decides only when those are new
        path = self.store / "files.json"
        try:
            known = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            known = {}
        mark = cxx.digest(_VERSION, HERE / "kernel_mesh.h", HERE / "fbx.py")[:16]
        known = known if known.pop("mark", None) == mark else {}
        want, keys, todo = {}, {}, []
        for name, e in self.entry.items():
            file = SOURCE / e["file"]
            stat = file.stat()
            want[name] = [stat.st_size, stat.st_mtime_ns]
            old = known.get(e["file"])
            if old and old[:2] == want[name] and (self.store / f"{old[2]}.json").exists():
                keys[name] = old[2]
            else:
                todo.append(name)
        if todo:
            kernel.library()
            todo.sort(key=lambda n: -want[n][0])
            # (threads: zlib, numpy and the kernel all let go of the interpreter)
            with concurrent.futures.ThreadPoolExecutor(os.cpu_count() or 2) as pool:
                keys.update(zip(todo, pool.map(lambda n: _prepare(SOURCE / self.entry[n]["file"]), todo)))
            files = {self.entry[n]["file"]: [*want[n], keys[n]] for n in self.entry}
            cxx.publish(path, lambda tmp: Path(tmp).write_text(json.dumps({"mark": mark, **files}), encoding="utf-8"))
            keep = set(keys.values())
            # (another checkout may share the store, so what this one does not use stays while there is room)
            cxx.trim((p for p in self.store.iterdir() if p.stem not in keep and p.name != "files.json"), 1 << 30)
        self.keys = keys
        return {n: json.loads((self.store / f"{k}.json").read_text(encoding="utf-8")) for n, k in keys.items()}

    def bounds(self, name):
        return self.info[name]["bounds"]

    @functools.lru_cache(maxsize=None)  # noqa: B019 - one object per process
    def block(self, name, hulls=False):
        """The mesh's memory block, mapped: only what a query touches is read."""
        what = "hulls" if hulls else "seen"
        return np.memmap(self.store / f"{self.keys[name]}.{what}", np.uint8, "r") if self.info[name][what] else None

    def parts(self, name):
        """The mesh as the exporter wrote it (fbx.Part)."""
        return fbx.read(SOURCE / self.entry[name]["file"])


# --------------------------------------------------------------------------- the world
def _matrix(location, rotation, scale):
    axes = engine.axes(rotation)
    return [list(location)] + [[c * s for c in row] for row, s in zip(axes, scale)]


def _instance_matrices(transforms):
    """_matrix() of many transforms."""
    t = np.array([(*x.translation, *x.rotation, *x.scale3d) for x in transforms], np.float64)
    p, y, r = np.radians(t[:, 3:6]).T
    sp, cp, sy, cy, sr, cr = np.sin(p), np.cos(p), np.sin(y), np.cos(y), np.sin(r), np.cos(r)
    m = np.empty((len(t), 4, 3))
    m[:, 0] = t[:, :3]
    m[:, 1] = np.stack([cp * cy, cp * sy, sp], 1) * t[:, 6:7]
    m[:, 2] = np.stack([sr * sp * cy - cr * sy, sr * sp * sy + cr * cy, -sr * cp], 1) * t[:, 7:8]
    m[:, 3] = np.stack([-(cr * sp * cy + sr * sy), cy * sr - cr * sp * sy, cr * cp], 1) * t[:, 8:9]
    return m


def _child(parent, location, yaw):
    """The matrix of a component at location, turned by yaw, under a parent without scale."""
    m = np.asarray(parent)
    local = np.asarray(engine.axes((0.0, yaw, 0.0)))
    return [m[0] + np.asarray(location, float) @ m[1:], *(local @ m[1:])]


class Island:
    def __init__(self):
        manifest = json.loads((SOURCE / "Data" / "assets.json").read_text(encoding="utf-8"))
        self.materials = json.loads((SOURCE / "Data" / "materials.json").read_text(encoding="utf-8"))
        self.meshes = Meshes(manifest)
        self.build = engine.build_level(self.meshes.bounds)
        self.actors = self.build.actors
        self.material_names = list(self.materials)
        self._collect()

    def of(self, kind):
        """The actors of a class, by its name without A."""
        return [a for a in self.actors if a.kind == kind]

    def _collect(self):
        self.mesh_names, self._mesh_number = [], {}
        rows, masks, matrices, self.items = [], [], [], []

        def place(mesh, actor, matrix, mask, hulls=False):
            """matrix: (N, 4, 3), one per instance."""
            key, n = (mesh, hulls), len(matrix)
            if self.meshes.block(*key) is None or not n:
                return
            if key not in self._mesh_number:
                self._mesh_number[key] = len(self.mesh_names)
                self.mesh_names.append(key)
            rows.append(np.full(n, self._mesh_number[key], np.int32))
            masks.append(np.full(n, mask, np.uint32))
            matrices.append(np.asarray(matrix, np.float64))
            self.items.extend(map(Item, itertools.repeat(mesh, n), itertools.repeat(actor), range(n), itertools.repeat(hulls)))

        def solid(mesh):
            return self.meshes.entry[mesh]["collision"]

        for a in self.actors:
            if a.kind in ("StaticMeshActor", "DAFloatingActor", "DASpinner"):
                part = next(p for p in a.parts.values() if p.kind == "StaticMeshComponent")
                mesh = part.calls["set_static_mesh"][0].name
                folder = self.meshes.entry[mesh]["folder"].split("/")[0]
                what = {"Terrain": GROUND, "Roads": GROUND, "Water": WATER, "Locations": BUILDING}.get(folder, PROP)
                blocks = 0
                if part.calls.get("set_collision_enabled", ("",))[0] != "CollisionEnabled.NO_COLLISION":
                    blocks = WALK | CAMERA | TRACE
                for (name, channel), (_, response) in [c for c in part.calls.items() if isinstance(c[0], tuple)]:
                    if response.endswith("IGNORE"):
                        blocks &= ~{"CollisionChannel.ECC_CAMERA": CAMERA, "CollisionChannel.ECC_VISIBILITY": TRACE}[channel]
                m = _matrix(a.location, a.rotation, a.scale)
                seen = 0 if a.hidden else SEEN
                exact = solid(mesh) == "complex"
                if seen or (blocks and exact):
                    place(mesh, a, [m], what | seen | (blocks if exact else 0))
                if blocks and solid(mesh) == "simple":
                    place(mesh, a, [m], what | blocks, hulls=True)
            elif a.kind == "DAInstancedScatter":
                mesh, transforms, _, _, collides, _ = a.instances
                ms = _instance_matrices(transforms)
                exact = solid(mesh.name) == "complex"
                blocks = WALK | CAMERA | TRACE if collides else 0
                place(mesh.name, a, ms, PROP | SEEN | (blocks if exact else 0))
                if blocks and solid(mesh.name) == "simple":
                    place(mesh.name, a, ms, PROP | blocks, hulls=True)
            elif a.kind == "DADoor":
                m = _matrix(a.location, a.rotation, (1, 1, 1))
                half = a.props["width"] / 2.0
                leaves = range(2 if a.props["double"] else 1)            # ADADoor::ApplyPose, closed
                place(a.props["leaf_mesh"].name, a, [_child(m, (half if leaf else -half, 0, 0), 180.0 * leaf) for leaf in leaves],
                      SEEN | TRACE | LEAF)
        self.mask, self.mesh_of, self.matrix = np.concatenate(masks), np.concatenate(rows), np.concatenate(matrices)
        self.scene = self._scene(np.arange(len(self.items)))

    def _scene(self, chosen):
        number = {n: i for i, n in enumerate(self.material_names)}
        slots = []
        for mesh, _ in self.mesh_names:
            names = self.meshes.info[mesh]["slots"] or ["None"]
            slots.append([number.get(palette_key(n, self.materials), -1) for n in names])
        return kernel.Scene([self.meshes.block(*k) for k in self.mesh_names], self.mesh_of[chosen], self.mask[chosen],
                            self.matrix[chosen], slots, [material_flags(self.materials[n]) for n in self.material_names])

    @functools.cached_property
    def leaves(self):
        """{material: (H, W) where it is there} of everything cut out of a texture. Asking for it once cuts the holes into
        the scene: before that every leaf card is a whole rectangle to all rays, which is enough for what stands where."""
        from PIL import Image
        out = {}
        for number, (name, spec) in enumerate(self.materials.items()):
            path = SOURCE / "Textures" / f"{spec.get('base')}.png"
            if cut_out(spec) and path.is_file():
                with Image.open(path) as im:
                    if im.mode == "RGBA":
                        out[name] = np.asarray(im.getchannel("A")) >= 255 * (0.4 if spec["kind"] == "pbr_foliage" else 0.5)
                        if out[name].all():
                            del out[name]
                        else:
                            self.scene.holes(number, out[name])
        return out

    # ------------------------------------------------------------------ looking things up
    @functools.cached_property
    def zones(self):
        """(id, name, centre, half size) of every location volume, small ones first."""
        out = [(z.props["location_id"], z.props["display_name"], np.array(list(z.location)), np.array(list(z.props["zone_extent"])))
               for z in self.of("DALocationVolume")]
        return sorted(out, key=lambda z: float(np.prod(z[3])))

    def where(self, point):
        """"slifer (1234, -567, 890)": a place a person can find."""
        p = np.asarray(point, float)
        zone = next((z[0] for z in self.zones if np.all(np.abs(p - z[2]) <= z[3])), "open country")
        return f"{zone} ({p[0]:.0f}, {p[1]:.0f}, {p[2]:.0f})"

    def name(self, item):
        """A hit's item in words."""
        if item < 0:
            return "nothing"
        it = self.items[item]
        return f"{it.mesh}{' hull' if it.collision else ''}" + (f"[{it.index}]" if it.actor.instances else "")

    def slot_name(self, item, slot):
        names = self.meshes.info[self.items[item].mesh]["slots"]
        return names[slot] if 0 <= slot < len(names) else "None"


def palette_key(slot, materials):
    """The palette entry the importer gives a slot (mesh_rules.py)."""
    if str(engine.PROJECT / "Content" / "Python") not in sys.path:
        sys.path.append(str(engine.PROJECT / "Content" / "Python"))
    from duel_academy import mesh_rules
    return mesh_rules.palette_key(slot, materials)


@functools.lru_cache(maxsize=1)
def load():
    """The island of this checkout, one per process."""
    # (its half a million small objects all stay: to have the garbage collector look through them again and again takes
    # longer than everything else here)
    on = gc.isenabled()
    gc.disable()
    try:
        return Island()
    finally:
        gc.freeze()
        if on:
            gc.enable()
