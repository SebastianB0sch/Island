"""
Clipping check: does anything in a building stick into something else?

    python Tools/clip_check.py                       # the academy
    python Tools/clip_check.py --json out.json       # every single finding (the report groups them by source line)
    python Tools/clip_check.py --kinds window,float  # a subset
    python Tools/clip_check.py --location cell:academy_crowler_office    # a portal room (interiors.json)

Everything a location module builds is recorded with the source line that placed it: each modelled primitive (box,
cylinder, prism ...) as a convex solid, each catalog prop as points sampled on its real mesh (not its bounding
box). Primitives made by one furniture helper (a cabinet run, a stair, a wall) are one item; items are tested
against each other.

  wall     furniture or a fixture inside a wall, a ceiling, a floor, a door frame or window glass
  item     two items inside each other
  window   an item standing or hanging across a window or a doorway
  float    a prop with neither a surface under it, a wall behind it nor a ceiling over it

A depth of TOL is allowed (things touch). Panelling is a lining: furniture may stand against the wall with the rail
running behind it, but a rail must not come out through the front of something hanging on the wall, and nothing may be
buried behind it. Rugs lie under the furniture.

Run with the Blender-as-a-module interpreter (pip install bpy). Prop samples are cached in Tools/.cache.
"""

import argparse
import collections
import functools
import json
import math
import os
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import bpy  # noqa: E402,F401
import numpy as np  # noqa: E402

from dai import blend, config as CFG, geo  # noqa: E402
from dai.assets import academy as A, detail as DTL, interior as K, interiors as I, AssetSet  # noqa: E402

MESHES = "Academy"         # names of the building's own meshes start with this
TOL = 0.015
SPACING = 0.025            # sample spacing on prop surfaces
CACHE = os.path.join(CFG.CACHE_DIR, "clip_props")

# helpers whose output is one piece of furniture / one fixture
UNITS = {
    A: ("emblem roundel banner door_frame entry_steps dormer garden_bed conf_table reading_lamp wall_unit "
        "lecture_tiers duel_disk card_fan plinth_bust trophy glass_screen hang_sign ceiling_ac hung_light stair_rail "
        "_shoe_rack shelf_books _flask _vitrine _vitrine_at stanchions stair_core _exec_desk _gear finish "
        "wainscot_room ceiling_beam"),
    K: ("wall slab floor_planks tatami rug ceiling wainscot stairs spiral_stairs railing panel_light curtains "
        "fake_window poster blackboard bulletin nameplate bunk_bed single_bed futon kotatsu desk wardrobe bookcase "
        "counter kitchen_run lockers fireplace piano bath_tub"),
    DTL: ("switch outlet ac_unit thermostat exit_sign calendar ceiling_fixture radiator blinds mug paper_stack "
          "book_stack book_row trophy deck_box card_spread duel_disk coat_hooks"),
    I: ("_ceiling_lamp _desk _chair _bed _bunk _wardrobe _bookshelf _blackboard _clock _rug _sofa _long_table "
        "_sideboard _vitrine _globe _notice_board _tank _poster _banner _trunk _crest"),
}
STRUCT_UNITS = {"wall", "slab", "finish", "ceiling", "dormer", "entry_steps", "door_frame", "glass_screen",
                "floor_planks", "spiral_stairs", "stairs", "lecture_tiers", "stair_core", "ceiling_beam"}
LINING_UNITS = {"wainscot", "wainscot_room", "rug", "tatami", "_rug"}
EXTERIOR = {"rect_band", "ring_between", "ring_sector", "square_frame", "drum_band", "drum_band_inner", "fwin", "xz_prism",
            "square_posts"}
STRUCT_FUNCS = ("_podium_and_steps", "_lobby_shell", "_portico", "_drum", "_pyramid", "_wings", "_wing_shell",
                "_end_blocks", "_end_block_shell", "_rear_annex", "_tower", "_open_soffit", "_wing_facade_common", "_arena", "_room_shell")
WALL_MATS = {A.IN_WALL, "M_AcademyWall", K.CEIL, K.MARBLEFLOOR, "M_AcademyStone"}

ITEMS = []                 # dict(id, unit, func, line, chain, prims=[...], prop=None, nocol)
WINDOWS = []               # (centre, yaw, w, h, thick, kind)
_cur = []                  # the unit being built
_atom = [0]
_wrapped = {}


def _site():
    """(function, line, chain) of the innermost frame in a location module that is not a furniture helper."""
    f = sys._getframe(2)
    chain, best = [], None
    units = {n for v in UNITS.values() for n in v.split()}
    while f:
        fn = f.f_code.co_filename
        if fn.endswith(("academy.py", "detail.py", "interiors.py")):
            nm = f.f_code.co_name
            chain.append(f"{nm}:{f.f_lineno}")
            if best is None and nm not in units and nm not in (
                    "box", "wall", "poly_prism", "prop", "kit", "at", "zat", "floor", "rug", "wainscot", "panel", "dt",
                    "books", "rail", "stairs", "poster", "bulletin", "blackboard", "plate", "lockers", "door", "<module>"):
                best = (nm, f.f_lineno, id(f))
        f = f.f_back
    return best or ("?", 0, 0), chain[:7]


def _item(unit, nocol=False):
    (fn, line, fid), chain = _site()
    it = dict(id=len(ITEMS), unit=unit, func=fn, line=line, fid=fid, chain=chain, prims=[], prop=None, nocol=nocol)
    ITEMS.append(it)
    return it


def _wrap_unit(mod, name):
    fn = getattr(mod, name, None)
    if fn is None:
        return

    @functools.wraps(fn)
    def w(*a, **k):
        if _cur:
            return fn(*a, **k)
        _cur.append(_item(name))
        try:
            return fn(*a, **k)
        finally:
            _cur.pop()
    setattr(mod, name, w)
    _wrapped[fn] = w


def _wrap_atom(name):
    fn = getattr(geo.MeshBuilder, name)

    @functools.wraps(fn)
    def w(self, *a, **k):
        if _atom[0] or not self.name.startswith(MESHES):         # (helpers also build scratch meshes)
            return fn(self, *a, **k)
        n0, f0 = len(self.verts), len(self.faces)
        _atom[0] = 1
        try:
            return fn(self, *a, **k)
        finally:
            _atom[0] = 0
            if len(self.faces) > f0:
                it = _cur[0] if _cur else _item("", self.name.endswith("NoCol"))
                it["nocol"] = self.name.endswith("NoCol")
                if name == "box":        # all eight corners, also when faces are skipped
                    c, s = a[0], a[1]
                    M = np.array(self.matrix)
                    cor = np.array([[c[0] + x * s[0] / 2, c[1] + y * s[1] / 2, c[2] + z * s[2] / 2]
                                    for x in (-1, 1) for y in (-1, 1) for z in (-1, 1)])
                    V = cor @ M[:3, :3].T + M[:3, 3]
                    R = M[:3, :3] / np.maximum(np.linalg.norm(M[:3, :3], axis=0), 1e-9)
                    N = R.T
                else:
                    V = np.array([tuple(v) for v in self.verts[n0:]])
                    if len(V) > 200:
                        V = V[::len(V) // 200 + 1]
                    N = []
                    for f in self.faces[f0:]:
                        p = np.array([tuple(self.verts[i]) for i in f[:3]])
                        q = np.cross(p[1] - p[0], p[2] - p[0])
                        L = np.linalg.norm(q)
                        if L > 1e-10:
                            q = q / L
                            N.append(q if (q[2], q[1], q[0]) > (0, 0, 0) else -q)
                    N = np.unique(np.round(np.array(N + [(0, 0, 1.0)]), 2), axis=0)
                    N = N[:40] / np.linalg.norm(N[:40], axis=1, keepdims=True)
                it["prims"].append(dict(V=V, N=N, mat=self.face_mats[f0], kind=name))
    setattr(geo.MeshBuilder, name, w)


def _cell(cid):
    """A portal room of interiors.json (its walls are single faces: solid ones are recorded for the test)."""
    global MESHES
    MESHES = "Interior_"
    path = os.path.join(CFG.UE_PROJECT_DIR, "Content", "Data", "World", "interiors.json")
    with open(path, encoding="utf-8") as f:
        cell = next(c for c in json.load(f)["cells"] if c["id"] == cid)
    aset = I.build_cell(cell)
    w, d, h = I._dims(cell)
    x0, y0, x1, y1 = I._faces(cell)
    dw, dh = I._door_spec(cell)[:2]
    mb = geo.MeshBuilder(MESHES + "solid")
    for a, b in (((-w / 2, -d / 2, 0), (x0, d / 2, h)), ((x1, -d / 2, 0), (w / 2, d / 2, h)), ((x0, -d / 2, 0), (x1, y0, h)),
                 ((x0, y1, 0), (-dw / 2, d / 2, h)), ((dw / 2, y1, 0), (x1, d / 2, h)), ((-dw / 2, y1, dh), (dw / 2, d / 2, h)),
                 ((x0, y0, h), (x1, y1, h + 0.2)), ((x0, y0, -0.2), (x1, y1, I.FZ))):
        _cur.append(_item("wall"))
        mb.box_mm(a, b, "M_WhiteWall")
        _cur.pop()
    WINDOWS.append(dict(c=(0.0, (y1 + d / 2) / 2, dh / 2), yaw=0.0, w=dw, h=dh, t=I.WT, door=True, leaf=True))
    return aset


def record(location="academy"):
    """Build the location with every primitive, prop and opening recorded."""
    for name in ("box", "lathe", "sphere", "torus", "prism", "poly"):
        _wrap_atom(name)
    wall0 = K.wall

    @functools.wraps(wall0)
    def wall(aset, mb, p0, p1, z0, h, thick, mat, inner=None, openings=(), *a, **k):
        L, (ux, uy), (nx, ny), yaw = K._frame2d(p0, p1)
        for o in openings:
            is_door = isinstance(o, K.Door)
            zb, zt = (o.z0, o.z0 + o.h) if is_door else (o.z0, o.z1)
            WINDOWS.append(dict(c=(p0[0] + ux * o.c + nx * thick / 2, p0[1] + uy * o.c + ny * thick / 2,
                                   z0 + (zb + zt) / 2), yaw=yaw, w=o.w, h=zt - zb, t=thick, door=is_door,
                                leaf=bool(is_door and o.style)))
        return wall0(aset, mb, p0, p1, z0, h, thick, mat, inner, openings, *a, **k)
    K.wall = wall
    for mod, names in UNITS.items():
        for n in names.split():
            _wrap_unit(mod, n)
    drapes0 = A.drapes

    def drapes(*a, **k):
        if _cur:
            return drapes0(*a, **k)
        _cur.append(_item("drapes"))
        try:
            return drapes0(*a, **k)
        finally:
            _cur.pop()
    A.drapes = drapes
    prop0 = AssetSet.prop

    def prop(self, asset, pos, yaw=0.0, scale=1.0):
        it = _item("prop:" + asset)
        it["prop"] = (asset, tuple(float(v) for v in pos), float(yaw), float(scale))
        it["owner"] = _cur[0]["id"] if _cur else None
        return prop0(self, asset, pos, yaw, scale)
    AssetSet.prop = prop
    aset = _cell(location[5:]) if location.startswith("cell:") else A.build_academy()
    if getattr(aset, "late", None) and aset.late.left_out:
        print("  no free spot (left out):", ", ".join(f"{v} {k}" for k, v in sorted(aset.late.left_out.items())))
    return aset


# --------------------------------------------------------------------------- prop samples
def _sample(name):
    from dai.assets import props as P
    o = P.build_object(name, name + "_s")
    me = o.data
    me.calc_loop_triangles()
    V = np.empty(len(me.vertices) * 3)
    me.vertices.foreach_get("co", V)
    V = V.reshape(-1, 3)
    M = np.array(o.matrix_world)
    V = V @ M[:3, :3].T + M[:3, 3]
    T = np.empty(len(me.loop_triangles) * 3, int)
    me.loop_triangles.foreach_get("vertices", T)
    P0 = V[T.reshape(-1, 3)]
    e = np.stack([np.linalg.norm(P0[:, i] - P0[:, i - 1], axis=1) for i in range(3)], 1).max(1)
    pts = [V]
    n = np.minimum(np.ceil(e / SPACING).astype(int), 120)
    for k in np.unique(n[n > 1]):
        t = P0[n == k]
        i, j = np.meshgrid(np.arange(k + 1), np.arange(k + 1), indexing="ij")
        ok = i + j <= k
        a, b = i[ok] / k, j[ok] / k
        pts.append((t[:, None, 0] * (1 - a - b)[None, :, None] + t[:, None, 1] * a[None, :, None]
                    + t[:, None, 2] * b[None, :, None]).reshape(-1, 3))
    pts = np.concatenate(pts)
    _, idx = np.unique(np.round(pts / (SPACING * 0.6)).astype(int), axis=0, return_index=True)
    ext = pts[[*pts.argmin(0), *pts.argmax(0)]]              # the exact extremes stay in
    np.savez_compressed(os.path.join(CACHE, name + ".npz"), p=np.concatenate([ext, pts[idx]]).astype(np.float32))


def prop_samples(names):
    os.makedirs(CACHE, exist_ok=True)
    miss = sorted(n for n in names if not os.path.exists(os.path.join(CACHE, n + ".npz")))
    if miss:
        print(f"  sampling {len(miss)} prop meshes (first run)", flush=True)
        k = min(3, len(miss))
        ps = [subprocess.Popen([sys.executable, os.path.abspath(__file__), "--sample", ",".join(miss[i::k])],
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL) for i in range(k)]
        for p in ps:
            p.wait()
    out = {}
    for n in names:
        f = os.path.join(CACHE, n + ".npz")
        if os.path.exists(f):
            out[n] = np.load(f)["p"].astype(np.float64)
        else:
            print("  !! no mesh for", n)
    return out


# --------------------------------------------------------------------------- tests
def _span(P, N):
    d = P @ N.T
    return d.min(0), d.max(0)


def _thin(p):
    if "thin" not in p:
        lo, hi = _span(p["V"], p["N"])
        p["thin"] = float((hi - lo).min())
        p["lo"], p["hi"] = lo, hi
        p["bb"] = (p["V"].min(0), p["V"].max(0))
    return p["thin"]


def prim_depth(p, q):
    """Penetration of two convex solids (separating axes: face normals, and edge crosses of two boxes)."""
    for k in range(3):
        if p["bb"][0][k] >= q["bb"][1][k] - 1e-6 or q["bb"][0][k] >= p["bb"][1][k] - 1e-6:
            return 0.0
    N = [p["N"], q["N"]]
    if p["kind"] == q["kind"] == "box":
        X = np.cross(p["N"][:, None], q["N"][None]).reshape(-1, 3)
        L = np.linalg.norm(X, axis=1)
        if (L > 1e-3).any():
            N.append(X[L > 1e-3] / L[L > 1e-3, None])
    N = np.concatenate(N)
    a0, a1 = _span(p["V"], N)
    b0, b1 = _span(q["V"], N)
    return float(np.minimum(a1 - b0, b1 - a0).min())


def points_depth(P, q):
    """How far sampled surface points reach into a convex solid. In a panel thinner than 6 cm (a table top, a
    pane) the depth is measured along the panel: points inside it, away from its edges."""
    c0, c1 = q["bb"]
    m = ((P > c0 + 0.002) & (P < c1 - 0.002)).all(1)
    if not m.any():
        return 0.0, None
    P = P[m]
    d = P @ q["N"].T
    lo, hi = d - q["lo"], q["hi"] - d
    e = np.minimum(lo, hi)
    inside = e.min(1) > (0.002 if q["thin"] > 0.012 else 0.25 * q["thin"])
    if not inside.any():
        return 0.0, None
    e = e[inside]
    if q["thin"] < 0.06:
        ex = q["hi"] - q["lo"]
        keep = ex > ex.min() + 1e-6
        # ... and it has to cross the panel, not lie against one face of it
        k = int(ex.argmin())
        dd = d[inside][:, k]
        if (dd.max() - dd.min()) < 0.5 * ex[k]:
            return float(e.min(1).max()), P[inside][int(e.min(1).argmax())]
        v = e[:, keep].min(1) if keep.any() else e.min(1)
    else:
        v = e.min(1)
    return float(v.max()), P[inside][int(v.argmax())]


def _through_rail(it, lin):
    """Panelling in front of something on the wall: overlap (along the wall / up) of the panelling prims that stand
    prouder than the item's front."""
    best, at = 0.0, None
    P = it["P"] if it["prop"] else np.concatenate([p["V"] for p in it["prims"]])
    for q in lin["prims"]:
        if not ((q["bb"][0] < it["hi"] - 0.001).all() and (q["bb"][1] > it["lo"] + 0.001).all()):
            continue
        ex = q["bb"][1] - q["bb"][0]
        k = int(ex[:2].argmin())
        near = P[((P > q["bb"][0] - 0.02) & (P < q["bb"][1] + 0.02))[:, [1 - k, 2]].all(1)] if it["prop"] else P
        if not len(near):
            continue
        lo, hi = near[:, k].min(), near[:, k].max()
        # which side is the wall on: the item's near side
        front_proud = min(q["bb"][1][k] - hi, 9) if abs(lo - q["bb"][0][k]) < abs(hi - q["bb"][1][k]) \
            else lo - q["bb"][0][k]
        if front_proud < -0.002:
            continue
        o = min(min(hi_, q["bb"][1][m]) - max(lo_, q["bb"][0][m])
                for m, lo_, hi_ in ((1 - k, it["lo"][1 - k], it["hi"][1 - k]), (2, it["lo"][2], it["hi"][2])))
        if o > best:
            best = float(o)
            at = (np.maximum(q["bb"][0], it["lo"]) + np.minimum(q["bb"][1], it["hi"])) / 2
    return best, at


def role(it):
    if it["prop"]:
        return "prop"
    if it["unit"] in LINING_UNITS:
        return "lining"
    if it["unit"] in STRUCT_UNITS or it["func"] in STRUCT_FUNCS or it["func"] in EXTERIOR:
        return "struct"
    if it["func"] == "run":                      # mouldings of a portal room: the skirting runs behind the furniture
        return "lining" if it["hi"][2] < 0.3 else "struct"
    if it["unit"] == "":
        m = it["prims"][0]["mat"] if it["prims"] else ""
        if it["func"] == "floor" or any(c.startswith("floor:") for c in it["chain"][:2]):
            return "struct"
        ex = it["hi"] - it["lo"]
        if m in WALL_MATS and (ex.max() > 2.5 or m == A.IN_WALL):
            return "struct"
    return "fix"


def label(it):
    n = it["unit"] or (it["prims"][0]["mat"] if it["prims"] else "?")
    return f"{it['func']}:{it['line']} {n}"


PARTS = 64
STRICT = False         # --strict: also pairs of parts that one piece of code models in place
HANGING = {"prop:SM_Int_Chandelier", "prop:SM_Int_CeilingLamp"}
_shared = {}


def _flush(pr, other):
    """Thin trim that furniture legitimately stands against or on: skirting boards, T-bars, floor boards."""
    ex = pr["bb"][1] - pr["bb"][0]
    if ex[2] <= 0.125 and min(ex[:2]) <= 0.026 and max(ex[:2]) > 0.3 and pr["kind"] == "box" and pr.get("wall"):
        return True
    if ex[2] <= 0.0105 and min(ex[:2]) <= 0.026:
        return True
    return bool(ex[2] <= 0.03 and ex[:2].min() > 0.25 and pr.get("floor") and other["lo"][2] > pr["bb"][0][2] - 0.006)


def _pairs(part):
    items, LO, HI = _shared["items"], _shared["LO"], _shared["HI"]
    out = []
    for i in range(part, len(items), PARTS):
        a = items[i]
        c = np.nonzero(((LO[i + 1:] < HI[i] - 0.004) & (HI[i + 1:] > LO[i] + 0.004)).all(1))[0] + i + 1
        for j in c:
            b = items[j]
            ra, rb = a["role"], b["role"]
            if {ra, rb} <= {"struct", "lining"}:
                continue
            if a["prop"] is None and b["prop"] is None and not (a["unit"] and b["unit"]) \
                    and a["fid"] == b["fid"] and a["func"] == b["func"] and abs(a["line"] - b["line"]) <= 14 \
                    and "struct" not in (ra, rb) and not STRICT:
                continue                  # parts of one piece modelled in place
            if a.get("owner") == b["id"] or b.get("owner") == a["id"]:
                continue
            if a["line"] == b["line"] and a["fid"] == b["fid"] and not a["prop"] and not b["prop"] \
                    and not (STRICT and ra == rb == "item"):
                continue                  # one call: a wall with its window linings
            if "floor_planks" in (a["unit"], b["unit"]) and not a["prop"] and not b["prop"]:
                p, q = (a, b) if b["unit"] == "floor_planks" else (b, a)
                if (p["hi"][:2] - p["lo"][:2]).min() > 3.0 and p["hi"][2] <= q["hi"][2] + 0.001:
                    continue              # the slab that carries the boards
            if a["unit"] == b["unit"] == "stair_rail":
                continue                  # one handrail in several pieces
            if {a["unit"], b["unit"]} & {"ceiling_fixture"} and {a["unit"], b["unit"]} & HANGING:
                continue                  # the ceiling rose round a lamp's rod
            if "lining" in (ra, rb):
                p, q = (a, b) if rb == "lining" else (b, a)
                if q["unit"] in ("wainscot", "wainscot_room"):
                    d, at = _through_rail(p, q)
                    if d > TOL:
                        x, y = (i, j) if p is a else (j, i)
                        out.append((int(x), int(y), "wall", d, at))
                continue
            tol = TOL
            us = {a["unit"], b["unit"]}
            if "stairs" in us and "struct" in (ra, rb) and not a["prop"] and not b["prop"]:
                # a rail post let into the edge of a flight, a landing against a flight
                tol = 0.045 if "stair_rail" in us else 0.03
            best, at = 0.0, None
            if a["prop"] and b["prop"]:
                best, at = prop_prop(a, b)
            elif a["prop"] or b["prop"]:
                p, q = (a, b) if a["prop"] else (b, a)
                for pr in q["prims"]:
                    if _flush(pr, p):
                        continue
                    if (pr["bb"][0] < p["hi"]).all() and (pr["bb"][1] > p["lo"]).all():
                        d, w = points_depth(p["P"], pr)
                        if d > best:
                            best, at = d, w
            else:
                for p in a["prims"]:
                    if not ((p["bb"][0] < b["hi"]).all() and (p["bb"][1] > b["lo"]).all()):
                        continue
                    for q in b["prims"]:
                        if _flush(p, b) or _flush(q, a):
                            continue
                        d = prim_depth(p, q)
                        t = tol if tol > TOL else min(tol, max(0.5 * min(p["thin"], q["thin"]), 0.006))
                        if d > t and d + (tol - t) > best:
                            best = d + (tol - t)
                            at = (np.maximum(p["bb"][0], q["bb"][0]) + np.minimum(p["bb"][1], q["bb"][1])) / 2
            if best > tol:
                x, y = (j, i) if ra in ("struct", "lining") else (i, j)
                out.append((int(x), int(y), "wall" if "struct" in (ra, rb) else "item", best, at))
    return out


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument("--location", default="academy", help="academy or cell:<id of a portal room in interiors.json>")
    ap.add_argument("--json")
    ap.add_argument("--kinds", default="wall,item,window,float")
    ap.add_argument("--limit", type=int, default=2000)
    ap.add_argument("--strict", action="store_true",
                    help="also list parts of one piece of furniture that touch each other (joints: to read, not to fix)")
    ap.add_argument("--sample", help=argparse.SUPPRESS)
    args = ap.parse_args(argv)
    global STRICT
    STRICT = args.strict
    if args.sample:
        for n in args.sample.split(","):
            try:
                _sample(n)
            except Exception as e:  # noqa: BLE001
                print("!!", n, e)
        return 0
    kinds = set(args.kinds.split(","))
    t0 = time.time()
    blend.reset_scene()
    record(args.location)
    print(f"  built and recorded: {len(ITEMS)} items ({time.time() - t0:.0f} s)", flush=True)
    sam = prop_samples({it["prop"][0] for it in ITEMS if it["prop"]})
    items = []
    for it in ITEMS:
        if it["prop"]:
            nm, pos, yaw, sc = it["prop"]
            if nm not in sam:
                continue
            a = math.radians(yaw)
            R = np.array([[math.cos(a), -math.sin(a), 0], [math.sin(a), math.cos(a), 0], [0, 0, 1]]) * sc
            it["P"] = sam[nm] @ R.T + np.array(pos)
            it["lo"], it["hi"] = it["P"].min(0), it["P"].max(0)
        elif it["prims"]:
            V = np.concatenate([p["V"] for p in it["prims"]])
            it["lo"], it["hi"] = V.min(0), V.max(0)
        else:
            continue
        items.append(it)
    for it in items:
        it["role"] = role(it)
        for p in it["prims"]:
            _thin(p)
            p["wall"] = it["unit"] == "wall"
            p["floor"] = it["unit"] in ("floor_planks", "tatami") or it["func"] == "floor"
        if it["func"] == "_wing_facade_common":      # (_open_soffit removes the flat soffit over hollow storeys)
            it["prims"] = [p for p in it["prims"] if not (p["kind"] == "poly" and np.ptp(p["V"][:, 2]) < 1e-3)]
    items = [it for it in items if it["prop"] or it["prims"]]
    LO, HI = np.array([i["lo"] for i in items]), np.array([i["hi"] for i in items])
    print(f"  sampled ({time.time() - t0:.0f} s)", flush=True)
    found = []

    def add(kind, a, b, depth, at):
        found.append(dict(kind=kind, a=label(a), b=label(b) if isinstance(b, dict) else b, depth=round(depth, 3),
                          at=[round(float(v), 2) for v in at], chain=a["chain"][:5],
                          chain_b=b["chain"][:5] if isinstance(b, dict) else []))

    if kinds & {"wall", "item"}:
        import multiprocessing as mp
        n = min(4, os.cpu_count() or 1)
        _shared.update(items=items, LO=LO, HI=HI)
        with mp.get_context("fork").Pool(n) as pool:         # (the workers see the items through the fork)
            for res in pool.imap_unordered(_pairs, range(PARTS)):
                for x, y, kind, best, at in res:
                    add(kind, items[x], items[y], best, at)
        print(f"  pairs tested ({time.time() - t0:.0f} s)", flush=True)
    if "window" in kinds:
        for w in WINDOWS:
            a = math.radians(w["yaw"])
            u, n = np.array([math.cos(a), math.sin(a), 0]), np.array([-math.sin(a), math.cos(a), 0])
            c = np.array(w["c"])
            for side in ((1, -1) if w["door"] else (1,)):
                dep = 0.12
                cc = c + n * side * (w["t"] / 2 + dep / 2 + 0.004)
                hw, hh = w["w"] / 2 - 0.04, w["h"] / 2 - 0.04
                cor = np.array([cc + u * x * hw + n * y * dep / 2 + np.array([0, 0, z * hh])
                                for x in (-1, 1) for y in (-1, 1) for z in (-1, 1)])
                q = dict(V=cor, N=np.array([u, n, [0, 0, 1.0]]), kind="box")
                _thin(q)
                for i in np.nonzero(((LO < q["bb"][1]) & (HI > q["bb"][0])).all(1))[0]:
                    it = items[i]
                    partition = it["role"] == "struct" and not w["door"] and (
                        it["unit"] == "wall" or it["unit"] == "" and it["prims"][0]["mat"] in (A.IN_WALL, "M_AcademyWall")
                        and it["prims"][0]["kind"] == "box") and it["hi"][2] - it["lo"][2] > 1.0
                    if it["role"] in ("struct", "lining") and it["func"] != "rect_band" and not partition or it["unit"] in ("drapes", "blinds", "curtains", "radiator"):
                        continue
                    if it["prop"]:
                        P = it["P"]
                        m = (np.abs((P - cc) @ u) < hw) & (np.abs((P - cc) @ n) < dep / 2) & (np.abs(P[:, 2] - cc[2]) < hh)
                        if not m.any():
                            continue
                        z = P[m][:, 2]
                        d = min(z.max() - (cc[2] - hh), (cc[2] + hh) - z.min())
                        r = (P[m] - cc) @ u
                        d = min(d, hw + r.max(), hw - r.min())
                    else:
                        d = max((prim_depth(p, q) if min(p["bb"][1] - p["bb"][0]) > 0.02 else
                                 _cover(p, u, cc, hw, hh) * (prim_depth(p, q) > 0.0005)) for p in it["prims"])
                    if d > (0.05 if not w["door"] else 0.03):
                        add("window", it, "doorway" if w["door"] else "window", d, cc)
    if "float" in kinds:
        for i, it in enumerate(items):
            if not it["prop"] or it["lo"][2] < 0.5 and abs(it["lo"][0]) > 0 and it["func"] == "_academy_dressing":
                continue
            P, z = it["P"], it["lo"][2]
            foot = P[P[:, 2] < z + 0.02]
            grow = np.array([0.03, 0.03, 0.03])
            near = np.nonzero(((LO < it["hi"] + grow) & (HI > it["lo"] - grow)).all(1))[0]
            ok = False
            gap = 9.0
            for j in near:
                b = items[j]
                if b is it:
                    continue
                if b["prop"]:
                    Q = b["P"]
                    xy = (Q[:, 0] > foot[:, 0].min() - 0.02) & (Q[:, 0] < foot[:, 0].max() + 0.02) \
                        & (Q[:, 1] > foot[:, 1].min() - 0.02) & (Q[:, 1] < foot[:, 1].max() + 0.02)
                    if xy.any():
                        gap = min(gap, float(np.abs(Q[xy][:, 2] - z).min()))
                    continue
                for p in b["prims"]:
                    if not ((p["bb"][0] < it["hi"] + grow).all() and (p["bb"][1] > it["lo"] - grow).all()):
                        continue
                    d = P @ p["N"].T                    # any sample within 2.5 cm of the solid
                    out = np.maximum(np.maximum(p["lo"] - d, d - p["hi"]), 0.0).max(1)
                    gap = min(gap, float(out.min()))
                if gap < 0.025:
                    break
            ok = gap < 0.025
            if not ok:
                add("float", it, "nothing touches it", min(gap, 9.0), (it["lo"] + it["hi"]) / 2)
    groups = collections.defaultdict(list)
    for f in found:
        groups[(f["kind"], f["a"], f["b"])].append(f)
    cnt = collections.Counter(f["kind"] for f in found)
    print(f"findings: {dict(cnt)} in {len(groups)} places ({time.time() - t0:.0f} s)")
    for (k, a, b), l in sorted(groups.items(), key=lambda e: (e[0][0], -max(x["depth"] for x in e[1])))[:args.limit]:
        m = max(l, key=lambda x: x["depth"])
        print(f"[{k}] {len(l):4d}x {m['depth'] * 100:6.1f} cm  {a}  <>  {b}  at {m['at']}")
    if args.json:
        json.dump(found, open(args.json, "w"))
    print(f"CLIPPING: {len(found)}")
    return 1 if found else 0


def _cover(p, u, cc, hw, hh):
    d = (p["V"] - cc) @ u
    z = p["V"][:, 2] - cc[2]
    return max(0.0, min(min(d.max(), hw) - max(d.min(), -hw), min(z.max(), hh) - max(z.min(), -hh)))


def prop_prop(a, b):
    """Two props inside each other: samples of one that lie between samples of the other on both sides along all
    three axes (deeper than TOL), i.e. inside its body - robust for open, non-watertight game meshes."""
    best, at = 0.0, None
    for p, q in ((a, b), (b, a)):
        lo, hi = np.maximum(p["lo"], q["lo"]), np.minimum(p["hi"], q["hi"])
        if (hi - lo).min() < 0.004:
            return 0.0, None
        X = p["P"][((p["P"] > lo) & (p["P"] < hi)).all(1)]
        g = 0.04
        Q = q["P"][((q["P"] > lo - 0.3) & (q["P"] < hi + 0.3)).all(1)]
        if not len(X) or not len(Q):
            continue
        D = np.full(len(X), 9.0)
        for k in range(3):       # nearest sample of q before / behind along axis k, in the same 4 cm column
            o = [i for i in range(3) if i != k]

            def key(R):
                c = np.floor((R[:, o] - lo[o]) / g).astype(np.int64) + 64
                return (c[:, 0] * 100003 + c[:, 1]) * 1000.0 + (R[:, k] - lo[k] + 10.0)
            kq, kx = np.sort(key(Q)), key(X)
            j = np.searchsorted(kq, kx)
            up = np.where(j < len(kq), kq[np.minimum(j, len(kq) - 1)] - kx, np.inf)
            dn = np.where(j > 0, kx - kq[np.maximum(j - 1, 0)], np.inf)
            D = np.minimum(D, np.where((up < 100) & (dn < 100), np.minimum(up, dn), 0.0))
        i = int(D.argmax())
        if D[i] > best and D[i] < 9:
            best, at = float(D[i]), X[i]
    return best, at


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
