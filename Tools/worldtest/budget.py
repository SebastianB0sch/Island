"""What the island costs to draw, counted instead of measured: the stand-in for flying through it with `stat gpu` open.

    python Tools/worldtest/budget.py                      # every view and place against its budget
    python Tools/worldtest/budget.py plaza forest         # the numbers of some views
    python Tools/worldtest/budget.py --accept "why"       # after looking: today's numbers become the budget

No frame time comes out of this. What it gives is the load: Docs/WATER.md measured 12.8 to 15.5 ms on the views of
Tools/tour/perf.json, within the 60 fps of Docs/PORT_MASTERPLAN.md, and budget_table.json holds what those views
load the renderer with. As long as the load stays, so does the frame time; a change that adds a third to it has to be
looked at. Counted per view (Load.view), with the draw distances level.py sets and with what stands behind something
nearer left out, as Unreal does:

  plain      triangles of meshes without Nanite: every one is drawn, however small
  nanite     triangles of Nanite meshes before Nanite thins them out: cheap, but not free
  instances  placed meshes
  draws      draw calls: one per material slot of every plain component, one per material of all Nanite meshes together,
             one per sign and decal
  people     triangles of the students that stand there, at the LOD their size on the screen gives them
  day, night lamps that reach a pixel, on average (night: those that burn at night only as well)
  most       lamps that reach the worst pixel at night
  shadows    lamps in reach that cast shadows: each one draws its surroundings once more
  layers     translucent surfaces over a pixel, on average; deepest: over the worst pixel
  swaying    plants whose material still moves them: drawn the slow way, and their shadow with them
"""

from __future__ import annotations

import ast
import concurrent.futures
import copy
import functools
import importlib
import json
import math
import re
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import engine  # noqa: E402
import fbx  # noqa: E402
import island  # noqa: E402
import kernel  # noqa: E402
import views  # noqa: E402
from kernel import cxx  # noqa: E402
from worlddiff import sign_extent  # noqa: E402

TABLE = Path(__file__).resolve().parent / "budget_table.json"
SIZE = (96, 54)                         # pixels of the pictures the counts come from
MB = 1024.0 * 1024.0

# metric -> (share it may grow by, amount it may grow by) before somebody has to look. The amounts are what one more prop
# or lamp in a small room costs, so that a single careful addition passes and a row of them does not.
SLACK = {
    "swaying": (0.05, 40), "lumen": (0.05, 40),
    "plain": (0.05, 20000), "nanite": (0.05, 50000), "instances": (0.05, 40), "draws": (0.05, 10), "people": (0.10, 60000),
    "day": (0.10, 0.4), "night": (0.10, 0.4), "most": (0.0, 2), "shadows": (0.0, 0), "layers": (0.10, 0.05), "deepest": (0.0, 1),
    "lamps": (0.05, 1), "lamps_by_night": (0.05, 2), "lamps_with_shadow": (0.0, 0), "emitters": (0.05, 1), "students": (0.05, 1),
    "triangles": (0.05, 20000), "mesh_triangles": (0.03, 0), "mesh_mb": (0.03, 0), "cast_mb": (0.03, 0),
    "texture_mb": (0.02, 0), "cast_texture_mb": (0.02, 0), "materials": (0.03, 0), "actors": (0.05, 0), "signs": (0.05, 0),
}


@functools.lru_cache(maxsize=None)
def library():
    lib = kernel.ctypes.CDLL(str(cxx.build_library(Path(__file__).resolve().parent / "budget.cpp")))
    a, big, num = kernel._array, kernel.ctypes.c_int64, kernel.ctypes.c_int32
    lib.wb_visible.argtypes = [big, a("f4"), a("f4"), a("f8"), a("f8"), kernel.ctypes.c_double, num, num, a("f4"), a("u1")]
    lib.wb_lights.argtypes = [big, a("f8"), big, a("f8"), a("u1"), a("i4"), a("u1")]
    lib.wb_visible.restype = lib.wb_lights.restype = None
    return lib


# --------------------------------------------------------------------------- sizes of files, remembered by size and time
def _remembered(kind, files, read):
    """{name: read(path)} for {name: path}; a file that did not change since is not opened."""
    store = cxx.cache_dir("budget")
    path = store / f"{kind}.json" if store else None
    try:
        known = json.loads(path.read_text(encoding="utf-8"))
    except (AttributeError, OSError, ValueError):
        known = {}
    marks = {n: f"{n}|{(s := p.stat()).st_size}|{s.st_mtime_ns}" for n, p in files.items()}
    todo = [n for n in files if marks[n] not in known]
    if todo:
        with concurrent.futures.ThreadPoolExecutor(2) as pool:
            known.update(zip([marks[n] for n in todo], pool.map(lambda n: read(files[n]), todo)))
        if path:
            keep = dict(list(known.items())[-5000:])           # (another checkout may share the store)
            cxx.publish(path, lambda tmp: Path(tmp).write_text(json.dumps(keep), encoding="utf-8"))
    return {n: known[marks[n]] for n in files}


def _corners(path):
    """Triangles, and vertices once those that differ in position, normal or UV are split (what is stored per vertex)."""
    tris = verts = 0
    lo, hi = np.full(3, np.inf), np.full(3, -np.inf)
    for p in fbx.read(path):
        if p.hull or not len(p.tris):
            continue
        rows = [p.tris.reshape(-1, 1).astype(np.int64)]
        for data, step in ((p.normals, 100.0), (p.uvs, 4096.0)):
            if len(data):
                rows.append(np.round(np.nan_to_num(data.reshape(-1, data.shape[-1])) * step).astype(np.int64))
        mixed = np.zeros(len(rows[0]), np.uint64)
        for column in np.concatenate(rows, 1).T:
            mixed = (mixed ^ column.astype(np.uint64)) * np.uint64(0x9E3779B97F4A7C15)
            mixed ^= mixed >> np.uint64(29)
        tris, verts = tris + len(p.tris), verts + len(np.unique(mixed))
        lo, hi = np.minimum(lo, p.verts.min(0)), np.maximum(hi, p.verts.max(0))
    return [tris, verts, float(np.linalg.norm(hi - lo) / 2) if tris else 0.0]


def _figure(path):
    """_corners() of a cast model, whose file has bones (fbx.read() wants none): vertices as they are in the file."""
    f = fbx._File(path.read_bytes())
    tris = verts = 0
    lo, hi = np.full(3, np.inf), np.full(3, -np.inf)
    for top in f.children(27, len(f.data) - f.head.size):
        for node in f.children(top[3], top[4]) if top[0] == b"Objects" else ():
            kids = {k[0]: k for k in f.children(node[3], node[4])} if node[0] == b"Geometry" else {}
            if b"PolygonVertexIndex" not in kids:                          # (a morph target has only its vertices)
                continue
            index = f.props(kids[b"PolygonVertexIndex"])[0]
            v = f.props(kids[b"Vertices"])[0].reshape(-1, 3) * 100.0
            tris, verts = tris + len(index) - 2 * int((index < 0).sum()), verts + len(v)
            lo, hi = np.minimum(lo, v.min(0)), np.maximum(hi, v.max(0))
    if not tris:
        raise fbx.FbxError(f"{path}: no figure in it")
    return [tris, verts, float(np.linalg.norm(hi - lo) / 2)]


def _picture_size(path):
    from PIL import Image
    with Image.open(path) as im:
        return [*im.size, im.mode in ("RGBA", "LA", "PA") or "transparency" in im.info]


def mesh_bytes(tris, verts, nanite):
    """Estimated bytes of a mesh in memory: position 12, tangents 8, UV 4 and colour 4 per vertex, 32-bit indices; a Nanite mesh
    has its clusters (14.4 bytes per triangle by Epic's documentation) besides the fallback it collides with."""
    return verts * 28 + tris * 12 + (14.4 * tris if nanite else 0.0)


def texture_bytes(name, width, height, alpha, kind):
    """Estimated bytes of a texture: BC1 for opaque colour, 8 bits per pixel for alpha and normal maps, a third for the mips."""
    return width * height * (1.0 if alpha or kind == "normal" else 0.5) * 4 / 3


def importer_facts():
    """(texture_kind, CAST_LODS) of the editor's importer.py, taken out of its text: the module itself needs an editor."""
    text = (engine.PROJECT / "Content" / "Python" / "duel_academy" / "importer.py").read_text(encoding="utf-8")
    names, space = {"LINEAR", "MASKS", "NORMALS", "UI", "texture_kind", "CAST_LODS"}, {}
    for node in ast.parse(text).body:
        name = node.name if isinstance(node, ast.FunctionDef) else node.targets[0].id if isinstance(node, ast.Assign) \
            and isinstance(node.targets[0], ast.Name) else ""
        if name in names:
            exec(compile(ast.Module([node], []), "importer.py", "exec"), space)  # noqa: S102 - the project's own script
            names.discard(name)
    if names:
        raise RuntimeError(f"importer.py no longer has {sorted(names)}: budget.py reads them there")
    return space["texture_kind"], space["CAST_LODS"]


def people_distance():
    """cm to which the game draws a student (DrawDistance of DAStudentNPC.cpp); 0 = always (or in a checkout without the source)."""
    path = engine.PROJECT / "Source" / "DuelAcademyIsland" / "Private" / "DAStudentNPC.cpp"
    text = path.read_text(encoding="utf-8") if path.exists() else ""
    m = re.search(r"constexpr float DrawDistance = ([\d.]+)f;", text)
    return float(m.group(1)) if m else 0.0


# --------------------------------------------------------------------------- the load
class Load:
    """What the renderer is given, as arrays: one row per drawn item (bounds, cull, tris, nanite, sections, component), per lamp
    (lamps, lamp_kind), per sign or decal (flat) and per student (people)."""

    def __init__(self, world):
        self.world, self.scene = world, world.scene
        used = {}
        for mesh in {m for m, hulls in world.mesh_names if not hulls}:
            block = world.meshes.block(mesh)
            tris, at = int(block[8:12].view(np.int32)[0]), int(block[48:56].view(np.int64)[0])       # (struct Header)
            slots = np.unique(np.asarray(block[at:at + 2 * tris]).view(np.uint16))
            names = world.meshes.info[mesh]["slots"] or ["None"]
            used[mesh] = tris, {island.palette_key(names[s], world.materials) or names[s] for s in slots}, len(slots)
        self.used = used
        self.seen = np.flatnonzero(world.mask & island.SEEN)
        items = [world.items[i] for i in self.seen]
        self.bounds = np.ascontiguousarray(world.scene.bounds[self.seen].reshape(-1, 6))
        def part(actor, name):
            return next((p.props[name] for p in actor.parts.values() if name in p.props), None)
        far = {id(a): float(a.instances[3] if a.instances else part(a, "ld_max_draw_distance") or 0) for a in {id(i.actor): i.actor for i in items}.values()}
        self.cull = np.array([far[id(i.actor)] for i in items], np.float32)
        # how far its leaves sway (inf: as far as it is drawn), and whether it is in the distance field that lights the world
        self.sway = np.array([(part(i.actor, "world_position_offset_disable_distance") or np.inf) if self.plant(i.mesh) else 0.0 for i in items])
        self.lumen = np.array([part(i.actor, "affect_distance_field_lighting") is not False for i in items])
        self.tris = np.array([used[i.mesh][0] for i in items], np.int64)
        self.nanite = np.array([bool(world.meshes.entry[i.mesh]["nanite"]) for i in items])
        self.sections = np.array([used[i.mesh][2] for i in items], np.int64)
        number = {}
        self.component = np.array([number.setdefault((id(i.actor), 0 if i.actor.instances else i.index), len(number)) for i in items])
        self.materials = sorted({m for _, names, _ in used.values() for m in names})
        where = {m: k for k, m in enumerate(self.materials)}
        self.mesh_number = {m: k for k, m in enumerate(used)}
        self.mesh = np.array([self.mesh_number[i.mesh] for i in items])
        self.paints = np.zeros((len(used), len(self.materials)), bool)
        for m, k in self.mesh_number.items():
            self.paints[k, [where[n] for n in used[m][1]]] = True

        lamps, kind, reach = [], [], []
        for a in world.actors:
            if a.kind not in ("PointLight", "SpotLight"):
                continue
            c = a.parts[a.kind + "Component"]
            cone = math.cos(math.radians(c.props["outer_cone_angle"])) if a.kind == "SpotLight" else -2.0
            lamps.append([*a.location, *engine.axes(a.rotation)[0], c.calls["set_attenuation_radius"][0], cone])
            reach.append(c.props.get("max_draw_distance") or np.inf)
            kind.append(("DA_NightOnly" in a.props.get("tags", [])) | bool(c.calls["set_cast_shadows"][0]) << 1)
        self.lamps, self.lamp_kind = np.array(lamps, np.float64).reshape(-1, 8), np.array(kind, np.uint8)
        self.lamp_reach = np.array(reach)

        flat, far = [], []
        for a in world.actors:
            if a.kind == "TextRenderActor":
                c = a.parts["TextRenderComponent"].calls
                e = sign_extent(str(c["set_text"][0]), c["set_world_size"][0], a.rotation.yaw)
            elif a.kind == "DecalActor":
                s = list(a.parts["DecalComponent"].props["decal_size"])
                e = np.abs(np.array(engine.axes(a.rotation))).T @ np.array(s)
            else:
                continue
            far.append(next(iter(a.parts.values())).props.get("ld_max_draw_distance") or 0.0)
            flat.append(np.concatenate([np.array(list(a.location)) - e, np.array(list(a.location)) + e]))
        self.flat, self.flat_cull = np.array(flat, np.float32).reshape(-1, 6), np.array(far, np.float32)

        self.texture_kind, self.lods = importer_facts()
        folder = island.SOURCE / "Meshes" / "Characters" / "Anime"
        self.cast = _remembered("cast", {p.stem: p for p in sorted(folder.glob("SK_*.fbx"))}, _figure)
        self.npcs = [a for a in world.of("DAStudentNPC")]
        spots = np.array([list(a.location) for a in self.npcs], np.float32).reshape(-1, 3)
        self.people = np.ascontiguousarray(np.concatenate([spots - (40, 40, 95), spots + (40, 40, 95)], 1), np.float32)
        models = [self.cast.get(a.props.get("cast_mesh"), [0, 0, 1.0]) for a in self.npcs]
        self.people_tris = np.array([m[0] for m in models], np.float64)
        self.people_radius = np.array([m[2] for m in models])
        self.people_cull = np.full(len(self.npcs), people_distance(), np.float32)

    def plant(self, mesh):
        """Whether one of its materials sways (materials.py: the two foliage masters)."""
        return any(self.world.materials.get(m, {}).get("kind") in ("foliage", "pbr_foliage") for m in self.used[mesh][1])

    # ------------------------------------------------------------------ one camera
    def visible(self, view, bounds, cull=None, depth=None):
        depth = self.picture(view)["depth"] if depth is None else depth
        out = np.zeros(len(bounds), np.uint8)
        library().wb_visible(len(bounds), bounds, np.zeros(len(bounds), np.float32) if cull is None else cull,
                             np.ascontiguousarray(view.eye, np.float64), np.ascontiguousarray(view.axes, np.float64),
                             math.tan(math.radians(view.fov) / 2), depth.shape[1], depth.shape[0], np.ascontiguousarray(depth), out)
        return out.astype(bool)

    def picture(self, view):
        return self.scene.picture(view.eye, view.axes, view.fov, SIZE, mask=island.SEEN, fight=0.0, threads=1)

    def view(self, view, px=None):
        """The metrics of one camera (views.View)."""
        px = self.picture(view) if px is None else px
        depth = px["depth"]
        shown = self.visible(view, self.bounds, self.cull, depth)
        plain, nanite = shown & ~self.nanite, shown & self.nanite
        _, first = np.unique(self.component[plain], return_index=True)
        paints = self.paints[np.unique(self.mesh[nanite])].any(0).sum() if nanite.any() else 0
        there = self.visible(view, self.people, self.people_cull, depth)
        share = np.ones(len(there))
        wide = max(1.0, SIZE[0] / SIZE[1]) / math.tan(math.radians(view.fov) / 2)
        away = np.maximum(1.0, np.linalg.norm((self.people[:, :3] + self.people[:, 3:]) / 2 - view.eye, axis=1))
        for kept, size in self.lods:                                       # (FSceneView: bounding sphere / screen)
            share[self.people_radius * wide / away < size] = kept
        tan = math.tan(math.radians(view.fov) / 2)
        h, w = depth.shape
        d = view.axes[0] + ((2 * (np.arange(w) + 0.5) / w - 1) * tan)[None, :, None] * view.axes[1] \
            + ((1 - 2 * (np.arange(h) + 0.5) / h) * tan * h / w)[:, None, None] * view.axes[2]
        d /= np.linalg.norm(d, axis=2, keepdims=True)
        point = view.eye + d * np.where(depth > 0, depth, np.nan)[..., None]
        count, reaches = self.lights(point.reshape(-1, 3), np.linalg.norm(self.lamps[:, :3] - view.eye, axis=1) < self.lamp_reach)
        off = np.linalg.norm((self.bounds[:, :3] + self.bounds[:, 3:]) / 2 - view.eye, axis=1)
        layers = np.round(np.log(np.maximum(px["glass"], 1e-9)) / math.log(0.6))
        return {"plain": int(self.tris[plain].sum()), "nanite": int(self.tris[nanite].sum()), "instances": int(shown.sum()),
                "draws": int(self.sections[plain][first].sum() + paints + self.visible(view, self.flat, self.flat_cull, depth).sum()),
                "people": int((self.people_tris * share)[there].sum()),
                "day": round(float(count[:, 0].mean()), 2), "night": round(float(count[:, 1].mean()), 2),
                "most": int(count[:, 1].max(initial=0)), "shadows": int(((self.lamp_kind & 2) > 0)[reaches].sum()),
                "layers": round(float(layers.mean()), 3), "deepest": int(layers.max(initial=0)),
                "swaying": int((shown & (off < self.sway)).sum())}

    def lights(self, points, burning=None):
        """(per point: lamps by day, by night, with shadows), and which lamps reach any."""
        on = np.arange(len(self.lamps)) if burning is None else np.flatnonzero(burning)
        count, reaches = np.zeros((len(points), 3), np.int32), np.zeros(len(on), np.uint8)
        library().wb_lights(len(points), np.ascontiguousarray(points, np.float64), len(on), np.ascontiguousarray(self.lamps[on]),
                            np.ascontiguousarray(self.lamp_kind[on]), count, reaches)
        out = np.zeros(len(self.lamps), bool)
        out[on] = reaches.astype(bool)
        return count, out

    # ------------------------------------------------------------------ boxes and sums
    def box(self, lo, hi):
        """What stands in a box: a location's volume, a room of the interior block."""
        def inside(p):
            return np.all((p >= lo) & (p <= hi), 1)
        here = inside((self.bounds[:, :3] + self.bounds[:, 3:]) / 2)
        plain = here & ~self.nanite
        _, first = np.unique(self.component[plain], return_index=True)
        lamps = inside(self.lamps[:, :3])
        nanite = self.paints[np.unique(self.mesh[here & self.nanite])].any(0).sum() if (here & self.nanite).any() else 0
        spots = [np.array([list(a.location) for a in self.world.of(k)]).reshape(-1, 3) for k in ("DAEmitter", "DAStudentNPC")]
        return {"instances": int(here.sum()), "triangles": int(self.tris[here].sum()),
                "draws": int(self.sections[plain][first].sum() + nanite), "lamps": int((lamps & ((self.lamp_kind & 1) == 0)).sum()),
                "lamps_by_night": int(lamps.sum()), "lamps_with_shadow": int((lamps & ((self.lamp_kind & 2) > 0)).sum()),
                "emitters": int(inside(spots[0]).sum()), "students": int(inside(spots[1]).sum())}

    def zones(self):
        return {z[0]: self.box(z[2] - z[3], z[2] + z[3]) for z in sorted(self.world.zones, key=lambda z: z[0])}

    def totals(self):
        w, meshes = self.world, self.world.meshes
        files = {n: island.SOURCE / e["file"] for n, e in meshes.entry.items() if n in self.used}
        sizes = _remembered("meshes", files, _corners)
        root = island.SOURCE / "Textures"
        pictures = {p.relative_to(root).as_posix(): p for p in sorted(root.rglob("*")) if p.suffix.lower() in (".png", ".jpg", ".jpeg", ".tga")}
        textures = {n: texture_bytes(n, *size, self.texture_kind(Path(n).stem)) / MB
                    for n, size in _remembered("textures", pictures, _picture_size).items()}
        cast = sum(v for n, v in textures.items() if n.startswith("Characters/"))
        return {"actors": len(w.actors), "instances": len(self.tris), "triangles": int(self.tris.sum()),
                "mesh_triangles": sum(s[0] for s in sizes.values()), "materials": len(self.materials),
                "mesh_mb": round(sum(mesh_bytes(s[0], s[1], meshes.entry[n]["nanite"]) for n, s in sizes.items()) / MB, 1),
                "cast_mb": round(sum(mesh_bytes(s[0] * (1 + sum(k for k, _ in self.lods)), s[1] * (1 + sum(k for k, _ in self.lods)), False)
                                     for s in self.cast.values()) / MB, 1),
                "texture_mb": round(sum(textures.values()) - cast, 1), "cast_texture_mb": round(cast, 1),
                "lamps": int(((self.lamp_kind & 1) == 0).sum()), "lamps_by_night": len(self.lamps),
                "lamps_with_shadow": int(((self.lamp_kind & 2) > 0).sum()), "signs": len(self.flat), "emitters": len(w.of("DAEmitter")),
                "students": len(self.npcs), "lumen": int(self.lumen.sum())}

    def plus(self, bounds, tris, sections=1, cull=0.0, nanite=False):
        """A copy with more meshes in it, each a component of its own: (for trying out what something would cost)."""
        more = copy.copy(self)
        n = len(bounds)
        more.bounds = np.ascontiguousarray(np.concatenate([self.bounds, np.asarray(bounds, np.float32).reshape(-1, 6)]))
        for name, value in (("tris", tris), ("sections", sections), ("cull", cull), ("nanite", nanite), ("mesh", 0), ("sway", 0.0), ("lumen", True)):
            old = getattr(self, name)
            setattr(more, name, np.concatenate([old, np.full(n, value, old.dtype)]))
        more.component = np.concatenate([self.component, self.component.max(initial=-1) + 1 + np.arange(n)])
        return more


GROUPS = {"tour": lambda w: views.tour(w), "scenes": lambda w: views.anchors(w),
          "arrivals": lambda w: [v for v in views.arrivals(w) if v.name.endswith(("_0", "_180"))]}


def measure(load, groups=tuple(GROUPS), rest=True):
    """The whole table: {"views": {name: metrics}, "zones": ..., "totals": {"island": metrics}}."""
    out = {"views": {v.name: load.view(v) for g in groups for v in GROUPS[g](load.world)}}
    return {**out, "zones": load.zones(), "totals": {"island": load.totals()}} if rest else out


# --------------------------------------------------------------------------- the ratchet
def allowed(metric, stored):
    share, amount = SLACK[metric]
    return stored + max(stored * share, amount)


def compare(stored, now, sections=("views", "zones", "totals"), complete=True):
    """(what is over its budget, what lies so far below that the budget should follow), as lines of text."""
    over, under = [], []
    for part in sections:
        old, new = stored.get(part, {}), now.get(part, {})
        over += [f"{part} {name}: has no budget yet" for name in new if name not in old]
        if complete:
            over += [f"{part} {name}: is in the budget, but no longer on the island" for name in old if name not in new]
        for name in new:
            for metric, value in new[name].items():
                was = old.get(name, {}).get(metric)
                if was is None:
                    if name in old:
                        over.append(f"{part} {name}: {metric} has no budget yet")
                elif value > allowed(metric, was) + 1e-9:
                    over.append(f"{part} {name}: {metric} {value:,} instead of {was:,} (up to {allowed(metric, was):,.6g} passes)")
                elif was > allowed(metric, value) * 1.1:
                    under.append(f"{part} {name}: {metric} {value:,}, the budget still says {was:,}")
    return over, under


def stored():
    if not TABLE.exists():
        raise RuntimeError(f"{TABLE.name} is missing: python Tools/worldtest/budget.py --accept \"why\"")
    return json.loads(TABLE.read_text(encoding="utf-8"))


def accept(now, why):
    table = stored() if TABLE.exists() else {}
    lines = ["{", f' "why": {json.dumps([*table.get("why", []), why][-20:], ensure_ascii=False)},']
    for part in ("totals", "zones", "views"):
        rows = [f"  {json.dumps(k, ensure_ascii=False)}: {json.dumps(v)}" for k, v in sorted(now[part].items())]
        lines += [f' "{part}": {{', ",\n".join(rows), " }" + ("," if part != "views" else "")]
    TABLE.write_text("\n".join([*lines, "}"]) + "\n", encoding="utf-8", newline="\n")


# --------------------------------------------------------------------------- the budgets the documents name
def interior_budget():
    """{metric: limit} of the table "Performance budget" in Docs/World/INTERIORS.md, per room."""
    text = (engine.REPO / "Docs" / "World" / "INTERIORS.md").read_text(encoding="utf-8")
    rows = {"draws": r"\| Per-cell draw calls \| ≤ (\d+)(k?) \|", "lamps_by_night": r"\| Per-cell lights \| ≤ (\d+)(k?) \|",
            "lamps_with_shadow": r"\| Per-cell lights \|[^|]*\| (\d+)(k?) shadow caster max",
            "triangles": r"\| Per-cell triangles \| ≤ (\d+)(k?) \|"}
    out = {}
    for metric, pattern in rows.items():
        m = re.search(pattern, text)
        if not m:
            raise RuntimeError(f"Docs/World/INTERIORS.md no longer names the budget for {metric}")
        out[metric] = int(m.group(1)) * (1000 if m.group(2) else 1)
    return out


def rooms():
    """(id, lo, hi) of every room of the interior block."""
    data = json.loads((engine.PROJECT / "Content" / "Data" / "World" / "interiors.json").read_text(encoding="utf-8"))
    return [(c["id"], np.array(c["bounds_ue"][:3], float) - 60, np.array(c["bounds_ue"][3:], float) + 60) for c in data["cells"]]


def draw_distances():
    """{plant: metres} of "drawn to 60 m (grass), 80 m (ferns) ..." in Docs/DRESSING.md."""
    text = (engine.REPO / "Docs" / "DRESSING.md").read_text(encoding="utf-8")
    m = re.search(r"drawn to (.*?)\.", text, re.S)
    found = {what: int(n) for n, what in re.findall(r"(\d+)\s*m\s*\((\w+)\)", m.group(1))} if m else {}
    if len(found) < 4:
        raise RuntimeError("Docs/DRESSING.md no longer says how far the ground cover is drawn")
    return found


def prop_limits():
    """({prop: triangles}, the most any prop may have) from max_tris of Tools/thirdparty/registry: what the asset pipeline reduces
    each scanned prop to. An ink outline is a second shell, so it doubles the mesh."""
    limits, most = {}, 0
    root = engine.REPO / "Tools" / "thirdparty"
    for path in [root / "registry.json", *sorted((root / "registry").glob("*.json"))]:
        for name, spec in (json.loads(path.read_text(encoding="utf-8")).get("props", {}) if path.is_file() else {}).items():
            if spec.get("max_tris"):
                limits[name] = spec["max_tris"] * (2 if spec.get("outline") else 1)
                most = max(most, 2 * spec["max_tris"])
    if not limits:
        raise RuntimeError("Tools/thirdparty/registry no longer has max_tris")
    return limits, most


def main(argv):
    if argv[:1] == ["--accept"]:
        if len(argv) != 2 or len(argv[1]) < 10:
            print(__doc__)
            return 2
        now = measure(Load(island.load()))
        changed, lower = compare(stored(), now) if TABLE.exists() else ([], [])
        accept(now, argv[1])
        print("\n".join([*changed, *lower, f"{TABLE.name}: written"]))
        return 0
    if argv and argv[0].startswith("-"):
        print(__doc__)
        return 2
    load = Load(island.load())
    if argv:
        found = [v for v in views.every(island.load()) if any(a in v.name for a in argv)]
        for v in found:
            print(v.name, json.dumps(load.view(v)))
        return 0 if found else 1
    over, under = compare(stored(), measure(load))
    print("\n".join([*(f"OVER   {t}" for t in over), *(f"under  {t}" for t in under)]) or "every view and place is at its budget")
    return 1 if over else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
