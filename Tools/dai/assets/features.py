"""
Natural landmarks that depend on the generated terrain: volcano crater (lava,
smoke, viewpoint), waterfall + spring stream, lake dressing, Sunset Point
cliffs viewpoint, beach furniture, forest spirit shrine.

These AssetSets are ABSOLUTE in height (aset.absolute = True): local XY is
relative to the location point, Z is world height sampled from the terrain.
"""

import math
import random

from mathutils import Vector

from . import AssetSet
from . import interior  # noqa: F401  (registers the M_Int* palette used by the dressing)
from .. import config as C
from .. import palette
from .. import terrain
from ..geo import MeshBuilder, TAU
from .props import blob, tube

palette.register({   # same entries as hotsprings.py (register() never overwrites, either module may load first)
    "M_NorenBlue": dict(kind="foliage", color=(0.10, 0.20, 0.52), rough=0.95, detail=None),
    "M_Bamboo":    dict(kind="opaque", color=(0.66, 0.62, 0.34), rough=0.55, detail=None),
    "M_RedFelt":   dict(kind="opaque", color=(0.72, 0.10, 0.10), rough=1.0, detail="Fabric", tiling=1.0),
})
palette.register({
    "M_Rope":      dict(kind="opaque", color=(0.62, 0.50, 0.32), rough=0.95, detail="Fabric", tiling=1.0),
})

_cache = {}


def _terrain():
    if "t" not in _cache:
        _cache["t"] = terrain.load_cached()
    return _cache["t"]


def H(x, y):
    hf = _terrain()[0]
    return float(hf(x, y))


def new_set(key):
    a = AssetSet(key)
    a.absolute = True
    a.origin = C.LOCATIONS[key]["pos"]
    return a


def L(a, wx, wy):
    """world XY -> local XY of the asset set"""
    return wx - a.origin[0], wy - a.origin[1]


def ground(a, wx, wy, dz=0.0):
    lx, ly = L(a, wx, wy)
    return (lx, ly, H(wx, wy) + dz)


def rot2(x, y, yaw_deg):
    c, s = math.cos(math.radians(yaw_deg)), math.sin(math.radians(yaw_deg))
    return x * c - y * s, x * s + y * c


def disk(mb, center, radius, mat, seg=32, z=None):
    cx, cy, cz = center
    pts = [(cx + math.cos(TAU * i / seg) * radius, cy + math.sin(TAU * i / seg) * radius, cz) for i in range(seg)]
    mb.poly(pts, mat)


def fence_line(a, pts_world, asset="SM_Fence_Wood", seg_len=4.0):
    """Place fence segments along a polyline of world XY points."""
    for i in range(len(pts_world) - 1):
        ax, ay = pts_world[i]
        bx, by = pts_world[i + 1]
        d = math.hypot(bx - ax, by - ay)
        n = max(1, int(round(d / seg_len)))
        yaw = math.degrees(math.atan2(by - ay, bx - ax))
        for k in range(n):
            t = (k + 0.5) / n
            wx, wy = ax + (bx - ax) * t, ay + (by - ay) * t
            a.prop(asset, ground(a, wx, wy), yaw)


# --------------------------------------------------------------------------- volcano
def build_volcano():
    a = new_set("volcano")
    info = _terrain()[3]["info"]["volcano"]
    lava_z = info["lava"]
    lava = a.mesh("Volcano_Lava_NoCol")
    disk(lava, (0, 0, lava_z), 62.0, "M_Lava", seg=40)
    # lava crust islands
    rnd = random.Random(4)
    for k in range(9):
        ang = rnd.uniform(0, TAU)
        r = rnd.uniform(8, 42)
        a.prop("SM_VolcanicRock_A", (math.cos(ang) * r, math.sin(ang) * r, lava_z - 1.2), rnd.uniform(0, 360),
               rnd.uniform(0.8, 1.8))
    a.light((0, 0, lava_z + 18), color=(1.0, 0.42, 0.12), intensity=200000.0, radius=260.0)
    a.light((0, 0, lava_z + 4), color=(1.0, 0.35, 0.1), intensity=60000.0, radius=90.0)
    a.emitter("smoke", (0, 0, info["rim"] + 2), scale=7.0, rate=1.0)
    a.emitter("smoke", (25, -15, lava_z + 3), scale=3.5, rate=0.6)
    a.audio("A_Volcano", (0, 0, info["rim"]), radius=420.0, volume=1.0)
    # fumaroles on the flanks
    vx, vy = C.VOLCANO_CENTER
    for ang, r in ((200, 230), (300, 260), (20, 210), (120, 250)):
        wx, wy = vx + math.cos(math.radians(ang)) * r, vy + math.sin(math.radians(ang)) * r
        p = ground(a, wx, wy, 0.5)
        a.emitter("steam", p, scale=1.6, rate=0.7)
        a.prop("SM_VolcanicRock_A", ground(a, wx + 3, wy + 2), ang, 1.2)
    # viewpoint at the end of the volcano trail
    vpx, vpy = C.VOLCANO_VIEW
    base = H(vpx, vpy)
    vp = a.mesh("Volcano_Viewpoint")
    lx, ly = L(a, vpx, vpy)
    dir_in = Vector((vx - vpx, vy - vpy, 0)).normalized()
    yaw = math.degrees(math.atan2(dir_in.y, dir_in.x))
    with vp.at((lx, ly, base), rot=yaw):
        vp.box((0, 0, -1.5), (8, 10, 3.2), "M_VolcanicRock")
        vp.railing([(4, -5, 0.1), (4, 5, 0.1)], 1.05, "M_RustMetal", post_spacing=1.25)
        vp.railing([(4, -5, 0.1), (-4, -5, 0.1)], 1.05, "M_RustMetal", post_spacing=1.25)
        vp.sign_board((-2.0, -4.0, 1.4), 2.6, 1.2, "M_LighthouseRed", "M_DarkMetal")
        # coin telescope at the railing, an emergency phone post, rope barrier posts
        vp.cylinder((3.2, 1.5, 0.1), 0.07, 1.05, "M_Metal", seg=8)
        with vp.at((3.2, 1.5, 1.25), rot_y=-12):
            vp.box((0, 0, 0), (0.55, 0.16, 0.16), "M_ShipStripe")
            vp.box((0.3, 0, 0), (0.08, 0.2, 0.2), "M_Black")
        vp.box((3.2, 1.5, 1.12), (0.2, 0.2, 0.12), "M_DarkMetal")
        vp.box((-3.4, 3.8, 1.0), (0.25, 0.25, 1.9), "M_LighthouseRed")
        vp.box((-3.4, 3.65, 1.4), (0.2, 0.06, 0.3), "M_AcademyYellow")
        vp.box((-3.4, 3.62, 1.35), (0.08, 0.04, 0.16), "M_Black")
        for k in range(4):
            vp.cylinder((3.0, -3.5 + 1.0 * k, 0.1), 0.05, 0.7, "M_AcademyYellow", seg=6)
    ox, oy = rot2(-2.0, -4.09, yaw)
    a.text("DANGER - ACTIVE VOLCANO", (lx + ox, ly + oy, base + 1.4), yaw, size=0.26, color=(1, 1, 1))
    ox, oy = rot2(-3.4, 3.6, yaw)
    a.text("SOS", (lx + ox, ly + oy, base + 1.62), yaw, size=0.1, color=(0.1, 0.1, 0.1))
    for (bx, by, byaw, asset) in ((-3.2, -1.2, 90.0, "SM_Bench"), (-3.4, -3.1, 0.0, "SM_TrashBin")):   # back edge
        ox, oy = rot2(bx, by, yaw)
        a.prop(asset, (lx + ox, ly + oy, base + 0.1), yaw + byaw + 180.0)
    ox, oy = rot2(-1.5, 0.0, yaw)
    a.special("camera", (lx + ox, ly + oy, base + 1.75), target=(lx + rot2(4.0, -1.0, yaw)[0],
              ly + rot2(4.0, -1.0, yaw)[1], base + 1.0), lens=20.0, label="volcano_view")
    a.interact("sign", (lx, ly, base + 1.7), yaw, title="Duel Academy Volcano",
               text="Still active! The crater glows at night and the hot springs below are heated by its magma. "
                    "Stay behind the railing.")
    a.special("clearing", (lx, ly, base), radius=10.0)
    _crater_summit(a, vpx, vpy, base, yaw)
    return a


def _crater_summit(a, vpx, vpy, base, yaw):
    """The last 30 m up to the crater rim are steeper than anyone can walk: a switchback stair of rough lava
    stone (risers <= 0.2 m, 1.6 m wide, rope rail on posts) climbs from the viewpoint deck to a lookout deck on
    the rim, where the volcano's fast-travel point is."""
    vx, vy = C.VOLCANO_CENTER
    st = a.mesh("Volcano_Summit")
    sn = a.mesh("Volcano_Summit_NoCol")
    cu, su = math.cos(math.radians(yaw)), math.sin(math.radians(yaw))

    def W(u, v):                     # frame (u towards the crater, v sideways) -> world xy
        return (vpx + u * cu - v * su, vpy + u * su + v * cu)

    def hmax(u, v, ru=0.5, rv=0.9):
        return max(H(*W(u + du, v + dv)) for du in (-ru, 0.0, ru) for dv in (-rv, 0.0, rv))

    def hmin(u, v, ru=0.5, rv=0.9):
        return min(H(*W(u + du, v + dv)) for du in (-ru, 0.0, ru) for dv in (-rv, 0.0, rv))

    r_vp = math.hypot(vpx - vx, vpy - vy)
    u_end = r_vp - (C.CRATER_RADIUS + 9.0)          # lookout deck centre 9 m outside the crater edge
    # zigzag legs climbing at ~33 deg off the contour (terrain gradient along a leg ~0.6, the stair's 0.67),
    # starting from the deck's side where the ground is level with it
    tread, width = 0.3, 1.8
    path = [(-2.6, 2.6), (0.0, 6.2)]          # from the middle of the deck, out over its side
    sgn = 1
    while path[-1][0] < u_end - 7.0:
        u0, v0 = path[-1]
        L_ = min(9.0, (u_end - 4.0 - u0) / 0.55)
        path.append((u0 + 0.55 * L_, v0 + sgn * 0.835 * L_))
        sgn = -sgn
    path.append((u_end - 3.2, 0.0))
    # treads along the polyline (landings at the corners). A tread is set into the slope: its height follows
    # the ground under its centre line (the uphill edge is cut into the hillside), never a riser over 0.2 m
    # (earlier treads are raised on stone instead)
    steps = []
    for i in range(len(path) - 1):
        (u0, v0), (u1, v1) = path[i], path[i + 1]
        n = max(1, int(math.hypot(u1 - u0, v1 - v0) / tread))
        for k in range(n):
            t = (k + 0.5) / n
            steps.append((u0 + (u1 - u0) * t, v0 + (v1 - v0) * t, math.atan2(v1 - v0, u1 - u0), i, k == 0))

    def h_centre(u, v, ang):
        ca, sa = math.cos(ang), math.sin(ang)
        return max(H(*W(u + ca * a_ - sa * b_, v + sa * a_ + ca * b_)) for a_ in (-0.15, 0.15) for b_ in (-0.25, 0.25))
    z = [h_centre(u, v, ang) + 0.12 for (u, v, ang, *_ ) in steps]
    z[0] = max(z[0], base + 0.1)
    for i in range(1, len(z)):
        z[i] = max(z[i], z[i - 1])
    z_top = max(hmax(u_end, 0.0, 3.0, 4.0) + 0.15, z[-1])
    z.append(z_top)
    for i in range(len(z) - 2, -1, -1):
        z[i] = max(z[i], z[i + 1] - 0.2)
    z = z[:-1]
    # level landings at the switchbacks: every tread within 1.3 m of a corner at one height (the highest of
    # them), then the risers re-limited round them
    corners = [path[i] for i in range(2, len(path) - 1)]
    land = [None] * len(steps)
    for ci, (cu_, cv_) in enumerate(corners):
        near = [j for j, s_ in enumerate(steps) if math.hypot(s_[0] - cu_, s_[1] - cv_) < 1.3]
        if near:
            top = max(z[j] for j in near)
            for j in near:
                z[j], land[j] = top, ci
    for _ in range(400):                      # only ever raises: iterate to the fixed point
        z_old = list(z)
        for i in range(1, len(z)):
            z[i] = max(z[i], z[i - 1])
        for i in range(len(z) - 2, -1, -1):
            z[i] = max(z[i], z[i + 1] - 0.2)
        for ci in range(len(corners)):
            near = [j for j in range(len(steps)) if land[j] == ci]
            if near:
                top = max(z[j] for j in near)
                for j in near:
                    z[j] = top
        if z == z_old:
            break
    for i in range(1, len(z)):
        if 0.0 < z[i] - z[i - 1] < 0.06:      # no sliver risers
            z[i] = z[i - 1]
    if z[0] - (base + 0.1) > 0.2:
        print(f"  !! volcano summit stair starts {z[0] - base - 0.1:.2f} m above the viewpoint deck")
    stone, cap = "M_VolcanicRock", "M_OnsenRock"
    for (u, v, ang, leg, corner), zz in zip(steps, z):
        x, y = W(u, v)
        lx, ly = L(a, x, y)
        lo = hmin(u, v) - 0.6
        with st.at((lx, ly, 0.0), rot=yaw + math.degrees(ang)):
            st.box((0.0, 0.0, (zz - 0.08 + lo) / 2), (tread + 0.02, width, zz - 0.08 - lo), stone, skip=("-z",))
            st.box((0.0, 0.0, zz - 0.04), (tread + 0.03, width + 0.06, 0.08), cap, skip=("-z",))
    for ci, (cu_, cv_) in enumerate(corners):    # landing slabs at the turns
        js = [j for j in range(len(steps)) if land[j] == ci]
        if not js:
            continue
        zz = z[js[0]]
        x, y = W(cu_, cv_)
        lx, ly = L(a, x, y)
        lo = hmin(cu_, cv_, 1.2, 1.2) - 0.6
        with st.at((lx, ly, 0.0), rot=yaw):
            st.box((0.0, 0.0, (zz - 0.08 + lo) / 2), (2.4, 2.4, zz - 0.08 - lo), stone, skip=("-z",))
            st.box((0.0, 0.0, zz - 0.04), (2.4, 2.4, 0.08), cap, skip=("-z",))
    self_steps = [(W(u, v), zz) for (u, v, *_), zz in zip(steps, z)]
    a.summit_steps = self_steps                # for the walkability check (Tools/people_check.py)
    # rope rail on iron posts along the downhill side of each leg (the uphill side is the cut slope)
    for i in range(len(path) - 1):
        (u0, v0), (u1, v1) = path[i], path[i + 1]
        ang = math.atan2(v1 - v0, u1 - u0)
        nu, nv = -math.sin(ang) * (width / 2 + 0.05), math.cos(ang) * (width / 2 + 0.05)
        idx = [j for j, s_ in enumerate(steps) if s_[3] == i]
        mu, mv = steps[idx[len(idx) // 2]][:2]
        side = 1 if H(*W(mu + nu, mv + nv)) < H(*W(mu - nu, mv - nv)) else -1
        pts = []
        for j in idx[2::4] + [idx[-1]]:
            u, v = steps[j][0] + side * nu, steps[j][1] + side * nv
            if any(math.hypot(u - cu_, v - cv_) < 1.9 for (cu_, cv_) in corners) or \
                    (i == 0 and abs(u) < 4.2 and abs(v) < 5.2):        # not on the landings / the deck
                continue
            x, y = W(u, v)
            lx, ly = L(a, x, y)
            pts.append((lx, ly, z[j]))
            st.box((lx, ly, z[j] + 0.5), (0.07, 0.07, 1.0), "M_RustMetal")
        for p0, p1 in zip(pts, pts[1:]):
            sn.beam((p0[0], p0[1], p0[2] + 0.95), (p1[0], p1[1], p1[2] + 0.95), 0.04, 0.04, "M_Rope")
    # the lookout deck on the rim
    ux, uy = W(u_end, 0.0)
    lx, ly = L(a, ux, uy)
    lo = min(hmin(u_end, 0.0, 3.0, 4.0), z_top) - 1.0
    with st.at((lx, ly, 0.0), rot=yaw):
        st.box((0.0, 0.0, (z_top - 0.1 + lo) / 2), (6.4, 8.4, z_top - 0.1 - lo), stone, skip=("-z",))
        st.box((0.0, 0.0, z_top - 0.05), (6.0, 8.0, 0.1), "M_PierWood", skip=("-z",))
        st.railing([(3.0, -4.0, z_top), (3.0, 4.0, z_top)], 1.05, "M_RustMetal", post_spacing=1.0)
        st.railing([(-3.0, 4.0, z_top), (3.0, 4.0, z_top)], 1.05, "M_RustMetal", post_spacing=1.0)
        st.railing([(-3.0, -4.0, z_top), (3.0, -4.0, z_top)], 1.05, "M_RustMetal", post_spacing=1.0)
        st.railing([(-3.0, -4.0, z_top), (-3.0, -1.0, z_top)], 1.05, "M_RustMetal", post_spacing=1.0)
        st.railing([(-3.0, 1.0, z_top), (-3.0, 4.0, z_top)], 1.05, "M_RustMetal", post_spacing=1.0)
        st.sign_board((-1.6, 3.6, z_top + 1.3), 2.4, 1.0, "M_LighthouseRed", "M_DarkMetal")
        st.cylinder((2.6, -2.2, z_top), 0.07, 1.05, "M_Metal", seg=8)        # coin telescope over the crater
        with st.at((2.6, -2.2, z_top + 1.2), rot_y=-25):
            st.box((0, 0, 0), (0.55, 0.16, 0.16), "M_ShipStripe")
            st.box((0.3, 0, 0), (0.08, 0.2, 0.2), "M_Black")
    ox, oy = rot2(-1.6, 3.49, yaw)
    a.text("CRATER RIM", (lx + ox, ly + oy, z_top + 1.45), yaw, size=0.3, color=(1, 1, 1))
    a.text(f"{z_top:.0f} m - DO NOT CLIMB THE RAILING", (lx + ox, ly + oy, z_top + 1.1), yaw, size=0.12,
           color=(1.0, 0.85, 0.3))
    ox, oy = rot2(-2.2, -3.4, yaw)
    a.prop("SM_Bench", (lx + ox, ly + oy, z_top), yaw)
    a.light((lx, ly, z_top + 3.0), color=(1.0, 0.6, 0.3), intensity=1500.0, radius=14.0, night_only=True)
    a.interact("sign", (lx + ox, ly + oy + 0.0, z_top + 1.0), yaw + 180.0, title="Crater Rim",
               text="The top of Duel Academy Volcano. The lava lake below never quite cools - on a still night you "
                    "can hear it bubble.")
    ox, oy = rot2(-0.5, 0.0, yaw)
    a.special("arrival", (lx + ox, ly + oy, z_top), yaw)
    a.special("clearing", (lx, ly, z_top), radius=8.0)


# --------------------------------------------------------------------------- waterfall
FALL_OUT = 8.0                  # metres from the lake's edge to where the falls hit the water


def rockfall(at, sheet):
    """What the falls have broken off the cliff: [(asset, along, across, sink, yaw, scale)] in metres from the crater
    towards the lake (`along` = 0 where the sheet hits the water) and to either side. Big blocks frame the sheet, lower
    ones lie under it, smaller ones line the water's edge. at(along, across) = the ground, sheet(along) = the height of
    the falling water: no stone under the sheet comes near it."""
    rnd = random.Random(57)
    tall = {"SM_Rock_A": 2.0, "SM_Rock_B": 0.68, "SM_Rock_C": 4.0, "SM_Rock_D": 1.65}
    rows = [      # asset, along from .. to, across from .. to (both sides), scale from .. to, how many
        ("SM_Rock_C", -17.0, -10.0, 8.5, 12.0, 0.95, 1.3, 4),
        ("SM_Rock_C", -9.0, -2.0, 9.5, 13.0, 0.6, 0.9, 4),
        ("SM_Rock_D", -14.0, -5.0, 0.0, 7.0, 1.0, 1.7, 6),
        ("SM_Rock_A", -13.0, -4.0, 6.5, 16.0, 0.9, 1.7, 10),
        ("SM_Rock_D", -9.0, -4.5, 8.0, 18.0, 0.8, 1.3, 6),
        ("SM_Rock_B", -16.0, -5.0, 0.0, 17.0, 0.9, 1.9, 14),
    ]
    out = []
    for asset, a0, a1, w0, w1, s0, s1, count in rows:
        for k in range(count):
            along, across = rnd.uniform(a0, a1), rnd.uniform(w0, w1) * (-1 if k % 2 else 1)
            scale, yaw = rnd.uniform(s0, s1), rnd.uniform(0.0, 360.0)
            # up the bank until it stands dry: the shaded side of a stone under water this clear is a black patch
            dry = C.LAKE_LEVEL + rnd.uniform(0.5, 1.4)
            while at(along, across) < dry and along > -20.0:
                along -= 0.25
            sink = (0.38 if asset == "SM_Rock_C" else 0.18) * tall[asset] * scale      # (C stands like a slab)
            if asset == "SM_Rock_D":            # flat: on the steep bank its lower edge hung in the air
                rim = 0.6 * scale
                low = min(at(along + rim * math.cos(TAU * q / 8), across + rim * math.sin(TAU * q / 8)) for q in range(8))
                sink += max(0.0, at(along, across) - low - 0.1)
            if abs(across) < 8.0 and at(along, across) - sink + tall[asset] * scale > sheet(along) - 1.5:
                continue
            out.append((asset, along, across, sink, yaw, scale))
    return out


def build_waterfall():
    a = new_set("waterfall")
    t = _terrain()
    info = t[3]["info"]
    pad_h = info["pads"]["waterfall"]
    wx0, wy0 = C.LOCATIONS["waterfall"]["pos"]
    lcx, lcy = C.LAKE_CENTER
    d = Vector((lcx - wx0, lcy - wy0, 0)).normalized()
    side = Vector((-d.y, d.x, 0))
    # walk from the pad centre towards the lake to find the lip and the plunge point
    lip = None
    bottom = None
    for i in range(0, 400):
        s = i * 0.5
        px, py = wx0 + d.x * s, wy0 + d.y * s
        h = H(px, py)
        if lip is None and h < pad_h - 0.6:
            lip = (s - 0.5, pad_h)
        if lip is not None and h <= C.LAKE_LEVEL + 0.3:
            bottom = s
            break
    if lip is None:
        lip = (22.0, pad_h)
    if bottom is None:
        bottom = lip[0] + 25.0
    s_lip = lip[0]
    drop = pad_h - C.LAKE_LEVEL
    # falling sheet: parabola from the lip, landing at `bottom`
    fall = a.mesh("Waterfall_Water_NoCol")
    rows = []
    n, columns = 56, 12         # (fine enough for the material to heave it about, see M_DA_Waterfall)
    # (0.8: it goes on through the surface, or its lower edge hangs in the air over the lake)
    # it leaps clear of the bank into the lake: `bottom` is the waterline, and a sheet that ends there falls on sand
    reach = max(bottom - s_lip, 4.0) + FALL_OUT
    for i in range(n + 1):
        tt = i / n
        out = s_lip - 2.0 + (reach + 2.0) * tt
        z = pad_h + 0.25 - (drop + 0.8) * max(0.0, (out - s_lip) / reach) ** 1.8 - (0.0 if out > s_lip else 0.0)
        width = 9.0 + 4.0 * tt
        across = [2.0 * k / columns - 1.0 for k in range(columns + 1)]
        rows.append([(out, c * width / 2, z - 0.6 * c * c * tt) for c in across])
    pts_rows = []
    for row in rows:
        pr = []
        for (o, w, z) in row:
            p = Vector((wx0, wy0, 0)) + d * o + side * w
            lx, ly = L(a, p.x, p.y)
            pr.append((lx, ly, z))
        pts_rows.append(pr)
    fall.grid_faces(pts_rows, "M_Waterfall", smooth=True)
    # spring stream across the pad to the lip
    back = Vector((wx0, wy0, 0)) - d * 16.0
    lipp = Vector((wx0, wy0, 0)) + d * (s_lip - 1.0)
    stream_pts = [back + (lipp - back) * (k / 8) + side * math.sin(k * 0.9) * 1.5 for k in range(9)]
    srow_l, srow_r = [], []
    for k, p in enumerate(stream_pts):
        w = 2.0 + 1.5 * k / 8
        l = p + side * w
        r = p - side * w
        srow_l.append((*L(a, l.x, l.y), pad_h + 0.18))
        srow_r.append((*L(a, r.x, r.y), pad_h + 0.18))
    fall.grid_faces([[srow_l[k], srow_r[k]] for k in range(9)], "M_LakeWater", smooth=False)
    # where it hits the water; the foam there is drawn by the lake's own surface (M_DA_Water, Plunge)
    pp = Vector((wx0, wy0, 0)) + d * (s_lip + reach)
    plx, ply = L(a, pp.x, pp.y)
    # the foot: without it the falls came down on a lawn with a strip of sand
    def under(along, across):
        q = pp + d * along + side * across
        return H(q.x, q.y)

    def sheet(along):
        return pad_h + 0.25 - (drop + 0.8) * max(0.0, (reach + along) / reach) ** 1.8
    for asset, along, across, sink, yaw, scale in rockfall(under, sheet):
        q = pp + d * along + side * across
        z = H(q.x, q.y) - sink
        if asset == "SM_Rock_D":         # it touches down with one corner first: that must reach the bank as well
            cx, cy = rot2(1.2 * scale, -2.05 * scale, yaw)
            z = min(z, H(q.x + cx, q.y + cy) - 0.05)
        a.prop(asset, (*L(a, q.x, q.y), z), yaw, scale)
    # rocks: spring source + lip boulders
    blx, bly = L(a, back.x, back.y)
    rocks = a.mesh("Waterfall_Rocks")
    blob(rocks, (blx, bly, pad_h + 1.5), 5.0, "M_Rock", seed=31, seg=12, rings=8, scale=(1.3, 1.0, 0.8), rough=0.4)
    for sgn in (-1, 1):
        q = lipp + side * sgn * 7.5
        qx, qy = L(a, q.x, q.y)
        blob(rocks, (qx, qy, pad_h + 1.0), 3.2, "M_Rock", seed=40 + sgn, seg=11, rings=7, scale=(1.0, 1.2, 1.0), rough=0.4)
    a.emitter("mist", (plx, ply, C.LAKE_LEVEL + 1.0), scale=3.0, rate=1.2)
    a.emitter("mist", (plx, ply, C.LAKE_LEVEL + 6.0), scale=2.0, rate=0.8)
    # the splash along the whole foot, a little in front of it, where one looks at it from
    for off in (-4.5, 0.0, 4.5):
        q = pp + side * off + d * 1.5
        qx, qy = L(a, q.x, q.y)
        a.emitter("mist", (qx, qy, C.LAKE_LEVEL + 0.4), scale=1.2, rate=1.0)
        a.emitter("spray", (qx, qy, C.LAKE_LEVEL + 0.1), scale=3.5, rate=2.0)
    a.audio("A_Waterfall", (plx, ply, C.LAKE_LEVEL + 3), radius=140.0)
    a.light((plx, ply, C.LAKE_LEVEL + 3.0), color=(0.6, 0.85, 1.0), intensity=3000.0, radius=30.0, night_only=True)
    a.special("waterfall", (plx, ply, C.LAKE_LEVEL), yaw=math.degrees(math.atan2(d.y, d.x)),
              lip=[*L(a, lipp.x, lipp.y), pad_h], height=drop)
    ap = Vector((wx0, wy0, 0)) + d * max(2.0, s_lip - 6.0) - side * 4.5
    a.special("arrival", (*L(a, ap.x, ap.y), pad_h), math.degrees(math.atan2(d.y, d.x)))
    a.interact("sign", (blx + side.x * 6, bly + side.y * 6, pad_h + 1.2), 0.0, title="Volcano Falls",
               text="Spring water warmed by the volcano tumbles into Academy Lake. Legend says duel spirits gather here.")
    return a


# --------------------------------------------------------------------------- lake
def build_lake():
    a = new_set("lake")
    rnd = random.Random(17)
    lcx, lcy = C.LAKE_CENTER
    rx, ry = C.LAKE_RADII
    ang0 = math.radians(C.LAKE_ROT)
    pads = a.mesh("Lake_LilyPads_NoCol")
    for k in range(70):
        th = rnd.uniform(0, TAU)
        rr = math.sqrt(rnd.uniform(0.55, 0.92))
        lx = math.cos(th) * rx * rr
        ly = math.sin(th) * ry * rr
        wx = lcx + lx * math.cos(ang0) - ly * math.sin(ang0)
        wy = lcy + lx * math.sin(ang0) + ly * math.cos(ang0)
        if H(wx, wy) > C.LAKE_LEVEL - 0.5:
            continue
        px, py = L(a, wx, wy)
        r = rnd.uniform(0.4, 0.9)
        disk(pads, (px, py, C.LAKE_LEVEL + 0.03), r, "M_LeavesBush", seg=9)
        if rnd.random() < 0.2:
            pads.sphere((px, py, C.LAKE_LEVEL + 0.12), 0.12, rnd.choice(["M_FlowerWhite", "M_FlowerRed"]), seg=6, rings=4)
    # reeds / grass along the shore
    for k in range(140):
        th = rnd.uniform(0, TAU)
        rr = rnd.uniform(1.0, 1.12)
        lx = math.cos(th) * rx * rr
        ly = math.sin(th) * ry * rr
        wx = lcx + lx * math.cos(ang0) - ly * math.sin(ang0)
        wy = lcy + lx * math.sin(ang0) + ly * math.cos(ang0)
        h = H(wx, wy)
        if h < C.LAKE_LEVEL - 0.3 or h > C.LAKE_LEVEL + 3.0:
            continue
        a.prop("SM_GrassClump_A", (*L(a, wx, wy), h), rnd.uniform(0, 360), rnd.uniform(1.0, 1.8))
    # benches along the lake walk
    for wx, wy, yaw in ((-30.0, 646.0, 10.0), (110.0, 606.0, 0.0), (232.0, 646.0, -30.0)):
        a.prop("SM_Bench", ground(a, wx, wy + 5.0), yaw + 180.0)
        a.special("clearing", ground(a, wx, wy + 5.0), radius=4.0)
    a.interact("sign", ground(a, -150.0, 712.0, 1.2), 0.0, title="Academy Lake",
               text="Fed by Volcano Falls. Rowing boats are available at the girls' dorm jetty - with permission.")
    a.prop("SM_Signpost", ground(a, -146.0, 712.0), 30.0)
    a.audio("A_Forest", (0, 0, C.LAKE_LEVEL + 5), radius=220.0, volume=0.6)
    # on the lake walk, looking over the water (at the walk's beginning by the sign one is still outside the lake's zone)
    a.special("arrival", ground(a, -42.5, 646.3), math.degrees(math.atan2(lcy - 646.3, lcx + 42.5)))
    return a


# --------------------------------------------------------------------------- cliffs (Sunset Point)
def build_cliffs():
    a = new_set("cliffs")
    end = C.PATHS[[p["id"] for p in C.PATHS].index("to_cliffs")]["pts"][-1]
    ex, ey = end
    base = H(ex, ey)
    # find the sea direction: steepest descent towards the west
    dpl = a.mesh("Cliffs_Viewpoint")
    lx, ly = L(a, ex, ey)
    yaw = -90.0   # frame rotated so local -Y points west, over the sea
    with dpl.at((lx, ly, base), rot=yaw):
        dpl.box((0, -3, -0.6), (10, 8, 1.4), "M_PierWood")
        for x in (-4.6, 4.6):
            for y in (-6.6, 0.6):
                dpl.box((x, y, -3.0), (0.3, 0.3, 5.0), "M_DarkWood")
        dpl.railing([(-5, -7, 0.1), (5, -7, 0.1)], 1.05, "M_DarkWood", post_spacing=1.25)
        dpl.railing([(-5, -7, 0.1), (-5, 0.5, 0.1)], 1.05, "M_DarkWood", post_spacing=1.25)
        dpl.railing([(5, -7, 0.1), (5, 0.5, 0.1)], 1.05, "M_DarkWood", post_spacing=1.25)
        # coin binoculars
        dpl.cylinder((2.5, -5.8, 0.1), 0.08, 1.1, "M_Metal", seg=8)
        with dpl.at((2.5, -5.8, 1.3), rot_x=10):
            dpl.box((0, 0, 0), (0.42, 0.3, 0.22), "M_ShipStripe")
            for sx in (-0.1, 0.1):
                dpl.cylinder((sx, -0.15, 0), 0.07, 0.25, "M_Black", seg=8)
        # info board about the view, flower planters at the deck corners, a lifebuoy post
        dpl.sign_board((-3.2, -6.4, 0.95), 1.2, 0.7, "M_PierWood", "M_DarkWood", posts=False)
        dpl.box((-3.8, -6.4, 0.52), (0.08, 0.08, 0.84), "M_DarkWood")
        dpl.box((-2.6, -6.4, 0.52), (0.08, 0.08, 0.84), "M_DarkWood")
        for (x, y) in ((-4.3, 0.0), (4.3, 0.0)):
            dpl.box((x, y, 0.35), (0.7, 0.7, 0.5), "M_DarkWood")
            dpl.box((x, y, 0.61), (0.6, 0.6, 0.04), "M_Soil")
            for k in range(5):
                dpl.sphere((x - 0.2 + 0.1 * k, y + (0.1 if k % 2 else -0.1), 0.7), 0.09,
                           ("M_LighthouseRed", "M_AcademyYellow")[k % 2], seg=6, rings=4)
    for bx in (-2.0, 2.0):
        ox, oy = rot2(bx, -3.0, yaw)
        a.prop("SM_Bench", (lx + ox, ly + oy, base + 0.1), yaw)
    for (px_, py_, asset, pyaw) in ((3.3, 0.1, "SM_TrashBin", 0.0), (4.2, -2.0, "SM_LampPost", 0.0)):
        ox, oy = rot2(px_, py_, yaw)
        a.prop(asset, (lx + ox, ly + oy, base + 0.1), yaw + pyaw)
    ox, oy = rot2(-3.2, -6.47, yaw)
    a.text("SUNSET POINT", (lx + ox, ly + oy, base + 1.1), yaw, size=0.12, color=(0.95, 0.9, 0.7))
    a.text("Domino City  ->  W 40 km", (lx + ox, ly + oy, base + 0.9), yaw, size=0.07, color=(0.95, 0.9, 0.7))
    ox, oy = rot2(0.0, 0.0, yaw)
    tx, ty = rot2(0.0, -7.0, yaw)
    a.special("camera", (lx + ox, ly + oy, base + 1.75), target=(lx + tx, ly + ty, base + 0.8), lens=20.0,
              label="sunset_point")
    ox, oy = rot2(-5.4, 1.5, yaw)          # (beside the way: 1.9 m further in stood right on the story's mark)
    a.interact("sign", (lx + ox, ly + oy, base + 1.4), yaw + 180.0, title="Sunset Point",
               text="The best sunset on the island. On a clear day you can almost see Domino City.")
    a.prop("SM_Signpost", (lx + ox, ly + oy, H(ex + ox, ey + oy)), yaw + 180.0)
    a.audio("A_Ocean", (lx - 30, ly, base - 10), radius=150.0)
    a.audio("A_Wind", (lx, ly, base + 5), radius=80.0, volume=0.5)
    a.special("clearing", (lx, ly, base), radius=12.0)
    ox, oy = rot2(0.0, -1.0, yaw)
    a.special("arrival", (lx + ox, ly + oy, base + 0.1), yaw - 90.0)
    return a


# --------------------------------------------------------------------------- beach
def build_beach():
    a = new_set("beach")
    rnd = random.Random(8)
    seg = C.BEACH_SEGMENT
    spots = []
    for i in range(len(seg) - 1):
        ax, ay = seg[i]
        bx, by = seg[i + 1]
        for k in range(3):
            t = (k + 0.5) / 3
            px, py = ax + (bx - ax) * t, ay + (by - ay) * t
            # move inland/outward until we are on dry sand (1.2 .. 3.5 m)
            cx, cy = 300.0, -200.0
            dirv = Vector((cx - px, cy - py, 0)).normalized()
            for s in range(0, 200):
                h = H(px, py)
                if h > 1.4:
                    break
                px += dirv.x
                py += dirv.y
            if 1.0 < H(px, py) < 6.0:
                spots.append((px, py, math.degrees(math.atan2(-dirv.y, -dirv.x))))
    # keep the umbrella spots clear of the lifeguard tower, the volleyball net and the duel court
    busy = []
    if spots:
        m_ = spots[len(spots) // 2]
        busy = [(m_[0] + 12, m_[1] + 6, 7.0), spots[min(len(spots) - 1, len(spots) // 2 + 2)][:2] + (10.0,),
                spots[max(0, len(spots) // 2 - 2)][:2] + (13.0,)]
    for i, (px, py, yaw_sea) in enumerate(spots):
        if any(math.hypot(px - bx_, py - by_) < r_ for (bx_, by_, r_) in busy):
            continue
        lx, ly = L(a, px, py)
        z = H(px, py)
        a.prop("SM_BeachUmbrella", (lx, ly, z), rnd.uniform(0, 360))
        for s in (-1, 1):
            cxp = lx + math.cos(math.radians(yaw_sea + 90)) * 1.4 * s
            cyp = ly + math.sin(math.radians(yaw_sea + 90)) * 1.4 * s
            # on a steep beach it lies on the slope, not level with its legs in the air (its length runs towards the sea)
            wx, wy = px + cxp - lx, py + cyp - ly
            ux, uy = 0.6 * math.cos(math.radians(yaw_sea)), 0.6 * math.sin(math.radians(yaw_sea))
            lean = math.degrees(math.atan2(H(wx - ux, wy - uy) - H(wx + ux, wy + uy), 1.2))
            a.prop("SM_BeachChair", (cxp, cyp, H(wx, wy)), yaw_sea + 90, lean=lean if abs(lean) > 8.0 else 0.0)
        a.special("clearing", (lx, ly, z), radius=5.0)
    # lifeguard tower + volleyball net near the middle of the beach
    if spots:
        mx, my, yaw_sea = spots[len(spots) // 2]
        mx2, my2, _ = spots[min(len(spots) - 1, len(spots) // 2 + 2)]
        lg = a.mesh("Beach_Lifeguard")
        lx, ly = L(a, mx + 12, my + 6)
        z = H(mx + 12, my + 6)
        with lg.at((lx, ly, z), rot=yaw_sea + 90):
            for x in (-1.2, 1.2):
                for y in (-1.2, 1.2):
                    lg.beam((x, y, -0.5), (x * 0.8, y * 0.8, 3.0), 0.15, 0.15, "M_WindowFrame")
            lg.box((0, 0, 3.05), (2.6, 2.6, 0.15), "M_Wood")
            # railing open at the top of the stair (land side, +y)
            lg.railing([(-0.5, 1.3, 3.1), (-1.3, 1.3, 3.1), (-1.3, -1.3, 3.1), (1.3, -1.3, 3.1), (1.3, 1.3, 3.1),
                        (0.5, 1.3, 3.1)], 1.0, "M_WindowFrame")
            # sun roof 2.15 m over the deck (it used to be 1.3 m - nobody could stand up there)
            lg.box((0, 0, 5.3), (2.6, 2.6, 0.08), "M_LighthouseRed")
            lg.box((0, 0, 5.36), (2.2, 2.2, 0.06), "M_AcademyYellow")
            for x in (-1.1, 1.1):
                for y in (-1.1, 1.1):
                    lg.box((x, y, 4.2), (0.08, 0.08, 2.2), "M_WindowFrame")
            # stair: 17 risers of 0.184 m on 0.27 m treads, open stringers + handrails, up to the deck edge
            n_, rise_, run_ = 17, 3.125 / 17, 0.27
            y0_ = 1.3 + n_ * run_
            for i in range(n_):
                zt = rise_ * (i + 1)
                lg.box((0, y0_ - run_ * (i + 0.5), zt - 0.025), (0.9, run_ + 0.02, 0.05), "M_Wood")
            for sx_ in (-1, 1):
                lg.beam((sx_ * 0.48, y0_ + 0.05, -0.1), (sx_ * 0.48, 1.3, 3.05), 0.06, 0.22, "M_WindowFrame")
                lg.beam((sx_ * 0.5, y0_, 0.95), (sx_ * 0.5, 1.3, 3.125 + 0.95), 0.05, 0.05, "M_WindowFrame")
                for k in range(0, n_ + 1, 4):
                    lg.box((sx_ * 0.5, y0_ - run_ * k, rise_ * k + 0.47), (0.04, 0.04, 0.95), "M_WindowFrame")
            # rescue board leaning on the legs, a sand-anchored flag on each side
            with lg.at((1.45, 0.3, 0.0), rot_y=-12):
                lg.box((0, 0, 1.2), (0.08, 0.6, 2.4), "M_LighthouseRed")
                lg.box((0.045, 0, 1.2), (0.01, 0.25, 2.2), "M_RaTrim")
        # the lookout itself is an open platform (no hut, 1.3 m under the sun roof) - dressed for duty:
        # lifeguard chair facing the sea, radio on a side table, lifebuoy on the railing, binoculars
        tyaw = yaw_sea + 90
        ty = math.radians(tyaw)

        def P(px, py, pz):
            return (lx + px * math.cos(ty) - py * math.sin(ty), ly + px * math.sin(ty) + py * math.cos(ty), z + pz)
        deck = 3.125
        a.prop("SM_Int_WoodChair", P(-0.2, 0.2, deck), tyaw)
        a.prop("SM_Int_SideTable", P(0.75, 0.55, deck), tyaw)
        a.prop("SM_Int_Radio", P(0.75, 0.55, deck + 0.55), tyaw + 15)
        a.prop("SM_Int_Lifebuoy", P(-1.4, -0.3, deck + 0.25), tyaw - 90)
        a.prop("SM_Int_Bucket", P(0.9, -0.9, deck), tyaw)
        lgd = a.mesh("Beach_Lifeguard_NoCol")
        with lgd.at((lx, ly, z), rot=tyaw):
            with lgd.at((0.45, -1.3, deck + 0.99), rot=8):
                for sx in (-0.045, 0.045):
                    with lgd.at((sx, 0, 0), rot_x=90):
                        lgd.cylinder((0, 0, -0.08), 0.035, 0.16, "M_Black", seg=8)
                lgd.box((0, 0, 0), (0.05, 0.06, 0.03), "M_Black")
            lgd.box((-0.2, 0.2, deck + 0.47), (0.55, 0.5, 0.05), "M_LighthouseRed")      # seat cushion
            lgd.box((0, -1.32, deck + 0.6), (1.2, 0.02, 0.3), "M_LighthouseRed")           # sign board
            lgd.cylinder((1.15, -1.15, deck + 1.0), 0.015, 1.2, "M_WindowFrame", seg=6)    # flag pole
            lgd.box((1.15, -1.0, deck + 1.95), (0.02, 0.3, 0.22), "M_AcademyYellow")
        tx, ty2, tz = P(0, -1.345, deck + 0.53)
        a.text("LIFEGUARD", (tx, ty2, tz), tyaw, size=0.16, color=(1, 1, 1))
        a.light(P(0, 0, 4.1), color=(1.0, 0.9, 0.7), intensity=800.0, radius=6.0, night_only=True)
        with lgd.at((lx, ly, z), rot=tyaw):
            # on duty: megaphone, first-aid case, rescue tube, towel over the rail, water bottle, the board
            with lgd.at((-1.0, -0.9, deck), rot=30):
                lgd.cylinder((0, 0, 0.0), 0.11, 0.28, "M_RaTrim", seg=10, radius_top=0.05)
                lgd.box((0, 0.08, 0.1), (0.04, 0.1, 0.12), "M_Black")
            lgd.box((0.95, 0.95, deck + 0.12), (0.4, 0.25, 0.24), "M_RaTrim")
            lgd.box((0.95, 0.825, deck + 0.14), (0.12, 0.005, 0.04), "M_LighthouseRed")
            lgd.box((0.95, 0.825, deck + 0.14), (0.04, 0.005, 0.12), "M_LighthouseRed")
            lgd.box((-0.6, 1.0, deck + 0.06), (0.95, 0.15, 0.12), "M_LighthouseRed")
            lgd.box((1.32, 0.2, deck + 0.8), (0.04, 0.6, 0.4), "M_IntFabricBlue")
            lgd.cylinder((0.6, 0.65, deck + 0.55), 0.035, 0.22, "M_IntGlassClear", seg=8)
            lgd.box((-1.32, 0.6, deck + 0.75), (0.03, 0.7, 0.5), "M_Black")
            lgd.box((-1.33, 0.6, deck + 0.75), (0.02, 0.62, 0.42), "M_IntChalkboard")
            for (fx, m) in ((1.2, "M_LighthouseRed"), (-1.2, "M_AcademyYellow")):
                lgd.box((fx, -1.3, deck + 1.25), (0.02, 0.35, 0.25), m)
        a.text("WATER 26 C", P(-1.36, 0.6, deck + 0.85), tyaw - 90, size=0.06, color=(1, 1, 1))
        a.text("WAVES LOW", P(-1.36, 0.6, deck + 0.72), tyaw - 90, size=0.06, color=(1, 1, 1))
        a.light(P(0, 0, deck + 2.0), color=(1.0, 0.92, 0.8), intensity=600.0, radius=5.0)
        a.special("camera", P(-0.9, 0.95, deck + 1.65), target=P(0.6, -1.2, deck + 0.6), lens=16.0, label="lookout")
        a.special("clearing", (lx, ly, z), radius=6.0)
        net = a.mesh("Beach_Volleyball")
        nx, ny = L(a, mx2, my2)
        nz = H(mx2, my2)
        with net.at((nx, ny, nz), rot=yaw_sea):
            for y in (-4.5, 4.5):
                net.cylinder((0, y, -0.5), 0.06, 3.0, "M_Metal", seg=8)
            net.box((0, 0, 1.95), (0.02, 9.0, 0.9), "M_WindowFrame")
        a.special("clearing", (nx, ny, nz), radius=9.0)
        # beach duel court marked with rope posts
        bx, by, _ = spots[max(0, len(spots) // 2 - 2)]
        dx, dy = L(a, bx, by)
        dz = H(bx, by)
        court = a.mesh("Beach_DuelCourt_NoCol")
        with court.at((dx, dy, dz + 0.05), rot=yaw_sea):
            for (x0, y0, x1, y1) in ((-6, -10, 6, -10), (6, -10, 6, 10), (6, 10, -6, 10), (-6, 10, -6, -10)):
                court.beam((x0, y0, 0), (x1, y1, 0), 0.12, 0.02, "M_DuelFieldGlow")
        a.interact("duel_field", (dx, dy, dz), yaw_sea, title="Beach Duel Court",
                   text="Sand, sun and a holographic duel. What else do you need?")
        a.special("clearing", (dx, dy, dz), radius=13.0)
    a.interact("sign", ground(a, 640.0, -760.0, 1.2), 0.0, title="South-East Beach",
               text="White sand and warm water. No duelling in the water, please.")
    a.audio("A_Ocean", (0, 0, 2), radius=260.0)
    return a


# --------------------------------------------------------------------------- forest shrine
def build_forest():
    a = new_set("forest")
    wx, wy = 712.0, 348.0
    base = H(wx, wy)
    lx, ly = L(a, wx, wy)
    sh = a.mesh("Forest_Shrine")
    with sh.at((lx, ly, base), rot=-40):
        sh.box((0, 0, -0.8), (9, 9, 1.6), "M_OnsenRock")
        sh.stairs((0, -6.0, -0.8), 90, 3.0, 5, 0.16, 0.3, "M_OnsenRock")      # 5 x 0.16 m risers, 0.3 m treads
        # small wooden shrine
        sh.box((0, 1.5, 0.6), (3.0, 2.4, 1.2), "M_DarkWood")
        sh.box((0, 1.5, 1.5), (2.6, 2.0, 0.6), "M_Wood")
        sh.gable_roof((0, 1.5, 1.8), 3.0, 2.4, 1.1, "M_OldRoof", overhang=0.6, thick=0.15, gable_mat="M_DarkWood")
        sh.box((0, 0.28, 1.0), (0.9, 0.05, 0.9), "M_Gold")
        # the shrine is a tiny hokora (1.8 m to the eaves) - no room inside; offerings in front of it:
        # offering box, cards left for luck, two candles
        sh.box((0, -0.45, 0.3), (0.9, 0.5, 0.6), "M_DarkWood")
        for k in range(5):
            sh.box((-0.32 + 0.16 * k, -0.45, 0.61), (0.06, 0.5, 0.03), "M_Wood")
        for k, (cx, rot) in enumerate(((-0.25, 10), (0.05, -6), (0.3, 22))):
            with sh.at((cx, 0.12, 0.002), rot=rot):
                sh.box((0, 0, 0.004), (0.065, 0.09, 0.008 + 0.006 * k), "M_CardBack")
        for x in (-1.0, 1.0):
            sh.cylinder((x, -0.2, 0.0), 0.03, 0.22, "M_WindowFrame", seg=6)
            sh.cone((x, -0.2, 0.225), 0.02, 0.06, "M_LampGlow", seg=5)
        # gate posts
        for x in (-1.8, 1.8):
            sh.cylinder((x, -3.6, 0.0), 0.16, 3.4, "M_LighthouseRed", seg=10)
        sh.box((0, -3.6, 3.25), (4.8, 0.3, 0.3), "M_LighthouseRed")
        sh.box((0, -3.6, 2.7), (4.0, 0.2, 0.2), "M_LighthouseRed")
    # sacred rope with paper streamers on the shrine front, a bell rope, fox guardians, a water basin,
    # an ema rack where students hang cards instead of wooden plaques, a broom, leaves (no collision; the stone
    # and the timber among them belong to the shrine's own mesh, or one walked through them)
    shn = a.mesh("Forest_Shrine_NoCol")
    with shn.at((lx, ly, base), rot=-40):
        with shn.at((0, 0, -0.22)):                              # (hung under the eaves, not through the roof)
            for (x0_, x1_) in ((-1.45, 0.0), (0.0, 1.45)):
                shn.beam((x0_, 0.24, 1.75 if x0_ < 0 else 1.62), (x1_, 0.24, 1.62 if x0_ < 0 else 1.75), 0.08, 0.08, "M_Bamboo")
            for k, x in enumerate((-0.9, -0.3, 0.3, 0.9)):
                for j in range(3):
                    shn.box((x + (0.03 if j % 2 else -0.03), 0.22, 1.5 - 0.09 * j), (0.07, 0.006, 0.09), "M_ShojiPaper")
            shn.cylinder((0.0, 0.18, 1.32), 0.02, 0.32, "M_RedFelt", seg=6)
            shn.sphere((0.0, 0.18, 1.62), 0.09, "M_Gold", seg=10, rings=6)
            for k in range(3):
                shn.cylinder((0.0, 0.16 - 0.005 * k, 0.55 + 0.25 * k), 0.025, 0.25, ("M_RedFelt", "M_ShojiPaper", "M_NorenBlue")[k],
                             seg=6)
        for sx in (-1, 1):                                       # kitsune on plinths
            fox = dict(offset=(sx * 1.6, -1.6, 0.0), rot=180 + sx * 15)
            with sh.at((lx, ly, base), rot=-40), sh.at(**fox), shn.at(**fox):
                sh.box((0, 0, 0.3), (0.45, 0.45, 0.6), "M_OnsenRock")
                sh.box((0, 0.02, 0.8), (0.22, 0.34, 0.4), "M_RaTrim")
                sh.box((0, -0.12, 1.05), (0.16, 0.18, 0.16), "M_RaTrim")
                for e in (-1, 1):
                    shn.cone((e * 0.05, -0.1, 1.13), 0.03, 0.09, "M_RaTrim", seg=4)
                shn.beam((0, 0.18, 0.62), (0.05, 0.3, 0.95), 0.06, 0.06, "M_RaTrim")
                shn.box((0, -0.14, 0.82), (0.24, 0.02, 0.14), "M_RedFelt")    # bib
        with sh.at((lx, ly, base), rot=-40), sh.at((-2.6, -2.6, 0.0)), shn.at((-2.6, -2.6, 0.0)):      # chozubachi
            sh.box((0, 0, 0.35), (0.9, 0.55, 0.7), "M_OnsenRock")
            for k in range(2):
                with shn.at((-0.2 + 0.3 * k, 0.0, 0.72), rot=15):
                    shn.cylinder((0, 0, 0), 0.045, 0.06, "M_Bamboo", seg=8)
                    shn.box((0.18, 0, 0.04), (0.32, 0.02, 0.02), "M_Bamboo")
        with sh.at((lx, ly, base), rot=-40), sh.at((2.6, -2.2, 0.0), rot=-10), shn.at((2.6, -2.2, 0.0), rot=-10):  # ema rack
            for sx in (-1, 1):
                sh.box((sx * 0.6, 0, 0.75), (0.08, 0.08, 1.5), "M_DarkWood")
            sh.box((0, 0, 1.45), (1.4, 0.1, 0.08), "M_DarkWood")
            sh.box((0, 0, 1.12), (1.2, 0.04, 0.03), "M_DarkWood")
            for k in range(7):
                with shn.at((-0.48 + 0.16 * k, -0.04, 1.32 - 0.31 * (k % 2)), rot_y=(k % 3 - 1) * 6):
                    shn.box((0, 0, -0.06), (0.11, 0.01, 0.15), "M_CardBack" if k % 2 else "M_Wood")
        with shn.at((1.7, 0.4, 0.0), rot=70):                   # bamboo broom against the shrine
            shn.beam((0, 0, 0.0), (0, 0.25, 1.3), 0.03, 0.03, "M_Bamboo")
            shn.box((0, -0.05, 0.12), (0.3, 0.08, 0.25), "M_Bamboo")
        rnd_ = random.Random(40)
        for k in range(30):                                     # fallen leaves on the stone platform
            shn.box((rnd_.uniform(-4.0, 4.0), rnd_.uniform(-4.0, 4.0), 0.004), (0.08, 0.05, 0.004),
                    rnd_.choice(("M_AcademyYellow", "M_RedFelt", "M_Wood")))
    c = math.cos(math.radians(-40))
    s = math.sin(math.radians(-40))
    for x in (-2.5, 2.5):
        px, py = lx + x * c - (-1.2) * s, ly + x * s + (-1.2) * c
        a.prop("SM_StoneLantern", (px, py, base), -40)
    a.light((lx, ly, base + 2.0), color=(0.55, 0.85, 1.0), intensity=1500.0, radius=12.0, night_only=True)
    cx_, cy_ = rot2(1.2, -3.2, -40)
    tx_, ty_ = rot2(0.0, 0.6, -40)
    a.special("camera", (lx + cx_, ly + cy_, base + 1.6), target=(lx + tx_, ly + ty_, base + 0.8), lens=22.0,
              label="shrine")
    a.emitter("mist", (lx, ly, base + 0.5), scale=1.5, rate=0.5)
    a.interact("sign", (lx - 3.0 * s, ly + 3.0 * c, base + 1.0), -40, title="Forest Shrine",
               text="A tiny shrine hidden in the woods. Students leave their favourite cards here for luck - "
                    "some swear the cards whisper back.")
    a.special("clearing", (lx, ly, base), radius=10.0)
    ox, oy = rot2(0.0, -8.6, -40.0)                  # at the foot of the shrine steps, facing the hokora
    a.special("arrival", ground(a, wx + ox, wy + oy), 50.0)
    a.audio("A_Forest", (lx, ly, base + 4), radius=200.0)
    return a


PLACEMENTS = {
    "volcano": build_volcano,
    "waterfall": build_waterfall,
    "lake": build_lake,
    "cliffs": build_cliffs,
    "beach": build_beach,
    "forest": build_forest,
}
