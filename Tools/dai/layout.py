"""
Layout stage: turns AssetSets + terrain into the data Unreal needs.

Outputs (SourceAssets/):
  Meshes/Locations/<key>/SM_*.fbx    location meshes (local space, placed by actors)
  Meshes/Roads/SM_Road_*.fbx          paved road ribbons (world space)
  Meshes/Props/SM_*.fbx               shared props + vegetation (with UCX collision)
  Meshes/Characters/SM_Avatar_*.fbx   avatar parts
  Data/layout.json                     every actor / instance / light / zone, in UE units (cm, left-handed)
  Data/materials.json                  palette (linear colours)
  Data/assets.json                     import manifest (collision / nanite flags per mesh)
  Textures/T_IslandMap.png             minimap with building footprints
"""

import json
import math
import os
import random

import numpy as np

from . import atomic
from . import config as C
from . import groundfit, jsonio, palette, strips, terrain, waterways
from .assets import load_placements
from .assets import props as P
from .assets import avatar as AV

# --------------------------------------------------------------------------- coordinate helpers
Y_SIGN = -1.0   # Blender +Y (north) -> UE -Y


def ue_loc(p):
    return [round(float(p[0]) * 100.0, 1), round(float(p[1]) * 100.0 * Y_SIGN, 1), round(float(p[2]) * 100.0, 1)]


def ue_yaw(yaw):
    return round(float(yaw) * (-1.0 if Y_SIGN < 0 else 1.0), 2)


def rot2(x, y, yaw_deg):
    c, s = math.cos(math.radians(yaw_deg)), math.sin(math.radians(yaw_deg))
    return x * c - y * s, x * s + y * c


class Xform:
    def __init__(self, x, y, z, yaw):
        self.x, self.y, self.z, self.yaw = x, y, z, yaw

    def point(self, p):
        lx, ly = rot2(p[0], p[1], self.yaw)
        return (self.x + lx, self.y + ly, self.z + (p[2] if len(p) > 2 else 0.0))


def emitter_ring(pr, yaw):
    """Extra layout.json fields of a ring emitter (AssetSet.emitter ring / points): ring radius in cm and,
    for a ring of spots, their count, the first spot's angle and the frame yaw (both UE degrees) - the
    spots are placed in the emitter actor's local frame. Empty for ordinary emitters."""
    if float(pr.get("ring", 0.0)) <= 0.0:
        return {}
    out = dict(ring=round(float(pr["ring"]) * 100.0, 1))
    if int(pr.get("points", 0)) > 0:
        out.update(points=int(pr["points"]), angle0=ue_yaw(pr.get("angle0", 0.0)), yaw=ue_yaw(yaw))
    return out


def emitter_jet(pr, yaw, z0):
    """Extra layout.json fields of a jet emitter (AssetSet.jet): initial velocity in cm/s (UE axes, the set's
    yaw applied), the world height of the water it falls into and the spread of the stream. Empty otherwise."""
    if "vel" not in pr:
        return {}
    vx, vy = rot2(float(pr["vel"][0]), float(pr["vel"][1]), yaw)
    return dict(vel=[round(vx * 100.0, 1), round(vy * 100.0 * Y_SIGN, 1), round(float(pr["vel"][2]) * 100.0, 1)],
                floor=round((z0 + float(pr.get("floor", 0.0))) * 100.0, 1), spread=float(pr.get("spread", 2.5)))


SPLIT_MIN_TRIS = 40000         # from here on the glass of a mesh is worth a mesh of its own
NANITE_MIN_TRIS = 200          # (a few boxes gain nothing)
# Nanite can't draw these (translucent / special shading)
NANITE_BLOCKERS = {"glass", "water", "pool", "river", "smoke", "beam", "hologram", "waterfall", "flow", "lava"}


def split_translucent(meshes, skip=()):
    """Dense meshes that also carry a few translucent faces (window glass, vitrines, water) are split: the
    translucent faces go to <name>_Glass (<name>_Glass_NoCol for no-collision meshes; same collision rule as
    the source, so glass still blocks the way), so the opaque bulk can use Nanite. `skip`: names to keep whole
    (floating meshes - both halves must move together)."""
    from .geo import MeshBuilder
    out = {}
    for name, mb in meshes.items():
        tris = sum(len(f) - 2 for f in mb.faces)
        kinds = [palette.MATERIALS.get(m, {}).get("kind", "opaque") in NANITE_BLOCKERS for m in mb.face_mats]
        if name in skip or tris < SPLIT_MIN_TRIS or not any(kinds) or all(kinds):
            out[name] = mb
            continue
        opaque, trans = MeshBuilder(name), MeshBuilder(name + "_Glass")
        for f, m, sm, k in zip(mb.faces, mb.face_mats, mb.face_smooth, kinds):
            dst = trans if k else opaque
            base = len(dst.verts)
            dst.verts.extend(mb.verts[i].copy() for i in f)
            dst.faces.append(tuple(range(base, base + len(f))))
            dst.face_mats.append(m)
            dst.face_smooth.append(sm)
        out[name] = opaque
        out[name[:-len("_NoCol")] + "_Glass_NoCol" if name.endswith("_NoCol") else name + "_Glass"] = trans
    return out


# --------------------------------------------------------------------------- main
class Layout:
    def __init__(self, log=print):
        self.log = log
        self.hf, self.ff, self.sf, self.meta = terrain.load_cached()
        self.occ, self.din = terrain.load_extra()
        from scipy import ndimage
        # "near built-up area" mask: paths/pads/lake dilated by ~30 m (keeps cliff boulders off quays and dikes)
        self.near = terrain.Field(ndimage.maximum_filter(self.occ.a, size=21))
        self.info = self.meta["info"]
        self.static = []
        self.floating = []
        self.instances = {}
        self.lights = []
        self.texts = []
        self.interacts = []
        self.emitters = []
        self.audio = []
        self.npcs = []
        self.specials = []
        self.doors = []
        self.door_leaves = {}    # mesh name -> (style, leaf width, height)
        self.clearings = []      # (x, y, r) world metres
        self.spaces = []         # placement.Space per location (walls, fixtures, furniture, its props) in the world
        self.road_mbs = []       # road ribbons (world space) for the standing-room checks
        self.inst_raw = []       # (asset, x, y, z, yaw, scale) of every instance not placed by a location
        self.travel = []         # fast-travel points inside locations (zones with a parent)
        self.arrivals = {}       # location key -> (world feet position, yaw) declared by the location itself
        self.assets = {}         # location key -> AssetSet as placed (for world-space audits)
        self.location_xforms = {}  # location key -> Xform used to place it
        self._in_location = False
        self._zones = None
        self.footprints = []     # (key, [(x,y)...]) for the minimap
        self.manifest = []
        self.rng = random.Random(C.SEED)
        self.inst_all = []       # (asset, (x, y, z), yaw, scale, location key or None) of every instance
        self.ribbons = {}        # path id -> ribbon_sections (alignment audit)
        self._ribbon_lines = {}
        self.bridge_info = []    # one record per placed bridge (alignment audit)
        # geometry signatures of the meshes as they were last exported (Data/assets.json "sig")
        self._prev_sig = {}
        try:
            for e in jsonio.read_json(os.path.join(C.OUT_DATA, "assets.json")):
                if e.get("sig"):
                    self._prev_sig[e["name"]] = e["sig"]
        except (OSError, ValueError):
            pass
        self.exported = []       # mesh names this run wrote

    # ------------------------------------------------------------------ helpers
    def ground(self, x, y):
        return self.hf.at(x, y)

    def add_instance(self, asset, x, y, z, yaw, scale, rot=None):
        """rot: optional 3x3 rotation (Blender frame) of an instance bedded into a slope; the item then carries
        Unreal's pitch and roll after its scale: [x, y, z, yaw, scale, pitch, roll]."""
        self.inst_all.append((asset, (x, y, z), yaw, scale, self._in_location or None))
        if not self._in_location:
            self.inst_raw.append((asset, (x, y, z), yaw, scale))
        g = self.instances.setdefault(asset, [])
        if rot is None:
            g.append([round(x * 100, 1), round(y * 100 * Y_SIGN, 1), round(z * 100, 1), ue_yaw(yaw), round(scale, 3)])
        else:
            uy, up, ur = groundfit.ue_rotator(np.asarray(rot, np.float64).reshape(1, 3, 3))
            g.append([round(x * 100, 1), round(y * 100 * Y_SIGN, 1), round(z * 100, 1), round(float(uy[0]), 2),
                      round(scale, 3), round(float(up[0]), 2), round(float(ur[0]), 2)])

    def add_light(self, p, props, yaw=0.0):
        d = dict(loc=ue_loc(p), color=props.get("color", [1, 0.85, 0.6]), intensity=props.get("intensity", 5000.0),
                 radius=props.get("radius", 12.0) * 100.0, night_only=bool(props.get("night_only", False)),
                 shadows=bool(props.get("shadows", False)))
        if props.get("spot_pitch") is not None:
            d["spot"] = dict(yaw=ue_yaw(yaw), pitch=-float(props["spot_pitch"]), cone=float(props.get("cone") or 40.0))
        self.lights.append(d)

    @staticmethod
    def mesh_signature(mb):
        """Fingerprint of a mesh's geometry (vertices to the millimetre, faces, materials,
        the UVs of round surfaces and roof slopes)."""
        import hashlib
        h = hashlib.sha1()
        h.update(np.round(np.asarray([tuple(v) for v in mb.verts], np.float64).reshape(-1, 3) * 1000.0)
                 .astype(np.int64).tobytes())
        h.update(repr([tuple(f) for f in mb.faces]).encode())
        h.update("|".join(mb.face_mats).encode())
        if mb.colors:
            h.update(repr(sorted((i, tuple(round(c, 3) for c in col)) for i, col in mb.colors.items())).encode())
        uvs = mb.own_uvs()
        if uvs:
            h.update(repr(sorted((i, round(u, 3), round(v, 3)) for f in uvs.values()
                                 for i, (u, v) in f.items())).encode())
        return h.hexdigest()[:16]

    def export_mesh(self, mb, name, folder, collision, nanite=None):
        """Write SM_<name>.fbx and list it in the manifest with its geometry signature.

        With DAI_EXPORT_ONLY set, a mesh the filter does not name is still written when its geometry differs
        from the signature recorded at its last export - a location that samples the terrain (a stair up a
        slope, a house on its plinth) must never be left behind as a stale FBX on moved ground. A file with
        no recorded signature is taken as current the first time."""
        from . import blend
        rel = os.path.join("Meshes", folder, f"SM_{name}.fbx")
        path = os.path.join(C.OUT_DIR, rel)
        sig = self.mesh_signature(mb)
        prev = self._prev_sig.get(f"SM_{name}")
        changed = prev is not None and prev != sig
        if blend.export_wanted(path) or changed:
            obj = mb.build("SM_" + name)
            try:
                blend.export_fbx([obj], path, force=True)
            finally:
                blend.delete([obj])
            self.exported.append(f"SM_{name}")
        self.manifest.append(dict(file=rel.replace(os.sep, "/"), name=f"SM_{name}", folder=folder.replace(os.sep, "/"),
                                  collision=collision, nanite=self.nanite_ok(mb) if nanite is None else nanite,
                                  category="location", sig=sig))

    def split_translucent(self, meshes, skip=()):
        return split_translucent(meshes, skip)

    NANITE_MIN_TRIS = NANITE_MIN_TRIS          # module constants (shared with render.py)
    NANITE_BLOCKERS = NANITE_BLOCKERS

    def nanite_ok(self, mb):
        """Opaque location meshes go on Nanite: Unreal then streams and culls them per cluster, draws all of them with
        one call per material and keeps their shadows cheap. Meshes with translucent materials (window glass, water
        ...) stay classic meshes."""
        tris = sum(len(f) - 2 for f in mb.faces)
        if tris < self.NANITE_MIN_TRIS:
            return False
        kinds = {palette.MATERIALS.get(m, {}).get("kind", "opaque") for m in set(mb.face_mats)}
        return not (kinds & self.NANITE_BLOCKERS)

    # ------------------------------------------------------------------ locations
    def place_locations(self, export=True):
        placements = load_placements(self.log)
        for key, fn in placements.items():
            if key not in C.LOCATIONS:
                continue
            aset = fn()
            self.assets[key] = aset
            loc = C.LOCATIONS[key]
            from . import placement
            ck = placement.asset_checker(aset, log=self.log)
            moved, failed = placement.settle_npcs(aset, ck, log=self.log)
            placement.face_open_view(aset, ck, log=self.log)
            if moved:
                self.log(f"  {key:14s} {len(moved)} NPCs stepped clear of furniture / walls / doorways "
                         f"(furthest {max(m[1] for m in moved):.1f} m)")
            for (sk, why) in failed:
                self.log(f"   !! {key}: NPC at {tuple(round(c, 2) for c in sk['pos'])} has no room: {why}")
            absolute = getattr(aset, "absolute", False)
            x0, y0 = loc["pos"]
            if absolute:
                xf = Xform(x0, y0, 0.0, 0.0)
            else:
                z0 = self.info["pads"].get(key)
                if z0 is None:
                    z0 = 4.0 if key == "lighthouse" else self.ground(x0, y0)
                xf = Xform(x0, y0, z0, loc["yaw"])
            self.location_xforms[key] = xf
            n_mesh = 0
            # meshes an actor of their own moves (boats bob, water wheels turn): exported, not placed as statics
            floating_meshes = {s["props"].get("mesh") for s in aset.sockets if s["type"] in ("floating", "spinner")}
            for name, mb in self.split_translucent(aset.meshes, skip=floating_meshes).items():
                if not mb.verts:
                    continue
                collision = "none" if name.endswith("_NoCol") else "complex"
                folder = os.path.join("Locations", key)
                if export:
                    self.export_mesh(mb, name, folder, collision)
                n_mesh += 1
                if name in floating_meshes:
                    continue
                self.static.append(dict(mesh=f"SM_{name}", folder=f"Locations/{key}", loc=ue_loc((xf.x, xf.y, xf.z)),
                                        yaw=ue_yaw(xf.yaw), collision=collision, group=key, label=f"{key}_{name}"))
                if collision != "none":
                    (mn, mx) = mb.bounds()
                    corners = [(mn[0], mn[1]), (mx[0], mn[1]), (mx[0], mx[1]), (mn[0], mx[1])]
                    if mx[2] - max(mn[2], 0) > 2.5 and (mx[0] - mn[0]) * (mx[1] - mn[1]) > 30:
                        self.footprints.append((key, [xf.point((c[0], c[1], 0))[:2] for c in corners]))
            # furniture modelled into the no-collision meshes gets invisible collision boxes (dai/collision.py)
            from . import collision as COL
            boxes = [b for bs in COL.asset_blockers(aset).values() for b in bs]
            if boxes:
                from .geo import MeshBuilder
                bm = MeshBuilder(f"{self._loc_prefix(aset)}_Blockers")
                verts, polys, _ = COL.box_soup(boxes)
                bm.verts.extend(verts)
                bm.faces.extend(tuple(f) for f in polys)
                bm.face_mats.extend(["M_Concrete"] * len(polys))
                bm.face_smooth.extend([False] * len(polys))
                if export:
                    self.export_mesh(bm, bm.name, os.path.join("Locations", key), "complex", nanite=False)
                self.static.append(dict(mesh=f"SM_{bm.name}", folder=f"Locations/{key}", loc=ue_loc((xf.x, xf.y, xf.z)),
                                        yaw=ue_yaw(xf.yaw), collision="complex", hidden=True, group=key,
                                        label=f"{key}_{bm.name}"))
                self.log(f"  {key:14s} {len(boxes)} furniture collision boxes ({bm.name})")
            for sp in ck.spaces:
                self.spaces.append(placement.placed(sp, xf.x, xf.y, xf.z, xf.yaw))
            self._in_location = key
            self.place_sockets(aset, xf, key)
            self._in_location = False
            self.log(f"  {key:14s} {n_mesh} meshes, {len(aset.sockets)} sockets")
        if export:
            self.export_door_leaves()

    @staticmethod
    def _loc_prefix(aset):
        """Mesh name prefix of a location (Academy, ObeliskGirls, ...) from its first mesh."""
        names = [n for n in aset.meshes if aset.meshes[n].verts]
        return names[0].split("_")[0] if names else aset.name.title().replace("_", "")

    def export_door_leaves(self):
        from .assets import doors as DR
        for name, (style, lw, h) in sorted(self.door_leaves.items()):
            mb = DR.build_leaf(style, lw, h)
            self.export_mesh(mb, name[3:], "Doors", "complex")
        self.log(f"  doors: {len(self.doors)} doorways, {len(self.door_leaves)} leaf meshes")

    # ------------------------------------------------------------------ interiors
    def place_interiors(self, export=True):
        """Build/export the portal-cell interiors listed in Content/Data/World/interiors.json.

        Cells are authored in local metres by `dai.assets.interiors`; this method
        places each AssetSet at its UE origin and appends its lights/text/interacts
        to the same layout arrays the existing island uses.  It does not touch any
        existing location placement.
        """
        from .assets import interiors as I

        path = os.path.join(C.UE_PROJECT_DIR, "Content", "Data", "World", "interiors.json")
        if not os.path.exists(path):
            self.log(f"  interiors: {path} not found, skipping")
            return
        with open(path, "r", encoding="utf-8") as fp:
            doc = json.load(fp)

        cells = doc.get("cells", [])
        for cell in cells:
            cid = str(cell.get("id", "cell"))
            origin = [float(v) for v in cell.get("origin_ue", [0, 0, 0])]
            aset = I.build_cell(cell)
            folder = "Locations/interiors"
            for name, mb in aset.meshes.items():
                if not mb.verts:
                    continue
                collision = "none" if name.endswith("_NoCol") else "complex"
                if export:
                    self.export_mesh(mb, name, folder, collision)
                self.static.append(dict(mesh=f"SM_{name}", folder=folder, loc=origin, yaw=0.0,
                                        collision=collision, group="interiors", label=name))
            self._place_interior_sockets(aset, origin, cid)
            self.log(f"  interior {cid:24s} {len(aset.meshes)} meshes, {len(aset.sockets)} sockets")

        self.log(f"  interiors: {len(cells)} cells")

    def _place_interior_sockets(self, aset, origin, cid):
        """Convert local socket positions to UE world and append them to layout arrays."""
        ox, oy, oz = origin

        def upoint(p):
            return [round(ox + float(p[0]) * 100.0, 1),
                    round(oy - float(p[1]) * 100.0, 1),
                    round(oz + (float(p[2]) if len(p) > 2 else 0.0) * 100.0, 1)]

        for s in aset.sockets:
            t, p, pr = s["type"], s["pos"], s["props"]
            loc = upoint(p)
            yaw = ue_yaw(s["yaw"])
            if t == "light":
                L = dict(loc=loc, color=pr.get("color", [1, 0.85, 0.6]),
                         intensity=pr.get("intensity", 5000.0),
                         radius=float(pr.get("radius", 12.0)) * 100.0,
                         night_only=bool(pr.get("night_only", False)),
                         shadows=bool(pr.get("shadows", False)))
                if pr.get("spot_pitch") is not None:
                    L["spot"] = dict(yaw=yaw, pitch=-float(pr["spot_pitch"]), cone=float(pr.get("cone") or 40.0))
                self.lights.append(L)
            elif t == "text":
                self.texts.append(dict(loc=loc, yaw=yaw, text=pr.get("text", ""),
                                       size=float(pr.get("size", 1.0)) * 100.0,
                                       color=pr.get("color", [1, 1, 1]),
                                       emissive=bool(pr.get("emissive", False))))
            elif t == "interact":
                self.interacts.append(dict(kind=pr.get("kind", "sign"), loc=loc, yaw=yaw,
                                           title=pr.get("title", ""), text=pr.get("text", ""),
                                           radius=float(pr.get("radius", 3.0)) * 100.0,
                                           group=cid))
            elif t == "audio":
                self.audio.append(dict(sound=pr.get("sound", "A_Wind"), loc=loc,
                                       radius=float(pr.get("radius", 40.0)) * 100.0,
                                       volume=float(pr.get("volume", 1.0))))
            elif t == "emitter":
                self.emitters.append(dict(kind=pr.get("kind", "steam"), loc=loc,
                                          scale=float(pr.get("scale", 1.0)),
                                          rate=float(pr.get("rate", 1.0)), **emitter_ring(pr, s["yaw"])))

    def place_sockets(self, aset, xf, key):
        for s in aset.sockets:
            p = xf.point(s["pos"])
            yaw = xf.yaw + s["yaw"]
            t, pr = s["type"], s["props"]
            if t == "prop":
                asset = pr["asset"]
                if asset not in P.REGISTRY:
                    self.log(f"   !! {key}: unknown prop {asset}")
                    continue
                if asset in self.TREES and self.on_road(p[0], p[1]):
                    self.log(f"  {key}: {asset} left out, it would stand on the road")
                    continue
                if asset in P.FLOATING_PROPS:
                    self.floating.append(dict(mesh=asset, folder="Props", loc=ue_loc(p), yaw=ue_yaw(yaw),
                                              scale=pr.get("scale", 1.0), amplitude=8.0, period=4.0 + self.rng.random() * 2,
                                              sway=2.0))
                else:
                    rot = None
                    if pr.get("lean"):
                        cy, sy, cl, sl = (f(math.radians(v)) for v in (yaw, pr["lean"]) for f in (math.cos, math.sin))
                        rot = ((cy, -sy * cl, sy * sl), (sy, cy * cl, -cy * sl), (0.0, sl, cl))      # raised, then turned
                    self.add_instance(asset, p[0], p[1], p[2], yaw, pr.get("scale", 1.0), rot)
                if asset in P.PROP_LIGHTS:
                    L = P.PROP_LIGHTS[asset]
                    sc = pr.get("scale", 1.0)
                    ox, oy = rot2(L["offset"][0] * sc, L["offset"][1] * sc, yaw)
                    self.add_light((p[0] + ox, p[1] + oy, p[2] + L["offset"][2] * sc), L)
                self.clearings.append((p[0], p[1], 2.5))
            elif t == "light":
                self.add_light(p, pr, yaw)
            elif t == "text":
                self.texts.append(dict(loc=ue_loc(p), yaw=ue_yaw(yaw), text=pr["text"], size=pr.get("size", 1.0) * 100.0,
                                       color=pr.get("color", [1, 1, 1]), emissive=pr.get("emissive", False)))
            elif t == "interact":
                self.interacts.append(dict(kind=pr["kind"], loc=ue_loc(p), yaw=ue_yaw(yaw), title=pr.get("title", ""),
                                           text=pr.get("text", ""), radius=pr.get("radius", 3.0) * 100.0, group=key))
                self.clearings.append((p[0], p[1], 3.0))
            elif t == "emitter":
                self.emitters.append(dict(kind=pr["kind"], loc=ue_loc(p), scale=pr.get("scale", 1.0), rate=pr.get("rate", 1.0),
                                          **emitter_ring(pr, yaw), **emitter_jet(pr, xf.yaw, xf.z)))
            elif t == "audio":
                self.audio.append(dict(sound=pr["sound"], loc=ue_loc(p), radius=pr.get("radius", 40.0) * 100.0,
                                       volume=pr.get("volume", 1.0)))
            elif t == "spinner":           # a mesh of this location turning at constant speed (ADASpinner)
                self.specials.append(dict(kind="spinner", loc=ue_loc(p), yaw=ue_yaw(yaw), group=key,
                                          props=dict(mesh=f"SM_{pr['mesh']}", folder=f"Locations/{key}",
                                                     axis=pr.get("axis", "y"), rpm=float(pr.get("rpm", 6.0)))))
                self.clearings.append((p[0], p[1], float(pr.get("clear", 4.0))))
            elif t == "npc":
                self.npcs.append(dict(loc=ue_loc((p[0], p[1], p[2] + 0.95)), yaw=ue_yaw(yaw), dorm=pr.get("dorm", "slifer"),
                                      wander=pr.get("wander", 8.0) * 100.0, group=key, _feet=p))
            elif t == "arrival":           # the location's own fast-travel arrival point (overrides config spawn)
                self.arrivals[key] = (p, yaw)
                self.clearings.append((p[0], p[1], 4.0))
            elif t == "travel":
                if pr.get("box"):
                    x0, y0, z0, x1, y1, z1 = pr["box"]
                    center = xf.point(((x0 + x1) / 2, (y0 + y1) / 2, (z0 + z1) / 2))
                    half = (abs(x1 - x0) / 2, abs(y1 - y0) / 2, abs(z1 - z0) / 2)
                else:
                    center = half = None     # measured round the spot (room_box)
                self.travel.append(dict(id=pr["id"], parent=key, name=pr["name"], subtitle=pr.get("subtitle", ""),
                                        desc=pr.get("desc", ""), spot=p, yaw=yaw, center=center, half=half,
                                        box_yaw=xf.yaw))
                self.clearings.append((p[0], p[1], 3.0))
            elif t == "clearing":
                self.clearings.append((p[0], p[1], pr.get("radius", 5.0)))
            elif t == "floating":
                self.floating.append(dict(mesh=f"SM_{pr['mesh']}", folder=f"Locations/{key}", loc=ue_loc(p), yaw=ue_yaw(yaw),
                                          scale=1.0, amplitude=pr.get("amplitude", 0.15) * 100.0, period=pr.get("period", 6.0),
                                          sway=pr.get("sway", 0.4)))
                # keep scatter (trees, rocks) out of the hull: the ferry is not part of the occupied pad mask
                self.clearings.append((p[0], p[1], float(pr.get("clear", 12.0))))
            elif t == "camera":
                continue
            elif t == "door":
                from .assets import doors as DR
                lw = DR.leaf_width(pr["width"], pr["double"])
                mesh = DR.leaf_name(pr["style"], lw, pr["height"])
                self.door_leaves[mesh] = (pr["style"], lw, pr["height"])
                # UE frame: local +Y is outside (Blender -Y); SwingSide +1 = towards outside
                self.doors.append(dict(mesh=mesh, loc=ue_loc(p), yaw=ue_yaw(yaw), width=round(pr["width"] * 100.0, 1),
                                       height=round(pr["height"] * 100.0, 1), double=pr["double"], mode=pr["mode"],
                                       swing={"auto": 0, "out": 1, "in": -1}[pr["swing"]], group=key))
            else:
                extra = {}
                for k, v in pr.items():
                    if k in ("lip",) and isinstance(v, (list, tuple)) and len(v) == 3:
                        extra[k] = ue_loc(xf.point(v))
                    elif k in ("beam_length", "height", "length", "radius"):
                        extra[k] = float(v) * 100.0
                    else:
                        extra[k] = v
                self.specials.append(dict(kind=t, loc=ue_loc(p), yaw=ue_yaw(yaw), props=extra, group=key))

    # ------------------------------------------------------------------ paths: lamps, signposts, roads
    DEST = {
        "main_road": "Harbor  /  Duel Academy", "to_slifer": "Slifer Red Dorm", "to_ra": "Ra Yellow Dorm",
        "to_obelisk": "Obelisk Blue Dorm", "to_girls": "Girls' Dorm & Lake", "lake_walk": "Volcano Falls",
        "to_abandoned": "Abandoned Dorm  (Off Limits!)", "to_gym": "Duel Gym & Beach", "to_springs": "Hot Springs",
        "volcano_trail": "Volcano Crater", "forest_trail": "Forest Trail / Lake", "breakwater": "Lighthouse",
        "to_heliport": "Heliport", "to_cliffs": "Sunset Point", "girls_jetty": "Girls' Dorm Jetty",
    }

    def in_any_pad(self, x, y, margin=0.0):
        for key, spec in terrain.pad_specs().items():
            w, inner = terrain.pad_weight(np.array([[x]], np.float32), np.array([[y]], np.float32),
                                          dict(spec, r=(spec["r"][0] + margin, spec["r"][1] + margin)))
            if inner[0, 0] > 0:
                return key
        return None

    def on_road(self, x, y, margin=0.0, but=None):
        """Is (x, y) on, or within `margin` m of, the surface of a road (other than `but`)?"""
        for p in self.meta["paths"]:
            if p["id"] == but:
                continue
            q = np.asarray(p["samples"], np.float64)[:, :2]
            a, d = q[:-1], np.diff(q, axis=0)
            t = np.clip(((x - a[:, 0]) * d[:, 0] + (y - a[:, 1]) * d[:, 1]) / np.maximum((d * d).sum(1), 1e-9), 0.0, 1.0)
            if np.hypot(a[:, 0] + t * d[:, 0] - x, a[:, 1] + t * d[:, 1] - y).min() < p["width"] / 2.0 + margin:
                return True
        return False

    def place_path_dressing(self, export=True):
        from .geo import MeshBuilder
        lamps = 0
        for p in self.meta["paths"]:
            samples = p["samples"]
            hw = p["width"] / 2.0
            arc = [0.0]
            for i in range(1, len(samples)):
                arc.append(arc[-1] + math.hypot(samples[i][0] - samples[i - 1][0], samples[i][1] - samples[i - 1][1]))
            # lamps
            if p.get("lamps"):
                spacing = 34.0
                side = 1
                s = spacing * 0.5
                while s < arc[-1] - 5:
                    i = int(np.searchsorted(arc, s))
                    i = min(max(i, 1), len(samples) - 1)
                    ax, ay, _ = samples[i - 1]
                    bx, by, _ = samples[i]
                    d = math.hypot(bx - ax, by - ay) or 1.0
                    nx, ny = -(by - ay) / d, (bx - ax) / d
                    px, py = bx + nx * (hw + 1.2) * side, by + ny * (hw + 1.2) * side
                    if self.in_any_pad(px, py, 4.0) is None and self.ground(px, py) > 1.0 \
                            and waterways.clearance(px, py) > 2.5 and not self.on_bridge(p["id"], s, 2.0):
                        z = self.ground(px, py)
                        yaw = math.degrees(math.atan2(-ny * side, -nx * side)) + 90.0
                        self.add_instance("SM_LampPost", px, py, self.settle("SM_LampPost", px, py, z - 0.05, yaw), yaw, 1.0)
                        self.add_light((px, py, z + P.PROP_LIGHTS["SM_LampPost"]["offset"][2]),
                                       P.PROP_LIGHTS["SM_LampPost"])
                        self.clearings.append((px, py, 2.0))
                        lamps += 1
                    side = -side
                    s += spacing
            # signpost at the path start (if not inside a pad)
            sx, sy, _ = samples[0]
            bx, by, _ = samples[min(4, len(samples) - 1)]
            d = math.hypot(bx - sx, by - sy) or 1.0
            nx, ny = -(by - sy) / d, (bx - sx) / d
            for ahead, side in ((a, s) for a in (3.0, 6.0, 9.0, 12.0) for s in (1, -1)):
                px = sx + nx * (hw + 2.0) * side + (bx - sx) / d * ahead
                py = sy + ny * (hw + 2.0) * side + (by - sy) / d * ahead
                if not self.on_road(px, py, 0.5):       # (not in the middle of the road this one leaves)
                    break
            if self.in_any_pad(px, py, 0.0) is None and p["id"] not in ("breakwater",):
                z = self.ground(px, py)
                yaw = math.degrees(math.atan2(by - sy, bx - sx)) - 90.0
                self.add_instance("SM_Signpost", px, py, self.settle("SM_Signpost", px, py, z, yaw), yaw, 1.0)
                self.interacts.append(dict(kind="sign", loc=ue_loc((px, py, z + 1.6)), yaw=ue_yaw(yaw),
                                           title="Signpost", text="This way: " + self.DEST.get(p["id"], p["id"]),
                                           radius=300.0, group="paths"))
                self.clearings.append((px, py, 2.0))
            # paved road ribbons: they lay the stone (the splat paints only the road's bed and verge)
            if terrain.road_has_ribbon(p):
                mb = self.road_ribbon(p)
                self.road_mbs.append(mb)
                if export:
                    self.export_mesh(mb, f"Road_{p['id']}", "Roads", "complex")
                self.static.append(dict(mesh=f"SM_Road_{p['id']}", folder="Roads", loc=[0, 0, 0], yaw=0.0,
                                        collision="complex", group="roads", label=f"Road_{p['id']}"))
        self.log(f"  path dressing: {lamps} lamps")

    # ------------------------------------------------------------------ road ribbons
    RIBBON_LIFT = 0.06       # m the paving lies above the terrain triangles under it
    RIBBON_SKIRT = 0.8       # m the kerb faces reach down into the ground

    RIBBON_RIM_LIFT = -0.015  # m at the outer edge: just under the ground, so the ribbon has no edge to see
    RIBBON_RIM = 0.45        # m: width of that edge strip

    def earlier_roads(self, p):
        """The paved roads laid before `p` (their ribbons are the surface where `p` meets them)."""
        order = [q["id"] for q in self.meta["paths"]]
        return [q for q in self.meta["paths"] if terrain.road_has_ribbon(q) and order.index(q["id"]) < order.index(p["id"])]

    def road_reach(self, q):
        """fn(x, y) -> metres outside (+) / inside (-) the fully paved part of road `q`: a branch runs on over
        `q`'s rim (which blends into the verge there) and ends just inside where its full paving begins."""
        line = np.asarray(q["samples"], np.float64)[:, :2]
        seg_a, seg_d = line[:-1], line[1:] - line[:-1]
        seg_l2 = np.maximum((seg_d * seg_d).sum(1), 1e-12)
        hwq = q["width"] / 2.0 - self.RIBBON_RIM - 0.1

        def reach(x, y):
            t = np.clip(((x - seg_a[:, 0]) * seg_d[:, 0] + (y - seg_a[:, 1]) * seg_d[:, 1]) / seg_l2, 0.0, 1.0)
            return float(np.hypot(seg_a[:, 0] + t * seg_d[:, 0] - x, seg_a[:, 1] + t * seg_d[:, 1] - y).min()) - hwq
        return reach

    def ribbon_line(self, p):
        """Centre line of a road's ribbon: (xs, ys, arc). It is the path's own line - arc length 0 at its
        first sample, as in the bridge records - except that an end which stops at the kerb of an earlier
        road, short of its paving, runs straight on until it is inside it (negative arc lengths at the
        start), so the two pavings join instead of facing each other across a strip of verge."""
        if p["id"] in self._ribbon_lines:
            return self._ribbon_lines[p["id"]]
        pts = [(float(t[0]), float(t[1])) for t in p["samples"]]
        ext0 = 0.0
        given = p.get("extend") or {}
        # the last stretch to a door (config.PATH_EXTENSIONS): the ribbon simply runs on, and turns into it on a
        # curve where the two meet at an angle (the same curve the splat paints its bed on: terrain.py splat)
        if given.get("start") or given.get("end"):
            own = list(pts)
            pts, joints = strips.extended_line(own, given, step=2.0)
            pts = strips.round_joints(pts, joints, strips.ROAD_JOINT_RADIUS)
            # arc 0 stays at the path's first sample: measured at the first of its samples the curve left alone
            own_arc = np.concatenate([[0.0], np.cumsum(np.hypot(*np.diff(np.asarray(own), axis=0).T))])
            new_arc = np.concatenate([[0.0], np.cumsum(np.hypot(*np.diff(np.asarray(pts), axis=0).T))])
            where = {q: i for i, q in enumerate(own)}
            k = next(i for i, q in enumerate(pts) if q in where)
            ext0 = float(new_arc[k] - own_arc[where[pts[k]]])
        for q in self.earlier_roads(p):
            reach = self.road_reach(q)
            for at_start in (True, False):
                if given.get("start" if at_start else "end"):
                    continue
                (x, y), (bx, by) = (pts[0], pts[min(2, len(pts) - 1)]) if at_start else (pts[-1], pts[max(len(pts) - 3, 0)])
                d = math.hypot(x - bx, y - by) or 1.0
                ux, uy = (x - bx) / d, (y - by) / d                  # outward
                hw = p["width"] / 2.0

                def joined(ext):
                    """Centre and both edges of the end, `ext` further on, are inside q's paving."""
                    cx, cy = x + ux * ext, y + uy * ext
                    return (reach(cx, cy) < -0.3 and reach(cx - uy * hw, cy + ux * hw) < -0.05
                            and reach(cx + uy * hw, cy - ux * hw) < -0.05)

                if reach(x, y) >= 3.0 or joined(0.0):
                    continue
                # (at a sharp angle the far edge enters long after the near one: up to 30 m)
                for ext in np.arange(0.5, 30.01, 0.5):
                    if joined(ext):
                        if at_start:
                            pts.insert(0, (x + ux * ext, y + uy * ext))
                            ext0 = float(ext)
                        else:
                            pts.append((x + ux * ext, y + uy * ext))
                        break
        xs, ys = [t[0] for t in pts], [t[1] for t in pts]
        arc = np.concatenate([[0.0], np.cumsum([math.hypot(xs[i] - xs[i - 1], ys[i] - ys[i - 1])
                                                for i in range(1, len(pts))])]) - ext0
        self._ribbon_lines[p["id"]] = (xs, ys, arc)
        return self._ribbon_lines[p["id"]]

    def road_runs(self, p):
        """The stretches of a paved road that get a ribbon:
        (arc, [(s_start, s_end, start_edges, end_edges, start_kind, end_kind)]).
        A ribbon stops exactly at a bridge's abutments (the deck carries the road there: kind "bridge") and
        just inside the edge of the carriageway of a road laid before it ("road": the main road's ribbon is
        the surface there); a path carried on to a building's own walk ends against that slab ("slab",
        config.PATH_EXTENSIONS); everywhere else it ends on the ground ("ground").
        *_edges = (s_left, s_right) when that end is cut along the other road's edge - each side of the ribbon
        then ends where it meets that edge, so an oblique junction closes without a wedge - else None."""
        hw = p["width"] / 2.0
        xs, ys, arc = self.ribbon_line(p)
        first, total = float(arc[0]), float(arc[-1])
        last = len(xs) - 1

        def point(s_, side):
            x, y = float(np.interp(s_, arc, xs)), float(np.interp(s_, arc, ys))
            i = int(min(max(np.searchsorted(arc, s_), 1), last))
            j0, j1 = max(i - 2, 0), min(i + 1, last)
            tx, ty = xs[j1] - xs[j0], ys[j1] - ys[j0]
            d = math.hypot(tx, ty) or 1.0
            return x - ty / d * hw * side, y + tx / d * hw * side

        cuts = [(b["s0"], b["s1"], None, None, "bridge") for b in self.meta.get("bridges", []) if b["path"] == p["id"]]
        for q in self.earlier_roads(p):
            reach = self.road_reach(q)

            def inside(s_, side):
                return reach(*point(s_, side)) < 0.0

            for end, step in ((first, 1.0), (total, -1.0)):
                if not inside(end, 0.0):
                    continue
                exits = []
                for side in (1.0, -1.0):         # left edge, right edge
                    s_out = end
                    while inside(s_out, side) and abs(s_out - end) < min(80.0, total - first):
                        s_out += step * 0.5
                    lo, hi = s_out - step * 0.5, s_out
                    for _ in range(28):
                        mid = 0.5 * (lo + hi)
                        lo, hi = (mid, hi) if inside(mid, side) else (lo, mid)
                    exits.append(min(max(hi, first), total))
                if step > 0:
                    cuts.append((first, max(exits), None, tuple(exits), "road"))      # the next run starts on these
                else:
                    cuts.append((min(exits), total, tuple(exits), None, "road"))      # the previous run ends on these
        given = p.get("extend") or {}
        runs, s, start_edges, start_kind = [], first, None, "slab" if given.get("start_edge") else "ground"
        for c0, c1, end_edges, next_edges, kind in sorted(cuts, key=lambda c: (c[0], c[1])):
            if c0 - s > 0.5:
                runs.append((s, c0, start_edges, end_edges, start_kind, kind))
            if c1 >= s:
                s, start_edges, start_kind = c1, next_edges, kind
        if total - s > 0.5:
            runs.append((s, total, start_edges, None, start_kind, "slab" if given.get("end_edge") else "ground"))
        return arc, runs

    def ribbon_sections(self, p):
        """Cross-sections of a road's ribbon, per run: [[(s, [(x, y, z, paving) across, left -> right]), ...]].

        The paving is draped: every vertex stands above the highest terrain within 30 cm of it, so the ribbon
        follows the cross-fall of a junction or a pad's apron instead of bridging it. Seven vertices across:
        the two outer ones are the rim - paving coverage 0, and a hair under the ground - so over the outer
        RIBBON_RIM the stone thins out into the verge the terrain paints there and the surface dips into the
        ground while it is still drawn as that ground: the ribbon has no visible edge. The rest is fully
        paved, RIBBON_LIFT up. An end on the ground closes with the same rim; an
        end at a bridge deck or on another road stays paved and level with it. Sections every 2 m plus one
        exactly at each end of a run; a skewed end has each edge where it meets the other road's edge."""
        hw = p["width"] / 2.0
        arc, runs = self.road_runs(p)
        xs, ys, _arc = self.ribbon_line(p)
        last = len(xs) - 1
        inner = max(hw - self.RIBBON_RIM, hw * 0.6) / hw
        across = (-1.0, -inner, -0.5 * inner, 0.0, 0.5 * inner, inner, 1.0)     # left edge (f = -1) -> right edge

        def frame(s_):
            x, y = float(np.interp(s_, arc, xs)), float(np.interp(s_, arc, ys))
            i = int(min(max(np.searchsorted(arc, s_), 1), last))
            j0, j1 = max(i - 2, 0), min(i + 1, last)                  # tangent over a few samples (smooth edges)
            tx, ty = xs[j1] - xs[j0], ys[j1] - ys[j0]
            d = math.hypot(tx, ty) or 1.0
            return x, y, -ty / d, tx / d

        def top(x, y):
            return max(self.ground(x + dx, y + dy) for dx, dy in
                       ((0.0, 0.0), (0.3, 0.0), (-0.3, 0.0), (0.0, 0.3), (0.0, -0.3)))

        def section(s_, edges=None, end="run", line=None):
            if line is not None:
                # across a built edge: the paving meets the slab square, whatever angle the road arrives at
                x, y, nx, ny = frame(s_)
                (ax, ay), (bx, by) = line
                mx, my = (ax + bx) / 2.0, (ay + by) / 2.0
                d = math.hypot(bx - ax, by - ay) or 1.0
                ex, ey = (bx - ax) / d, (by - ay) / d
                if ex * nx + ey * ny < 0:
                    ex, ey = -ex, -ey                                 # towards the road's left
                left, right = (mx + ex * hw, my + ey * hw), (mx - ex * hw, my - ey * hw)
            elif edges is None:
                x, y, nx, ny = frame(s_)
                left, right = (x + nx * hw, y + ny * hw), (x - nx * hw, y - ny * hw)
            else:
                xl, yl, nxl, nyl = frame(edges[0])
                xr, yr, nxr, nyr = frame(edges[1])
                left, right = (xl + nxl * hw, yl + nyl * hw), (xr - nxr * hw, yr - nyr * hw)
            row = []
            for c, f in enumerate(across):
                t = (f + 1.0) / 2.0
                x, y = left[0] + (right[0] - left[0]) * t, left[1] + (right[1] - left[1]) * t
                # on the ground an end is all rim; at a bridge or a slab the paving meets it over its full width
                rim = end == "ground" or (c in (0, len(across) - 1) and end not in ("bridge", "slab"))
                z = self.ground(x, y) + self.RIBBON_RIM_LIFT if rim else top(x, y) + self.RIBBON_LIFT
                row.append((x, y, z, 0.0 if rim else 1.0))
            return row

        def edge_error(ra, rb):
            """How far the two outer edges between sections ra and rb leave the ground they should lie in."""
            worst = 0.0
            for c in (0, len(across) - 1):
                if ra[c][3] >= 1.0 or rb[c][3] >= 1.0:
                    continue
                for t in (0.25, 0.5, 0.75):
                    x, y, z = (ra[c][k] + (rb[c][k] - ra[c][k]) * t for k in range(3))
                    worst = max(worst, abs(z - self.ground(x, y) - self.RIBBON_RIM_LIFT))
            return worst

        out = []
        for s0, s1, e0, e1, k0, k1 in runs:
            n = max(1, int(math.ceil((s1 - s0) / 2.0)))
            stations = [s0 + (s1 - s0) * k / n for k in range(n + 1)]
            # an end on the ground: the rim closes round it (one more section just inside)
            if k0 == "ground" and s1 - s0 > 2.0 * self.RIBBON_RIM + 1.0:
                stations.insert(1, s0 + self.RIBBON_RIM + 0.15)
            if k1 == "ground" and s1 - s0 > 2.0 * self.RIBBON_RIM + 1.0:
                stations.insert(len(stations) - 1, s1 - self.RIBBON_RIM - 0.15)
            run = [(s_, section(s_)) for s_ in stations]
            given = p.get("extend") or {}
            run[0] = (s0, section(s0, e0, end=k0, line=given.get("start_edge") if k0 == "slab" else None))
            run[-1] = (s1, section(s1, e1, end=k1, line=given.get("end_edge") if k1 == "slab" else None))
            # the edge has to follow the ground between two sections as well (it lies 1.5 cm under it): where
            # the ground bends away from the straight edge - a crease of the terrain mesh, the foot of a pad's
            # apron - more sections go in
            for _ in range(3):
                fine, changed = [run[0]], False
                for (sa, ra), (sb, rb) in zip(run, run[1:]):
                    if sb - sa > 0.6 and edge_error(ra, rb) > 0.007:
                        fine.append((0.5 * (sa + sb), section(0.5 * (sa + sb))))
                        changed = True
                    fine.append((sb, rb))
                run = fine
                if not changed:
                    break
            out.append(run)
        return out

    def road_ribbon(self, p):
        """Paving of one road: the draped strip of ribbon_sections in the road material (palette kind "road":
        the terrain's surface + its Paving layer by vertex colour), with skirts down into the ground along
        both edges and across every end (drawn as ground: coverage 0)."""
        from .geo import MeshBuilder
        mb = MeshBuilder(f"Road_{p['id']}")
        sk = self.RIBBON_SKIRT
        mat = "M_RoadPaving"

        def down(q):
            return (q[0], q[1], q[2] - sk)

        sections = self.ribbon_sections(p)
        self.ribbons[p["id"]] = sections
        for run in sections:
            rows = [row for _s, row in run]
            for r0, r1 in zip(rows, rows[1:]):
                for c in range(len(r0) - 1):
                    # left -> right across, so (right0, right1, left1, left0) faces up
                    quad = (r0[c + 1], r1[c + 1], r1[c], r0[c])
                    mb.cquad([q[:3] for q in quad], [q[3] for q in quad], mat, smooth=True)
                mb.cquad((down(r1[0]), down(r0[0]), r0[0][:3], r1[0][:3]), (0.0,) * 4, mat)            # left skirt
                mb.cquad((down(r0[-1]), down(r1[-1]), r1[-1][:3], r0[-1][:3]), (0.0,) * 4, mat)        # right skirt
            for row, flip in ((rows[0], False), (rows[-1], True)):                                     # end faces
                for c in range(len(row) - 1):
                    a_, b_ = row[c], row[c + 1]
                    cols = (0.0, 0.0, b_[3], a_[3])
                    if flip:
                        mb.cquad((down(b_), down(a_), a_[:3], b_[:3]), (0.0, 0.0, a_[3], b_[3]), mat)
                    else:
                        mb.cquad((down(a_), down(b_), b_[:3], a_[:3]), cols, mat)
        return mb

    # ------------------------------------------------------------------ bridges
    def place_bridges(self, export=True):
        """One bridge per path / river crossing found by the terrain stage (terrain_info.json "bridges"):
        stone arches under the paved roads (and the forest path at Millbrook), timber trestles on the trails.
        World-space meshes in Meshes/Roads; the deck runs straight from bank to bank on the road's grade."""
        try:
            from .assets import bridges as BR
        except ModuleNotFoundError:
            self.log("  (assets/bridges.py not present: no bridges)")
            return
        from .geo import MeshBuilder
        names = {}
        for b in self.meta.get("bridges", []):
            (ax, ay, az), (bx, by, bz) = b["a"], b["b"]
            run = math.hypot(bx - ax, by - ay)
            length = math.hypot(run, bz - az)
            yaw = math.degrees(math.atan2(by - ay, bx - ax))
            pitch = -math.degrees(math.atan2(bz - az, run))        # MeshBuilder.at: +rot_y tips +X down
            stone = b["kind"] == "stone"
            # flush with the road ribbon (which lies RIBBON_LIFT above the ground) / with the trodden path
            lift = self.RIBBON_LIFT if b["surface"] == "paved" else 0.03
            mid = ((ax + bx) / 2, (ay + by) / 2, (az + bz) / 2 + lift)
            drop = mid[2] - b["bed"]
            width = b["width"] if stone else max(2.6, b["width"] - 1.2)
            base = "Bridge_" + "".join(part.capitalize() for part in b["path"].split("_"))
            names[base] = names.get(base, 0) + 1
            name = base if names[base] == 1 else f"{base}{names[base]}"
            mb, nc = MeshBuilder(name), MeshBuilder(name + "_NoCol")
            with mb.at(mid, rot=yaw, rot_y=pitch), nc.at(mid, rot=yaw, rot_y=pitch):
                info = (BR.stone_arch if stone else BR.wood_trestle)(mb, length, width, drop, b["half_water"],
                                                                     nocol=nc)
            for m, collision in ((mb, "complex"), (nc, "none")):
                if not m.verts:
                    continue
                if export:
                    self.export_mesh(m, m.name, "Roads", collision, nanite=False)
                self.static.append(dict(mesh=f"SM_{m.name}", folder="Roads", loc=[0, 0, 0], yaw=0.0,
                                        collision=collision, group="bridges", label=m.name))
            self.road_mbs.append(mb)
            self.bridge_info.append(dict(name=name, rec=b, mb=mb, nc=nc, mid=mid, yaw=yaw, pitch=pitch,
                                         length=length, width=width, lift=lift, drop=drop))
            cy_, sy_ = math.cos(math.radians(yaw)), math.sin(math.radians(yaw))
            cp, sp_ = math.cos(math.radians(pitch)), math.sin(math.radians(pitch))

            def world(q):
                x, y, z = q
                x, z = x * cp + z * sp_, -x * sp_ + z * cp          # pitch about Y, then yaw about Z
                return (mid[0] + x * cy_ - y * sy_, mid[1] + x * sy_ + y * cy_, mid[2] + z)

            for q in (info or {}).get("lamps", []):
                self.add_light(world(q), dict(color=[1.0, 0.72, 0.42], intensity=900.0, radius=9.0, night_only=True))
            k = max(2, int(length / 4.0))
            for i in range(k + 1):
                q = world((-length / 2 + length * i / k, 0.0, 0.0))
                self.clearings.append((q[0], q[1], width / 2 + 2.5))
            self.log(f"  bridge {name:26s} {b['kind']:5s} {length:5.1f} m long, {width:.1f} m wide, deck "
                     f"{mid[2] - b['water']:.1f} m over the water")

    # ------------------------------------------------------------------ life: waterside, roadside, sea, sky
    def place_life(self, export=True):
        """The dressing that makes the island lived-in rather than built: reeds, boulders and mist along the
        rivers, lily pads on the pond, benches, planters and lanterns along the roads, guard fences on the
        embankments, picnic spots on the banks, buoys and fishing boats at sea, birds in the air, fireflies."""
        rng = random.Random(C.SEED + 7)
        counts = {}

        def put(asset, x, y, z, yaw, scale):
            if asset != "SM_GrassClump_A":          # reeds may stand in the shallows
                z = self.settle(asset, x, y, z, yaw, scale)
            self.add_instance(asset, x, y, z, yaw, scale)
            counts[asset] = counts.get(asset, 0) + 1

        def floater(asset, x, y, z=0.0, yaw=0.0, scale=1.0, amplitude=8.0):
            self.floating.append(dict(mesh=asset, folder="Props", loc=ue_loc((x, y, z)), yaw=ue_yaw(yaw), scale=scale,
                                      amplitude=amplitude, period=4.0 + rng.random() * 2, sway=2.0))
            counts[asset] = counts.get(asset, 0) + 1
            if asset in P.PROP_LIGHTS:
                L = P.PROP_LIGHTS[asset]
                self.add_light((x, y, z + L["offset"][2] * scale), L)

        def birds(x, y, z, radius, height, count, kind):
            self.specials.append(dict(kind="birds", loc=ue_loc((x, y, z)), yaw=0.0, group="life",
                                      props=dict(radius=radius * 100.0, height=height * 100.0, count=count, kind=kind)))

        def open_ground(x, y, r=1.5, slope=14.0, verge=False):
            """Free, fairly level, dry ground outside the pads; verge = beside a road (the road's own
            occupancy mask reaches a metre or two past its edge, so it is not consulted there)."""
            return ((verge or self.occ(x, y) < 0.15) and self.slope_at(x, y, 1.5) < slope
                    and waterways.clearance(x, y) > r and self.ground(x, y) > 1.5
                    and self.in_any_pad(x, y, 3.0) is None)

        # ---------------- rivers: reeds on the banks, boulders in the rapids, mist + sound at the drops
        lilies = None
        from .geo import MeshBuilder
        for rv in waterways.RIVERS.values():
            n = len(rv.arc)
            slope = np.clip(-np.gradient(rv.level, rv.arc), 0.0, None)
            last_sound = last_fire = -1e9
            drop_base = -1e9
            for i in range(2, n - 2):
                (x, y), (tx, ty), z, half = rv.at(rv.arc[i])
                nx, ny = -ty, tx
                pond = half >= C.POND_MIN_HALF_WIDTH
                on_bridge = any(math.hypot(x - b["center"][0], y - b["center"][1]) < 9.0 for b in self.meta["bridges"])
                if not on_bridge:
                    for side in (-1, 1):                       # reeds / tall grass where the bank is low
                        if rng.random() < (0.5 if not pond else 0.8):
                            d = half + rng.uniform(-0.5, 1.3)
                            px, py = x + nx * d * side + tx * rng.uniform(-1, 1), y + ny * d * side + ty * rng.uniform(-1, 1)
                            g = self.ground(px, py)
                            if z - 0.5 < g < z + 0.9:
                                put("SM_GrassClump_A", px, py, g - 0.05, rng.uniform(0, 360), rng.uniform(1.3, 2.3))
                        if rng.random() < 0.06:
                            d = half + rng.uniform(1.5, 4.0)
                            px, py = x + nx * d * side, y + ny * d * side
                            g = self.ground(px, py)
                            if g < z + 2.0 and open_ground(px, py, 0.8, 30.0):
                                put(rng.choice(["SM_FlowerBush_Yellow", "SM_FlowerBush_White", "SM_FlowerBush_Blue"]),
                                    px, py, g - 0.1, rng.uniform(0, 360), rng.uniform(0.7, 1.2))
                    if slope[i] > 0.05 and rng.random() < 0.55:       # boulders breaking the water in the rapids
                        d = rng.uniform(-0.75, 0.75) * half
                        px, py = x + nx * d, y + ny * d
                        put(rng.choice(["SM_Rock_B", "SM_Rock_D"]), px, py, self.ground(px, py) - 0.25,
                            rng.uniform(0, 360), rng.uniform(0.45, 0.95))
                    elif not pond and rng.random() < 0.03:            # the odd stone in the stream
                        d = rng.uniform(-0.7, 0.7) * half
                        px, py = x + nx * d, y + ny * d
                        put("SM_Rock_B", px, py, self.ground(px, py) - 0.3, rng.uniform(0, 360), rng.uniform(0.4, 0.8))
                # the foot of a drop: mist and the sound of falling water
                if slope[i] < 0.04 <= slope[i - 1] and rv.arc[i] - drop_base > 25.0:
                    j0 = max(0, i - 15)
                    fall = float(rv.level[j0] - rv.level[i])
                    if fall > 1.2:
                        drop_base = rv.arc[i]
                        self.emitters.append(dict(kind="mist", loc=ue_loc((x, y, z + 0.6)),
                                                  scale=round(min(0.9 + fall * 0.22, 2.6), 2), rate=1.1))
                        self.audio.append(dict(sound="A_Waterfall", loc=ue_loc((x, y, z + 1.0)),
                                               radius=round(min(40.0 + fall * 9.0, 110.0), 1) * 100.0,
                                               volume=round(min(0.35 + fall * 0.06, 0.8), 2)))
                        last_sound = rv.arc[i]
                if rv.arc[i] - last_sound > 150.0 and slope[i] > 0.004:     # the stream itself, quietly
                    self.audio.append(dict(sound="A_Waterfall", loc=ue_loc((x, y, z + 0.5)), radius=3200.0, volume=0.22))
                    last_sound = rv.arc[i]
                if rv.arc[i] - last_fire > 110.0 and not on_bridge:
                    side = rng.choice((-1, 1))
                    px, py = x + nx * (half + 2.5) * side, y + ny * (half + 2.5) * side
                    self.emitters.append(dict(kind="fireflies", scale=1.6, rate=1.0,       # (a bank may be high)
                                              loc=ue_loc((px, py, max(z, self.ground(px, py)) + 1.2))))
                    last_fire = rv.arc[i]
                if pond and rng.random() < 0.9:                    # lily pads on still water
                    lilies = lilies or MeshBuilder("Waterside_Lilies_NoCol")
                    for _ in range(3):
                        a, rr = rng.uniform(0, 2 * math.pi), half * math.sqrt(rng.uniform(0.25, 0.9))
                        px, py = x + math.cos(a) * rr, y + math.sin(a) * rr
                        lvl = waterways.water_level(px, py)
                        if lvl is None or abs(lvl - z) > 0.05 or waterways.clearance(px, py) > -1.5:
                            continue
                        r = rng.uniform(0.35, 0.8)
                        a0 = rng.uniform(0, 2 * math.pi)       # a pad is a disc with a notch
                        lilies.poly([(px, py, z + 0.03)] + [(px + math.cos(a0 + 5.6 * t / 8) * r,
                                                             py + math.sin(a0 + 5.6 * t / 8) * r, z + 0.03)
                                                            for t in range(9)], "M_LeavesBush")
                        if rng.random() < 0.22:
                            lilies.sphere((px, py, z + 0.1), 0.11, rng.choice(["M_FlowerWhite", "M_FlowerRed"]),
                                          seg=6, rings=4)
            # picnic spots on a level bank
            for frac in (0.22, 0.47, 0.63, 0.9):
                (x, y), (tx, ty), z, half = rv.at(rv.length * frac)
                for side in (1, -1):
                    done = False
                    for d in (half + 7.0, half + 10.0, half + 14.0):
                        px, py = x - ty * d * side, y + tx * d * side
                        if open_ground(px, py, 3.0, 8.0) and self.ground(px, py) < z + 3.5:
                            yaw = math.degrees(math.atan2(ty, tx))
                            g = self.ground(px, py)
                            put("SM_PicnicTable", px, py, g, yaw, 1.0)
                            bx, by = px + tx * 3.2, py + ty * 3.2
                            put("SM_TrashBin", bx, by, self.ground(bx, by), yaw, 1.0)
                            self.clearings.append((px, py, 4.5))
                            done = True
                            break
                    if done:
                        break
        if lilies is not None and lilies.verts:
            if export:
                self.export_mesh(lilies, lilies.name, "Water", "none", nanite=False)
            self.static.append(dict(mesh=f"SM_{lilies.name}", folder="Water", loc=[0, 0, 0], yaw=0.0,
                                    collision="none", group="waterside", label=lilies.name))

        # ---------------- roads: benches and planters, lanterns on the trails, guard fences on embankments
        for p in self.meta["paths"]:
            if p["id"] in ("breakwater", "volcano_trail"):
                continue
            samples = p["samples"]
            hw = p["width"] / 2.0
            arc = np.concatenate([[0.0], np.cumsum([math.hypot(samples[i][0] - samples[i - 1][0],
                                                               samples[i][1] - samples[i - 1][1])
                                                    for i in range(1, len(samples))])])
            paved = p["surface"] == "paved"

            def frame(s):
                i = int(min(max(np.searchsorted(arc, s), 1), len(samples) - 1))
                (ax, ay, az), (bx, by, bz) = samples[i - 1], samples[i]
                d = math.hypot(bx - ax, by - ay) or 1.0
                return (bx, by, bz), ((bx - ax) / d, (by - ay) / d)

            spacing = 130.0 if paved else 95.0
            s, side = spacing * 0.6, 1
            while s < arc[-1] - 20.0:
                (x, y, z), (tx, ty) = frame(s)
                off = hw + (2.3 if paved else 1.5)
                px, py = x - ty * off * side, y + tx * off * side
                g = self.ground(px, py)
                if open_ground(px, py, 3.0, 10.0, verge=True) and abs(g - z) < 0.8 \
                        and not self.on_bridge(p["id"], s, 8.0):
                    face = math.degrees(math.atan2(-tx * side, ty * side)) + 90.0    # back to the verge
                    if paved:
                        put("SM_Bench", px, py, g, face, 1.0)
                        qx, qy = px + tx * 2.4, py + ty * 2.4
                        if open_ground(qx, qy, 3.0, 12.0, verge=True):
                            put("SM_Planter", qx, qy, self.ground(qx, qy), face, 1.0)
                        if rng.random() < 0.35:
                            qx, qy = px - tx * 2.2, py - ty * 2.2
                            if open_ground(qx, qy, 3.0, 12.0, verge=True):
                                put("SM_TrashBin", qx, qy, self.ground(qx, qy), face, 1.0)
                    else:
                        put("SM_StoneLantern", px, py, g - 0.03, face, 1.0)
                        L = P.PROP_LIGHTS["SM_StoneLantern"]
                        self.add_light((px, py, g + L["offset"][2]), L)
                    self.clearings.append((px, py, 2.5))
                side = -side
                s += spacing
            # guard fence where the verge falls away (embankments, the approach ramps of the bridges)
            for side in (1, -1):
                s = 4.0
                while s < arc[-1] - 4.0:
                    (x, y, z), (tx, ty) = frame(s)
                    ex, ey = x - ty * (hw + 0.8) * side, y + tx * (hw + 0.8) * side
                    fx, fy = x - ty * (hw + 4.5) * side, y + tx * (hw + 4.5) * side
                    if (z - self.ground(fx, fy) > 1.6 and self.in_any_pad(ex, ey, 2.0) is None
                            and not self.on_bridge(p["id"], s, 0.5) and self.ground(ex, ey) > 1.0
                            and waterways.clearance(ex, ey) > 0.5):
                        put("SM_Fence_Wood", ex, ey, self.ground(ex, ey), math.degrees(math.atan2(ty, tx)), 1.0)
                    s += 4.0

        # ---------------- the sea: swim-zone buoys off the beach, channel markers, fishing boats
        for (bx, by) in C.BEACH_SEGMENT:
            ln = math.hypot(bx, by) or 1.0
            ux, uy = bx / ln, by / ln
            for k in range(1, 60):
                x, y = bx + ux * k * 4.0, by + uy * k * 4.0
                if self.ground(x, y) < -2.6:
                    floater("SM_Buoy", x, y, 0.0, rng.uniform(0, 360))
                    break
        hx0, hx1, hy0, hy1 = C.HARBOR_BASIN
        for x, y in ((-40.0, hy0 - 30.0), (150.0, hy0 - 30.0), (-40.0, hy0 - 110.0), (150.0, hy0 - 110.0)):
            if self.ground(x, y) < -3.0:
                floater("SM_Buoy", x, y, 0.0, rng.uniform(0, 360))
        for x, y, yaw in ((1290.0, -700.0, 40.0), (-1400.0, -420.0, 200.0), (120.0, 1400.0, 80.0), (760.0, -1090.0, -20.0)):
            if self.ground(x, y) < -6.0:
                floater("SM_FishingBoat", x, y, 0.0, yaw, amplitude=10.0)

        # ---------------- the air: gulls over the coast, songbirds inland
        hy = C.LOCATIONS["harbor"]["pos"]
        birds(hy[0], hy[1] - 60.0, 14.0, 190.0, 34.0, 14, "gull")
        lx, ly = C.LOCATIONS["lighthouse"]["pos"]
        birds(lx, ly, 22.0, 70.0, 22.0, 8, "gull")
        bx, by = C.LOCATIONS["beach"]["pos"]
        birds(bx + 40.0, by, 10.0, 170.0, 28.0, 10, "gull")
        sx, sy = C.SEA_STACKS[0][:2]
        birds(sx, sy, 30.0, 150.0, 40.0, 12, "gull")
        birds(C.LAKE_CENTER[0], C.LAKE_CENTER[1], C.LAKE_LEVEL + 10.0, 160.0, 26.0, 9, "songbird")
        fx, fy = C.LOCATIONS["forest"]["pos"]
        fx, fy = fx - 40.0, fy - 200.0       # over its level half: the slope of the volcano rises into a flock further up
        birds(fx, fy, self.ground(fx, fy) + 24.0, 150.0, 24.0, 12, "songbird")
        px, py = C.LOCATIONS["plaza"]["pos"]
        birds(px, py, self.info["pads"]["plaza"] + 14.0, 90.0, 18.0, 7, "songbird")
        # fireflies on the lake shore
        a0 = math.radians(C.LAKE_ROT)
        for k in range(8):
            th = 2 * math.pi * k / 8 + 0.3
            lx_, ly_ = math.cos(th) * C.LAKE_RADII[0] * 1.06, math.sin(th) * C.LAKE_RADII[1] * 1.06
            x = C.LAKE_CENTER[0] + lx_ * math.cos(a0) - ly_ * math.sin(a0)
            y = C.LAKE_CENTER[1] + lx_ * math.sin(a0) + ly_ * math.cos(a0)
            if self.ground(x, y) > C.LAKE_LEVEL - 0.2:
                self.emitters.append(dict(kind="fireflies", loc=ue_loc((x, y, self.ground(x, y) + 1.2)), scale=1.8, rate=1.0))
        self.log("  life: " + ", ".join(f"{k.replace('SM_', '')}={v}" for k, v in sorted(counts.items())))

    # ------------------------------------------------------------------ vegetation scatter
    # tree -> how far its crown may reach into another one (0 = crowns just touch, 1 = a trunk may stand at the
    # edge of the other's crown); every tree's trunk and crown are also kept out of the buildings
    TREES = {"SM_BroadTree_A": 0.5, "SM_BroadTree_B": 0.5, "SM_BroadTree_C": 0.45, "SM_PineTree_A": 0.6,
             "SM_PalmTree_A": 0.55, "SM_PalmTree_B": 0.55, "SM_DeadTree_A": 0.4}
    # (fraction of the slope an instance leans by, at most degrees): rocks and logs are bedded into the slope,
    # small plants lean a little with it, trees and stumps grow upright
    LEAN = {"SM_Rock_A": (0.75, 32.0), "SM_Rock_B": (0.9, 30.0), "SM_Rock_C": (0.6, 25.0), "SM_Rock_D": (0.8, 30.0),
            "SM_CliffRock_A": (0.5, 20.0), "SM_VolcanicRock_A": (0.6, 25.0), "SM_Driftwood_A": (0.9, 25.0),
            "SM_Pebbles_A": (1.0, 30.0), "SM_GrassClump_A": (0.35, 12.0), "SM_Fern_A": (0.35, 12.0),
            "SM_Bush_A": (0.25, 10.0), "SM_Bush_B": (0.25, 10.0), "SM_FlowerBush_Red": (0.3, 10.0),
            "SM_FlowerBush_Yellow": (0.3, 10.0), "SM_FlowerBush_Blue": (0.3, 10.0), "SM_FlowerBush_White": (0.3, 10.0)}
    BOULDERS = ("SM_Rock_A", "SM_Rock_B", "SM_Rock_C", "SM_Rock_D", "SM_CliffRock_A", "SM_VolcanicRock_A",
                "SM_Stump_A", "SM_Driftwood_A")

    def footprint(self, name):
        fps = self.__dict__.setdefault("_footprints", {})
        if name not in fps:
            # how much of the mesh, from the bottom, must rest on the ground: rocks and logs their lowest fifth
            # (a bulge may overhang a slope, the base may not); trees, plants and furniture only what touches
            # the ground (a crown, an arching frond or a bench seat stands over the dip below it)
            if name in self.BOULDERS:
                reach = 0.2
            elif name in self.TREES:
                reach = 0.04          # the trunk and its root flare, not the low boughs of a pine
            else:
                reach = 0.08          # plants: where the stems leave the ground; furniture: its feet
            fps[name] = groundfit.measure(name, P, reach=reach)
        return fps[name]

    def settle(self, asset, x, y, z, yaw, scale=1.0):
        """z, or lower if needed so no foot of the prop stands above the terrain under it (a bench on a
        sloping verge, a fence along an embankment, a boulder on a river bed)."""
        zs, _b, _s, _m, _o = groundfit.seat(self.hf, [x], [y], [yaw], [scale], self.footprint(asset), gap=0.02)
        return min(float(z), float(zs[0]))

    def crown_clear(self, x, y, z, s, fp):
        """True when a tree's trunk and crown keep clear of every location's walls, roofs and fixtures."""
        from mathutils import Vector
        h = fp.h * s
        probes = ((Vector((x, y, z + 1.2)), fp.trunk * s + 0.25), (Vector((x, y, z + 2.6)), fp.trunk * s + 0.25),
                  (Vector((x, y, z + 0.68 * h)), 0.7 * fp.crown * s))
        for sp in self.spaces:
            for q, r in probes:
                if not sp.near(q, r):
                    continue
                loc, _n, _i, _d = sp.bvh.find_nearest(sp.to_local(q), r)
                if loc is not None:
                    return False
        return True

    def scatter(self):
        """Forest, groves, meadow trees, palms, undergrowth, grass, flowers, rocks and logs.

        Every candidate is seated on the terrain triangles under its whole footprint (groundfit.seat: the
        downhill edge touches, nothing hovers), skipped where it would vanish into a bank or straddle a step,
        and kept clear of the trunks, crowns and boulders already standing (groundfit.Spacing) - those the
        locations, the roadside and the waterside planted included - and of the buildings' walls and roofs.
        Density follows smooth noise fields, so grass grows in swathes, flowers in drifts of one colour, the
        forest in stands of one species with younger trees and saplings along its edge."""
        rng = np.random.default_rng(C.SEED + 100)
        clear = np.array(self.clearings, dtype=np.float64) if self.clearings else np.zeros((0, 3))
        space = groundfit.Spacing()
        counts, skipped = {}, {}
        feet = []                 # (x, y, trunk radius) of every scattered tree, for the undergrowth round them

        def jitter_grid(cell, extent=1450.0):
            n = int(2 * extent / cell)
            gx, gy = np.meshgrid(np.arange(n), np.arange(n))
            x = -extent + (gx.ravel() + rng.random(gx.size)) * cell
            y = -extent + (gy.ravel() + rng.random(gy.size)) * cell
            o = rng.permutation(x.size)          # no row-by-row bias in who claims the ground first
            return x[o], y[o]

        def free(x, y, radius):
            # by x, so that each of the thousands of clearings only looks at the strip of candidates it can reach
            order = np.argsort(x)
            sx, sy, good = x[order], y[order], np.ones(x.shape, bool)
            reach = clear[:, 2] + radius
            first = np.searchsorted(sx, clear[:, 0] - reach - 1e-6)
            last = np.searchsorted(sx, clear[:, 0] + reach + 1e-6, side="right")
            for (cx, cy, _r), rr, i, j in zip(clear, reach, first.tolist(), last.tolist()):
                px, py = sx[i:j], sy[i:j]
                m = np.flatnonzero((np.abs(px - cx) < rr) & (np.abs(py - cy) < rr))
                if m.size:
                    good[i + m] &= np.hypot(px[m] - cx, py[m] - cy) > rr
            ok = np.empty(x.shape, bool)
            ok[order] = good
            return ok

        def dry(x, y, r):
            """Off the rivers, ponds and the lake (with their banks) and above the sea."""
            return (waterways.clearances(x, y) > r) & (self.hf(x, y) > 0.6)

        # what already stands outside the scatter: the locations' trees, the waterside rocks, benches, lamps
        for (asset, p, _yaw, sc, _loc) in self.inst_all:
            if asset in self.TREES:
                fp = self.footprint(asset)
                space.add(p[0], p[1], fp.trunk * sc + 0.3, fp.crown * sc)
            elif asset in self.BOULDERS:
                space.add(p[0], p[1], self.footprint(asset).base * sc * 0.8)
            elif asset not in P.FLOATING_PROPS and _loc is None:
                space.add(p[0], p[1], 0.6 * sc)

        def plant(asset, x, y, s, gap=0.03, sink=0.0, max_buried=None, max_step=0.9, interlock=None,
                  spaced=True, register=True, refit=False):
            """Seat and place candidates; returns the mask of the ones placed.

            max_buried: for a boulder, 1 - the share of its height that must stand out of the ground; for a tree,
            the share of it that may lie below the highest ground under it (plants: any - their uphill leaves
            may touch the slope, what matters is their foot). max_step: the step its foot may span, m per unit
            scale. spaced: keep its trunk / crown / base clear of everything placed so far (else only of the
            trunks and boulders); register: enter it so later candidates keep clear of it. refit: try a boulder
            too big for its slope smaller. The lean comes from LEAN."""
            tilt, max_tilt = self.LEAN.get(asset, (0.0, 0.0))
            if max_buried is None:
                max_buried = 1.0 if asset in self.LEAN and asset not in self.BOULDERS else 0.35
            x, y, s = np.asarray(x, float), np.asarray(y, float), np.broadcast_to(np.asarray(s, float), np.shape(x)).copy()
            fp = self.footprint(asset)
            yaw = rng.uniform(0, 360, x.shape)
            z, buried, step, M, out = groundfit.seat(self.hf, x, y, yaw, s, fp, gap, sink, tilt, max_tilt)
            if asset in self.BOULDERS:
                # a boulder may be bedded deep into a bank or a cliff face as long as it still stands out of it
                buried = np.where(out >= 1.0 - max_buried, 0.0, 1.0 + buried)
            if refit:                     # a boulder too big for its slope: try it smaller before giving up
                bad = buried > max_buried
                if bad.any():
                    s[bad] *= 0.6
                    z2, b2, st2, M2, o2 = groundfit.seat(self.hf, x[bad], y[bad], yaw[bad], s[bad], fp, gap, sink,
                                                         tilt, max_tilt)
                    if asset in self.BOULDERS:
                        b2 = np.where(o2 >= 1.0 - max_buried, 0.0, 1.0 + b2)
                    z[bad], buried[bad], step[bad], M[bad] = z2, b2, st2, M2
            ok = (buried <= max_buried) & (step <= max_step * np.maximum(s, 0.5))
            tree = asset in self.TREES
            hard = fp.trunk * s + 0.3 if tree else fp.base * s * 0.8
            crown = fp.crown * s if tree else np.zeros(x.shape)
            lock = self.TREES.get(asset, 0.5) if interlock is None else interlock
            if not spaced:
                ok &= space.hard_clear(x, y, np.maximum(fp.base * s * 0.6, 0.15))
            placed = np.zeros(x.shape, bool)
            for i in np.flatnonzero(ok):
                if spaced and not space.ok(x[i], y[i], hard[i], crown[i], lock):
                    continue
                if tree and not self.crown_clear(x[i], y[i], z[i], s[i], fp):
                    continue
                if register:
                    space.add(x[i], y[i], hard[i], crown[i])
                self.add_instance(asset, x[i], y[i], z[i], yaw[i], s[i], M[i] if tilt > 0 else None)
                placed[i] = True
                if tree:
                    feet.append((x[i], y[i], fp.trunk * s[i]))
            counts[asset] = counts.get(asset, 0) + int(placed.sum())
            skipped[asset] = skipped.get(asset, 0) + int(len(x) - placed.sum())
            return placed

        vx, vy = C.VOLCANO_CENTER
        stands = groundfit.value_noise(rng, 18.0, ((1.0, 1.0), (0.4, 0.5)))        # species stands ~100 m
        swathe = groundfit.value_noise(rng, 6.0, ((1.0, 1.0), (0.35, 0.6)))        # grass swathes ~30 m
        drifts = groundfit.value_noise(rng, 4.0, ((1.0, 1.0),))                     # flower drifts ~20 m
        moist = waterways.clearances

        # ---------------- forest: stands of one species, big trees inside, younger ones along the edge
        x, y = jitter_grid(7.5)
        dens = self.ff(x, y)
        keep = rng.random(x.size) < dens * 0.95
        x, y = x[keep], y[keep]
        h = self.hf(x, y)
        ok = (self.occ(x, y) < 0.2) & (h > 2.0) & (self.sf(x, y) < 40) & free(x, y, 4.0)
        x, y, h = x[ok], y[ok], h[ok]
        ok = dry(x, y, 2.0)
        x, y, h = x[ok], y[ok], h[ok]
        din, dens, st = self.din(x, y), self.ff(x, y), stands(x, y)
        rv = np.hypot(x - vx, y - vy)
        r = rng.random(x.size)
        age = np.clip(0.7 + 0.55 * dens ** 0.6 + rng.normal(0, 0.1, x.size), 0.65, 1.35)  # edge trees smaller
        coastal = (din < 90) & (h < 18)
        high = (h > 95) | (rv < 380)
        palm = coastal & (r < 0.75)
        pine = ~palm & (high | ((st < 0.22) & (r < 0.7)) | (r < 0.04))
        ash_b = ~palm & ~pine & (st > 0.55 + 0.15 * r)         # dark-leaved stands where the noise runs high
        birch = ~palm & ~pine & ~ash_b & (dens < 0.45) & (r < 0.18)
        ash_a = ~palm & ~pine & ~ash_b & ~birch
        # the big ones first, so the younger trees fill the gaps between them rather than the other way round
        for sel, asset, s_lo, s_hi in ((ash_b, "SM_BroadTree_B", 0.85, 1.2), (ash_a, "SM_BroadTree_A", 0.85, 1.25),
                                       (pine, "SM_PineTree_A", 0.8, 1.25)):
            o = np.flatnonzero(sel)[np.argsort(-age[sel])]
            plant(asset, x[o], y[o], age[o] * rng.uniform(s_lo, s_hi, o.size), max_step=0.9 if asset != "SM_PineTree_A" else 1.2)
        o = np.flatnonzero(palm)
        half = r[o] < 0.4 * 0.75
        plant("SM_PalmTree_A", x[o[half]], y[o[half]], rng.uniform(0.85, 1.2, half.sum()))
        plant("SM_PalmTree_B", x[o[~half]], y[o[~half]], rng.uniform(0.85, 1.25, (~half).sum()))
        o = np.flatnonzero(birch)
        plant("SM_BroadTree_C", x[o], y[o], rng.uniform(0.9, 1.4, o.size))

        # ---------------- coastal palms on beaches / harbor edges, often leaning together in twos and threes
        x, y = jitter_grid(16.0)
        h = self.hf(x, y)
        din = self.din(x, y)
        ok = (din > 8) & (din < 75) & (h > 1.3) & (h < 12) & (self.sf(x, y) < 18) & (self.occ(x, y) < 0.2)
        ok &= rng.random(x.size) < 0.45
        ok &= free(x, y, 4.0)
        x, y = x[ok], y[ok]
        n2 = rng.random(x.size) < 0.35                      # a companion palm 3-6 m off
        a = rng.uniform(0, 2 * math.pi, n2.sum())
        d = rng.uniform(3.0, 6.0, n2.sum())
        cx, cy = x[n2] + np.cos(a) * d, y[n2] + np.sin(a) * d
        ok = dry(cx, cy, 2.0) & (self.occ(cx, cy) < 0.2) & free(cx, cy, 4.0)
        plant("SM_PalmTree_A", x, y, rng.uniform(0.8, 1.25, x.size))
        plant("SM_PalmTree_B", cx[ok], cy[ok], rng.uniform(0.8, 1.15, ok.sum()), interlock=0.75)

        # ---------------- meadow trees: solitary trees and small groves, a few bushes round their feet
        x, y = jitter_grid(28.0)
        h = self.hf(x, y)
        ok = (self.ff(x, y) < 0.25) & (h > 6) & (h < 120) & (self.sf(x, y) < 22) & (self.occ(x, y) < 0.1)
        ok &= (rng.random(x.size) < 0.2) & free(x, y, 5.0)
        x, y = x[ok], y[ok]
        ok = dry(x, y, 3.0)
        x, y = x[ok], y[ok]
        big = rng.random(x.size) < 0.18                     # now and then a wide old ash on its own
        plant("SM_BroadTree_A", x[big], y[big], rng.uniform(0.9, 1.25, big.sum()), interlock=0.15)
        placed = plant("SM_BroadTree_C", x[~big], y[~big], rng.uniform(0.95, 1.5, (~big).sum()), interlock=0.2)
        gx, gy = x[~big][placed], y[~big][placed]
        grove = rng.random(gx.size) < 0.45
        for k in range(3):                                  # grove members round the first tree
            a = rng.uniform(0, 2 * math.pi, grove.sum())
            d = rng.uniform(5.5, 9.0, grove.sum())
            px, py = gx[grove] + np.cos(a) * d, gy[grove] + np.sin(a) * d
            ok = (self.occ(px, py) < 0.1) & free(px, py, 4.0) & (self.sf(px, py) < 24) & dry(px, py, 3.0)
            ok &= rng.random(ok.size) < 0.7 - 0.15 * k
            plant("SM_BroadTree_C", px[ok], py[ok], rng.uniform(0.75, 1.3, ok.sum()), interlock=0.35)
        a = rng.uniform(0, 2 * math.pi, gx.size)
        d = rng.uniform(1.6, 2.8, gx.size)
        px, py = gx + np.cos(a) * d, gy + np.sin(a) * d
        ok = (rng.random(gx.size) < 0.6) & (self.occ(px, py) < 0.1) & free(px, py, 1.5)
        plant("SM_Bush_A", px[ok], py[ok], rng.uniform(0.7, 1.1, ok.sum()), sink=0.05, spaced=False,
              register=False)

        # ---------------- saplings in the light along the forest edge
        x, y = jitter_grid(14.0)
        f = self.ff(x, y)
        h = self.hf(x, y)
        ok = (f > 0.12) & (f < 0.4) & (rng.random(x.size) < 0.22) & (self.occ(x, y) < 0.1) & (h > 3.0)
        ok &= (self.sf(x, y) < 28) & free(x, y, 3.0) & (h < 110)
        x, y = x[ok], y[ok]
        ok = dry(x, y, 2.0)
        plant("SM_BroadTree_C", x[ok], y[ok], rng.uniform(0.5, 0.75, ok.sum()), interlock=0.6)

        # ---------------- dead trees around the abandoned dorm
        ax, ay = C.LOCATIONS["abandoned"]["pos"]
        n = 30
        ang = rng.uniform(0, 2 * math.pi, n)
        rad = rng.uniform(42, 95, n)
        x, y = ax + np.cos(ang) * rad, ay + np.sin(ang) * rad
        ok = free(x, y, 3.0) & (self.occ(x, y) < 0.2) & dry(x, y, 2.0)
        plant("SM_DeadTree_A", x[ok], y[ok], rng.uniform(0.8, 1.4, ok.sum()))

        # ---------------- rocks: outcrops on the steep ground, boulders at the waterline, volcanic blocks, beach
        # stones. A boulder rests on its base and may be bedded into the slope, but never hovers over it and
        # never sinks out of sight; one too big for its slope is tried smaller.
        x, y = jitter_grid(11.0)
        h = self.hf(x, y)
        sl = self.sf(x, y)
        ok = (sl > 30) & (h > -2) & (self.occ(x, y) < 0.2) & (rng.random(x.size) < 0.55)
        ok &= free(x, y, 3.0)
        r = rng.random(ok.sum())
        xs, ys = x[ok], y[ok]
        for sel, asset, lo, hi in ((r < 0.35, "SM_Rock_A", 0.8, 2.0), ((r >= 0.35) & (r < 0.65), "SM_Rock_C", 0.8, 1.8),
                                   (r >= 0.65, "SM_Rock_D", 0.7, 1.6)):
            placed = plant(asset, xs[sel], ys[sel], rng.uniform(lo, hi, sel.sum()), sink=0.12, max_buried=0.65,
                           max_step=99.0, refit=True)
            # scree: a few smaller stones round the foot of the outcrops that stayed
            bx, by = xs[sel][placed], ys[sel][placed]
            m = rng.random(bx.size) < 0.35
            a = rng.uniform(0, 2 * math.pi, m.sum())
            d = rng.uniform(2.5, 5.0, m.sum())
            px, py = bx[m] + np.cos(a) * d, by[m] + np.sin(a) * d
            ok2 = (self.occ(px, py) < 0.2) & free(px, py, 1.5)
            plant("SM_Rock_B", px[ok2], py[ok2], rng.uniform(0.35, 0.7, ok2.sum()), sink=0.05, max_buried=0.8,
                  max_step=99.0)
        # cliff boulders at the waterline
        x, y = jitter_grid(24.0)
        h = self.hf(x, y)
        ok = (h > -4) & (h < 6) & (self.sf(x, y) > 22) & (rng.random(x.size) < 0.6) & (self.near(x, y) < 0.1)
        for key in ("harbor", "lighthouse"):
            px, py = C.LOCATIONS[key]["pos"]
            ok &= np.hypot(x - px, y - py) > (420.0 if key == "harbor" else 120.0)
        plant("SM_CliffRock_A", x[ok], y[ok], rng.uniform(0.6, 1.4, ok.sum()), sink=0.5, max_buried=0.85, max_step=99.0,
              refit=True)
        # volcanic rocks
        x, y = jitter_grid(14.0)
        h = self.hf(x, y)
        rv = np.hypot(x - vx, y - vy)
        ok = (rv < 520) & (rv > 105) & (h > 70) & (rng.random(x.size) < 0.3) & (self.occ(x, y) < 0.2)
        ok &= free(x, y, 3.0)
        plant("SM_VolcanicRock_A", x[ok], y[ok], rng.uniform(0.6, 2.2, ok.sum()), sink=0.1, max_buried=0.7,
              max_step=99.0, refit=True)
        # beach rocks
        x, y = jitter_grid(30.0)
        h = self.hf(x, y)
        ok = (h > -1.5) & (h < 2.5) & (rng.random(x.size) < 0.12) & free(x, y, 6.0)
        plant("SM_Rock_B", x[ok], y[ok], rng.uniform(0.6, 1.5, ok.sum()), sink=0.05, max_buried=0.8, max_step=99.0)

        # driftwood + pebbles on the beaches, stumps and fallen trunks in the forest
        x, y = jitter_grid(26.0)
        h = self.hf(x, y)
        ok = (h > 0.4) & (h < 3.0) & (self.sf(x, y) < 12) & (self.occ(x, y) < 0.05) & (rng.random(x.size) < 0.18)
        ok &= free(x, y, 4.0)
        plant("SM_Driftwood_A", x[ok], y[ok], rng.uniform(0.7, 1.2, ok.sum()), sink=0.04, max_buried=0.6, max_step=99.0)
        x, y = jitter_grid(17.0)
        h = self.hf(x, y)
        ok = (h > -0.5) & (h < 4.0) & (self.occ(x, y) < 0.05) & (rng.random(x.size) < 0.2) & free(x, y, 2.0)
        plant("SM_Pebbles_A", x[ok], y[ok], rng.uniform(0.7, 1.5, ok.sum()), sink=0.03, max_step=99.0,
              spaced=False, register=False)
        x, y = jitter_grid(15.0)
        f = self.ff(x, y)
        ok = (rng.random(x.size) < f * 0.12) & (self.occ(x, y) < 0.1) & (self.hf(x, y) > 3.0) & free(x, y, 2.5)
        ok &= self.sf(x, y) < 30
        r = rng.random(ok.sum())
        xs, ys = x[ok], y[ok]
        plant("SM_Stump_A", xs[r < 0.6], ys[r < 0.6], rng.uniform(0.7, 1.3, (r < 0.6).sum()), sink=0.05, max_buried=0.6,
              max_step=99.0)
        plant("SM_Driftwood_A", xs[r >= 0.6], ys[r >= 0.6], rng.uniform(0.8, 1.3, (r >= 0.6).sum()), sink=0.06,
              max_buried=0.6, max_step=99.0)

        # ---------------- bushes: thickest along the forest edge, scattered in the open, some under the canopy
        x, y = jitter_grid(6.5)
        h = self.hf(x, y)
        f = self.ff(x, y)
        ok = (h > 2.5) & (h < 150) & (self.sf(x, y) < 28) & (self.occ(x, y) < 0.1)
        ok &= rng.random(x.size) < (0.03 + 0.85 * f * (1 - f)) * (0.6 + 0.8 * swathe(x, y))
        ok &= free(x, y, 1.5)
        x, y = x[ok], y[ok]
        ok = dry(x, y, 0.5)
        x, y = x[ok], y[ok]
        r = rng.random(x.size)
        plant("SM_Bush_A", x[r < 0.5], y[r < 0.5], rng.uniform(0.7, 1.4, (r < 0.5).sum()), sink=0.05,
              spaced=False, register=False)
        plant("SM_Bush_B", x[r >= 0.5], y[r >= 0.5], rng.uniform(0.8, 1.5, (r >= 0.5).sum()), sink=0.05,
              spaced=False, register=False)

        # ferns under the forest, thickest in the shade by the water and round the trunks
        x, y = jitter_grid(4.5)
        f = self.ff(x, y)
        ok = (self.occ(x, y) < 0.1) & (self.hf(x, y) > 2.5) & (self.sf(x, y) < 38)
        ok &= free(x, y, 1.0)
        x, y, f = x[ok], y[ok], f[ok]
        wet = moist(x, y)
        p = f * 0.42 + np.where((wet > 0.5) & (wet < 12.0), 0.25 * f + 0.08, 0.0)
        ok = (rng.random(x.size) < p) & (wet > 0.5)
        plant("SM_Fern_A", x[ok], y[ok], rng.uniform(0.8, 1.6, ok.sum()), gap=0.02, sink=0.03,
              spaced=False, register=False)
        # ... and a few round the feet of the forest trees, where the roots hold the leaf litter
        tf = np.array(feet).reshape(-1, 3)
        tf = tf[(self.ff(tf[:, 0], tf[:, 1]) > 0.3) & (rng.random(len(tf)) < 0.45)]
        px, py = [], []
        for k in range(3):
            m = rng.random(len(tf)) < (0.9, 0.55, 0.3)[k]
            a = rng.uniform(0, 2 * math.pi, m.sum())
            d = tf[m, 2] + rng.uniform(0.9, 2.6, m.sum())
            px.append(tf[m, 0] + np.cos(a) * d)
            py.append(tf[m, 1] + np.sin(a) * d)
        px, py = np.concatenate(px), np.concatenate(py)
        ok = (self.occ(px, py) < 0.1) & (self.sf(px, py) < 38) & free(px, py, 1.0) & dry(px, py, 0.5)
        plant("SM_Fern_A", px[ok], py[ok], rng.uniform(0.7, 1.3, ok.sum()), gap=0.02, sink=0.03, spaced=False,
              register=False)

        # flowers in drifts of one colour along the paths, on the meadows and at the forest edge
        cols = ["SM_FlowerBush_Red", "SM_FlowerBush_Yellow", "SM_FlowerBush_Blue", "SM_FlowerBush_White"]
        x, y = jitter_grid(22.0)
        h = self.hf(x, y)
        ok = (self.ff(x, y) < 0.35) & (h > 4) & (h < 90) & (self.sf(x, y) < 18) & (self.occ(x, y) < 0.1)
        ok &= (rng.random(x.size) < 0.1 + 0.35 * drifts(x, y)) & free(x, y, 1.5)
        x, y = x[ok], y[ok]
        pick = rng.integers(0, 4, x.size)
        size = rng.integers(1, 7, x.size)                   # 1 = a lone plant, up to 6 round a centre
        fx, fy, fc = [x], [y], [pick]
        for k in range(1, 6):
            m = size > k
            a = rng.uniform(0, 2 * math.pi, m.sum())
            d = np.sqrt(rng.random(m.sum())) * 3.2 + 0.9
            fx.append(x[m] + np.cos(a) * d)
            fy.append(y[m] + np.sin(a) * d)
            fc.append(pick[m])
        fx, fy, fc = np.concatenate(fx), np.concatenate(fy), np.concatenate(fc)
        ok = (self.occ(fx, fy) < 0.1) & free(fx, fy, 1.0) & (self.sf(fx, fy) < 22) & dry(fx, fy, 0.5)
        for k, nm in enumerate(cols):
            m = ok & (fc == k)
            plant(nm, fx[m], fy[m], rng.uniform(0.6, 1.15, m.sum()), sink=0.04, spaced=False,
                  register=False)

        # grass: swathes of tall clumps on the open ground and the forest edge, thinner in the deep shade,
        # thicker where the ground is damp
        x, y = jitter_grid(4.6)
        h = self.hf(x, y)
        ok = (h > 3.0) & (h < 140) & (self.sf(x, y) < 25) & (self.occ(x, y) < 0.05) & (self.din(x, y) > 25)
        ok &= free(x, y, 0.8)
        x, y = x[ok], y[ok]
        sw = swathe(x, y)
        f = self.ff(x, y)
        p = (0.08 + 0.5 * sw ** 1.5) * (1.0 - 0.65 * f) + 0.22 * f * (1 - f)
        p *= 1.0 + 0.9 * np.clip(self.near(x, y) * 1.5, 0.0, 1.0)   # thickest where people walk: by the roads,
        ok = rng.random(x.size) < p                                # the buildings and the lake
        x, y, sw = x[ok], y[ok], sw[ok]
        wet = moist(x, y)
        ok = wet > 0.3
        x, y, sw, wet = x[ok], y[ok], sw[ok], wet[ok]
        # where the swathe runs thick a clump is a tussock of several: up to four more within a stride
        tx, ty, tsw, twet = [x], [y], [sw], [wet]
        for k in range(4):
            m = rng.random(x.size) < np.clip((sw - 0.5 - 0.08 * k) * 1.8, 0.0, 0.9) + (0.25 if k == 0 else 0.0)
            a = rng.uniform(0, 2 * math.pi, m.sum())
            d = rng.uniform(0.55, 1.5, m.sum())
            tx.append(x[m] + np.cos(a) * d)
            ty.append(y[m] + np.sin(a) * d)
            tsw.append(sw[m])
            twet.append(wet[m])
        x, y, sw, wet = map(np.concatenate, (tx, ty, tsw, twet))
        ok = (self.occ(x, y) < 0.05) & free(x, y, 0.8) & (self.sf(x, y) < 28)
        x, y, sw, wet = x[ok], y[ok], sw[ok], wet[ok]
        s = (0.75 + 0.85 * sw + np.where(wet < 10.0, 0.25, 0.0)) * rng.uniform(0.8, 1.15, x.size)
        plant("SM_GrassClump_A", x, y, s, gap=0.02, sink=0.03, spaced=False, register=False)

        total = sum(counts.values())
        self.log(f"  scatter: {total} instances " + ", ".join(f"{k.replace('SM_', '')}={v}" for k, v in sorted(counts.items())))
        self.log("  scatter: skipped (no room, a step, buried or against a building) "
                 + ", ".join(f"{k.replace('SM_', '')}={v}" for k, v in sorted(skipped.items()) if v))
        self.drop_misplaced_scatter()

    LAWN = ("M_Terrain", "M_Soil", "M_PlazaLawn")      # what a plant may grow out of

    def drop_misplaced_scatter(self):
        """Remove scattered plants and stones that came up under a roof (a pier shed, a veranda, a pavilion over a lawn),
        and plants that nobody sees or that grow where none can: walled in below a house or a rock, under a bank of the
        terrain, through a stair, a jetty or a pavement, twice in one place. The occupancy mask keeps scatter off the
        pads, not out of every building volume. (Afterwards, so that one plant less does not re-deal all the others.)"""
        from mathutils import Vector
        from . import placement
        up, roads = Vector((0, 0, 1)), [placement.mesh_space([mb], name=mb.name) for mb in self.road_mbs]
        why, taken = {}, {}
        for n, (asset, p, _yaw, scale) in enumerate(self.inst_raw):
            if asset in P.FLOATING_PROPS:
                continue
            q = Vector(p)
            plant = asset in self.LEAN and asset not in self.BOULDERS and asset != "SM_Pebbles_A"
            if plant:
                top = q + up * 0.75 * self.footprint(asset).h * scale
                if self.ground(p[0], p[1]) > top.z:
                    why[n] = "bank"
                    continue
                cell = (asset, round(p[0] / 0.1), round(p[1] / 0.1))
                if taken.setdefault(cell, n) != n:
                    why[n] = "twice"
                    continue
            for sp in self.spaces:
                if not sp.near(q, 0.8):
                    continue
                if sp.ray(q + up * 0.6, up, 2.0):
                    why[n] = "roof"
                elif plant:
                    over = sp.ray(top, up, 30.0)
                    under = sp.ray(q + up * 0.6, -up, 0.6 + max(p[2] - self.ground(p[0], p[1]), 0.0))
                    if over and over[1].z > 0.0:          # (the inside of a face that looks up: within something closed)
                        why[n] = "house"
                    elif under and under[2] not in self.LAWN:
                        why[n] = "floor"
                if n in why:
                    break
            if plant and n not in why and any(sp.ray(q + up * 0.6, -up, 0.6) for sp in roads):
                why[n] = "floor"
        if not why:
            return
        gone = {}
        for n in why:
            asset, p, yaw, scale = self.inst_raw[n]
            gone.setdefault(asset, []).append((round(p[0] * 100, 1), round(p[1] * 100 * Y_SIGN, 1), round(p[2] * 100, 1)))
        for asset, locs in gone.items():
            locs = {at: locs.count(at) for at in locs}
            keep = []
            for it in reversed(self.instances[asset]):
                if locs.get(tuple(it[:3]), 0):
                    locs[tuple(it[:3])] -= 1
                else:
                    keep.append(it)
            self.instances[asset] = keep[::-1]
        dead = {(self.inst_raw[n][0], self.inst_raw[n][1]) for n in why}
        self.inst_raw = [it for n, it in enumerate(self.inst_raw) if n not in why]
        self.inst_all = [it for it in self.inst_all if it[4] is not None or (it[0], it[1]) not in dead]
        kinds = list(why.values())
        self.log(f"  scatter: {len(why)} instances removed: " + ", ".join(f"{k} {kinds.count(k)}" for k in sorted(set(kinds))))

    # ------------------------------------------------------------------ terrain + water actors
    def place_world(self):
        for L in C.LOCATIONS.values():          # keep the arrival points free of trees and rocks
            self.clearings.append((L["spawn"][0], L["spawn"][1], 4.0))
        for cj in range(C.CHUNKS):
            for ci in range(C.CHUNKS):
                self.static.append(dict(mesh=f"SM_Terrain_{ci:02d}_{cj:02d}", folder="Terrain", loc=[0, 0, 0], yaw=0.0,
                                        collision="complex", group="terrain", label=f"Terrain_{ci:02d}_{cj:02d}"))
        self.place_water()

    def place_water(self):
        """Every water mesh there is; again when the rivers were cut anew (shape_rivers)."""
        from . import terrain_mesh
        self.static = [s for s in self.static if s.get("group") != "water"]
        for n in terrain_mesh.water_mesh_names():
            self.static.append(dict(mesh=n, folder="Water", loc=[0, 0, 0], yaw=0.0, collision="none", group="water",
                                    label=n.replace("SM_", "")))

    def on_bridge(self, path_id, s, margin=0.0):
        """Is arc length s of that path on (or within `margin` m of) one of its bridges?"""
        return any(b["path"] == path_id and b["s0"] - margin <= s <= b["s1"] + margin
                   for b in self.meta.get("bridges", []))

    # ------------------------------------------------------------------ zones
    def zones(self):
        """Map / fast-travel zones: every location, then the fast-travel points inside locations (parent set).
        Arrival points stand on the walking surface found by the standing-room checker (check_people)."""
        if self._zones is not None:
            return self._zones
        out = []
        for key, L in C.LOCATIONS.items():
            x, y = L["pos"]
            z = self.info["pads"].get(key)
            if z is None:
                z = self.ground(x, y)
            ex, ey, ez = L["zone"]
            if key in self.arrivals:
                (sx, sy, az), face = self.arrivals[key]
                sz = self.spawn_floor(sx, sy, az)
            else:
                sx, sy = L["spawn"][:2]
                sz = self.spawn_floor(sx, sy)
            if key in self.arrivals:
                pass
            elif "face" in L:
                face = L["face"]
            else:   # face the location; arriving at the harbor you look inland towards the academy
                tx, ty = (0.0, 0.0) if key == "harbor" else (x, y)
                face = math.degrees(math.atan2(ty - sy, tx - sx))
            out.append(dict(id=key, name=L["name"], subtitle=L["subtitle"], desc=L["desc"], color=list(L["color"]),
                            center=ue_loc((x, y, z)), extent=[ex * 100.0, ey * 100.0, ez * 100.0], yaw=0.0, parent="",
                            spawn=dict(loc=ue_loc((sx, sy, sz + 1.0)), yaw=ue_yaw(face)), _feet=(sx, sy, sz),
                            _r=L.get("spawn_r", 0.38)))
        order = list(C.LOCATIONS)
        for t in sorted(self.travel, key=lambda t: order.index(t["parent"])):
            L = C.LOCATIONS[t["parent"]]
            sx, sy, sz = t["spot"]
            sz = self.spawn_floor(sx, sy, sz)
            if t["center"] is None:
                t["center"], t["half"] = self.room_box((sx, sy, sz), t["box_yaw"])
            out.append(dict(id=t["id"], name=t["name"], subtitle=t["subtitle"] or L["name"], desc=t["desc"],
                            color=list(L["color"]), center=ue_loc(t["center"]),
                            extent=[t["half"][0] * 100.0, t["half"][1] * 100.0, t["half"][2] * 100.0],
                            yaw=ue_yaw(t["box_yaw"]), parent=t["parent"],
                            spawn=dict(loc=ue_loc((sx, sy, sz + 1.0)), yaw=ue_yaw(t["yaw"])), _feet=(sx, sy, sz),
                            _r=0.38))
        self._zones = out
        return out

    def spawn_floor(self, x, y, near_z=None):
        """Height of the walking surface at (x, y): the top of whatever stands there (a platform, a quay, a
        road), else the terrain; near_z picks the surface closest below near_z + 1 m (e.g. one storey)."""
        from mathutils import Vector
        g = self.ground(x, y)
        if not hasattr(self, "_ck"):
            return g
        top = (near_z + 1.0) if near_z is not None else max(g, 0.0) + 2.5
        f = self._ck.floor(Vector((x, y, top - 0.6)), above=0.6, below=top - min(g, top) + 0.5)
        return f[0] if f else g

    def room_box(self, feet, yaw, cap=30.0):
        """The room round a feet position, measured along the building's axes (rays at 1.9 m - over the
        furniture - three abreast so a pillar does not cut the room short; up to the ceiling). Returns the
        zone box centre and half extents (world, box axes = building axes)."""
        from mathutils import Vector
        if not hasattr(self, "_ck"):
            return feet, (4.0, 4.0, 2.0)
        sp = [s for s in self.spaces if s.near(Vector(feet), 5.0)]
        c, si = math.cos(math.radians(yaw)), math.sin(math.radians(yaw))
        ax = [Vector((c, si, 0.0)), Vector((-si, c, 0.0))]
        base = Vector(feet) + Vector((0, 0, 1.9))
        ext = []
        for i, a in enumerate(ax):
            side = ax[1 - i]
            for sgn in (1, -1):
                d = a * sgn
                hits = []
                for o in (-2.0, -1.0, 0.0, 1.0, 2.0):   # median of up to five abreast: a doorway or a pillar
                    if o:                               # is one ray, not the room (only starts in the room)
                        hs = self._ck._hit(base, side * (1 if o > 0 else -1), abs(o), sp)
                        if hs:
                            continue
                    h = self._ck._hit(base + side * o, d, cap, sp)
                    hits.append(h[0] if h else cap)
                e = sorted(hits)[len(hits) // 2]
                k = 1.0                                  # never past the first spot with no roof over it
                while k < e:
                    q = base + d * k
                    if not self._ck._hit(q, Vector((0, 0, 1)), 40.0, sp):
                        e = max(1.0, k - 0.5)
                        break
                    k += 1.0
                ext.append(e)
        hz = self._ck._hit(base, Vector((0, 0, 1)), 30.0, sp)
        top = base.z + (hz[0] if hz else 4.0)
        bot = feet[2] - 0.3
        ux = (ext[0] - ext[1]) / 2
        uy = (ext[2] - ext[3]) / 2
        cx = feet[0] + ax[0].x * ux + ax[1].x * uy
        cy = feet[1] + ax[0].y * ux + ax[1].y * uy
        return (cx, cy, (top + bot) / 2), ((ext[0] + ext[1]) / 2, (ext[2] + ext[3]) / 2, (top - bot) / 2)

    def water_at(self, x, y):
        level = waterways.water_level(x, y)          # rivers and ponds count: nobody is posted in a stream
        if level is not None and level > 0.05:
            return level
        return C.LAKE_LEVEL if float(terrain.lake_q(x, y)) < 1.15 else 0.0

    def slope_at(self, x, y, d=1.0):
        gx = (self.ground(x + d, y) - self.ground(x - d, y)) / (2 * d)
        gy = (self.ground(x, y + d) - self.ground(x, y - d)) / (2 * d)
        return math.degrees(math.atan(math.hypot(gx, gy)))

    def build_checker(self):
        from . import placement
        if hasattr(self, "_ck"):
            return self._ck
        world = [it for it in self.inst_raw if it[0] not in placement.SOFT_PROPS]
        bounds = placement.prop_bounds({it[0] for it in world}, self.log)
        pv, pp, pt = [], [], []
        placement.box_tris(world, bounds, pv, pp, pt)
        sp_props = placement.mesh_space([], name="world props", extra=[(pv, pp, pt)])
        spaces = list(self.spaces)
        if sp_props is not None:
            spaces.append(self._grid(sp_props, pv, pp, pt))
        for mb in self.road_mbs:
            spaces.append(placement.mesh_space([mb], name=mb.name))
        self._ck = placement.Checker(spaces, ground=self.ground, water=self.water_at, slope=self.slope_at)
        return self._ck

    @staticmethod
    def _grid(sp, pv, pp, pt):
        sp.bounds = None          # everywhere (the props are spread over the whole island)
        return sp

    def check_people(self):
        """Arrival points must have room for the player; every NPC gets its wander route (clear straight walks
        from home on the same floor). Returns the list of problems."""
        import time
        from mathutils import Vector
        from . import placement
        t0 = time.time()
        ck = self.build_checker()
        self._zones = None
        problems = []
        for z in self.zones():
            why = ck.capsule(Vector(z["_feet"]), r=z["_r"])
            if why:
                problems.append(f"travel {z['id']} at {tuple(round(c, 1) for c in z['_feet'])}: {why}")
        n_routes = n_still = 0
        for n in self.npcs:
            feet = n["_feet"]
            pts = ck.wander_points(feet, n["wander"] / 100.0) if n["wander"] > 100.0 else []
            if not pts and n["wander"] > 100.0:
                n_still += 1
            n["points"] = [ue_loc((q.x, q.y, q.z + 0.95)) for q in pts]
            n_routes += bool(pts)
            why = ck.capsule(Vector(feet))
            if why:
                problems.append(f"npc {n['group']} at {tuple(round(c, 1) for c in feet)}: {why}")
        self.log(f"  people: {len(self.zones())} arrival points, {len(self.npcs)} NPCs ({n_routes} with wander routes, "
                 f"{n_still} with no room to stroll stay put), {len(problems)} problems ({time.time() - t0:.0f}s)")
        for line in problems:
            self.log("   !! " + line)
        return problems

    # ------------------------------------------------------------------ minimap
    def minimap(self, size=2048):
        from PIL import Image, ImageDraw
        # recompute the base map from cached height + colour map
        h = self.hf.a
        colour_path = os.path.join(C.OUT_TEXTURES, "T_TerrainColor.png")
        if not os.path.exists(colour_path):
            raise FileNotFoundError(f"{colour_path} missing - run the textures and terrain stages first")
        with Image.open(colour_path) as colour:
            col = np.asarray(colour.convert("RGB")).astype(np.float32) / 255.0
        from scipy import ndimage
        hz = ndimage.zoom(h, size / h.shape[0], order=1)[:size, :size]
        cz = ndimage.zoom(col, (size / col.shape[0], size / col.shape[1], 1), order=1)[:size, :size]
        sp = C.WORLD_SIZE / size
        gy, gx = np.gradient(hz, sp)
        nz = 1.0 / np.sqrt(gx * gx + gy * gy + 1.0)
        shade = np.clip((-gx * nz * -0.6 + gy * nz * 0.6 + nz * 0.55) / 1.0, 0, 1)
        img = cz * (0.55 + 0.55 * shade[..., None])
        sea = hz < 0.0
        depth = np.clip(-hz / 45.0, 0, 1)
        sea_col = np.stack([0.35 - 0.3 * depth, 0.72 - 0.47 * depth, 0.85 - 0.35 * depth], -1)
        img = np.where(sea[..., None], sea_col, img)
        X, Y = np.meshgrid(-C.HALF + np.arange(size) * sp, C.HALF - np.arange(size) * sp)
        lake = (hz < C.LAKE_LEVEL) & (terrain.lake_q(X, Y) < 1.1)
        img = np.where(lake[..., None], np.array([0.25, 0.6, 0.72]), img)
        level = terrain.load_water()
        fresh = ndimage.zoom((np.isfinite(level) & (level > 0.05)).astype(np.float32), size / level.shape[0],
                             order=1)[:size, :size] > 0.35
        img = np.where(fresh[..., None], np.array([0.25, 0.6, 0.72]), img)
        coast = ndimage.binary_dilation(sea, iterations=2) & ~sea
        img = np.where(coast[..., None], img * 0.6 + 0.4, img)
        pil = Image.fromarray((np.clip(img, 0, 1) * 255).astype(np.uint8), "RGB")
        d = ImageDraw.Draw(pil)

        def px(p):
            return ((p[0] + C.HALF) / C.WORLD_SIZE * size, (C.HALF - p[1]) / C.WORLD_SIZE * size)

        for b in self.meta.get("bridges", []):
            d.line([px(b["a"]), px(b["b"])], fill=(232, 222, 200), width=max(3, int(b["width"] / sp) + 2))
            d.line([px(b["a"]), px(b["b"])], fill=(120, 96, 70), width=1)
        for key, poly in self.footprints:
            colr = tuple(int(c * 255) for c in C.LOCATIONS.get(key, {}).get("color", (0.8, 0.8, 0.8)))
            fill = tuple(int(0.55 * c + 0.45 * 235) for c in colr)
            d.polygon([px(p) for p in poly], fill=fill, outline=(60, 60, 70))
        atomic.save_image(pil, os.path.join(C.OUT_TEXTURES, "T_IslandMap.png"), optimize=True)
        self.log("  minimap: T_IslandMap.png")

    # ------------------------------------------------------------------ write
    def write(self):
        os.makedirs(C.OUT_DATA, exist_ok=True)
        from .anime import cast as anime_cast
        self.check_people()
        anime_cast.assign_npcs(self.npcs)          # who stands where (named cast + generic looks)
        hx = C.HALF
        cull = {
            "SM_GrassClump_A": [3000, 6000], "SM_Fern_A": [4000, 8000], "SM_Bush_A": [12000, 20000],
            "SM_Bush_B": [12000, 20000], "SM_FlowerBush_Red": [8000, 14000], "SM_FlowerBush_Yellow": [8000, 14000],
            "SM_FlowerBush_Blue": [8000, 14000], "SM_FlowerBush_White": [8000, 14000],
            "SM_Pebbles_A": [4000, 7000], "SM_Stump_A": [9000, 15000],
            "SM_LampPost": [30000, 40000],
        }
        nocol = {"SM_GrassClump_A", "SM_Fern_A", "SM_FlowerBush_Red", "SM_FlowerBush_Yellow", "SM_FlowerBush_Blue",
                 "SM_FlowerBush_White", "SM_Bush_A", "SM_Bush_B", "SM_Pebbles_A"}
        inst = {}
        for k, v in sorted(self.instances.items()):
            if k.startswith("SM_Int_"):      # furniture is only ever seen from inside or through a window
                cull.setdefault(k, [6000, 9000])
            if any(len(it) > 5 for it in v):    # one shape per group: all bare-yaw items get a level pitch / roll
                v = [it if len(it) > 5 else it + [0.0, 0.0] for it in v]
            inst[k] = dict(folder="Props", collision=k not in nocol, cull=cull.get(k, [0, 0]),
                           shadow=k not in ("SM_GrassClump_A", "SM_Fern_A"), items=v)
        start = [z for z in self.zones() if z["id"] == "harbor"][0]["spawn"]
        self.shape_rivers(inst)
        layout = dict(
            version=1, units="cm", generator="Tools/build_island.py",
            axis_check=dict(mesh="SM_Terrain_00_00", expected_center_y=round((C.HALF - C.WORLD_SIZE / C.CHUNKS / 2) * 100 * Y_SIGN, 1)),
            world=dict(size=C.WORLD_SIZE * 100, sea_level=0.0, lake_level=C.LAKE_LEVEL * 100,
                       lake=dict(center=ue_loc((*C.LAKE_CENTER, C.LAKE_LEVEL)), radii=[C.LAKE_RADII[0] * 100, C.LAKE_RADII[1] * 100],
                                 rot=ue_yaw(C.LAKE_ROT)),
                       volcano=dict(center=ue_loc((*C.VOLCANO_CENTER, self.info["volcano"]["lava"])),
                                    rim=self.info["volcano"]["rim"] * 100, lava=self.info["volcano"]["lava"] * 100),
                       map=dict(texture="T_IslandMap", min=[-hx * 100, -hx * 100], max=[hx * 100, hx * 100]),
                       terrain_chunks=C.CHUNKS),
            environment=dict(start_hour=16.25, day_minutes=24.0),
            player_start=start,
            static=self.static, floating=self.floating, instances=inst, lights=self.lights, texts=self.texts,
            interacts=self.interacts, emitters=self.emitters, audio=self.audio,
            npcs=[{k: v for k, v in n.items() if not k.startswith("_")} for n in self.npcs],
            specials=self.specials, doors=self.doors,
            zones=[{k: v for k, v in z.items() if not k.startswith("_")} for z in self.zones()],
        )
        jsonio.write_json(os.path.join(C.OUT_DATA, "layout.json"), layout, separators=(",", ":"))
        jsonio.write_json(os.path.join(C.OUT_DATA, "materials.json"), palette.material_json(), indent=1)
        jsonio.write_json(os.path.join(C.OUT_DATA, "assets.json"), self.manifest, indent=1)
        n_inst = sum(len(v["items"]) for v in inst.values())
        self.log(f"  layout.json: {len(self.static)} static, {len(self.floating)} floating, {n_inst} instances, "
                 f"{len(self.lights)} lights, {len(self.texts)} texts, {len(self.interacts)} interactables, "
                 f"{len(self.emitters)} emitters, {len(self.audio)} sounds, {len(self.npcs)} npcs, "
                 f"{len(self.specials)} specials, {len(self.doors)} doors")


    def outline(self, name):
        """The vertices of a catalogue prop, (n, 3)."""
        from . import blend
        cache = self.__dict__.setdefault("outlines", {})
        if name not in cache:
            o = P.build_object(name)
            cache[name] = np.array([tuple(v.co) for v in o.data.vertices])
            blend.delete([o])
        return cache[name]

    def wet_stones(self, inst):
        """Writes wet_stones.json: what stands in water and out of it. Returns (stones, piers)."""
        from . import terrain_mesh
        wet = terrain_mesh.wet_solids(self.meta, inst, self.outline, terrain.load_water())
        jsonio.write_json(os.path.join(C.OUT_DATA, "wet_stones.json"),
                          {key: [[round(k * 100.0, 1) for k in (x, -y, z, r)] for x, y, z, r in some]
                           for key, some in zip(("stones", "piers"), wet)})
        return wet

    def shape_rivers(self, inst):
        """The river surfaces once more, now that the boulders lie in them: the water piles up against each stone and
        trails off behind it (terrain_mesh.river_surface)."""
        from . import blend, terrain_mesh
        objs, tris = terrain_mesh.export_rivers(self.meta, self.hf, inst, self.outline)
        wet = self.wet_stones(inst)
        blend.delete(list(objs.values()))
        self.place_water()
        water_manifest(self.manifest)
        self.log(f"  rivers: {tris} triangles, shaped round {', '.join(sorted(self.outlines)) or 'no boulders'}; {len(wet[0])} stones and {len(wet[1])} piers stand in water")


# --------------------------------------------------------------------------- shared asset exports
def export_props(manifest, log=print):
    out = os.path.join(C.OUT_MESHES, "Props")
    P.export_all(out, log)
    for n in P.REGISTRY:
        manifest.append(dict(file=f"Meshes/Props/{n}.fbx", name=n, folder="Props", collision="simple",
                             nanite=P.nanite(n), category="prop"))


def export_avatar(manifest, log=print):
    from . import blend
    out = os.path.join(C.OUT_MESHES, "Characters")
    os.makedirs(out, exist_ok=True)
    for name, fn in AV.PARTS.items():
        o = fn().build("SM_" + name)
        try:
            blend.export_fbx([o], os.path.join(out, f"SM_{name}.fbx"))
        finally:
            blend.delete([o])
        manifest.append(dict(file=f"Meshes/Characters/SM_{name}.fbx", name=f"SM_{name}", folder="Characters",
                             collision="none", nanite=False, category="character"))
    log(f"  avatar: {len(AV.PARTS)} parts")


def terrain_manifest(manifest):
    for cj in range(C.CHUNKS):
        for ci in range(C.CHUNKS):
            n = f"SM_Terrain_{ci:02d}_{cj:02d}"
            manifest.append(dict(file=f"Meshes/Terrain/{n}.fbx", name=n, folder="Terrain", collision="complex",
                                 nanite=False, category="terrain"))
    water_manifest(manifest)


def water_manifest(manifest):
    """The entries of every water mesh there is, in the place of the old ones."""
    from . import terrain_mesh
    manifest[:] = [e for e in manifest if e.get("category") != "water"]
    for n in terrain_mesh.water_mesh_names():
        manifest.append(dict(file=f"Meshes/Water/{n}.fbx", name=n, folder="Water", collision="none", nanite=False,
                             category="water"))
