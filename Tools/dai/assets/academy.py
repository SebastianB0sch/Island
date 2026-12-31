"""
Duel Academy - the main academy building and the fountain plaza in front of it.

Placements
  academy : Grand Duel Arena (16-sided drum + stepped blue pyramid with a glass/gold apex),
            entrance hall with a colossal portico, classroom wings, end pavilions with four
            obelisk towers and a rear annex.  Walkable route:
            steps -> portico -> lobby (card shop east, reception west) -> arena portal ->
            arena floor -> duel field / aisles -> stands -> upper concourse.
  plaza   : fountain courtyard with gardens, flagpoles, direction board and the south
            entrance gate where the harbor road arrives.

Local space: metres, origin = footprint centre on finished ground (z=0), front faces -Y.
Everything here is an original, anime-inspired interpretation (no official blueprints).
"""

import math
import random
from contextlib import contextmanager

from . import AssetSet
from . import with_travel
from . import interior as K
from . import detail as DTL       # (DT is the drum wall thickness here)
from . import fountain as FT
from .. import palette

palette.register({
    "M_AcademyStone":   dict(kind="opaque", color=(0.80, 0.78, 0.73), rough=0.8, detail="Concrete", tiling=0.25),
    "M_CardPackBlue":   dict(kind="opaque", color=(0.18, 0.35, 0.85), rough=0.35, metallic=0.3, detail=None),
    "M_CardPackPurple": dict(kind="opaque", color=(0.50, 0.22, 0.72), rough=0.35, metallic=0.3, detail=None),
    "M_PlazaLawn":      dict(kind="opaque", color=(0.30, 0.52, 0.18), rough=0.95, detail="Grass", tiling=1.0),
})

D2R = math.pi / 180.0
SQ2 = math.sqrt(2.0)

# ---------------------------------------------------------------------------- layout constants
FLOOR = 2.0                       # lobby / portico / arena floor (10 steps x 0.2 m)
DC = (0.0, 15.0)                  # drum (arena) centre
DR = 38.0                         # drum outer vertex radius (16-gon)
DA0 = 11.25                       # first vertex angle -> flat faces centred on 0/90/180/270
DT = 1.2                          # drum wall thickness
COS_H = math.cos(11.25 * D2R)
DAPO = DR * COS_H                 # outer apothem (37.27)
DIN = DAPO - DT                   # inner apothem (36.07)
DRIN = DIN / COS_H                # inner vertex radius (36.78)
DH = 32.0                         # drum parapet top
ROOF_Z = 30.0                     # arena ceiling (underside of roof slab)
OCULUS = 9.0                      # half size of the square oculus / pyramid shaft
LY0, LY1 = -66.0, DC[1] - DAPO    # lobby block front / back (back = drum south face plane)
LX = 30.0                         # lobby block half width
LWALL = 1.0
LTOP = 18.5                       # lobby wall top (hip roof eave)
LCEIL = 16.5                      # lobby ceiling
FIELD = (24.0, 14.0, 0.5)         # duel field size / height
T_N, T_R0, T_D, T_RISE = 15, 20.0, 0.9, 0.45   # arena tiers
DUEL_W, DUEL_H = 4.4, 4.2         # duelist gate (arena -> waiting room; 0.2 m under the 4.4 m ceiling)
PORTAL_H = 2.9                    # wing / pavilion side portals: the leaves clear the corridor ceiling beams (2.98 m)
# classroom wings (east coords; the west wing is the mirror image)
WY0, WY1, WXO = 2.0, 28.0, 88.5
W_TOP = 10.9                      # top of the hollow part of the wings (lid underside = W_CEIL)
W_CEIL = 10.6
CORR_Y = (2.4, 7.0)               # wing corridor (inside faces)
DR_X = (37.77, 47.5)              # duelist waiting room
HALL_A = (47.8, 67.75)
HALL_B = (68.05, 87.85)
HALL_Y = (7.3, 27.6)
EB_TOP = 6.4                      # end blocks / annex: ground floor ceiling
CZ, CZ_UP = 5.3, 5.75             # suspended ceiling of the ground storey rooms (3.3 m) / its window recess
UF = 6.6                          # upper storey floor (end pavilions, wing gallery, annex)
UCZ, UCZ_UP = 9.9, 10.35          # upper storey suspended ceiling / window recess
U_TOP = 10.9                      # underside of the solid part above the upper storey
PAV_FLOORS = ((11.1, 15.4, 12.0), (15.6, 19.1, 16.5), (19.3, 22.3, 19.6))   # pavilion 3F-5F: floor, top, window
ATTIC_WIN_H = 1.3                 # 5F windows: they end under the gold eaves band (z 21.0), the others are 2.5 m
PAV_ROOF = 22.4                   # pavilion eave (the attic storey's ceiling slab is just below)


# ---------------------------------------------------------------------------- small helpers
def polar(r, a, c=(0.0, 0.0)):
    return (c[0] + r * math.cos(a * D2R), c[1] + r * math.sin(a * D2R))


def ngon(n, r, a0=0.0, c=(0.0, 0.0)):
    return [polar(r, a0 + 360.0 * i / n, c) for i in range(n)]


def rot2(x, y, yaw):
    ca, sa = math.cos(yaw * D2R), math.sin(yaw * D2R)
    return (x * ca - y * sa, x * sa + y * ca)


def local_to_world(origin, yaw, p):
    dx, dy = rot2(p[0], p[1], yaw)
    return (origin[0] + dx, origin[1] + dy, (origin[2] if len(origin) > 2 else 0.0) + p[2])


def square_pt(h, a, c=(0.0, 0.0)):
    ca, sa = math.cos(a * D2R), math.sin(a * D2R)
    k = h / max(abs(ca), abs(sa))
    return (c[0] + ca * k, c[1] + sa * k)


def drum_pts32(r_vertex, c=DC):
    """16-gon (vertex radius r_vertex, first vertex at DA0) sampled at 32 angles (vertices + edge
    midpoints) so it can be paired with a square sampled at the same angles."""
    out = []
    for k in range(32):
        a = k * 11.25
        r = r_vertex if k % 2 == 1 else r_vertex * COS_H
        out.append(polar(r, a, c))
    return out


def inset_poly(pts, d):
    """Inset a convex CCW polygon by d."""
    n = len(pts)
    lines = []
    for i in range(n):
        (x0, y0), (x1, y1) = pts[i], pts[(i + 1) % n]
        ex, ey = x1 - x0, y1 - y0
        L = math.hypot(ex, ey)
        nx, ny = -ey / L, ex / L          # inward normal (left of edge)
        lines.append(((x0 + nx * d, y0 + ny * d), (ex, ey)))
    out = []
    for i in range(n):
        (p, r), (q, s) = lines[i - 1], lines[i]
        den = r[0] * s[1] - r[1] * s[0]
        t = ((q[0] - p[0]) * s[1] - (q[1] - p[1]) * s[0]) / den
        out.append((p[0] + r[0] * t, p[1] + r[1] * t))
    return out


def ring_sector(mb, c, r0, r1, a0, a1, z0, z1, mat, top=None, inner=None, faces="tioab",
                n=None, iz0=None, step=4.0):
    """Solid annular sector between radii r0..r1 and angles a0..a1 (deg, CCW).
    faces: t=top d=bottom o=outer i=inner a=cap at a0 b=cap at a1. iz0: inner face bottom."""
    if n is None:
        n = max(1, int(math.ceil((a1 - a0) / step - 1e-6)))
    angs = [a0 + (a1 - a0) * i / n for i in range(n + 1)]
    O = [polar(r1, a, c) for a in angs]
    I = [polar(r0, a, c) for a in angs]
    tm, im = top or mat, inner or mat
    zi = z0 if iz0 is None else iz0
    for i in range(n):
        o0, o1, i0, i1 = O[i], O[i + 1], I[i], I[i + 1]
        if "t" in faces:
            mb.quad((*o0, z1), (*o1, z1), (*i1, z1), (*i0, z1), tm)
        if "d" in faces:
            mb.quad((*i0, z0), (*i1, z0), (*o1, z0), (*o0, z0), mat)
        if "o" in faces:
            mb.quad((*o0, z0), (*o1, z0), (*o1, z1), (*o0, z1), mat)
        if "i" in faces:
            mb.quad((*i1, zi), (*i0, zi), (*i0, z1), (*i1, z1), im)
    if "a" in faces:
        mb.quad((*I[0], z0), (*O[0], z0), (*O[0], z1), (*I[0], z1), mat)
    if "b" in faces:
        mb.quad((*O[-1], z0), (*I[-1], z0), (*I[-1], z1), (*O[-1], z1), mat)


def ring_between(mb, outer, inner, z0, z1, top=None, bottom=None, side=None,
                 outer_side=True, inner_side=True):
    """Slab between two CCW polygons with equal vertex counts (per-face materials)."""
    n = len(outer)
    for i in range(n):
        j = (i + 1) % n
        o0, o1, i0, i1 = outer[i], outer[j], inner[i], inner[j]
        if top:
            mb.quad((*o0, z1), (*o1, z1), (*i1, z1), (*i0, z1), top)
        if bottom:
            mb.quad((*i0, z0), (*i1, z0), (*o1, z0), (*o0, z0), bottom)
        if side and outer_side:
            mb.quad((*o0, z0), (*o1, z0), (*o1, z1), (*o0, z1), side)
        if side and inner_side:
            mb.quad((*i1, z0), (*i0, z0), (*i0, z1), (*i1, z1), side)


def drum_band(mb, r_out, r_in, z0, z1, mat, outer=True, inner=False):
    ring_between(mb, ngon(16, r_out, DA0, DC), ngon(16, r_in, DA0, DC), z0, z1, mat, mat, mat,
                 outer_side=outer, inner_side=inner)


def drum_band_inner(mb, r_wall, r_in, z0, z1, mat, skip_mid=()):
    """Band on the inside of the drum wall (faces the arena), optionally skipping faces by centre angle."""
    O, I = ngon(16, r_wall, DA0, DC), ngon(16, r_in, DA0, DC)
    for i in range(16):
        mid = (22.5 * (i + 1)) % 360.0
        if any(abs(mid - m) < 0.1 for m in skip_mid):
            continue
        j = (i + 1) % 16
        o0, o1, i0, i1 = O[i], O[j], I[i], I[j]
        mb.quad((*o0, z1), (*o1, z1), (*i1, z1), (*i0, z1), mat)
        mb.quad((*i0, z0), (*i1, z0), (*o1, z0), (*o0, z0), mat)
        mb.quad((*i1, z0), (*i0, z0), (*i0, z1), (*i1, z1), mat)
        # end caps where a neighbouring face is skipped
        prev_mid = (22.5 * i) % 360.0
        next_mid = (22.5 * (i + 2)) % 360.0
        if any(abs(prev_mid - m) < 0.1 for m in skip_mid):
            mb.quad((*i0, z0), (*o0, z0), (*o0, z1), (*i0, z1), mat)
        if any(abs(next_mid - m) < 0.1 for m in skip_mid):
            mb.quad((*o1, z0), (*i1, z0), (*i1, z1), (*o1, z1), mat)


def rect_band(mb, x0, y0, x1, y1, z0, z1, proud, mat, back=0.3, sides="nesw"):
    """Horizontal trim band around the outside of an axis-aligned rectangle."""
    o = proud
    if "s" in sides:
        mb.box_mm((x0 - o, y0 - o, z0), (x1 + o, y0 + back, z1), mat)
    if "n" in sides:
        mb.box_mm((x0 - o, y1 - back, z0), (x1 + o, y1 + o, z1), mat)
    ya = y0 + back if "s" in sides else y0 - o
    yb = y1 - back if "n" in sides else y1 + o
    if "w" in sides:
        mb.box_mm((x0 - o, ya, z0), (x0 + back, yb, z1), mat)
    if "e" in sides:
        mb.box_mm((x1 - back, ya, z0), (x1 + o, yb, z1), mat)


def square_frame(mb, cx, cy, z0, z1, ho, hi, mat, inner_mat=None, top_mat=None):
    """Hollow square ring (outer half ho, hole half hi)."""
    im = inner_mat or mat
    tm = top_mat or mat
    mb.box_mm((cx - ho, cy - ho, z0), (cx + ho, cy - hi, z1), mat, mats={"+z": tm, "+y": im})
    mb.box_mm((cx - ho, cy + hi, z0), (cx + ho, cy + ho, z1), mat, mats={"+z": tm, "-y": im})
    mb.box_mm((cx - ho, cy - hi, z0), (cx - hi, cy + hi, z1), mat, mats={"+z": tm, "+x": im},
              skip=("-y", "+y"))
    mb.box_mm((cx + hi, cy - hi, z0), (cx + ho, cy + hi, z1), mat, mats={"+z": tm, "-x": im},
              skip=("-y", "+y"))


def xz_prism(mb, pts, y0, y1, mat, cap_mat=None):
    """Extrude a convex polygon drawn CCW in the local XZ plane (seen from -Y) along +Y."""
    cm = cap_mat or mat
    mb.poly([(x, y0, z) for x, z in pts], cm)
    mb.poly([(x, y1, z) for x, z in reversed(pts)], cm)
    n = len(pts)
    for i in range(n):
        (xa, za), (xb, zb) = pts[i], pts[(i + 1) % n]
        mb.quad((xa, y1, za), (xb, y1, zb), (xb, y0, zb), (xa, y0, za), mat)


def flat_rect(mb, x0, y0, x1, y1, z, mat):
    mb.poly([(x0, y0, z), (x1, y0, z), (x1, y1, z), (x0, y1, z)], mat)


def disc(mb, c, r, z, mat, seg=24):
    mb.poly([(x, y, z) for x, y in ngon(seg, r, 0.0, c)], mat)


def emblem(mb, center, radius, yaw=0.0, depth=0.35, tilt=0.0, backing=True):
    """Original academy crest: blue disc, gold ring with three dorm gems, glowing core and a gold
    triangle. Faces local -Y rotated by yaw (same convention as text sockets)."""
    R = radius
    with mb.at(center, rot=yaw, rot_x=90.0 - tilt):
        # local frame: x right, y up, z towards the viewer
        if backing:
            mb.cylinder((0, 0, 0), R, depth, "M_AcademyBlue", seg=32)
        mb.torus((0, 0, depth), R * 0.92, R * 0.075, "M_Gold", seg=40, tube_seg=8)
        mb.cylinder((0, 0, depth), R * 0.64, R * 0.05, "M_EmblemGlow", seg=32, cap_bottom=False)
        zt = depth + R * 0.05 + R * 0.035
        tri = [polar(R * 0.55, 90 + 120 * i) for i in range(3)]
        for i in range(3):
            a, b = tri[i], tri[(i + 1) % 3]
            mb.beam((a[0], a[1], zt), (b[0], b[1], zt), R * 0.085, R * 0.07, "M_Gold")
            gx, gy = polar(R * 0.92, 90 + 120 * i)
            mb.beam((a[0], a[1], zt), (gx * 0.88, gy * 0.88, zt), R * 0.05, R * 0.05, "M_Gold")
        mb.cylinder((0, 0, depth), R * 0.17, R * 0.14, "M_Gold", seg=16, cap_bottom=False)
        for i, m in enumerate(("M_AcademyBlue", "M_AcademyRed", "M_AcademyYellow")):
            gx, gy = polar(R * 0.92, 90 + 120 * i)
            mb.cylinder((gx, gy, depth), R * 0.17, R * 0.11, "M_Gold", seg=16)
            mb.cylinder((gx, gy, depth + R * 0.11), R * 0.12, R * 0.05, m, seg=16, cap_bottom=False)


def roundel(mb, center, yaw, r, mat_core, tilt=0.0):
    with mb.at(center, rot=yaw, rot_x=90.0 - tilt):
        mb.cylinder((0, 0, 0), r, 0.12, "M_Gold", seg=20)
        mb.cylinder((0, 0, 0.12), r * 0.75, 0.05, mat_core, seg=20, cap_bottom=False)
        mb.cylinder((0, 0, 0.17), r * 0.28, 0.06, "M_Gold", seg=12, cap_bottom=False)


def banner(mb, top_center, yaw, w, h, mat, notch=0.7, rod=True):
    """Hanging pennant banner (two-sided) with a gold crest; front faces local -Y rotated by yaw."""
    with mb.at(top_center, rot=yaw):
        pts = [(-w / 2, -h + notch), (0.0, -h), (w / 2, -h + notch), (w / 2, 0.0), (-w / 2, 0.0)]
        mb.poly([(x, -0.004, z) for x, z in pts], mat)
        mb.poly([(x, 0.004, z) for x, z in reversed(pts)], mat)
        # crest (gold ring + core) on both sides
        cz = -min(h * 0.32, w * 0.9)
        rr = w * 0.3
        for side in (-1, 1):
            ring_o = [(math.cos(TA) * rr, cz + math.sin(TA) * rr) for TA in
                      [2 * math.pi * k / 20 for k in range(20)]]
            ring_i = [(math.cos(TA) * rr * 0.72, cz + math.sin(TA) * rr * 0.72) for TA in
                      [2 * math.pi * k / 20 for k in range(20)]]
            yy = side * 0.012
            for k in range(20):
                o0, o1, i0, i1 = ring_o[k], ring_o[(k + 1) % 20], ring_i[k], ring_i[(k + 1) % 20]
                quad = [(o0[0], yy, o0[1]), (o1[0], yy, o1[1]), (i1[0], yy, i1[1]), (i0[0], yy, i0[1])]
                mb.poly(quad if side < 0 else list(reversed(quad)), "M_Gold")
            tri = [(math.cos(TA) * rr * 0.5, cz + math.sin(TA) * rr * 0.5) for TA in
                   (math.pi / 2, math.pi / 2 + 2.0944, math.pi / 2 + 4.1888)]
            mb.poly([(x, yy, z) for x, z in (tri if side < 0 else list(reversed(tri)))], "M_Gold")
        # bottom hem stripe
        if rod:
            mb.beam((-w / 2 - 0.25, 0, 0.06), (w / 2 + 0.25, 0, 0.06), 0.12, 0.12, "M_Gold")
            for sx in (-1, 1):
                mb.box((sx * (w / 2 + 0.3), 0, 0.06), (0.18, 0.18, 0.18), "M_Gold")


def door_frame(mb, pos, yaw, w=2.8, h=3.6, frame="M_Gold"):
    """Gold portal frame around a real doorway (w x h clear opening) on a wall face.
    pos = bottom centre on the wall face, front = local -Y. The leaves are automatic doors (aset.door)."""
    hw = w / 2
    with mb.at(pos, rot=yaw):
        mb.box((-hw - 0.15, -0.12, (h + 0.3) / 2), (0.3, 0.24, h + 0.3), frame, skip=("+y",))
        mb.box((hw + 0.15, -0.12, (h + 0.3) / 2), (0.3, 0.24, h + 0.3), frame, skip=("+y",))
        mb.box((0, -0.12, h + 0.15), (w + 0.6, 0.24, 0.3), frame, skip=("+y",))


def entry_steps(mb, pos, yaw, width, rise_total=FLOOR, landing=1.6, run=0.32, mat="M_AcademyStone"):
    """Landing + steps (riser 0.2 m) in front of a door at `pos` (wall face, ground level)."""
    n = int(round(rise_total / 0.2))
    x, y = pos[0], pos[1]
    with mb.at((x, y, 0.0), rot=yaw):
        mb.box_mm((-width / 2, -landing, -4.0), (width / 2, 0.2, rise_total + 0.01), mat)
        mb.box_mm((-width / 2, -landing - n * run, -4.0), (width / 2, -landing, 0.0), mat)
        mb.stairs((0, -landing - n * run, 0), 90, width, n, rise_total / n, run, mat)
        for sx in (-1, 1):   # cheek walls
            mb.box_mm((sx * (width / 2 + 0.2) - 0.2, -landing - n * run, -4.0),
                      (sx * (width / 2 + 0.2) + 0.2, 0.2, rise_total + 0.9), "M_AcademyWall")
            mb.box_mm((sx * (width / 2 + 0.2) - 0.25, -landing - n * run - 0.05, rise_total + 0.9),
                      (sx * (width / 2 + 0.2) + 0.25, 0.2, rise_total + 1.0), "M_Gold")


def dormer(mb, pos, yaw, eave, slope):
    """Roof dormer on a hip roof slope. pos = point on the wall line at the eave, front = local -Y."""
    with mb.at((pos[0], pos[1], 0.0), rot=yaw):
        y0 = 2.2
        zf = eave + slope * y0
        ztop = zf + 2.1
        y1 = (ztop + 1.0 - eave) / slope
        mb.box_mm((-1.3, y0, zf - 0.8), (1.3, y1, ztop), "M_AcademyWall")
        mb.box((0, y0 - 0.03, zf + 0.95), (1.3, 0.08, 1.4), "M_Glass", skip=("+y",))
        mb.box((0, y0 - 0.06, zf + 0.2), (1.7, 0.14, 0.1), "M_WindowFrame", skip=("+y",))
        mb.box((0, y0 - 0.06, zf + 1.72), (1.5, 0.12, 0.08), "M_WindowFrame", skip=("+y",))
        mb.gable_roof((0, (y0 + y1) / 2, ztop), 2.6, y1 - y0, 1.0, "M_AcademyRoof",
                      overhang=0.25, thick=0.12, gable_mat="M_AcademyWall", ridge_axis="y")


def garden_bed(mb, aset, pts, flowers, tree="SM_BroadTree_C", palms=()):
    """Raised garden: stone edging with marble cap, lawn, clipped hedge ring, flower rosette island."""
    n = len(pts)
    for i in range(n):
        mb.wall(pts[i], pts[(i + 1) % n], -0.3, 0.85, 0.45, "M_AcademyStone", cap_mat="M_Marble")
    mb.prism(inset_poly(pts, 0.44), -0.3, 0.38, "M_Soil", top_mat="M_PlazaLawn", cap_bottom=False)
    mb.slab_ring(inset_poly(pts, 0.5), inset_poly(pts, 1.3), 0.38, 1.05, "M_Hedge")
    cx = sum(p[0] for p in pts) / n
    cy = sum(p[1] for p in pts) / n
    ring_sector(mb, (cx, cy), 3.0, 3.4, 0.0, 360.0, 0.38, 0.75, "M_Marble", faces="tio", n=24)
    mb.cylinder((cx, cy, 0.38), 3.0, 0.3, "M_Soil", seg=24, cap_bottom=False)
    for k in range(12):
        a0 = k * 30.0
        ring_sector(mb, (cx, cy), 4.8, 7.2, a0 + 1.5, a0 + 28.5, 0.38, 0.6, flowers[k % 2], faces="tioab", n=4)
    aset.prop(tree, (cx, cy, 0.68), 0.0)
    for (px, py) in palms:
        aset.prop("SM_PalmTree_B", (px, py, 0.38), (px * 7 + py * 3) % 360)


# ============================================================================ interior toolkit
WARM = (1.0, 0.9, 0.75)
IN_WALL = K.PLASTER_WHITE          # inside face of the academy walls
BLUE_T = "M_IntAcadBlue"           # cel versions of the academy blue for interiors
NAVY_T = "M_IntAcadNavy"
palette.register({
    "M_IntAcadBlue": dict(kind="toon", color=(0.16, 0.33, 0.78), rough=0.6, fill=0.3),
    "M_IntAcadNavy": dict(kind="toon", color=(0.09, 0.15, 0.40), rough=0.6, fill=0.3),
    "M_IntDuelMat":  dict(kind="toon", color=(0.10, 0.22, 0.45), rough=0.8, fill=0.3, detail="Fabric",
                          tiling=2.0, detail_strength=0.3),
    "M_IntFlaskGlow": dict(kind="emissive", color=(0.45, 1.0, 0.65), strength=3.0),
})


def win_us(L, count, w):
    """Window centres along a facade segment, exactly as MeshBuilder.facade_windows spaces them."""
    margin = (L / count - w) / 2
    step = (L - 2 * margin) / count
    return [margin + step * (i + 0.5) for i in range(count)]


def win_pitch(L, count, w):
    """Distance between neighbouring windows of a row (win_us). It is NOT L / count: the row is pulled in from
    both ends, so whatever stands on the piers between the windows has to be spaced by this."""
    return (w + (count - 1) * L / count) / count


def fwin(mb, p0, p1, z, count, w, h, cut=None, glass="M_Glass", frame="M_WindowFrame", depth=0.06, skip=None,
         omit=None, pitch_w=None):
    """One row of MeshBuilder.facade_windows. Windows for which cut((x, y)) is true are real openings in a
    hollow wall: they keep their exterior frame + sill but lose the opaque facade pane (the clear pane sits
    in the wall opening, see K.Window).  Windows for which skip((x, y)) is true are left out (a doorway); omit is the same filter
    (both names are used by the callers).  pitch_w: space the row as windows of that width would be (to stack
    it on the axes of a row of wider windows)."""
    skip = skip or omit
    L = math.hypot(p1[0] - p0[0], p1[1] - p0[1])
    yaw = math.degrees(math.atan2(p1[1] - p0[1], p1[0] - p0[0]))
    ux, uy = (p1[0] - p0[0]) / L, (p1[1] - p0[1]) / L
    fw = 0.1
    with mb.at((p0[0], p0[1], 0.0), rot=yaw):
        for u in win_us(L, count, pitch_w or w):
            c = (p0[0] + ux * u, p0[1] + uy * u)
            if skip and skip(c):
                continue
            if not (cut and cut(c)):
                mb.box((u, -depth / 2, z + h / 2), (w, depth, h), glass, skip=("+y",))
            mb.box((u - w / 2 - fw / 2, -depth, z + h / 2), (fw, depth * 2, h + 2 * fw), frame, skip=("+y",))
            mb.box((u + w / 2 + fw / 2, -depth, z + h / 2), (fw, depth * 2, h + 2 * fw), frame, skip=("+y",))
            mb.box((u, -depth, z + h + fw / 2), (w, depth * 2, fw), frame, skip=("+y",))
            mb.box((u, -depth * 2, z - fw / 2), (w + 0.3, depth * 4, fw), frame, skip=("+y",))


def win_pos(p0, p1, count, w):
    """World centres (x, y) of the windows of a facade_windows segment."""
    L = math.hypot(p1[0] - p0[0], p1[1] - p0[1])
    ux, uy = (p1[0] - p0[0]) / L, (p1[1] - p0[1]) / L
    return [(p0[0] + ux * u, p0[1] + uy * u) for u in win_us(L, count, w)]


# facade axes: pilasters, dormers and banners stand on the piers midway between two windows
WING_AX = 64.0                                 # axis of the wing facades and their portal (east coords)
WING_PITCH = win_pitch(48.0, 14, 1.7)          # 14 windows between x 40 and 88
WING_PILASTERS = [WING_AX + k * WING_PITCH for k in (-7, -5, -3, -1, 1, 3, 5, 7)]
WING_DORMERS = [WING_AX + k * WING_PITCH for k in (-4, -2, 2, 4)]        # mid-bay between two pilasters
PAV_AX = -19.0                                 # axis of the pavilions' forecourt facade and its side portal
PAV_PITCH = win_pitch(42.0, 12, 1.7)           # 12 windows between y -40 and 2
PAV_PILASTERS = [PAV_AX + k * PAV_PITCH for k in (-6, -3, 0, 3, 6)]
PAV_DORMERS_IN = [PAV_AX - 2 * PAV_PITCH, PAV_AX + 2 * PAV_PITCH, 39.0]  # (39: axis of the part north of the wing)
PAV_DORMERS_OUT = [5.0 + k * win_pitch(90.0, 26, 1.7) for k in (-10, -6, -2, 2, 6, 10)]
LOBBY_WIN_LOW, LOBBY_WIN_UP = (-51.0, -39.0), (-57.0, -45.0, -33.0)      # side wall windows, on a 6 m module
LOBBY_PILASTERS = (-60.0, -54.0, -48.0, -42.0, -36.0, -30.0)             # ... and the piers between them


def WIN(c, w, z0, z1):
    """Cut window (clear pane + frame + inside sill) for K.wall."""
    return K.Window(c, w, z0, z1, glass="M_IntGlassClear", frame="M_WindowFrame", mullions=0,
                    sill=K.TRIM_WHITE)


class Fr:
    """2D authoring frame: local (x, y) -> world, a rotation (multiples of 90 deg) and an optional mirror.
    Used so one interior can be authored once and placed on both (mirrored) sides of the academy."""

    def __init__(self, m=(1.0, 0.0, 0.0, 1.0), o=(0.0, 0.0)):
        self.m, self.o = m, o

    @staticmethod
    def make(ox=0.0, oy=0.0, rot=0.0, mx=False):
        ca, sa = round(math.cos(rot * D2R), 9), round(math.sin(rot * D2R), 9)
        a, b, c, d = ca, -sa, sa, ca
        if mx:
            a, c = -a, -c
        return Fr((a, b, c, d), (ox, oy))

    def sub(self, ox, oy, rot=0.0, mx=False):
        L = Fr.make(ox, oy, rot, mx)
        a, b, c, d = self.m
        e, f, g, h = L.m
        return Fr((a * e + b * g, a * f + b * h, c * e + d * g, c * f + d * h), self.p(*L.o))

    def p(self, x, y):
        a, b, c, d = self.m
        return (a * x + b * y + self.o[0], c * x + d * y + self.o[1])

    def v(self, x, y):
        a, b, c, d = self.m
        return (a * x + b * y, c * x + d * y)

    def inv(self, x, y):
        """World -> local (the matrix is orthonormal)."""
        a, b, c, d = self.m
        x, y = x - self.o[0], y - self.o[1]
        return (a * x + c * y, b * x + d * y)

    @property
    def mirrored(self):
        a, b, c, d = self.m
        return a * d - b * c < 0

    def yaw(self, t):
        fx, fy = self.v(math.sin(t * D2R), -math.cos(t * D2R))
        return round(math.degrees(math.atan2(fx, -fy)), 6)

    def rect(self, x0, y0, x1, y1):
        ax, ay = self.p(x0, y0)
        bx, by = self.p(x1, y1)
        return min(ax, bx), min(ay, by), max(ax, bx), max(ay, by)

    def side(self, s):
        v = {"+x": (1, 0), "-x": (-1, 0), "+y": (0, 1), "-y": (0, -1)}.get(s)
        if v is None:
            return s
        wx, wy = self.v(*v)
        if abs(wx) > abs(wy):
            return "+x" if wx > 0 else "-x"
        return "+y" if wy > 0 else "-y"


class Late:
    """Fixtures and loose things that go into a room last: switches, outlets, detectors, vents, cassette units,
    calendars, pennants, corner plants, bags and boxes. Each is queued while the rooms are built and put on the
    nearest free spot - clear of all furniture, panelling rails, beams, lamps, windows and doorways - once
    everything else stands; without a free spot within reach it is left out."""

    ORDER = ("rose", "lamp", "light", "exit", "switch", "banner", "ac", "ceiling", "calendar", "floor", "outlet")
    REACH = dict(rose=0.0, lamp=1.2, light=1.2, exit=0.0, switch=0.5, banner=1.8, ac=3.5, ceiling=1.8, calendar=3.5,
                 floor=3.0, outlet=1.5)
    LIFT = dict(exit=(0.0, 0.05, 0.1, 0.15), switch=(0.0, 0.15, 0.25, 0.35), ac=(0.0, 0.1, -0.1, -0.2),
                calendar=(0.0, 0.1, 0.2), banner=(0.0, -0.24, -0.36))

    def __init__(self):
        self.q = []

    def add(self, kind, size, x, y, z, yaw, build, rect):
        """World coordinates; size = width along the wall, depth, height (see detail.put_now); rect = the room."""
        self.q.append((kind, size, x, y, z, yaw, build, rect))

    @staticmethod
    def _obstacles(aset, skip):
        import numpy as np
        from .. import placement as PL
        out = []
        for name, mb in aset.meshes.items():
            if name in skip or not mb.faces:
                continue
            V = np.array([(v.x, v.y, v.z) for v in mb.verts])
            n = np.array([len(f) for f in mb.faces])
            P = V[np.concatenate([np.asarray(f) for f in mb.faces])]
            st = np.concatenate([[0], np.cumsum(n)[:-1]])
            lo, hi = np.minimum.reduceat(P, st), np.maximum.reduceat(P, st)
            keep = ~((hi - lo) > 0.6).all(axis=1)           # (a sloping roof's box would fill the whole attic)
            out.append(np.concatenate([lo, hi], axis=1)[keep])
            if mb.solids:                                   # (so that nothing ends up right inside a cabinet)
                out.append(np.array(mb.solids))
        props = [s for s in aset.sockets if s["type"] == "prop"]
        bounds = PL.prop_bounds({s["props"]["asset"] for s in props}, log=lambda m: None)
        bx = []
        for s in props:
            b = bounds.get(s["props"]["asset"])
            if b:
                sc, a = s["props"].get("scale", 1.0), math.radians(s["yaw"])
                ca, sa = math.cos(a), math.sin(a)
                cs = [((px * ca - py * sa) * sc, (px * sa + py * ca) * sc) for px in (b[0][0], b[1][0])
                      for py in (b[0][1], b[1][1])]
                x, y, z = s["pos"]
                bx.append((x + min(c[0] for c in cs), y + min(c[1] for c in cs), z + b[0][2] * sc,
                           x + max(c[0] for c in cs), y + max(c[1] for c in cs), z + b[1][2] * sc))
        out.append(np.array(bx).reshape(-1, 6))
        doors = [(s["pos"], s["yaw"], s["props"]["width"], s["props"]["height"]) for s in aset.sockets
                 if s["type"] == "door"] + list(aset.openings)

        def across(items, side, below, above, deep):
            r = []
            for (x, y, z), yaw, w, h in items:
                c, s = abs(math.cos(math.radians(yaw))), abs(math.sin(math.radians(yaw)))
                ex, ey = c * (w / 2 + side) + s * deep, s * (w / 2 + side) + c * deep
                r.append((x - ex, y - ey, z - below, x + ex, y + ey, z + h + above))
            return np.array(r).reshape(-1, 6)
        wall = np.concatenate([across(doors, 0.1, 0.1, 0.1, 0.4), across(aset.windows, 0.05, 0.08, 0.05, 0.4)])
        return np.concatenate(out), wall, across(doors, 0.15, 0.1, 0.0, 1.2)

    def flush(self, aset, skip=()):
        import numpy as np
        solid, wall, way = self._obstacles(aset, skip)
        cells, placed, left_out = {(): (solid, wall, way)}, [], {}

        def near(x, y, z):
            """What reaches into the cell round a point; cut down axis by axis (a storey, a strip of it, the cell), so
            that only the storeys go through everything in the building."""
            k, at = (int(z // 4), int(y // 5), int(x // 5)), ()
            for i, size, below, above in ((2, 4.0, 2.0, 4.0), (1, 5.0, 4.5, 4.5), (0, 5.0, 4.5, 4.5)):
                n, whole = k[len(at)], cells[at]
                at += (n,)
                if at not in cells:
                    lo, hi = n * size - below, (n + 1) * size + above
                    cells[at] = [B[(B[:, i] < hi) & (B[:, i + 3] > lo)] for B in whole]
            return cells[at]

        def hits(B, lo, hi):
            return len(B) and bool(((B[:, :3] < hi) & (B[:, 3:] > lo)).all(axis=1).any())
        for kind, size, x, y, z, yaw, build, rect in sorted(
                self.q, key=lambda q: (self.ORDER.index(q[0]), -q[1][0] * q[1][1] if q[0] == "ceiling" else 0.0)):
            S, W, D = near(x, y, z)
            P = np.array([p for p in placed if abs(p[0] - x) < 6 and abs(p[1] - y) < 6 and abs(p[2] - z) < 5]).reshape(-1, 6)
            a = math.radians(yaw)
            u, n = (math.cos(a), math.sin(a)), (math.sin(a), -math.cos(a))
            w, d, h = size
            hang = kind in ("rose", "lamp", "light", "ceiling", "banner")
            on_wall = kind in ("switch", "outlet", "ac", "calendar", "exit")
            reach, step = self.REACH[kind], 0.1
            m = int(reach / step + 0.5)
            if hang:
                slides = sorted(((i * step * 2, j * step * 2) for i in range(-m // 2, m // 2 + 1)
                                 for j in range(-m // 2, m // 2 + 1)), key=lambda q: q[0] ** 2 + q[1] ** 2)
            else:
                slides = sorted(((i * step, 0.0) for i in range(-m, m + 1)), key=lambda q: abs(q[0]))
            best = None
            for lift in self.LIFT.get(kind, (0.0,)):
                for du, dn in slides:
                    for out in ((0.0, 0.019) if on_wall else (0.0,)):          # on the wall or on its panelling
                        off = out + 0.004 + (d - 0.004) / 2 if on_wall else 0.0
                        cx, cy = x + u[0] * du + n[0] * (dn + off), y + u[1] * du + n[1] * (dn + off)
                        dd = d - 0.004 if on_wall else d
                        ex = abs(u[0]) * w / 2 + abs(n[0]) * dd / 2
                        ey = abs(u[1]) * w / 2 + abs(n[1]) * dd / 2
                        if not (rect[0] + ex - 0.03 <= cx <= rect[2] - ex + 0.03
                                and rect[1] + ey - 0.03 <= cy <= rect[3] - ey + 0.03):
                            continue
                        z0, z1 = (z + lift - h, z + lift - (0.012 if lift == 0.0 else 0.0)) if hang or kind == "ac" else \
                            (z + 0.012, z + h) if kind == "floor" else (z + lift - h / 2, z + lift + h / 2)
                        g = 0.03 if kind in ("switch", "calendar", "floor") else 0.01
                        lo = np.array((cx - ex - (g if not on_wall or n[0] == 0 or abs(n[0]) < 0.5 else 0.0),
                                       cy - ey - (g if not on_wall or abs(n[1]) < 0.5 else 0.0), z0))
                        hi = np.array((cx + ex + (g if not on_wall or abs(n[0]) < 0.5 else 0.0),
                                       cy + ey + (g if not on_wall or abs(n[1]) < 0.5 else 0.0), z1))
                        if hits(S, lo, hi) or hits(P, lo, hi) or ((on_wall and kind != "exit" or kind == "banner") and hits(W, lo, hi)) \
                                or (kind == "floor" and hits(D, lo, hi)):
                            continue
                        if lift < 0.0 and size[0] == 1.9 and any(       # the wires of a lowered pennant rod
                                hits(S, np.array((cx + u[0] * t - 0.02, cy + u[1] * t - 0.02, z0)),
                                     np.array((cx + u[0] * t + 0.02, cy + u[1] * t + 0.02, z - 0.012)))
                                for t in (-0.7, 0.7)):
                            continue
                        best = (x + u[0] * du + n[0] * (dn + out), y + u[1] * du + n[1] * (dn + out), z + lift)
                        break
                    if best:
                        break
                if best:
                    break
            if best is None:
                left_out[kind] = left_out.get(kind, 0) + 1
                continue
            build(*best, yaw)
            if kind != "rose":                              # (the lamp hangs from the middle of its rose)
                placed.append((*lo, *hi))
        self.left_out = left_out                            # kind -> count, for the layout checks
        self.q = []


class Ctx:
    """Everything an interior needs: the AssetSet, the collision mesh, the no-collision dressing mesh and
    an authoring frame. All coordinates passed to the methods are LOCAL to the frame."""

    def __init__(self, aset, mb, nc, F=None):
        self.a, self.mb, self.nc, self.F = aset, mb, nc, F or Fr()

    def sub(self, ox, oy, rot=0.0, mx=False):
        return Ctx(self.a, self.mb, self.nc, self.F.sub(ox, oy, rot, mx))

    def P(self, x, y, z):
        return (*self.F.p(x, y), z)

    # --- geometry
    def box(self, x0, y0, z0, x1, y1, z1, mat, mats=None, skip=(), nc=False):
        a, b, c, d = self.F.rect(x0, y0, x1, y1)
        (self.nc if nc else self.mb).box_mm(
            (a, b, z0), (c, d, z1), mat, skip=tuple(self.F.side(s) for s in skip),
            mats={self.F.side(k): v for k, v in mats.items()} if mats else None)

    def wall(self, p0, p1, z0, h, t, mat, inner=None, ops=(), mb=None, **kw):
        a, b = self.F.p(*p0), self.F.p(*p1)
        if self.F.mirrored:
            L = math.hypot(b[0] - a[0], b[1] - a[1])
            new = []
            for o in ops:
                o2 = K._copy(o)
                o2.c = L - o.c
                new.append(o2)
            ops, a, b = new, b, a
        r = K.wall(self.a, mb or self.mb, a, b, z0, h, t, mat, inner, ops, **kw)
        # window linings: painted boards on the reveals and the head of every window opening
        yaw = math.degrees(math.atan2(b[1] - a[1], b[0] - a[0]))
        with self.nc.at((a[0], a[1], z0), rot=yaw):
            for o in ops:
                if isinstance(o, K.Window) and t > 0.15:
                    hh = o.z1 - o.z0
                    for sx in (-1, 1):
                        self.nc.box((o.c + sx * (o.w / 2 - 0.012), t / 2, o.z0 + hh / 2), (0.024, t, hh),
                                    K.TRIM_WHITE)
                    self.nc.box((o.c, t / 2, o.z1 - 0.012), (o.w, t, 0.024), K.TRIM_WHITE)
        return r

    def poly_prism(self, pts, z0, z1, mat, top=None, bottom=True, nc=False):
        w = [self.F.p(*q) for q in pts]
        if not K._ccw(w):
            w.reverse()
        (self.nc if nc else self.mb).prism(w, z0, z1, mat, top_mat=top, cap_bottom=bottom)

    @contextmanager
    def at(self, x, y, z, yaw=0.0):
        """Local transform for small compound pieces (rotated, never mirrored)."""
        with self.mb.at(self.P(x, y, z), rot=self.F.yaw(yaw)), self.nc.at(self.P(x, y, z), rot=self.F.yaw(yaw)):
            yield

    @contextmanager
    def zat(self, z):
        with self.mb.at((0, 0, z)), self.nc.at((0, 0, z)):
            yield

    def kit(self, fn, x, y, yaw, z=FLOOR, **kw):
        """Kit furniture that is modelled at z = 0 (beds, desks, bookcases, lockers ...)."""
        with self.zat(z):
            fn(self.mb, self.nc, *self.F.p(x, y), self.F.yaw(yaw), **kw)

    def floor(self, x0, y0, x1, y1, mat, z=FLOOR, planks=False, along="x"):
        a, b, c, d = self.F.rect(x0, y0, x1, y1)
        if planks:
            if along in ("x", "y") and abs(self.F.m[0]) < 0.5:
                along = "y" if along == "x" else "x"
            K.floor_planks(self.mb, a, b, c, d, z + 0.004, mat, along=along, pitch=0.3)
        else:
            self.mb.box_mm((a, b, z - 0.02), (c, d, z + 0.004), mat, skip=("-z",))

    def rug(self, x0, y0, x1, y1, mat, border=None, z=FLOOR + 0.005):
        a, b, c, d = self.F.rect(x0, y0, x1, y1)
        K.rug(self.nc, a, b, c, d, z, mat, border)

    def wainscot(self, p0, p1, z0, h, mat, cap=K.TRIM_GOLD, gaps=()):
        """Panelling on the face p0->p1 (room on the LEFT, local)."""
        a, b = self.F.p(*p0), self.F.p(*p1)
        L = math.hypot(b[0] - a[0], b[1] - a[1])
        if self.F.mirrored:
            a, b = b, a
            gaps = [(L - g1, L - g0) for g0, g1 in gaps]
        K.wainscot(self.nc, a, b, z0, h, mat, cap, gaps)

    # --- sockets
    def prop(self, name, x, y, z=FLOOR, yaw=0.0, scale=1.0):
        self.a.prop(name, self.P(x, y, z), self.F.yaw(yaw), scale)

    def light(self, x, y, z, intensity=3000.0, radius=9.0, color=WARM):
        self.a.light(self.P(x, y, z), color, intensity, radius, night_only=False)

    def panel(self, x, y, z, w=1.2, d=0.3, intensity=3500.0, radius=9.0, light=True):
        x_, y_ = self.F.p(x, y)
        ww, dd = (w, d) if abs(self.F.m[0]) > 0.5 else (d, w)
        self.nc.box((x_, y_, z - 0.03), (ww + 0.06, dd + 0.06, 0.04), K.TRIM_WHITE)
        self.nc.box((x_, y_, z - 0.055), (ww, dd, 0.012), K.PANEL_LIGHT)
        if light:
            self.a.light((x_, y_, z - 0.4), (1.0, 0.95, 0.85), intensity, radius, night_only=False)

    def text(self, s, x, y, z, yaw, size=0.2, color=(0.15, 0.1, 0.08), emissive=False):
        self.a.text(s, self.P(x, y, z), self.F.yaw(yaw), size=size, color=color, emissive=emissive)

    def wtext(self, s, x, y, z, yaw, size=0.2, color=(0.15, 0.1, 0.08), out=0.03, emissive=False):
        """Text on a wall face at (x, y) (local), standing `out` metres proud towards local -Y of yaw."""
        a = math.radians(yaw)
        self.text(s, x + math.sin(a) * out, y - math.cos(a) * out, z, yaw, size, color, emissive)

    def door(self, x, y, z, yaw, w, h, style, double=False, swing="auto"):
        self.a.door(self.P(x, y, z), self.F.yaw(yaw), w, h, style, double, None, swing)

    def mark(self):
        """Snapshot of what has been built so far (see npc_clear)."""
        return len(self.mb.faces), len(self.nc.faces), len(self.a.sockets)

    def npc_clear(self, mark, x0, y0, x1, y1, pref, yaw, dorm, wander=1.0, z=FLOOR, r=0.42, margin=0.5):
        """NPC in the room rectangle (local) on the free spot nearest `pref`: clear (radius r) of everything
        built since `mark` between knee and head height (furniture, fittings, catalog props) and of the
        doorways on the room's walls."""
        if (getattr(self.a, "_indoor_npcs", 0) + 1) % 4 != 1:          # npc() keeps one in four: skip the search
            self.npc(*pref, yaw, dorm, wander, z=z)
            return
        import numpy as np
        from .. import placement as PL
        boxes = []
        for mb, f0 in ((self.mb, mark[0]), (self.nc, mark[1])):
            for f in mb.faces[f0:]:
                vs = [mb.verts[i] for i in f]
                if max(v.z for v in vs) < z + 0.3 or min(v.z for v in vs) > z + 1.85:
                    continue
                boxes.append((min(v.x for v in vs), min(v.y for v in vs), max(v.x for v in vs), max(v.y for v in vs)))
        props = [s_ for s_ in self.a.sockets[mark[2]:] if s_["type"] == "prop"]
        if props:
            bounds = PL.prop_bounds({s_["props"]["asset"] for s_ in props}, log=lambda m: None)
            for s_ in props:
                b = bounds.get(s_["props"]["asset"])
                if not b or not (b[1][2] * s_["props"].get("scale", 1.0) > 0.3 and abs(s_["pos"][2] - z) < 1.0):
                    continue
                sc, a_ = s_["props"].get("scale", 1.0), math.radians(s_["yaw"])
                ca, sa = math.cos(a_), math.sin(a_)
                cs = [(s_["pos"][0] + (px * ca - py * sa) * sc, s_["pos"][1] + (px * sa + py * ca) * sc)
                      for px in (b[0][0], b[1][0]) for py in (b[0][1], b[1][1])]
                boxes.append((min(c[0] for c in cs), min(c[1] for c in cs), max(c[0] for c in cs), max(c[1] for c in cs)))
        a, b, c, d = self.F.rect(x0, y0, x1, y1)
        for on, px, py, w in DTL._doors_on(self.a, a, b, c, d, z):       # the doorway and its swing
            h = w / 2 + 0.75
            boxes.append((px - h, py - h, px + h, py + h))
        B = np.array(boxes or [(1e9, 1e9, 1e9, 1e9)])
        xs = np.arange(x0 + margin, x1 - margin + 1e-6, 0.1)
        ys = np.arange(y0 + margin, y1 - margin + 1e-6, 0.1)
        best = None
        if len(xs) and len(ys):
            L = np.array([(x_, y_) for x_ in xs for y_ in ys])
            W = np.array([self.F.p(x_, y_) for x_, y_ in L])
            stroll = r + max(0.6, wander)
            gap2 = _gap2(W, np.unique(B, axis=0), stroll)
            free = gap2 >= r * r
            roomy = gap2 >= stroll ** 2          # ... preferably with room to stroll (wander) round it
            pick = free & roomy if (free & roomy).any() else free
            if pick.any():
                dd = ((L[:, 0] - pref[0]) ** 2 + (L[:, 1] - pref[1]) ** 2)
                dd[~pick] = np.inf
                best = L[int(np.argmin(dd))]
        x, y = (float(best[0]), float(best[1])) if best is not None else pref
        self.npc(x, y, yaw, dorm, wander, z=z)

    def npc(self, x, y, yaw, dorm, wander=2.0, z=FLOOR):
        # one in four indoor students: rooms stay lively without flooding the island with characters
        self.a._indoor_npcs = getattr(self.a, "_indoor_npcs", 0) + 1
        if self.a._indoor_npcs % 4 != 1:
            return
        self.a.npc(self.P(x, y, z), self.F.yaw(yaw), dorm=dorm, wander=wander)

    def cam(self, label, pos, target, lens=18.0):
        K.camera(self.a, label, self.P(*pos), self.P(*target), lens)

    # --- kit wrappers that take world coordinates
    def poster(self, x, y, z, yaw, w, h, mat, text=None, color=(1, 1, 1), size=None):
        K.poster(self.nc, self.a, *self.F.p(x, y), z, self.F.yaw(yaw), w, h, mat, text, color, size)

    def bulletin(self, x, y, z, yaw, w=1.4, h=0.9, title=None, seed=1):
        K.bulletin(self.nc, self.a, *self.F.p(x, y), z, self.F.yaw(yaw), w, h, title, seed)

    def blackboard(self, x, y, z, yaw, w, h, lines=(), size=0.13):
        K.blackboard(self.mb, self.nc, self.a, *self.F.p(x, y), z, self.F.yaw(yaw), w, h, lines, size=size)

    def plate(self, x, y, z, yaw, s, w=0.9, h=0.2, mat=BLUE_T, color=(1.0, 0.88, 0.45)):
        K.nameplate(self.nc, self.a, *self.F.p(x, y), z, self.F.yaw(yaw), s, mat, color, w, h)

    def lockers(self, x, y, yaw, n, **kw):
        with self.zat(kw.pop("z", FLOOR)):
            K.lockers(self.mb, self.nc, self.a, *self.F.p(x, y), self.F.yaw(yaw), n=n, **kw)

    # --- detail kit (detail.py) in local coordinates
    def dt(self, name, x, y, z, yaw=0.0, *args, **kw):
        """Call a detail.py helper at a local position / yaw (blinds: z = (z0, z1))."""
        wx, wy = self.F.p(x, y)
        fn = getattr(DTL, name)
        if name in ("desk_set", "table_set", "shelf_fill", "exit_sign"):
            return fn(self.nc, self.a, wx, wy, z, self.F.yaw(yaw), *args, **kw)
        if name in ("mug", "trophy"):
            return fn(self.nc, wx, wy, z, *args, **kw)
        if name == "radiator":
            return fn(self.mb, wx, wy, z, self.F.yaw(yaw), *args, **kw)
        if name == "blinds":
            return fn(self.nc, wx, wy, z[0], z[1], self.F.yaw(yaw), *args, **kw)
        return fn(self.nc, wx, wy, z, self.F.yaw(yaw), *args, **kw)

    def wall_letter(self, w):
        """World wall letter (s/n/w/e, detail.py) of a local wall ('+x', '-x', '+y', '-y' or a letter)."""
        w = {"e": "+x", "w": "-x", "n": "+y", "s": "-y"}.get(w, w)
        return {"+x": "e", "-x": "w", "+y": "n", "-y": "s"}[self.F.side(w)]

    def dress(self, x0, y0, x1, y1, zc, style, seed=0, z=FLOOR, skip=(), clear=(), ac=None):
        """DTL.dress_room on a local room rectangle (inner wall faces)."""
        a, b, c, d = self.F.rect(x0, y0, x1, y1)
        DTL.dress_room(self.a, self.nc, self.nc, a, b, c, d, z, zc, style=style, seed=seed,
                       skip_walls=tuple(self.wall_letter(w) for w in skip), ac=ac,
                       keep_clear=[self.F.rect(*r) for r in clear], put=self.put_in((a, b, c, d)))

    def put_in(self, rect):
        """Queue fixtures / loose things of the world room rectangle (see Late)."""
        def put(kind, size, x, y, z, yaw, build):
            if kind == "ceiling" and size[0] == 0.84 and size[2] == 0.07:
                kind = "rose"
            self.a.late.add(kind, size, x, y, z, yaw, build, rect)
        return put

    def pendant(self, x, y, z, kind="lamp"):
        """Catalog ceiling lamp, hung as near to (x, y) as the ceiling beams allow."""
        size = {"lamp": (0.46, 0.46, 0.97), "chandelier": (0.72, 0.72, 0.87), "industrial": (0.4, 0.4, 0.92),
                "fan": (1.5, 1.5, 0.53)}[kind]
        self.late("lamp", size, x, y, z, 0.0, lambda wx, wy, z_, yaw: K.pendant(self.a, wx, wy, z_, kind),
                  (x - 2.2, y - 2.2, x + 2.2, y + 2.2))

    def _wall_things(self, side, wc, z0, z1):
        """(centre, half width, is a door) of the doors, archways and windows in a local wall between z0 and z1."""
        out = []
        ax = self.F.v(0.0, 1.0) if side in ("-x", "+x") else self.F.v(1.0, 0.0)
        doors = [(s["pos"], s["yaw"], s["props"]["width"], s["props"]["height"]) for s in self.a.sockets
                 if s["type"] == "door"] + list(self.a.openings)
        for things, door in ((doors, True), (self.a.windows, False)):
            for (px, py, pz), yaw, w, h in things:
                if pz >= z1 or pz + h <= z0 or abs(math.cos(yaw * D2R) * ax[0] + math.sin(yaw * D2R) * ax[1]) < 0.9:
                    continue
                lx, ly = self.F.inv(px, py)
                n, u = (lx, ly) if side in ("-x", "+x") else (ly, lx)
                if abs(n - wc) < 0.6:
                    out.append((u, w / 2, door))
        return out

    def wall_free(self, side, wc, u, half, z0, z1, pad=0.12):
        """True when the stretch u +- half of a wall holds no door, archway or window between z0 and z1."""
        return all(abs(u - c) >= half + hw + pad for c, hw, _ in self._wall_things(side, wc, z0, z1))

    def wall_spot(self, side, wc, u, half, a, b, z0, z1, pad=0.12):
        """u, or the nearest position within a .. b where wall_free holds (None: there is none)."""
        for k in range(int((b - a) / 0.05) + 1):
            for c in ((u + 0.05 * k, u - 0.05 * k) if k else (u,)):
                if a + half <= c <= b - half and self.wall_free(side, wc, c, half, z0, z1, pad):
                    return c
        return None

    def wall_runs(self, side, wc, a, b, z0, z1, pad=0.14, least=0.6):
        """The stretches of a .. b (each at least `least` long) without a door / archway / window."""
        runs = [(a, b)]
        for c, hw, door in self._wall_things(side, wc, z0, z1):
            p = pad + (0.15 if door else 0.0)
            runs = [q for ra, rb in runs for q in ((ra, min(rb, c - hw - p)), (max(ra, c + hw + p), rb))
                    if q[1] - q[0] > 1e-6] if any(ra < c + hw + p and rb > c - hw - p for ra, rb in runs) else runs
        return [q for q in runs if q[1] - q[0] >= least]

    def late(self, kind, size, x, y, z, yaw, build, room):
        """Queue one thing in local coordinates (room = local rectangle); build(ctx, dx, dy, z) draws it, moved by
        (dx, dy) world metres from where it was asked for."""
        wx, wy = self.F.p(x, y)
        self.a.late.add(kind, size, wx, wy, z, self.F.yaw(yaw),
                        lambda x_, y_, z_, yaw_: build(x_, y_, z_, yaw_), self.F.rect(*room))

    def clutter(self, x0, y0, x1, y1, kind="dorm", n=6, seed=0, clear=(), z=FLOOR):
        a, b, c, d = self.F.rect(x0, y0, x1, y1)
        DTL.floor_clutter(self.nc, self.a, a, b, c, d, z, kind, n, seed, [self.F.rect(*r) for r in clear],
                          put=self.put_in((a, b, c, d)))

    def books(self, x0, y0, x1, y1, z, depth=0.2, max_h=0.3, seed=0):
        """Books standing on a shelf from (x0, y0) to (x1, y1) (local)."""
        ax, ay = self.F.p(x0, y0)
        bx, by = self.F.p(x1, y1)
        L = math.hypot(bx - ax, by - ay)
        DTL.book_row(self.nc, ax, ax + L, ay, z, depth, math.degrees(math.atan2(by - ay, bx - ax)), max_h, seed)

    def stairs(self, x, y, z0, z1, d, width, mat=K.MARBLEFLOOR, **kw):
        """Straight flight from (x, y, z0) (front edge centre) climbing along the local direction d."""
        vx, vy = self.F.v(*{"+x": (1, 0), "-x": (-1, 0), "+y": (0, 1), "-y": (0, -1)}[d])
        return K.stairs(self.mb, *self.F.p(x, y), z0, z1, math.degrees(math.atan2(vy, vx)), width, mat, **kw)

    def rail(self, pts, z, h=1.0, mat=K.TRIM_WOOD, spacing=0.14):
        K.railing(self.mb, [self.F.p(*q) for q in pts], z, h, mat, spacing=spacing)


# ---------------------------------------------------------------------------- finishing kit (detail pass)
WALL_YAW = {"-x": 90.0, "+x": -90.0, "-y": 180.0, "+y": 0.0}   # wall fixture yaw (local -Y into the room)
DTL.STYLES.setdefault("academy_lite", dict(outlets=True, ac=True, smoke=True))   # repeated upper floors
DESK_PITCH = 1.36                 # classroom desk columns: 0.56 m desk + 0.8 m aisle
SD = 0.87                         # SM_Int_SchoolDesk / SchoolChair are modelled at 0.88 m / 0.50 m: 0.77 m top
EB_WIN_E = [y for _, y in win_pos((114.0, -40.0), (114.0, 50.0), 26, 1.7)]
EB_WIN_W = ([y for _, y in win_pos((88.0, 2.0), (88.0, -40.0), 12, 1.7) if abs(y + 19.0) > 2.4]
            + [y for _, y in win_pos((88.0, 50.0), (88.0, 28.0), 6, 1.7)])


def wins(lst, a, b, m=0.6):
    """Window centres of a facade list that fall inside the room span a .. b."""
    return [c for c in lst if a + m < c < b - m]


def finish(C, x0, y0, x1, y1, zc=CZ, recess=(), z_up=CZ_UP, grid=(1.2, 1.2), cornice=K.TRIM_WHITE, coffer=None):
    """Suspended ceiling at zc over a local room rectangle (solid: it is the room's real ceiling, the old slab
    above becomes the plenum). Along the `recess` walls (tall windows / doors) it steps up to z_up in a 0.6 m
    strip with a bulkhead. T-bar grid of grid[0] x grid[1] tiles and a cornice on the other walls."""
    dep = 0.6
    r = [x0, y0, x1, y1]
    strips = {"-x": ((x0, y0, x0 + dep, y1), (x0 + dep - 0.05, y0, x0 + dep, y1), 0, x0 + dep),
              "+x": ((x1 - dep, y0, x1, y1), (x1 - dep, y0, x1 - dep + 0.05, y1), 2, x1 - dep),
              "-y": ((x0, y0, x1, y0 + dep), (x0, y0 + dep - 0.05, x1, y0 + dep), 1, y0 + dep),
              "+y": ((x0, y1 - dep, x1, y1), (x0, y1 - dep, x1, y1 - dep + 0.05), 3, y1 - dep)}
    for sd in recess:
        (a, b, c, d), (e, f, g, h), k, v = strips[sd]
        C.box(a, b, z_up, c, d, z_up + 0.05, K.CEIL)
        C.box(e, f, zc, g, h, z_up, K.CEIL)
        r[k] = v
    C.box(r[0], r[1], zc, r[2], r[3], zc + 0.05, K.CEIL)
    if grid:
        gy, gx = grid
        n = int((r[3] - r[1]) / gy)
        for i in range(1, n + 1):
            yy = r[1] + (r[3] - r[1]) * i / (n + 1)
            C.box(r[0], yy - 0.012, zc - 0.01, r[2], yy + 0.012, zc, K.TRIM_WHITE, nc=True)
        n = int((r[2] - r[0]) / gx)
        for i in range(1, n + 1):
            xx = r[0] + (r[2] - r[0]) * i / (n + 1)
            C.box(xx - 0.012, r[1], zc - 0.01, xx + 0.012, r[3], zc, K.TRIM_WHITE, nc=True)
    if coffer:              # coffered ceiling: a grid of cased beams (~1.6 m bays)
        nx_, ny_ = max(1, int((r[2] - r[0]) / 1.6)), max(1, int((r[3] - r[1]) / 1.6))
        for i in range(nx_ + 1):
            xx = r[0] + (r[2] - r[0]) * i / nx_
            C.box(xx - 0.09, r[1], zc - 0.16, xx + 0.09, r[3], zc, coffer, nc=True)
        for j in range(ny_ + 1):
            yy = r[1] + (r[3] - r[1]) * j / ny_
            C.box(r[0], yy - 0.09, zc - 0.16, r[2], yy + 0.09, zc, coffer, nc=True)
    if cornice:
        for sd, (a, b, c, d) in (("-y", (x0, y0, x1, y0 + 0.07)), ("+y", (x0, y1 - 0.07, x1, y1)),
                                 ("-x", (x0, y0, x0 + 0.07, y1)), ("+x", (x1 - 0.07, y0, x1, y1))):
            if sd not in recess:
                C.box(a, b, zc - 0.07, c, d, zc, cornice, nc=True)


def drapes(C, side, wc, centers, z0, z1, w=1.7, kind="roller", mat="M_DetBlind", seed=0):
    """Window treatment inside the windows of one local wall ('-x', '+x', '-y', '+y'); wc is the wall's inner
    face coordinate, centers the window centres along it. kind: roller (school / office) | curtain."""
    rnd = random.Random(seed)
    yaw = WALL_YAW[side]
    for c in centers:
        x, y = (wc, c) if side in ("-x", "+x") else (c, wc)
        with C.at(x, y, 0.0, yaw):
            if kind == "roller":
                drop = (z1 - z0) * rnd.choice((0.12, 0.3, 0.45, 0.6))
                C.nc.box((0, -0.07, z1 + 0.07), (w + 0.12, 0.1, 0.1), K.TRIM_WHITE)
                C.nc.box((0, -0.09, z1 + 0.02 - drop / 2), (w, 0.008, drop), mat)
                C.nc.box((0, -0.09, z1 + 0.02 - drop), (w, 0.025, 0.025), K.TRIM_WHITE)
            else:
                C.nc.box((0, -0.12, z1 + 0.15), (w + 0.6, 0.035, 0.035), K.TRIM_WOOD)
                cw = 0.5
                for sx in (-1, 1):
                    for k in range(3):
                        fx = sx * (w / 2 + 0.25 - cw / 2) - cw / 2 + cw * (k + 0.5) / 3
                        C.nc.box((fx, -0.15 + (0.025 if k % 2 else -0.02), (z0 - 0.12 + z1 + 0.13) / 2),
                                 (cw / 3 + 0.01, 0.03, z1 - z0 + 0.25), mat)


def school_desk(C, x, y, seed=0, z=FLOOR, yaw=0.0, things=True):
    """Student desk + chair (0.87 scale: 0.77 m desk top, 0.44 m seat). The student faces local yaw
    (0 = towards local -y, the blackboard); a few things on the desk top."""
    rnd = random.Random(seed)
    a = yaw * D2R
    C.prop("SM_Int_SchoolDesk", x, y, z, yaw + 180.0, SD)
    ch = rnd.uniform(0.42, 0.52)
    C.prop("SM_Int_SchoolChair", x - math.sin(a) * ch, y + math.cos(a) * ch, z, yaw + rnd.uniform(-8, 8), SD)
    if not things:
        return
    top = z + 0.88 * SD
    if things == "exam":       # exam sheet, pencil, eraser, student card
        with C.at(x, y, top, yaw):
            C.nc.box((0, 0.02, 0.002), (0.297, 0.21, 0.004), "M_IntPaper")
            C.nc.box((0.2, 0.05, 0.005), (0.012, 0.17, 0.01), "M_IntFabricYellow")
            C.nc.box((0.2, -0.08, 0.008), (0.04, 0.025, 0.016), K.TRIM_WHITE)
            C.nc.box((-0.25, -0.1, 0.002), (0.085, 0.055, 0.004), rnd.choice(("M_IntFabricRed", "M_IntFabricBlue",
                                                                               "M_IntFabricYellow")))
        return
    k = rnd.random()
    with C.at(x, y, top, yaw):
        if k < 0.7:       # open notebook (top face only)
            C.nc.box((rnd.uniform(-0.1, 0.05), 0.04, 0.003), (0.3, 0.21, 0.006), "M_IntPaper",
                     skip=("-z", "-x", "+x", "-y", "+y"))
        if 0.35 < k < 0.5:    # a deck box
            C.nc.box((-0.18, -0.08, 0.035), (0.075, 0.095, 0.07),
                     rnd.choice(("M_IntFabricRed", "M_IntFabricBlue", "M_IntFabricYellow")), skip=("-z",))
    if k < 0.3:           # pencil case / clipboard (instanced catalog props)
        dx, dy = rot2(0.18, -0.1, yaw)
        C.prop("SM_Int_Stationery" if k < 0.18 else "SM_Int_Clipboard", x + dx, y + dy, top, yaw + 180.0)


def conf_table(C, x0, y0, x1, y1, z=FLOOR, top="M_IntWoodDark", h=0.74):
    """Meeting table (procedural, real size: 0.74 m top) with two pedestal legs."""
    C.box(x0, y0, z + h - 0.05, x1, y1, z + h, top)
    lx = (x1 - x0) > (y1 - y0)
    for t in (0.2, 0.8):
        if lx:
            xm = x0 + (x1 - x0) * t
            C.box(xm - 0.1, y0 + 0.15, z, xm + 0.1, y1 - 0.15, z + h - 0.05, K.METAL)
        else:
            ym = y0 + (y1 - y0) * t
            C.box(x0 + 0.15, ym - 0.1, z, x1 - 0.15, ym + 0.1, z + h - 0.05, K.METAL)


def on_top(C, x, y, top, yaw, w, d, kind="office", seed=0, mat="M_IntFabricGreen", table=False, seats=4, length=1.2):
    """Things on a catalog desk / table: a thin blotter or table cloth (solid, so the things stand on it) and
    DTL.desk_set (kind: student | office | teacher | reception) or DTL.table_set (table=True: dining | cafe ...)."""
    with C.at(x, y, top, yaw):
        C.mb.box((0, 0, 0.002), (w, d, 0.004), mat)
    if table:
        C.dt("table_set", x, y, top + 0.004, yaw, kind, seats, seed, length)
    else:
        C.dt("desk_set", x, y, top + 0.004, yaw, kind, seed, w, d)


def reading_lamp(C, x, y, z, yaw=0.0):
    """Banker's lamp (no-collision dressing)."""
    with C.at(x, y, z, yaw):
        C.nc.cylinder((0, 0, 0), 0.08, 0.02, K.TRIM_GOLD, seg=10)
        C.nc.cylinder((0, 0, 0.02), 0.01, 0.3, K.TRIM_GOLD, seg=6)
        C.nc.box((0, -0.05, 0.33), (0.3, 0.12, 0.06), "M_IntFabricGreen")
        C.nc.box((0, -0.05, 0.3), (0.26, 0.09, 0.01), K.GLOW)


def wall_unit(C, side, wc, a, b, kind="cabinet", z=FLOOR, seed=0, h=None, deco=True):
    """A run of built-in storage along a local wall from a to b: cabinet (low cupboards + a worktop with
    things) | shelf (open shelves to 2.1 m, filled) | cubby (pigeon holes). It is broken at every door and at
    windows that reach down to it. deco=False: a bare worktop (the caller puts its own things on it)."""
    top = h or {"cabinet": 0.9, "shelf": 2.1, "cubby": 1.2}[kind]
    runs = C.wall_runs(side, wc, a, b, z + 0.02, z + top + 0.04)
    if runs != [(a, b)]:
        for k, (ra, rb) in enumerate(runs):
            wall_unit(C, side, wc, ra, rb, kind, z, seed + 50 * k, h, deco)
        return
    rnd = random.Random(seed)
    yaw = WALL_YAW[side]
    L = b - a
    m = (a + b) / 2
    x, y = (wc, m) if side in ("-x", "+x") else (m, wc)
    s = -1 if side in ("+x", "+y") else 1
    if kind == "cabinet":
        d, hh = 0.45, h or 0.9
        with C.at(x, y, z, yaw):
            C.mb.box((0, -d / 2, hh / 2), (L, d, hh), K.TRIM_WHITE)
            C.mb.box((0, -d / 2 - 0.01, hh + 0.015), (L + 0.02, d + 0.04, 0.03), "M_IntWood")
            n = max(1, int(L / 0.6))
            for i in range(n):
                u = -L / 2 + L * (i + 0.5) / n
                C.nc.box((u + L / n / 2, -d - 0.003, hh / 2), (0.008, 0.006, hh - 0.08), K.METAL)
                C.nc.box((u + L / n * 0.3, -d - 0.015, hh * 0.75), (0.1, 0.02, 0.02), K.METAL)
        topz = z + hh + 0.03
        for k in range(int(L / 0.9) if deco else 0):
            u = -L / 2 + 0.45 + k * 0.9
            if not C.wall_free(side, wc, m + u, 0.32, topz, topz + 0.4, 0.05):
                rnd.random()
                continue                                    # (nothing stands in front of a window)
            px, py = (x + s * 0.22, y + u) if side in ("-x", "+x") else (x + u, y + s * 0.22)
            pick = rnd.random()
            if pick < 0.3:
                C.dt("book_stack", px, py, topz, yaw, rnd.randint(2, 5), seed + k)
            elif pick < 0.5:
                C.dt("paper_stack", px, py, topz, yaw, rnd.randint(3, 9), seed + k)
            elif pick < 0.65:
                C.prop(rnd.choice(("SM_Int_PottedPlant", "SM_Int_VaseB", "SM_Int_AlarmClock", "SM_Int_PhotoFrame")),
                       px, py, topz, yaw + rnd.uniform(-20, 20))
            elif pick < 0.8:
                C.prop("SM_Int_Binder", px, py, topz, yaw + rnd.uniform(-5, 5))
    elif kind == "shelf":
        d, hh = 0.36, h or 2.1
        lv = [0.06, 0.45, 0.85, 1.25, 1.65]
        with C.at(x, y, z, yaw):
            C.mb.box((0, -0.01, hh / 2), (L, 0.02, hh), "M_IntWood")
            n = max(1, int(L / 0.9))
            for i in range(n + 1):
                C.mb.box((-L / 2 + L * i / n, -d / 2, hh / 2), (0.03, d, hh), "M_IntWood")
            for zz in lv + [hh - 0.03]:
                C.mb.box((0, -d / 2, zz), (L, d, 0.025), "M_IntWood")
        nb = max(1, int(L / 0.9))
        for i in range(nb):     # (DTL.shelf_fill's book rows are avoided: see the kit note in the report)
            u = -L / 2 + L * (i + 0.5) / nb
            px, py = (x + s * d / 2, y + u) if side in ("-x", "+x") else (x + u, y + s * d / 2)
            shelf_books(C, px, py, yaw, [v + 0.013 for v in lv], L / nb - 0.06, d - 0.04, seed + i, 0.8, 0.3, z,
                        "store" if i % 4 == 3 else "books")
    elif kind == "cubby":
        d, hh = 0.4, h or 1.2
        with C.at(x, y, z, yaw):
            C.mb.box((0, -d / 2, hh / 2), (L, d, hh), "M_IntWood")
            nx, nz = max(1, int(L / 0.32)), 3
            C.nc.box((0, -d - 0.004, hh / 2), (L - 0.04, 0.006, hh - 0.08), "M_IntWoodDark", skip=("+y",))
            for i in range(1, nx):
                C.nc.box((-L / 2 + L * i / nx, -d - 0.01, hh / 2), (0.03, 0.012, hh - 0.08), "M_IntWood",
                         skip=("+y", "-z", "+z"))
            for j in range(1, nz):
                C.nc.box((0, -d - 0.01, 0.06 + (hh - 0.12) * j / nz), (L - 0.04, 0.012, 0.03), "M_IntWood",
                         skip=("+y",))
            for i in range(nx):
                for j in range(nz):
                    if rnd.random() < 0.4:
                        u = -L / 2 + L * (i + 0.5) / nx
                        zz = 0.08 + (hh - 0.12) * (j + 0.5) / nz
                        C.nc.box((u, -d - 0.02, zz - 0.06), (L / nx - 0.1, 0.02, 0.14),
                                 rnd.choice(DTL.BOOKS + ("M_IntPaper",)), skip=("+y", "-z"))


def clip_rect(poly, x0, y0, x1, y1):
    """Sutherland-Hodgman clip of a convex polygon against an axis aligned rectangle."""
    def clip(pts, inside, inter):
        out = []
        for i in range(len(pts)):
            cur, prev = pts[i], pts[i - 1]
            if inside(cur):
                if not inside(prev):
                    out.append(inter(prev, cur))
                out.append(cur)
            elif inside(prev):
                out.append(inter(prev, cur))
        return out

    def ix(xv):
        return lambda p, q: (xv, p[1] + (q[1] - p[1]) * (xv - p[0]) / (q[0] - p[0]))

    def iy(yv):
        return lambda p, q: (p[0] + (q[0] - p[0]) * (yv - p[1]) / (q[1] - p[1]), yv)

    for inside, inter in ((lambda p: p[0] >= x0 - 1e-9, ix(x0)), (lambda p: p[0] <= x1 + 1e-9, ix(x1)),
                          (lambda p: p[1] >= y0 - 1e-9, iy(y0)), (lambda p: p[1] <= y1 + 1e-9, iy(y1))):
        poly = clip(poly, inside, inter)
        if len(poly) < 3:
            return []
    out = []
    for p in poly:
        if not out or math.hypot(p[0] - out[-1][0], p[1] - out[-1][1]) > 1e-5:
            out.append(p)
    if len(out) > 2 and math.hypot(out[0][0] - out[-1][0], out[0][1] - out[-1][1]) < 1e-5:
        out.pop()
    if len(out) < 3:
        return []
    area = 0.0
    for i in range(len(out)):
        area += out[i - 1][0] * out[i][1] - out[i][0] * out[i - 1][1]
    return out if abs(area) > 1e-4 else []


def sector(c, r0, r1, a, b):
    return [polar(r0, a, c), polar(r0, b, c), polar(r1, b, c), polar(r1, a, c)]


def lecture_tiers(C, c, rect, z0, r0, rows, depth, rise, aisles, ahalf=5.0, seg=10.0,
                  step="M_IntWoodFloor", riser="M_IntWood", desk="M_IntWood", seat="M_IntFabricBlue"):
    """Curved stepped seating of the GX lecture hall, clipped to the room rectangle (local coords).
    Tiers face the centre c (the teacher's podium), span 0..180 deg, the last tier runs on to the back wall.
    Radial aisles at the given angles climb in half steps (rise / 2 <= 0.2 m). Every tier carries a curved
    desk on its inner edge with a bench behind it."""
    x0, y0, x1, y1 = rect
    spans, cur = [], 0.0
    for a in sorted(aisles):
        spans.append((cur, a - ahalf))
        cur = a + ahalf
    spans.append((cur, 180.0))

    def piece(r_in, r_out, a, b, za, zb, mat, top, bottom=False):
        pts = clip_rect(sector(c, r_in, r_out, a, b), x0, y0, x1, y1)
        if pts:
            C.poly_prism(pts, za, zb, mat, top=top, bottom=bottom)

    for k in range(rows):
        r_in = r0 + depth * k
        r_out = r_in + depth if k < rows - 1 else 60.0
        zt = z0 + rise * (k + 1)
        for (a0, a1) in spans:
            n = max(1, int(math.ceil((a1 - a0) / seg - 1e-6)))
            for i in range(n):
                a = a0 + (a1 - a0) * i / n
                b = a0 + (a1 - a0) * (i + 1) / n
                piece(r_in, r_out, a, b, z0, zt, riser, step)
                piece(r_in + 0.05, r_in + 0.45, a, b, zt + 0.68, zt + 0.72, desk, desk, True)    # desk top
                piece(r_in + 0.05, r_in + 0.08, a, b, zt, zt + 0.68, "M_IntWoodDark", None)     # modesty panel
                piece(r_in + 0.78, r_in + 1.13, a, b, zt, zt + 0.44, "M_IntWoodDark", seat)      # bench
        for a in aisles:
            rm = r_in + min(depth, 2.0) / 2
            piece(r_in, rm, a - ahalf, a + ahalf, z0, zt - rise / 2, riser, step)
            piece(rm, r_out if k < rows - 1 else r_in + depth, a - ahalf, a + ahalf, z0, zt, riser, step)
            if k == rows - 1:
                piece(r_in + depth, 60.0, a - ahalf, a + ahalf, z0, zt, riser, step)
            # gold nosing on the aisle steps
            piece(r_in, r_in + 0.05, a - ahalf, a + ahalf, zt - rise / 2, zt - rise / 2 + 0.006, K.TRIM_GOLD,
                  None)
            piece(rm, rm + 0.05, a - ahalf, a + ahalf, zt, zt + 0.006, K.TRIM_GOLD, None)


def duel_disk(C, x, y, z, yaw):
    """Small GX style duel disk lying on a shelf / table (dressing)."""
    with C.at(x, y, z, yaw):
        C.nc.cylinder((0, 0, 0), 0.09, 0.06, "M_IntMetal", seg=10)
        C.nc.box((0.0, 0.0, 0.035), (0.32, 0.1, 0.03), "M_IntMetal")
        C.nc.box((0.33, 0.0, 0.02), (0.5, 0.17, 0.02), BLUE_T)
        for k in range(5):
            C.nc.box((0.13 + k * 0.1, 0.0, 0.032), (0.07, 0.1, 0.006), "M_IntPaper")
        C.nc.cylinder((0, 0, 0.06), 0.05, 0.01, "M_IntScreen", seg=10)


def card_fan(C, x, y, z, n=5, yaw=0.0, mats=("M_CardPack", "M_CardPackBlue", "M_CardPackPurple", "M_IntPaper")):
    """A few duel monster cards scattered on a table (dressing)."""
    for i in range(n):
        with C.at(x + (i - n / 2) * 0.09, y + ((i * 37) % 5) * 0.02, z, yaw + (i * 23) % 50 - 25):
            C.nc.box((0, 0, 0.003), (0.06, 0.087, 0.006), mats[i % len(mats)])


def plinth_bust(C, x, y, yaw, mat="M_Marble", z=FLOOR):
    C.box(x - 0.3, y - 0.3, z, x + 0.3, y + 0.3, z + 1.05, mat)
    C.box(x - 0.34, y - 0.34, z + 1.05, x + 0.34, y + 0.34, z + 1.1, K.TRIM_GOLD)
    C.prop("SM_Int_Bust", x, y, z + 1.1, yaw)


def trophy(C, x, y, z, s=1.0, mat=K.TRIM_GOLD):
    C.nc.lathe([(0.07 * s, 0.0), (0.07 * s, 0.03 * s), (0.025 * s, 0.05 * s), (0.02 * s, 0.14 * s),
                (0.09 * s, 0.22 * s), (0.08 * s, 0.3 * s)], mat, seg=10, center=C.P(x, y, z))


def chair_row(C, x0, x1, y, z, yaw, name="SM_Int_WoodChair", step=0.7):
    n = max(1, int((x1 - x0) / step) + 1)
    for i in range(n):
        C.prop(name, x0 + (x1 - x0) * (i / (n - 1) if n > 1 else 0.5), y, z, yaw)


def dining(C, x, y, yaw=0.0, chairs=6, table="SM_Int_DiningTable", chair="SM_Int_WoodChair", length=1.6, side=0.6,
           z=FLOOR, setting=None, seed=0):
    """Table (long side along local x of yaw) with chairs on both long sides. The default table is the
    catalog dining table at 0.9 scale (2.03 x 1.25 m, 0.74 m top - SM_Int_Table is a 0.55 m low table)."""
    a = math.radians(yaw)

    def Pp(dx, dy):
        return (x + dx * math.cos(a) - dy * math.sin(a), y + dx * math.sin(a) + dy * math.cos(a))
    if table == "SM_Int_DiningTable":
        side, length = max(side, 0.72), max(length, 1.3)
        tl, tw = length + 0.5, 0.9
        with C.at(x, y, z, yaw):
            C.mb.box((0, 0, 0.72), (tl, tw, 0.04), "M_IntWood")
            C.mb.box((0, 0, 0.66), (tl - 0.12, tw - 0.12, 0.08), "M_IntWoodDark")
            for sx in (-1, 1):
                for sy in (-1, 1):
                    C.mb.box((sx * (tl / 2 - 0.08), sy * (tw / 2 - 0.08), 0.33), (0.06, 0.06, 0.66), "M_IntWoodDark")
        if setting:
            on_top(C, x, y, z + 0.74, yaw, tl - 0.2, tw - 0.15, setting, seed, "M_IntFabricWhite", True, chairs, length)
    else:
        C.prop(table, x, y, z, yaw)
    per = chairs // 2
    for i in range(per):
        dx = -length / 2 + length * (i + 0.5) / per
        for s in (-1, 1):
            px, py = Pp(dx, s * side)
            C.prop(chair, px, py, z, yaw + (180 if s < 0 else 0))      # sitter faces the table
    if chairs % 2:
        px, py = Pp(length / 2 + 0.5, 0)
        C.prop(chair, px, py, z, yaw - 90)


def sofa_corner(C, x, y, yaw, z=FLOOR, rug=None):
    """Sofa facing local -Y (of yaw) with a coffee table and two armchairs (catalog props)."""
    a = math.radians(yaw)

    def Pp(dx, dy):
        return (x + dx * math.cos(a) - dy * math.sin(a), y + dx * math.sin(a) + dy * math.cos(a))
    C.prop("SM_Int_Sofa", x, y, z, yaw)
    C.prop("SM_Int_CoffeeTable", *Pp(0, -1.3), z, yaw)
    for s in (-1, 1):
        C.prop("SM_Int_Armchair", *Pp(s * 1.7, -1.5), z, yaw + 180 + s * 70)     # turned towards the table
    if rug:
        cx, cy = Pp(0, -1.2)
        hw, hd = (1.9, 1.3) if abs(math.cos(a)) > 0.5 else (1.3, 1.9)
        C.rug(cx - hw, cy - hd, cx + hw, cy + hd, rug, K.TRIM_GOLD, z + 0.01)


# ============================================================================ ACADEMY
def _podium_and_steps(mb):
    # lobby + portico podium (floor of the walkable interior route)
    mb.box_mm((-LX, LY0, -4.0), (LX, LY1, FLOOR), "M_AcademyStone", mats={"+z": "M_MarbleFloor"})
    mb.box_mm((-25.0, -76.0, -4.0), (25.0, LY0, FLOOR), "M_AcademyStone")
    # gold inlay line at the portico threshold
    mb.box_mm((-25.0, -76.05, FLOOR - 0.06), (25.0, -75.85, FLOOR + 0.005), "M_Gold")
    # monumental front steps: 10 x 0.2 m risers, 0.6 m treads
    mb.box_mm((-25.0, -82.0, -4.0), (25.0, -76.0, 0.0), "M_AcademyStone")
    mb.stairs((0.0, -82.0, 0.0), 90, 50.0, 10, 0.2, 0.6, "M_AcademyStone")
    # stair cheeks with lamp pedestals
    for s in (-1, 1):
        xa, xb = sorted((s * 25.0, s * 29.5))
        mb.box_mm((xa, -82.0, -4.0), (xb, LY0, FLOOR + 0.9), "M_AcademyStone")
        mb.box_mm((xa - 0.1, -82.1, FLOOR + 0.9), (xb + 0.1, LY0, FLOOR + 1.05), "M_Gold")
        # pedestal with a small obelisk lamp
        cx = s * 27.25
        mb.box_mm((cx - 1.3, -81.6, FLOOR + 1.05), (cx + 1.3, -79.0, FLOOR + 2.4), "M_AcademyWall")
        mb.box_mm((cx - 1.4, -81.7, FLOOR + 2.4), (cx + 1.4, -78.9, FLOOR + 2.6), "M_AcademyBlue")
        mb.lathe([(0.75 * SQ2, FLOOR + 2.6), (0.45 * SQ2, FLOOR + 6.4)], "M_AcademyWall", seg=4,
                 angle0=math.pi / 4, smooth=False, center=(cx, -80.3, 0.0), cap_bottom=False)
        mb.box_mm((cx - 0.55, -80.85, FLOOR + 6.4), (cx + 0.55, -79.75, FLOOR + 7.3), "M_LampGlow")
        mb.pyramid((cx, -80.3, FLOOR + 7.3), 1.3, 1.3, 1.1, "M_Gold")


def glass_screen(mb, aset, pos, yaw, W, H, dw, dh, style, frame="M_AcademyBlue", trim="M_Gold"):
    """Glazed screen filling a W x H opening (pos = bottom centre on the wall's middle plane, local -Y outside)
    with a central double automatic door dw x dh, side lights with kick plates and a transom light."""
    hw = W / 2
    with mb.at(pos, rot=yaw):
        for sx in (-1, 1):
            mb.box((sx * (dw / 2 + 0.1), 0, H / 2), (0.2, 0.22, H), trim)            # door posts
            mb.box((sx * (hw - 0.06), 0, H / 2), (0.12, 0.18, H), frame)             # edge posts
            side = hw - 0.12 - (dw / 2 + 0.2)
            cx = sx * (dw / 2 + 0.2 + side / 2)
            mb.box((cx, 0, 0.09), (side, 0.16, 0.18), frame)                          # kick rail
            mb.box((cx, 0, (0.18 + dh) / 2), (side, 0.03, dh - 0.18), "M_GlassClear")
            if side > 2.0:
                mb.box((cx, 0, dh / 2), (0.08, 0.14, dh), frame)                      # mullion
            mb.box((cx, 0, dh * 0.5), (side, 0.12, 0.08), frame)                      # mid rail
        mb.box((0, 0, dh + 0.1), (W - 0.24, 0.22, 0.2), trim)                         # transom bar
        if H - dh > 0.6:
            mb.box((0, 0, (dh + 0.2 + H) / 2), (W - 0.24, 0.03, H - dh - 0.2), "M_GlassClear")
            n = max(1, int(W / 2.5))
            for k in range(1, n):
                mb.box((-hw + W * k / n, 0, (dh + 0.2 + H) / 2), (0.08, 0.14, H - dh - 0.2), frame)
        mb.box((0, 0, H - 0.06), (W, 0.18, 0.12), frame)
    aset.door(pos, yaw, dw, dh, style, double=True)


def _lobby_shell(mb, aset):
    split = 9.0                       # wall built in two layers so windows can stack
    win = dict(glass="M_GlassClear", frame="M_WindowFrame")     # real windows: the hall is walk-in
    low = {0: [dict(u=LX, w=10.0, z0=0.0, z1=split)], 1: [], 2: [dict(u=LX, w=12.0, z0=0.0, z1=split)], 3: []}
    up = {0: [], 1: [], 2: [], 3: []}
    for x in (11.0, 19.0, 26.8):
        for sx in (-1, 1):
            w = 3.0 if x < 26 else 2.4
            low[0].append(dict(u=LX + sx * x, w=w, z0=1.6, z1=6.8, **win))
            up[0].append(dict(u=LX + sx * x, w=w, z0=0.6, z1=4.4, **win))
    t = LWALL
    for y in LOBBY_WIN_LOW:
        low[1].append(dict(u=y - (LY0 + t), w=2.6, z0=1.6, z1=6.8, **win))
        low[3].append(dict(u=(LY1 - t) - y, w=2.6, z0=1.6, z1=6.8, **win))
    for y in LOBBY_WIN_UP:
        up[1].append(dict(u=y - (LY0 + t), w=2.6, z0=0.6, z1=4.4, **win))
        up[3].append(dict(u=(LY1 - t) - y, w=2.6, z0=0.6, z1=4.4, **win))
    # front/back walls run full width, side walls butt between them (no coplanar corner overlaps)
    segs = [((-LX, LY0), (LX, LY0)), ((LX, LY0 + t), (LX, LY1 - t)), ((LX, LY1), (-LX, LY1)),
            ((-LX, LY1 - t), (-LX, LY0 + t))]
    for z0, hh, ops in ((FLOOR, split, low), (FLOOR + split, LTOP - FLOOR - split, up)):
        for i, (a, b) in enumerate(segs):
            mb.wall(a, b, z0, hh, t, "M_AcademyWall", openings=ops[i])
    # ceiling slab
    mb.box_mm((-LX + LWALL, LY0 + LWALL, LCEIL), (LX - LWALL, LY1 - LWALL, LCEIL + 1.0), "M_AcademyWall")
    # exterior trims: base band, gold line, blue cornice
    rect_band(mb, -LX, LY0, LX, LY1, FLOOR, FLOOR + 0.45, 0.12, "M_AcademyBlue", sides="ew")
    rect_band(mb, -LX, LY0, LX, LY1, 16.2, 16.45, 0.25, "M_Gold", sides="sew")
    rect_band(mb, -LX, LY0, LX, LY1, 16.45, 18.0, 0.45, "M_AcademyBlue", sides="sew")
    # pilasters on the side walls, one on every pier (the middle one used to run up across a window)
    for s in (-1, 1):
        for y in LOBBY_PILASTERS:
            xa, xb = sorted((s * LX, s * (LX + 0.35)))
            mb.box_mm((xa, y - 0.6, FLOOR), (xb, y + 0.6, 16.2), "M_AcademyWall")
    # hipped roof over the entrance hall
    cy = (LY0 + LY1) / 2
    mb.hip_roof((0.0, cy, LTOP), 2 * LX, LY1 - LY0, 5.0, "M_AcademyRoof", overhang=1.0)
    r = (2 * LX - (LY1 - LY0)) / 2
    mb.beam((-r, cy, LTOP + 5.0), (r, cy, LTOP + 5.0), 0.4, 0.4, "M_Gold")
    # threshold strips in the portal passages
    mb.box_mm((-6.0, LY1 - LWALL, FLOOR - 0.05), (6.0, LY1 + DT, FLOOR + 0.005), "M_MarbleFloor")
    mb.box_mm((-5.0, LY0, FLOOR - 0.05), (5.0, LY0 + LWALL, FLOOR + 0.005), "M_Gold")
    # glazed screens with automatic doors in the two monumental openings
    glass_screen(mb, aset, (0.0, LY0 + LWALL / 2, FLOOR), 0.0, 10.0, 9.0, 4.0, 4.4, "academy")
    glass_screen(mb, aset, (0.0, LY1 + 0.1, FLOOR), 0.0, 12.0, 9.0, 5.0, 4.6, "academy")


def _portico(mb, aset):
    yc = -73.0
    ch = 13.0                                   # column height (z 2..15)
    ze = FLOOR + ch
    for x in (7.0, 15.0, 23.0):
        for s in (-1, 1):
            mb.column((s * x, yc, FLOOR), 0.9, ch, "M_AcademyWall", seg=16, cap_mat="M_Gold")
            # antae on the facade behind each column
            mb.box_mm((s * x - 0.9, LY0 - 0.4, FLOOR), (s * x + 0.9, LY0, ze), "M_AcademyWall")
    # entrance surround (gold) on the facade
    mb.box_mm((-5.6, LY0 - 0.25, FLOOR), (-5.0, LY0 + 0.02, 11.6), "M_Gold")
    mb.box_mm((5.0, LY0 - 0.25, FLOOR), (5.6, LY0 + 0.02, 11.6), "M_Gold")
    mb.box_mm((-5.6, LY0 - 0.25, 11.0), (5.6, LY0 + 0.02, 11.6), "M_Gold")
    mb.box_mm((-4.5, LY0 - 0.3, 12.1), (4.5, LY0, 13.7), "M_AcademyBlue")   # transom plaque
    mb.box_mm((-4.6, LY0 - 0.35, 11.95), (4.6, LY0, 12.1), "M_Gold")
    mb.box_mm((-4.6, LY0 - 0.35, 13.7), (4.6, LY0, 13.85), "M_Gold")
    # entablature
    mb.box_mm((-25.5, -75.8, ze), (25.5, LY0, ze + 1.0), "M_AcademyWall")
    mb.box_mm((-25.5, -75.85, ze + 1.0), (25.5, LY0, ze + 1.15), "M_Gold")
    mb.box_mm((-25.3, -75.6, ze + 1.15), (25.3, LY0, ze + 2.55), "M_AcademyBlue")
    mb.box_mm((-26.2, -76.6, ze + 2.55), (26.2, LY0, ze + 3.3), "M_AcademyWall")
    mb.box_mm((-26.25, -76.65, ze + 3.3), (26.25, LY0, ze + 3.45), "M_Gold")
    # coffer beams under the portico ceiling
    mb.box_mm((-25.0, -70.4, ze - 0.6), (25.0, -69.6, ze), "M_AcademyBlue")
    for x in (-19.0, -11.0, -3.0, 3.0, 11.0, 19.0):
        mb.box_mm((x - 0.3, -75.6, ze - 0.5), (x + 0.3, LY0, ze), "M_AcademyBlue")
    # stepped attic carrying the crest
    za = ze + 3.45
    mb.box_mm((-11.5, -75.6, za), (11.5, LY0, za + 5.0), "M_AcademyWall")
    mb.box_mm((-11.6, -75.7, za + 5.0), (11.6, LY0, za + 5.2), "M_Gold")
    mb.box_mm((-7.5, -75.0, za + 5.2), (7.5, LY0, za + 7.0), "M_AcademyWall")
    mb.box_mm((-7.6, -75.1, za + 7.0), (7.6, LY0, za + 7.2), "M_Gold")
    mb.box_mm((-3.5, -74.5, za + 7.2), (3.5, LY0, za + 8.0), "M_AcademyBlue")
    mb.box_mm((-3.6, -74.6, za + 8.0), (3.6, LY0, za + 8.15), "M_Gold")
    emblem(mb, (0.0, -75.6, za + 3.2), 3.3, yaw=0.0, depth=0.4)
    for s in (-1, 1):
        xa, xb = sorted((s * 11.5, s * 18.0))
        mb.prism([(xa, -75.6), (xb, -75.6), (xb, LY0), (xa, LY0)], za, za + 0.9, "M_AcademyWall")
        mb.box_mm((xa, -75.7, za + 0.9), (xb, LY0, za + 1.05), "M_Gold")
    aset.text("DUEL ACADEMY", (0.0, -75.63, ze + 1.85), 0.0, size=1.1, color=(1.0, 0.82, 0.35), emissive=True)
    aset.text("WELCOME, DUELISTS", (0.0, LY0 - 0.33, 12.9), 0.0, size=0.55, color=(1.0, 0.85, 0.4))


def _drum(mb, nocol):
    pts = ngon(16, DR, DA0, DC)
    win_faces = {45.0, 67.5, 90.0, 112.5, 135.0, 225.0, 247.5, 292.5, 315.0}
    low_faces = {45.0, 135.0, 225.0, 247.5, 292.5, 315.0}
    for i in range(16):
        a, b = pts[i], pts[(i + 1) % 16]
        mid = (22.5 * (i + 1)) % 360.0
        L = math.hypot(b[0] - a[0], b[1] - a[1])
        ops = []
        if abs(mid - 270.0) < 0.1:
            ops = [dict(u=L / 2, w=12.0, z0=FLOOR + 4.0, z1=FLOOR + 4.0 + 9.0)]
        elif mid in (0.0, 180.0):    # duelist passages into the waiting rooms of the classroom wings
            ops = [dict(u=L / 2, w=DUEL_W, z0=FLOOR + 4.0, z1=FLOOR + 4.0 + DUEL_H)]
        mb.wall(a, b, -4.0, DH + 4.0, DT, "M_AcademyWall", openings=ops)
        if mid in win_faces:
            mb.facade_windows(a, b, [12.6], 2, 2.2, 8.6)
        if mid in low_faces:
            fwin(mb, a, b, 4.0, 2, 1.8, 4.4, pitch_w=2.2)      # on the axes of the tall windows above
        # frieze roundels
        roundel(mb, (*polar(DAPO + 0.18, mid, DC), 25.4), mid + 90.0, 1.25, "M_AcademyYellow"
                if mid in (270.0,) else "M_AcademyBlue")
    # pilasters at the vertices
    for i in range(16):
        ang = DA0 + 22.5 * i
        vx, vy = polar(DR, ang, DC)
        with mb.at((vx, vy, 0.0), rot=ang):
            mb.box((-0.05, 0.0, (FLOOR + 22.8) / 2), (0.8, 1.7, 22.8 - FLOOR), "M_AcademyWall")
            mb.box((0.0, 0.0, 22.2), (0.95, 1.9, 0.5), "M_Gold")
    # horizontal bands
    drum_band(mb, DR + 0.4, DR - 0.6, -4.0, FLOOR - 0.1, "M_AcademyStone")
    drum_band(mb, DR + 0.3, DR - 0.6, 22.8, 23.15, "M_Gold")
    drum_band(mb, DR + 0.18, DR - 0.6, 23.15, 27.6, "M_AcademyBlue")
    drum_band(mb, DR + 0.3, DR - 0.6, 27.6, 27.9, "M_Gold")
    drum_band(mb, DR + 1.3, DR - 0.6, 27.9, 29.3, "M_AcademyRoof")
    drum_band(mb, DR + 0.25, DR - 0.6, 29.3, 29.5, "M_Gold")
    drum_band(mb, DR + 0.15, DR - 0.6, DH - 0.1, DH + 0.15, "M_AcademyBlue")
    # roof slab ring with the square oculus (ceiling of the arena)
    outer = drum_pts32(DR - 0.6)
    inner = [square_pt(OCULUS, k * 11.25, DC) for k in range(32)]
    ring_between(mb, outer, inner, ROOF_Z, ROOF_Z + 1.0, top="M_AcademyRoof", bottom="M_AcademyBlue",
                 side="M_AcademyWall", outer_side=False)


def _pyramid(mb):
    cx, cy = DC
    z = ROOF_Z + 1.0
    steps, rise, inset = 7, 3.6, 2.5
    for i in range(steps):
        ho = 26.0 - inset * i
        square_frame(mb, cx, cy, z, z + rise, ho, OCULUS, "M_AcademyRoof", inner_mat="M_AcademyWall")
        # (its top 3 cm over the step: the band lies on the roof, not in its plane)
        rect_band(mb, cx - ho, cy - ho, cx + ho, cy + ho, z + rise - 0.4, z + rise + 0.03, 0.1, "M_Gold")
        # small blue-glass slits on each riser (Egyptian rhythm)
        if i < steps - 1:
            nwin = max(2, int(ho * 2 / 6.0))
            for k in range(4):
                ang = -90.0 + 90.0 * k
                with mb.at((cx, cy, 0.0), rot=ang + 90.0):
                    # local -Y faces outward
                    for j in range(nwin):
                        u = -ho + (j + 0.5) * (2 * ho / nwin)
                        mb.box((u, -ho - 0.04, z + rise * 0.45), (0.9, 0.1, rise * 0.5), "M_Glass")
                        mb.box((u, -ho - 0.07, z + rise * 0.45 + rise * 0.25 + 0.06),
                               (1.2, 0.14, 0.12), "M_Gold")
        z += rise
    # glass apex
    top = z
    hb = 26.0 - inset * (steps - 1)
    H = 13.0
    apex = (cx, cy, top + H)
    mb.pyramid((cx, cy, top), hb * 2, hb * 2, H, "M_GlassClear", base=False)
    corners = [(cx - hb, cy - hb), (cx + hb, cy - hb), (cx + hb, cy + hb), (cx - hb, cy + hb)]
    for (x, y) in corners:
        mb.beam((x, y, top), apex, 0.45, 0.45, "M_Gold")
    for k in range(4):
        (x0, y0), (x1, y1) = corners[k], corners[(k + 1) % 4]
        mx, my = (x0 + x1) / 2, (y0 + y1) / 2
        mb.beam((mx, my, top), apex, 0.25, 0.25, "M_Gold")
        for t in (0.33, 0.62):
            pa = (x0 + (cx - x0) * t, y0 + (cy - y0) * t, top + H * t)
            pb = (x1 + (cx - x1) * t, y1 + (cy - y1) * t, top + H * t)
            mb.beam(pa, pb, 0.25, 0.25, "M_Gold")
    cap_h = 3.3
    cap_w = hb * 2 * (cap_h - 0.1) / H + 0.35
    mb.pyramid((cx, cy, top + H - cap_h + 0.1), cap_w, cap_w, cap_h + 0.25, "M_Gold")


def _open_soffit(mb, n0, eave, xa, y0, xb, y1):
    """Replace the flat underside of a hip roof (faces from index n0) by a soffit ring under the overhang, so the
    roof space above the top storey's ceiling is not closed off below the eave."""
    keep, zs = [], None
    for i in range(n0, len(mb.faces)):
        zz = [mb.verts[k].z for k in mb.faces[i]]
        if max(zz) - min(zz) < 1e-3 and max(zz) < eave:
            zs = zz[0]
            continue
        keep.append(i)
    idx = list(range(n0)) + keep
    mb.faces = [mb.faces[i] for i in idx]
    mb.face_mats = [mb.face_mats[i] for i in idx]
    mb.face_smooth = [mb.face_smooth[i] for i in idx]
    if zs is not None:
        o = 1.0
        for (a, b, c, d) in ((xa - o, y0 - o, xb + o, y0), (xa - o, y1, xb + o, y1 + o), (xa - o, y0, xa, y1),
                             (xb, y0, xb + o, y1)):
            mb.box_mm((a, b, zs), (c, d, zs + 0.01), "M_AcademyRoof")


def _wing_facade_common(mb, xa, xb, y0, y1, eave, roof_h, ridge_axis="x", hollow=None):
    if hollow:      # (z0, z1): a walk-in storey; its walls are built separately
        mb.box_mm((xa, y0, -4.0), (xb, y1, hollow[0]), "M_AcademyWall", mats={"+z": K.MARBLEFLOOR})
        if hollow[1] < eave - 1.4:
            mb.box_mm((xa, y0, hollow[1]), (xb, y1, eave - 1.4), "M_AcademyWall", mats={"-z": K.CEIL})
    else:
        mb.box_mm((xa, y0, -4.0), (xb, y1, eave - 1.4), "M_AcademyWall")
    # (the bands reach 0.3 m into the wall: 1 cm short of the floors and ceilings they would share a plane with)
    rect_band(mb, xa, y0, xb, y1, -4.0, FLOOR - 0.01, 0.25, "M_AcademyStone")
    for z in (6.4, 10.9, 15.4):
        rect_band(mb, xa, y0, xb, y1, z + 0.01, z + 0.19, 0.16, "M_AcademyBlue")
    rect_band(mb, xa, y0, xb, y1, eave - 1.4, eave - 1.15, 0.3, "M_Gold")
    rect_band(mb, xa, y0, xb, y1, eave - 1.15, eave, 0.7, "M_AcademyBlue")
    cx, cy = (xa + xb) / 2, (y0 + y1) / 2
    w, d = xb - xa, y1 - y0
    if ridge_axis == "x":
        mb.hip_roof((cx, cy, eave), w, d, roof_h, "M_AcademyRoof", overhang=1.0)
        r = max(0.0, (w - d) / 2)
        mb.beam((cx - r, cy, eave + roof_h), (cx + r, cy, eave + roof_h), 0.4, 0.4, "M_Gold")
    else:
        n0 = len(mb.faces)
        with mb.at((cx, cy, eave), rot=90):
            mb.hip_roof((0, 0, 0), d, w, roof_h, "M_AcademyRoof", overhang=1.0)
        if hollow and hollow[1] > eave - 1.5:
            _open_soffit(mb, n0, eave, xa, y0, xb, y1)
        # gold ridge beam along the ridge (world coordinates: it used to be given in the roof's rotated frame
        # after leaving it, which put a 64 m beam through the arena at y = 0, 7.8-8.2 m up, across the stands)
        r = max(0.0, (d - w) / 2)
        mb.beam((cx, cy - r, eave + roof_h), (cx, cy + r, eave + roof_h), 0.4, 0.4, "M_Gold")


ROWS = [3.0, 7.5, 12.0, 16.5]


RM = DR - DT / 2                  # drum mid-wall vertex radius (37.4)


def drum_mid_x(y, face_mid):
    """x on the drum mid-wall plane of the face centred at `face_mid` (deg) for a given y."""
    ca, sa = math.cos(face_mid * D2R), math.sin(face_mid * D2R)
    return DC[0] + (RM * COS_H - (y - DC[1]) * sa) / ca


def drum_mid_y(x, face_mid):
    ca, sa = math.cos(face_mid * D2R), math.sin(face_mid * D2R)
    return DC[1] + (RM * COS_H - (x - DC[0]) * ca) / sa


def _wings(mb, nocol, aset):
    """Classroom wings E/W of the drum. Their inner end follows the drum mid-wall so nothing pokes
    into the arena."""
    y0, y1, xo, eave, rh = WY0, WY1, WXO, 20.5, 6.5
    xa_ = drum_mid_x(y0, -22.5)
    for s in (-1, 1):
        # outer skin of the solid parts (below the floor, above the hollow storey). The drum-side faces sit
        # inside the drum wall and the outer end inside the end block, so only the long faces are needed.
        for (za, zb) in ((-4.0, FLOOR),):
            for (ax, ay), (bx, by) in (((xa_, y0), (xo, y0)), ((xo, y1), (xa_, y1))):
                (pa, pb) = ((s * ax, ay), (s * bx, by)) if s > 0 else ((s * bx, by), (s * ax, ay))
                mb.quad((*pa, za), (*pb, za), (*pb, zb), (*pa, zb), "M_AcademyWall")
        _wing_shell(mb, nocol, aset, s)
        bx0, bx1 = sorted((s * 34.7, s * 88.0))
        side_out = ""
        rect_band(mb, bx0, y0, bx1, y1, -4.0, FLOOR, 0.25, "M_AcademyStone", sides="sn" + side_out)
        for z in (6.4, 10.9, 15.4):
            rect_band(mb, bx0, y0, bx1, y1, z, z + 0.2, 0.16, "M_AcademyBlue", sides="sn" + side_out)
        rect_band(mb, bx0, y0, bx1, y1, eave - 1.4, eave - 1.15, 0.3, "M_Gold", sides="sn" + side_out)
        rect_band(mb, bx0, y0, bx1, y1, eave - 1.15, eave, 0.7, "M_AcademyBlue", sides="sn" + side_out)
        # hip roof starts just inside the drum wall (overhang 1 m)
        ra, rb = sorted((s * 37.2, s * 87.0))
        cx, w = (ra + rb) / 2, rb - ra
        mb.hip_roof((cx, (y0 + y1) / 2, eave), w, y1 - y0, rh, "M_AcademyRoof", overhang=1.0)
        r = (w - (y1 - y0)) / 2
        mb.beam((cx - r, (y0 + y1) / 2, eave + rh), (cx + r, (y0 + y1) / 2, eave + rh), 0.4, 0.4, "M_Gold")
        # windows (only on the free part of the facade); the ground row (and the hall clerestory) are real
        wa, wb = sorted((s * 40.0, s * 88.0))
        n = 14
        for zr in ROWS[2:]:
            fwin(mb, (wa, y0), (wb, y0), zr, n, 1.7, 2.5, cut=lambda c: True)
            fwin(mb, (wb, y1), (wa, y1), zr, n, 1.7, 2.5, cut=lambda c: True)
        fwin(mb, (wa, y0), (wb, y0), ROWS[1], n, 1.7, 2.5, cut=lambda c: True)
        # (none over the portal: the two either side of it were drawn as dummy windows - opaque pane and frame
        # across the outer 0.8 m of each side of the doorway, from 0.9 m up)
        fwin(mb, (wa, y0), (wb, y0), ROWS[0], n, 1.7, 2.5, cut=lambda c: True,
             skip=lambda c: abs(abs(c[0]) - 64.0) <= 2.4)
        fwin(mb, (wb, y1), (wa, y1), ROWS[0], n, 1.7, 2.5, cut=lambda c: abs(c[0]) < DR_X[1])
        fwin(mb, (wb, y1), (wa, y1), ROWS[1], n, 1.7, 2.5, cut=lambda c: True)
        xd = s * WING_AX
        for x in (s * xp for xp in WING_PILASTERS):
            mb.box_mm((x - 0.45, y0 - 0.35, FLOOR), (x + 0.45, y0 + 0.1, 19.1), "M_AcademyWall")
            mb.box_mm((x - 0.45, y1 - 0.1, FLOOR), (x + 0.45, y1 + 0.35, 19.1), "M_AcademyWall")
        # roof dormers on both long slopes
        for x in WING_DORMERS:
            dormer(mb, (s * x, y0), 0.0, eave, rh / 13.0)
            dormer(mb, (s * x, y1), 180.0, eave, rh / 13.0)
        # central portal with steps: blue surround around the real doorway, gold frame, automatic doors
        for (a, b, za, zb) in ((xd - 2.4, xd - 1.4, FLOOR, 6.0), (xd + 1.4, xd + 2.4, FLOOR, 6.0),
                               (xd - 1.4, xd + 1.4, FLOOR + PORTAL_H, 6.0)):
            mb.box_mm((a, y0 - 0.3, za), (b, y0 + 0.1, zb), "M_AcademyBlue")
        door_frame(mb, (xd, y0 - 0.3, FLOOR), 0.0, 2.8, PORTAL_H)
        mb.box_mm((xd - 1.4, y0 - 0.32, FLOOR - 0.2), (xd + 1.4, CORR_Y[0] + 0.02, FLOOR + 0.015), "M_Marble")
        aset.door((xd, (y0 - 0.3 + CORR_Y[0]) / 2, FLOOR), 0.0, 2.8, PORTAL_H, "academy", double=True)
        entry_steps(mb, (xd, y0 - 0.3), 0.0, 4.2)
        # dorm banners on the pilasters
        cols = ("M_AcademyRed", "M_AcademyYellow") if s < 0 else ("M_AcademyBlue", "M_AcademyYellow")
        for j, xx in enumerate((s * WING_PILASTERS[2], s * WING_PILASTERS[5])):
            banner(nocol, (xx, y0 - 0.5, 18.6), 0.0, 2.2, 9.0, cols[j])


def _end_blocks(mb, nocol, aset):
    y0, y1 = -40.0, 50.0
    for s in (-1, 1):
        xa, xb = sorted((s * 88.0, s * 114.0))
        _wing_facade_common(mb, xa, xb, y0, y1, 22.4, 8.0, ridge_axis="y", hollow=(FLOOR, PAV_ROOF))
        xo, xi = s * 114.0, s * 88.0
        rows = ROWS[2:] + [19.6]           # row 2 (7.5) is the walk-in upper storey: real windows
        yd = PAV_AX

        def cut(c):     # every ground-floor window is real
            return True

        def omit(c):    # ... and the two at the side portal are left out (they would cover its doorway)
            return abs(abs(c[0]) - 88.0) < 0.1 and abs(c[1] - yd) < 2.4
        if s > 0:
            segs = [((xo, y0), (xo, y1), 26), ((xi, 2.0), (xi, y0), 12), ((xi, y1), (xi, 28.0), 6)]
            segs_s = [((88.0, y0), (94.0, y0)), ((108.0, y0), (114.0, y0))]
            segs_n = [((94.0, y1), (88.0, y1)), ((114.0, y1), (108.0, y1))]
        else:
            segs = [((xo, y1), (xo, y0), 26), ((xi, y0), (xi, 2.0), 12), ((xi, 28.0), (xi, y1), 6)]
            segs_s = [((-114.0, y0), (-108.0, y0)), ((-94.0, y0), (-88.0, y0))]
            segs_n = [((-108.0, y1), (-114.0, y1)), ((-88.0, y1), (-94.0, y1))]
        segs += [(p0, p1, 1) for p0, p1 in segs_s + segs_n]
        for p0, p1, n in segs:
            for zr in rows:
                fwin(mb, p0, p1, zr, n, 1.7, ATTIC_WIN_H if zr > 19.0 else 2.5, cut=lambda c: True)
            fwin(mb, p0, p1, ROWS[0], n, 1.7, 2.5, cut=cut, omit=omit)
            fwin(mb, p0, p1, ROWS[1], n, 1.7, 2.5, cut=lambda c: True)
        # pilasters on the forecourt face (the one on the portal axis starts above the portal)
        for y in PAV_PILASTERS:
            xa_, xb_ = sorted((xi, xi - s * 0.35))
            mb.box_mm((xa_, y - 0.45, 6.0 if abs(y - yd) < 0.1 else FLOOR), (xb_, y + 0.45, 21.0), "M_AcademyWall")
        _end_block_shell(mb, nocol, aset, s)
        # roof dormers (outer slope + forecourt slope)
        sl = 8.0 / 13.0
        for y in PAV_DORMERS_OUT:
            dormer(mb, (xo, y), 90.0 * s, 22.4, sl)
        for y in PAV_DORMERS_IN:
            dormer(mb, (xi, y), -90.0 * s, 22.4, sl)
        # side portal into the forecourt: blue surround around the real doorway
        with mb.at((xi, yd, 0.0), rot=-90.0 * s):
            for (cx, w, za, zb) in ((-1.9, 1.0, FLOOR, 6.0), (1.9, 1.0, FLOOR, 6.0), (0.0, 2.8, FLOOR + PORTAL_H, 6.0)):
                mb.box((cx, -0.15, (za + zb) / 2), (w, 0.3, zb - za), "M_AcademyBlue")
            mb.box((0.0, 0.1, FLOOR - 0.0925), (2.8, 0.85, 0.215), "M_Marble")      # (over the landing's top)
        door_frame(mb, (xi - s * 0.3, yd, FLOOR), -90.0 * s, 2.8, PORTAL_H)
        aset.door((xi + s * 0.1, yd, FLOOR), -90.0 * s, 2.8, PORTAL_H, "academy", double=True)
        entry_steps(mb, (xi - s * 0.3, yd), -90.0 * s, 4.2)


def _wing_shell(mb, nocol, aset, s):
    """Hollow storey of a classroom wing (east coords, mirrored for s < 0): outer walls with the real
    ground-floor / clerestory windows and the main portal, floor slab and the lid under the solid upper part."""
    C = Ctx(aset, mb, nocol, Fr.make(mx=s < 0))
    x_in = 34.6                       # wall ends are buried in the drum wall
    hz = W_TOP - FLOOR
    ops = [WIN(x - x_in, 1.7, 1.0, 3.5) for x, _ in win_pos((40.0, WY0), (88.0, WY0), 14, 1.7)
           if abs(x - 64.0) > 2.4]
    ops += [WIN(x - x_in, 1.7, 5.5, 8.0) for x, _ in win_pos((40.0, WY0), (88.0, WY0), 14, 1.7)]
    ops.append(K.Door(64.0 - x_in, 2.8, PORTAL_H, style=None, trim_in=K.TRIM_GOLD))
    C.wall((x_in, WY0), (88.0, WY0), FLOOR, hz, CORR_Y[0] - WY0, "M_AcademyWall", inner=IN_WALL, ops=ops,
           base=BLUE_T)
    ops = []
    for x, _ in win_pos((88.0, WY1), (40.0, WY1), 14, 1.7):
        ops.append(WIN(88.0 - x, 1.7, 5.5, 8.0))
        if x < DR_X[1]:
            ops.append(WIN(88.0 - x, 1.7, 1.0, 3.5))
    C.wall((88.0, WY1), (x_in, WY1), FLOOR, hz, WY1 - HALL_Y[1], "M_AcademyWall", inner=IN_WALL, ops=ops,
           base=BLUE_T)
    C.box(37.27, WY0, FLOOR - 0.3, 88.0, WY1, FLOOR, "M_AcademyStone", mats={"+z": K.MARBLEFLOOR},
          skip=("-y", "+y"))
    C.box(37.27, WY0, W_CEIL, 88.0, WY1, W_TOP, "M_AcademyWall", mats={"-z": K.CEIL}, skip=("-y", "+y"))


EB_T = 0.5
EB_CX = (99.0, 103.0)             # end block corridor (inside faces)
EB_WX = (88.5, 98.75)             # west rooms (forecourt side)
EB_EX = (103.25, 113.5)           # east rooms (outer side)


def _end_block_shell(mb, nocol, aset, s):
    """Ground storey walls of an end pavilion (east coords, mirrored for s < 0)."""
    C = Ctx(aset, mb, nocol, Fr.make(mx=s < 0))
    h, t = EB_TOP - FLOOR, EB_T
    outer = [y for _, y in win_pos((114.0, -40.0), (114.0, 50.0), 26, 1.7)]
    fc_s = [y for _, y in win_pos((88.0, 2.0), (88.0, -40.0), 12, 1.7)]
    fc_n = [y for _, y in win_pos((88.0, 50.0), (88.0, 28.0), 6, 1.7)]
    kw = dict(inner=IN_WALL, base=BLUE_T)
    tower = K.Door(13.0, 2.2, 2.7, "academy", double=True, trim_in=K.TRIM_GOLD, trim=K.TRIM_GOLD)
    C.wall((88.0, -40.0), (114.0, -40.0), FLOOR, h, t, "M_AcademyWall",
           ops=[WIN(3.0, 1.7, 1.0, 3.5), tower, WIN(23.0, 1.7, 1.0, 3.5)], **kw)
    C.wall((114.0, 50.0), (88.0, 50.0), FLOOR, h, t, "M_AcademyWall",
           ops=[WIN(3.0, 1.7, 1.0, 3.5), tower, WIN(23.0, 1.7, 1.0, 3.5)], **kw)
    C.wall((114.0, -39.5), (114.0, 49.5), FLOOR, h, t, "M_AcademyWall",
           ops=[WIN(y + 39.5, 1.7, 1.0, 3.5) for y in outer], **kw)
    C.wall((88.0, 49.5), (88.0, 28.0), FLOOR, h, t, "M_AcademyWall",
           ops=[WIN(49.5 - y, 1.7, 1.0, 3.5) for y in fc_n], **kw)
    C.wall((88.0, 28.0), (88.0, 2.0), FLOOR, h, t, IN_WALL,
           ops=[K.Door(28.0 - 4.7, 2.0, 2.8, "academy_wood", double=True, trim=K.TRIM_GOLD,
                       trim_in=K.TRIM_GOLD)], **kw)
    C.wall((88.0, 2.0), (88.0, -39.5), FLOOR, h, t, "M_AcademyWall",
           ops=[WIN(2.0 - y, 1.7, 1.0, 3.5) for y in fc_s if abs(y + 19.0) > 2.4]
           + [K.Door(21.0, 2.8, PORTAL_H, style=None, trim_in=K.TRIM_GOLD)], **kw)


ANX_Y = (53.0, 75.5)              # rear annex ground floor (inside faces)
ANX_STAIR = (-0.95, 58.84, 0.95, 63.68)   # stair well in the upper slab of the faculty hall
ANX_TOP = 9.7                     # annex upper storey ceiling (roof slab underside)


def _rear_annex(mb, nocol, aset):
    """Two-storey service annex behind the arena (flat roof); its south side follows the drum wall.
    The ground floor is walk-in (faculty offices), the upper floor stays solid."""
    xa, xb, y1, top = -20.0, 20.0, 76.0, 10.0
    ys = drum_mid_y(xb, 67.5)
    w1, e1 = polar(RM, 101.25, DC), polar(RM, 78.75, DC)
    pts = [(xa, ys), w1, e1, (xb, ys), (xb, y1), (xa, y1)]
    mb.prism(pts, -4.0, FLOOR, "M_AcademyWall", cap_top=False, cap_bottom=False)
    zr = top + 0.02                   # the roof sheet lies on the slab and the wall tops, not in their plane
    for (ax, ay), (bx, by) in (((xa, ys), w1), (w1, e1), (e1, (xb, ys))):      # drum side of the upper storey
        mb.quad((ax, ay, EB_TOP), (bx, by, EB_TOP), (bx, by, zr), (ax, ay, zr), "M_AcademyWall")
    for (ax, ay), (bx, by) in (((xb, ys), (xb, 46.6)), ((xa, 46.6), (xa, ys))):
        mb.quad((ax, ay, EB_TOP), (bx, by, EB_TOP), (bx, by, zr), (ax, ay, zr), "M_AcademyWall")
    for piece in ([(xa, ys), w1, (w1[0], y1), (xa, y1)], [w1, e1, (e1[0], y1), (w1[0], y1)],
                  [e1, (xb, ys), (xb, y1), (e1[0], y1)]):
        mb.poly([(x, y, zr) for x, y in piece], "M_AcademyRoof")
    yb = 47.2
    rect_band(mb, xa, yb, xb, y1, -4.0, FLOOR, 0.25, "M_AcademyStone", sides="enw")
    rect_band(mb, xa, yb, xb, y1, 6.4, 6.6, 0.16, "M_AcademyBlue", sides="enw")
    rect_band(mb, xa, yb, xb, y1, 8.6, 8.85, 0.3, "M_Gold", sides="enw")
    rect_band(mb, xa, yb, xb, y1, 8.85, top + 1.0, 0.45, "M_AcademyBlue", sides="enw")
    rect_band(mb, xa, yb, xb, y1, top + 1.0, top + 1.15, 0.5, "M_Gold", sides="enw")
    # rooftop: parapet railing and plant
    mb.railing([(xb - 0.3, yb + 1.0, top), (xb - 0.3, y1 - 0.3, top), (xa + 0.3, y1 - 0.3, top),
                (xa + 0.3, yb + 1.0, top)], 1.1, "M_Metal", post_spacing=2.5)
    for x, y in ((-10.0, 64.0), (10.0, 64.0), (0.0, 70.0)):
        mb.box_mm((x - 2.0, y - 1.4, top), (x + 2.0, y + 1.4, top + 1.5), "M_Metal")
        mb.box_mm((x - 1.3, y - 0.8, top + 1.5), (x + 1.3, y + 0.8, top + 1.8), "M_DarkMetal")
    allcut = lambda c: True  # noqa: E731
    fwin(mb, (xb, y1), (3.2, y1), 3.0, 4, 1.7, 2.5, cut=allcut)
    fwin(mb, (-3.2, y1), (xa, y1), 3.0, 4, 1.7, 2.5, cut=allcut)
    # upper storey: real windows, over the ground floor's and one over the entrance
    fwin(mb, (xb, y1), (3.2, y1), 7.0, 4, 1.7, 1.6, cut=allcut)
    fwin(mb, (-3.2, y1), (xa, y1), 7.0, 4, 1.7, 1.6, cut=allcut)
    fwin(mb, (3.2, y1), (-3.2, y1), 7.0, 1, 1.7, 1.6, cut=allcut)
    fwin(mb, (xb, 54.0), (xb, y1), 7.0, 5, 1.7, 2.0, cut=allcut)
    fwin(mb, (xa, y1), (xa, 54.0), 7.0, 5, 1.7, 2.0, cut=allcut)
    fwin(mb, (xb, 54.0), (xb, y1), 3.0, 5, 1.7, 2.0, cut=allcut)
    fwin(mb, (xa, y1), (xa, 54.0), 3.0, 5, 1.7, 2.0, cut=allcut)
    # ground floor walls (inside the footprint, outer faces on the old skin)
    C = Ctx(aset, mb, nocol)
    h, kw = EB_TOP - FLOOR, dict(inner=IN_WALL, base=BLUE_T)
    nx = [x for x, _ in win_pos((xb, y1), (3.2, y1), 4, 1.7) + win_pos((-3.2, y1), (xa, y1), 4, 1.7)]
    sy = [y for _, y in win_pos((xb, 54.0), (xb, y1), 5, 1.7)]
    C.wall((xb, y1), (xa, y1), FLOOR, h, 0.5, "M_AcademyWall",
           ops=[WIN(xb - x, 1.7, 1.0, 3.5) for x in nx]
           + [K.Door(xb, 2.8, 3.4, "academy", double=True, trim_in=K.TRIM_GOLD)], **kw)
    C.wall((xb, 46.6), (xb, y1 - 0.5), FLOOR, h, 0.5, "M_AcademyWall",
           ops=[WIN(y - 46.6, 1.7, 1.0, 3.0) for y in sy], **kw)
    C.wall((xa, y1 - 0.5), (xa, 46.6), FLOOR, h, 0.5, "M_AcademyWall",
           ops=[WIN(y1 - 0.5 - y, 1.7, 1.0, 3.0) for y in sy], **kw)
    C.box(xa + 0.5, ANX_Y[0], FLOOR - 0.3, xb - 0.5, ANX_Y[1], FLOOR, "M_AcademyStone", mats={"+z": K.MARBLEFLOOR})
    C.box(-1.4, ANX_Y[1], FLOOR - 0.3, 1.4, y1 - 0.2, FLOOR, "M_AcademyStone",      # doorway, to the landing
          mats={"+z": K.MARBLEFLOOR})
    # upper storey: slab (stair well open), walls with the real row windows, roof slab
    for (a, b, c, d) in ((xa + 0.5, 52.5, xb - 0.5, ANX_STAIR[1]), (xa + 0.5, ANX_STAIR[3], xb - 0.5, y1 - 0.5),
                         (xa + 0.5, ANX_STAIR[1], ANX_STAIR[0], ANX_STAIR[3]),
                         (ANX_STAIR[2], ANX_STAIR[1], xb - 0.5, ANX_STAIR[3])):
        C.box(a, b, EB_TOP, c, d, UF, "M_AcademyWall", mats={"-z": K.CEIL, "+z": K.MARBLEFLOOR})
    hu = top - EB_TOP
    C.wall((xb, y1), (xa, y1), EB_TOP, hu, 0.5, "M_AcademyWall",
           ops=[WIN(xb - x, 1.7, 0.6, 2.2) for x in ANX_WIN_NU], **kw)
    C.wall((xb, 46.6), (xb, y1 - 0.5), EB_TOP, hu, 0.5, "M_AcademyWall",
           ops=[WIN(y - 46.6, 1.7, 0.6, 2.6) for y in sy], **kw)
    C.wall((xa, y1 - 0.5), (xa, 46.6), EB_TOP, hu, 0.5, "M_AcademyWall",
           ops=[WIN(y1 - 0.5 - y, 1.7, 0.6, 2.6) for y in sy], **kw)
    C.box(xa + 0.5, 52.5, ANX_TOP, xb - 0.5, y1 - 0.5, top, "M_AcademyWall", mats={"-z": K.CEIL})
    # rear entrance with canopy
    door_frame(mb, (0.0, y1, FLOOR), 180.0, 2.8, 3.4)
    entry_steps(mb, (0.0, y1), 180.0, 5.0)
    mb.box_mm((-3.4, y1, 5.9), (3.4, y1 + 2.4, 6.25), "M_AcademyBlue")
    mb.box_mm((-3.5, y1, 6.25), (3.5, y1 + 2.5, 6.4), "M_Gold")
    for sx in (-1, 1):
        mb.cylinder((sx * 3.0, y1 + 2.0, FLOOR), 0.18, 3.9, "M_Gold", seg=10)


TW_H, TW_CEIL = 6.0, 8.3           # tower base half size / ground hall ceiling
TW_Z = 0.005                       # ground hall floor: on the levelled land, not in its plane


def tower_frame(cx, cy, front):
    """Local frame of a tower base: origin at the centre, the entrance in the local south (-y) wall."""
    return Fr.make(cx, cy, 0.0 if front else 180.0, mx=cx < 0)


def _tower(mb, nocol, aset, cx, cy, accent, front):
    h = TW_H
    zt = 11.0
    # walk-in ground hall: solid plinth below, solid top (balcony floor) above the hall ceiling
    mb.box_mm((cx - h, cy - h, -4.0), (cx + h, cy + h, TW_Z), "M_AcademyWall", mats={"+z": K.MARBLEFLOOR})
    mb.box_mm((cx - h, cy - h, TW_CEIL), (cx + h, cy + h, zt), "M_AcademyWall", mats={"-z": K.CEIL})
    C = Ctx(aset, mb, nocol, tower_frame(cx, cy, front))
    kw = dict(inner=IN_WALL, base=BLUE_T)
    wy = [2.8667 - 6.0, 0.0, 6.0 - 2.8667]          # side window centres (local y), as facade_windows spaces them
    C.wall((-h, -h), (h, -h), 0.0, TW_CEIL, 0.5, "M_AcademyWall",
           ops=[K.Door(h, 3.0, 3.8, "academy", double=True, trim_in=K.TRIM_GOLD)], **kw)
    C.wall((h, -h + 0.5), (h, h), 0.0, TW_CEIL, 0.5, "M_AcademyWall",
           ops=[WIN(y + h - 0.5, 1.4, 3.0, 6.6) for y in wy], **kw)
    C.wall((-h, h), (-h, -h + 0.5), 0.0, TW_CEIL, 0.5, "M_AcademyWall",
           ops=[WIN(h - y, 1.4, 3.0, 6.6) for y in wy], **kw)
    # stone plinth band, interrupted by the doorway
    rect_band(mb, cx - h, cy - h, cx + h, cy + h, -4.0, FLOOR - 1.0, 0.3, "M_AcademyStone",
              sides="new" if front else "sew")
    o = 0.3
    yb0, yb1 = (cy - h - o, cy - h + 0.3) if front else (cy + h - 0.3, cy + h + o)
    for xa_, xb_ in ((cx - h - o, cx - 1.8), (cx + 1.8, cx + h + o)):
        mb.box_mm((xa_, yb0, -4.0), (xb_, yb1, FLOOR - 1.0), "M_AcademyStone")
    ys0, ys1 = (cy - h - o, cy - h) if front else (cy + h, cy + h + o)
    mb.box_mm((cx - 1.8, ys0, -4.0), (cx + 1.8, ys1, TW_Z), "M_AcademyStone")
    # crown bands on the three free sides (on the fourth they stuck through the pavilion's wall into its rooms);
    # the roof band ends 1 cm under the balcony floor, whose edge it would share a plane with
    for za, zb, o, mat in ((8.3, 9.5, 0.18, "M_AcademyBlue"), (9.5, 9.75, 0.3, "M_Gold"),
                           (9.75, zt - 0.01, 0.65, "M_AcademyRoof")):
        rect_band(mb, cx - h, cy - h + (0.0 if front else o), cx + h, cy + h - (o if front else 0.0), za, zb, o, mat,
                  sides="sew" if front else "new")
    # balcony railing around the shaft
    e = h - 0.3
    yo = cy - e if front else cy + e          # outer edge; the pavilion side (3F door) stays open
    yi = cy + e if front else cy - e
    mb.railing([(cx - e, yi, zt), (cx - e, yo, zt), (cx + e, yo, zt), (cx + e, yi, zt)], 1.1, "M_Gold",
               post_spacing=1.7)
    # portal frame on the outer face, real windows on the sides
    fy = cy - h if front else cy + h
    door_frame(mb, (cx, fy, 0.0), 0.0 if front else 180.0, 3.0, 3.8)
    for p0, p1 in (((cx + h, cy - h), (cx + h, cy + h)), ((cx - h, cy + h), (cx - h, cy - h))):
        fwin(mb, p0, p1, 3.0, 3, 1.4, 3.6, cut=lambda c: True)
    # tapered obelisk shaft
    z0, z1 = zt, 47.0
    b0, b1 = 4.1, 2.5

    def half(z):
        return b0 + (b1 - b0) * (z - z0) / (z1 - z0)

    mb.lathe([(b0 * SQ2, z0), (b1 * SQ2, z1)], "M_AcademyWall", seg=4, angle0=math.pi / 4,
             center=(cx, cy, 0.0), smooth=False, cap_bottom=False)
    tilt = math.degrees(math.atan((b0 - b1) / (z1 - z0)))
    for m in (-90.0, 0.0, 90.0, 180.0):
        pa = polar(half(13.0) + 0.02, m, (cx, cy))
        pb = polar(half(31.5) + 0.02, m, (cx, cy))
        mb.beam((pa[0], pa[1], 13.0), (pb[0], pb[1], 31.5), 0.8, 0.12, "M_AcademyBlue")
        roundel(mb, (*polar(half(35.5), m, (cx, cy)), 35.5), m + 90.0, 1.25, accent, tilt=tilt)
    for za, zb, mat, extra in ((39.5, 41.8, "M_AcademyBlue", 0.12), (41.8, 42.15, "M_Gold", 0.2),
                               (46.3, 47.2, "M_Gold", 0.22)):
        hh = half(za) + extra
        mb.box_mm((cx - hh, cy - hh, za), (cx + hh, cy + hh, zb), mat)
    hp = half(47.0) + 0.3
    mb.pyramid((cx, cy, 47.2), hp * 2, hp * 2, 5.8, "M_Gold")
    aset.light((cx, cy - (h + 3.0) * (1 if front else -1), 45.0), (1.0, 0.8, 0.45), 9000, 22,
               night_only=True)


def _towers(mb, nocol, aset):
    _tower(mb, nocol, aset, -101.0, -46.0, "M_AcademyRed", True)
    _tower(mb, nocol, aset, 101.0, -46.0, "M_AcademyYellow", True)
    _tower(mb, nocol, aset, -101.0, 56.0, "M_AcademyBlue", False)
    _tower(mb, nocol, aset, 101.0, 56.0, "M_AcademyBlue", False)


# ---------------------------------------------------------------------------- interior: lobby
def _lobby_interior(mb, nocol, aset):
    inx = LX - LWALL
    # columns
    col_y = (-59.0, -51.0, -43.0, -35.0, -27.0)
    for s in (-1, 1):
        for y in col_y:                         # (the capital carries the beams: it ends at their underside)
            mb.column((s * 11.0, y, FLOOR), 0.9, LCEIL - 1.0 - FLOOR, "M_AcademyWall", seg=16, cap_mat="M_Gold")
    # ceiling beams (blue with gold soffit line)
    for s in (-1, 1):
        mb.box_mm((s * 11.0 - 0.7, LY0 + LWALL, LCEIL - 0.9), (s * 11.0 + 0.7, LY1 - LWALL, LCEIL), "M_AcademyBlue")
        mb.box_mm((s * 11.0 - 0.35, LY0 + LWALL, LCEIL - 1.0), (s * 11.0 + 0.35, LY1 - LWALL, LCEIL - 0.9), "M_Gold")
    for y in col_y:
        mb.box_mm((-inx, y - 0.5, LCEIL - 0.7), (inx, y + 0.5, LCEIL), "M_AcademyBlue")
    # floor: nave border strips + academy crest inlay
    for s in (-1, 1):
        xa, xb = sorted((s * 8.6, s * 9.2))
        mb.box_mm((xa, LY0 + LWALL, FLOOR), (xb, LY1 - LWALL, FLOOR + 0.012), "M_AcademyBlue")
    ec = (0.0, -44.0)
    mb.cylinder((*ec, FLOOR), 4.4, 0.01, "M_Gold", seg=40, cap_bottom=False)
    mb.cylinder((*ec, FLOOR), 4.1, 0.02, "M_AcademyBlue", seg=40, cap_bottom=False)
    mb.cylinder((*ec, FLOOR), 2.5, 0.025, "M_Gold", seg=40, cap_bottom=False)
    mb.cylinder((*ec, FLOOR), 2.3, 0.03, "M_MarbleFloor", seg=40, cap_bottom=False)
    tri = [polar(2.1, 90 + 120 * i, ec) for i in range(3)]
    for i in range(3):
        a, b = tri[i], tri[(i + 1) % 3]
        mb.beam((a[0], a[1], FLOOR + 0.035), (b[0], b[1], FLOOR + 0.035), 0.22, 0.02, "M_Gold")
    for i, m in enumerate(("M_AcademyBlue", "M_AcademyRed", "M_AcademyYellow")):
        g = polar(3.3, 90 + 120 * i, ec)
        mb.cylinder((*g, FLOOR), 0.45, 0.03, m, seg=16, cap_bottom=False)
    # wainscot on the long walls
    for s in (1,):      # (the west wall has the admissions office / duel disk service rooms in front)
        xa, xb = sorted((s * inx, s * (inx - 0.06)))
        mb.box_mm((xa, LY0 + LWALL, FLOOR), (xb, -61.5, FLOOR + 1.2), "M_AcademyBlue")
        mb.box_mm((xa, -29.0 + 2.0, FLOOR), (xb, LY1 - LWALL, FLOOR + 1.2), "M_AcademyBlue")
    # arena portal surround (lobby side) + sign
    yb = LY1 - LWALL
    mb.box_mm((-6.6, yb - 0.3, FLOOR), (-6.0, yb, 11.6), "M_Gold")
    mb.box_mm((6.0, yb - 0.3, FLOOR), (6.6, yb, 11.6), "M_Gold")
    mb.box_mm((-6.6, yb - 0.3, 11.0), (6.6, yb, 11.6), "M_Gold")
    mb.box_mm((-7.5, yb - 0.3, 12.2), (7.5, yb, 14.0), "M_AcademyBlue")
    mb.box_mm((-7.6, yb - 0.35, 12.05), (7.6, yb, 12.2), "M_Gold")
    mb.box_mm((-7.6, yb - 0.35, 14.0), (7.6, yb, 14.15), "M_Gold")
    aset.text("GRAND DUEL ARENA", (0.0, yb - 0.33, 13.1), 0.0, size=0.95, color=(1.0, 0.85, 0.4), emissive=True)
    # pendant ring chandeliers
    for y in (-55.0, -44.0, -33.0):
        mb.torus((0.0, y, 11.0), 2.4, 0.14, "M_Gold", seg=28, tube_seg=6)
        mb.torus((0.0, y, 10.75), 2.1, 0.12, "M_LampGlow", seg=28, tube_seg=6)
        mb.cylinder((0.0, y, 10.1), 0.5, 0.9, "M_LampGlow", seg=12)
        for k in range(3):
            px, py = polar(2.4, 90 + 120 * k, (0.0, y))
            mb.beam((px, py, 11.0), (0.0, y, LCEIL - 0.1), 0.05, 0.05, "M_Gold")
        aset.light((0.0, y, 10.1), (1.0, 0.88, 0.7), 9000, 24)
    for s in (-1, 1):
        for y in (-55.0, -33.0):
            aset.light((s * 20.0, y, 11.0), (1.0, 0.9, 0.75), 5000, 16)
    # dorm banners hanging between the columns, facing the nave
    west = ("M_AcademyRed", "M_AcademyYellow", "M_AcademyBlue", "M_AcademyRed")
    east = ("M_AcademyBlue", "M_AcademyYellow", "M_AcademyRed", "M_AcademyBlue")
    for s, cols in ((-1, west), (1, east)):
        for y, m in zip((-55.0, -47.0, -39.0, -31.0), cols):
            banner(nocol, (s * 11.0, y, LCEIL - 1.16), 90.0 if s < 0 else -90.0, 2.6, 7.4, m)
    # reception (west side)
    x0 = -21.0
    mb.box_mm((x0, -50.0, FLOOR), (x0 + 1.0, -40.0, FLOOR + 1.1), "M_Wood", mats={"+x": "M_AcademyBlue"})
    for y in (-51.0, -40.0):
        mb.box_mm((-24.5, y, FLOOR), (x0 + 1.0, y + 1.0, FLOOR + 1.1), "M_Wood",
                  mats={"+x": "M_AcademyBlue", "-y": "M_AcademyBlue", "+y": "M_AcademyBlue"})
    # U-shaped marble top over the front and the two returns (the clerk stands inside the U)
    mb.box_mm((x0 - 0.1, -51.1, FLOOR + 1.1), (x0 + 1.15, -38.9, FLOOR + 1.2), "M_Marble")
    for y in (-51.1, -40.0):
        mb.box_mm((-24.6, y, FLOOR + 1.1), (x0 - 0.1, y + 1.1, FLOOR + 1.2), "M_Marble")
    mb.box_mm((x0 + 1.0, -50.0, FLOOR + 0.9), (x0 + 1.04, -40.0, FLOOR + 0.98), "M_Gold")
    mb.box_mm((x0 + 0.2, -42.0, FLOOR + 1.2), (x0 + 0.6, -41.4, FLOOR + 1.6), "M_DarkMetal")
    mb.box_mm((x0 + 0.15, -46.0, FLOOR + 1.2), (x0 + 0.45, -45.2, FLOOR + 1.27), "M_ShojiPaper")
    # back board (notice board + reception sign) on the west wall
    wx = -inx
    mb.box_mm((wx, -48.8, 3.6), (wx + 0.2, -41.2, 8.0), "M_AcademyBlue")
    mb.box_mm((wx, -49.0, 3.45), (wx + 0.26, -41.0, 3.6), "M_Gold")
    mb.box_mm((wx, -49.0, 8.0), (wx + 0.26, -41.0, 8.15), "M_Gold")
    mb.box_mm((wx + 0.2, -48.2, 3.9), (wx + 0.24, -41.8, 6.3), "M_ShojiPaper")
    aset.text("RECEPTION", (wx + 0.23, -45.0, 7.2), 90.0, size=0.75, color=(1.0, 0.85, 0.4))
    aset.text("STUDENT AFFAIRS", (wx + 0.27, -45.0, 6.75), 90.0, size=0.25, color=(1.0, 1.0, 1.0))
    aset.npc((-22.6, -47.6, FLOOR), 90.0, dorm="white", wander=0.5)      # (y -45 is the timetable's receptionist)
    aset.interact("sign", (-19.4, -45.0, FLOOR + 1.0), 90.0, title="Reception",
                  text="Welcome to Duel Academy! The Grand Duel Arena is straight ahead, "
                       "the Card Shop is on your right.")
    # (the staff doors open into the rooms built by _lobby_rooms)
    # trophy case near the arena portal (west) and vending machines (east)
    mb.box_mm((-19.6, -27.4, FLOOR), (-12.6, -24.3, FLOOR + 0.9), "M_DarkWood")
    mb.box_mm((-19.4, -27.2, FLOOR + 0.9), (-12.8, -24.5, FLOOR + 2.6), "M_GlassClear")
    mb.box_mm((-19.6, -27.4, FLOOR + 2.6), (-12.6, -24.3, FLOOR + 2.75), "M_DarkWood")
    for i, x in enumerate((-17.7, -16.1, -14.5)):
        mb.cylinder((x, -25.8, FLOOR + 0.9), 0.25, 0.25, "M_DarkWood", seg=8)
        mb.lathe([(0.12, FLOOR + 1.15), (0.1, FLOOR + 1.5), (0.35, FLOOR + 1.9), (0.3, FLOOR + 2.0)],
                 "M_Gold", seg=12, center=(x, -25.8, 0.0))
    aset.prop("SM_VendingMachine", (24.0, -24.4, FLOOR), 0.0)
    aset.prop("SM_VendingMachine", (21.5, -24.4, FLOOR), 0.0)
    aset.prop("SM_Bench", (-15.0, -55.0, FLOOR), 90.0)
    aset.prop("SM_Bench", (-15.0, -33.0, FLOOR), 90.0)
    aset.prop("SM_TrashBin", (15.3, -62.5, FLOOR), 0.0)
    aset.prop("SM_Planter", (-7.5, -63.5, FLOOR), 0.0)
    aset.prop("SM_Planter", (7.5, -63.5, FLOOR), 0.0)
    # students in the lobby
    for p, yaw, d in (((-4.0, -50.0), 20.0, "slifer"), ((5.0, -38.0), 160.0, "obelisk"),
                      ((14.5, -45.0), -90.0, "ra"), ((-13.0, -30.0), 0.0, "obelisk")):
        aset.npc((p[0], p[1], FLOOR), yaw, dorm=d, wander=4.0)
    C = Ctx(aset, mb, nocol)
    for (x, y, yaw) in ((-16.5, -61.6, 0.0), (-16.5, -36.6, 180.0)):
        sofa_corner(C, x, y, yaw, rug="M_IntCarpetBlue")
    for x in (-11.0, 11.0):               # palms at the column feet, information stands
        for y in (-59.0, -43.0, -27.0):
            C.prop("SM_Int_PottedPlantC", x + (1.7 if x > 0 else -1.7), y - (1.6 if y > -30 else 0.0), FLOOR,
                   y * 7.0)
    for k, (x, t) in enumerate(((-4.5, "WELCOME NEW STUDENTS!"), (4.5, "DORM CUP - THIS WEEK"))):
        with C.at(x, -58.5, FLOOR, 0.0):
            C.mb.box((0, 0, 0.9), (0.06, 0.06, 1.8), K.TRIM_GOLD)
            C.mb.box((0, 0, 0.02), (0.5, 0.4, 0.04), K.TRIM_GOLD)
            C.nc.box((0, -0.04, 1.55), (1.2, 0.03, 0.8), K.POSTERS[k + 1])
        C.text(t, x, -58.58, FLOOR + 1.5, 0.0, 0.08, (1, 1, 1))
    C.box(-1.5, -61.2, FLOOR, 1.5, -60.4, FLOOR + 1.0, "M_IntWoodDark", mats={"+z": "M_Marble"})   # info desk
    C.box(-1.4, -61.11, FLOOR + 1.0, 1.4, -61.04, FLOOR + 2.4, BLUE_T)
    C.box(-1.3, -61.04, FLOOR + 1.1, 1.3, -61.0, FLOOR + 2.3, "M_IntPaper", nc=True)
    for k in range(5):
        C.box(-1.2 + k * 0.5, -61.0, FLOOR + 1.3, -0.85 + k * 0.5, -60.99, FLOOR + 2.0, K.POSTERS[k % 4], nc=True)
        C.box(-1.2 + k * 0.5, -61.16, FLOOR + 1.3, -0.85 + k * 0.5, -61.15, FLOOR + 2.0, K.POSTERS[k % 4], nc=True)
    C.box(-1.3, -61.15, FLOOR + 1.1, 1.3, -61.11, FLOOR + 2.3, "M_IntPaper", nc=True)      # (and to the front doors)
    C.text("CAMPUS MAP", 0.0, -61.17, FLOOR + 2.15, 0.0, 0.12, (0.1, 0.2, 0.55))
    C.text("CAMPUS MAP", 0.0, -60.98, FLOOR + 2.15, 180.0, 0.12, (0.1, 0.2, 0.55))
    C.dt("paper_stack", -0.8, -60.8, FLOOR + 1.0, 0.0, 9, 3)
    stanchions(C, [(-6.0, -24.6), (-3.0, -24.6), (3.0, -24.6), (6.0, -24.6)])
    for x, y in ((-24.0, -36.4), (-24.0, -53.6), (16.6, -62.8), (-20.2, -64.6)):
        C.prop("SM_Int_PottedPlantB", x, y, FLOOR, 0.0)
    mb.box_mm((-(LX - LWALL), -53.9, FLOOR), (-(LX - LWALL) + 0.06, -34.1, FLOOR + 1.2), "M_AcademyBlue")
    C.rug(-2.2, LY0 + LWALL + 0.5, 2.2, LY1 - LWALL - 0.6, "M_IntFabricRed", K.TRIM_GOLD, z=FLOOR + 0.01)
    K.camera(aset, "lobby", (0.0, -63.5, 5.0), (0.0, -26.0, 8.5), 16)
    for (x, y, c) in ((-13.6, -50.5, "cards"), (-13.6, -41.5, "trophy")):
        _vitrine_at(C, x, y, FLOOR, c)
    C.prop("SM_Int_PottedPlantC", -13.6, -46.0, FLOOR, 0.0)
    for y in (-55.5, -36.5):
        C.prop("SM_Int_Bench", -14.0, y, FLOOR, -90.0)
    for k, y in enumerate((-48.0, -44.0)):
        with C.at(-8.0, y, FLOOR, 90.0):
            C.mb.box((0, 0, 0.9), (0.06, 0.06, 1.8), K.TRIM_GOLD)
            C.mb.box((0, 0, 0.02), (0.5, 0.4, 0.04), K.TRIM_GOLD)
            C.nc.box((0, -0.04, 1.55), (1.2, 0.03, 0.8), K.POSTERS[k + 2])
    K.camera(aset, "lobby_floor", (-2.7, -59.8, FLOOR + 1.6), (0.0, -30.0, FLOOR + 1.6), 18)


# ---------------------------------------------------------------------------- interior: card shop
def _card_shop(mb, aset):
    X0, X1, Y0, Y1 = 18.0, LX - LWALL, -60.0, -30.0
    SH = 6.5
    clear = dict(glass="M_GlassClear", frame="M_Gold")
    glass_screen(mb, aset, (X0 + 0.25, -45.0, FLOOR), -90.0, 9.0, 4.2, 3.0, 2.8, "glass", frame="M_Gold")
    mb.wall((X0, Y1), (X0, Y0), FLOOR, SH, 0.5, "M_AcademyWall",
            openings=[dict(u=15.0, w=9.0, z0=0.0, z1=4.2),
                      dict(u=4.6, w=5.4, z0=0.9, z1=3.9, **clear),
                      dict(u=25.4, w=5.4, z0=0.9, z1=3.9, **clear)])
    mb.wall((X1, Y1), (X0 + 0.5, Y1), FLOOR, SH, 0.5, "M_AcademyWall")
    mb.wall((X0 + 0.5, Y0), (X1, Y0), FLOOR, SH, 0.5, "M_AcademyWall")
    mb.box_mm((X0, Y0, FLOOR + SH), (X1, Y1, FLOOR + SH + 0.4), "M_AcademyWall")
    # shop front fascia, sign and gold trims (lobby side faces -X)
    mb.box_mm((X0 - 0.35, Y0 - 0.3, 7.0), (X0, Y1 + 0.3, FLOOR + SH + 0.4), "M_AcademyBlue")
    mb.box_mm((X0 - 0.45, Y0 - 0.35, 6.85), (X0, Y1 + 0.35, 7.0), "M_Gold")
    mb.box_mm((X0 - 0.45, Y0 - 0.35, FLOOR + SH + 0.4), (X0, Y1 + 0.35, FLOOR + SH + 0.55), "M_Gold")
    mb.box_mm((X0 - 0.6, -50.5, 7.1), (X0 - 0.35, -39.5, 8.75), "M_AcademyRed")
    mb.box_mm((X0 - 0.66, -50.65, 6.98), (X0 - 0.35, -39.35, 7.1), "M_Gold")
    mb.box_mm((X0 - 0.66, -50.65, 8.75), (X0 - 0.35, -39.35, 8.87), "M_Gold")
    for y in (-50.65, -39.47):
        mb.box_mm((X0 - 0.66, y, 6.98), (X0 - 0.35, y + 0.12, 8.87), "M_Gold")
    mb.box_mm((X0 - 0.3, -49.65, FLOOR), (X0, -49.35, 6.3), "M_Gold")
    mb.box_mm((X0 - 0.3, -40.65, FLOOR), (X0, -40.35, 6.3), "M_Gold")
    aset.text("CARD SHOP", (X0 - 0.63, -45.0, 7.9), -90.0, size=1.05, color=(1.0, 0.88, 0.35), emissive=True)
    mb.railing([(X0 + 0.25, Y0 + 0.25, FLOOR + SH + 0.4), (X0 + 0.25, Y1 - 0.25, FLOOR + SH + 0.4)],
               1.0, "M_Gold", post_spacing=1.5)
    # floor
    mb.box_mm((X0 + 0.5, Y0 + 0.5, FLOOR), (X1, Y1 - 0.5, FLOOR + 0.005), "M_Wood")
    # counter (customer side faces -X)
    cx0, cx1 = 22.0, 23.0
    mb.box_mm((cx0, -50.0, FLOOR), (cx1, -40.0, FLOOR + 1.0), "M_ShopShelf", mats={"-x": "M_AcademyBlue"})
    mb.box_mm((cx0, -52.0, FLOOR), (cx1 + 2.5, -50.0, FLOOR + 1.0), "M_ShopShelf",
              mats={"-x": "M_AcademyBlue", "-y": "M_AcademyBlue"})
    # L-shaped marble top over the two counter runs only (the clerk stands in the open corner behind them)
    mb.box_mm((cx0 - 0.1, -52.1, FLOOR + 1.0), (cx1 + 0.1, -39.9, FLOOR + 1.07), "M_Marble")
    mb.box_mm((cx1 + 0.1, -52.1, FLOOR + 1.0), (cx1 + 2.6, -49.9, FLOOR + 1.07), "M_Marble")
    mb.box_mm((cx0 - 0.04, -52.0, FLOOR + 0.84), (cx0, -40.0, FLOOR + 0.92), "M_Gold")
    mb.box_mm((cx0 + 0.15, -49.0, FLOOR + 1.07), (cx1 - 0.15, -46.0, FLOOR + 1.45), "M_GlassClear")
    mb.box_mm((cx0 + 0.3, -41.4, FLOOR + 1.07), (cx0 + 0.75, -40.6, FLOOR + 1.35), "M_DarkMetal")
    mb.box_mm((cx0 + 0.32, -41.35, FLOOR + 1.35), (cx0 + 0.7, -41.05, FLOOR + 1.6), "M_Screen")
    packs = ("M_CardPack", "M_CardPackBlue", "M_CardPackPurple", "M_AcademyRed")
    for i in range(9):
        y = -48.7 + i * 0.32
        mb.box((cx0 + 0.45, y, FLOOR + 1.07 + 0.11), (0.05, 0.22, 0.22), packs[i % 4], skip=("-z",))
    for i in range(6):
        with mb.at((cx0 + 0.35, -44.5 + i * 0.28, FLOOR + 1.07), rot=-15 + i * 6):
            mb.box((0, 0, 0.012), (0.17, 0.24, 0.024), packs[(i + 1) % 4], skip=("-z",))
    # wall shelves full of booster boxes
    def shelf_unit(origin, yaw, length, levels=4, depth=0.55, height=2.7):
        with mb.at(origin, rot=yaw):
            # local: x along the unit, -y towards the customer, z up; back panel at y=0
            mb.box((0, 0.03, height / 2), (length, 0.06, height), "M_ShopShelf", skip=("+y",))
            for sx in (-1, 1):
                mb.box((sx * (length / 2 - 0.03), -depth / 2, height / 2), (0.06, depth, height), "M_ShopShelf")
            mb.box((0, -depth / 2, height + 0.03), (length + 0.1, depth + 0.05, 0.06), "M_AcademyBlue")
            for lv in range(levels):
                zb = 0.35 + lv * (height - 0.45) / levels
                mb.box((0, -depth / 2, zb), (length - 0.06, depth, 0.04), "M_ShopShelf")
                nb = int((length - 0.3) / 0.36)
                for k in range(nb):
                    u = -length / 2 + 0.24 + k * 0.36
                    mb.box((u, -0.2, zb + 0.02 + 0.17), (0.3, 0.22, 0.34), packs[(k + lv) % 4],
                           skip=("-z", "+y"))
            mb.box((0, -depth - 0.01, 0.17), (length - 0.1, 0.02, 0.3), "M_Gold", skip=("+y",))

    for yc, ln in ((-55.4, 5.2), (-45.0, 8.6), (-34.6, 5.2)):     # leaves the east windows free
        shelf_unit((X1 - 0.06, yc, FLOOR), -90.0, ln)
    shelf_unit((22.6, Y0 + 0.56, FLOOR), 180.0, 7.0, levels=3, height=2.2)
    shelf_unit((25.0, Y1 - 0.56, FLOOR), 0.0, 6.0, levels=3, height=2.2)
    # display table with fanned packs
    mb.box_mm((24.4, -57.0, FLOOR), (26.4, -54.6, FLOOR + 0.85), "M_AcademyBlue")
    mb.box_mm((24.3, -57.1, FLOOR + 0.85), (26.5, -54.5, FLOOR + 0.92), "M_ShopShelf")
    for i in range(12):
        with mb.at((24.8 + (i % 4) * 0.45, -56.5 + (i // 4) * 0.7, FLOOR + 0.92), rot=(i * 23) % 40 - 20):
            mb.box((0, 0, 0.012), (0.17, 0.24, 0.024), packs[i % 4], skip=("-z",))
    # poster board on the north wall (inside)
    mb.box_mm((19.4, Y1 - 0.55, 3.7), (21.4, Y1 - 0.5, 5.0), "M_CardPack")
    aset.text("NEW PACKS!", (20.4, Y1 - 0.58, 4.35), 0.0, size=0.28, color=(1, 1, 1))
    # suspended ceiling at 3.6 m (the shop box is 6.5 m tall; it steps up behind the 4.2 m shop front),
    # light panels, hanging promo signs, a rare-card showcase, the trading table and shopping baskets
    C = Ctx(aset, mb, aset.mesh("Academy_Interior_NoCol"))
    zc = FLOOR + 3.6
    finish(C, X0 + 0.5, Y0 + 0.5, X1, Y1 - 0.5, zc, recess=("-x",), z_up=FLOOR + 4.4)
    for y in (-54.0, -45.0, -36.0):
        hung_light(C, 24.0, y, zc, 2.4, 0.4, "x", 0.25)
        aset.light((24.0, y, zc - 0.6), (1.0, 0.92, 0.8), 4500, 12)
    for k, (y, t) in enumerate(((-51.0, "NEW SERIES!"), (-39.5, "SALE  -20%"))):
        C.box(25.6, y - 0.9, zc - 0.9, 25.64, y + 0.9, zc - 0.35, K.POSTERS[k], nc=True)
        C.box(25.61, y - 0.02, zc - 0.35, 25.63, y + 0.02, zc, K.METAL, nc=True)
        for yaw, dx in ((-90.0, -0.03), (90.0, 0.03)):
            C.text(t, 25.62 + dx, y, zc - 0.72, yaw, 0.13, (1, 1, 1))
    _vitrine_at(C, 27.4, -58.2, FLOOR, "cards")
    _vitrine_at(C, 27.4, -31.9, FLOOR, "cards")
    dining(C, 20.6, -35.4, 90.0, chairs=4, length=1.2, chair="SM_Int_DiningChair")
    with C.at(20.6, -35.4, FLOOR + 0.74, 90.0):
        C.mb.box((0, 0, 0.002), (1.8, 1.0, 0.004), "M_IntDuelMat")
    for k in range(4):
        C.dt("card_spread", 20.3 + (k % 2) * 0.6, -36.0 + (k // 2) * 1.2, FLOOR + 0.744, 90.0, 5, k)
        C.dt("deck_box", 20.0 + (k % 2) * 1.2, -35.4 + (k // 2) * 0.3 - 0.15, FLOOR + 0.744, 0.0,
             ("M_IntFabricRed", "M_IntFabricBlue", "M_IntFabricYellow", "M_IntWoodDark")[k])
    C.box(20.58, -35.95, zc - 0.75, 20.62, -34.85, zc - 0.5, BLUE_T, nc=True)            # hanging sign over the table
    for y in (-35.8, -35.0):
        C.box(20.59, y - 0.01, zc - 0.5, 20.61, y + 0.01, zc, K.METAL, nc=True)
    for yaw, dx in ((-90.0, -0.03), (90.0, 0.03)):
        C.text("TRADING TABLE", 20.6 + dx, -35.4, zc - 0.625, yaw, 0.13, (1.0, 0.88, 0.45))
    for k in range(4):
        C.prop("SM_Int_Basket", 18.9, -58.5, FLOOR + k * 0.12, 0.0) if k == 0 else \
            C.nc.box(C.P(18.9, -58.5, FLOOR + 0.12 * k + 0.06), (0.38, 0.29, 0.12), "M_IntFabricRed")
    C.dress(X0 + 0.5, Y0 + 0.5, X1, Y1 - 0.5, zc, "office", 160, ac=False)
    aset.interact("card_shop", (21.3, -45.0, FLOOR + 1.0), -90.0, title="Card Shop",
                  text="Booster packs, fresh from the mainland! Trade, buy and build your deck.")
    aset.npc((24.0, -45.0, FLOOR), -90.0, dorm="white", wander=1.0)
    aset.npc((20.5, -55.0, FLOOR), 0.0, dorm="ra", wander=2.0)
    C.wainscot((X0 + 0.5, Y0 + 0.5), (X1, Y0 + 0.5), FLOOR, 1.2, BLUE_T)
    C.wainscot((X1, Y1 - 0.5), (X0 + 0.5, Y1 - 0.5), FLOOR, 1.2, BLUE_T)
    for k in range(4):
        C.poster(19.6 + k * 1.0, Y0 + 0.5, FLOOR + 2.9, 180.0, 0.7, 1.0, K.POSTERS[k], ("SALE", "NEW", "TOP 10", "RARE")[k],
                 size=0.08)
    zone_dress(C, X0 + 0.5, Y0 + 0.5, X1, Y1 - 0.5, FLOOR, zc, 161, rug=False, plants=1, frames=0, banners=3)
    K.camera(aset, "card_shop", (16.6, -42.0, FLOOR + 1.6), (28.5, -47.0, FLOOR + 1.3), 18)


# ---------------------------------------------------------------------------- interior: arena
def _arena(mb, nocol, aset):
    C = DC
    # floor (podium inside the drum) + inlaid rings
    mb.prism(ngon(16, DRIN + 0.25, DA0, C), -4.0, FLOOR, "M_ArenaFloor")
    ring_sector(mb, C, 17.2, 17.6, 0.0, 360.0, FLOOR, FLOOR + 0.012, "M_Gold", faces="t", n=64)
    ring_sector(mb, C, 17.6, 19.8, 0.0, 360.0, FLOOR, FLOOR + 0.01, "M_AcademyBlue", faces="t", n=64)
    # ---- duel field
    fx, fy, fh = FIELD
    x0, x1, y0, y1 = C[0] - fx / 2, C[0] + fx / 2, C[1] - fy / 2, C[1] + fy / 2
    zf = FLOOR + fh
    mb.box_mm((x0, y0, FLOOR), (x1, y1, zf), "M_AcademyBlue", mats={"+z": "M_ArenaFloor"})
    rect_band(mb, x0, y0, x1, y1, zf - 0.1, zf + 0.008, 0.06, "M_Gold")      # (over the field's top, not in its plane)
    # steps (2 x 0.25 m) on all four sides
    mb.stairs((x1 + 1.0, C[1], FLOOR), 180.0, 4.0, 2, 0.25, 0.5, "M_AcademyBlue")
    mb.stairs((x0 - 1.0, C[1], FLOOR), 0.0, 4.0, 2, 0.25, 0.5, "M_AcademyBlue")
    mb.stairs((C[0], y0 - 1.0, FLOOR), 90.0, 6.0, 2, 0.25, 0.5, "M_AcademyBlue")
    mb.stairs((C[0], y1 + 1.0, FLOOR), -90.0, 6.0, 2, 0.25, 0.5, "M_AcademyBlue")
    # glow markings (no collision)
    zg = zf + 0.006
    w = 0.14
    i0 = 0.35
    for (ax, ay, bx, by) in ((x0 + i0, y0 + i0, x1 - i0, y0 + i0 + w), (x0 + i0, y1 - i0 - w, x1 - i0, y1 - i0),
                             (x0 + i0, y0 + i0, x0 + i0 + w, y1 - i0), (x1 - i0 - w, y0 + i0, x1 - i0, y1 - i0),
                             (C[0] - w / 2, y0 + i0, C[0] + w / 2, y1 - i0)):
        flat_rect(nocol, ax, ay, bx, by, zg, "M_DuelFieldGlow")
    ring_sector(nocol, C, 1.9, 2.05, 0.0, 360.0, zg - 0.006, zg, "M_DuelFieldGlow", faces="t", n=32)
    for side in (-1, 1):
        for row_x in (5.6, 8.0):
            for k in range(5):
                zx = C[0] + side * row_x
                zy = C[1] + (k - 2) * 2.5
                ax, bx, ay, by = zx - 0.8, zx + 0.8, zy - 1.08, zy + 1.08
                t = 0.07
                for (qa, qb, qc, qd) in ((ax, ay, bx, ay + t), (ax, by - t, bx, by), (ax, ay, ax + t, by),
                                         (bx - t, ay, bx, by)):
                    flat_rect(nocol, qa, qb, qc, qd, zg, "M_DuelFieldGlow")
        # duelist position
        dx = C[0] + side * 10.6
        ring_sector(nocol, (dx, C[1]), 0.85, 1.0, 0.0, 360.0, zg - 0.006, zg, "M_DuelFieldGlow", faces="t", n=24)
        disc(nocol, (dx, C[1]), 0.85, zg - 0.002, "M_Hologram", seg=24)
    # LED ribbon around the field sides
    for (ax, ay, bx, by, sk) in ((x0, y0 - 0.03, x1, y0, "+y"), (x0, y1, x1, y1 + 0.03, "-y"),
                                 (x0 - 0.03, y0, x0, y1, "+x"), (x1, y0, x1 + 0.03, y1, "-x")):
        nocol.box_mm((ax, ay, FLOOR + 0.22), (bx, by, FLOOR + 0.3), "M_DuelFieldGlow", skip=(sk, "-z"))
    # projector pylons at the corners
    for sx in (-1, 1):
        for sy in (-1, 1):
            px, py = C[0] + sx * (fx / 2 + 1.6), C[1] + sy * (fy / 2 + 1.6)
            mb.cylinder((px, py, FLOOR), 0.55, 0.4, "M_DarkMetal", seg=12)
            mb.cylinder((px, py, FLOOR + 0.4), 0.28, 2.6, "M_DarkMetal", seg=12)
            mb.cylinder((px, py, FLOOR + 3.0), 0.42, 0.25, "M_Gold", seg=12)
            nocol.sphere((px, py, FLOOR + 3.5), 0.32, "M_DuelFieldGlow", seg=12, rings=8)
            aset.light((px, py, FLOOR + 4.0), (0.4, 0.85, 1.0), 2500, 8)
    aset.interact("duel_field", (C[0], C[1], zf + 0.1), 0.0, title="Grand Duel Arena",
                  text="Step onto the field to start a holographic duel!", radius=6.0)

    # ---- stands
    gaps = [(252.0, 288.0), (-9.0, 9.0), (171.0, 189.0)]
    blocks = [(9.0, 171.0, (50.0, 90.0, 130.0)), (189.0, 252.0, (220.5,)), (288.0, 351.0, (319.5,))]
    AH = 2.4    # aisle half-angle (deg)
    r_out_last = DRIN + 0.5
    z_top = FLOOR + T_RISE * T_N
    sections, aisles = [], []
    for a0, a1, ais in blocks:
        cur = a0
        for a in ais:
            sections.append((cur, a - AH))
            aisles.append((a - AH, a + AH))
            cur = a + AH
        sections.append((cur, a1))

    def tier_r(k):
        return T_R0 + T_D * k

    for (a0, a1) in sections:
        for k in range(T_N):
            r0 = tier_r(k)
            r1 = tier_r(k + 1) if k < T_N - 1 else r_out_last
            z = FLOOR + T_RISE * (k + 1)
            ring_sector(mb, C, r0, r1, a0, a1, FLOOR, z, "M_AcademyWall", top="M_Concrete",
                        faces="tiab", iz0=z - T_RISE)
        # front parapet with gold cap
        ring_sector(mb, C, T_R0 - 0.25, T_R0, a0, a1, FLOOR, FLOOR + 1.15, "M_AcademyBlue", faces="tioab")
        ring_sector(mb, C, T_R0 - 0.3, T_R0 + 0.05, a0, a1, FLOOR + 1.15, FLOOR + 1.22, "M_Gold", faces="tioab")
        ring_sector(nocol, C, T_R0 - 0.27, T_R0 - 0.26, a0 + 0.3, a1 - 0.3, FLOOR + 0.75, FLOOR + 0.85,
                    "M_DuelFieldGlow", faces="i")
        # seats
        for k in range(T_N):
            rs = tier_r(k) + 0.58
            z = FLOOR + T_RISE * (k + 1)
            arc = (a1 - a0) * D2R * rs
            margin = 0.45
            ns = int((arc - 2 * margin) / 0.66)
            if ns <= 0:
                continue
            span = (ns - 1) * 0.66
            start = (a0 + a1) / 2 - (span / 2) / rs / D2R
            for j in range(ns):
                ang = start + (j * 0.66) / rs / D2R
                px, py = polar(rs, ang, C)
                with mb.at((px, py, z), rot=ang - 90.0):
                    mb.box((0, 0, 0.21), (0.5, 0.42, 0.42), "M_ArenaSeat", skip=("-z",))
                    mb.box((0, 0.19, 0.67), (0.5, 0.08, 0.5), "M_ArenaSeat", skip=("-z",))
    # aisles: two 0.225 m steps per tier
    for (a0, a1) in aisles:
        for k in range(T_N):
            r0 = tier_r(k)
            r1 = tier_r(k + 1) if k < T_N - 1 else r_out_last
            z = FLOOR + T_RISE * (k + 1)
            rm = r0 + T_D / 2
            ring_sector(mb, C, r0, rm, a0, a1, FLOOR, z - T_RISE / 2, "M_AcademyWall", top="M_Concrete",
                        faces="ti", iz0=z - T_RISE, n=1)
            ring_sector(mb, C, rm, r1, a0, a1, FLOOR, z, "M_AcademyWall", top="M_Concrete",
                        faces="ti", iz0=z - T_RISE / 2, n=1)
            ring_sector(mb, C, r0, r0 + 0.06, a0, a1, z - T_RISE / 2, z - T_RISE / 2 + 0.005,
                        "M_AcademyYellow", faces="t", n=1)
            ring_sector(mb, C, rm, rm + 0.06, a0, a1, z, z + 0.005, "M_AcademyYellow", faces="t", n=1)
    # gap cheek walls (vomitory + duelist tunnels) with gold coping
    zt1 = z_top + 1.0
    for (g0, g1) in gaps:
        main_gap = (g1 - g0) > 30.0
        r_end = r_out_last if main_gap else tier_r(T_N - 1)
        for ang, y0_, y1_ in ((g0, 0.0, 0.35), (g1, -0.35, 0.0)):
            with mb.at((C[0], C[1], 0.0), rot=ang):
                if main_gap:
                    pts = [(T_R0, FLOOR), (r_end, FLOOR), (r_end, zt1), (tier_r(T_N - 1), zt1),
                           (T_R0, FLOOR + T_RISE + 1.0)]
                else:
                    pts = [(T_R0, FLOOR), (r_end, FLOOR), (r_end, zt1), (T_R0, FLOOR + T_RISE + 1.0)]
                xz_prism(mb, pts, y0_, y1_, "M_AcademyWall")
                # blue wainscot + gold line on the passage side
                yo = y1_ if y0_ == 0.0 else y0_
                sg = 1.0 if y0_ == 0.0 else -1.0
                ya_, yb_ = sorted((yo, yo + sg * 0.05))
                mb.box_mm((T_R0 + 0.05, ya_, FLOOR), (r_end, yb_, FLOOR + 1.3), "M_AcademyBlue", skip=("-z",))
                mb.box_mm((T_R0 + 0.05, ya_ - 0.01, FLOOR + 1.3), (r_end, yb_ + 0.01, FLOOR + 1.42), "M_Gold",
                          skip=("-z",))
                yc = (y0_ + y1_) / 2
                mb.beam((T_R0, yc, FLOOR + T_RISE + 1.0), (tier_r(T_N - 1), yc, zt1), 0.5, 0.1, "M_Gold")
                if main_gap:
                    mb.box_mm((tier_r(T_N - 1), yc - 0.25, zt1 - 0.05), (r_end, yc + 0.25, zt1 + 0.05), "M_Gold")
        if not main_gap:
            # concourse bridge over the duelist tunnel
            ring_sector(mb, C, tier_r(T_N - 1), r_out_last, g0, g1, z_top - 0.5, z_top, "M_AcademyWall",
                        top="M_Concrete", faces="tdi", n=2)
            ring_sector(mb, C, tier_r(T_N - 1), tier_r(T_N - 1) + 0.25, g0, g1, z_top, zt1, "M_AcademyBlue",
                        faces="tio", n=2)
            ring_sector(mb, C, tier_r(T_N - 1) - 0.03, tier_r(T_N - 1) + 0.28, g0, g1, zt1, zt1 + 0.08,
                        "M_Gold", faces="tio", n=2)
            # duelist door in the drum wall
            mid = (g0 + g1) / 2
            dpos = polar(DIN - 0.02, mid, C)
            door_frame(mb, (dpos[0], dpos[1], FLOOR), mid + 270.0, DUEL_W, DUEL_H)
            aset.light((*polar(DIN - 3.0, mid, C), 7.0), (1.0, 0.6, 0.3), 3000, 10)
    # ---- inner drum wall decoration
    drum_band_inner(mb, DRIN + 0.3, DRIN - 0.25, 10.0, 11.0, "M_AcademyBlue", skip_mid=(270.0,))
    drum_band_inner(mb, DRIN + 0.3, DRIN - 0.3, 11.0, 11.15, "M_Gold", skip_mid=(270.0,))
    ring_between(mb, ngon(16, DRIN + 0.3, DA0, C), ngon(16, DRIN - 0.35, DA0, C), ROOF_Z - 1.2, ROOF_Z,
                 "M_AcademyBlue", "M_AcademyBlue", "M_AcademyBlue", outer_side=False)
    ring_between(mb, ngon(16, DRIN + 0.3, DA0, C), ngon(16, DRIN - 0.4, DA0, C), ROOF_Z - 1.35, ROOF_Z - 1.2,
                 "M_Gold", "M_Gold", "M_Gold", outer_side=False)
    # pilasters (inner) at the polygon vertices above the concourse
    for i in range(16):
        ang = DA0 + 22.5 * i
        vx, vy = polar(DRIN, ang, C)
        with mb.at((vx, vy, 0.0), rot=ang):
            mb.box((-0.15, 0.0, (11.15 + ROOF_Z - 1.35) / 2), (0.5, 1.2, ROOF_Z - 1.35 - 11.15), "M_AcademyWall")
    # big screens on the diagonals
    for m in (45.0, 135.0, 225.0, 315.0):
        p = polar(DIN, m, C)
        with mb.at((p[0], p[1], 0.0), rot=m + 90.0):
            # local -Y = outward; the arena side is +Y
            mb.box((0, 0.25, 19.8), (13.6, 0.5, 8.1), "M_Black")
            mb.box((0, 0.52, 19.8), (13.0, 0.06, 7.5), "M_Screen", skip=("-y",))
            mb.box((0, 0.3, 15.55), (13.8, 0.6, 0.2), "M_Gold")
            mb.box((0, 0.3, 24.05), (13.8, 0.6, 0.2), "M_Gold")
        tp = polar(DIN - 0.58, m, C)
        aset.text("GRAND DUEL ARENA", (tp[0], tp[1], 21.6), m - 90.0, size=0.9, color=(1, 1, 1), emissive=True)
        aset.text("DUEL!", (tp[0], tp[1], 18.6), m - 90.0, size=2.2, color=(1.0, 0.85, 0.3), emissive=True)
        aset.light((*polar(DIN - 6.0, m, C), 19.0), (0.45, 0.65, 1.0), 4000, 18)
    # crests above the portal (south) and on the north wall, facing the field
    for m in (270.0, 90.0):
        p = polar(DIN, m, C)
        emblem(mb, (p[0], p[1], 19.5), 3.4, yaw=m - 90.0, depth=0.35)
    # hanging dorm banners
    cols = ("M_AcademyRed", "M_AcademyYellow", "M_AcademyBlue")
    for k, m in enumerate((22.5, 67.5, 112.5, 157.5, 202.5, 247.5, 292.5, 337.5)):
        p = polar(DIN - 0.5, m, C)
        banner(nocol, (p[0], p[1], ROOF_Z - 1.5), m - 90.0, 4.0, 11.0, cols[k % 3])
    # ceiling: oculus trim, light panels, lighting ring
    square_frame(mb, C[0], C[1], ROOF_Z - 0.5, ROOF_Z, OCULUS + 0.9, OCULUS, "M_Gold")
    for k in range(16):
        a = 11.25 + 22.5 * k
        p = polar(27.0, a, C)
        with mb.at((p[0], p[1], ROOF_Z), rot=a):
            mb.box((0, 0, -0.06), (0.9, 3.2, 0.12), "M_LampGlow", skip=("+z",))
    mb.torus((C[0], C[1], 24.0), 15.5, 0.3, "M_DarkMetal", seg=48, tube_seg=6)
    mb.torus((C[0], C[1], 23.6), 15.5, 0.14, "M_LampGlow", seg=48, tube_seg=6)
    for k in range(8):
        p = polar(15.5, 22.5 + 45 * k, C)
        mb.beam((p[0], p[1], 24.0), (p[0], p[1], ROOF_Z), 0.06, 0.06, "M_DarkMetal")
    # ---- lights / audio / npcs / cameras
    for k in range(8):
        p = polar(15.5, 22.5 + 45 * k, C)
        aset.light((p[0], p[1], 23.8), (1.0, 0.95, 0.88), 14000, 38)
    for sx in (-1, 1):
        for sy in (-1, 1):
            aset.light((C[0] + sx * 7.0, C[1] + sy * 4.0, 16.0), (0.85, 0.92, 1.0), 16000, 26)
    aset.light((C[0], C[1], 40.0), (1.0, 0.98, 0.95), 12000, 30)
    aset.audio("A_Crowd", (C[0], C[1], 8.0), radius=48.0)
    dorms = ("slifer", "ra", "obelisk")
    # spectators: on the upper concourse (2.7 m wide walkway) and around the arena floor
    for i, ang in enumerate((25.0, 62.0, 105.0, 148.0, 200.0, 236.0, 305.0, 338.0, 120.0, 30.0)):
        p = polar(34.6, ang, C)
        aset.npc((p[0], p[1], z_top), ang - 90.0, dorm=dorms[i % 3], wander=2.0)
    for i, ang in enumerate((40.0, 140.0, 215.0, 325.0, 95.0)):
        p = polar(18.4, ang, C)
        aset.npc((p[0], p[1], FLOOR), ang - 90.0, dorm=dorms[(i + 1) % 3], wander=2.5)
    aset.npc((C[0] - 10.6, C[1], zf), -90.0 + 180.0, dorm="obelisk", wander=0.5)
    aset.npc((C[0] - 3.0, C[1] - 12.0, FLOOR), 0.0, dorm="slifer", wander=3.0)
    K.camera(aset, "arena", (C[0] + 21.0, C[1] - 25.0, 12.5), (C[0], C[1], 4.0), 16)
    K.camera(aset, "arena_portal", (C[0], C[1] - 33.5, 4.2), (C[0], C[1] + 20.0, 14.0), 16)
    _concourse(Ctx(aset, mb, nocol), z_top)


def _concourse(Cx, z):
    """Upper concourse ring (behind the last tier): benches against the drum wall, bins, extinguishers,
    section signs, vending machines by the stairs, wall lamps."""
    def wall_r(a):          # inner face of the 16-gon drum wall at angle a
        off = ((a + 11.25) % 22.5) - 11.25
        return DIN / math.cos(off * D2R)
    for i, a in enumerate(range(18, 360, 24)):
        if any(g0 - 7 < a < g1 + 7 for g0, g1 in ((252.0, 288.0), (-9.0, 9.0), (171.0, 189.0), (351.0, 369.0))):
            continue
        if any(abs(a - c) < 10.0 for c in (50.0, 90.0, 130.0, 220.5, 319.5)) or \
                min((a - 11.25) % 22.5, 22.5 - (a - 11.25) % 22.5) < 5.0:
            continue
        r = wall_r(a)
        px, py = polar(r - 0.8, a, DC)      # clear of the 16-gon drum faces at the corners
        if i % 3 == 0:
            Cx.prop("SM_Int_Bench", px, py, z, a - 90.0)
        elif i % 3 == 1:
            Cx.prop("SM_TrashBin", px, py, z, a - 90.0)
            qx, qy = polar(wall_r(a + 3.0) - 0.4, a + 3.0, DC)
            Cx.prop("SM_Int_Extinguisher", qx, qy, z, a - 90.0)
        else:
            Cx.prop("SM_VendingMachine", px, py, z, a - 90.0)
        face = round((a + 6.0) / 22.5) * 22.5                    # flat on its face of the 16-gon, clear of the corners
        t = face + max(-9.0, min(9.0, a + 6.0 - face))
        sx, sy = polar(wall_r(t) - 0.03, t, DC)
        Cx.text(f"SECTION {chr(65 + i % 12)}", sx, sy, z + 2.6, face - 90.0, 0.2,
                (1.0, 0.85, 0.4))
    p = polar(34.6, 300.0, DC)
    q = polar(34.6, 330.0, DC)
    K.camera(Cx.a, "arena_concourse", (p[0], p[1], z + 1.7), (q[0], q[1], z + 1.0), 18)


def _academy_dressing(mb, aset):
    # entrance lighting (night)
    for x in (-9.0, 9.0, -17.0, 17.0):
        aset.light((x, LY0 - 0.15, 9.0), (1.0, 0.82, 0.55), 6000, 16, night_only=True)
    aset.light((0.0, -71.0, 14.0), (1.0, 0.85, 0.6), 9000, 22, night_only=True)
    aset.light((0.0, -80.0, 12.0), (1.0, 0.85, 0.55), 14000, 30, night_only=True)
    for s in (-1, 1):
        aset.light((s * 27.25, -80.3, FLOOR + 7.0), (1.0, 0.8, 0.5), 5000, 14, night_only=True)
        aset.light((s * 33.0, -60.0, 2.0), (0.9, 0.9, 1.0), 7000, 24, night_only=True)
    aset.light((0.0, 15.0, 64.0), (1.0, 0.85, 0.5), 18000, 40, night_only=True)
    # forecourt gardens between the entrance hall and the end pavilions, centred where the axes of the wing
    # portal and the pavilion's side portal cross
    gx, gy = WING_AX, PAV_AX
    for s in (-1, 1):
        base = [(-13.0, -11.0), (13.0, -11.0), (15.0, -9.0), (15.0, 9.0), (13.0, 11.0), (-13.0, 11.0),
                (-15.0, 9.0), (-15.0, -9.0)]
        pts = [((gx + x) * s, gy + y) for x, y in base]
        if s < 0:
            pts.reverse()
        flowers = ("M_FlowerRed", "M_FlowerYellow") if s < 0 else ("M_FlowerBlue", "M_FlowerWhite")
        garden_bed(mb, aset, pts, flowers, palms=[(s * (gx + dx), gy + dy) for dx, dy in
                                                 ((-11.5, -7.5), (11.5, 7.5), (11.5, -7.5), (-11.5, 7.5))])
        for x in (gx - 18.0, gx + 18.0):
            for y in (gy - 14.0, gy + 14.0):
                aset.prop("SM_LampPost", (s * x, y, 0.0), 0.0)
        for x in (gx - 6.0, gx + 6.0):
            aset.prop("SM_Bench", (s * x, gy - 14.0, 0.0), 180.0)
            aset.prop("SM_Bench", (s * x, gy + 14.0, 0.0), 0.0)
        aset.prop("SM_TrashBin", (s * gx, gy - 14.2, 0.0), 0.0)
        # approach / perimeter lamps
        for x, y in ((14.0, -89.0), (32.0, -86.0), (45.0, -72.0), (45.0, -50.0), (75.0, -50.0),
                     (118.0, -30.0), (118.0, 20.0), (60.0, 40.0), (30.0, 70.0), (60.0, 75.0)):
            aset.prop("SM_LampPost", (s * x, y, 0.0), 0.0)
        for x, y in ((38.0, -85.0), (52.0, -82.0), (62.0, -62.0), (82.0, -62.0), (118.0, -55.0),
                     (120.0, 64.0), (40.0, 52.0), (75.0, 62.0)):
            aset.prop("SM_PalmTree_A" if (x + y) % 2 == 0 else "SM_PalmTree_B", (s * x, y, 0.0), s * 30.0)
        aset.prop("SM_Planter", (s * 31.0, -84.0, 0.0), 0.0)
        aset.prop("SM_Planter", (s * 22.0, -84.0, 0.0), 0.0)
        aset.prop("SM_FlowerBush_Red" if s < 0 else "SM_FlowerBush_Blue", (s * 36.0, -64.0, 0.0), 0.0)
        aset.prop("SM_FlowerBush_Yellow", (s * 36.0, -58.0, 0.0), 0.0)
        aset.prop("SM_FlowerBush_White", (s * 36.0, -40.0, 0.0), 0.0)
        aset.prop("SM_VendingMachine", (s * 86.6, -30.0, 0.0), -90.0 * s)
        aset.prop("SM_VendingMachine", (s * 86.6, -32.0, 0.0), -90.0 * s)
    # fast travel to the academy: on the forecourt at the foot of the main steps, facing the doors
    aset.arrival((0.0, -92.0, 0.0), 90.0)
    # students outside
    for p, yaw, d in (((-6.0, -88.0), 0.0, "slifer"), ((7.0, -87.5), 180.0, "ra"), ((-60.0, -38.5), 0.0, "obelisk"),
                      ((62.0, -5.5), 180.0, "ra"), ((0.0, 84.0), 0.0, "obelisk"), ((-90.0, -60.0), 45.0, "slifer"),
                      ((40.0, -24.0), -90.0, "obelisk"), ((-82.0, -22.0), 90.0, "ra")):
        aset.npc((p[0], p[1], 0.0 if abs(p[1]) > 77 or abs(p[0]) > 32 else FLOOR), yaw, dorm=d, wander=6.0)


def build_academy():
    aset = AssetSet("academy")
    aset.late = Late()
    for name in ("Academy_Interior", "Academy_Interior_NoCol"):
        aset.mesh(name).solids = []
    main = aset.mesh("Academy_Main")
    inter = aset.mesh("Academy_Interior")
    arena = aset.mesh("Academy_Arena")
    towers = aset.mesh("Academy_Towers")
    nocol = aset.mesh("Academy_NoCol")
    inc = aset.mesh("Academy_Interior_NoCol")
    _podium_and_steps(main)
    _lobby_shell(main, aset)
    _portico(main, aset)
    _drum(main, nocol)
    _pyramid(main)
    _wings(main, nocol, aset)
    _end_blocks(main, nocol, aset)
    _rear_annex(main, nocol, aset)
    _towers(towers, nocol, aset)
    _lobby_interior(inter, nocol, aset)
    _card_shop(inter, aset)
    _arena(arena, nocol, aset)
    _academy_dressing(main, aset)
    _interiors(aset, inter, inc)
    aset.late.flush(aset, skip=("Academy_Arena", "Academy_NoCol"))
    _split_translucent(inc, aset.mesh("Academy_Glass_NoCol"))
    _settle_npcs(aset)
    return aset


def _gap2(W, B, reach):
    """Squared distance from each point of W (a grid, on the axes) to the nearest of the boxes B (x0, y0, x1, y1);
    beyond `reach` it may be given as infinite."""
    import numpy as np
    xs, ix = np.unique(W[:, 0], return_inverse=True)
    ys, iy = np.unique(W[:, 1], return_inverse=True)
    out = np.full((len(xs), len(ys)), np.inf)
    ends = [np.searchsorted(at, B[:, c] + d).tolist() for at, c, d in
            ((xs, 0, -reach - 1e-6), (xs, 2, reach + 1e-6), (ys, 1, -reach - 1e-6), (ys, 3, reach + 1e-6))]
    for (x0, y0, x1, y1), i, j, k, m in zip(B.tolist(), *ends):      # (each box only meets the points it can reach)
        if i < j and k < m:
            x, y, part = xs[i:j], ys[k:m], out[i:j, k:m]
            dx = np.maximum(np.maximum(x0 - x, x - x1), 0.0)
            dy = np.maximum(np.maximum(y0 - y, y - y1), 0.0)
            np.minimum(part, (dx * dx)[:, None] + dy * dy, out=part)
    return out[ix, iy]


def _settle_npcs(aset, r=0.4, reach=2.5, log=None):
    """Students are authored where the story puts them (at a desk, behind a counter); a standing NPC there would
    be inside the chair / desk. Move every NPC whose spot clashes - with any mesh face between knee and head
    height, a catalog prop or a doorway - to the nearest clear spot on the same floor within `reach` that can be
    seen from the authored one. (The layout stage checks again with full capsules: this keeps the academy's own
    data clean and the moves small.)"""
    import numpy as np
    from .. import collision as COL
    from .. import placement as PL
    boxes, floors = [], []
    for mb in aset.meshes.values():
        if not mb.faces:
            continue
        V = np.array([(v.x, v.y, v.z) for v in mb.verts])
        for f, m in zip(mb.faces, mb.face_mats):
            if COL._soft(m):
                continue
            P = V[list(f)]
            mn, mx = P.min(0), P.max(0)
            if mx[2] - mn[2] < 1e-4:
                floors.append((mn[0], mn[1], mx[0], mx[1], mn[2]))
            if mx[0] - mn[0] > 0.3 and mx[1] - mn[1] > 0.3 and mx[2] - mn[2] > 0.05:
                # a wall at an angle (the arena drum, the pyramid): its box would cover a whole square of
                # floor - use small boxes along its foot print instead
                q = P[:, :2]
                i0, i1 = max(((a_, b_) for a_ in range(len(q)) for b_ in range(len(q))),
                             key=lambda ab: float(((q[ab[0]] - q[ab[1]]) ** 2).sum()))
                L = float(np.sqrt(((q[i1] - q[i0]) ** 2).sum()))
                for t in np.linspace(0.0, 1.0, max(2, int(L / 0.15) + 1)):
                    c = q[i0] + (q[i1] - q[i0]) * t
                    boxes.append((c[0] - 0.05, c[1] - 0.05, mn[2], c[0] + 0.05, c[1] + 0.05, mx[2]))
                continue
            boxes.append((mn[0], mn[1], mn[2], mx[0], mx[1], mx[2]))
    props = [s for s in aset.sockets if s["type"] == "prop" and s["props"]["asset"] not in PL.SOFT_PROPS]
    bounds = PL.prop_bounds({s["props"]["asset"] for s in props}, log=lambda m: None)
    for s in props:
        b = bounds.get(s["props"]["asset"])
        if not b:
            continue
        sc, a = s["props"].get("scale", 1.0), math.radians(s["yaw"])
        ca, sa = math.cos(a), math.sin(a)
        x, y, z = s["pos"]
        cs = [(x + (px * ca - py * sa) * sc, y + (px * sa + py * ca) * sc) for px in (b[0][0], b[1][0])
              for py in (b[0][1], b[1][1])]
        boxes.append((min(c[0] for c in cs), min(c[1] for c in cs), z + b[0][2] * sc,
                      max(c[0] for c in cs), max(c[1] for c in cs), z + b[1][2] * sc))
    B, Fl = np.array(boxes), np.array(floors)
    doors = [(np.array(s["pos"]), s["props"]["width"] / 2 + 0.6) for s in aset.sockets if s["type"] == "door"]
    npcs = [s for s in aset.sockets if s["type"] == "npc"]

    def dist2(bb, pts):
        dx = np.maximum(np.maximum(bb[None, :, 0] - pts[:, None, 0], pts[:, None, 0] - bb[None, :, 3]), 0.0)
        dy = np.maximum(np.maximum(bb[None, :, 1] - pts[:, None, 1], pts[:, None, 1] - bb[None, :, 4]), 0.0)
        return dx * dx + dy * dy

    moved = 0
    for s in npcs:
        p = np.array(s["pos"], float)
        z = p[2]
        near = B[(B[:, 0] < p[0] + reach + 1) & (B[:, 3] > p[0] - reach - 1) & (B[:, 1] < p[1] + reach + 1)
                 & (B[:, 4] > p[1] - reach - 1) & (B[:, 5] > z + 0.3) & (B[:, 2] < z + 1.85)]
        fl = Fl[(np.abs(Fl[:, 4] - z) < 0.06) & (Fl[:, 0] < p[0] + reach) & (Fl[:, 2] > p[0] - reach)
                & (Fl[:, 1] < p[1] + reach) & (Fl[:, 3] > p[1] - reach)]
        others = [np.array(o["pos"]) for o in npcs if o is not s]

        def ok(pts):
            good = ~(dist2(near, pts) < r * r).any(axis=1) if len(near) else np.ones(len(pts), bool)
            for c, rr in doors:
                if abs(c[2] - z) < 1.5:
                    good &= np.hypot(pts[:, 0] - c[0], pts[:, 1] - c[1]) >= rr
            for o in others:
                if abs(o[2] - z) < 1.0:
                    good &= np.hypot(pts[:, 0] - o[0], pts[:, 1] - o[1]) >= 0.8
            if len(fl):
                on = ((fl[None, :, 0] <= pts[:, None, 0] + 1e-6) & (fl[None, :, 2] >= pts[:, None, 0] - 1e-6)
                      & (fl[None, :, 1] <= pts[:, None, 1] + 1e-6) & (fl[None, :, 3] >= pts[:, None, 1] - 1e-6))
                good &= on.any(axis=1)
            return good

        if ok(p[None, :2])[0]:
            continue
        # sight line: only what one cannot see over (above chest height), not the furniture the spot is in
        tall = near[(near[:, 5] > z + 1.3) & ~(dist2(near, p[None, :2])[0] < 1e-6)] if len(near) else near
        best = None
        rr = 0.1
        while rr <= reach + 1e-6 and best is None:
            n = max(8, int(2 * math.pi * rr / 0.1))
            ang = np.arange(n) * 2 * math.pi / n
            cand = np.stack([p[0] + np.cos(ang) * rr, p[1] + np.sin(ang) * rr], axis=1)
            good = ok(cand)
            for k in np.flatnonzero(good):          # in sight of the authored spot (nothing solid between)
                q = cand[k]
                t = np.linspace(0.0, 1.0, max(2, int(rr / 0.08) + 1))[:, None]
                line = p[None, :2] + (q - p[:2])[None, :] * t
                if len(tall) and (dist2(tall, line) < 0.02 ** 2).any():
                    continue
                best = q
                break
            rr += 0.1
        if best is not None:
            s["pos"] = [float(best[0]), float(best[1]), float(z)]
            moved += 1
        elif log:
            log(f"  academy: no clear spot near the NPC at ({p[0]:.2f}, {p[1]:.2f}, {z:.2f})")
    if log:
        log(f"  academy: {moved} of {len(npcs)} NPC spots moved clear of furniture")


TRANSLUCENT = ("M_IntGlassClear", "M_IntWater", "M_GlassClear", "M_Glass")


def _split_translucent(src, dst):
    """Move glass / water faces of the big dressing mesh into a small mesh of their own, so the dense opaque
    Interior_NoCol mesh can be imported with Nanite."""
    keep = []
    for i, (f, m) in enumerate(zip(src.faces, src.face_mats)):
        if m in TRANSLUCENT:
            base = len(dst.verts)
            dst.verts.extend(src.verts[k].copy() for k in f)
            dst.faces.append(tuple(range(base, base + len(f))))
            dst.face_mats.append(m)
            dst.face_smooth.append(src.face_smooth[i])
        else:
            keep.append(i)
    src.faces = [src.faces[i] for i in keep]
    src.face_mats = [src.face_mats[i] for i in keep]
    src.face_smooth = [src.face_smooth[i] for i in keep]


# ---------------------------------------------------------------------------- interiors: classroom wings
def _plate_door(C, x, y, yaw, s, z=FLOOR + 2.55):
    """Room sign above / beside a door (x, y on the corridor face, yaw: -Y towards the corridor)."""
    C.plate(x, y, z, yaw, s, w=max(1.0, 0.13 * len(s) + 0.3), h=0.26)


def _wing_interior(C, s):
    side = "EAST" if s > 0 else "WEST"
    cy0, cy1 = CORR_Y
    hall_doors = {HALL_A: (49.5, 66.0), HALL_B: (70.0, 86.0)}
    # ---------------- corridor (y 2.4 .. 7.0) along the south facade
    C.box(37.5, cy0, FLOOR, 38.0, cy1, W_CEIL, IN_WALL)
    C.box(38.0, cy0, EB_TOP, 88.0, cy1, UF, IN_WALL, mats={"-z": K.CEIL, "+z": K.MARBLEFLOOR})
    hz = W_CEIL - FLOOR
    kw = dict(base=BLUE_T, trim=K.TRIM_WOOD, trim_in=K.TRIM_WOOD)
    C.wall((37.77, cy1), (47.65, cy1), FLOOR, hz, 0.3, IN_WALL, inner=IN_WALL,
           ops=[K.Door(42.5 - 37.77, 1.0, 2.2, "classroom"), K.Door(42.5 - 37.77, 1.0, 2.15, "classroom",
                                                                    z0=UF - FLOOR)], **kw)
    for (x0, x1), xs in hall_doors.items():
        a, b = (47.65, 67.9) if x0 == HALL_A[0] else (67.9, 88.0)
        xc = (x0 + x1) / 2
        obs = [K.Window(xc + dx - a, 1.6, UF - FLOOR + 1.0, UF - FLOOR + 2.4, glass="M_IntGlassClear",
                        frame=K.TRIM_WOOD, mullions=1, sill=K.TRIM_WOOD) for dx in (-7.9, -5.4, 5.4, 7.9)]
        C.wall((a, cy1), (b, cy1), FLOOR, hz, 0.3, IN_WALL, inner=IN_WALL,
               ops=[K.Door(x - a, 1.0, 2.2, "classroom", swing="in") for x in xs] + obs, **kw)   # (lockers outside)
    doors = [42.5] + [x for xs in hall_doors.values() for x in xs]
    C.wainscot((88.0, cy1), (38.0, cy1), FLOOR, 1.35, BLUE_T,
               gaps=[(88.0 - x - 0.62, 88.0 - x + 0.62) for x in doors])
    C.wainscot((38.0, cy0), (88.0, cy0), FLOOR, 0.95, BLUE_T, gaps=[(64.0 - 38.0 - 1.55, 64.0 - 38.0 + 1.55)])
    C.rug(38.6, 4.0, 86.8, 5.4, BLUE_T, K.TRIM_GOLD)
    wl = [x for x, _ in win_pos((40.0, WY0), (88.0, WY0), 14, 1.7) if abs(x - 64.0) > 2.4]
    room_base(C, 38.0, cy0, 88.0, cy1, 30 + s, "school", win="-y", wl=wl, lights=(10, 1), lw=(1.2, 0.3),
              light_every=2, ac=False, wains=None, clear=[(62.0, cy0, 66.0, cy0 + 0.3)])
    for k, x in enumerate(range(44, 88, 7)):                  # banners hung across the corridor
        cross_banner(C, x, cy0 + 0.6, cy1, 3.9, 5.5, CZ, 0.85, ("M_AcademyRed", "M_AcademyYellow", "M_AcademyBlue")[k % 3],
                     "x", (38.0, cy0, 88.0, cy1))
    for x, _ in win_pos((40.0, WY0), (88.0, WY0), 14, 1.7)[:-1]:      # glazed notice cases on the window piers
        xp = x + WING_PITCH / 2
        if abs(xp - 64.0) > 2.2:
            C.box(xp - 0.5, cy0, FLOOR + 1.25, xp + 0.5, cy0 + 0.08, FLOOR + 2.05, "M_IntCork", nc=True)
            C.box(xp - 0.53, cy0 + 0.08, FLOOR + 1.22, xp + 0.53, cy0 + 0.1, FLOOR + 2.08, "M_IntGlassClear", nc=True)
            C.box(xp - 0.4, cy0 + 0.081, FLOOR + 1.35, xp - 0.05, cy0 + 0.083, FLOOR + 1.85, "M_IntPaper", nc=True)
            C.box(xp + 0.05, cy0 + 0.081, FLOOR + 1.45, xp + 0.4, cy0 + 0.083, FLOOR + 1.95,
                  K.POSTERS[int(xp) % 4], nc=True)
    for k, x in enumerate((50.85, 58.8, 72.6, 84.0)):       # trophy cases + club posters between the lockers
        _vitrine(C, x, cy1 - 0.4, 1.1, 0.55, "trophy" if k % 2 else "cards", seed=k + s)
        C.poster(x, cy1, FLOOR + 1.85, 0.0, 0.7, 0.5, K.POSTERS[k % 4], ("KENDO", "DUEL", "TENNIS", "CHORUS")[k],
                 size=0.06)
    for k, x in enumerate([x for x in range(44, 87, 2) if abs(x - 66.0) > 1.0 and abs(x - 49.5) > 1.0
                           and abs(x - 70.0) > 1.0 and abs(x - 86.0) > 1.0 and x > 44]):
        C.prop("SM_Int_Frame", x, cy1, FLOOR + 2.35, 0.0)                             # class photos
    for k, x in enumerate((54.25, 56.75, 59.25, 61.75, 74.25, 76.75, 79.25, 81.75)):      # one in each ceiling bay
        C.poster(x, cy1, FLOOR + 2.95, 0.0, 1.9, 0.45, K.POSTERS[k % 4],
                 ("DUEL ACADEMY", "WORK HARD, DUEL HARDER", "GO FOR IT!", "THE NEXT KING OF GAMES")[k % 4], size=0.11)
    for x, _ in win_pos((40.0, WY0), (88.0, WY0), 14, 1.7)[:-1]:
        if abs(x + WING_PITCH / 2 - WING_AX) > 2.2:
            C.poster(x + WING_PITCH / 2, cy0, FLOOR + 2.55, 180.0, 0.9, 0.7, K.POSTERS[int(x) % 4], None)
    C.prop("SM_VendingMachine", 39.8, cy1 - 0.45, FLOOR, 0.0)
    C.prop("SM_VendingMachine", 40.95, cy1 - 0.45, FLOOR, 0.0)
    # lockers, notice boards, benches under the windows, plants
    C.lockers(54.8, cy1 - 0.24, 0.0, 16, d=0.45)
    C.lockers(76.7, cy1 - 0.24, 0.0, 16, d=0.45)
    C.bulletin(61.6, cy1, FLOOR + 1.2, 0.0, 2.4, 1.1, "ACADEMY NOTICES", seed=3 + s)
    C.bulletin(81.6, cy1, FLOOR + 1.2, 0.0, 1.6, 1.0, "CLUBS", seed=5 + s)
    C.poster(45.0, cy1, FLOOR + 1.98, 0.0, 0.8, 1.15, "M_IntPoster2", "DUEL!")
    for x in (44.2, 57.4, 71.0, 80.5):
        C.prop("SM_Int_Bench", x, cy0 + 0.35, FLOOR, 180.0)
    for x in (38.6, 87.4):
        C.prop("SM_Int_PottedPlantB", x, cy0 + 0.5, FLOOR, 0.0)
    C.prop("SM_Int_Extinguisher", 67.6, cy1 - 0.35, FLOOR, 0.0)
    C.prop("SM_Int_WallClock", 64.0, cy1, FLOOR + 2.6, 0.0)
    C.wtext(f"{side} WING - LECTURE HALLS", 38.0, 4.7, FLOOR + 2.95, 90.0, 0.26, (0.1, 0.2, 0.55))
    C.plate(38.0, 4.7, FLOOR + 2.45, 90.0, "<- GRAND DUEL ARENA", w=2.4, h=0.3)
    _plate_door(C, 42.5, cy1, 0.0, "DUELIST WAITING ROOM")
    for (x0, x1), xs in hall_doors.items():
        for x in xs:
            _plate_door(C, x, cy1, 0.0, "LECTURE HALL " + ("A" if x0 == HALL_A[0] else "B"))
    for x, yy, d in ((52.0, 4.2, "slifer"), (70.5, 5.6, "ra"), (79.0, 3.6, "obelisk")):
        C.npc(x, yy, 90.0, d, 3.0)
    C.cam(f"wing{side[0]}_corridor", (39.0, 4.7, FLOOR + 1.6), (80.0, 4.7, FLOOR + 1.3), 18)
    _duelist_room(C, side)
    _lecture_hall(C, HALL_A, f"LECTURE HALL {side[0]}-A", hall_doors[HALL_A], side, 0)
    _lecture_hall(C, HALL_B, f"LECTURE HALL {side[0]}-B", hall_doors[HALL_B], side, 1)
    # hall partitions and the lining against the end pavilion
    C.wall((HALL_B[0], HALL_Y[0]), (HALL_B[0], HALL_Y[1]), FLOOR, W_CEIL - FLOOR, 0.3, IN_WALL, inner=IN_WALL,
           base=BLUE_T)
    C.box(87.85, HALL_Y[0], FLOOR, 88.0, HALL_Y[1], W_CEIL, IN_WALL)
    _wing_upper(C, s)


def _wing_upper(C, s):
    """Upper level of a classroom wing (floor UF): the gallery over the corridor - behind the row-2 south
    windows, with windows looking down into the lecture halls - and the dorm-rank exam hall above the duelist
    waiting room. Reached from the end pavilion's upper storey."""
    side = "EAST" if s > 0 else "WEST"
    z = UF
    cy0, cy1 = CORR_Y
    rnd = random.Random(40 + s)
    # ---------------- gallery
    C.floor(38.0, cy0, 88.0, cy1, "M_IntWoodFloor", z=z, planks=True)
    wl = [x for x, _ in win_pos((40.0, WY0), (88.0, WY0), 14, 1.7)]
    room_base(C, 38.0, cy0, 88.0, cy1, 50 + s, "school", win="-y", wl=wl, z=z, lights=(10, 1), light_every=2,
              ac=False, wains=BLUE_T, drape="curtain", drape_mat="M_IntFabricNavy")
    C.rug(39.0, 4.1, 87.0, 5.3, "M_IntCarpetRed", K.TRIM_GOLD, z=z + 0.005)
    for k, x in enumerate(range(44, 88, 7)):              # banners hung across the gallery
        cross_banner(C, x, cy0 + 0.6, cy1, 3.9, 5.5, UCZ, 1.0, ("M_AcademyBlue", "M_AcademyRed", "M_AcademyYellow")[k % 3],
                     "x", (38.0, cy0, 88.0, cy1))
    obs = {xc + dx for (a, b) in (HALL_A, HALL_B) for xc in [(a + b) / 2] for dx in (-7.9, -5.4, 5.4, 7.9)}
    for k, x in enumerate(sorted(obs)):            # benches under the hall windows, exhibition boards between
        if k % 2 == 0:
            C.prop("SM_Int_Bench", x, cy1 - 0.36, z, 0.0)
    for k, x in enumerate((44.8, 56.0, 60.4, 70.6, 76.2, 81.3)):
        C.box(x - 0.9, cy1 - 0.06, z + 0.9, x + 0.9, cy1, z + 2.1, "M_IntCork", nc=True)
        C.box(x - 0.95, cy1 - 0.07, z + 0.86, x + 0.95, cy1 - 0.01, z + 0.9, K.TRIM_WOOD, nc=True)
        for j in range(3):
            C.box(x - 0.75 + j * 0.55, cy1 - 0.075, z + 1.15, x - 0.35 + j * 0.55, cy1 - 0.065, z + 1.85,
                  K.POSTERS[(j + k) % 4] if j != 1 else "M_IntPaper", nc=True)
        C.text(("ART CLUB", "PHOTO CLUB", "SCIENCE FAIR", "DUEL CLUB", "CALLIGRAPHY", "ASTRONOMY")[k], x,
               cy1 - 0.08, z + 1.95, 0.0, 0.08, (0.15, 0.1, 0.05))
    for x in (41.2, 52.8, 66.0, 79.0):
        C.prop("SM_Int_PottedPlantB", x, cy0 + 0.45, z, rnd.uniform(0, 90))
    C.prop("SM_Int_WallClock", 64.0, cy1, z + 2.6, 0.0)
    C.plate(38.0, 4.7, z + 2.45, 90.0, "DORM RANK EXAM HALL", w=2.8, h=0.28)
    _plate_door(C, 42.5, cy1, 0.0, "DORM RANK EXAM HALL", z=z + 2.4)
    C.npc(60.0, 4.4, 90.0, "obelisk", 4.0, z=z)
    C.npc(78.0, 5.0, -90.0, "ra", 4.0, z=z)
    C.cam(f"wing{side[0]}_gallery", (87.3, 2.9, z + 1.7), (52.0, 6.0, z + 1.0), 18)
    # ---------------- dorm-rank exam hall (above the duelist waiting room)
    x0, x1 = DR_X
    y0, y1 = HALL_Y
    C.floor(x0, y0, x1, y1, "M_IntWoodFloor", z=z, planks=True, along="y")
    nwl = [x for x, _ in win_pos((88.0, WY1), (40.0, WY1), 14, 1.7) if x < x1 - 0.5]
    room_base(C, x0, y0, x1, y1, 60 + s, "japanese", win="+y", wl=nwl, z=z, lights=(2, 5), wains=K.WOOD,
              clear=[(x0, y0 + 2.0, x0 + 1.4, y1 - 2.0)])
    desks = C.mark()
    # proctor's platform + blackboard on the drum-side wall, students face it (west)
    C.box(x0, y0 + 3.0, z, x0 + 1.4, y1 - 3.0, z + 0.2, "M_IntWood", mats={"+z": "M_IntWoodFloor"})
    C.blackboard(x0, (y0 + y1) / 2, z + 1.0, 90.0, 6.0, 1.3,
                 ["DORM RANK EXAM  -  WRITTEN TEST", "Time: 90 minutes   No talking!", "Turn your phone OFF",
                  "Promotion: Slifer -> Ra -> Obelisk"], size=0.13)
    C.prop("SM_Int_OfficeDesk", x0 + 0.75, (y0 + y1) / 2 + 4.2, z + 0.2, 90.0)
    on_top(C, x0 + 0.75, (y0 + y1) / 2 + 4.2, z + 0.2 + 0.788, 90.0, 1.6, 0.7, "teacher", 61 + s)
    for yb, col in ((y0 + 1.6, "M_AcademyRed"), (y1 - 1.6, "M_AcademyBlue")):
        banner(C.nc, C.P(x0 + 0.12, yb, z + 2.8), C.F.yaw(90.0), 1.0, 1.8, col)
    C.prop("SM_Int_WallClock", x0, (y0 + y1) / 2, z + 2.63, 90.0)
    cols = [x0 + 2.4 + i * 1.3 for i in range(5)]
    for j in range(13):
        y = y0 + 1.6 + j * 1.35
        for i, x in enumerate(cols):
            school_desk(C, x, y, 900 + j * 7 + i, z=z, yaw=-90.0, things="exam")
    C.bulletin(x1, y0 + 3.0, z + 1.1, -90.0, 2.0, 1.0, "SEATING CHART", seed=63)
    C.poster(x1, y0 + 6.0, z + 1.55, -90.0, 0.7, 1.0, "M_IntPoster4", "EXAM RULES", size=0.07)
    C.box(x1 - 0.05, y1 - 7.0, z + 1.1, x1, y1 - 3.2, z + 2.3, K.TRIM_WHITE, nc=True)        # rank board
    for k, (col, n) in enumerate((("M_AcademyBlue", "OBELISK BLUE"), ("M_AcademyYellow", "RA YELLOW"),
                                  ("M_AcademyRed", "SLIFER RED"))):
        C.box(x1 - 0.06, y1 - 6.8 + k * 1.2, z + 1.25, x1 - 0.05, y1 - 5.8 + k * 1.2, z + 2.1, col, nc=True)
        C.text(n, x1 - 0.07, y1 - 6.3 + k * 1.2, z + 1.6, -90.0, 0.07, (1, 1, 1))
    C.prop("SM_Int_PottedPlantB", x1 - 0.45, y0 + 0.45, z, 0.0)
    C.prop("SM_Int_Extinguisher", x1 - 0.35, y0 + 1.2, z, -90.0)
    C.npc(x0 + 0.9, (y0 + y1) / 2, -90.0, "white", 1.5, z=z + 0.2)
    # (between the desk rows the gaps are narrower than the player's capsule: stand clear of the desks and
    # off the proctor's platform)
    C.npc_clear(desks, x0 + 1.4, y0, x1, y1, (cols[2] + 0.4, y0 + 1.6 + 1.35 * 4), -90.0, "slifer", 0.2, z=z)
    C.cam(f"wing{side[0]}_exam_hall", (x1 - 0.5, y1 - 0.9, z + 1.7), (x0 + 0.5, y0 + 4.0, z + 0.9), 17)
    _wing_floors(C, s)


def _duelist_room(C, side):
    x0, x1 = DR_X
    y0, y1 = HALL_Y
    zc = EB_TOP                       # (the exam hall is above)
    C.wall((37.27, y1), (37.27, y0), FLOOR, W_CEIL - FLOOR, 0.5, IN_WALL, inner=IN_WALL,
           ops=[K.Door(y1 - DC[1], DUEL_W, DUEL_H, None, trim_in=K.TRIM_GOLD)], base=BLUE_T)
    C.door((37.27 + DIN) / 2 + 0.25, DC[1], FLOOR, -90.0, DUEL_W, DUEL_H, "academy", double=True)
    C.wall((x1 + 0.3, y0), (x1 + 0.3, y1), FLOOR, W_CEIL - FLOOR, 0.3, IN_WALL, inner=IN_WALL, base=BLUE_T)
    C.box(x0, y0, zc, x1, y1, UF, IN_WALL, mats={"-z": K.CEIL, "+z": "M_IntWoodFloor"})
    C.floor(x0, y0, x1, y1, "M_IntTileBlue")
    C.rug(40.3, 9.0, 46.6, 26.4, NAVY_T, K.TRIM_GOLD)
    C.wainscot((x0, y1), (x0, y0), FLOOR, 1.0, BLUE_T, gaps=[(y1 - 17.5, y1 - 12.5)])
    C.wainscot((x1, y0), (x1, y1), FLOOR, 1.0, BLUE_T)
    # gate sign + light strip over the duelist gate
    C.plate(x0 + 0.01, DC[1] - 4.1, FLOOR + 2.7, 90.0, f"{side} GATE", w=1.8, h=0.32, mat=NAVY_T)
    C.box(x0, DC[1] - 2.45, FLOOR, x0 + 0.05, DC[1] - 2.3, FLOOR + 4.4, "M_DuelFieldGlow", nc=True)
    C.box(x0, DC[1] + 2.3, FLOOR, x0 + 0.05, DC[1] + 2.45, FLOOR + 4.4, "M_DuelFieldGlow", nc=True)
    # lockers + benches
    C.lockers(x1 - 0.24, 11.6, -90.0, 10)
    C.lockers(x1 - 0.24, 21.8, -90.0, 10)
    for y in (11.6, 21.8):
        C.prop("SM_Int_Bench", 45.2, y, FLOOR, 90.0)
    # deck-check table with duel disks and cards
    dining(C, 41.6, 21.6, 90.0, chairs=4, length=1.4, side=0.75)
    card_fan(C, 41.6, 21.4, FLOOR + 0.79, 6)
    duel_disk(C, 41.5, 22.2, FLOOR + 0.78, 30.0)
    # duel disk rack on the west wall
    for z in (FLOOR + 1.3, FLOOR + 1.9):
        C.box(x0, 23.0, z - 0.03, x0 + 0.42, 26.6, z, "M_IntWood", nc=True)
        for k in range(3):
            duel_disk(C, x0 + 0.22, 23.6 + k * 1.2, z, 90.0)
    C.plate(x0 + 0.01, 24.8, FLOOR + 2.45, 90.0, "LOANER DUEL DISKS", w=1.9, h=0.22)
    # live feed monitor on the corridor wall, sofa corner under the windows
    C.box(44.0, y0, FLOOR + 1.9, 47.2, y0 + 0.08, FLOOR + 3.7, "M_IntBlack", nc=True)
    C.box(44.1, y0 + 0.08, FLOOR + 2.0, 47.1, y0 + 0.1, FLOOR + 3.6, "M_IntScreen", nc=True)
    C.wtext("LIVE  -  ARENA", 45.6, y0 + 0.1, FLOOR + 3.1, 180.0, 0.24, (1, 1, 1), emissive=True)
    sofa_corner(C, 42.2, y1 - 0.55, 0.0)
    C.prop("SM_VendingMachine", x0 + 0.5, 8.9, FLOOR, 90.0)
    C.prop("SM_Int_PottedPlantB", x1 - 0.5, y1 - 0.5, FLOOR, 0.0)
    C.prop("SM_Int_PottedPlant", x0 + 0.5, 18.3, FLOOR, 0.0)
    C.poster(x1, 16.7, FLOOR + 2.3, -90.0, 1.0, 1.4, "M_IntPoster1", "WIN WITH HONOR", size=0.1)
    for y in (12.0, 22.0):
        C.panel(42.6, y, zc, 1.4, 0.4, intensity=3500, radius=10)
    C.npc(44.5, 16.5, -90.0, "obelisk" if side == "EAST" else "slifer", 2.0)
    C.cam(f"wing{side[0]}_duelist_room", (46.8, 26.8, FLOOR + 1.8), (38.0, 13.0, FLOOR + 1.6), 16)


def _lecture_hall(C, xr, title, doors, side, idx):
    x0, x1 = xr
    y0, y1 = HALL_Y
    xc = (x0 + x1) / 2
    zc = W_CEIL
    C.floor(x0, y0, x1, y1, "M_IntWoodFloor")
    # stage: dais, lectern, teacher's desk, blackboard and the big screen
    C.box(xc - 3.2, y0, FLOOR, xc + 3.2, 9.3, FLOOR + 0.2, "M_IntWood", mats={"+z": BLUE_T})
    C.box(xc - 3.2, 9.3, FLOOR + 0.17, xc + 3.2, 9.36, FLOOR + 0.2, K.TRIM_GOLD)
    C.box(xc + 1.6, 8.25, FLOOR + 0.2, xc + 2.3, 8.75, FLOOR + 1.25, "M_IntWoodDark", mats={"+y": BLUE_T})
    C.box(xc + 1.55, 8.2, FLOOR + 1.25, xc + 2.35, 8.8, FLOOR + 1.3, K.TRIM_GOLD)
    C.prop("SM_Int_OfficeDesk", xc - 1.2, 8.74, FLOOR + 0.2, 0.0)
    C.prop("SM_Int_OfficeChair", xc - 1.2, 8.03, FLOOR + 0.2, 180.0)
    C.prop("SM_Int_Books", xc - 1.5, 8.74, FLOOR + 1.0, 0.0)
    lines = ([title, "DUEL THEORY 101", "ATK 2400 vs DEF 2100 -> destroyed!", "Tribute: Lv 5-6 = 1  /  Lv 7+ = 2",
              "Traps: set first - activate later!"] if idx == 0 else
             [title, "MONSTER TYPES & ATTRIBUTES", "LIGHT / DARK / EARTH / WATER / FIRE / WIND",
              "Fusion = Polymerization + materials", "Homework: build a 40 card deck"])
    C.blackboard(xc, y0, FLOOR + 1.0, 180.0, 9.0, 1.5, lines, size=0.15)
    C.box(xc - 3.6, y0, FLOOR + 3.2, xc + 3.6, y0 + 0.08, FLOOR + 6.9, "M_IntBlack", nc=True)
    C.box(xc - 3.45, y0 + 0.08, FLOOR + 3.35, xc + 3.45, y0 + 0.1, FLOOR + 6.75, "M_IntScreen", nc=True)
    C.wtext("DUEL ACADEMY", xc, y0 + 0.1, FLOOR + 5.4, 180.0, 0.55, (1, 1, 1), emissive=True)
    C.wtext(title, xc, y0 + 0.1, FLOOR + 4.5, 180.0, 0.3, (1.0, 0.9, 0.5), emissive=True)
    roundel(C.nc, C.P(xc, y0 + 0.02, FLOOR + 7.6), C.F.yaw(180.0), 0.55, "M_AcademyYellow")
    # the GX tiers
    lecture_tiers(C, (xc, 9.6), (x0, y0, x1, y1), FLOOR, 4.5, 9, 1.25, 0.4, (45.0, 90.0, 135.0))
    # side walls: wainscot, dorm banners, clock; ceiling beams and lights
    C.wainscot((x0, y1), (x0, y0), FLOOR, 1.0, BLUE_T)
    C.wainscot((x1, y0), (x1, y1), FLOOR, 1.0, BLUE_T)
    cols = ("M_AcademyRed", "M_AcademyYellow", "M_AcademyBlue")
    for k, y in enumerate((15.5, 21.5)):
        banner(C.nc, C.P(x0 + 0.1, y, zc - 0.55), C.F.yaw(90.0), 1.8, 3.6, cols[(k + idx) % 3])
        banner(C.nc, C.P(x1 - 0.1, y, zc - 0.55), C.F.yaw(-90.0), 1.8, 3.6, cols[(k + idx + 1) % 3])
    C.prop("SM_Int_WallClock", x0, 10.4, FLOOR + 3.4, 90.0)
    for bx in (xc - 5.0, xc + 5.0):
        C.box(bx - 0.25, y0, zc - 0.45, bx + 0.25, y1, zc, BLUE_T, nc=True)
    for by in (13.5, 20.5):
        C.box(x0, by - 0.2, zc - 0.35, x1, by + 0.2, zc, BLUE_T, nc=True)
    for px in (xc - 7.5, xc - 2.5, xc + 2.5, xc + 7.5):
        for py in (10.5, 17.0, 24.0):
            C.panel(px, py, zc, 1.4, 0.45, light=abs(px - xc) < 3, intensity=7000, radius=15)
    # a few students on the tiers
    # (on a tier the desk and the bench leave 0.33 m: students stand in the radial aisles, on the upper half
    # step, facing the podium)
    dorms = ("slifer", "ra", "obelisk")
    for k, (a, tier) in enumerate(((45.0, 2), (90.0, 4), (135.0, 6), (90.0, 1))):
        r = 4.5 + 1.25 * tier + 0.8
        px, py = polar(r, a, (xc, 9.6))
        if x0 + 0.5 < px < x1 - 0.5:
            C.npc(px, py, a + 180.0, dorms[(k + idx) % 3], 0.0, z=FLOOR + 0.4 * (tier + 1))
    C.npc(xc, 8.2, 0.0, "white", 1.0, z=FLOOR + 0.2)
    lbl = f"wing{side[0]}_hall{'AB'[idx]}"
    C.cam(lbl, (xc + 7.0, y1 - 1.0, FLOOR + 3.6 + 1.7), (xc - 1.0, y0, FLOOR + 2.4), 16)
    C.cam(lbl + "_tiers", (xc - 2.0, y0 + 0.6, FLOOR + 1.9), (xc + 1.5, y1, FLOOR + 3.5), 16)


# ---------------------------------------------------------------------------- interiors: end pavilions
# room rectangles (east coords, inside faces); partitions are 0.25 m. The old 20 m music / computer room (E2)
# gives its south end to the stair hall (ES) that leads to the upper storey.
EB_W = {"W1": (-39.5, -25.825), "W2": (-25.575, -12.425), "W3": (-12.175, 2.15), "W4": (2.4, 7.0),
        "W5": (7.25, 28.0), "W6": (28.25, 49.5)}
EB_E = {"E1": (-39.5, -8.7), "ES": (-8.45, -1.912), "E2": (-1.662, 11.66), "E3": (11.91, 28.63), "E4": (28.88, 49.5)}
# corridor doors: y -> style
EB_DOORS_W = [(-28.0, "classroom"), (-37.4, "classroom"), (-5.0, "office"), (10.5, "office"), (25.4, "office"),
              (31.6, "classroom")]
EB_DOORS_E = [(-24.0, "academy_wood"), (-4.0, "classroom"), (1.6, "classroom"), (14.4, "classroom"),
              (26.4, "classroom"), (39.0, "academy_wood")]
# upper storey (UF): rooms and corridor doors (east coords)
EBU_W = {"U1": (-39.5, -25.825), "U2": (-25.575, -12.425), "U3": (-12.175, 2.15), "U4": (2.4, 7.0),
         "U5": (7.25, 28.0), "U6": (28.25, 49.5)}
EBU_E = {"V1": (-39.5, -25.669), "V2": (-25.419, -8.7), "ES": (-8.45, -1.912), "V3": (-1.662, 11.66),
         "V4": (11.91, 28.63), "V5": (28.88, 49.5)}
EBU_DOORS_W = [(-28.0, "classroom"), (-37.4, "classroom"), (-19.0, "office"), (-10.4, "classroom"),
               (0.2, "classroom"), (10.5, "office"), (31.6, "classroom"), (47.4, "classroom")]
EBU_DOORS_E = [(-37.4, "classroom"), (-26.4, "classroom"), (-22.0, "classroom"), (-10.8, "classroom"),
               (-4.0, "classroom"), (-0.6, "classroom"), (9.6, "classroom"), (14.0, "classroom"),
               (26.6, "classroom"), (39.0, "academy_wood")]
EB_WIN_WU = ([y for _, y in win_pos((88.0, 2.0), (88.0, -40.0), 12, 1.7)]
             + [y for _, y in win_pos((88.0, 50.0), (88.0, 28.0), 6, 1.7)])


def _door(y, style, c):
    wide = style == "academy_wood"
    return K.Door(c, 1.8 if wide else 1.0, 2.4 if wide else 2.15, style, double=wide)


def hang_sign(C, x, y, z, out, text, w=0.62, h=0.17, mat=BLUE_T):
    """Room sign projecting from a corridor wall above a door (lettered on both faces). (x, y) on the wall
    face, out = +1 / -1: the sign sticks out along local +x / -x. A long name gets a longer sign."""
    w = max(w, 0.041 * len(text) + 0.04)
    xa, xb = sorted((x, x + out * w))
    C.box(xa, y - 0.012, z, xb, y + 0.012, z + h, mat, nc=True)
    C.box(xa, y - 0.016, z + h - 0.012, xb, y + 0.016, z + h, K.TRIM_GOLD, nc=True)
    C.box(min(x, x + out * 0.05), y - 0.03, z + h, max(x, x + out * 0.05), y + 0.03, z + h + 0.06, K.METAL, nc=True)
    xm = (xa + xb) / 2
    for yaw, dy in ((0.0, -0.014), (180.0, 0.014)):
        C.text(text, xm, y + dy, z + h * 0.32, yaw, 0.075, (1.0, 0.9, 0.5))


def ceiling_ac(C, x, y, zc, room):
    """Four-way ceiling cassette air conditioner (Japanese schools / offices) near (x, y), between the beams."""
    C.late("ceiling", (0.84, 0.84, 0.056), x, y, zc, 0.0,
           lambda wx, wy, z, yaw: _cassette(Ctx(C.a, C.mb, C.nc), wx, wy, z), room)


def _cassette(C, x, y, zc):
    C.box(x - 0.42, y - 0.42, zc - 0.05, x + 0.42, y + 0.42, zc, K.TRIM_WHITE, nc=True)
    for sx, sy, w, d in ((0, -0.33, 0.56, 0.08), (0, 0.33, 0.56, 0.08), (-0.33, 0, 0.08, 0.56), (0.33, 0, 0.08, 0.56)):
        C.box(x + sx - w / 2, y + sy - d / 2, zc - 0.056, x + sx + w / 2, y + sy + d / 2, zc - 0.05, "M_DetSlot", nc=True)
    C.box(x - 0.22, y - 0.22, zc - 0.056, x + 0.22, y + 0.22, zc - 0.05, "M_DetGrille", nc=True)


def hung_light(C, x, y, zc, w=1.25, d=0.32, along="x", drop=0.3):
    """Suspended fluorescent fitting (housing on two rods, glowing diffuser)."""
    ww, dd = (w, d) if along == "x" else (d, w)
    zb = zc - drop
    C.box(x - ww / 2, y - dd / 2, zb, x + ww / 2, y + dd / 2, zb + 0.08, K.TRIM_WHITE, nc=True)
    C.box(x - ww / 2 + 0.03, y - dd / 2 + 0.03, zb - 0.01, x + ww / 2 - 0.03, y + dd / 2 - 0.03, zb, K.PANEL_LIGHT,
          nc=True)
    for t in (-0.35, 0.35):
        px, py = (x + t * ww, y) if along == "x" else (x, y + t * dd)
        C.box(px - 0.006, py - 0.006, zb + 0.08, px + 0.006, py + 0.006, zc, K.METAL, nc=True)


def ceiling_beam(C, x0, y0, x1, y1, zc, mat=K.WOOD):
    """Exposed beam, 0.32 m deep, under the ceiling at zc."""
    C.box(x0, y0, zc - 0.32, x1, y1, zc, mat, nc=True)


def ceiling_light(C, x, y, zc, w, d, along, hung, lit, room):
    """Hung fluorescent fitting (hung) or flat light panel, as near to (x, y) as beams and lamps allow."""
    if (abs(C.F.m[0]) > 0.5) != (along == "x"):
        w, d = d, w

    def build(wx, wy, z, yaw):
        W = Ctx(C.a, C.mb, C.nc)
        if hung:
            hung_light(W, wx, wy, z, max(w, d), min(w, d), "x" if w > d else "y")
            if lit:
                W.light(wx, wy, z - 0.6, 3000, 9, (1.0, 0.95, 0.85))
        else:
            W.panel(wx, wy, z, w, d, intensity=3000, radius=9, light=lit)
    wx, wy = C.F.p(x, y)
    C.a.late.add("light", (w + 0.06, d + 0.06, 0.32 if hung else 0.065), wx, wy, zc, 0.0, build, C.F.rect(*room))


def wainscot_room(C, x0, y0, x1, y1, z, mat=K.WOOD, h=0.95, cap=K.TRIM_WOOD, skip=(), low={}):
    """Wainscot on the four walls of a local room rectangle, with gaps at every door socket. low: side -> height there."""
    a, b, c, d = C.F.rect(x0, y0, x1, y1)
    doors = []
    for on, px, py, w in DTL._doors_on(C.a, a, b, c, d, z):
        doors.append((*C.F.inv(px, py), w))
    walls = {"-y": ((x0, y0), (x1, y0)), "+x": ((x1, y0), (x1, y1)), "+y": ((x1, y1), (x0, y1)),
             "-x": ((x0, y1), (x0, y0))}
    for sd, (p0, p1) in walls.items():
        if sd in skip:
            continue
        L = math.hypot(p1[0] - p0[0], p1[1] - p0[1])
        ux, uy = (p1[0] - p0[0]) / L, (p1[1] - p0[1]) / L
        gaps = []
        for dx, dy, w in doors:
            t = (dx - p0[0]) * ux + (dy - p0[1]) * uy
            off = abs((dx - p0[0]) * uy - (dy - p0[1]) * ux)
            if off < 0.45 and -0.5 < t < L + 0.5:
                gaps.append((t - w / 2 - 0.12, t + w / 2 + 0.12))
        C.wainscot(p0, p1, z, low.get(sd, h), mat, cap, gaps=gaps)


def room_base(C, x0, y0, x1, y1, seed, style="school", win=None, wl=(), z=FLOOR, zc=None, recess=None,
              drape="roller", drape_mat="M_DetBlind", lights=(2, 3), lw=(1.2, 0.3), clear=(), ac=None,
              grid=(1.2, 1.2), light_every=2, extra_win=(), ceil=True, wains=K.WOOD, hung=True, coffer=None,
              win_top=None, z_up=None, beams=None, wh=0.95, sill=None):
    """Ceiling, window treatment, lights and the fixtures of every room (switches, outlets, detectors ...).
    win: the window wall ('-x', '+x', '-y', '+y') with window centres wl; extra_win: [(side, centres)].
    sill: height of low window sills: the panelling of those walls stays under them, not across the panes."""
    up = z > 4.0
    zc = zc or z + 3.3
    rec = tuple(recess) if recess is not None else tuple(sd for sd, _ in ([(win, wl)] if win else []) + list(extra_win))
    if ceil:
        finish(C, x0, y0, x1, y1, zc, rec, z_up or zc + 0.45, None if style == "palace" else grid,
               coffer=coffer or (K.TRIM_WOOD if style == "palace" else None))
    top = win_top or z + (3.4 if up else 3.5)
    for sd, cs in ([(win, wl)] if win else []) + list(extra_win):
        wc = {"-x": x0, "+x": x1, "-y": y0, "+y": y1}[sd]
        head = (z_up or zc + 0.45) if sd in rec else zc                 # the ceiling at that window
        drapes(C, sd, wc, cs, max(top - 2.5, z + 0.16), min(top, head - (0.17 if drape == "curtain" else 0.125)
                                                              - (0.0 if sd in rec else
                                                                 0.16 if (coffer or style == "palace") else 0.07)),
               kind=drape, mat=drape_mat, seed=seed)
    if beams is None and not coffer and style != "palace" and (x1 - x0) * (y1 - y0) > 20:
        beams = K.WOOD
    if beams and ceil:              # exposed beams across the short span, every ~2.4 m
        across_y = (x1 - x0) >= (y1 - y0)
        L = (x1 - x0) if across_y else (y1 - y0)
        n = max(1, int(L / 2.4))
        # wall to wall; where the ceiling is raised along the windows, to the edge of the lower part
        ea, eb = [0.6 * (sd in rec) for sd in (("-y", "+y") if across_y else ("-x", "+x"))]
        for k in range(1, n):
            u = (x0 if across_y else y0) + L * k / n
            if across_y:
                ceiling_beam(C, u - 0.14, y0 + ea, u + 0.14, y1 - eb, zc, beams)
            else:
                ceiling_beam(C, x0 + ea, u - 0.14, x1 - eb, u + 0.14, zc, beams)
    nx, ny = lights
    # the lights hang in the middle of the bays between the beams / coffers
    ca, cb, cc, cd = (x0 + 0.6 * ("-x" in rec), y0 + 0.6 * ("-y" in rec), x1 - 0.6 * ("+x" in rec), y1 - 0.6 * ("+y" in rec))
    bays_x = bays_y = None
    if ceil and (coffer or style == "palace"):
        bays_x, bays_y = (ca, cc, max(1, int((cc - ca) / 1.6))), (cb, cd, max(1, int((cd - cb) / 1.6)))
    elif ceil and beams:
        if x1 - x0 >= y1 - y0:
            bays_x = (x0, x1, max(1, int((x1 - x0) / 2.4)))
        else:
            bays_y = (y0, y1, max(1, int((y1 - y0) / 2.4)))

    def in_bay(v, bays, count):
        if not bays or bays[2] < count:
            return v
        p = (bays[1] - bays[0]) / bays[2]
        return bays[0] + p * (min(max(int((v - bays[0]) / p), 0), bays[2] - 1) + 0.5)
    for i in range(nx):
        for j in range(ny):
            px = in_bay(x0 + (x1 - x0) * (i + 0.5) / nx, bays_x, nx)
            py = in_bay(y0 + (y1 - y0) * (j + 0.5) / ny, bays_y, ny)
            lit = (i + j) % light_every == 0
            if hung and ceil:
                ceiling_light(C, px, py, zc, lw[0], max(lw[1], 0.3), "x" if (x1 - x0) > (y1 - y0) else "y", True, lit,
                              (x0, y0, x1, y1))
            else:
                ceiling_light(C, px, py, zc, *lw, "x", False, lit, (x0, y0, x1, y1))
    if ceil and style in ("school", "office", "service", "japanese") and (x1 - x0) * (y1 - y0) > 30:
        n = 1 if (x1 - x0) * (y1 - y0) < 110 else 2
        for k in range(n):
            t = (k + 1) / (n + 1)
            ax, ay = (x0 + (x1 - x0) * t, (y0 + y1) / 2 + 0.6) if (x1 - x0) > (y1 - y0) else \
                ((x0 + x1) / 2 + 0.6, y0 + (y1 - y0) * t)
            ceiling_ac(C, ax, ay, zc, (x0, y0, x1, y1))
    if wains:
        if sill is None and up and win_top is None:
            sill = top - 2.5 - z                    # (the pavilions' upper windows start 0.9 m over the floor)
        wainscot_room(C, x0, y0, x1, y1, z, wains, h=wh,
                      low={sd: min(wh, sill - 0.04) for sd, _ in ([(win, wl)] if win else []) + list(extra_win)} if sill else {})
    kit = {"school": "japanese", "office": "japanese", "service": "japanese"}.get(style, style)
    if z > UF + 1.0:
        kit = "academy_lite" if style != "palace" else "palace"
    C.dress(x0, y0, x1, y1, zc, kit, seed, z=z, skip=((win,) if win else ()), clear=clear, ac=ac)
    if style in ("school", "service") and (x1 - x0) * (y1 - y0) > 60:
        a, b, c, d = C.F.rect(x0, y0, x1, y1)
        drs = DTL._doors_on(C.a, a, b, c, d, z)
        if drs:
            on, px, py, w = drs[0]
            yaw = {"s": 180.0, "n": 0.0, "w": 90.0, "e": -90.0}[on]
            ex, ey = (px, b if on == "s" else d) if on in "sn" else (a if on == "w" else c, py)
            head = max([q["pos"][2] + q["props"]["height"] for q in C.a.sockets if q["type"] == "door"
                        and abs(q["pos"][0] - px) + abs(q["pos"][1] - py) < 0.01 and abs(q["pos"][2] - z) < 0.35] or
                       [q[0][2] + q[3] for q in C.a.openings if abs(q[0][0] - px) + abs(q[0][1] - py) < 0.01
                        and abs(q[0][2] - z) < 0.35])
            C.put_in((a, b, c, d))("exit", (0.36, 0.085, 0.16), ex, ey, min(zc - 0.1, max(z + 2.45, head + 0.14)), yaw,
                                   lambda *p: DTL.exit_sign(C.nc, C.a, *p))
    return zc


def _corridor(C, s, z, doors_w, doors_e, names, up=False, reserve_w=(), reserve_e=(), lvl=None, top=None):
    """Pavilion corridor (x 99 .. 103) of one storey: ceiling, lights, signs, lockers, notice boards ..."""
    cx0, cx1 = EB_CX
    side = "EAST" if s > 0 else "WEST"
    lvl = lvl or (2 if up else 1)
    zc = room_base(C, cx0, -39.5, cx1, 49.5, 40 + s + 5 * lvl, "school", z=z, lights=(1, 15),
                   lw=(1.2, 0.35), light_every=3, ac=False, wains=None, hung=lvl < 3,
                   zc=min(z + 3.3, top - 0.05) if top else None)
    C.rug(100.0, -38.2, 102.0, 48.2, BLUE_T, K.TRIM_GOLD, z=z + 0.005)
    for k, y in enumerate([-35] + list(range(-30, 48, 9))):      # dorm banners hung across the corridor
        cross_banner(C, y, cx0, cx1, 100.2, 101.8, zc, 0.85, ("M_AcademyRed", "M_AcademyYellow", "M_AcademyBlue")[k % 3],
                     "y", (cx0, -39.5, cx1, 49.5), K.TRIM_GOLD)
    def sign_off(st, text):                                  # beside the door frame and its name plate
        return max(1.35 if st == "academy_wood" else 0.85, max(1.0, 0.13 * len(text) + 0.3) / 2 + 0.12 if lvl == 1 else 0.0)
    for y, st in doors_w:
        if (y, "W") in names:
            hang_sign(C, cx0, y - sign_off(st, names[(y, "W")]), z + 2.3, 1, names[(y, "W")])
    for y, st in doors_e:
        if (y, "E") in names:
            hang_sign(C, cx1, y - sign_off(st, names[(y, "E")]), z + 2.3, -1, names[(y, "E")])
    rnd = random.Random(7 + s)
    # notice boards / posters at eye level between the doors, fire hose cabinets, bins and water fountains
    free_w = [y for y in range(-36, 48, 4) if all(abs(y - d) > 1.6 for d, _ in doors_w)
              and not (2.0 < y < 7.4) and not (-21.0 < y < -17.0) and all(not (a - 1.0 < y < b + 1.0)
                                                                          for a, b in reserve_w)]
    free_e = [y for y in range(-34, 48, 4) if all(abs(y - d) > 1.6 for d, _ in doors_e)
              and all(not (a - 1.0 < y < b + 1.0) for a, b in reserve_e)]
    for k, y in enumerate(free_w):
        if k % 3 == 0 and lvl >= 3:
            C.poster(cx0, y, z + 1.6, 90.0, 0.6, 0.85, K.POSTERS[k % 4], "NOTICE", size=0.06)
        elif k % 3 == 0:
            C.bulletin(cx0, y, z + 1.15, 90.0, 1.5, 0.95, None, seed=k + 3 * s)
        elif k % 3 == 1:
            C.poster(cx0, y, z + 1.6, 90.0, 0.6, 0.85, K.POSTERS[k % 4],
                     ("DUEL FAIR!", "STUDY HARD", "BE ON TIME", "CLEAN UP!", "NO RUNNING", "LIBRARY WEEK")[k % 6],
                     size=0.06)
        else:
            C.prop("SM_Int_Frame", cx0, y, z + 1.4, 90.0)
    for k, y in enumerate(free_e):
        if k % 4 == 0:
            C.box(cx1 - 0.18, y - 0.4, z + 0.8, cx1, y + 0.4, z + 1.7, "M_IntFabricRed")      # fire hose cabinet
            C.box(cx1 - 0.19, y - 0.3, z + 1.45, cx1 - 0.18, y + 0.3, z + 1.6, K.TRIM_WHITE, nc=True)
            C.prop("SM_Int_Extinguisher", cx1 - 0.35, y + 0.9, z, -90.0)
        elif k % 4 == 1:
            C.prop("SM_Int_Bench", cx1 - 0.3, y, z, -90.0)
            C.poster(cx1, y, z + 1.55, -90.0, 0.6, 0.85, K.POSTERS[k % 4], "DORM CUP", size=0.06)
        elif k % 4 == 2:
            C.poster(cx1, y, z + 1.55, -90.0, 0.7, 1.0, K.POSTERS[(k + 1) % 4],
                     ("CARD OF THE MONTH", "SCHOOL FESTIVAL", "DORM RANKING", "EXAM WEEK")[k // 4 % 4], size=0.06)
        elif lvl >= 3:
            C.prop("SM_Int_Frame", cx1, y, z + 1.4, -90.0)
        else:
            C.bulletin(cx1, y, z + 1.15, -90.0, 1.2, 0.85, None, seed=31 + k + s)
    for y in (free_w[1::4] if lvl < 3 else ()):               # bins, on the side that is free of lockers and doors
        for dy in (1.2, -1.2):
            if all(not (a - 0.45 < y + dy < b + 0.45) for a, b in reserve_w) and \
                    C.wall_free("-x", cx0, y + dy, 0.4, z, z + 1.0):
                open_bin(C, cx0 + 0.25, y + dy - 0.2, z, 0.17, 0.62, "M_IntSteelBlue")
                open_bin(C, cx0 + 0.25, y + dy + 0.2, z, 0.17, 0.62, "M_IntFabricGreen")
                break
    for y in free_e[3::4]:               # water fountains
        C.box(cx1 - 0.4, y - 0.3, z, cx1, y + 0.3, z + 0.85, K.METAL, mats={"+z": "M_IntSteelBlue"})
        C.nc.cylinder(C.P(cx1 - 0.2, y, z + 0.86), 0.015, 0.06, K.METAL, seg=6)
    for y in (-38.9, 48.9):
        for x in (cx0 + 0.45, cx1 - 0.45):
            C.prop("SM_Int_PottedPlantB", x, y, z, rnd.uniform(0, 90))
    C.prop("SM_Int_WallClock", cx1, -2.0 if not up else -14.8, min(z + 2.6, zc - 0.5), -90.0)
    C.wtext(f"{side} PAVILION  {lvl}F", cx1, -24.0 - 2.4 if not up else -30.0, zc - 0.4, -90.0, 0.22,
            (0.1, 0.2, 0.55))
    return zc


def _end_block_interior(C, s):
    side = "EAST" if s > 0 else "WEST"
    z, h = FLOOR, EB_TOP - FLOOR
    cx0, cx1 = EB_CX
    kw = dict(base=BLUE_T, trim=K.TRIM_WOOD, trim_in=K.TRIM_WOOD)
    opsw = [_door(y, st, y + 39.5) for y, st in EB_DOORS_W]
    opsw += [K.Door(-19.0 + 39.5, 2.4, 2.6, "glass", double=True, trim=K.TRIM_GOLD, trim_in=K.TRIM_GOLD),
             K.Door(4.7 + 39.5, 3.6, 2.7, None, trim=K.TRIM_GOLD, trim_in=K.TRIM_GOLD)]
    C.wall((cx0, -39.5), (cx0, 49.5), z, h, 0.25, IN_WALL, inner=IN_WALL, ops=opsw, **kw)
    C.wall((cx1, 49.5), (cx1, -39.5), z, h, 0.25, IN_WALL, inner=IN_WALL,
           ops=[_door(y, st, 49.5 - y) for y, st in EB_DOORS_E], **kw)
    for (ya, yb) in ((-25.825, -25.575), (-12.425, -12.175), (2.15, 2.4), (7.0, 7.25), (28.0, 28.25)):
        C.box(EB_WX[0], ya, z, EB_WX[1], yb, EB_TOP, IN_WALL)
    for (ya, yb) in ((-8.7, -8.45), (-1.912, -1.662), (11.66, 11.91), (28.63, 28.88)):
        C.box(EB_EX[0], ya, z, EB_EX[1], yb, EB_TOP, IN_WALL)
    # ---------------- corridor (tower to tower)
    gaps_w = [(y + 39.5 - 0.62, y + 39.5 + 0.62) for y, _ in EB_DOORS_W] + [(20.5 - 1.3, 20.5 + 1.3),
                                                                              (44.2 - 1.9, 44.2 + 1.9)]
    C.wainscot((cx0, 49.5), (cx0, -39.5), z, 0.9, BLUE_T,
               gaps=[(89.0 - b, 89.0 - a) for a, b in gaps_w])
    C.wainscot((cx1, -39.5), (cx1, 49.5), z, 0.9, BLUE_T,
               gaps=[(y + 39.5 - 1.02, y + 39.5 + 1.02) for y, _ in EB_DOORS_E])
    names_w = {"W1": "CLASSROOM 1-A" if s > 0 else "CLASSROOM 2-A",
               "W3": "INFIRMARY" if s > 0 else "STUDENT COUNCIL",
               "W5": "STAFF ROOM" if s > 0 else "CAFETERIA",
               "W6": "ALCHEMY LAB" if s > 0 else "DUEL PRACTICE"}
    names_e = {"E1": "LIBRARY" if s > 0 else "HALL OF LEGENDS", "E2": "MUSIC ROOM" if s > 0 else "COMPUTER ROOM",
               "E3": "CLASSROOM 1-B" if s > 0 else "CLASSROOM 2-B",
               "E4": "STUDENT LOUNGE" if s > 0 else "DUEL CLUB"}
    signs = {(-28.0, "W"): names_w["W1"], (-5.0, "W"): names_w["W3"],
             (10.5, "W"): names_w["W5"], (31.6, "W"): names_w["W6"], (-24.0, "E"): names_e["E1"],
             (-4.0, "E"): "STAIRS  2F", (1.6, "E"): names_e["E2"], (14.4, "E"): names_e["E3"],
             (39.0, "E"): names_e["E4"]}
    _corridor(C, s, z, EB_DOORS_W, EB_DOORS_E, signs,
              reserve_w=[(-10.8, -7.2), (16.0, 18.0), (37.9, 39.1), (-33.1, -31.9)],
              reserve_e=[(-17.9, -13.1), (31.4, 34.6), (6.0, 8.0), (43.7, 45.3), (-2.6, -1.4)])
    C.lockers(cx0 + 0.24, -9.0, 90.0, 9)
    C.lockers(cx1 - 0.24, -15.5, -90.0, 12)
    C.lockers(cx1 - 0.24, 33.0, -90.0, 8)
    C.bulletin(cx0, 17.0, z + 1.1, 90.0, 2.0, 1.0, "STUDENT COUNCIL NEWS", seed=11 + s)
    C.bulletin(cx1, 7.0, z + 1.1, -90.0, 2.0, 1.0, "EXAM SCHEDULE", seed=13 + s)
    C.bulletin(cx1, 44.5, z + 1.1, -90.0, 1.6, 1.0, "DUEL RANKINGS", seed=17 + s)
    C.poster(cx0, 38.5, z + 1.6, 90.0, 0.9, 1.2, "M_IntPoster3", "SPRING FESTIVAL", (0.3, 0.1, 0.0), 0.08)
    C.poster(cx0, -32.5, z + 1.6, 90.0, 0.9, 1.2, "M_IntPoster4", "DUEL CLUB", size=0.1)
    for y, d in ((-30.0, "ra"), (5.0, "slifer"), (36.0, "obelisk")):
        C.npc(101.0, y, 0.0, d, 6.0)
    C.cam(f"pav{side[0]}_corridor", (101.0, -38.8, z + 1.75), (101.0, 20.0, z + 1.2), 18)
    for y, n in ((-28.0, "W1"), (-5.0, "W3"), (10.5, "W5"), (31.6, "W6")):
        _plate_door(C, cx0, y, 90.0, names_w[n])
    for y, n in ((-24.0, "E1"), (1.6, "E2"), (14.4, "E3"), (39.0, "E4")):
        _plate_door(C, cx1, y, -90.0, names_e[n], z=z + 2.75 if n in ("E1", "E4") else z + 2.55)
    _plate_door(C, cx0, -19.0, 90.0, "ENTRANCE", z=z + 2.95)
    _plate_door(C, cx0, 4.7, 90.0, f"{side} WING", z=z + 3.03)
    # ---------------- rooms
    W, E = EB_W, EB_E
    cyw = (W["W1"][0] + W["W1"][1]) / 2
    Cw1 = C.sub((EB_WX[0] + EB_WX[1]) / 2, cyw, 180.0)
    room_classroom(Cw1, EB_WX[1] - EB_WX[0], W["W1"][1] - W["W1"][0], names_w["W1"],
                   f"pav{side[0]}_classroom_a", s, wl=[cyw - y for y in wins(EB_WIN_W, *W["W1"])],
                   end_win=(EB_WX[0] + EB_WX[1]) / 2 - 91.0)
    cye = (E["E3"][0] + E["E3"][1]) / 2
    Ce3 = C.sub((EB_EX[0] + EB_EX[1]) / 2, cye, 0.0)
    room_classroom(Ce3, EB_EX[1] - EB_EX[0], E["E3"][1] - E["E3"][0], names_e["E3"],
                   f"pav{side[0]}_classroom_b", -s, wl=[y - cye for y in wins(EB_WIN_E, *E["E3"])])
    room_genkan(C, side)
    room_link(C, side)
    room_stairhall(C, side, s)
    if s > 0:
        room_infirmary(C)
        room_staff(C)
        room_alchemy(C)
        room_library(C)
        room_music(C)
        room_lounge(C, "STUDENT LOUNGE", "pavE_lounge")
    else:
        room_council(C)
        room_cafeteria(C)
        room_practice(C)
        room_legends(C)
        room_computers(C)
        room_lounge(C, "DUEL CLUB", "pavW_club")
    _end_block_upper(C, s)


def room_classroom(C, w, d, name, cam, seed, wl=(), end_win=None, z=FLOOR, lines=None, doors=(-1, 1)):
    """Ordinary classroom in a frame centred on the room: blackboard on local -y, windows on +x (centres wl along
    local y), corridor doors on -x near the front and the back. end_win: x of a window in the back wall."""
    hw, hd = w / 2, d / 2
    rnd = random.Random(seed * 7 + int(d * 10))
    up = z > 4.0
    C.floor(-hw, -hd, hw, hd, "M_IntWoodFloor", z=z, planks=True, along="y")
    zc = room_base(C, -hw, -hd, hw, hd, seed + 50, "japanese", win="+x", wl=wl, z=z, lights=(2, 3),
                   extra_win=[("+y", [end_win])] if end_win is not None else (),
                   clear=[(-hw, hd - 0.5, hw, hd), (-2.6, -hd, 2.6, -hd + 0.2)])
    # teacher's platform, blackboard (+ class motto and clock above it), teacher's desk, lectern, TV
    C.box(-2.8, -hd, z, 2.8, -hd + 1.3, z + 0.18, "M_IntWood", mats={"+z": "M_IntWoodFloor"})
    lines = lines or [name, "Card effects resolve LAST IN, FIRST OUT", "Chain Link 1 -> 2 -> 3 ... resolve 3 -> 2 -> 1",
                      "Quiz on Friday!"]
    bw = min(5.0, w - 3.4)
    C.blackboard(0.0, -hd, z + 0.9, 180.0, bw, 1.2, lines, size=0.12)
    C.poster(0.0, -hd, z + 2.55, 180.0, 1.6, 0.36, K.TRIM_WHITE, ("DUEL WITH HONOR", "NEVER GIVE UP",
             "FRIENDSHIP & SKILL", "KNOW YOUR DECK")[seed % 4 if seed > 0 else 1], (0.7, 0.1, 0.1), 0.1)
    C.prop("SM_Int_WallClock", bw / 2 + 0.6, -hd, z + 2.5, 180.0)
    C.prop("SM_Int_OfficeDesk", 0.0, -hd + 0.75, z + 0.18, 0.0)
    on_top(C, 0.0, -hd + 0.75, z + 0.18 + 0.788, 0.0, 1.6, 0.7, "teacher", seed)
    C.box(hw - 1.1, -hd + 0.05, z + 2.0, hw - 0.3, -hd + 0.6, z + 2.04, K.METAL)                 # TV bracket
    C.prop("SM_Int_TV", hw - 0.7, -hd + 0.35, z + 2.04, 200.0)
    # chalk cupboard in the front corner: on the window side where the front door opens into the other corner
    cx = -hw + 0.1 if C.wall_free("-x", -hw, -hd + 0.25, 0.3, z, z + 2.0, 0.15) else hw - 1.2
    C.box(cx, -hd, z, cx + 1.1, -hd + 0.45, z + 0.9, "M_IntWood", mats={"+z": K.TRIM_WHITE})
    C.prop("SM_Int_VaseB", cx + 0.3, -hd + 0.22, z + 0.9, 0.0)
    C.dt("book_stack", cx + 0.75, -hd + 0.22, z + 0.9, 180.0, 4, seed)
    # student desks
    # 1.36 m column pitch: 0.8 m aisles between the 0.56 m desks, so a person reaches every seat
    cols = 6 if w > 9.0 else 5
    xs = [-(cols - 1) * DESK_PITCH / 2 + i * DESK_PITCH + 0.15 for i in range(cols)]
    nrow = max(3, min(8, int((d - 6.0) / 1.25) + 1))
    for j in range(nrow):
        y = -hd + 3.0 + j * 1.25
        for i, x in enumerate(xs):
            school_desk(C, x, y, seed * 100 + j * 10 + i, z=z)
    # long rooms: a class corner behind the desks (group table, reading shelf, class aquarium)
    yb = -hd + 3.0 + nrow * 1.25 + 0.6
    if hd - 0.5 - yb > 2.2:
        yc = (yb + hd - 0.5) / 2
        dining(C, -1.6, yc, 0.0, chairs=6, length=1.4, z=z)
        with C.at(-1.6, yc, z + 0.74, 0.0):
            C.mb.box((0, 0, 0.002), (1.9, 1.1, 0.004), "M_IntFabricWhite")
        C.dt("paper_stack", -2.0, yc, z + 0.744, 0.0, 5, seed)
        C.dt("book_stack", -1.0, yc + 0.1, z + 0.744, 0.0, 3, seed)
        C.dt("card_spread", -1.6, yc - 0.2, z + 0.744, 0.0, 5, seed)
        C.box(1.2, hd - 0.85, z, 2.4, hd - 0.45, z + 0.8, "M_IntWood")
        C.box(1.25, hd - 0.82, z + 0.8, 2.35, hd - 0.48, z + 1.25, "M_IntGlassClear")             # aquarium
        C.box(1.27, hd - 0.8, z + 0.81, 2.33, hd - 0.5, z + 1.15, "M_IntWater", nc=True)
        C.prop("SM_Int_PottedPlantB", 0.3, hd - 0.85, z, 0.0)
    # back of the room: cubbies, bulletin board, cleaning corner; window side: low cupboards
    C.prop("SM_Int_Broom", -hw + 0.45, hd - 0.3, z, 0.0)
    C.prop("SM_Int_Bucket", -hw + 0.85, hd - 0.3, z, 0.0)
    ca, cb = -hw + 1.3, hw - 0.3
    if end_win is not None:
        ca, cb = max(((ca, end_win - 1.1), (end_win + 1.1, cb)), key=lambda r: r[1] - r[0])
    wall_unit(C, "+y", hd, ca, cb, "cubby", z=z, seed=seed)
    C.bulletin(-0.3, hd, z + 1.9, 0.0, 3.4, 0.9, "CLASS NEWS", seed=21 + seed)
    wall_unit(C, "+x", hw, -hd + 2.0, hd - 1.5, "cabinet", z=z, seed=seed + 3, h=0.8)
    # door wall: timetable, posters, coat hooks
    C.poster(-hw, 0.0, z + 1.55, 90.0, 0.8, 0.6, "M_IntPaper", "TIMETABLE", (0.1, 0.1, 0.3), 0.06)
    C.poster(-hw, hd * 0.5, z + 1.6, 90.0, 0.6, 0.85, K.POSTERS[seed % 4], "RULES", size=0.08)
    C.dt("calendar", -hw, -hd * 0.45, z + 1.55, 90.0, seed)
    # (upstairs in the open strip before the first row: the gaps between the chairs are too narrow to walk up to)
    C.npc(xs[1], -hd + (2.1 if up else 3.0 + 0.4), 0.0, "slifer", 0.3, z=z)
    # (third row, at the desk by the door-wall aisle: the aisles between the desks are 0.5 m, and at xs[3] the
    # student sat out of talking reach of anywhere the player can walk)
    C.npc(xs[0], -hd + 3.0 + 1.2 * 2 + 0.4, 0.0, "ra", 0.3, z=z)
    C.npc(1.4, -hd + 1.0, 180.0, "white", 1.0, z=z + 0.18)
    C.cam(cam, (hw - 0.7, hd - 0.9, z + 1.7), (-0.8, -hd, z + 1.1), 17)


def stair_rail(C, xa, ya, za, xb, yb, zb, h=0.95, mat=K.TRIM_WOOD, step=0.28):
    """Handrail with balusters from (xa, ya, za) to (xb, yb, zb) (local; z = walking surface)."""
    L = math.hypot(xb - xa, yb - ya)
    n = max(2, int(L / step))
    for k in range(n + 1):
        t = k / n
        x, y, zz = xa + (xb - xa) * t, ya + (yb - ya) * t, za + (zb - za) * t
        w = 0.05 if k in (0, n) else 0.024
        C.box(x - w / 2, y - w / 2, zz, x + w / 2, y + w / 2, zz + h, mat)
    C.mb.beam(C.P(xa, ya, za + h), C.P(xb, yb, zb + h), 0.06, 0.05, mat)


def _shoe_rack(C, x0, x1, y, face, h=1.8, d=0.4):
    """Getabako (shoe lockers) along local x; back on y, cubbies facing +y (face=1) or -y (face=-1)."""
    ya, yb = sorted((y, y + face * d))
    yf = y + face * d
    C.box(x0, ya, FLOOR, x1, yb, FLOOR + h, "M_IntWood")
    n = int((x1 - x0) / 0.32)
    rnd = random.Random(int(x0 * 10 + y))
    for i in range(1, n):
        x = x0 + (x1 - x0) * i / n
        C.box(x - 0.01, min(yf, yf + face * 0.01), FLOOR + 0.1, x + 0.01, max(yf, yf + face * 0.01), FLOOR + h - 0.05,
              "M_IntWoodDark", nc=True)
    for k in range(1, 6):
        zz = FLOOR + 0.1 + (h - 0.15) * k / 6
        C.box(x0, min(yf, yf + face * 0.012), zz - 0.012, x1, max(yf, yf + face * 0.012), zz + 0.012,
              "M_IntWoodDark", nc=True)
    for i in range(n):          # indoor shoes in about half of the cubbies
        for k in range(6):
            if rnd.random() < 0.45:
                x = x0 + (x1 - x0) * (i + 0.5) / n
                zz = FLOOR + 0.12 + (h - 0.15) * k / 6
                c = rnd.choice(("M_IntFabricWhite", "M_IntFabricWhite", "M_IntFabricRed", "M_IntFabricBlue"))
                for sx in (-0.05, 0.05):
                    C.box(x + sx - 0.04, min(yf, yf - face * 0.26), zz, x + sx + 0.04, max(yf, yf - face * 0.26),
                          zz + 0.08, c, nc=True)


def room_genkan(C, side):
    x0, x1 = EB_WX
    y0, y1 = EB_W["W2"]
    z = FLOOR
    C.floor(x0, y0, x1, y1, K.TILE)
    room_base(C, x0, y0, x1, y1, 61, "school", win="-x", wl=wins(EB_WIN_W, y0, y1), lights=(2, 2),
              clear=[(x0, y0, x1, y0 + 0.5), (x0, y1 - 0.5, x1, y1)])
    C.rug(90.0, -20.6, 92.2, -17.4, "M_IntWoodDark")
    for k in range(10):         # sunoko duck-board
        C.box(90.15 + k * 0.2, -20.4, z + 0.02, 90.28 + k * 0.2, -17.6, z + 0.06, "M_IntWood", nc=True)
    _shoe_rack(C, 90.6, 97.6, y0, 1)
    _shoe_rack(C, 90.6, 97.6, y1, -1)
    # second, free-standing double rack in the middle of the hall
    for f in (1, -1):
        _shoe_rack(C, 93.4, 97.4, -19.0 - f * 0.01, -f, h=1.5)
    for y in (-22.9, -15.1):
        C.prop("SM_Int_Bench", 92.0, y, z, 0.0 if y > -19 else 180.0)
    C.prop("SM_Int_Bucket", 89.1, -23.2, z, 0.0)
    for k in range(3):          # umbrella stand
        open_bin(C, 89.2 + k * 0.32, -15.3, z, 0.14, 0.55, ("M_IntSteelBlue", "M_IntFabricRed", K.METAL)[k],
                 seg=10)
        C.nc.cylinder(C.P(89.2 + k * 0.32, -15.3, z + 0.3), 0.02, 0.6, "M_IntFabricNavy", seg=6)
    C.prop("SM_Int_PottedPlantB", 89.0, -13.0, z, 0.0)
    C.prop("SM_Int_PottedPlantB", 98.2, -25.0, z, 0.0)
    C.prop("SM_Int_WetFloor", 91.4, -20.8, z, 60.0)
    C.prop("SM_Int_Extinguisher", 98.45, -14.5, z, -90.0)
    C.plate(94.1, y1, z + 2.35, 0.0, "PLEASE CHANGE INTO YOUR INDOOR SHOES!", w=3.6, h=0.24)
    C.bulletin(94.1, y0, z + 2.1, 180.0, 2.4, 0.9, "LOST & FOUND", seed=31)
    # floor guide board by the corridor door
    C.box(98.7, -24.6, z + 1.0, 98.75, -22.0, z + 2.4, K.TRIM_WHITE, nc=True)
    for k, (a, b, c) in enumerate(((-24.4, -23.6, "M_IntPoster1"), (-23.5, -22.9, "M_IntPoster2"),
                                   (-22.8, -22.2, "M_IntPoster3"))):
        for j in range(3):
            C.box(98.68, a, z + 1.1 + j * 0.42, 98.7, b, z + 1.42 + j * 0.42, (c, "M_IntPoster4", K.TRIM_GOLD)[j % 3],
                  nc=True)
    C.wtext("FLOOR GUIDE", 98.75, -23.3, z + 2.33, -90.0, 0.1, (0.1, 0.2, 0.55), out=0.06)
    C.wtext(f"DUEL ACADEMY - {side} PAVILION", 98.75, -19.0, z + 2.85, -90.0, 0.22, (0.1, 0.2, 0.55))
    C.prop("SM_Int_WallClock", 96.2, y0, z + 2.6, 180.0)
    for x in (91.5, 96.0):
        C.pendant(x, -19.0, CZ, "lamp")
    C.npc(93.0, -18.0, 90.0, "ra", 2.0)
    zone_dress(C, x0, y0, x1, y1, z, CZ, 16, rug=False, plants=0, frames=0, banners=2)
    C.rug(92.4, -22.2, 98.4, -15.8, "M_IntFabricNavy", "M_IntFabricRed", z=z + 0.006)
    C.cam(f"pav{side[0]}_entrance", (98.3, -13.0, z + 1.75), (88.5, -21.0, z + 1.4), 17)


def room_link(C, side):
    """Short gallery between the end pavilion corridor and the wing corridor."""
    y0, y1 = EB_W["W4"]
    z = FLOOR
    room_base(C, EB_WX[0], y0, EB_WX[1], y1, 63, "school", lights=(2, 1), ac=False, wains=None)
    C.rug(89.8, 3.9, 98.4, 5.5, BLUE_T, K.TRIM_GOLD)
    C.wainscot((EB_WX[0], y0), (EB_WX[1], y0), z, 0.9, BLUE_T)
    C.wainscot((EB_WX[1], y1), (EB_WX[0], y1), z, 0.9, BLUE_T)
    for x in (91.0, 96.0):
        C.prop("SM_Int_Painting", x, y1, z + 1.5, 0.0)
        C.prop("SM_Int_Frame", x, y0, z + 1.6, 180.0)
    for x in (93.5,):
        C.prop("SM_Int_Bench", x, y1 - 0.3, z, 180.0)
        _vitrine(C, x, y0 + 0.45, 1.6, 0.6, "trophy")


def room_stairhall(C, side, s):
    """Dog-leg stair (2 x 13 risers of 0.177 m, 0.28 m treads) from the pavilion corridor to the upper storey."""
    x0, x1 = EB_EX
    y0, y1 = EB_E["ES"]
    z = FLOOR
    C.floor(x0, y0, x1, y1, K.TILE)
    xa, xb = 104.8, 108.44
    zm = (z + UF) / 2
    C.stairs(xa, -7.75, z, zm, "+x", 1.3, K.MARBLEFLOOR, riser=K.TRIM_WHITE)
    C.box(xb, y0, z, 109.8, -5.5, zm, BLUE_T, mats={"+z": K.MARBLEFLOOR})             # half landing
    C.stairs(xb, -6.2, zm, UF, "-x", 1.3, K.MARBLEFLOOR, riser=K.TRIM_WHITE)
    C.box(xa, -7.1, z, xb, -6.85, EB_TOP, IN_WALL, mats={"+y": BLUE_T})                # spine wall
    # under the upper flight: a notice board on the spine wall and a shoe / umbrella cupboard
    C.bulletin(107.25, -6.85, z + 1.0, 180.0, 2.2, 1.0, "CLUB RECRUITING", seed=97 + s)
    C.box(104.9, -6.85, z, 106.0, -6.4, z + 0.9, "M_IntWood", mats={"+z": K.TRIM_WHITE})
    C.prop("SM_Int_PottedPlant", 105.2, -6.62, z + 0.9, 0.0)
    C.dt("book_stack", 105.7, -6.62, z + 0.9, 0.0, 3, 5)
    stair_rail(C, xb, -5.6, zm, xa, -5.6, UF)
    stair_rail(C, xb, -5.53, zm, 109.8, -5.53, zm)
    stair_rail(C, 109.77, -5.53, zm, 109.77, y0 + 0.04, zm)
    C.mb.beam(C.P(xa, y0 + 0.1, z + 0.9), C.P(xb, y0 + 0.1, zm + 0.9), 0.05, 0.05, K.TRIM_WOOD)
    # landing + the space east of the stair: vending corner by the windows
    room_base(C, x0, y0, x1, y1, 64, "school", win="+x", wl=wins(EB_WIN_E, y0, y1, 0.3), zc=EB_TOP, ceil=False,
              recess=(), lights=(0, 0), grid=None, clear=[(x0, y0, 109.8, y1)], wains=None)
    C.pendant(111.6, -5.7, EB_TOP, "lamp")
    C.pendant(104.0, -4.2, EB_TOP, "lamp")
    for k in range(2):
        C.prop("SM_VendingMachine", 110.6 + k * 1.1, y1 - 0.45, z, 0.0)
    C.prop("SM_Int_Bench", 112.9, -6.6, z, -90.0)
    C.prop("SM_Int_PottedPlantB", 113.0, y0 + 0.45, z, 0.0)
    open_bin(C, 110.3, y0 + 0.3, z, 0.17, 0.62, "M_IntSteelBlue")
    C.wtext("2F  CLASSROOMS  /  WING GALLERY  ^", 103.27, -6.2, z + 2.6, 90.0, 0.11, (0.1, 0.2, 0.55))
    C.wainscot((x0, y1), (x0, y0), z, 1.0, BLUE_T, gaps=[(y1 + 4.0 - 0.62, y1 + 4.0 + 0.62)])
    C.wainscot((x1, y1), (x0, y1), z, 1.0, BLUE_T)
    C.wainscot((x0, y0), (x1, y0), z, 1.0, BLUE_T)
    for k, x in enumerate((105.2, 106.6, 108.0)):
        C.poster(x, y1, z + 1.6, 0.0, 0.6, 0.85, K.POSTERS[(k + 2) % 4], ("TRACK MEET", "DUEL CAMP", "ART CLUB")[k],
                 size=0.06)
    C.prop("SM_Int_Frame", 111.6, y0, z + 1.6, 180.0)
    C.prop("SM_Int_Painting", 107.0, y0, zm + 1.4, 180.0)
    C.prop("SM_Int_Extinguisher", x0 + 0.35, -2.4, z, 90.0)       # (clear of the opened door)
    C.cam(f"pav{side[0]}_stairs", (x0 + 0.5, y1 - 0.35, z + 1.7), (109.0, y0, z + 2.6), 16)


SHELF_LV = {"SM_Int_Bookshelf": ((0.392, 0.672, 0.96, 1.277, 1.663), 1.16, 0.5, 0.26),
            "SM_Int_SteelShelves": ((0.134, 0.64, 1.146, 1.652), 1.0, 0.45, 0.45),
            "SM_Int_MetalRack": ((0.43, 0.92, 1.41), 0.85, 0.5, 0.45)}


def shelf_books(C, x, y, yaw, levels, width, depth, seed=0, fill=0.65, max_h=0.26, z=FLOOR, kind="books",
                back=True):
    """Contents of a shelving unit (local centre x, y; back at local +Y of yaw): books (back / bottom faces
    skipped - they are never seen), or for kind='store' archive boxes and binders. The racks these stand in are
    open behind, as are units called with back=False: there the back faces are drawn."""
    hidden = ("+y", "-z") if back and kind != "store" else ("-z",)
    rnd = random.Random(seed)
    with C.at(x, y, z, yaw):
        for n_, zl in enumerate(levels):
            # (the boards are up to 0.06 m thick)
            mh = min(max_h, levels[n_ + 1] - zl - 0.066) if n_ + 1 < len(levels) else max_h
            u = -width / 2 + 0.02
            while u < width / 2 - 0.06:
                r = rnd.random()
                if r > fill:
                    u += rnd.uniform(0.08, 0.2)
                    continue
                if kind == "store" or r < 0.08:
                    bw = rnd.uniform(0.28, 0.4)
                    if u + bw > width / 2:
                        break
                    bh = min(mh, rnd.uniform(0.2, 0.3))
                    C.nc.box((u + bw / 2, 0.0, zl + bh / 2), (bw, depth * 0.8, bh),
                             rnd.choice(("M_ShopShelf", "M_IntPaper", "M_IntWood", "M_IntSteelBlue")), skip=hidden)
                    u += bw + 0.02
                    continue
                bw = rnd.uniform(0.045, 0.09)
                bh = min(mh, rnd.uniform(0.18, 0.29))
                C.nc.box((u + bw / 2, -depth * 0.1, zl + bh / 2), (bw, depth * 0.7, bh), rnd.choice(DTL.BOOKS),
                         skip=hidden)
                u += bw + 0.004


def open_bin(C, x, y, z, r, h, mat, seg=12, t=0.012):
    """Open bin / umbrella stand: outside, rim, inside and bottom."""
    P = C.P(x, y, z)
    C.nc.cylinder(P, r, h, mat, seg=seg, cap_top=False)
    C.nc.lathe([(r, h), (r - t, h)], mat, seg=seg, cap_top=False, cap_bottom=False, center=P, smooth=False)
    C.nc.lathe([(r - t, h), (r - t, 0.02)], mat, seg=seg, cap_bottom=False, center=P)


def shelf_prop(C, name, x, y, yaw, seed=0, z=FLOOR, fill=0.65, kind="books", back=True):
    """Catalog shelving unit with its contents."""
    C.prop(name, x, y, z, yaw)
    lv, w, d, mh = SHELF_LV[name]
    shelf_books(C, x, y, yaw, lv, w, d, seed, fill, mh, z, kind, back)


def room_infirmary(C):
    x0, x1 = EB_WX
    y0, y1 = EB_W["W3"]
    z = FLOOR
    C.floor(x0, y0, x1, y1, "M_IntLinoleum")
    room_base(C, x0, y0, x1, y1, 71, "school", win="-x", wl=wins(EB_WIN_W, y0, y1), lights=(2, 2),
              clear=[(x0, y1 - 2.4, x1, y1), (x0, y0, 93.0, y0 + 0.7)], wains=None)
    C.wainscot((x1, y0), (x1, y1), z, 1.0, "M_IntPlasterMint", K.TRIM_WHITE, gaps=[(-5.0 - y0 - 0.62, -5.0 - y0 + 0.62)])
    C.wainscot((x1, y1), (x0, y1), z, 1.0, "M_IntPlasterMint", K.TRIM_WHITE)
    # three beds with curtain rails
    for k, x in enumerate((90.0, 92.7, 95.4)):
        C.kit(K.single_bed, x, y1 - 1.1, -90.0, blanket="M_IntFabricWhite" if k != 1 else "M_IntFabricBlue",
              frame=K.METAL)
        C.prop("SM_Int_NightstandB", x + 0.85, y1 - 0.35, z, 0.0)
        C.dt("mug", x + 0.8, y1 - 0.4, z + 0.62, k)
    for x in (91.35, 94.05, 96.75):     # curtain dividers on ceiling rails
        C.box(x - 0.015, y1 - 2.3, z + 0.3, x + 0.015, y1, z + 2.4, "M_IntFabricWhite", nc=True)
        C.box(x - 0.02, y1 - 2.35, z + 2.4, x + 0.02, y1, z + 2.45, K.METAL, nc=True)
        C.box(x - 0.01, y1 - 2.33, z + 2.45, x + 0.01, y1 - 2.31, CZ, K.METAL, nc=True)
    C.box(96.75, y1 - 2.35, z + 2.4, 98.0, y1 - 2.3, z + 2.45, K.METAL, nc=True)
    C.box(96.8, y1 - 2.33, z + 0.3, 97.9, y1 - 2.31, z + 2.4, "M_IntFabricWhite", nc=True)
    # nurse's desk, cabinets, sink, screen, medicine cabinet, scale + height rod
    C.prop("SM_Int_OfficeDesk", 96.7, -10.0, z, 90.0)
    C.prop("SM_Int_OfficeChair", 97.75, -10.0, z, -90.0)
    on_top(C, 96.7, -10.0, z + 0.788, 90.0, 1.6, 0.7, "office", 5)
    for x in (91.4, 92.6):
        C.prop("SM_Int_Cabinet", x, y0 + 0.32, z, 180.0)
    with C.at(92.0, y0 + 0.32, z + 1.182, 180.0):
        C.mb.box((0, 0, 0.002), (2.2, 0.45, 0.004), "M_IntFabricWhite")
    C.dt("shelf_fill", 92.0, y0 + 0.32, [z + 1.186], 180.0, 2.2, 0.5, "kitchen", 3)
    C.box(89.1, y0, z, 90.6, y0 + 0.6, z + 0.9, K.TRIM_WHITE, mats={"+z": K.METAL})
    C.box(89.4, y0 + 0.1, z + 0.86, 90.3, y0 + 0.5, z + 0.92, "M_IntSteelBlue", nc=True)
    C.nc.cylinder(C.P(89.85, y0 + 0.08, z + 0.9), 0.015, 0.25, K.METAL, seg=6)
    C.prop("SM_Int_Mirror", 89.85, y0, z + 1.25, 180.0)
    C.prop("SM_Int_Vitrine", 95.0, y0 + 0.36, z, 180.0)
    C.box(96.6, y0 + 0.1, z, 97.4, y0 + 0.6, z + 0.08, K.TRIM_WHITE)                       # scale
    C.box(98.6, y0 + 0.3, z, 98.66, y0 + 0.36, z + 2.1, K.METAL, nc=True)                     # height rod
    C.box(98.4, y0 + 0.26, z + 1.62, 98.66, y0 + 0.4, z + 1.65, K.METAL, nc=True)
    C.prop("SM_Int_FoldingScreen", 93.6, -6.3, z, 90.0)
    C.prop("SM_Int_Ottoman", 91.4, -8.0, z, 0.0)
    C.prop("SM_Int_DayBed", 90.0, -4.3, z, 90.0)
    C.prop("SM_Int_PottedPlantB", 98.2, y1 - 0.5, z, 0.0)
    shelf_prop(C, "SM_Int_MetalRack", x1 - 0.32, -1.6, -90.0, 7, kind="store")
    C.dt("coat_hooks", x1, -7.2, z + 1.75, -90.0, 3, "white", 2, 4)
    C.poster(x1, -8.8, z + 1.6, -90.0, 0.8, 1.1, K.TRIM_WHITE, "E  F P  T O Z", (0.1, 0.1, 0.1), 0.08)
    C.poster(x1, 0.8, z + 1.6, -90.0, 0.8, 1.1, "M_IntPoster2", "WASH YOUR HANDS!", size=0.07)
    C.poster(93.5, y0, z + 2.1, 180.0, 1.3, 0.8, "M_IntPoster1", "GET WELL SOON, DUELISTS!", size=0.07)
    C.npc(96.0, -9.6, 0.0, "white", 1.5)
    C.cam("pavE_infirmary", (98.2, -11.6, z + 1.8), (90.0, 1.2, z + 0.8), 17)


def room_staff(C):
    x0, x1 = EB_WX
    y0, y1 = EB_W["W5"]
    z = FLOOR
    C.floor(x0, y0, x1, y1, "M_IntCarpetBlue")
    room_base(C, x0, y0, x1, y1, 72, "office", lights=(2, 4), clear=[(x0, y0, x0 + 0.7, y1)])
    for i, yc in enumerate((12.4, 21.0)):
        for k in range(3):
            y = yc + (k - 1) * 2.05
            for (xd, yaw, xc) in ((93.0, -90.0, 92.0), (94.4, 90.0, 95.4)):
                C.prop("SM_Int_OfficeDesk", xd, y, z, yaw)
                C.prop("SM_Int_OfficeChair", xc, y + 0.2 * (k - 1), z, -yaw + (8 if k % 2 else -6))
                on_top(C, xd, y, z + 0.788, yaw, 1.7, 0.7, "office", i * 10 + k * 2 + (yaw > 0))
        C.box(93.45, yc - 3.1, z + 0.79, 93.95, yc + 3.1, z + 1.12, K.TRIM_WHITE)        # low partition
    for k in range(6):
        shelf_prop(C, "SM_Int_Bookshelf", x0 + 0.31, 8.2 + k * 1.4, 90.0, 40 + k, fill=0.7)
    for k in range(9):
        C.prop("SM_Int_Cabinet", x0 + 0.33, 16.8 + k * 1.22, z, 90.0)
        with C.at(x0 + 0.33, 16.8 + k * 1.22, z + 1.182, 90.0):
            C.mb.box((0, 0, 0.002), (1.0, 0.4, 0.004), "M_IntFabricWhite")
        if k % 2 == 0:
            C.dt("paper_stack", x0 + 0.33, 16.8 + k * 1.22, z + 1.186, 90.0, 6, k)
        else:
            C.prop("SM_Int_Binder", x0 + 0.33, 16.8 + k * 1.22, z + 1.186, 90.0 + k * 9)
    # schedule board, tea corner, copier, pigeonholes, coat rack
    C.box(90.6, y1 - 0.06, z + 1.0, 96.4, y1, z + 2.3, K.TRIM_WHITE, nc=True)
    C.box(90.5, y1 - 0.05, z + 0.97, 96.5, y1 - 0.01, z + 2.33, K.METAL, nc=True)
    for i, t in enumerate(("STAFF SCHEDULE", "Mon: Duel Theory / Alchemy", "Tue: Card History / P.E.",
                           "Wed: School-wide duel tournament!", "Thu: Field trip - volcano (be careful)")):
        C.wtext(t, 93.5, y1 - 0.06, z + 2.1 - i * 0.24, 0.0, 0.11 if i else 0.16, (0.1, 0.15, 0.4))
    C.box(97.0, y1 - 0.6, z, 98.7, y1 - 0.01, z + 0.9, "M_IntWood", mats={"+z": K.TRIM_WHITE})
    C.prop("SM_Int_Kettle", 97.4, y1 - 0.3, z + 0.9, 0.0)
    C.prop("SM_Int_TeaSet", 98.15, y1 - 0.3, z + 0.9, 0.0)
    C.box(97.6, 16.8, z, 98.6, 17.8, z + 1.15, K.TRIM_WHITE, mats={"+z": "M_IntSteelBlue"})    # copier
    C.dt("paper_stack", 98.1, 17.3, z + 1.15, 0.0, 8, 3)
    wall_unit(C, "-y", y0, 89.4, 93.0, "cubby", seed=9, h=1.5)                                 # pigeonholes
    wall_unit(C, "-y", y0, 94.6, 98.4, "cabinet", seed=10)
    C.prop("SM_Int_WallClock", 93.6, y0, z + 2.75, 180.0)
    C.dt("calendar", 96.5, y0, z + 1.55, 180.0, 4)
    C.dt("coat_hooks", x1, 13.6, z + 1.75, -90.0, 5, "white", 3, 2)
    C.clutter(x0 + 0.7, y0, x1, y1, "office", 4, 12, clear=[(x0, y1 - 0.7, x1, y1), (97.4, 16.6, x1, 18.0)])
    zone_dress(C, x0, y0, x1, y1, z, CZ, 13, rug=True, plants=0, frames=0, banners=2)
    for y in (12.4, 21.0):          # department signs hung over the desk islands
        C.box(93.0, y - 0.9, CZ - 0.6, 94.4, y + 0.9, CZ - 0.35, BLUE_T, nc=True)
        for dy in (-0.6, 0.6):
            C.box(93.7, y + dy - 0.01, CZ - 0.35, 93.72, y + dy + 0.01, CZ, K.METAL, nc=True)
    C.npc(92.1, 12.4, 90.0, "white", 0.5)
    C.npc(95.3, 21.0, -90.0, "white", 0.5)
    for y in (19.2, 21.0, 22.8):
        C.prop("SM_Int_Frame", x1, y, z + 1.75, -90.0)
    wall_unit(C, "+x", x1, 18.3, 23.9, "cabinet", seed=14)
    for y in (15.4, 18.0):
        C.pendant(93.7, y, CZ, "lamp")
    for x in (90.4, 92.0):
        C.prop("SM_Int_Frame", x, y0, z + 2.0, 180.0)
    for y in (17.4, 19.8, 22.2, 24.6):
        C.prop("SM_Int_Frame", x0, y, z + 1.9, 90.0)
    C.cam("pavE_staff_room", (98.1, 26.4, z + 1.7), (90.5, 9.0, z + 0.9), 17)


def _flask(C, x, y, z, mat="M_IntFlaskGlow"):
    C.nc.lathe([(0.06, 0.0), (0.06, 0.06), (0.02, 0.14), (0.02, 0.2)], "M_IntGlassClear", seg=8,
               center=C.P(x, y, z))
    C.nc.cylinder(C.P(x, y, z + 0.005), 0.052, 0.05, mat, seg=8)


def room_alchemy(C):
    x0, x1 = EB_WX
    y0, y1 = EB_W["W6"]
    z = FLOOR
    C.floor(x0, y0, x1, y1, "M_IntTileBlue")
    room_base(C, x0, y0, x1, y1, 73, "school", win="-x", wl=wins(EB_WIN_W, y0, y1), lights=(2, 3),
              extra_win=[("+y", [91.0])], clear=[(92.6, y1 - 0.4, 98.0, y1), (x1 - 0.5, 33.8, x1, 44.0)])
    rnd = random.Random(73)
    for yc in (33.4, 37.6, 41.8):
        C.box(91.2, yc - 0.55, z, 96.2, yc + 0.55, z + 0.9, "M_IntWood", mats={"+z": "M_IntBlack"})
        C.box(91.25, yc - 0.12, z + 0.9, 91.75, yc + 0.12, z + 0.93, "M_IntSteelBlue", nc=True)     # sink
        C.nc.cylinder(C.P(91.4, yc, z + 0.9), 0.012, 0.3, K.METAL, seg=6)
        C.box(93.3, yc - 0.03, z + 0.9, 94.1, yc + 0.03, z + 1.35, K.METAL, nc=True)            # reagent rack
        C.box(93.25, yc - 0.1, z + 1.33, 94.15, yc + 0.1, z + 1.35, K.METAL, nc=True)
        for k in range(5):
            _flask(C, 93.35 + k * 0.18, yc, z + 1.35, ("M_IntFlaskGlow", "M_IntFabricPurple", "M_IntFabricOrange",
                                                        "M_IntScreen", "M_IntFabricRed")[(k + int(yc)) % 5])
        for k, x in enumerate((92.4, 94.9, 95.8)):
            _flask(C, x, yc + (0.25 if k % 2 else -0.25), z + 0.9,
                   ("M_IntFlaskGlow", "M_IntFabricPurple", "M_IntFabricOrange", "M_IntScreen")[(k + int(yc)) % 4])
        C.dt("paper_stack", 95.0, yc - 0.3, z + 0.9, 90.0, 3, int(yc))
        for x in (91.8, 93.0, 94.4, 95.6):
            for sy in (-1, 1):
                C.prop("SM_Int_Stool", x, yc + sy * 0.95, z, rnd.uniform(-20, 20), 0.75)
    # teacher's bench with the bubbling cauldron, blackboard on the north wall
    C.box(92.6, 45.6, z, 97.4, 46.6, z + 0.9, "M_IntWoodDark", mats={"+z": "M_IntBlack"})
    C.dt("desk_set", 94.0, 46.1, z + 0.9, 0.0, "teacher", 8, 1.6, 0.9)
    C.mb.lathe([(0.3, 0.0), (0.45, 0.12), (0.5, 0.4), (0.42, 0.62)], "M_IntBlack", seg=14,
               center=C.P(96.0, 47.6, z), cap_top=False)
    C.nc.cylinder(C.P(96.0, 47.6, z + 0.52), 0.42, 0.02, "M_IntFlaskGlow", seg=14)
    C.light(96.0, 47.6, z + 1.0, 1200.0, 4.0, (0.5, 1.0, 0.6))
    C.blackboard(95.6, y1, z + 1.0, 0.0, 4.4, 1.2,
                 ["ALCHEMY  -  Prof. Banner", "Fusion = Polymerization + 2 materials",
                  "Fe + S -> FeS   (do NOT eat it)", "Homework: p. 42 - 48"], size=0.12)
    for k in range(6):
        C.prop("SM_Int_Shelves", x1 - 0.2, 34.4 + k * 1.0 if k < 3 else 35.0 + k * 1.0 + 2.6, z, -90.0)
        yk = 34.4 + k * 1.0 if k < 3 else 35.0 + k * 1.0 + 2.6
        for j in range(3):
            _flask(C, x1 - 0.2, yk - 0.15 + j * 0.15, z + 0.462, ("M_IntFabricPurple", "M_IntFlaskGlow",
                                                                   "M_IntFabricOrange")[(j + k) % 3])
            C.nc.cylinder(C.P(x1 - 0.2, yk - 0.15 + j * 0.15, z + 0.738), 0.04, 0.16, "M_IntGlassClear", seg=8)
    # fume hood + chemical cabinet on the south wall, lab coats, safety signs
    hx = 92.4
    C.box(hx, y0, z, hx + 3.0, y0 + 0.75, z + 0.9, K.TRIM_WHITE, mats={"+z": "M_IntBlack"})
    C.box(hx, y0, z + 0.9, hx + 0.05, y0 + 0.75, z + 2.1, "M_IntGlassClear")
    C.box(hx + 2.95, y0, z + 0.9, hx + 3.0, y0 + 0.75, z + 2.1, "M_IntGlassClear")
    C.box(hx, y0, z + 2.1, hx + 3.0, y0 + 0.8, z + 2.6, K.TRIM_WHITE)
    C.box(hx + 0.05, y0 + 0.72, z + 1.45, hx + 2.95, y0 + 0.75, z + 2.1, "M_IntGlassClear", nc=True)
    for k in range(4):
        _flask(C, hx + 0.4 + k * 0.6, y0 + 0.35, z + 0.9, ("M_IntFlaskGlow", "M_IntFabricOrange")[k % 2])
    C.prop("SM_Int_Vitrine", 90.0, y0 + 0.36, z, 180.0)
    C.dt("coat_hooks", x1, 29.7, z + 1.75, -90.0, 4, "white", 4, 3)
    C.poster(x0, 29.2, z + 1.6, 90.0, 0.8, 1.1, "M_IntPoster4", "THE ART OF ALCHEMY", size=0.06)
    C.poster(x1, 31.0 + 2.3, z + 1.6, -90.0, 0.6, 0.8, "M_IntPoster3", "GOGGLES ON!", (0.4, 0.1, 0.0), 0.06)
    C.poster(x1, 46.8, z + 1.5, -90.0, 1.2, 0.9, K.TRIM_WHITE, "PERIODIC TABLE", (0.1, 0.1, 0.3), 0.07)
    C.box(x1 - 0.02, 46.25, z + 1.1, x1, 47.35, z + 1.9, "M_IntPoster2", nc=True)
    C.prop("SM_Int_Extinguisher", x1 - 0.35, 44.6, z, -90.0)
    # the professor's cat on its cushion
    C.prop("SM_Int_Basket", 89.6, 47.9, z, 20.0)
    C.nc.sphere(C.P(89.6, 47.9, z + 0.28), 0.17, "M_IntFabricYellow", seg=10, rings=6, scale=(1.3, 1.0, 0.8))
    C.nc.sphere(C.P(89.82, 47.75, z + 0.42), 0.1, "M_IntFabricYellow", seg=10, rings=6)
    for px in (91.0, 94.4, 97.0):
        C.pendant(px, 37.6, CZ, "industrial")
    C.npc(94.9, 46.1, 0.0, "white", 1.0)
    C.npc(92.9, 36.8, 180.0, "slifer", 1.0)
    C.cam("pavE_alchemy_lab", (98.0, 29.4, z + 1.7), (91.5, 47.0, z + 1.0), 17)


def room_library(C):
    x0, x1 = EB_EX
    y0, y1 = EB_E["E1"]
    z = FLOOR
    C.floor(x0, y0, x1, y1, "M_IntCarpetRed")
    room_base(C, x0, y0, x1, y1, 74, "office", win="+x", wl=wins(EB_WIN_E, y0, y1), lights=(1, 3),
              extra_win=[("-y", [111.0])], drape="curtain", drape_mat="M_IntFabricRed",
              clear=[(x0, y0, x0 + 0.7, y1)])
    C.rug(104.5, -21.6, 112.6, -9.6, "M_IntCarpetYellow", K.TRIM_GOLD)
    # book stacks (double sided) in the south half, wall shelves along the corridor wall
    for i, yc in enumerate((-37.0, -33.6, -30.2)):
        for k in range(4):
            x = 105.4 + k * 1.4
            shelf_prop(C, "SM_Int_Bookshelf", x, yc - 0.3, 0.0, i * 10 + k)
            shelf_prop(C, "SM_Int_Bookshelf", x, yc + 0.3, 180.0, i * 10 + k + 5)
        C.box(104.6, yc - 0.19, z + 2.15, 104.62, yc + 0.19, z + 2.45, K.TRIM_WHITE, nc=True)
        C.text(f"{'ABC'[i]}  {('000-299', '300-599', '600-999')[i]}", 104.59, yc, z + 2.3, -90.0, 0.07,
               (0.1, 0.2, 0.55))
    for y in [-38.6 + k * 1.4 for k in range(9)] + [-21.9 + k * 1.4 for k in range(9)]:
        shelf_prop(C, "SM_Int_Bookshelf", x0 + 0.31, y, 90.0, int(-y * 3))
    # reading tables by the windows and in the north half
    for y in (-37.2, -33.6, -30.0):
        C.prop("SM_Int_RoundTable", 112.0, y, z, 0.0)
        C.prop("SM_Int_WoodChair", 112.0, y - 0.85, z, 180.0)
        C.prop("SM_Int_WoodChair", 112.0, y + 0.85, z, 0.0)
        C.dt("book_stack", 112.1, y, z + 0.75, 20.0, 3, int(-y))
    for x in (107.0, 111.0):
        for y in (-19.6, -15.6, -11.6):
            dining(C, x, y, 0.0, chairs=4, length=1.2, side=0.7)
            reading_lamp(C, x + 0.45, y + 0.25, z + 0.744, 0.0)
            C.dt("book_stack", x - 0.4, y - 0.15, z + 0.744, 15.0, 3, int(x - y))
            C.dt("paper_stack", x + 0.1, y - 0.3, z + 0.744, 0.0, 2, int(x + y))
    # librarian's counter by the door, card catalogue, returns, globe, armchairs
    C.box(104.6, -27.6, z, 107.6, -26.9, z + 1.05, "M_IntWoodDark", mats={"+z": "M_IntWood"})
    C.prop("SM_Int_Register", 105.2, -27.25, z + 1.05, 180.0)
    C.dt("book_stack", 106.6, -27.25, z + 1.05, 0.0, 5, 3)
    C.dt("mug", 107.2, -27.1, z + 1.05, 2)
    C.prop("SM_Int_Drawers", 108.6, -27.05, z, 180.0)
    C.box(104.7, -22.0, z, 105.5, -21.4, z + 0.8, BLUE_T)                                     # returns box
    C.text("RETURNS", 105.1, -21.39, z + 0.6, 180.0, 0.07, (1, 1, 1))
    C.npc(106.0, -28.2, 0.0, "white", 0.5)
    C.prop("SM_Int_GrandfatherClock", 104.4 + 0.3, y1 - 0.25, z, 0.0)
    C.mb.cylinder(C.P(112.8, -24.0, z), 0.18, 0.9, "M_IntWoodDark", seg=8)              # globe
    C.nc.sphere(C.P(112.8, -24.0, z + 1.15), 0.28, "M_IntPoster2", seg=12, rings=8)
    for y in (-26.6, -21.4):
        C.prop("SM_Int_Armchair", 112.6, y, z, -90.0 + (y > -24) * 30)
    C.plate(108.6, y1, z + 2.55, 0.0, "LIBRARY  -  QUIET PLEASE", w=3.2, h=0.3, mat=NAVY_T)
    for py in (-33.6, -15.6):
        C.pendant(108.4, py, CZ, "chandelier")
    C.npc(111.0, -15.0, 90.0, "obelisk", 0.5)
    C.npc(108.0, -35.3, 0.0, "ra", 1.5)
    C.cam("pavE_library", (112.6, -9.3, z + 1.7), (105.5, -30.0, z + 0.9), 17)
    C.cam("pavE_library_stacks", (110.6, -38.9, z + 1.7), (104.0, -28.0, z + 1.2), 17)


def room_music(C):
    x0, x1 = EB_EX
    y0, y1 = EB_E["E2"]
    z = FLOOR
    C.floor(x0, y0, x1, y1, "M_IntWoodFloor", planks=True)
    yp = 8.4                    # practice booths behind the partition (north)
    C.wall((x0, yp), (x1, yp), z, CZ - z, 0.15, IN_WALL, inner=IN_WALL,
           ops=[K.Door(105.6 - x0, 1.0, 2.15, "classroom"), K.Door(111.2 - x0, 1.0, 2.15, "classroom")],
           base=BLUE_T, trim=K.TRIM_WOOD, trim_in=K.TRIM_WOOD)
    C.box(108.35, yp + 0.15, z, 108.5, y1, CZ, IN_WALL)
    for k, (a, b) in enumerate(((x0, 108.35), (108.5, x1))):
        room_base(C, a, yp + 0.15, b, y1, 170 + k, "japanese", win="+x" if k else None,
                  wl=wins(EB_WIN_E, yp, y1, 0.3) if k else (), lights=(1, 1), wains=K.WOOD, ac=False)
        zone_dress(C, a, yp + 0.15, b, y1, z, CZ, 172 + k, rug=True, plants=0, frames=0, banners=0)
        wall_unit(C, "-x", a, 8.9, 11.3 if k == 0 else 10.9, "shelf", z=z, seed=173 + k)
        C.cam(f"pavE_practice_booth_{k + 1}", (b - 0.5 if k == 0 else a + 0.5, yp + 0.6, z + 1.6),
              ((a + b) / 2, y1 - 0.3, z + 0.9), 16)
    C.kit(K.piano, 107.1, 10.4, 0.0)       # beside the booth door (out of its swing), tail to the wall, bench in front
    for k in range(3):
        C.prop("SM_Int_Ukulele", 112.9, 9.4 + k * 0.4, z, -90.0)
    wall_unit(C, "+y", y1, 108.7, 110.6, "cubby", seed=75, h=1.2)
    y1 = yp
    room_base(C, x0, y0, x1, y1, 75, "school", win="+x", wl=wins(EB_WIN_E, y0, y1), lights=(2, 3),
              drape="curtain", drape_mat="M_IntFabricRed", clear=[(x0, y1 - 0.6, x1, y1)])
    cen = (111.4, 4.6)
    C.box(cen[0] - 0.6, cen[1] - 0.6, z, cen[0] + 0.6, cen[1] + 0.6, z + 0.15, "M_IntWood")      # conductor
    C.box(cen[0] - 0.4, cen[1] - 0.05, z + 0.15, cen[0] - 0.36, cen[1] + 0.05, z + 1.2, K.METAL, nc=True)
    for r, n in ((2.6, 7), (4.0, 9), (5.4, 11)):
        for i in range(n):
            a = 120.0 + 120.0 * i / (n - 1)
            px, py = polar(r, a, cen)
            if not (y0 + 0.5 < py < y1 - 0.9 and x0 + 0.5 < px):
                continue
            C.prop("SM_Int_WoodChair", px, py, z, a - 90.0)
            mx, my = polar(r - 0.65, a, cen)
            with C.at(mx, my, z, a - 90.0):
                C.nc.box((0, 0, 0.55), (0.02, 0.02, 1.1), K.METAL)
                C.nc.box((0, 0, 1.12), (0.45, 0.02, 0.32), K.BLACK)
                C.nc.box((0, -0.012, 1.12), (0.42, 0.004, 0.28), "M_IntPaper")
    C.prop("SM_Int_Bench", 104.2, 4.0, z, 90.0)
    C.blackboard(107.6, y0, z + 1.0, 180.0, 4.6, 1.2,
                 ["MUSIC", "Do  Re  Mi  Fa  So  La  Ti  Do", "Academy anthem - practice for the festival!"],
                 size=0.12)
    for k in range(5):        # five-line staves painted on the board
        C.box(105.6, y0 + 0.07, z + 1.25 + k * 0.06, 109.6, y0 + 0.075, z + 1.258 + k * 0.06, K.TRIM_WHITE, nc=True)
    # composer portraits, instrument cubbies on the back wall, drum kit, cabinets, speakers
    for k, x in enumerate((104.4, 107.0, 109.6)):
        C.prop("SM_Int_Frame", x, y1, z + 2.0, 0.0)
    for (dx, dy, r, hh) in ((0.0, 0.0, 0.28, 0.4), (0.55, 0.3, 0.18, 0.55), (-0.5, 0.35, 0.16, 0.6),
                            (0.3, -0.45, 0.2, 0.5)):
        C.nc.cylinder(C.P(111.4 + dx, 10.6 + dy, z), r, hh, "M_IntFabricRed" if r > 0.25 else K.TRIM_WHITE, seg=14)
    C.nc.cylinder(C.P(111.4 - 0.6, 10.6 - 0.4, z), 0.015, 1.25, K.METAL, seg=6)
    C.nc.cylinder(C.P(111.4 - 0.6, 10.6 - 0.4, z + 1.25), 0.22, 0.01, K.TRIM_GOLD, seg=14)
    C.prop("SM_Int_Cabinet", x0 + 0.33, -1.4 + 0.4, z, 90.0)
    C.prop("SM_Int_Radio", x0 + 0.33, -1.0, z + 1.18, 90.0)
    for y in (-0.3, 8.1):
        C.box(x0, y - 0.25, z + 2.25, x0 + 0.35, y + 0.25, z + 2.85, K.BLACK)                 # speakers
    C.prop("SM_Int_PottedPlantB", 113.0, y0 + 0.5, z, 0.0)
    C.poster(x0, 4.8, z + 1.6, 90.0, 0.7, 1.0, "M_IntPoster4", "SPRING CONCERT", size=0.07)
    C.npc(cen[0], cen[1], 90.0, "white", 0.3, z=z + 0.15)
    C.cam("pavE_music_room", (x0 + 0.6, y1 - 0.7, z + 1.7), (112.0, -1.0, z + 1.0), 17)


def room_lounge(C, title, cam):
    x0, x1 = EB_EX
    y0, y1 = EB_E["E4"]
    z = FLOOR
    club = "CLUB" in title
    C.floor(x0, y0, x1, y1, "M_IntWoodFloor", planks=True)
    room_base(C, x0, y0, x1, y1, 76, "dorm", win="+x", wl=wins(EB_WIN_E, y0, y1), lights=(2, 3),
              extra_win=[("+y", [111.0])], drape="curtain", drape_mat="M_IntFabricBlue" if club else "M_IntFabricOrange",
              clear=[(x0, 30.6, x0 + 0.7, 47.5)])
    sofa_corner(C, 109.0, y1 - 0.6, 0.0, rug="M_IntCarpetBlue")
    C.box(107.9, 44.3, z, 110.1, 44.8, z + 0.5, "M_IntWoodDark")
    C.prop("SM_Int_TV", 109.0, 44.55, z + 0.5, 180.0)
    C.prop("SM_Int_Gamepad", 108.4, 44.5, z + 0.5, 20.0)
    # duel table with a play mat in the middle
    C.box(106.2, 34.4, z, 110.6, 36.6, z + 0.74, "M_IntWoodDark", mats={"+z": "M_IntDuelMat"})
    for sx in (-1, 1):
        for k in range(5):
            cxk, cyk = 108.4 + (k - 2) * 0.36, 35.5 + sx * 0.5
            C.box(cxk - 0.12, cyk - 0.16, z + 0.741, cxk + 0.12, cyk + 0.16, z + 0.745, "M_DuelFieldGlow", nc=True)
        for dx in (-1.1, 0.0, 1.1):
            C.prop("SM_Int_WoodChair", 108.4 + dx, 35.5 + sx * 1.6, z, 0.0 if sx > 0 else 180.0)
        C.dt("deck_box", 107.2, 35.5 + sx * 0.75, z + 0.745, 0.0, "M_IntFabricRed" if sx > 0 else "M_IntFabricBlue")
        C.dt("mug", 109.9, 35.5 + sx * 0.8, z + 0.745, 3 + sx)
    card_fan(C, 108.0, 35.0, z + 0.75, 5)
    card_fan(C, 108.8, 36.0, z + 0.75, 5, 180.0)
    duel_disk(C, 107.0, 35.5, z + 0.75, 0.0)
    for y in (31.0, 32.3):
        C.prop("SM_VendingMachine", x0 + 0.5, y, z, 90.0)
    for k in range(4):
        C.prop("SM_Int_DisplayShelves", x0 + 0.2, 42.5 + k * 1.12, z, 90.0)
        for j, zl in enumerate((0.413, 0.79, 1.165)):
            C.dt("deck_box", x0 + 0.2, 42.14 + k * 1.12, z + zl + 0.015, 90.0, ("M_IntFabricRed", "M_IntFabricBlue",
                                                                              "M_IntFabricYellow")[(j + k) % 3])
            card_fan(C, x0 + 0.24, 42.84 + k * 1.12, z + zl + 0.015, 3, 90.0)
    C.prop("SM_Int_Ottoman", 112.2, 39.6, z, 0.0)
    C.prop("SM_Int_Ottoman", 112.2, 41.0, z, 15.0)
    C.prop("SM_Int_PottedPlantB", 113.0, 30.2, z, 0.0)
    # magazine rack + board games on a low shelf, posters, a dartboard, beanbags
    wall_unit(C, "-y", y0, 108.5, 113.0, "cabinet", seed=77, h=0.75, deco=False)
    C.dt("book_stack", 111.2, y0 + 0.22, z + 0.78, 180.0, 4, 77)
    C.dt("paper_stack", 112.2, y0 + 0.22, z + 0.78, 180.0, 5, 78)
    C.prop("SM_Int_Chess", 109.6, y0 + 0.31, z + 0.78, 10.0)
    C.poster(110.5, y0, z + 1.7, 180.0, 1.4, 1.0, "M_IntPoster1", title, size=0.12)
    C.poster(106.5, y0, z + 1.6, 180.0, 0.8, 1.1, "M_IntPoster3", "TOURNAMENT SIGN-UP", (0.2, 0.1, 0.0), 0.06)
    C.poster(105.2, y1, z + 1.6, 0.0, 0.7, 0.95, "M_IntPoster2", "DUEL OF THE WEEK", size=0.06)   # (clear of the curtains)
    for k, (x, y) in enumerate(((111.9, 31.2), (112.6, 32.3))):
        C.nc.sphere(C.P(x, y, z + 0.25), 0.42, ("M_IntFabricOrange", "M_IntFabricPurple")[k], seg=12, rings=6,
                    scale=(1.0, 1.0, 0.6))
    C.clutter(x0 + 0.7, y0, x1, y1, "dorm", 5, 78, clear=[(105.8, 33.4, 111.0, 37.6), (107.0, 44.0, 111.0, y1)])
    for py in (33.0, 42.0):
        C.pendant(108.4, py, CZ, "fan")
    C.npc(108.4, 37.1, 180.0, "slifer", 0.3)
    C.npc(108.4, 33.9, 0.0, "obelisk", 0.3)
    C.cam(cam, (x0 + 2.0, y0 + 0.6, z + 1.8), (110.0, 46.0, z + 0.7), 17)


def room_council(C):
    x0, x1 = EB_WX
    y0, y1 = EB_W["W3"]
    z = FLOOR
    C.floor(x0, y0, x1, y1, "M_IntWoodFloorDark", planks=True)
    yp = -8.75
    C.wall((x0, yp), (x1, yp), z, CZ - z, 0.15, IN_WALL, inner=IN_WALL, ops=[K.Door(97.7 - x0, 1.0, 2.15, "office")],
           base=BLUE_T, trim=K.TRIM_WOOD, trim_in=K.TRIM_WOOD)
    room_base(C, x0, y0, x1, yp, 80, "office", win="-x", wl=wins(EB_WIN_W, y0, yp), lights=(2, 1),
              clear=[(x0, y0, 95.0, y0 + 0.6)])
    wall_unit(C, "+y", yp, 89.4, 93.6, "cabinet", seed=88)
    C.rug(89.5, y0 + 1.0, 97.0, yp - 0.6, "M_IntFabricRed", K.TRIM_GOLD, z=z + 0.006)
    C.cam("pavW_council_office", (88.9, yp - 0.4, z + 1.6), (97.0, y0 + 0.3, z + 1.0), 16)
    y0 = yp + 0.15
    room_base(C, x0, y0, x1, y1, 81, "office", win="-x", wl=wins(EB_WIN_W, y0, y1), lights=(2, 2),
              drape="curtain", drape_mat="M_IntFabricRed", clear=[(x0, y0, x1, y0 + 0.3)])
    C.rug(90.4, -8.4, 96.4, -0.4, "M_IntFabricRed", K.TRIM_GOLD)
    conf_table(C, 92.8, -7.2, 94.0, -1.6)
    for y in (-6.6, -5.3, -4.0, -2.7):
        C.prop("SM_Int_DiningChair", 92.3, y + 0.5, z, 90.0)
        C.prop("SM_Int_DiningChair", 94.5, y + 0.5, z, -90.0)
        C.dt("paper_stack", 93.1, y + 0.5, z + 0.74, 90.0, 3, int(-y * 10))
        C.dt("paper_stack", 93.7, y + 0.5, z + 0.74, -90.0, 2, int(-y * 7))
    C.prop("SM_Int_OfficeChair", 93.4, -0.95, z, 0.0)
    C.prop("SM_Int_OfficeChair", 93.4, -7.85, z, 180.0)
    for y in (-6.0, -3.0):
        C.dt("mug", 93.4, y, z + 0.74, int(-y))
    C.mb.lathe([(0.25, 0.0), (0.25, 0.08), (0.04, 0.12), (0.04, 2.4)], K.TRIM_GOLD, seg=8,
               center=C.P(89.2, y1 - 0.5, z))
    for k, (x, col) in enumerate(((90.6, "M_AcademyRed"), (93.4, "M_AcademyYellow"), (96.2, "M_AcademyBlue"))):
        banner(C.nc, C.P(x, y1 - 0.1, CZ - 0.25), C.F.yaw(0.0), 1.1, 2.0, col)
    yo = EB_W["W3"][0]
    for k in range(4):
        C.prop("SM_Int_DisplayShelves", 90.4 + k * 1.12, yo + 0.2, z, 180.0)
    for k in range(5):
        trophy(C, 90.1 + k * 1.0, yo + 0.2, z + 1.55, 1.0 + 0.3 * (k % 2))
    # agenda white board beside (not over) the council office door at x 97.7
    C.box(94.6, y0 + 0.04, z + 1.0, 96.3, y0 + 0.08, z + 2.2, K.TRIM_WHITE, nc=True)
    for i, t in enumerate(("AGENDA", "1. Festival budget", "2. Dorm cup", "3. Slifer roof (again)")):
        C.text(t, 95.45, y0 + 0.085, z + 2.0 - i * 0.2, 180.0, 0.1 if i else 0.13, (0.1, 0.15, 0.4))
    # council office: secretary's desk, filing, archive boxes.  The desk stands east of the trophy shelves (not
    # half in front of them) so the way past it into the west half of the office stays ~1 m wide on both sides.
    C.prop("SM_Int_OfficeDesk", 96.1, -10.4, z, 180.0)
    C.prop("SM_Int_OfficeChair", 96.1, -9.35, z, 0.0)
    on_top(C, 96.1, -10.4, z + 0.788, 180.0, 1.6, 0.7, "reception", 81)
    C.prop("SM_Int_Drawers", 98.4, -10.4, z, -90.0)
    C.prop("SM_Int_Drawers", 98.4, -0.6, z, -90.0)
    C.box(98.2, 1.2, z, 98.7, 1.8, z + 1.25, K.TRIM_WHITE)
    C.nc.cylinder(C.P(98.45, 1.5, z + 1.25), 0.14, 0.4, "M_IntGlassClear", seg=10)
    C.prop("SM_Int_PottedPlantB", 96.2, y1 - 0.5, z, 0.0)
    C.dt("calendar", x1, -3.0, z + 1.6, -90.0, 6)
    C.poster(91.4, y0, z + 1.75, 180.0, 1.2, 0.8, "M_IntPoster3", "SCHOOL FESTIVAL PLAN", (0.2, 0.1, 0.0), 0.07)
    for py in (-8.0, -1.5):
        C.pendant(93.4, py, CZ, "chandelier")
    C.npc(93.4, -1.2, 180.0, "obelisk", 0.5)
    C.npc(92.6, -5.4, 90.0, "ra", 0.3)
    zone_dress(C, x0, y0, x1, y1, z, CZ, 89, rug=False, plants=0, frames=0, banners=4)
    C.prop("SM_Int_Frame", 92.0, y1, z + 1.75, 0.0)               # (between the dorm banners)
    C.prop("SM_Int_Painting", 94.8, y1, z + 1.75, 0.0)
    wall_unit(C, "+x", x1, -8.2, -6.0, "cabinet", seed=93)
    C.cam("pavW_council", (98.2, -8.0, z + 1.7), (91.0, 1.5, z + 0.9), 17)


def room_cafeteria(C):
    x0, x1 = EB_WX
    y0, y1 = EB_W["W5"]
    z = FLOOR
    C.floor(x0, y0, x1, y1, K.TILE)
    room_base(C, x0, y0, x1, y1, 82, "service", lights=(2, 4), clear=[(x0, y0, 90.8, y1), (x0, y1 - 0.8, x1, y1)])
    # kitchen strip along the west wall behind the serving counter, menu board above
    C.box(88.5, 8.6, z, 89.12, 22.4, z + 0.9, K.TRIM_WHITE, mats={"+z": K.METAL})
    for k in range(4):
        C.nc.cylinder(C.P(88.8, 10.0 + k * 3.6, z + 0.9), 0.17, 0.3, K.METAL, seg=12)              # rice / soup pots
        C.nc.cylinder(C.P(88.8, 11.2 + k * 3.6, z + 0.9), 0.12, 0.012, K.BLACK, seg=12)
    C.box(88.5, 22.6, z, 89.3, 23.6, z + 1.9, K.TRIM_WHITE)                                     # fridge
    C.box(89.9, 9.0, z, 90.6, 22.0, z + 0.95, "M_IntWood", mats={"+z": K.METAL})               # serving counter
    C.box(90.55, 9.0, z + 0.95, 90.85, 22.0, z + 1.0, K.TRIM_WHITE)
    C.box(89.9, 9.0, z + 1.45, 90.6, 22.0, z + 1.5, "M_IntGlassClear", nc=True)                 # sneeze guard
    for k in range(6):
        C.nc.box(C.P(90.25, 10.5 + k * 2.0, z + 0.98), (0.45, 0.6, 0.06), K.METAL)
    for k in range(10):     # tray stack
        C.nc.box(C.P(90.7, 9.4, z + 1.005 + k * 0.012), (0.3, 0.4, 0.01), "M_IntSteelBlue")
    C.box(88.5, 12.0, z + 1.75, 88.56, 19.0, z + 2.95, K.BLACK, nc=True)
    for i, t in enumerate(("TODAY'S MENU", "Curry rice ......... 300 DP", "Ramen ............. 250 DP",
                           "Golden egg bread .. SOLD OUT!", "Onigiri set ........ 150 DP")):
        C.wtext(t, 88.56, 15.5, z + 2.75 - i * 0.24, 90.0, 0.2 if i == 0 else 0.13,
                (1.0, 0.85, 0.35) if i == 0 else (1, 1, 1), out=0.02)
    for x in (93.1, 96.6):
        for y in (10.4, 14.6, 18.8, 23.0):
            dining(C, x, y, 90.0, chairs=6, length=1.4, side=0.7, setting="cafe", seed=int(x * y))
    for k in range(3):
        C.prop("SM_VendingMachine", 92.4 + k * 1.15, y1 - 0.5, z, 0.0)
    C.box(96.8, y1 - 0.55, z, 98.6, y1 - 0.05, z + 1.0, "M_IntWood", mats={"+z": K.TRIM_WHITE})   # return station
    for k, m in enumerate(("M_IntFabricGreen", "M_IntSteelBlue", "M_IntFabricYellow")):
        open_bin(C, 97.2 + k * 0.6, 8.0, z, 0.2, 0.65, m)
    C.prop("SM_Int_Bucket", 89.6, 8.0, z, 0.0)
    C.box(x1 - 0.04, 16.4, z + 2.0, x1, 18.0, z + 2.9, K.BLACK, nc=True)                         # TV
    C.box(x1 - 0.05, 16.5, z + 2.05, x1 - 0.04, 17.9, z + 2.85, "M_IntScreen", nc=True)
    C.poster(x1, 13.0, z + 1.6, -90.0, 0.9, 1.2, "M_IntPoster1", "EAT WELL, DUEL WELL!", size=0.07)
    C.poster(x1, 21.0, z + 1.6, -90.0, 0.7, 1.0, "M_IntPoster3", "DRINK MILK!", (0.3, 0.1, 0.0), 0.07)
    C.npc(89.4, 16.0, 90.0, "white", 0.5)
    for (x, y, d) in ((92.4, 14.6, "slifer"), (97.4, 18.8, "ra"), (96.0, 10.4, "obelisk")):
        C.npc(x, y, 90.0, d, 0.5)
    zone_dress(C, 91.0, y0, x1, y1, z, CZ, 14, rug=False, plants=1, frames=0, banners=5)
    C.rug(91.0, 9.0, 91.8, 22.0, "M_IntFabricNavy", None, z=z + 0.006)
    C.rug(94.2, 9.0, 95.5, 24.4, "M_IntFabricGreen", None, z=z + 0.006)
    wall_unit(C, "+x", x1, 11.8, 23.9, "cabinet", seed=90, h=0.9)
    for x in (93.1, 96.6):
        for y in (10.4, 14.6, 18.8, 23.0):
            C.pendant(x, y, CZ, "lamp")
    C.cam("pavW_cafeteria", (98.1, 27.3, z + 1.8), (89.5, 11.0, z + 1.0), 17)


def room_practice(C):
    x0, x1 = EB_WX
    y0, y1 = EB_W["W6"]
    z = FLOOR
    C.floor(x0, y0, x1, y1, "M_IntCarpetBlue")
    room_base(C, x0, y0, x1, y1, 83, "school", win="-x", wl=wins(EB_WIN_W, y0, y1), lights=(2, 3),
              extra_win=[("+y", [91.0])], clear=[(x1 - 0.7, 34.0, x1, 41.0), (93.0, y1 - 0.4, 97.0, y1)])
    rnd = random.Random(83)
    for n, (xc, yc) in enumerate(((91.6, 33.6), (95.6, 33.6), (91.6, 39.6), (95.6, 39.6), (93.6, 45.4))):
        C.box(xc - 0.75, yc - 1.25, z, xc + 0.75, yc + 1.25, z + 0.72, "M_IntWoodDark", mats={"+z": "M_IntDuelMat"})
        for sy in (-1, 1):
            for k in range(3):
                cx = xc + (k - 1) * 0.42
                cy = yc + sy * 0.5
                C.box(cx - 0.15, cy - 0.11, z + 0.721, cx + 0.15, cy + 0.11, z + 0.725, "M_DuelFieldGlow", nc=True)
            C.prop("SM_Int_Stool", xc, yc + sy * 1.65, z, rnd.uniform(-15, 15), 0.75)
            C.dt("deck_box", xc + 0.55, yc + sy * 0.95, z + 0.725, 0.0, rnd.choice(("M_IntFabricRed", "M_IntFabricBlue",
                                                                                     "M_IntFabricYellow")))
            C.dt("card_spread", xc - 0.1, yc + sy * 0.95, z + 0.725, 90.0, 4, n * 2 + (sy > 0))
        card_fan(C, xc, yc - 0.85, z + 0.73, 4, 90.0)
        C.dt("mug", xc - 0.6, yc, z + 0.725, n)
    C.blackboard(95.0, y1, z + 1.0, 0.0, 4.0, 1.2, ["DUEL PRACTICE", "Summon sickness? Not in this room!",
                                                     "Tournament ladder posted Friday"], size=0.12)
    for k in range(5):
        shelf_prop(C, "SM_Int_SteelShelves", x1 - 0.27, 35.0 + k * 1.3 - 0.4 * 0, -90.0, 83 + k, kind="store")
    C.prop("SM_Int_PottedPlantB", x1 - 0.45, y0 + 0.45, z, 0.0)
    C.bulletin(x1, 43.9, z + 1.1, -90.0, 1.6, 1.0, "LADDER", seed=84)
    for k in range(3):       # loaner duel disks on a wall rack
        duel_disk(C, 91.0 + k * 0.8, y0 + 0.2, z + 1.2, 180.0)
    C.box(90.6, y0, z + 1.17, 93.2, y0 + 0.35, z + 1.2, "M_IntWood", nc=True)
    C.poster(x0, 29.2, z + 1.6, 90.0, 0.8, 1.1, "M_IntPoster2", "DECK RULES: 40-60", size=0.06)
    C.poster(94.6, y0, z + 1.6, 180.0, 0.7, 1.0, "M_IntPoster1", "PLAY FAIR", size=0.07)
    C.prop("SM_Int_WallClock", 97.6, y0, z + 2.6, 180.0)
    C.clutter(x0, y0, x1, y1, "dorm", 4, 85, clear=[(x1 - 0.8, 34.0, x1, 41.5), (x0, y1 - 1.0, x1, y1)])
    C.npc(91.6, 31.95, 0.0, "slifer", 0.3)
    C.npc(91.6, 35.25, 180.0, "obelisk", 0.3)
    C.npc(95.6, 41.25, 180.0, "ra", 0.3)
    zone_dress(C, x0, y0, x1, y1, z, CZ, 15, rug=True, plants=1, frames=2, banners=2)
    C.cam("pavW_practice", (98.2, 29.0, z + 1.8), (90.5, 46.0, z + 0.8), 17)


def _vitrine(C, x, y, w=1.2, d=0.7, content="cards", seed=0):
    C.box(x - w / 2, y - d / 2, FLOOR, x + w / 2, y + d / 2, FLOOR + 0.9, "M_IntWoodDark")
    C.box(x - w / 2 + 0.03, y - d / 2 + 0.03, FLOOR + 0.9, x + w / 2 - 0.03, y + d / 2 - 0.03, FLOOR + 1.45,
          "M_IntGlassClear")
    C.box(x - w / 2, y - d / 2, FLOOR + 1.45, x + w / 2, y + d / 2, FLOOR + 1.5, K.TRIM_GOLD)
    if content == "cards":
        card_fan(C, x, y, FLOOR + 0.91, 4, (seed * 37) % 90)
    else:
        trophy(C, x, y, FLOOR + 0.9, 1.4)


def stanchions(C, pts, z=FLOOR):
    """Brass posts with a red rope between them (museum barrier)."""
    for i, (x, y) in enumerate(pts):
        C.nc.cylinder(C.P(x, y, z), 0.13, 0.03, K.TRIM_GOLD, seg=10)
        C.nc.cylinder(C.P(x, y, z), 0.025, 0.95, K.TRIM_GOLD, seg=8)
        C.nc.sphere(C.P(x, y, z + 0.97), 0.04, K.TRIM_GOLD, seg=8, rings=4)
        if i:
            (a, b) = pts[i - 1]
            C.nc.beam(C.P(a, b, z + 0.88), C.P((a + x) / 2, (b + y) / 2, z + 0.74), 0.03, 0.03, "M_IntFabricRed")
            C.nc.beam(C.P((a + x) / 2, (b + y) / 2, z + 0.74), C.P(x, y, z + 0.88), 0.03, 0.03, "M_IntFabricRed")


def room_legends(C):
    """Hall of Legends: the academy's duel museum (west pavilion, in place of the library)."""
    x0, x1 = EB_EX
    y0, y1 = EB_E["E1"]
    z = FLOOR
    C.floor(x0, y0, x1, y1, K.MARBLEFLOOR)
    room_base(C, x0, y0, x1, y1, 84, "palace", win="+x", wl=wins(EB_WIN_E, y0, y1), lights=(1, 2),
              extra_win=[("-y", [111.0])], drape="curtain", drape_mat="M_IntFabricRed")
    C.rug(105.2, -38.0, 111.6, -10.2, "M_IntCarpetRed", K.TRIM_GOLD)
    # giant card replica on the south wall
    C.box(105.9, y0, z + 0.4, 109.6, y0 + 0.15, z + 3.0, K.TRIM_GOLD)
    C.box(106.1, y0 + 0.15, z + 0.6, 109.4, y0 + 0.18, z + 2.8, "M_CardPack", nc=True)
    C.box(106.4, y0 + 0.18, z + 1.4, 109.1, y0 + 0.2, z + 2.6, "M_IntPoster2", nc=True)
    C.wtext("THE LEGENDARY DRAGON", 107.75, y0 + 0.2, z + 1.0, 180.0, 0.16, (0.15, 0.1, 0.05))
    for y in (-35.0, -29.0, -23.0, -17.0, -11.0):
        _vitrine(C, 106.4, y, content="cards", seed=int(-y))
        _vitrine(C, 110.6, y, content="trophy" if int(-y) % 2 else "cards", seed=int(-y) + 1)
        C.text(f"EXHIBIT {int(-y)}", 106.4, y - 0.36, z + 0.7, 0.0, 0.05, (0.9, 0.8, 0.5))
    stanchions(C, [(105.4, -37.4), (105.4, -32.0), (105.4, -26.0), (105.4, -20.0), (105.4, -14.0), (105.4, -10.4)])
    for y in (-32.0, -20.0):
        plinth_bust(C, 108.5, y, 0.0)
    for y in (-26.0, -14.0):
        C.prop("SM_Int_Bench", 108.5, y, z, 90.0)
    # portraits of champions + their duel disks in wall cases along the corridor wall
    for k, y in enumerate((-36.5, -31.0, -18.0, -12.5)):
        C.prop("SM_Int_Painting", x0, y, z + 1.4, 90.0)
        C.wtext(("FIRST CHAMPION", "THE KING OF GAMES", "GX CUP WINNERS", "FOUNDER'S DUEL")[k], x0, y, z + 1.15,
                90.0, 0.08, (0.15, 0.1, 0.05))
        C.prop("SM_Int_Frame", x0, y + 2.6, z + 1.35, 90.0) if k in (0, 3) else None
    for y in (-27.3, -20.7):
        C.prop("SM_Int_Vitrine", x0 + 0.36, y, z, 90.0)
        for j in range(3):
            duel_disk(C, x0 + 0.45, y + 0.68 - j * 0.88, z + 0.94, 90.0) if j < 2 else None
            trophy(C, x0 + 0.23, y - 0.5 + j * 0.5, z + 0.915, 0.8)              # (behind the disks)
    wall_unit(C, "+y", y1, 104.0, 113.0, "cabinet", seed=86, h=0.95, deco=False)
    for k in range(4):
        trophy(C, 104.8 + k * 2.3, y1 - 0.25, z + 0.98, 1.2)
    C.plate(108.5, y1, z + 2.55, 0.0, "HALL OF LEGENDS", w=2.8, h=0.32, mat=NAVY_T)
    for py in (-33.6, -15.6):
        C.pendant(108.5, py, CZ, "chandelier")
    C.npc(108.5, -26.0, 90.0, "obelisk", 3.0)
    C.cam("pavW_hall_of_legends", (112.9, -9.4, z + 1.9), (106.5, -38.0, z + 1.6), 17)


def room_computers(C):
    x0, x1 = EB_EX
    y0, y1 = EB_E["E2"]
    z = FLOOR
    C.floor(x0, y0, x1, y1, "M_IntLinoleum")
    yp = 8.4
    C.wall((x0, yp), (x1, yp), z, CZ - z, 0.15, IN_WALL, inner=IN_WALL, ops=[K.Door(109.4 - x0, 1.0, 2.15, "office")],
           base=BLUE_T, trim=K.TRIM_WOOD, trim_in=K.TRIM_WOOD)
    room_base(C, x0, yp + 0.15, x1, y1, 86, "service", win="+x", wl=wins(EB_WIN_E, yp, y1, 0.3), lights=(2, 1),
              wains=None, clear=[(x0, y1 - 0.6, 107.6, y1)])
    C.plate(109.4, yp, z + 2.42, 0.0, "SERVER ROOM", w=1.4, h=0.2)
    for k in range(2):
        C.mb.box(C.P(107.7 + k * 1.15, 11.39, z + 0.98), (1.0, 0.4, 1.96), K.BLACK)                    # server cabinet
    for k in range(4):          # UPS cabinets along the partition
        C.box(103.5 + k * 0.65, yp + 0.15, z, 104.1 + k * 0.65, yp + 0.75, z + 1.2, K.TRIM_WHITE if k % 2 else "M_IntSteelBlue")
    C.prop("SM_Int_OfficeDesk", 112.4, 10.3, z, -90.0)
    C.prop("SM_Int_OfficeChair", 111.4, 10.3, z, 90.0)
    on_top(C, 112.4, 10.3, z + 0.788, -90.0, 1.6, 0.7, "office", 87)
    C.box(x0, yp + 0.2, CZ - 0.38, x1, yp + 0.5, CZ - 0.33, K.METAL, nc=True)                   # cable tray
    wall_unit(C, "-x", x0, 9.25, 11.2, "shelf", seed=92)
    wall_unit(C, "-y", yp + 0.15, 106.3, 108.7, "cabinet", seed=91)
    wall_unit(C, "+y", y1, 109.6, 111.6, "cubby", seed=94)
    for k in range(3):          # a second row of racks (island)
        C.mb.box(C.P(104.2 + k * 1.15, 10.0, z + 0.98), (1.0, 0.4, 1.96), K.BLACK)                    # server cabinet
        for j in range(5):
            C.nc.box(C.P(104.2 + k * 1.15, 9.79, z + 0.45 + j * 0.28), (0.7, 0.01, 0.03),
                     "M_DuelFieldGlow" if (j + k) % 2 else "M_IntScreen")
    C.poster(105.0, yp + 0.15, z + 1.9, 180.0, 1.2, 0.5, "M_IntPoster1", "AUTHORIZED STAFF ONLY", size=0.06)
    C.box(x0, y1 - 0.3, CZ - 0.38, x1, y1 - 0.05, CZ - 0.33, K.METAL, nc=True)
    C.cam("pavW_server_room", (111.0, 10.7, z + 1.6), (103.6, 10.7, z + 1.3), 18)
    y1 = yp
    room_base(C, x0, y0, x1, y1, 85, "office", win="+x", wl=wins(EB_WIN_E, y0, y1), lights=(2, 3),
              clear=[(x0, y1 - 0.7, x1, y1)])
    rnd = random.Random(85)
    for j, y in enumerate((-0.2, 2.6, 5.4)):
        for x in (106.0, 109.9):
            C.prop("SM_Int_OfficeDesk", x, y, z, 180.0)
            for dx in (-0.5, 0.5):
                C.prop("SM_Int_OfficeChair", x + dx, y + 0.93, z, rnd.uniform(-12, 12))
                with C.at(x + dx, y - 0.05, z + 0.788, 180.0):
                    C.nc.box((0, -0.2, 0.18), (0.48, 0.05, 0.3), K.BLACK)
                    C.nc.box((0, -0.226, 0.18), (0.44, 0.004, 0.26), "M_IntScreen")
                    C.nc.box((0, -0.15, 0.02), (0.1, 0.12, 0.04), K.BLACK)
                    C.nc.box((0, 0.15, 0.01), (0.44, 0.15, 0.02), K.TRIM_WHITE)
                    C.nc.box((0.3, 0.17, 0.01), (0.06, 0.1, 0.02), K.TRIM_WHITE)
    C.prop("SM_Int_ProjectorScreen", 108.0, y0 + 0.5, z, 180.0)
    C.nc.box(C.P(108.0, 3.0, CZ - 0.3), (0.35, 0.3, 0.12), K.TRIM_WHITE)                     # ceiling projector
    C.nc.box(C.P(108.0, 3.0, CZ - 0.12), (0.04, 0.04, 0.24), K.METAL)
    for k in range(3):     # server racks on the back wall
        C.mb.box(C.P(104.2 + k * 1.15, 11.39, z + 0.98), (1.0, 0.4, 1.96), K.BLACK)                    # server cabinet
        for j in range(6):
            C.nc.box(C.P(104.2 + k * 1.15, 11.18, z + 0.4 + j * 0.25), (0.7, 0.01, 0.03),
                     "M_DuelFieldGlow" if (j + k) % 2 else "M_IntScreen")
    C.box(104.0, y1 - 0.6, z, 106.0, y1, z + 0.75, K.TRIM_WHITE, mats={"+z": "M_IntWood"})       # printer table
    C.box(104.2, y1 - 0.55, z + 0.75, 104.8, y1 - 0.1, z + 1.05, K.TRIM_WHITE)
    C.dt("paper_stack", 105.4, y1 - 0.3, z + 0.75, 0.0, 9, 2)
    C.poster(x0, 4.0, z + 1.7, 90.0, 1.6, 0.9, "M_IntPoster2", "DUEL DATABASE v2", size=0.09)
    C.poster(x0, 6.6, z + 1.6, 90.0, 0.6, 0.85, "M_IntPoster4", "NO FOOD OR DRINK", size=0.05)
    C.prop("SM_Int_PottedPlantB", 113.0, y1 - 0.5, z, 0.0)
    C.prop("SM_Int_WallClock", 108.0, y1, z + 2.5, 0.0)
    C.npc(106.5, 3.53, 0.0, "ra", 0.2)
    C.npc(109.4, 6.33, 0.0, "slifer", 0.2)
    C.cam("pavW_computer_room", (x0 + 0.6, y1 - 0.6, z + 1.7), (112.0, -2.0, z + 0.8), 17)


# ---------------------------------------------------------------------------- pavilions 3F-5F, wing 3F-4F
def stair_core(C, zl, zh):
    """One storey of the pavilion dog-leg stair (stair hall ES): flight up along +x, half landing, flight
    back along -x arriving next to the corridor; spine wall between the flights and handrails."""
    xa, y0 = 104.8, EB_E["ES"][0]
    zm = (zl + zh) / 2
    L = C.stairs(xa, -7.75, zl, zm, "+x", 1.3, K.MARBLEFLOOR, riser=K.TRIM_WHITE)
    xb = xa + L
    # half landing: a 0.4 m slab. On the first storey its back half is a solid block down to the 2F floor it stands
    # on, but over the open well it must stay a slab: a block down to its own storey level hangs over the flight
    # below (0.28 m on 2F, 0.56 m on 4F) and leaves less than the 1.84 m of a body under it: 3F - 5F were cut off
    ys = y0
    if zl <= UF + 0.01:
        ys = -7.0
        C.box(xb, y0, zl, 109.8, ys, zm, BLUE_T, mats={"+z": K.MARBLEFLOOR})
    C.box(xb, ys, zm - 0.4, 109.8, -5.5, zm, BLUE_T, mats={"+z": K.MARBLEFLOOR, "-z": K.CEIL})
    C.stairs(xb, -6.2, zm, zh, "-x", 1.3, K.MARBLEFLOOR, riser=K.TRIM_WHITE)
    C.box(xa, -7.1, zl, xb, -6.85, zh - 0.2, IN_WALL, mats={"+y": BLUE_T, "-y": BLUE_T})
    stair_rail(C, xb, -5.6, zm, xa, -5.6, zh)
    stair_rail(C, xb, -5.53, zm, 109.8, -5.53, zm)
    stair_rail(C, 109.77, -5.53, zm, 109.77, y0 + 0.04, zm)
    C.mb.beam(C.P(xa, y0 + 0.06, zl + 0.9), C.P(xb, y0 + 0.06, zm + 0.9), 0.05, 0.05, K.TRIM_WOOD)


RUGS = ("M_IntFabricBlue", "M_IntFabricRed", "M_IntFabricGreen", "M_IntFabricOrange", "M_IntFabricPurple",
        "M_IntFabricBeige", "M_IntFabricNavy")


def art_wall(C, side, wc, a, b, z, seed=0, rows=(1.35, 1.95)):
    """Student work pinned up along a wall: rows of drawings / paintings (paper on the wall face)."""
    rnd = random.Random(seed)
    yaw = WALL_YAW[side]
    n = int((b - a) / 0.7)
    for k in range(n):
        u = a + (k + 0.5) * (b - a) / n
        x, y = (wc, u) if side in ("-x", "+x") else (u, wc)
        with C.at(x, y, z, yaw):
            for zr in rows:
                C.nc.box((rnd.uniform(-0.05, 0.05), -0.006, zr), (0.5, 0.012, 0.4),
                         rnd.choice(K.POSTERS + ("M_IntPaper",)), skip=("+y",))


def zone_dress(C, x0, y0, x1, y1, z, zc, seed, rug=True, plants=2, frames=3, banners=2, front="-y", inset=None,
               clear=()):
    """Furniture-zone finish for big rooms: an area rug under the middle zone, plants in the corners, framed
    pictures on the back wall and dorm pennants hung from the ceiling."""
    rnd = random.Random(seed)
    w, d = x1 - x0, y1 - y0
    clear = list(clear)
    for on, px, py, dw in DTL._doors_on(C.a, *C.F.rect(x0, y0, x1, y1), z):     # every door / archway
        lx, ly = C.F.inv(px, py)
        h = dw / 2 + 0.7
        clear.append((lx - h, ly - h, lx + h, ly + h))
    if rug:
        fx, fy = inset or (0.18, 0.2)
        C.rug(x0 + w * fx, y0 + d * fy, x1 - w * fx, y1 - d * fy, RUGS[seed % len(RUGS)],
              RUGS[(seed + 3) % len(RUGS)], z=z + 0.006)
    corners = [(px, py) for px, py in ((x0 + 0.65, y1 - 0.65), (x1 - 0.65, y1 - 0.65), (x1 - 0.65, y0 + 0.65),
                                       (x0 + 0.65, y0 + 0.65))
               if not any(a <= px <= c and b <= py <= d for a, b, c, d in clear)]       # (not in a door's way)
    for k, (px, py) in enumerate(corners[:plants]):
        name, turn = ("SM_Int_PottedPlantB", "SM_Int_PottedPlantC")[k % 2], rnd.uniform(0, 90)
        C.late("floor", (0.72, 0.72, 0.9), px, py, z, 0.0, lambda wx, wy, z_, yaw, name=name, turn=turn:
               C.a.prop(name, (wx, wy, z_), turn), (x0, y0, x1, y1))
    yb, yaw = (y1, 0.0) if front == "-y" else (y0, 180.0)
    for k, f in enumerate((0.18, 0.82, 0.32, 0.68)[:frames]):     # (the middle of a wall is often a door)
        name = ("SM_Int_Frame", "SM_Int_Painting")[k % 2]
        C.late("calendar", (0.78 if k % 2 == 0 else 0.62, 0.045, 0.5), x0 + w * f, yb, z + 2.0, yaw,
               lambda wx, wy, z_, wyaw, name=name: C.a.prop(name, (*K.wall_point(wx, wy, wyaw, 0.002, z_)[:2], z_ - 0.25),
                                                            wyaw), (x0, y0, x1, y1))
    for k in range(banners):
        pennants(C, x0 + w * (k + 1) / (banners + 1), (y0 + y1) / 2, zc, k, (x0, y0, x1, y1))


def pennants(C, x, y, zc, k, room):
    """Five dorm pennants on a rod under the ceiling (lower, on wires, where beams run)."""
    def build(wx, wy, z, yaw):
        with C.nc.at((wx, wy, z), rot=yaw):
            C.nc.box((0, 0, -0.1), (1.8, 0.04, 0.04), K.METAL)
            for j in range(5):
                C.nc.box((-0.65 + j * 0.4 - 0.15, 0, -0.37), (0.3, 0.012, 0.5),
                         ("M_AcademyRed", "M_AcademyYellow", "M_AcademyBlue")[(j + k) % 3])
            for sx in (-0.7, 0.7):
                C.nc.box((sx, 0, (zc - z - 0.08) / 2), (0.01, 0.01, zc - z + 0.08), K.METAL)
    C.late("banner", (1.9, 0.04, 0.62), x, y, zc, 0.0, build, room)


def cross_banner(C, u, a, b, ba, bb, zc, drop, mat, along, room, trim=None):
    """Dorm banner on a rod right across a corridor (from a to b), the cloth from ba to bb. along = the corridor's
    direction ('x' | 'y'), u = the position along it."""
    L, m = b - a, (a + b) / 2

    def build(wx, wy, z, yaw):
        with C.nc.at((wx, wy, z), rot=yaw):
            C.nc.box((0, 0, -0.16), (L, 0.04, 0.04), K.METAL)
            C.nc.box(((ba + bb) / 2 - m, 0, -0.18 - (drop - 0.18) / 2), (bb - ba, 0.02, drop - 0.18), mat)
            if trim:
                C.nc.box(((ba + bb) / 2 - m, 0, -drop - 0.01), (bb - ba, 0.03, 0.04), trim)
    x, y, yaw = (u, m, 90.0) if along == "x" else (m, u, 0.0)
    C.late("banner", (L - 0.08, 0.04, drop + 0.03), x, y, zc, yaw, build, room)


def fill_walls(C, x0, y0, x1, y1, z, walls, kind="cabinet", seed=0, margin=1.3, h=None, deco=True):
    """Built-in storage runs along the given free walls of a room (keeps `margin` free at both ends for doors)."""
    for k, sd in enumerate(walls):
        if sd in ("-y", "+y"):
            a, b, wc = x0 + margin, x1 - margin, (y0 if sd == "-y" else y1)
        else:
            a, b, wc = y0 + margin, y1 - margin, (x0 if sd == "-x" else x1)
            if abs(wc - 37.77) < 0.01:
                wc += 0.02                      # (the arena drum bulges 2 cm through the wing's end lining)
        if b - a > 0.8:
            wall_unit(C, sd, wc, a, b, kind, z=z, seed=seed + k, h=h, deco=deco)


# room kinds for the repeated upper floors: mostly instanced catalog furniture
def room_lite(C, x0, y0, x1, y1, kind, name, cam, seed, z, win=None, wl=(), extra_win=(), door_side="-x",
              zc=None, win_top=None, recess=None, sill=None):
    mark = C.mark()
    rnd = random.Random(seed)
    # doorways already cut in this room's walls (local): things set against a wall keep clear of them
    doors_l = []
    for on, px, py, dwid in DTL._doors_on(C.a, *C.F.rect(x0, y0, x1, y1), z):
        lx, ly = C.F.inv(px, py)
        sd = min((abs(ly - y0), "-y"), (abs(ly - y1), "+y"), (abs(lx - x0), "-x"), (abs(lx - x1), "+x"))[1]
        doors_l.append((sd, lx if sd in ("-y", "+y") else ly, dwid))

    def clear_of_doors(side, u, half, gap=0.25):
        return all(not (sd == side and abs(u - du) < dw_ / 2 + half + gap) for sd, du, dw_ in doors_l)

    door_zones = []          # 1.3 m deep in front of every door (its swing and the way in): nothing stands there
    for sd, du, dw_ in doors_l:
        a_, b_ = du - dw_ / 2 - 0.3, du + dw_ / 2 + 0.3
        door_zones.append({"-y": (a_, y0, b_, y0 + 1.3), "+y": (a_, y1 - 1.3, b_, y1),
                           "-x": (x0, a_, x0 + 1.3, b_), "+x": (x1 - 1.3, a_, x1, b_)}[sd])

    def in_door_zone(px, py, m=0.0):
        return any(a_ - m <= px <= c_ + m and b_ - m <= py <= d_ + m for a_, b_, c_, d_ in door_zones)

    def free_u(side, u, half, lo, hi):
        """u, or the nearest position on that wall (within lo..hi) that keeps clear of its doors."""
        for k in range(0, 80):
            for cand in ((u + 0.25 * k, u - 0.25 * k) if k else (u,)):
                if lo + half <= cand <= hi - half and clear_of_doors(side, cand, half):
                    return cand
        return u
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    w, d = x1 - x0, y1 - y0
    floor = {"lab": "M_IntTileBlue", "store": "M_IntLinoleum", "trophy": K.MARBLEFLOOR, "art": "M_IntLinoleum",
             "club": "M_IntWoodFloor", "staff": "M_IntCarpetBlue", "library": "M_IntCarpetRed"}.get(kind, "M_IntWoodFloor")
    C.floor(x0, y0, x1, y1, floor, z=z, planks=floor == "M_IntWoodFloor")
    style = {"store": "service", "trophy": "palace", "staff": "office", "library": "office"}.get(kind, "japanese")
    room_base(C, x0, y0, x1, y1, seed, style, win=win, wl=wl, z=z, extra_win=extra_win, lights=(2, 2),
              zc=zc, win_top=win_top, recess=recess, z_up=(win_top + 0.1) if win_top else None,
              hung=False, grid=None, wains=K.WOOD if kind not in ("store", "trophy") else BLUE_T, sill=sill,
              drape="roller",
              drape_mat=("M_IntFabricBlue", "M_IntFabricRed", "M_IntFabricGreen", "M_IntFabricBeige")[seed % 4],
              clear=[{"-x": (x0, y0, x0 + 0.6, y1), "+x": (x1 - 0.6, y0, x1, y1), "-y": (x0, y0, x1, y0 + 0.6),
                      "+y": (x0, y1 - 0.6, x1, y1)}[door_side]] + door_zones)
    dw = -1 if door_side == "-x" else 1                  # the furniture keeps away from the door wall
    xa, xb = (x0 + 1.4, x1 - 0.6) if dw < 0 else (x0 + 0.6, x1 - 1.4)
    if door_side in ("-y", "+y"):
        xa, xb = x0 + 0.6, x1 - 0.6
    wall_far = "+x" if dw < 0 else "-x"
    # the board (and the teacher's desk) keep to the part of the front wall without door or window
    ba, bb = max(C.wall_runs("-y", y0, x0 + 0.3, x1 - 0.3, z + 0.7, z + 2.3, 0.2), key=lambda q: q[1] - q[0])
    bx, bw = (cx, min(4.5, w - 3.0)) if bb - ba > w - 0.7 else ((ba + bb) / 2, min(4.5, bb - ba))
    if kind == "classroom":
        C.blackboard(bx, y0, z + 0.9, 180.0, bw, 1.2, [name, ("Test on Monday!", "Fusion summons",
                     "Spell speed 1 / 2 / 3", "Read chapter 5")[seed % 4]], size=0.12)
        C.prop("SM_Int_OfficeDesk", bx, y0 + 0.9, z, 0.0)
        C.prop("SM_Int_OfficeChair", bx + 1.6, y0 + 0.9, z, -90.0)
        C.prop("SM_Int_WallClock", bx, y0, z + 2.35, 180.0)
        cols = max(3, int((xb - xa) / 1.4))            # >= 0.84 m aisles between the desk columns
        for j in range(max(3, int((d - 4.4) / 1.25))):
            for i in range(cols):
                school_desk(C, xa + (xb - xa) * (i + 0.5) / cols, y0 + 2.8 + j * 1.25, seed * 50 + j * 7 + i, z=z,
                            things=rnd.random() < 0.6)
        for k in range(3):
            C.prop("SM_Int_Cabinet", xa + 0.8 + k * 1.25, y1 - 0.33, z, 0.0)
        C.poster(cx, y1, z + 1.6, 0.0, 1.6, 0.7, K.POSTERS[seed % 4], "CLASS NEWS", size=0.07)
    elif kind == "lab":
        for j in range(max(2, int((d - 3.5) / 2.6))):
            yb = y0 + 2.4 + j * 2.6
            C.box(xa + 0.3, yb - 0.5, z, xb - 0.3, yb + 0.5, z + 0.9, "M_IntWood", mats={"+z": "M_IntBlack"})
            C.box(xa + 0.35, yb - 0.12, z + 0.9, xa + 0.85, yb + 0.12, z + 0.93, "M_IntSteelBlue", nc=True)
            for i in range(int((xb - xa - 0.6) / 1.0)):
                for sy in (-1, 1):
                    C.prop("SM_Int_Stool", xa + 0.9 + i * 1.0, yb + sy * 0.9, z, rnd.uniform(-20, 20), 0.75)
                if i % 2 == 0:
                    _flask(C, xa + 0.9 + i * 1.0, yb + rnd.uniform(-0.2, 0.2), z + 0.9,
                           ("M_IntFlaskGlow", "M_IntFabricPurple", "M_IntFabricOrange")[(i + j) % 3])
        C.blackboard(bx, y0, z + 0.9, 180.0, bw, 1.2, [name, "Safety first: goggles ON"], size=0.12)
        C.prop("SM_Int_Vitrine", xa + 1.1, y1 - 0.36, z, 0.0)
        C.dt("coat_hooks", x1 if dw < 0 else x0,
             C.wall_spot(wall_far, x1 if dw < 0 else x0, y1 - 1.6, 0.55, y0 + 0.3, y1 - 0.3, z + 0.8, z + 1.9) or y1 - 1.6, z + 1.75, WALL_YAW[wall_far], 4, "white", 3, seed)
    elif kind == "club":
        nr, nc_ = max(1, int((d - 3.4) / 3.2)), max(1, int((xb - xa) / 3.6))
        for k in range(nr):
            for i in range(nc_):
                tx, ty = xa + (xb - xa) * (i + 0.5) / nc_, y0 + 2.4 + k * 3.2
                dining(C, tx, ty, 0.0, chairs=6, length=1.4, z=z, seed=seed + k)
                C.dt("card_spread", tx - 0.4, ty, z + 0.744, 0.0, 5, seed + k + i)
                C.dt("deck_box", tx + 0.5, ty, z + 0.744, 20.0, ("M_IntFabricRed", "M_IntFabricBlue")[(k + i) % 2])
        for k in range(max(1, int((xb - xa) / 8.0))):
            sx_ = xa + (xb - xa) * (k + 0.5) / max(1, int((xb - xa) / 8.0))
            C.prop("SM_Int_SofaB", sx_, y1 - 0.5, z, 0.0)
            C.prop("SM_Int_CoffeeTableB", sx_, y1 - 1.5, z, 0.0)
            C.prop("SM_Int_Armchair", sx_ + 1.6, y1 - 1.6, z, 120.0)
        if w > 14:
            C.prop("SM_VendingMachine", xb - 0.5, y0 + 0.5, z, 0.0)
            C.prop("SM_VendingMachine", xb - 1.65, y0 + 0.5, z, 0.0)
        for k in range(2):
            C.prop("SM_Int_DisplayShelves", xb - 0.2, y0 + 1.5 + k * 1.1, z, -90.0 if dw < 0 else 90.0)
        C.poster(free_u("-y", cx, 0.7, x0, x1), y0, z + 1.6, 180.0, 1.4, 0.9, K.POSTERS[seed % 4], name, size=0.08)
        C.clutter(x0, y0, x1, y1, "dorm", 4, seed, clear=[(cx - 2.0, y0, cx + 2.0, y1)] + door_zones, z=z)
    elif kind == "art":
        ni_ = max(3, int((xb - xa - 0.6) / 1.8))
        for j in range(max(2, int((d - 4.0) / 2.6))):
            for i in range(ni_):
                ex, ey = xa + 0.8 + i * (xb - xa - 1.6) / (ni_ - 1), y0 + 2.4 + j * 2.6
                with C.at(ex, ey, z, rnd.uniform(-20, 20)):
                    C.nc.beam((-0.3, 0.15, 0.0), (0.0, 0.0, 1.7), 0.03, 0.03, "M_IntWood")
                    C.nc.beam((0.3, 0.15, 0.0), (0.0, 0.0, 1.7), 0.03, 0.03, "M_IntWood")
                    C.nc.beam((0.0, -0.35, 0.0), (0.0, 0.0, 1.6), 0.03, 0.03, "M_IntWood")
                    C.nc.box((0, 0.03, 1.15), (0.6, 0.03, 0.8), K.POSTERS[(i + j) % 4],
                             mats={"+y": "M_IntWood"})            # (free standing: the back is the stretcher)
                C.prop("SM_Int_Stool", ex, ey - 0.8, z, 0.0, 0.75)
        dining(C, cx, y1 - 1.6, 0.0, chairs=4, length=1.4, z=z)
        if clear_of_doors("-y", xb - 0.6, 0.6, 0.6):
            C.prop("SM_Int_Chalkboard", xb - 0.6, y0 + 0.75, z, -30.0)
        C.prop("SM_Int_Bust", cx, y1 - 1.6, z + 0.744, 180.0)
        for k in range(max(1, int((xb - xa) / 6.0))):               # paint tables + plaster casts on plinths
            px = xa + 2.0 + k * 6.0
            with C.at(px, y1 - 3.2, z + 0.74, 0.0):
                C.mb.box((0, 0, 0.002), (1.6, 0.8, 0.004), "M_IntPaper")
            C.box(px - 0.85, y1 - 3.65, z, px + 0.85, y1 - 2.75, z + 0.74, "M_IntWood")
            for j in range(4):
                C.nc.cylinder(C.P(px - 0.6 + j * 0.3, y1 - 3.2, z + 0.744), 0.05, 0.12, K.POSTERS[j], seg=8)
            plinth_bust(C, px + 2.6, y1 - 3.2, 180.0, z=z)
        for k in range(int((xb - xa) / 1.2)):                         # canvases leaning on the walls
            if not clear_of_doors("-y", xa + 0.5 + k * 1.2, 0.35, 0.6) or xa + 0.5 + k * 1.2 > xb - 2.85:
                continue                                              # (not across a doorway / its swing)
            with C.at(xa + 0.5 + k * 1.2, y0 + 0.12, z, 180.0):
                C.nc.box((0, 0.0, 0.45), (0.7, 0.03, 0.9), K.POSTERS[k % 4] if k % 2 else "M_IntPaper")
        for k in range(2):
            if clear_of_doors("-y", xb - 1.55 - k * 0.6, 0.3, 0.6):
                C.prop("SM_Int_Shelves", xb - 1.55 - k * 0.6, y0 + 0.2, z, 180.0)
        C.prop("SM_Int_PlanterBox", cx + 2.0, y1 - 0.8, z, 0.0)
        for k in range(int((xb - xa) / 2.0)):
            if door_side in ("-y", "+y") and C.wall_free("-y", y0, xa + 1.0 + k * 2.0, 0.4, z + 1.7, z + 2.3):
                C.prop("SM_Int_Frame", xa + 1.0 + k * 2.0, y0, z + 1.7, 180.0)
    elif kind == "staff":
        for k in range(max(2, int((d - 3.0) / 2.2))):
            for (xd, yaw) in ((cx - 0.48, -90.0), (cx + 0.48, 90.0)):
                C.prop("SM_Int_OfficeDesk", xd, y0 + 1.8 + k * 2.2, z, yaw)
                C.prop("SM_Int_OfficeChair", xd - 0.95 if yaw < 0 else xd + 0.95, y0 + 1.8 + k * 2.2, z, -yaw)
                if k == 0:
                    on_top(C, xd, y0 + 1.8 + k * 2.2, z + 0.788, yaw, 1.6, 0.7, "office", seed + k + (yaw > 0))
        for k in range(3):
            C.prop("SM_Int_Cabinet", xb - 0.33, y0 + 1.0 + k * 1.25, z, -90.0 if dw < 0 else 90.0)
        C.poster(cx, y1, z + 1.6, 0.0, 1.6, 0.8, K.POSTERS[seed % 4], name, size=0.07)
        C.late("floor", (0.72, 0.72, 0.9), xb - 0.4, y1 - 0.45, z, 0.0,
               lambda wx, wy, z_, yaw: C.a.prop("SM_Int_PottedPlantB", (wx, wy, z_), 0.0), (x0, y0, x1, y1))
    elif kind == "library":
        nj, ni = min(6, max(2, int((d - 4.0) / 1.6))), min(8, int((xb - xa) / 1.4))
        for j in range(nj):
            for i in range(ni):
                shelf_prop(C, "SM_Int_Bookshelf", xa + 0.7 + i * 1.4, y0 + 1.6 + j * 1.6, 180.0 if j % 2 else 0.0,
                           seed * 10 + j * 3 + i, z=z, fill=0.25 if nj * ni > 24 else 0.35, back=False)
        for k in range(max(0, int((d - 4.0 - nj * 1.6) / 2.6))):
            for tx in ((cx,) if w < 14 else (xa + (xb - xa) * 0.25, xa + (xb - xa) * 0.75)):
                ty = y0 + 2.2 + nj * 1.6 + k * 2.6
                dining(C, tx, ty, 0.0, chairs=6, length=1.6, z=z)
                reading_lamp(C, tx - 0.5, ty, z + 0.74)
                C.dt("book_stack", tx + 0.4, ty, z + 0.74, 0.0, 3, k)
        for k in range(int((xb - xa) / 1.3) if (w > 14 and win) else 0):      # carrels under the windows
            if abs(xa + 0.65 + k * 1.3 - cx) < 1.75:
                continue                                                      # (the big table stands there)
            C.prop("SM_Int_SchoolDesk", xa + 0.65 + k * 1.3, y1 - 0.5, z, 0.0, SD)
            C.prop("SM_Int_SchoolChair", xa + 0.65 + k * 1.3, y1 - 1.0, z, 180.0, SD)
        dining(C, cx, y1 - 1.5, 0.0, chairs=6, length=1.6, z=z)
        reading_lamp(C, cx + 0.4, y1 - 1.5, z + 0.74)
        pw = 2.6 if C.wall_spot("+y", y1, cx, 1.35, x0, x1, z + 2.1, z + 2.5, 0.08) else 1.4
        C.plate(C.wall_spot("+y", y1, cx, pw / 2 + 0.02, x0, x1, z + 2.1, z + 2.5, 0.08) or cx, y1, z + 2.3, 0.0, name, w=pw,
                h=0.24, mat=NAVY_T)
    elif kind == "trophy":
        for j in range(max(2, int((d - 3.0) / 3.0))):
            for i in range(2):
                vx, vy = xa + (xb - xa) * (0.25 + 0.5 * i), y0 + 2.0 + j * 3.0
                C.prop("SM_Int_Vitrine", vx, vy, z, 0.0 if j % 2 else 180.0)
                trophy(C, vx - 0.4, vy, z + 0.915, 1.0)
                trophy(C, vx + 0.4, vy, z + 0.915, 1.2)
                card_fan(C, vx, vy, z + 1.375, 3)
        for k, col in enumerate(("M_AcademyRed", "M_AcademyYellow", "M_AcademyBlue")):
            bx = free_u("+y", xa + 1.0 + k * (xb - xa - 2.0) / 2, 0.75, x0, x1)
            banner(C.nc, C.P(bx, y1 - 0.1, min(z + 2.75, (zc or z + 3.3) - 0.32)), C.F.yaw(0.0), 1.0, 1.4, col)
        plinth_bust(C, cx, y1 - 1.2, 180.0, z=z)
        C.plate(cx, y0, z + 2.42, 180.0, name, w=2.6, h=0.26, mat=NAVY_T)
    else:   # store: racks through the whole depth (keeping the camera end free), stocked
        # Rows 2.0 m apart leave 1.48 m aisles between the 0.52 m deep racks; they alternate between two fronts
        # facing each other and two backs.  Stock on the floor stands squarely against ONE rack face per aisle
        # (cartons at the back of the odd rows, loose stock at the front of the even rows) and never in the
        # strip behind the first row, so every aisle and every rack face keeps >= 0.9 m for the 0.76 m capsule.
        # (Stock thrown anywhere between the racks - a trash bag or a suitcase across an aisle - shut off whole
        # aisles.)  An archive keeps its filing cabinets along the -y wall: the racks start further in.
        r0 = 1.8 if ("ARCHIVE" in name.upper() and door_side in ("-x", "+x")) else 1.2
        n_rows = max(2, int((d - 3.4 - (r0 - 1.2)) / 2.0) + 1)
        stock = {"SM_Int_Box": (0.2, 0.27), "SM_Int_Suitcase": (0.81, 0.13), "SM_Int_Bucket": (0.11, 0.1),
                 "SM_Int_TrashBag": (0.27, 0.24)}       # footprint half sizes (x, y) of the catalog props

        ni = min(7, int((xb - xa) / 1.15))
        row_x = (xa + 0.04, xa + 0.6 + (ni - 1) * 1.15 + 0.56)        # x span of a row of racks

        def against(prop, x, ry, yaw):
            """Stand a floor item squarely against the +y face of the rack row at ry, inside the row's span."""
            hx, hy = stock[prop]
            a = math.radians(yaw)
            ex, ey = hx * abs(math.cos(a)) + hy * abs(math.sin(a)), hx * abs(math.sin(a)) + hy * abs(math.cos(a))
            C.prop(prop, min(max(x, row_x[0] + ex), row_x[1] - ex), ry + 0.28 + ey, z, yaw)
        nl = 0
        for j in range(n_rows):
            ry = y0 + r0 + j * 2.0
            for i in range(ni):
                rx = xa + 0.6 + i * 1.15
                shelf_prop(C, "SM_Int_SteelShelves", rx, ry, 0.0 if j % 2 else 180.0,
                           seed * 7 + j * 5 + i, z=z, fill=0.7, kind="store")
                if j % 2 and (i + j) % 3 == 0:          # carton at the back of the rack, short side out
                    against("SM_Int_Box", rx, ry, 90.0 + rnd.uniform(-6.0, 6.0))
                elif j % 2 == 0 and (i + j) % 3 == 1:   # loose stock at its front, long side along the aisle
                    prop = ("SM_Int_Suitcase", "SM_Int_TrashBag", "SM_Int_Bucket", "SM_Int_Box")[nl % 4]
                    against(prop, rx + rnd.uniform(-0.2, 0.2), ry,
                            (90.0 if prop == "SM_Int_Box" else 0.0) + rnd.uniform(-6.0, 6.0))
                    nl += 1
        C.prop("SM_Int_Ladder", xb - 0.6, y1 - 0.4, z, 0.0)
        C.prop("SM_Int_Box", xa + 0.2, y1 - 0.4, z, 15.0)
    zc_ = zc or z + 3.3
    free = ("-y", "+y") if door_side in ("-x", "+x") else ("-x", "+x")
    if kind in ("art", "trophy", "club", "staff", "library"):
        walls_ = free if kind == "trophy" else (free[:1] if kind == "club" else free[1:])
        fill_walls(C, x0, y0, x1, y1, z, walls_, "cabinet", seed, h=0.78, deco=kind != "trophy")
    zone_dress(C, x0, y0, x1, y1, z, zc_, seed, rug=kind not in ("lab", "store", "classroom"),
               plants=0 if kind == "store" else 2,
               frames=0 if kind in ("store", "classroom", "trophy") else 3,       # (trophy: the dorm banners hang there)
               banners=2 if kind in ("club", "trophy", "art", "library") else 0,
               inset=(0.06, 0.08) if kind in ("art", "trophy", "club") else None, clear=door_zones)
    if kind == "art":
        art_wall(C, free[0], y0 if free[0] == "-y" else x0, (x0 if free[0] == "-y" else y0) + 1.2,
                 (x1 if free[0] == "-y" else y1) - 1.2, z, seed)
    if kind == "trophy":
        for k in range(int((x1 - x0 if free[0] == "-y" else y1 - y0) / 1.6)):
            u = (x0 if free[0] == "-y" else y0) + 0.8 + k * 1.6
            px, py = (u, y0) if free[0] == "-y" else (x0, u)
            if C.wall_free(free[0], y0 if free[0] == "-y" else x0, u, 0.4, z + 1.7, z + 2.3):
                C.prop("SM_Int_Frame", px, py, z + 1.7, 180.0 if free[0] == "-y" else 90.0)
    if kind == "store" and "ARCHIVE" in name.upper():   # filing cabinets down the free wall
        wall = free[0]
        for k in range(int(((x1 - x0) if wall in ("-y", "+y") else (y1 - y0)) / 1.25) - 1):
            u = (x0 if wall in ("-y", "+y") else y0) + 1.0 + k * 1.25
            px, py = ((u, y0 + 0.3) if wall == "-y" else (u, y1 - 0.3) if wall == "+y"
                      else (x0 + 0.3, u) if wall == "-x" else (x1 - 0.3, u))
            C.prop("SM_Int_Drawers", px, py, z, {"-y": 180.0, "+y": 0.0, "-x": 90.0, "+x": -90.0}[wall])
    # (no loose stock on the floor between the store racks: boxes and bags there closed the way round the racks
    # to the back of the room for the player's capsule - Tools/world/check_reachability.py)
    C.npc_clear(mark, x0, y0, x1, y1, (cx, cy), 0.0, ("slifer", "ra", "obelisk", "white")[seed % 4], 1.0, z=z)
    C.cam(cam, (x1 - 0.6 if dw < 0 else x0 + 0.6, y1 - 0.6, z + 1.65), (cx, y0 + 0.8, z + 0.8), 17)


PAV_PLANS = {   # per storey: west row U1 U2 U3 U5 U6, east row V1 V2 V3 V4 V5 (kind, name)
    3: [("classroom", "CLASSROOM {y}-I"), ("lab", "PHYSICS LAB"), ("classroom", "CLASSROOM {y}-J"),
        ("art", "ART ROOM"), ("library", "LIBRARY ANNEX"),
        ("classroom", "CLASSROOM {y}-K"), ("lab", "BIOLOGY LAB"), ("classroom", "CLASSROOM {y}-L"),
        ("staff", "STAFF ROOM 3F"), ("club", "CARD DESIGN CLUB")],
    4: [("club", "DUEL RESEARCH CLUB"), ("classroom", "SEMINAR ROOM A"), ("classroom", "SEMINAR ROOM B"),
        ("trophy", "DORM-RANK TROPHY FLOOR"), ("store", "ARCHIVE"),
        ("lab", "CHEMISTRY LAB 2"), ("club", "CALLIGRAPHY CLUB"), ("classroom", "SEMINAR ROOM C"),
        ("art", "PHOTO CLUB"), ("staff", "GUIDANCE OFFICE")],
    5: [("store", "ATTIC STORAGE"), ("club", "DRAMA CLUB"), ("store", "COSTUME STORE"),
        ("trophy", "HALL OF CHAMPIONS"), ("art", "ART STUDIO"),
        ("club", "LIGHT MUSIC CLUB"), ("store", "PROP STORE"), ("club", "GAME CLUB"),
        ("store", "FESTIVAL STORE 2"), ("art", "PAINTING STUDIO")],
}


def _pav_storeys(C, s):
    """Pavilion storeys 3F-5F behind the upper window rows; the stair core continues up from 2F."""
    side = "EAST" if s > 0 else "WEST"
    cx0, cx1 = EB_CX
    zl = UF
    for lvl, (z, top, wz) in zip((3, 4, 5), PAV_FLOORS):
        stair_core(C, zl, z)
        zl = z
        h, sill = top - z, wz - z
        last = lvl == 5
        # slab (the stair well stays open below every storey) and the ceiling of the attic storey
        for (a, b, c, d) in ((88.0, -40.0, 114.0, -8.4), (88.0, -5.55, 114.0, 50.0), (88.0, -8.4, 104.8, -5.55),
                             (109.8, -8.4, 114.0, -5.55)):
            C.box(a, b, z - 0.2, c, d, z, "M_AcademyWall", mats={"+z": K.MARBLEFLOOR, "-z": K.CEIL})
        if last:
            C.box(88.0, -40.0, top, 114.0, 50.0, PAV_ROOF, "M_AcademyWall", mats={"-z": K.CEIL})
        kw = dict(inner=IN_WALL, base=BLUE_T)

        def UW(c):
            return WIN(c, 1.7, sill, sill + (ATTIC_WIN_H if last else 2.5))
        outer = [y for _, y in win_pos((114.0, -40.0), (114.0, 50.0), 26, 1.7)]
        fc_s = [y for _, y in win_pos((88.0, 2.0), (88.0, -40.0), 12, 1.7)]
        fc_n = [y for _, y in win_pos((88.0, 50.0), (88.0, 28.0), 6, 1.7)]
        tower = [K.Door(13.0, 1.8, 2.4, "glass", double=True, trim=K.TRIM_GOLD, trim_in=K.TRIM_GOLD)] if lvl == 3 else []
        C.wall((88.0, -40.0), (114.0, -40.0), z, h, 0.5, "M_AcademyWall", ops=[UW(3.0), UW(23.0)] + tower, **kw)
        C.wall((114.0, 50.0), (88.0, 50.0), z, h, 0.5, "M_AcademyWall", ops=[UW(3.0), UW(23.0)] + tower, **kw)
        C.wall((114.0, -39.5), (114.0, 49.5), z, h, 0.5, "M_AcademyWall", ops=[UW(y + 39.5) for y in outer], **kw)
        C.wall((88.0, 49.5), (88.0, 28.0), z, h, 0.5, "M_AcademyWall", ops=[UW(49.5 - y) for y in fc_n], **kw)
        C.wall((88.0, 28.0), (88.0, 2.0), z, h, 0.5, IN_WALL,
               ops=[] if last else [K.Door(28.0 - 4.7, 2.4, 2.7, None, trim=K.TRIM_GOLD, trim_in=K.TRIM_GOLD)], **kw)
        C.wall((88.0, 2.0), (88.0, -39.5), z, h, 0.5, "M_AcademyWall", ops=[UW(2.0 - y) for y in fc_s], **kw)
        kw = dict(base=BLUE_T, trim=K.TRIM_WOOD, trim_in=K.TRIM_WOOD)
        opsw = [_door(y, st, y + 39.5) for y, st in EBU_DOORS_W]
        opsw.append(K.Door(4.7 + 39.5, 3.6, 2.6 if last else 2.7, None, trim=K.TRIM_GOLD, trim_in=K.TRIM_GOLD))
        C.wall((cx0, -39.5), (cx0, 49.5), z, h, 0.25, IN_WALL, inner=IN_WALL, ops=opsw, **kw)
        C.wall((cx1, 49.5), (cx1, -39.5), z, h, 0.25, IN_WALL, inner=IN_WALL,
               ops=[_door(y, st, 49.5 - y) for y, st in EBU_DOORS_E], **kw)
        for (ya, yb) in ((-25.825, -25.575), (-12.425, -12.175), (2.15, 2.4), (7.0, 7.25), (28.0, 28.25)):
            C.box(EB_WX[0], ya, z, EB_WX[1], yb, top, IN_WALL)
        for (ya, yb) in ((-25.669, -25.419), (-8.7, -8.45), (-1.912, -1.662), (11.66, 11.91), (28.63, 28.88)):
            C.box(EB_EX[0], ya, z, EB_EX[1], yb, top, IN_WALL)
        yr = {3: "3", 4: "3", 5: "3"}[lvl]
        plan = [(k, n.format(y=yr)) for k, n in PAV_PLANS[lvl]]
        wslots = [EBU_W[k] for k in ("U1", "U2", "U3", "U5", "U6")]
        eslots = [EBU_E[k] for k in ("V1", "V2", "V3", "V4", "V5")]
        signs = {}
        for (a, b), (kind, name) in zip(wslots + eslots, plan):
            west = (a, b) in wslots
            dl = [y for y, _ in (EBU_DOORS_W if west else EBU_DOORS_E) if a < y < b]
            if dl:
                signs[(dl[0], "W" if west else "E")] = name
        signs[(-4.0, "E")] = f"STAIRS  {lvl - 1}F / {lvl + 1}F" if not last else f"STAIRS  {lvl - 1}F"
        zc = _corridor(C, s, z, EBU_DOORS_W, EBU_DOORS_E, signs, up=True, reserve_w=[(17.2, 22.8)],
                       reserve_e=[(17.8, 22.6)], lvl=lvl, top=top)
        C.wainscot((cx0, 49.5), (cx0, -39.5), z, 0.9, BLUE_T,
                   gaps=[(49.5 - y - 0.62, 49.5 - y + 0.62) for y, _ in EBU_DOORS_W] + [(44.8 - 1.9, 44.8 + 1.9)])
        C.wainscot((cx1, -39.5), (cx1, 49.5), z, 0.9, BLUE_T,
                   gaps=[(y + 39.5 - 1.02, y + 39.5 + 1.02) for y, _ in EBU_DOORS_E])
        C.lockers(cx0 + 0.24, 20.0, 90.0, 12, z=z)
        C.lockers(cx1 - 0.24, 20.2, -90.0, 10, z=z)
        C.cam(f"pav{side[0]}_{lvl}f_corridor", (101.0, 48.8, z + 1.7), (101.0, -10.0, z + 1.1), 18)
        tag = ("cl", "lab", "cl", "art", "lib", "cl", "lab", "cl", "st", "club")
        for i, ((a, b), (kind, name)) in enumerate(zip(wslots + eslots, plan)):
            west = i < 5
            xa_, xb_ = EB_WX if west else EB_EX
            wl = wins(EB_WIN_WU if west else EB_WIN_E, a, b)
            ew = [("+y" if b > 40 else "-y", [91.0 if west else 111.0])] if (b > 40 or a < -39) else []
            room_lite(C, xa_, a, xb_, b, kind, name, f"pav{side[0]}_{lvl}f_{name.lower().replace(' ', '_')}",
                      100 * lvl + 7 * i + (s > 0), z, win="-x" if west else "+x", wl=wl, extra_win=ew,
                      door_side="+x" if west else "-x", zc=min(z + 3.3, top - 0.05), win_top=wz + (ATTIC_WIN_H if last else 2.5),
                      recess=() if last else None, sill=sill if last else None)
        # gallery to the wing (3F, 4F) / a reading nook (5F); stair landing
        y0, y1 = EBU_W["U4"]
        C.floor(EB_WX[0], y0, EB_WX[1], y1, "M_IntWoodFloor", z=z, planks=True)
        room_base(C, EB_WX[0], y0, EB_WX[1], y1, 23 + lvl, "school", z=z, zc=zc, lights=(2, 1), ac=False, recess=(),
                  wains=BLUE_T, hung=False, grid=None)
        for x in (91.0, 96.0):
            C.prop("SM_Int_Painting", x, y1, z + 1.5, 0.0)
        C.prop("SM_Int_Bench", 93.5, y1 - 0.3, z, 180.0)
        C.prop("SM_Int_PottedPlantB", 89.0 if not last else 93.5, y0 + 0.4, z, 0.0)
        x0, x1 = EB_EX
        y0, y1 = EBU_E["ES"]
        for (a, b, c, d) in ((x0, y0, 104.8, y1), (104.8, -5.55, x1, y1), (109.8, y0, x1, -5.55)):
            C.floor(a, b, c, d, K.TILE, z=z)
        room_base(C, x0, y0, x1, y1, 24 + lvl, "school", z=z, win="+x", wl=wins(EB_WIN_E, y0, y1, 0.3),
                  lights=(0, 0), grid=None, recess=(), zc=top, ceil=False, clear=[(x0, y0, 109.8, y1)], wains=BLUE_T,
                  sill=sill if last else None)
        stair_rail(C, 104.8, -5.55, z, 109.8, -5.55, z)
        stair_rail(C, 109.8, -5.55, z, 109.8, -7.0, z)
        if last:
            stair_rail(C, 104.8, -7.0, z, 109.8, -7.0, z)
        C.pendant(111.8, -4.2, top, "lamp")
        C.prop("SM_Int_Bench", 112.9, -6.4, z, -90.0)
        C.prop("SM_Int_PottedPlantB", 113.0, y1 - 0.45, z, 0.0)
        C.bulletin(107.3, y1, z + 1.1, 0.0, 2.4, 1.0, f"{lvl}F NOTICES", seed=lvl)
        C.wtext(f"{lvl}F", 103.27, -5.3, z + 2.0, 90.0, 0.3, (0.1, 0.2, 0.55))
        zone_dress(C, 109.9, y0, x1, y1, z, top, 30 + lvl, rug=True, plants=1, frames=1, banners=0)
        for u in (-7.9, -6.4, -4.9, -3.4):            # cased beams under the stair-hall ceiling (on 3F / 4F not
                                                      # across the well: the next flight climbs through there)
            for (ba, bb) in ((x0, 104.8), (109.8, x1)) if -8.4 < u < -5.55 and not last else ((x0, x1),):
                C.box(ba, u - 0.12, top - 0.3, bb - (0.3 if bb == x1 else 0.0), u + 0.12, top, K.WOOD, nc=True)   # (not across the stairwell)
        wall_unit(C, "-y", y0, 110.0, 113.3, "cabinet", z=z, seed=36 + lvl)
        C.prop("SM_Int_Vitrine", 111.7, y1 - 0.36, z, 0.0) if lvl == 5 else None
        for x in ((105.0, 108.6) if last else (105.0,)):       # (elsewhere the half landing covers the second)
            C.prop("SM_Int_Frame", x, y0, z + 1.7, 180.0)
        C.cam(f"pav{side[0]}_stairs_{lvl}f", (x0 + 0.5, y1 - 0.35, z + 1.7), (111.5, y0 + 0.5, z + 0.7), 16)


def _wing_floors(C, s):
    """Wing storeys 3F / 4F behind the row-3 / row-4 windows: a corridor along the south facade (reached from
    the pavilion) and two halls each - the library annex reading hall, the art studio, the dorm-rank trophy
    gallery and the club hall."""
    side = "EAST" if s > 0 else "WEST"
    x_in, top = 34.6, 19.1
    ops_s, ops_n = [], []
    for k, zr in enumerate(ROWS[2:]):
        ops_s += [WIN(x - x_in, 1.7, zr - W_TOP, zr - W_TOP + 2.5) for x, _ in win_pos((40.0, WY0), (88.0, WY0), 14, 1.7)]
        ops_n += [WIN(88.0 - x, 1.7, zr - W_TOP, zr - W_TOP + 2.5) for x, _ in win_pos((88.0, WY1), (40.0, WY1), 14, 1.7)]
    C.wall((x_in, WY0), (88.0, WY0), W_TOP, top - W_TOP, 0.4, "M_AcademyWall", inner=IN_WALL, ops=ops_s, base=BLUE_T)
    C.wall((88.0, WY1), (x_in, WY1), W_TOP, top - W_TOP, 0.4, "M_AcademyWall", inner=IN_WALL, ops=ops_n, base=BLUE_T)
    C.box(37.27, WY0, top, 88.0, WY1, top + 0.3, "M_AcademyWall", mats={"-z": K.CEIL})
    C.box(37.27, WY0 + 0.4, W_TOP, 37.77, WY1 - 0.4, top, IN_WALL)
    plans = {3: (("library", "LIBRARY ANNEX - READING HALL"), ("art", "ART STUDIO")),
             4: (("trophy", "DORM-RANK TROPHY GALLERY"), ("club", "CLUB HALL"))}
    backs = {3: (("library", "LIBRARY STACKS"), ("art", "SCULPTURE ROOM")),
             4: (("store", "CHAMPIONS ARCHIVE"), ("club", "BOARD GAME ROOM"))}
    ym = 16.4                     # each 24 x 22 m hall is split: front room off the corridor, back room by the windows
    for lvl, (z, ztop, wz) in zip((3, 4), PAV_FLOORS[:2]):
        C.box(37.77, WY0 + 0.4, z - 0.2, 88.0, WY1 - 0.4, z, "M_AcademyWall", mats={"+z": K.MARBLEFLOOR, "-z": K.CEIL})
        cy0, cy1 = 2.4, 5.0
        h = ztop - z
        kw = dict(base=BLUE_T, trim=K.TRIM_WOOD, trim_in=K.TRIM_WOOD)
        C.wall((37.77, cy1), (88.0, cy1), z, h, 0.25, IN_WALL, inner=IN_WALL,
               ops=[K.Door(45.0 - 37.77, 1.8, 2.4, "academy_wood", double=True),
                    K.Door(75.0 - 37.77, 1.8, 2.4, "academy_wood", double=True)], **kw)
        C.box(63.875, cy1 + 0.25, z, 64.125, 27.6, ztop, IN_WALL)        # (on a pier between the north windows)
        C.floor(37.77, cy0, 88.0, cy1, "M_IntWoodFloor", z=z, planks=True)
        wl = [x for x, _ in win_pos((40.0, WY0), (88.0, WY0), 14, 1.7)]
        for x, _ in win_pos((40.0, WY0), (88.0, WY0), 14, 1.7)[:-1]:      # glazed notice cases on the piers
            xp = x + WING_PITCH / 2
            C.box(xp - 0.5, cy0, z + 1.25, xp + 0.5, cy0 + 0.08, z + 2.05, "M_IntCork", nc=True)
            C.box(xp - 0.4, cy0 + 0.081, z + 1.35, xp - 0.05, cy0 + 0.083, z + 1.85, "M_IntPaper", nc=True)
            C.box(xp + 0.05, cy0 + 0.081, z + 1.45, xp + 0.4, cy0 + 0.083, z + 1.95, K.POSTERS[int(xp) % 4], nc=True)
        room_base(C, 37.77, cy0, 88.0, cy1, 70 + lvl, "school", win="-y", wl=wl, z=z, win_top=wz + 2.5, wh=0.86,
                  z_up=wz + 2.6,
                  lights=(8, 1), hung=False, grid=None, wains=BLUE_T, ac=False)
        for k, x in enumerate(range(42, 88, 6)):
            C.prop("SM_Int_Frame", x, cy1, z + 1.6, 0.0)
            if k % 2 and abs(x + 3.0 - 45.0) > 2.0 and abs(x + 3.0 - 75.0) > 2.0:
                C.prop("SM_Int_Bench", x + 3.0, cy1 - 0.3, z, 0.0)
        # one plant (at the closed end by the arena): the second stood in the way from the pavilion stair into
        # this corridor - with the wall stub there it left 0.5 m, and 3F / 4F of the wing could not be reached
        zone_dress(C, 38.0, cy0, 88.0, cy1, z, z + 3.3, 40 + lvl, rug=False, plants=1, frames=0, banners=6)
        C.rug(39.0, 3.2, 87.0, 4.4, "M_IntFabricRed", K.TRIM_GOLD, z=z + 0.006)
        for xl in (56.5, 68.5, 80.5):                              # lockers + trophy cases along the hall wall
            C.lockers(xl, cy1 - 0.24, 0.0, 8, z=z)
        for xv in (40.5, 59.0, 71.3, 85.5):
            C.box(xv - 0.6, cy1 - 0.4, z, xv + 0.6, cy1, z + 0.9, "M_IntWoodDark")
            C.box(xv - 0.57, cy1 - 0.37, z + 0.9, xv + 0.57, cy1 - 0.03, z + 1.5, "M_IntGlassClear")
            for k in range(3):
                trophy(C, xv - 0.35 + k * 0.35, cy1 - 0.2, z + 0.9, 0.9)
        C.plate(45.0, cy1, z + 2.72, 0.0, plans[lvl][0][1], w=3.0, h=0.24)
        C.plate(75.0, cy1, z + 2.72, 0.0, plans[lvl][1][1], w=2.0, h=0.24)
        C.cam(f"wing{side[0]}_{lvl}f_corridor", (87.4, 2.9, z + 1.7), (50.0, 4.6, z + 1.0), 18)
        nwl = [x for x, _ in win_pos((88.0, WY1), (40.0, WY1), 14, 1.7)]
        for (xa, xb), (kind, name), (bk, bn) in zip(((37.77, 63.875), (64.125, 88.0)), plans[lvl], backs[lvl]):
            xm = (xa + xb) / 2
            C.wall((xa, ym), (xb, ym), z, h, 0.2, IN_WALL, inner=IN_WALL,
                   ops=[K.Door(2.6, 1.8, 2.4, "academy_wood", double=True)], **kw)
            back_label = f"wing{side[0]}_{lvl}f_{bn.split(' ')[0].lower()}"
            if bn == "LIBRARY STACKS":
                back_label += "_stacks"      # keep it distinct from the LIBRARY ANNEX camera
            room_lite(C.sub(0.0, 0.0, 0.0), xa, cy1 + 0.25, xb, ym, kind, name,
                      f"wing{side[0]}_{lvl}f_{name.split(' ')[0].lower().replace('-', '_')}", 300 + lvl * 10 + int(xa),
                      z, door_side="-y")
            room_lite(C.sub(0.0, 0.0, 0.0), xa, ym + 0.2, xb, 27.6, bk, bn,
                      back_label, 330 + lvl * 10 + int(xa),
                      z, win="+y", wl=[x for x in nwl if xa + 0.6 < x < xb - 0.6], door_side="-y", win_top=wz + 2.5)
            C.plate(xa + 2.6, ym, z + 2.6, 0.0, bn, w=2.4, h=0.22)


# ---------------------------------------------------------------------------- end pavilions: upper storey
def _end_block_upper(C, s):
    """Upper storey (floor UF) of an end pavilion, behind the row-2 windows: reached by the stair hall, more
    classrooms, the teachers' lounge, a study hall, storerooms and the gallery to the wing."""
    side = "EAST" if s > 0 else "WEST"
    z, h = UF, U_TOP - UF
    cx0, cx1 = EB_CX
    # floor slab (stair well left open) and the outer walls with the real row-2 windows
    for (a, b, c, d) in ((88.0, -40.0, 114.0, -7.0), (88.0, -5.55, 114.0, 50.0), (88.0, -7.0, 104.8, -5.55),
                         (109.8, -7.0, 114.0, -5.55)):
        C.box(a, b, EB_TOP, c, d, z, "M_AcademyWall", mats={"+z": K.MARBLEFLOOR, "-z": K.CEIL})
    kw = dict(inner=IN_WALL, base=BLUE_T)

    def UW(c):
        return WIN(c, 1.7, 0.9, 3.4)
    outer = [y for _, y in win_pos((114.0, -40.0), (114.0, 50.0), 26, 1.7)]
    fc_s = [y for _, y in win_pos((88.0, 2.0), (88.0, -40.0), 12, 1.7)]
    fc_n = [y for _, y in win_pos((88.0, 50.0), (88.0, 28.0), 6, 1.7)]
    C.wall((88.0, -40.0), (114.0, -40.0), z, h, 0.5, "M_AcademyWall", ops=[UW(3.0), UW(23.0)], **kw)
    C.wall((114.0, 50.0), (88.0, 50.0), z, h, 0.5, "M_AcademyWall", ops=[UW(3.0), UW(23.0)], **kw)
    C.wall((114.0, -39.5), (114.0, 49.5), z, h, 0.5, "M_AcademyWall", ops=[UW(y + 39.5) for y in outer], **kw)
    C.wall((88.0, 49.5), (88.0, 28.0), z, h, 0.5, "M_AcademyWall", ops=[UW(49.5 - y) for y in fc_n], **kw)
    C.wall((88.0, 28.0), (88.0, 2.0), z, h, 0.5, IN_WALL,
           ops=[K.Door(28.0 - 4.7, 2.4, 2.7, None, trim=K.TRIM_GOLD, trim_in=K.TRIM_GOLD)], **kw)
    C.wall((88.0, 2.0), (88.0, -39.5), z, h, 0.5, "M_AcademyWall", ops=[UW(2.0 - y) for y in fc_s], **kw)
    # corridor walls, partitions
    kw = dict(base=BLUE_T, trim=K.TRIM_WOOD, trim_in=K.TRIM_WOOD)
    opsw = [_door(y, st, y + 39.5) for y, st in EBU_DOORS_W]
    opsw.append(K.Door(4.7 + 39.5, 3.6, 2.7, None, trim=K.TRIM_GOLD, trim_in=K.TRIM_GOLD))
    C.wall((cx0, -39.5), (cx0, 49.5), z, h, 0.25, IN_WALL, inner=IN_WALL, ops=opsw, **kw)
    C.wall((cx1, 49.5), (cx1, -39.5), z, h, 0.25, IN_WALL, inner=IN_WALL,
           ops=[_door(y, st, 49.5 - y) for y, st in EBU_DOORS_E], **kw)
    for (ya, yb) in ((-25.825, -25.575), (-12.425, -12.175), (2.15, 2.4), (7.0, 7.25), (28.0, 28.25)):
        C.box(EB_WX[0], ya, z, EB_WX[1], yb, U_TOP, IN_WALL)
    for (ya, yb) in ((-25.669, -25.419), (-8.7, -8.45), (-1.912, -1.662), (11.66, 11.91), (28.63, 28.88)):
        C.box(EB_EX[0], ya, z, EB_EX[1], yb, U_TOP, IN_WALL)
    yr = "1" if s > 0 else "2"
    nm = {"U1": f"CLASSROOM {yr}-C", "U2": "TEACHERS' LOUNGE", "U3": f"CLASSROOM {yr}-D", "U5": "STOREROOM",
          "U6": "STUDY HALL", "V1": f"CLASSROOM {yr}-E", "V2": f"CLASSROOM {yr}-F", "V3": f"CLASSROOM {yr}-G",
          "V4": f"CLASSROOM {yr}-H", "V5": "FESTIVAL STORAGE"}
    signs = {(-28.0, "W"): nm["U1"], (-19.0, "W"): nm["U2"], (-10.4, "W"): nm["U3"], (10.5, "W"): nm["U5"],
             (31.6, "W"): nm["U6"], (-37.4, "E"): nm["V1"], (-22.0, "E"): nm["V2"], (-4.0, "E"): "STAIRS  1F",
             (-0.6, "E"): nm["V3"], (14.0, "E"): nm["V4"], (39.0, "E"): nm["V5"]}
    _corridor(C, s, z, EBU_DOORS_W, EBU_DOORS_E, signs, up=True, reserve_w=[(-34.6, -31.0), (17.2, 22.8)],
              reserve_e=[(17.8, 22.6), (-15.4, -14.2)])
    C.wainscot((cx0, 49.5), (cx0, -39.5), z, 0.9, BLUE_T,
               gaps=[(49.5 - y - 0.62, 49.5 - y + 0.62) for y, _ in EBU_DOORS_W] + [(44.8 - 1.9, 44.8 + 1.9)])
    C.wainscot((cx1, -39.5), (cx1, 49.5), z, 0.9, BLUE_T,
               gaps=[(y + 39.5 - 1.02, y + 39.5 + 1.02) for y, _ in EBU_DOORS_E])
    C.lockers(cx0 + 0.24, -33.0 + 0.2, 90.0, 9, z=z)
    C.lockers(cx1 - 0.24, 20.2, -90.0, 12, z=z)
    C.lockers(cx0 + 0.24, 20.0, 90.0, 14, z=z)
    for y, d in ((-20.0, "ra"), (24.0, "slifer")):
        C.npc(101.0, y, 0.0, d, 6.0, z=z)
    C.cam(f"pav{side[0]}_corridor_2f", (101.0, 48.8, z + 1.75), (101.0, -10.0, z + 1.2), 18)
    # ---------------- rooms
    W, E = EBU_W, EBU_E
    wcx, ecx = (EB_WX[0] + EB_WX[1]) / 2, (EB_EX[0] + EB_EX[1]) / 2
    ww, ew = EB_WX[1] - EB_WX[0], EB_EX[1] - EB_EX[0]
    for key, cam, seed in (("U1", "classroom_c", 11), ("U3", "classroom_d", 12)):
        a, b = W[key]
        cy = (a + b) / 2
        room_classroom(C.sub(wcx, cy, 180.0), ww, b - a, nm[key], f"pav{side[0]}_2f_{cam}", seed * s,
                       wl=[cy - y for y in wins(EB_WIN_WU, a, b)], z=z,
                       end_win=(wcx - 91.0) if key == "U1" else None)
    for key, cam, seed, mirror in (("V1", "classroom_e", 13, True), ("V2", "classroom_f", 14, False),
                                   ("V3", "classroom_g", 15, False), ("V4", "classroom_h", 16, False)):
        a, b = E[key]
        cy = (a + b) / 2
        Cr = C.sub(ecx, cy, 180.0, mx=True) if mirror else C.sub(ecx, cy, 0.0)
        room_classroom(Cr, ew, b - a, nm[key], f"pav{side[0]}_2f_{cam}", seed * s,
                       wl=[(cy - y) if mirror else (y - cy) for y in wins(EB_WIN_E, a, b)], z=z,
                       end_win=(ecx - 111.0) * -1 if mirror else None)
    room_teachers(C, side)
    room_store(C, EB_WX[0], W["U5"][0], EB_WX[1], W["U5"][1], "+x", f"pav{side[0]}_2f_storeroom", 21, nm["U5"])
    room_store(C, EB_EX[0], E["V5"][0], EB_EX[1], E["V5"][1], "-x", f"pav{side[0]}_2f_festival_storage", 22,
               nm["V5"], win="+x", wl=wins(EB_WIN_E, *E["V5"]), extra_win=[("+y", [111.0])], festival=True)
    room_study(C, side)
    # gallery to the wing (open passage both ends) and the upper stair landing
    y0, y1 = W["U4"]
    C.floor(EB_WX[0], y0, EB_WX[1], y1, "M_IntWoodFloor", z=z, planks=True)
    room_base(C, EB_WX[0], y0, EB_WX[1], y1, 23, "school", z=z, lights=(2, 1), ac=False, wains=BLUE_T)
    C.rug(89.2, 3.9, 98.4, 5.5, BLUE_T, K.TRIM_GOLD, z=z + 0.005)
    for x in (91.0, 96.0):
        C.prop("SM_Int_Painting", x, y1, z + 1.5, 0.0)
        C.prop("SM_Int_Frame", x, y0, z + 1.6, 180.0)
    C.prop("SM_Int_Bench", 93.5, y1 - 0.3, z, 180.0)
    C.prop("SM_Int_PottedPlantB", 93.5, y0 + 0.4, z, 0.0)
    C.plate(98.75, 4.7, z + 3.03, -90.0, "WING GALLERY  -  EXAM HALL", w=3.0, h=0.24)
    x0, x1 = EB_EX
    y0, y1 = E["ES"]
    C.floor(x0, y0, 104.8, y1, K.TILE, z=z)
    C.floor(104.8, -5.55, x1, y1, K.TILE, z=z)
    C.floor(109.8, y0, x1, -5.55, K.TILE, z=z)
    room_base(C, x0, y0, x1, y1, 24, "school", z=z, win="+x", wl=wins(EB_WIN_E, y0, y1, 0.3), lights=(0, 0),
              grid=None, recess=(), zc=U_TOP, ceil=False, clear=[(x0, y0, 109.8, y1)], wains=None)
    stair_rail(C, 104.8, -5.55, z, 109.8, -5.55, z)
    stair_rail(C, 109.8, -5.55, z, 109.8, -7.0, z)
    C.pendant(111.8, -4.2, U_TOP, "lamp")
    C.prop("SM_Int_Bench", 112.9, -6.4, z, -90.0)
    C.prop("SM_Int_PottedPlantB", 113.0, y1 - 0.45, z, 0.0)       # (none at x 104: that is the foot of the stair)
    C.wainscot((x0, y1), (x0, y0), z, 1.0, BLUE_T, gaps=[(y1 + 4.0 - 0.62, y1 + 4.0 + 0.62)])
    C.wainscot((x1, y1), (x0, y1), z, 1.0, BLUE_T)
    C.wainscot((x0, y0), (x1, y0), z, 1.0, BLUE_T)
    C.bulletin(107.3, y1, z + 1.1, 0.0, 2.4, 1.0, "2F NOTICES", seed=98 + s)
    C.prop("SM_Int_Frame", 107.3, y0, z + 1.7, 180.0)
    C.prop("SM_Int_Frame", 111.8, y0, z + 1.7, 180.0)
    C.prop("SM_Int_WallClock", 104.0, y1, z + 2.6, 0.0)
    C.wtext("1F  ENTRANCE  /  LIBRARY  v" if s > 0 else "1F  ENTRANCE  /  HALL OF LEGENDS  v", 103.27, -4.3,
            z + 2.6, 90.0, 0.11, (0.1, 0.2, 0.55))
    C.cam(f"pav{side[0]}_stairs_2f", (x0 + 0.5, y1 - 0.35, z + 1.7), (111.5, y0 + 0.5, z + 0.7), 16)
    _pav_storeys(C, s)


def room_teachers(C, side):
    """Teachers' lounge on the upper storey (west row, above the entrance hall)."""
    x0, x1 = EB_WX
    y0, y1 = EBU_W["U2"]
    z = UF
    C.floor(x0, y0, x1, y1, "M_IntWoodFloor", z=z, planks=True)
    room_base(C, x0, y0, x1, y1, 91, "office", win="-x", wl=wins(EB_WIN_WU, y0, y1), z=z, lights=(2, 3),
              drape="curtain", drape_mat="M_IntFabricBeige", clear=[(89.0, y1 - 0.7, 97.5, y1)])
    # kitchenette along the north partition: base units, sink, hob, fridge, coffee things
    with C.zat(z):
        ax, ay = C.F.p(89.2, y1)
        bx, _ = C.F.p(94.6, y1)
        K.kitchen_run(C.mb, C.nc, min(ax, bx), ay - (0.031 if C.F.side("+y") == "+y" else -0.031), max(ax, bx), against="+y" if C.F.side("+y") == "+y" else "-y")
    C.box(94.7, y1 - 0.7, z, 95.6, y1, z + 1.85, K.TRIM_WHITE)
    C.box(94.68, y1 - 0.72, z + 1.05, 94.72, y1 - 0.7, z + 1.5, K.METAL, nc=True)
    C.prop("SM_Int_Microwave", 90.0, y1 - 0.3, z + 0.9, 180.0)
    C.prop("SM_Int_Kettle", 93.9, y1 - 0.3, z + 0.9, 180.0)
    C.dt("mug", 92.6, y1 - 0.35, z + 0.9, 1)
    C.dt("mug", 92.75, y1 - 0.25, z + 0.9, 2)
    # dining table, sofa corner by the windows, armchair + reading lamp, staff lockers, TV
    dining(C, 94.0, -16.6, 90.0, chairs=6, length=1.4, setting="cafe", seed=91, z=z)
    sofa_corner(C, 91.6, y0 + 0.45, 180.0, z=z, rug="M_IntCarpetYellow")
    C.prop("SM_Int_Armchair", 89.2, -19.6, z, 90.0)
    C.prop("SM_Int_SideTable", 89.05, -18.5, z, 0.0)
    C.prop("SM_Int_OilLamp", 89.05, -18.5, z + 0.551, 0.0)
    C.lockers(96.4, y0 + 0.24, 180.0, 6, z=z)
    C.dt("coat_hooks", x1, -14.4, z + 1.75, -90.0, 4, "white", 3, 7)
    C.box(96.9, -23.6, z, 98.3, -23.1, z + 0.6, "M_IntWoodDark")                 # TV corner: set, rug, sofa
    C.prop("SM_Int_SofaB", 97.6, -20.3, z, 0.0)
    C.prop("SM_Int_TV", 97.6, -23.35, z + 0.6, 180.0)
    C.bulletin(x1, -17.0, z + 1.2, -90.0, 1.4, 0.9, "STAFF NOTICES", seed=92)
    C.dt("calendar", x1, -21.4, z + 1.6, -90.0, 9)
    C.prop("SM_Int_WallClock", 93.6, y0, z + 2.6, 180.0)
    C.prop("SM_Int_PottedPlantB", x1 - 0.45, y1 - 1.2, z, 0.0)
    C.prop("SM_Int_PottedPlantC", x0 + 0.62, y0 + 0.45, z, 0.0)
    C.prop("SM_Int_Painting", 91.4, y0, z + 1.5, 180.0)
    C.clutter(x0, y0, x1, y1, "office", 3, 93, z=z, clear=[(x0, y0, 93.8, -21.5), (88.5, y1 - 0.8, 98.75, y1),
                                                            (95.0, y0, x1, y0 + 0.6), (x0, -20.4, 89.6, -18.0)])
    C.npc(93.0, -19.8, 90.0, "white", 0.5, z=z)
    C.npc(91.6, -24.6, 0.0, "white", 0.3, z=z)
    zone_dress(C, x0, y0, x1, y1, z, UCZ, 92, rug=False, plants=0, frames=1, banners=0, front="+y")
    C.rug(92.6, -18.3, 95.4, -14.9, "M_IntFabricGreen", "M_IntFabricBeige", z=z + 0.006)
    shelf_prop(C, "SM_Int_Bookshelf", 93.6, y0 + 0.31, 180.0, 94, z=z)
    C.rug(88.6, -20.6, 90.6, -17.4, "M_IntFabricRed", "M_IntFabricBeige", z=z + 0.006)
    C.rug(96.5, -22.6, 98.6, -19.7, "M_IntFabricNavy", None, z=z + 0.006)
    for y in (-17.2, -16.0):
        C.pendant(94.0, y, UCZ, "lamp")
    C.cam(f"pav{side[0]}_2f_teachers_lounge", (98.2, y0 + 0.6, z + 1.75), (89.0, y1 - 1.0, z + 0.9), 17)


def room_store(C, x0, y0, x1, y1, door_side, cam, seed, title, win=None, wl=(), extra_win=(), festival=False, z=UF,
               zc=None, sill=None):
    """Storeroom: aisles of steel shelving full of archive boxes, things stacked on the floor."""
    rnd = random.Random(seed)
    C.floor(x0, y0, x1, y1, "M_IntLinoleum", z=z)
    room_base(C, x0, y0, x1, y1, seed, "service", win=win, wl=wl, z=z, lights=(2, 4), lw=(1.2, 0.2),
              extra_win=extra_win, grid=None, drape="roller", zc=zc, recess=() if zc else None, sill=sill)
    dx = 1 if door_side == "-x" else -1          # from the door wall into the room
    xd = x0 if door_side == "-x" else x1
    # shelving rows across the room, an aisle along the door wall
    ys = [y0 + 1.6 + k * 2.1 for k in range(int((y1 - y0 - 2.6) / 2.1) + 1)]
    for j, y in enumerate(ys):
        for i in range(5):
            xx = xd + dx * (2.4 + i * 1.12)
            if not (min(x0, x1) + 0.6 < xx < max(x0, x1) - 0.6):
                continue
            shelf_prop(C, "SM_Int_SteelShelves", xx, y, 0.0 if j % 2 else 180.0, seed * 10 + j * 5 + i, z=z,
                       fill=0.75, kind="store")
    yt = y0 + 1.6 if festival else (y0 + y1) / 2 + 3.0         # sorting table
    door_ys = [C.F.inv(px, py)[1] for on, px, py, w in DTL._doors_on(C.a, *C.F.rect(x0, y0, x1, y1), z)
               if abs(C.F.inv(px, py)[0] - xd) < 0.45]       # the doors actually cut in the door wall
    for k in range(int((y1 - y0) / 1.6)):
        y = y0 + 0.8 + k * 1.6
        if any(abs(y - d) < 1.4 for d in door_ys) or abs(y - yt) < 0.85 or y > y1 - 1.1 or (festival and y < y0 + 1.2):
            continue                                           # (doors, table, broom corner, folded tables)
        C.prop("SM_Int_Box", xd + dx * 0.4, y, z, rnd.uniform(-10, 10))
        if rnd.random() < 0.6:
            with C.at(xd + dx * 0.4, y + 0.02, z + 0.34, rnd.uniform(-20, 20)):
                C.nc.box((0, 0, 0.15), (0.36, 0.46, 0.3), "M_ShopShelf")
    if festival:
        for k in range(3):    # paper lanterns, folded tables
            C.prop("SM_Int_Lantern", xd + dx * (1.6 + k * 0.35), y1 - 0.35, z, k * 30.0)
        for k in range(5):
            C.box(xd + dx * 0.3 if dx > 0 else xd + dx * 1.1, y0 + 0.4 + k * 0.08, z,
                  xd + dx * 1.1 if dx > 0 else xd + dx * 0.3, y0 + 0.45 + k * 0.08, z + 1.6, "M_IntWood", nc=True)
    C.prop("SM_Int_Ladder", xd + dx * 1.0, y1 - 0.8, z, 90.0)
    C.prop("SM_Int_HandTruck", xd + dx * 1.3, y1 - 2.4, z, 0.0)
    C.prop("SM_Int_Broom", xd + dx * 0.3, y1 - 0.4, z, 0.0)
    xa_, xb_ = sorted((xd + dx * 0.05, xd + dx * 0.65))
    C.box(xa_, yt - 0.5, z, xb_, yt + 0.5, z + 0.75, "M_IntWood")
    C.prop("SM_Int_Clipboard", xd + dx * 0.35, yt, z + 0.75, 0.0)
    C.plate(xd, (y0 + y1) / 2 + 2.25, z + 2.3, WALL_YAW[door_side], title, w=1.8, h=0.22)
    C.cam(cam, (xd + dx * 0.6, y1 - 0.8, z + 1.7), (xd + dx * 5.5, y0 + 3.0, z + 0.9), 16)


def room_study(C, side):
    """Study hall: rows of study carrels, reference shelves and a proctor's desk."""
    x0, x1 = EB_WX
    y0, y1 = EBU_W["U6"]
    z = UF
    rnd = random.Random(95)
    C.floor(x0, y0, x1, y1, "M_IntCarpetBlue", z=z)
    room_base(C, x0, y0, x1, y1, 95, "school", win="-x", wl=wins(EB_WIN_WU, y0, y1), z=z, lights=(2, 4),
              extra_win=[("+y", [91.0])], clear=[(x1 - 0.7, 33.0, x1, 46.0)])
    for j, y in enumerate([30.2 + k * 1.55 for k in range(11)]):
        for i, x in enumerate((90.6, 91.75, 94.6, 95.75)):
            with C.at(x, y, z, 0.0):
                C.mb.box((0, 0, 0.74), (1.1, 0.6, 0.03), "M_IntWood")
                for sx in (-1, 1):
                    C.mb.box((sx * 0.54, 0, 0.6), (0.025, 0.6, 1.2), "M_IntWood")
                C.mb.box((0, 0.29, 0.97), (1.1, 0.025, 0.5), "M_IntWood")
                C.mb.box((0, 0.2, 1.1), (1.05, 0.18, 0.02), "M_IntWood")
            C.prop("SM_Int_SchoolChair", x + rnd.uniform(-0.1, 0.1), y - 0.62, z, 180.0 + rnd.uniform(-8, 8), SD)
            k = rnd.random()
            if k < 0.7:
                C.dt("book_stack", x - 0.3, y + 0.05, z + 0.755, 0.0, rnd.randint(2, 4), j * 4 + i)
                C.dt("paper_stack", x + 0.15, y - 0.08, z + 0.755, 0.0, rnd.randint(1, 4), j * 4 + i)
            shelf_books(C, x, y + 0.2, 0.0, [1.11], 1.0, 0.18, j * 7 + i, 0.55, 0.24, z, back=False)
    for k in range(4):
        shelf_prop(C, "SM_Int_Bookshelf", x1 - 0.31, 34.0 + k * 1.4 + (k > 1) * 3.6, -90.0, 96 + k, z=z)
    C.prop("SM_Int_OfficeDesk", 96.9, y1 - 1.75, z, 180.0)
    C.prop("SM_Int_OfficeChair", 96.9, y1 - 0.65, z, 0.0)
    on_top(C, 96.9, y1 - 1.75, z + 0.788, 180.0, 1.6, 0.7, "teacher", 97)
    C.plate(94.0, y1, z + 2.5, 0.0, "SILENCE  -  STUDY HALL", w=2.6, h=0.26, mat=NAVY_T)
    C.prop("SM_Int_WallClock", 94.0, y0, z + 2.6, 180.0)
    C.poster(x1, 31.4 + 1.3, z + 1.6, -90.0, 0.6, 0.85, "M_IntPoster2", "EXAMS IN 12 DAYS", size=0.05)
    C.npc(91.75, 34.85 - 0.62, 180.0, "obelisk", 0.2, z=z)
    C.npc(94.6, 41.05 - 0.62, 180.0, "slifer", 0.2, z=z)
    C.cam(f"pav{side[0]}_2f_study_hall", (98.2, y0 + 0.6, z + 1.75), (89.5, y1 - 2.0, z + 0.9), 17)


# ---------------------------------------------------------------------------- interiors: rear annex
def _exec_desk(C, x, y, yaw, w=2.4, d=1.0, mat="M_IntWoodDark"):
    """Big executive desk (user side local -Y), gold trimmed."""
    with C.at(x, y, FLOOR, yaw):
        C.mb.box((0, 0, 0.76), (w, d, 0.05), "M_IntWood")
        C.mb.box((0, 0.1, 0.37), (w - 0.1, d - 0.25, 0.74), mat)
        C.nc.box((0, d / 2 - 0.12 + 0.005, 0.5), (w - 0.3, 0.01, 0.06), K.TRIM_GOLD)
        C.nc.box((0, 0.0, 0.79), (0.5, 0.35, 0.01), "M_IntPaper")


def _gear(C, x, y, z, r=0.45, mat=K.TRIM_GOLD):
    """Clockwork gear-golem model on a stand (vertical, facing local -Y)."""
    with C.mb.at(C.P(x, y, z), rot=C.F.yaw(0.0), rot_x=90.0):
        C.mb.cylinder((0, 0, -0.05), r, 0.1, mat, seg=16)
        C.mb.cylinder((0, 0, -0.07), r * 0.35, 0.14, K.METAL, seg=10)
        for k in range(12):
            a = k * 30.0
            px, py = polar(r + 0.06, a)
            with C.mb.at((px, py, 0.0), rot=a):
                C.mb.box((0, 0, 0), (0.14, 0.12, 0.1), mat)


ANX_WIN_N = [x for x, _ in win_pos((20.0, 76.0), (3.2, 76.0), 4, 1.7) + win_pos((-3.2, 76.0), (-20.0, 76.0), 4, 1.7)]
ANX_WIN_S = [y for _, y in win_pos((20.0, 54.0), (20.0, 76.0), 5, 1.7)]
ANX_WIN_NU = sorted(ANX_WIN_N + [0.0], reverse=True)     # upper row: the ground row + one over the entrance
ANX_SILL_U = EB_TOP + 0.6 - UF    # their sill over the upper floor


def _annex_suite(C, who):
    """Chancellor's / Dr. Crowler's suite in the rear annex (authored in west coords; Crowler's is the mirror):
    an anteroom off the faculty hall, the office proper (desk facing the door), a side room on the hall side
    (private library / dressing room) and a back room (meeting corner / gear-golem workshop)."""
    z = FLOOR
    x0, x1, ya, yb = -19.5, -4.25, 62.85, 75.5
    WX, WY = -8.4, 66.4                       # (the curtains of the window beside it end at 8.66)
    ch = who == "chancellor"
    kw = dict(base=BLUE_T, trim=K.TRIM_WOOD, trim_in=K.TRIM_WOOD)
    C.wall((WX, ya), (WX, yb), z, CZ - z, 0.15, IN_WALL, inner=IN_WALL, ops=[K.Door(68.2 - ya, 1.0, 2.15, "office")], **kw)
    C.wall((x0, WY - 0.15), (x1, WY - 0.15), z, CZ - z, 0.15, IN_WALL, inner=IN_WALL,
           ops=[K.Door(-6.4 - x0, 1.0, 2.15, "office"), K.Door(-11.6 - x0, 2.4, 2.6, None, trim=K.TRIM_GOLD,
                                                                 trim_in=K.TRIM_GOLD)], **kw)
    side = "W" if ch else "E"
    wn = wins(ANX_WIN_N, -20.0, -3.2)
    # ---- anteroom: secretary / assistant, waiting chairs
    C.floor(WX, WY, x1, yb, "M_IntCarpetBlue" if ch else "M_IntCarpetRed")
    room_base(C, WX, WY, x1, yb, 140 + ch, "office", win="+y", wl=[x for x in wn if WX < x < x1], lights=(1, 2),
              coffer=K.WOOD_DARK, drape="curtain", drape_mat="M_IntFabricBlue" if ch else "M_IntFabricPurple",
              clear=[(x1 - 0.4, 67.4, x1, 69.6)])
    C.prop("SM_Int_OfficeDesk", -6.4, 73.6, z, 180.0)
    C.prop("SM_Int_OfficeChair", -6.4, 74.75, z, 0.0)
    on_top(C, -6.4, 73.6, z + 0.788, 180.0, 1.6, 0.7, "reception", 141 + ch)
    for k in range(3):
        C.prop("SM_Int_GreenChair" if ch else "SM_Int_DiningChair", WX + 0.45, 69.6 + k * 0.85, z, 90.0)
    C.prop("SM_Int_SmallTable", WX + 0.45, 72.3, z, 90.0)
    C.prop("SM_Int_PottedPlantC", x1 - 0.45, 66.9, z, 0.0)
    C.prop("SM_Int_Painting", -4.95, WY, z + 1.5, 180.0)     # beside the door (it hung on the leaf)
    C.prop("SM_Int_WallClock", x1, 72.6, z + 2.4, -90.0)
    C.dt("coat_hooks", x1, 70.8, z + 1.75, -90.0, 3, "white", 2, 140 + ch)
    C.plate(WX, 68.2, z + 2.4, 90.0, "CHANCELLOR" if ch else "DR. CROWLER",
            w=1.3, h=0.2)
    C.npc(-6.4, 74.6, 180.0, "white", 0.3)
    C.cam(f"annex_{who}_anteroom", (x1 - 0.5, 67.0, z + 1.7), (WX + 0.4, yb - 0.6, z + 0.9), 17)
    # ---- office proper: desk facing the door, credenza, bookcases, flags / mirrors, trophy wall
    C.floor(x0, WY, WX - 0.15, yb, "M_IntCarpetBlue" if ch else "M_IntCarpetRed")
    room_base(C, x0, WY, WX - 0.15, yb, 142 + ch, "palace", win="+y", wl=[x for x in wn if x < WX - 0.6],
              extra_win=[("-x", wins(ANX_WIN_S, WY, yb))], lights=(0, 0), drape="curtain",
              drape_mat="M_IntFabricBlue" if ch else "M_IntFabricPurple", wains=None, clear=[(x0, WY, -12.8, WY + 0.5)])
    C.rug(-17.0, 67.6, -11.0, 74.2, "M_IntCarpetRed" if ch else "M_IntCarpetBlue", K.TRIM_GOLD)
    C.wainscot((x0, yb), (x0, WY), z, 1.0, "M_IntWood" if ch else "M_IntWallpaperBlue", K.TRIM_GOLD)
    _exec_desk(C, -16.0, 70.8, -90.0, mat="M_IntWoodDark" if ch else NAVY_T)
    C.prop("SM_Int_OfficeChair", -17.2, 70.8, z, 90.0)
    C.prop("SM_Int_DeskLamp" if ch else "SM_Int_Candelabra", -15.9, 71.8, z + 0.79, 0.0)
    C.dt("paper_stack", -15.8, 70.0, z + 0.79, 90.0, 6, 3 + ch)
    duel_disk(C, -15.9, 70.9, z + 0.79, 20.0) if ch else C.prop("SM_Int_Books", -15.9, 70.6, z + 0.79, 90.0)
    for y in (70.2, 71.4):
        C.prop("SM_Int_GreenChair" if ch else "SM_Int_DiningChair", -14.4, y, z, -90.0)
    C.prop("SM_Int_Console", x0 + 0.31, 70.8, z, 90.0)
    C.prop("SM_Int_MantelClock", x0 + 0.31, 70.4, z + 0.949, 90.0)
    C.prop("SM_Int_PhotoFrame", x0 + 0.31, 71.3, z + 0.949, 90.0)
    for k, y in enumerate((68.6, 73.0) if ch else (67.2, 74.55)):
        if ch:      # flags of the dorms behind the desk
            C.mb.lathe([(0.2, 0.0), (0.2, 0.06), (0.03, 0.1), (0.03, 2.9)], K.TRIM_GOLD, seg=8,
                       center=C.P(x0 + 0.6, y, z))
            banner(C.nc, C.P(x0 + 0.75, y, z + 2.8), C.F.yaw(90.0), 0.9, 1.4,
                   ("M_AcademyRed", "M_AcademyBlue")[k], notch=0.35)
        else:       # Crowler's full-length mirrors
            C.prop("SM_Int_Mirror", x0, y, z + 1.08, 90.0)
    for k, y in enumerate((70.2, 71.6, 73.0, 74.4)):
        shelf_prop(C, "SM_Int_Bookshelf", WX - 0.46, y, -90.0, 150 + k + 7 * ch)
    wall_unit(C, "-y", WY, x0 + 0.3, -13.0, "cabinet", seed=152 + ch, h=0.95, deco=False)
    for k in range(4):          # trophy wall
        trophy(C, -18.6 + k * 1.4, WY + 0.22, z + 0.98, 1.1 + 0.3 * (k % 2))
        C.prop("SM_Int_Frame", -18.6 + k * 1.4 + 0.7, WY, z + 1.75, 180.0)
    sofa_corner(C, -12.0, yb - 0.5, 0.0)
    C.mb.cylinder(C.P(-11.0, 68.2, z), 0.18, 0.9, "M_IntWoodDark", seg=8)              # globe
    C.nc.sphere(C.P(-11.0, 68.2, z + 1.15), 0.28, "M_IntPoster2", seg=12, rings=8)
    C.prop("SM_Int_PottedPlantB", x0 + 0.45, yb - 0.45, z, 0.0)
    if not ch:
        C.kit(K.piano, -13.2, 68.0, 200.0)
    C.pendant(-14.0, 71.0, CZ, "chandelier")
    C.light(-12.0, 69.0, CZ - 0.5, 2500, 8)
    C.npc(-17.2, 70.8, 90.0, "white", 0.4)
    C.cam(f"annex_{who}", (WX - 0.5, 67.0, z + 1.7), (x0 + 0.5, 72.5, z + 1.0), 17)
    # ---- hall-side room: private library (chancellor) / dressing room (Crowler)
    C.floor(WX, ya, x1, WY - 0.15, "M_IntWoodFloorDark", planks=True)
    room_base(C, WX, ya, x1, WY - 0.15, 144 + ch, "palace", lights=(0, 0), wains=K.WOOD_DARK)
    C.pendant(-6.4, 64.6, CZ, "lamp")
    if ch:
        for k, x in enumerate((-7.705, -6.325, -4.945)):
            shelf_prop(C, "SM_Int_Bookshelf", x, ya + 0.31, 180.0, 160 + k)
        C.prop("SM_Int_Armchair", -5.0, 65.4, z, -150.0)
        C.prop("SM_Int_SideTable", -5.9, 64.7, z, 0.0)
        C.prop("SM_Int_OilLamp", -5.9, 64.7, z + 0.551, 0.0)
        C.prop("SM_Int_Drawers", WX + 0.27, 64.6, z, -90.0 if C.F.mirrored else 90.0)
    else:
        for k, x in enumerate((-7.5, -5.5)):
            C.prop("SM_Int_Wardrobe", x, ya + 0.58, z, 180.0)
        for k in range(4):          # frock coats on a garment rail, west of the door swing
            C.nc.box(C.P(-8.05 + k * 0.28, 65.55, z + 1.0), (0.06, 0.42, 0.95), ("M_IntFabricBlue", "M_IntFabricPurple",
                                                                               K.TRIM_WHITE, "M_IntFabricNavy")[k])
        C.box(-8.25, 65.53, z + 1.5, -7.05, 65.57, z + 1.54, K.TRIM_GOLD, nc=True)
        for x in (-8.25, -7.05):
            C.box(x - 0.02, 65.53, z, x + 0.02, 65.57, z + 1.54, K.TRIM_GOLD, nc=True)
        C.prop("SM_Int_Mirror", WX, 64.6, z + 1.03, 90.0)
        C.prop("SM_Int_Stool", -5.0, 64.8, z, 0.0, 0.75)
        C.prop("SM_Int_Hat", -5.0, 64.8, z + 0.47, 30.0)
    C.cam(f"annex_{who}_{'library' if ch else 'dressing'}", (x1 - 0.4, WY - 0.5, z + 1.6), (WX + 0.5, ya + 0.4, z + 0.9), 17)
    # ---- back room: meeting corner (chancellor) / gear-golem workshop (Crowler)
    C.floor(x0, ya, WX - 0.15, WY - 0.15, "M_IntCarpetBlue" if ch else "M_IntLinoleum")
    room_base(C, x0, ya, WX - 0.15, WY - 0.15, 146 + ch, "office", extra_win=[("-x", wins(ANX_WIN_S, ya, WY))],
              lights=(2, 1), coffer=K.WOOD_DARK, clear=[(x0, ya, -9.0, ya + 0.5)])
    if ch:
        conf_table(C, -17.0, 64.0, -13.0, 65.2)
        for x in (-16.4, -15.0, -13.6):
            C.prop("SM_Int_DiningChair", x, 63.55, z, 180.0)
            C.prop("SM_Int_DiningChair", x, 65.65, z, 0.0)
            C.dt("paper_stack", x, 64.6, z + 0.74, 0.0, 3, int(-x * 10))
        C.box(WX - 0.25, 63.3, z + 1.0, WX - 0.15, 65.9, z + 2.5, "M_IntBlack", nc=True)        # video wall
        C.box(WX - 0.27, 63.4, z + 1.1, WX - 0.25, 65.8, z + 2.4, "M_IntScreen", nc=True)
        C.wtext("INCOMING VIDEO CALL ...", WX - 0.15, 64.6, z + 1.7, -90.0, 0.14, (1, 1, 1), out=0.13, emissive=True)
    else:
        C.box(-18.4, ya, z, -14.0, ya + 0.75, z + 0.92, "M_IntWoodDark", mats={"+z": K.METAL})   # workbench
        for j in range(3):
            _gear(C, -17.6 + j * 1.3, ya + 0.4, z + 0.92 + 0.3, 0.22 + 0.06 * j, K.TRIM_GOLD if j % 2 else K.METAL)
        C.prop("SM_Int_Toolbox", -14.24, ya + 0.4, z + 0.92, 0.0)
        C.prop("SM_Int_ToolCart", -12.0, 64.0, z, 90.0)
        C.box(-10.6, 64.0, z, -10.0, 64.6, z + 0.9, K.MARBLEFLOOR)
        _gear(C, -10.3, 64.3, z + 1.45)
        C.wtext("CLOCKWORK GOLEM - MODEL", -10.3, 64.0, z + 0.55, 0.0, 0.045, (0.15, 0.1, 0.05))
        shelf_prop(C, "SM_Int_MetalRack", x0 + 0.35, 63.45, 90.0, 170, kind="store")
        C.prop("SM_Int_Stool", -16.0, ya + 1.2, z, 0.0, 0.75)
    zone_dress(C, x0, ya, WX - 0.15, WY - 0.15, z, CZ, 147 + ch, rug=True, plants=1, frames=1, banners=2 if ch else 0)
    if ch:
        C.prop("SM_Int_Console", x0 + 0.31, 64.6, z, 90.0)
        C.prop("SM_Int_PottedPlantB", x0 + 0.6, ya + 0.6, z, 20.0)      # far corner, away from both doors
        wall_unit(C, "-y", ya, x0 + 1.3, -16.9, "cabinet", seed=148, h=0.85)    # the blank south wall
        C.prop("SM_Int_Painting", -15.0, ya, z + 1.5, 180.0)
        C.prop("SM_Int_Frame", -17.6, ya, z + 1.6, 180.0)
        C.bulletin(-11.8, ya, z + 1.1, 180.0, 2.4, 1.1, "FACULTY MEETINGS", seed=150)
    if not ch:      # blueprints of the golem pinned up over the bench
        art_wall(C, "+y", WY - 0.15, x0 + 1.0, -12.9, z, 149, rows=(1.4, 1.95))
    C.cam(f"annex_{who}_{'meeting' if ch else 'workshop'}", (WX - 0.6, WY - 0.5, z + 1.6), (x0 + 0.5, ya + 0.5, z + 0.9), 17)


def _annex_interior(C):
    z = FLOOR
    y0, y1 = ANX_Y
    h = EB_TOP - z
    kw = dict(base=BLUE_T, trim=K.TRIM_GOLD, trim_in=K.TRIM_WOOD)

    def DD(c):
        return K.Door(c, 1.8, 2.6, "academy_wood", double=True)
    C.box(-19.5, 52.5, z, 19.5, y0, EB_TOP, IN_WALL)
    C.wall((-4.0, y0), (-4.0, y1), z, h, 0.25, IN_WALL, inner=IN_WALL, ops=[DD(58.0 - y0), DD(68.5 - y0)], **kw)
    C.wall((4.0, y1), (4.0, y0), z, h, 0.25, IN_WALL, inner=IN_WALL, ops=[DD(y1 - 68.5), DD(y1 - 58.0)], **kw)
    for s in (-1, 1):
        a, b = sorted((s * 4.25, s * 19.5))
        C.box(a, 62.6, z, b, 62.85, EB_TOP, IN_WALL)
    # ---------------- faculty hall with the grand stair to the upper storey
    sx0, sy0, sx1, sy1 = ANX_STAIR
    zm = (z + UF) / 2
    C.stairs(0.0, 55.2, z, zm, "+y", 1.8, K.MARBLEFLOOR, riser=K.TRIM_WHITE)
    C.box(sx0, sy0, z, sx1, sy0 + 1.2, zm, BLUE_T, mats={"+z": K.MARBLEFLOOR})                  # landing
    C.stairs(0.0, sy0 + 1.2, zm, UF, "+y", 1.8, K.MARBLEFLOOR, riser=K.TRIM_WHITE)
    for x in (sx0 + 0.025, sx1 - 0.025):
        stair_rail(C, x, 55.2, z, x, sy0, zm, mat=K.TRIM_GOLD)
        stair_rail(C, x, sy0, zm, x, sy0 + 1.2, zm, mat=K.TRIM_GOLD)
        stair_rail(C, x, sy0 + 1.2, zm, x, sy1, UF, mat=K.TRIM_GOLD)
    C.rug(-1.3, 64.2, 1.3, 73.8, "M_IntCarpetRed", K.TRIM_GOLD)
    C.rug(-1.3, 53.5, 1.3, 55.1, "M_IntCarpetRed", K.TRIM_GOLD)
    for k in range(26):         # red carpet runner on the treads
        zz = z + (k + 1) * 0.1769 + (0.0 if k < 13 else 0.0)
        yy = 55.2 + k * 0.28 + (1.2 if k >= 13 else 0.0)
        C.box(-0.6, yy, zz, 0.6, yy + 0.28, zz + 0.008, "M_IntCarpetRed", nc=True)
    emblem(C.nc, (0.0, y0, z + 2.45), 1.1, yaw=180.0, depth=0.18)
    C.prop("SM_Int_Console", 0.0, y0 + 0.31, z, 180.0)
    C.prop("SM_Int_PottedPlant", -0.45, y0 + 0.3, z + 0.95, 0.0)
    trophy(C, 0.4, y0 + 0.3, z + 0.95, 1.2)
    C.wtext("DUEL ACADEMY  -  FACULTY", 0.0, y0, z + 3.75, 180.0, 0.24, (0.1, 0.2, 0.55))
    for s in (-1, 1):
        x = s * 4.0
        for y in (54.6, 63.3, 73.4):
            C.prop("SM_Int_Painting", x, y, z + 1.5, -90.0 * s)
        C.prop("SM_Int_Bench", x - s * 0.3, 63.3, z, -90.0 * s)
        plinth_bust(C, s * 2.9, 55.6, 180.0)
        C.prop("SM_Int_PottedPlantB", s * 3.3, 74.9, z, 0.0)
        C.wainscot((x - s * 0.0, y1) if s < 0 else (x, y0), (x, y0) if s < 0 else (x, y1), z, 1.0, BLUE_T,
                   gaps=[(y1 - 58.0 - 1.1, y1 - 58.0 + 1.1), (y1 - 68.5 - 1.1, y1 - 68.5 + 1.1)] if s < 0 else
                   [(58.0 - y0 - 1.1, 58.0 - y0 + 1.1), (68.5 - y0 - 1.1, 68.5 - y0 + 1.1)])
        C.prop("SM_Int_GrandfatherClock", s * 3.2, y0 + 0.3, z, 180.0)
    for s in (-1, 1):
        C.prop("SM_Int_Vitrine", s * 3.63, 61.0, z, -90.0 * s)
        C.prop("SM_Int_Vitrine", s * 3.63, 71.6, z, -90.0 * s)
        for k in range(3):
            trophy(C, s * 3.63, 60.4 + k * 0.6, z + 0.915, 0.9)
            card_fan(C, s * 3.63, 71.0 + k * 0.6, z + 1.375, 3, 90.0)
    for y in (67.625, 72.125):
        C.pendant(0.0, y, EB_TOP, "chandelier")
    for xx in (-3.88, -1.25, 1.25, 3.88):        # cased beams (not over the stair well)
        C.box(xx - 0.12, y0, EB_TOP - 0.22, xx + 0.12, y1, EB_TOP, K.TRIM_WOOD, nc=True)
    for yy in [y0 + 0.12] + [y0 + k * 2.25 for k in range(1, 10)] + [y1 - 0.12]:
        if not (sy0 - 0.2 < yy < sy1 + 0.2):
            C.box(-4.0, yy - 0.12, EB_TOP - 0.22, 4.0, yy + 0.12, EB_TOP, K.TRIM_WOOD, nc=True)
    C.dress(-4.0, y0, 4.0, y1, EB_TOP, "palace", 101, ac=False)
    _plate_door(C, -4.0, 68.5, 90.0, "CHANCELLOR SHEPPARD", z=z + 2.95)
    _plate_door(C, -4.0, 58.0, 90.0, "FACULTY MEETING ROOM", z=z + 2.95)
    _plate_door(C, 4.0, 68.5, -90.0, "DR. CROWLER", z=z + 2.95)
    _plate_door(C, 4.0, 58.0, -90.0, "FACULTY LOUNGE", z=z + 2.95)
    C.npc(0.0, 66.0, 180.0, "white", 3.0)
    C.cam("annex_faculty_hall", (2.6, 74.6, z + 1.7), (-0.5, 55.0, z + 1.6), 18)
    _annex_suite(C, "chancellor")
    # ---------------- faculty meeting room + records room behind a partition
    x0, x1, ya, yb = -19.5, -4.25, y0, 62.6
    C.wall((-15.0, ya), (-15.0, yb), z, CZ - z, 0.15, IN_WALL, inner=IN_WALL,
           ops=[K.Door(60.6 - ya, 1.0, 2.15, "office")], base=BLUE_T, trim=K.TRIM_WOOD, trim_in=K.TRIM_WOOD)
    C.floor(x0, ya, -15.15, yb, "M_IntLinoleum")
    room_base(C, x0, ya, -15.15, yb, 108, "office", win="-x", wl=wins(ANX_WIN_S, ya, yb), lights=(1, 2), grid=None)
    for k, x in enumerate((-18.85, -17.65, -16.45)):
        shelf_prop(C, "SM_Int_SteelShelves", x, ya + 0.27, 180.0, 180 + k, kind="store")
        if k < 2:   # the free-standing row stops ~1.9 m short of the partition: the way round it to the back racks
            shelf_prop(C, "SM_Int_SteelShelves", x + 0.2, 57.6, 0.0 if k % 2 else 180.0, 183 + k, kind="store")
    C.prop("SM_Int_Drawers", -15.45 - 0.0, 59.0, z, -90.0)
    C.prop("SM_Int_Box", -18.6, 61.6, z, 15.0)
    C.prop("SM_Int_Ladder", -17.0, 62.1, z, 0.0)
    C.plate(-15.0, 60.6, z + 2.4, 90.0, "RECORDS", w=1.0, h=0.2)
    C.cam("annex_records", (-15.6, 62.1, z + 1.6), (-18.6, 54.0, z + 1.0), 17)
    x0 = -14.85
    C.floor(x0, ya, x1, yb, "M_IntCarpetBlue")
    room_base(C, x0, ya, x1, yb, 103, "office", win="-x", wl=wins(ANX_WIN_S, ya, yb), coffer=K.WOOD_DARK, lights=(2, 2),
              clear=[(x0, ya, x1, ya + 0.6)])
    conf_table(C, -13.4, 57.2, -8.2, 58.6)
    for x in (-12.8, -11.7, -10.6, -9.5, -8.7):
        C.prop("SM_Int_DiningChair", x, 56.75, z, 180.0)
        C.prop("SM_Int_DiningChair", x, 59.05, z, 0.0)
        C.dt("paper_stack", x, 57.5, z + 0.74, 0.0, 3, int(-x * 10))
        C.dt("mug", x + 0.25, 58.3, z + 0.74, int(-x))
    C.prop("SM_Int_OfficeChair", -14.0, 57.9, z, 90.0)
    C.prop("SM_Int_ProjectorScreen", -10.8, ya + 0.5, z, 180.0)
    C.nc.box(C.P(-10.8, 57.9, CZ - 0.3), (0.35, 0.3, 0.12), K.TRIM_WHITE)
    C.nc.box(C.P(-10.8, 57.9, CZ - 0.12), (0.04, 0.04, 0.24), K.METAL)
    for k in range(3):
        C.prop("SM_Int_Cabinet", x1 - 0.33, 54.0 + k * 1.25 if k < 2 else 61.7, z, -90.0)
    wall_unit(C, "+y", yb, -14.4, -10.4, "shelf", seed=104)
    C.dt("calendar", -8.0, yb, z + 1.6, 0.0, 7)
    C.prop("SM_Int_PottedPlantB", -14.3, 53.6, z, 0.0)
    C.poster(-8.0, yb, z + 2.3, 0.0, 1.4, 0.6, "M_IntPoster3", "SCHOOL YEAR PLAN", (0.2, 0.1, 0.0), 0.07)
    zone_dress(C, x0, ya, x1, yb, z, CZ, 103, rug=True, plants=1, frames=2, banners=0)
    C.cam("annex_meeting_room", (-4.9, 62.0, z + 1.7), (-17.0, 55.0, z + 0.9), 17)
    _annex_suite(C.sub(0.0, 0.0, 0.0, mx=True), "crowler")
    # ---------------- staff kitchen + faculty lounge (partition with a door)
    x0, x1, ya, yb = 4.25, 19.5, y0, 62.6
    C.wall((10.0, yb), (10.0, ya), z, CZ - z, 0.15, IN_WALL, inner=IN_WALL,
           ops=[K.Door(yb - 59.6, 1.0, 2.15, "office")], base=BLUE_T, trim=K.TRIM_WOOD, trim_in=K.TRIM_WOOD)
    C.floor(x0, ya, 9.85, yb, K.TILE)
    room_base(C, x0, ya, 9.85, yb, 106, "office", lights=(1, 2), clear=[(x0, ya, 9.85, ya + 0.8)])
    with C.zat(z):
        K.kitchen_run(C.mb, C.nc, 5.4, ya + 0.031, 9.7, against="-y")
    C.box(4.35, ya, z, 5.25, ya + 0.7, z + 1.9, K.TRIM_WHITE)                     # fridge
    C.box(5.23, ya + 0.15, z + 1.1, 5.27, ya + 0.17, z + 1.6, K.METAL, nc=True)
    C.prop("SM_Int_Microwave", 6.0, ya + 0.3, z + 0.9, 180.0)
    C.prop("SM_Int_Kettle", 9.2, ya + 0.3, z + 0.9, 0.0)
    C.dt("mug", 7.7, ya + 0.35, z + 0.9, 3)
    dining(C, 7.4, 60.6, 0.0, chairs=4, length=1.2, side=0.7, setting="cafe", seed=108)
    zone_dress(C, 4.25, ya, 9.85, yb, z, CZ, 106, rug=False, plants=1, frames=1, banners=0)
    C.rug(5.6, ya + 0.75, 9.6, ya + 1.45, "M_IntFabricBlue", None, z=z + 0.006)
    C.rug(6.0, 59.4, 8.8, 61.8, "M_IntFabricOrange", "M_IntFabricBeige", z=z + 0.006)
    C.bulletin(9.85, 55.5, z + 1.2, -90.0, 1.6, 1.0, "KITCHEN RULES", seed=106)
    C.cam("annex_staff_kitchen", (4.9, 62.1, z + 1.7), (9.3, 53.6, z + 0.9), 17)
    x0 = 10.15
    room_base(C, x0, ya, x1, yb, 107, "office", win="+x", wl=wins(ANX_WIN_S, ya, yb), coffer=K.WOOD_DARK, lights=(2, 2),
              drape="curtain", drape_mat="M_IntFabricBeige", clear=[(x0, ya, x0 + 0.5, yb)])
    C.floor(x0, ya, x1, yb, "M_IntWoodFloor", planks=True)
    C.prop("SM_Int_Armchair", 11.0, 54.0, z, 200.0)
    C.prop("SM_Int_SideTable", 12.0, 53.6, z, 0.0)
    sofa_corner(C, 15.5, 62.0, 0.0, rug="M_IntCarpetYellow")
    C.box(14.4, 57.3, z, 16.6, 57.8, z + 0.5, "M_IntWoodDark")
    C.prop("SM_Int_TV", 15.5, 57.55, z + 0.5, 180.0)
    C.prop("SM_Int_PottedPlantB", 18.9, 53.6, z, 0.0)
    C.prop("SM_Int_WallClock", 4.25, 60.0, z + 2.5, 90.0)
    C.poster(4.25, 54.6, z + 1.7, 90.0, 0.8, 1.0, "M_IntPoster4", "STAFF ONLY", size=0.08)
    shelf_prop(C, "SM_Int_Bookshelf", 10.46, 61.6, 90.0, 109)
    shelf_prop(C, "SM_Int_Bookshelf", 10.46, 55.0, 90.0, 111)
    C.dt("coat_hooks", 4.25, 55.8, z + 1.75, 90.0, 4, "white", 3, 8)
    C.clutter(x0, ya, x1, yb, "office", 3, 110, clear=[(13.0, 59.5, x1, yb), (x0, 58.6, x0 + 0.8, 60.6)])
    C.npc(8.0, 58.0, 0.0, "white", 1.0)
    C.cam("annex_faculty_lounge", (10.8, 62.0, z + 1.7), (17.5, 54.0, z + 0.9), 17)
    _annex_upper(C)


def _annex_upper(C):
    """Upper storey of the rear annex (behind the row of small windows): the upper faculty hall around the
    stair well, the academy archives, the astronomy club's observation room, the staff workroom and the
    school broadcast room."""
    z = UF
    y0, y1 = ANX_Y
    h = ANX_TOP - z
    sx0, sy0, sx1, sy1 = ANX_STAIR
    kw = dict(base=BLUE_T, trim=K.TRIM_GOLD, trim_in=K.TRIM_WOOD)

    def D1(c):
        return K.Door(c, 1.0, 2.15, "office")
    C.box(-19.5, 52.5, z, 19.5, y0, ANX_TOP, IN_WALL)
    C.wall((-4.0, y0), (-4.0, y1), z, h, 0.25, IN_WALL, inner=IN_WALL, ops=[D1(58.0 - y0), D1(68.5 - y0)], **kw)
    C.wall((4.0, y1), (4.0, y0), z, h, 0.25, IN_WALL, inner=IN_WALL, ops=[D1(y1 - 68.5), D1(y1 - 58.0)], **kw)
    for s in (-1, 1):
        a, b = sorted((s * 4.25, s * 19.5))
        C.box(a, 62.6, z, b, 62.85, ANX_TOP, IN_WALL)
    # ---------------- upper hall: gallery round the stair well, portraits, benches
    C.floor(-4.0, y0, 4.0, sy0, "M_IntWoodFloorDark", z=z, planks=True)
    C.floor(-4.0, sy1, 4.0, y1, "M_IntWoodFloorDark", z=z, planks=True)
    C.floor(-4.0, sy0, sx0, sy1, "M_IntWoodFloorDark", z=z, planks=True)
    C.floor(sx1, sy0, 4.0, sy1, "M_IntWoodFloorDark", z=z, planks=True)
    for x in (sx0, sx1):
        stair_rail(C, x, sy0, z, x, sy1 - 0.0, z, mat=K.TRIM_GOLD)
    stair_rail(C, sx0, sy0, z, sx1, sy0, z, mat=K.TRIM_GOLD)
    room_base(C, -4.0, y0, 4.0, y1, 120, "palace", z=z, zc=ANX_TOP - 0.01, recess=(), lights=(0, 0), wains=BLUE_T,
              win="+y", wl=wins(ANX_WIN_NU, -4.0, 4.0, 0.2), sill=ANX_SILL_U)
    C.pendant(0.0, (sy0 + sy1) / 2, ANX_TOP - 0.01, "chandelier")
    C.pendant(0.0, 69.5, ANX_TOP - 0.01, "chandelier")
    C.pendant(0.0, 55.4, ANX_TOP - 0.01, "lamp")
    C.rug(-1.2, 64.4, 1.2, 74.6, "M_IntCarpetRed", K.TRIM_GOLD, z=z + 0.005)
    for s in (-1, 1):
        x = s * 4.0
        for k, y in enumerate((55.2, 62.7, 73.6)):       # (between the display cases)
            C.prop("SM_Int_Painting", x, y, z + 1.45, -90.0 * s)
            C.wtext(("FOUNDER", "FIRST CHANCELLOR", "HEADMASTER")[k], x - s * 0.0, y, z + 1.3, -90.0 * s, 0.06,
                    (0.15, 0.1, 0.05))
        C.prop("SM_Int_Bench", x - s * 0.3, 65.6, z, -90.0 * s)
        C.prop("SM_Int_PottedPlantB", s * 3.2, y0 + 0.5, z, 0.0)
        C.prop("SM_Int_PottedPlantC", s * 3.25, y1 - 0.45, z, 0.0)
    C.prop("SM_Int_Console", 0.0, y0 + 0.31, z, 180.0)
    trophy(C, -0.4, y0 + 0.3, z + 0.949, 1.0)
    trophy(C, 0.4, y0 + 0.3, z + 0.949, 1.3)
    C.prop("SM_Int_WallClock", 0.0, y0, z + 2.2, 180.0)
    for y, n in ((68.5, "BROADCAST ROOM"), (58.0, "STAFF WORKROOM")):
        _plate_door(C, 4.0, y, -90.0, n, z=z + 2.45)
    for y, n in ((68.5, "OBSERVATION ROOM"), (58.0, "ARCHIVES")):
        _plate_door(C, -4.0, y, 90.0, n, z=z + 2.45)
    C.npc(0.0, 70.0, 180.0, "white", 2.0, z=z)
    for sx in (-1, 1):
        for y in (61.0, 71.6):
            C.prop("SM_Int_Vitrine", sx * 3.63, y, z, -90.0 * sx)
            trophy(C, sx * 3.63, y - 0.4, z + 0.915, 0.9)
            trophy(C, sx * 3.63, y + 0.4, z + 0.915, 1.1)
    C.cam("annex_upper_hall", (2.9, 75.0, z + 1.7), (-0.4, 55.0, z + 0.6), 18)
    # ---------------- archives (west, south)
    room_store(C, -19.5, y0, -4.25, 62.6, "+x", "annex_archives", 121, "ARCHIVES", win="-x",
               wl=wins(ANX_WIN_S, y0, 62.6), z=z, zc=ANX_TOP, sill=ANX_SILL_U)
    # ---------------- observation room (west, north): telescopes at the windows, star charts
    x0, x1, ya, yb = -19.5, -4.25, 62.85, y1
    C.floor(x0, ya, x1, yb, "M_IntCarpetBlue", z=z)
    room_base(C, x0, ya, x1, yb, 122, "school", win="+y", wl=wins(ANX_WIN_NU, x0, x1), z=z, zc=ANX_TOP,
              recess=(), extra_win=[("-x", wins(ANX_WIN_S, ya, yb))], coffer=K.WOOD_DARK, lights=(2, 2), drape="curtain",
              drape_mat="M_IntFabricNavy", wains=NAVY_T, clear=[(x0, ya, x0 + 3.0, ya + 0.5)], sill=ANX_SILL_U)
    for k, x in enumerate(wins(ANX_WIN_NU, x0, x1)):        # telescope on a tripod at each north window
        with C.at(x, yb - 1.0, z, 180.0 + (k * 13) % 30 - 15):
            for a in (0.0, 120.0, 240.0):
                px, py = polar(0.32, a)
                C.nc.beam((px, py, 0.0), (0.0, 0.0, 1.15), 0.025, 0.025, K.BLACK)
            C.nc.beam((0.0, 0.35, 1.0), (0.0, -0.5, 1.45), 0.11, 0.11, K.TRIM_WHITE)
            C.nc.cylinder((0.0, -0.5, 1.4), 0.07, 0.08, K.BLACK, seg=8)
        C.prop("SM_Int_Stool", x + 0.6, yb - 1.4, z, 0.0, 0.75)
    C.mb.cylinder(C.P(-11.8, 68.4, z), 0.25, 0.85, "M_IntWoodDark", seg=10)               # celestial globe
    C.nc.sphere(C.P(-11.8, 68.4, z + 1.15), 0.32, NAVY_T, seg=14, rings=8)
    C.nc.torus(C.P(-11.8, 68.4, z + 1.15), 0.36, 0.015, K.TRIM_GOLD, seg=20, tube_seg=4)
    dining(C, -15.4, 66.8, 0.0, chairs=6, length=1.4, setting=None, z=z)
    with C.at(-15.4, 66.8, z + 0.74, 0.0):
        C.mb.box((0, 0, 0.002), (1.9, 1.1, 0.004), NAVY_T)
    for k in range(4):         # star charts on the table
        C.nc.box(C.P(-16.0 + k * 0.4, 66.75 + (k % 2) * 0.15, z + 0.74), (0.34, 0.26, 0.003), "M_IntPaper")
    C.prop("SM_Int_Binoculars", -14.7, 67.0, z + 0.744, 30.0)
    C.prop("SM_Int_Compass", -15.9, 66.6, z + 0.744, 0.0)
    for k in range(3):
        C.poster(x1, 64.6 + k * 1.3, z + 1.55, -90.0, 0.9, 0.9, NAVY_T, ("ORION", "THE BIG DIPPER", "CASSIOPEIA")[k],
                 (0.9, 0.85, 0.5), 0.06)
        for j in range(6):
            C.nc.sphere(C.P(x1 - 0.015, 64.4 + k * 1.3 + (j * 37 % 7) * 0.08 - 0.2, z + 1.4 + (j * 23 % 5) * 0.08),
                        0.012, K.GLOW, seg=4, rings=2)
    shelf_prop(C, "SM_Int_Bookshelf", -7.4, ya + 0.31, 180.0, 123, z=z)
    shelf_prop(C, "SM_Int_Bookshelf", -8.8, ya + 0.31, 180.0, 124, z=z)
    C.plate(-11.8, ya, z + 2.4, 180.0, "ASTRONOMY CLUB", w=2.2, h=0.24, mat=NAVY_T)
    C.npc(-15.4, 66.0, 0.0, "obelisk", 0.4, z=z)
    zone_dress(C, x0, ya, x1, yb, z, ANX_TOP, 122, rug=True, plants=1, frames=0, banners=0)
    C.cam("annex_observation_room", (x1 - 0.6, ya + 0.6, z + 1.7), (-16.5, yb, z + 1.0), 17)
    # ---------------- staff workroom (east, south): copiers, print tables, pigeon holes
    x0, x1, ya, yb = 4.25, 19.5, y0, 62.6
    C.floor(x0, ya, x1, yb, "M_IntLinoleum", z=z)
    room_base(C, x0, ya, x1, yb, 125, "office", win="+x", wl=wins(ANX_WIN_S, ya, yb), z=z, zc=ANX_TOP,
              recess=(), coffer=K.WOOD_DARK, lights=(3, 2), clear=[(x0, ya, x1, ya + 0.6)], sill=ANX_SILL_U)
    for k, x in enumerate((6.0, 7.4)):
        C.box(x - 0.5, ya + 0.1, z, x + 0.5, ya + 0.75, z + 1.1, K.TRIM_WHITE, mats={"+z": "M_IntSteelBlue"})
        C.box(x - 0.45, ya + 0.15, z + 1.1, x + 0.45, ya + 0.7, z + 1.22, K.TRIM_WHITE)
        C.dt("paper_stack", x + 0.2, ya + 0.45, z + 1.22, 0.0, 6, k)
    for x in (10.4, 14.4):
        conf_table(C, x - 1.2, 56.6, x + 1.2, 58.0, z=z, top=K.TRIM_WHITE)
        for k in range(4):
            C.dt("paper_stack", x - 0.9 + k * 0.6, 57.3, z + 0.74, 0.0, 4 + k, int(x) + k)
        for sy in (-1, 1):
            C.prop("SM_Int_OfficeChair", x, 57.3 + sy * 1.15, z, 0.0 if sy > 0 else 180.0)
    wall_unit(C, "-y", ya, 9.0, 17.0, "cubby", z=z, seed=126, h=1.5)
    wall_unit(C, "+y", yb, 5.0, 12.0, "cabinet", z=z, seed=127)
    C.bulletin(16.5, yb, z + 1.2, 0.0, 2.0, 1.0, "PRINT QUEUE", seed=128)
    C.prop("SM_Int_Box", 18.6, yb - 0.4, z, 10.0)
    C.prop("SM_Int_Box", 18.7, yb - 1.0, z, -15.0)
    C.prop("SM_Int_PottedPlantB", x1 - 0.45, ya + 1.0, z, 0.0)
    C.npc(10.4, 58.4, 180.0, "white", 0.5, z=z)
    zone_dress(C, x0, ya, x1, yb, z, ANX_TOP, 125, rug=True, plants=0, frames=2, banners=0)
    C.bulletin(x0, 55.4, z + 1.2, 90.0, 1.6, 1.0, "JOBS", seed=126)
    C.cam("annex_staff_workroom", (x0 + 0.6, yb - 0.6, z + 1.7), (17.5, ya + 1.0, z + 0.9), 17)
    # ---------------- broadcast room (east, north): mixing desk, microphones, record shelves, ON AIR
    x0, x1, ya, yb = 4.25, 19.5, 62.85, y1
    C.floor(x0, ya, x1, yb, "M_IntCarpetRed", z=z)
    room_base(C, x0, ya, x1, yb, 129, "office", win="+y", wl=wins(ANX_WIN_NU, x0, x1), z=z, zc=ANX_TOP,
              recess=(), extra_win=[("+x", wins(ANX_WIN_S, ya, yb))], coffer=K.WOOD_DARK, lights=(2, 2), drape="curtain",
              drape_mat="M_IntFabricRed", wains=K.WOOD_DARK, clear=[(x0, ya, x0 + 0.6, yb)], sill=ANX_SILL_U)
    # sound-proofed booth wall with a window, mixing desk in front of it
    C.box(10.0, 67.25, z, 19.5, 67.45, ANX_TOP - 0.16, "M_IntCork")
    C.box(12.8, 67.2, z + 1.0, 15.2, 67.5, z + 2.2, "M_IntGlassClear")
    C.box(11.8, 66.05, z, 16.2, 66.85, z + 0.85, K.BLACK, mats={"+z": "M_IntSteelBlue"})            # mixing desk
    for k in range(16):
        C.box(11.95 + k * 0.26, 66.2, z + 0.85, 12.05 + k * 0.26, 66.6, z + 0.88,
              ("M_DuelFieldGlow", K.TRIM_WHITE, "M_IntFabricRed")[k % 3], nc=True)
    for x in (12.3, 15.7):
        C.box(x - 0.3, 66.6, z + 0.85, x + 0.3, 66.8, z + 1.25, K.BLACK, nc=True)
        C.box(x - 0.26, 66.59, z + 0.89, x + 0.26, 66.6, z + 1.21, "M_IntScreen", nc=True)
    for x in (13.0, 15.0):
        C.prop("SM_Int_OfficeChair", x, 65.35, z, 180.0)
    for x in (13.4, 14.6):      # microphones in the booth
        C.nc.cylinder(C.P(x, 69.4, z), 0.12, 0.02, K.BLACK, seg=8)
        C.nc.cylinder(C.P(x, 69.4, z), 0.012, 1.45, K.METAL, seg=6)
        C.nc.sphere(C.P(x, 69.4, z + 1.5), 0.05, K.BLACK, seg=8, rings=4)
    dining(C, 14.0, 71.2, 0.0, chairs=4, length=1.2, z=z)
    C.box(13.4, 67.15, z + 2.45, 14.6, 67.25, z + 2.75, K.BLACK, nc=True)
    C.box(13.45, 67.14, z + 2.5, 14.55, 67.15, z + 2.7, "M_DetLed", nc=True)
    C.text("ON AIR", 14.0, 67.13, z + 2.6, 0.0, 0.12, (1, 1, 1), emissive=True)
    for k in range(3):
        shelf_prop(C, "SM_Int_Bookshelf", 5.6 + k * 1.4, ya + 0.31, 180.0, 130 + k, z=z)
    C.box(x0, 64.0, z + 2.0, x0 + 0.4, 64.6, z + 2.5, K.BLACK)
    C.box(x0, 66.2, z + 2.0, x0 + 0.4, 66.8, z + 2.5, K.BLACK)
    C.prop("SM_Int_SofaB", 7.6, yb - 0.6, z, 0.0)
    C.prop("SM_Int_CoffeeTableB", 7.6, yb - 1.8, z, 0.0)
    C.poster(x0, 70.0, z + 1.6, 90.0, 0.7, 1.0, "M_IntPoster1", "ACADEMY RADIO", size=0.07)
    C.npc(13.0, 65.35, 0.0, "ra", 0.3, z=z)
    C.cam("annex_broadcast_room", (x0 + 0.7, ya + 0.6, z + 1.7), (17.5, 71.0, z + 1.0), 17)


# ---------------------------------------------------------------------------- interiors: lobby side rooms
def _lobby_room(C, y0, y1, ydoor, title, hall_side):
    """Small room against the lobby's west wall (inside x -29 .. -22.25, y y0 .. y1) with a blue / gold fascia
    like the card shop. hall_side: 'n' or 's' - the second wall that faces the lobby."""
    z, h = FLOOR, 5.0
    kw = dict(base=BLUE_T, trim="M_Gold", trim_in=K.TRIM_WOOD)
    ya, yb = (y0, y1 + 0.25) if hall_side == "n" else (y0 - 0.25, y1)
    C.wall((-22.0, ya), (-22.0, yb), z, h, 0.25, "M_AcademyWall", inner=K.PLASTER_CREAM,
           ops=[K.Door(ydoor - ya, 1.8, 2.8, "academy_wood", double=True)], **kw)
    if hall_side == "n":
        C.wall((-22.25, yb), (-29.0, yb), z, h, 0.25, "M_AcademyWall", inner=K.PLASTER_CREAM, **kw)
    else:
        C.wall((-29.0, ya), (-22.25, ya), z, h, 0.25, "M_AcademyWall", inner=K.PLASTER_CREAM, **kw)
    C.box(-29.0, ya, z + h, -22.0, yb, z + h + 0.35, "M_AcademyWall", mats={"-z": K.CEIL})
    # fascia: blue band with gold lines on the two hall-facing sides
    e0, e1 = (ya, yb + 0.18) if hall_side == "n" else (ya - 0.18, yb)
    C.box(-22.0, e0, z + h - 0.6, -21.82, e1, z + h + 0.35, "M_AcademyBlue")
    f0, f1 = (yb, yb + 0.18) if hall_side == "n" else (ya - 0.18, ya)
    C.box(-29.0, f0, z + h - 0.6, -22.0, f1, z + h + 0.35, "M_AcademyBlue")
    for zz in (z + h - 0.66, z + h + 0.35):
        C.box(-21.84, e0 - 0.02 * (hall_side == "s"), zz, -21.78, e1 + 0.02 * (hall_side == "n"), zz + 0.06, "M_Gold")
    C.text(title, -21.77, (y0 + y1) / 2, z + h - 0.38, 90.0, 0.42, (1.0, 0.86, 0.4), emissive=True)
    C.floor(-29.0, y0, -22.25, y1, "M_IntCarpetBlue")
    room_base(C, -29.0, y0, -22.25, y1, int(-y0), "office", lights=(1, 2), wains=BLUE_T,
              clear=[(-29.0, y0, -28.2, y1)])


def _lobby_rooms(C):
    z = FLOOR
    # ---------------- admissions office (south-west corner)
    y0, y1 = LY0 + LWALL, -54.25
    _lobby_room(C, y0, y1, -61.0, "ADMISSIONS", "n")
    C.box(-25.2, -63.6, z, -24.6, -58.4, z + 1.0, "M_IntWood", mats={"+x": BLUE_T})
    C.box(-25.3, -63.7, z + 1.0, -24.5, -58.3, z + 1.06, "M_Marble")
    for k, y in enumerate((-62.6, -59.4)):
        C.prop("SM_Int_OfficeDesk", -27.4, y, z, -90.0)
        C.prop("SM_Int_OfficeChair", -28.4, y, z, 90.0)
        on_top(C, -27.4, y, z + 0.788, -90.0, 1.6, 0.7, "reception", 140 + k)
    for x in (-28.35, -27.1):
        C.prop("SM_Int_Cabinet", x, y1 - 0.33, z, 0.0)
    C.prop("SM_Int_Drawers", -25.7, y1 - 0.3, z, 0.0)
    for k in range(4):                          # brochure rack + waiting chairs on the lobby side of the counter
        C.box(-22.6, -63.4 + k * 0.3, z + 0.8 + k * 0.0, -22.3, -63.2 + k * 0.3, z + 1.1, K.POSTERS[k], nc=True)
    C.dt("calendar", -29.0, -56.3, z + 1.6, 90.0, 12)
    zone_dress(C, -29.0, y0, -22.25, y1, z, CZ, 12, plants=1, frames=2, banners=0)
    for k in range(3):
        C.prop("SM_Int_WoodChair", -22.75, -57.4 + k * 0.6, z, -90.0)
    C.poster(-29.0, -63.4, z + 1.7, 90.0, 0.7, 1.0, "M_IntPoster1", "APPLY NOW!", size=0.07)
    C.poster(-24.4, y1, z + 2.6, 0.0, 1.6, 1.0, "M_IntPoster2", "ENTRANCE EXAM RESULTS", size=0.08)
    C.box(-23.0, y1 - 0.6, z, -22.4, y1 - 0.05, z + 1.2, K.TRIM_WHITE)                       # water cooler
    C.nc.cylinder(C.P(-22.7, y1 - 0.33, z + 1.2), 0.15, 0.4, "M_IntGlassClear", seg=10)
    C.prop("SM_Int_PottedPlantB", -23.0, y0 + 0.5, z, 0.0)
    C.prop("SM_Int_WallClock", -29.0, -57.5, z + 2.6, 90.0)
    for y in (-62.0, -57.0):
        C.pendant(-25.6, y, CZ, "lamp")
    C.npc(-26.6, -60.0, 90.0, "white", 0.5)
    C.cam("lobby_admissions", (-23.0, -55.0, z + 1.7), (-28.5, -63.5, z + 0.9), 17)
    # ---------------- duel disk service (north-west corner)
    y0, y1 = -33.75, LY1 - LWALL
    _lobby_room(C, y0, y1, -28.0, "DUEL DISK SERVICE", "s")
    C.box(-29.0, -32.4, z, -28.2, -25.0, z + 0.95, K.METAL, mats={"+z": "M_IntWood"})
    for k in range(4):
        duel_disk(C, -28.6, -31.6 + k * 1.6, z + 0.98, 80.0 + 7 * k)
    C.box(-28.98, -30.0, z + 1.4, -28.94, -27.0, z + 2.6, "M_IntBlack", nc=True)
    C.box(-28.94, -29.9, z + 1.5, -28.92, -27.1, z + 2.5, "M_IntScreen", nc=True)
    C.wtext("DISK DIAGNOSTICS: OK", -28.92, -28.5, z + 2.0, 90.0, 0.12, (1, 1, 1), out=0.01, emissive=True)
    for k in range(4):
        C.prop("SM_Int_SteelShelves", -27.6 + k * 1.3, y1 - 0.3, z, 0.0)
        for j in range(2):
            duel_disk(C, -27.75 + k * 1.3, y1 - 0.3, z + 0.7 + j * 0.6, 0.0)
    C.box(-25.0, -31.6, z, -24.4, -25.4, z + 1.0, BLUE_T, mats={"+x": "M_IntWood"})
    C.box(-25.1, -31.7, z + 1.0, -24.3, -25.3, z + 1.06, K.TRIM_WHITE)
    duel_disk(C, -24.7, -27.0, z + 1.06, 70.0)
    for k in range(2):
        C.prop("SM_Int_Stool", -27.6, -31.0 + k * 3.0, z, 0.0)
    C.prop("SM_Int_Box", -25.8, y0 + 0.4, z, 10.0)
    C.prop("SM_Int_Box", -25.2, y0 + 0.4, z, -20.0)
    C.prop("SM_Int_HandTruck", -23.0, y0 + 0.5, z, 30.0)
    C.poster(-26.0, y0, z + 2.2, 180.0, 1.8, 1.0, "M_IntPoster1", "REPAIRS & UPGRADES", size=0.09)
    C.pendant(-25.6, -30.6, CZ, "industrial")
    C.pendant(-25.6, -26.4, CZ, "industrial")
    C.prop("SM_Int_ToolCart", -26.6, y1 - 1.6, z, 90.0)
    for k in range(4):       # parts bins on the steel shelves' end wall, cables, a soldering station
        C.box(-28.95, y1 - 1.4, z + 1.4 + k * 0.3, -28.6, y1 - 0.05, z + 1.62 + k * 0.3, "M_IntSteelBlue", nc=True)
    C.dt("card_spread", -24.7, -30.4, z + 1.06, 90.0, 5, 3)
    C.dt("mug", -24.7, -25.9, z + 1.06, 5)
    C.npc(-25.6, -28.4, 90.0, "white", 0.5)
    C.cam("lobby_duel_disk_service", (-22.9, -33.2, z + 1.8), (-28.6, -24.0, z + 0.9), 17)


# ---------------------------------------------------------------------------- interiors: towers
TOWER_NAMES = {(-1, True): "SLIFER TOWER", (1, True): "RA TOWER", (-1, False): "OBELISK TOWER (NORTH-WEST)",
               (1, False): "OBELISK TOWER (NORTH-EAST)"}


def _vitrine_at(C, x, y, z, content="trophy"):
    """Glass display case (any floor height)."""
    C.box(x - 0.35, y - 0.6, z, x + 0.35, y + 0.6, z + 0.9, "M_IntWoodDark")
    C.box(x - 0.32, y - 0.57, z + 0.9, x + 0.32, y + 0.57, z + 1.5, "M_IntGlassClear")
    C.box(x - 0.35, y - 0.6, z + 1.5, x + 0.35, y + 0.6, z + 1.55, K.TRIM_GOLD)
    for k in range(3):
        if content == "trophy":
            trophy(C, x, y - 0.35 + k * 0.35, z + 0.9, 0.9 + 0.2 * (k == 1))
        else:
            card_fan(C, x, y - 0.35 + k * 0.35, z + 0.91, 3, 90.0)


def _tower_interior(C, accent, name, cam):
    """Stair hall in a tower base (tower frame: entrance in the local south wall at ground level, the landing
    at FLOOR in the back leads through the end pavilion wall into its corridor)."""
    i = TW_H - 0.5          # inside half width
    # (2 mm over the floor: on it, the closed space inside the block counts as a room nobody can reach)
    C.box(-i, 2.5, TW_Z + 0.002, i, TW_H, FLOOR, "M_AcademyWall", mats={"+z": K.MARBLEFLOOR, "-y": IN_WALL})
    C.box(-i, 2.5, FLOOR, i, 2.55, FLOOR + 0.004, K.TRIM_GOLD)                 # nosing: inlay and edge strips
    for sx in (-1, 1):
        a, b = sorted((sx * 1.8, sx * i))
        C.box(a, 2.485, FLOOR - 0.12, b, 2.5, FLOOR + 0.004, K.TRIM_GOLD)
    n, run = 10, 0.3
    ys = 2.5 - n * run
    a = math.degrees(math.atan2(*reversed(C.F.v(0.0, 1.0))))
    with C.mb.at(C.P(0.0, ys, 0.0), rot=a):
        C.mb.stairs((0, 0, 0), 0.0, 3.6, n, FLOOR / n, run, K.MARBLEFLOOR)
    for k in range(n):        # red carpet runner
        C.box(-1.1, ys + k * run, FLOOR / n * (k + 1), 1.1, ys + (k + 1) * run, FLOOR / n * (k + 1) + 0.01,
              "M_IntCarpetRed", nc=True)
    C.rug(-1.1, 2.55, 1.1, 5.0, "M_IntCarpetRed", K.TRIM_GOLD, z=FLOOR + 0.005)
    for sx in (-1, 1):
        x = sx * 1.9
        C.mb.beam(C.P(x, ys - 0.1, 0.95), C.P(x, 2.5, FLOOR + 0.95), 0.07, 0.06, K.TRIM_GOLD)
        for k in range(0, n + 1, 2):
            C.box(x - 0.02, ys + k * run + 0.1, FLOOR / n * k, x + 0.02, ys + k * run + 0.14, FLOOR / n * k + 0.95,
                  K.TRIM_GOLD)
        K.railing(C.mb, [C.F.p(sx * (i - 0.2), 2.6), C.F.p(sx * 1.9, 2.6)], FLOOR, 1.0, K.TRIM_GOLD, spacing=0.3)
        plinth_bust(C, sx * 3.3, ys - 0.6, 0.0, z=0.0)
        C.prop("SM_Int_Bench", sx * (i - 0.3), -2.0, 0.0, -90.0 * sx)
        C.prop("SM_Int_PottedPlantB", sx * (i - 0.5), -i + 0.5, 0.0, 0.0)
        C.prop("SM_Int_PottedPlant", sx * (i - 0.4), TW_H - 0.4, FLOOR, 0.0)
    C.rug(-2.0, -3.9, 2.0, -1.2, accent, K.TRIM_GOLD, z=TW_Z + 0.005)
    banner(C.nc, C.P(0.0, TW_H - 0.22, TW_CEIL - 0.3), C.F.yaw(0.0), 1.8, 2.6, accent)
    C.wtext(name, 0.0, -i, 5.0, 180.0, 0.3, (0.1, 0.2, 0.55))
    C.wtext("PAVILION  ^", 0.0, TW_H, FLOOR + 3.1, 0.0, 0.2, (0.1, 0.2, 0.55))
    C.pendant(0.0, -1.8, TW_CEIL, "chandelier")
    C.light(0.0, 4.2, FLOOR + 3.0, 2500, 8)
    # entrance hall dressing: wainscot, portraits + plaques below the tall windows, display cases, notice
    # board, umbrella stands and a doormat by the doors
    C.wainscot((-i, -i), (i, -i), 0.0, 1.2, BLUE_T, K.TRIM_GOLD, gaps=[(i - 1.75, i + 1.75)])
    C.wainscot((i, -i), (i, ys - 0.2), 0.0, 1.2, BLUE_T, K.TRIM_GOLD)
    C.wainscot((-i, ys - 0.2), (-i, -i), 0.0, 1.2, BLUE_T, K.TRIM_GOLD)
    for sx in (-1, 1):
        for k, y in enumerate((-3.1, 0.0)):
            C.prop("SM_Int_Painting", sx * (i - 0.02), y + 1.45, 1.5, -90.0 * sx)
        _vitrine_at(C, sx * (i - 0.45), -3.25, 0.0, "trophy" if sx > 0 else "cards")
        open_bin(C, sx * 2.6, -i + 0.35, 0.0, 0.14, 0.55, BLUE_T, seg=10)
        C.nc.cylinder(C.P(sx * 2.6, -i + 0.35, 0.3), 0.02, 0.6, "M_IntFabricNavy", seg=6)
    C.rug(-1.6, -i + 0.05, 1.6, -i + 1.3, "M_IntWoodDark", K.TRIM_GOLD, z=TW_Z + 0.005)
    for sx in (-1, 1):
        banner(C.nc, C.P(sx * 3.2, -i + 0.1, 6.4), C.F.yaw(180.0), 1.6, 3.2, accent)
        C.prop("SM_Int_Painting", sx * 3.4, -i, 1.7, 180.0)
        banner(C.nc, C.P(sx * 2.8, -1.5, TW_CEIL - 0.16), C.F.yaw(90.0 * sx), 1.2, 3.0, "M_AcademyYellow")
    for sx in (-1, 1):
        C.prop("SM_Int_Vitrine", sx * (i - 0.34), 1.4, 0.0, -90.0 * sx)
        trophy(C, sx * (i - 0.34), 1.0, 0.915, 1.0)
        card_fan(C, sx * (i - 0.34), 1.8, 1.375, 3, 90.0)
    C.cam(cam, (-i + 0.7, -i + 0.6, 1.7), (1.2, TW_H, 3.0), 17)


def _interiors(aset, mb, nc):
    for (cx, cy, accent, front) in ((-101.0, -46.0, "M_AcademyRed", True), (101.0, -46.0, "M_AcademyYellow", True),
                                    (-101.0, 56.0, "M_AcademyBlue", False), (101.0, 56.0, "M_AcademyBlue", False)):
        s = 1 if cx > 0 else -1
        name = TOWER_NAMES[(s, front)]
        cam = f"tower_{'E' if s > 0 else 'W'}{'S' if front else 'N'}"
        _tower_interior(Ctx(aset, mb, nc, tower_frame(cx, cy, front)), accent, name, cam)
    _annex_interior(Ctx(aset, mb, nc))
    _lobby_rooms(Ctx(aset, mb, nc))
    for s in (-1, 1):
        C = Ctx(aset, mb, nc, Fr.make(mx=s < 0))
        _end_block_interior(C, s)       # first: it cuts the openings into the wing (x 88) that the wing's
        _wing_interior(C, s)            # wainscots, fixtures and furniture keep clear of


# ============================================================================ PLAZA
FK = 1.3        # fountain scale
FR = 14.3 * FK  # kerb outer radius
FOUNTAIN_JETS, FOUNTAIN_JET_A0, FOUNTAIN_JET_LAND = 12, 15.0, 4.7   # jet ring: count, first angle, landing r


def _fountain(mb, nocol, aset):
    seg = 48
    with mb.at((0, 0, 0), scale=FK), nocol.at((0, 0, 0), scale=FK):
        # outer basin: outer wall + rim (marble), inner wall + floor (pale: the water gives the colour; blue tiles under it made a cobalt sheet)
        mb.lathe([(9.4, -0.4), (9.4, 0.45)], "M_Marble", seg=seg, cap_top=False, cap_bottom=False)
        mb.lathe([(9.4, 0.45), (9.25, 0.62), (8.95, 0.68), (8.7, 0.62), (8.6, 0.5)], "M_Marble", seg=seg,
                 cap_top=False, cap_bottom=False)
        mb.lathe([(8.6, 0.5), (8.6, 0.1)], "M_Marble", seg=seg, cap_top=False, cap_bottom=False)
        mb.lathe([(8.6, 0.1), (1.6, 0.1)], "M_Marble", seg=seg, cap_top=True, cap_bottom=False)
        # gold rim inlay
        ring_sector(mb, (0, 0), 8.9, 9.0, 0.0, 360.0, 0.6, 0.685, "M_Gold", faces="t", n=seg)
        # pedestal, middle bowl, upper column, top bowl
        mb.lathe([(1.6, 0.1), (1.6, 0.4), (1.2, 0.55)], "M_Marble", seg=32, cap_top=False, cap_bottom=False)
        mb.lathe([(1.2, 0.55), (0.9, 0.9), (0.85, 2.0), (1.2, 2.35)], "M_Marble", seg=32, cap_top=False,
                 cap_bottom=False)
        mb.lathe([(1.2, 2.35), (2.4, 2.6), (3.25, 2.95), (3.4, 3.25)], "M_Marble", seg=seg, cap_top=False,
                 cap_bottom=False)
        mb.lathe([(3.4, 3.25), (3.2, 3.32), (3.05, 3.2)], "M_Gold", seg=seg, cap_top=False, cap_bottom=False)
        mb.lathe([(3.05, 3.2), (2.4, 3.0), (0.6, 2.85)], "M_Marble", seg=seg, cap_top=False, cap_bottom=False)
        mb.lathe([(0.6, 2.85), (0.5, 3.1), (0.45, 4.3), (0.75, 4.55)], "M_Marble", seg=24, cap_top=False,
                 cap_bottom=False)
        mb.lathe([(0.75, 4.55), (1.5, 4.75), (1.8, 4.98)], "M_Marble", seg=32, cap_top=False, cap_bottom=False)
        mb.lathe([(1.8, 4.98), (1.68, 5.05), (1.55, 4.98)], "M_Gold", seg=32, cap_top=False, cap_bottom=False)
        mb.lathe([(1.55, 4.98), (0.45, 4.85)], "M_Marble", seg=32, cap_top=False, cap_bottom=False)
        mb.lathe([(0.45, 4.85), (0.38, 5.6), (0.6, 5.72), (0.6, 5.9)], "M_Gold", seg=16, cap_top=True,
                 cap_bottom=False)
        # crest statue on top (two-sided)
        emblem(mb, (0.0, 0.0, 7.65), 1.75, yaw=0.0, depth=0.18)
        emblem(mb, (0.0, 0.0, 7.65), 1.75, yaw=180.0, depth=0.18)
        # water (no collision, assets/fountain.py): three pools, two sheets spilling over the bowl lips on
        # ballistic curves, a ring of twelve jets arcing in from gold nozzles, foam wherever water lands
        disc(nocol, (0, 0), 8.62, 0.5, FT.WATER, seg=seg)
        disc(nocol, (0, 0), 3.1, 3.12, FT.WATER, seg=seg)
        disc(nocol, (0, 0), 1.6, 4.96, FT.WATER, seg=32)
        r_low = FT.overflow_sheet(nocol, (0, 0), 3.42, 3.28, 0.5, seg=seg)
        r_mid = FT.overflow_sheet(nocol, (0, 0), 1.82, 5.0, 3.12, seg=32, v0=0.45)
        FT.foam_ring(nocol, (0, 0), r_low - 0.3, r_low + 0.5, 0.515, seg=seg)
        FT.foam_ring(nocol, (0, 0), r_mid - 0.2, r_mid + 0.35, 3.135, seg=32)
        for k in range(FOUNTAIN_JETS):
            a = FOUNTAIN_JET_A0 + 360.0 * k / FOUNTAIN_JETS
            p0, p1 = polar(7.6, a), polar(FOUNTAIN_JET_LAND, a)
            mb.sphere((p0[0], p0[1], 0.5), 0.13, "M_Gold", seg=8, rings=4, hemi=True)        # nozzle
            end = FT.jet_arc(nocol, (p0[0], p0[1], 0.56), (p1[0], p1[1], 0.5), 1.9)
            FT.foam_patch(nocol, (end[0], end[1], 0.52), 0.4)
        # paving rosette and kerb around the fountain
        for k in range(24):
            a0 = k * 15.0
            ring_sector(mb, (0, 0), 9.4, 13.8, a0, a0 + 15.0, 0.0, 0.03,
                        "M_Marble" if k % 2 == 0 else "M_AcademyStone", faces="t", n=2)
        ring_sector(mb, (0, 0), 13.0, 13.3, 0.0, 360.0, 0.0, 0.04, "M_AcademyBlue", faces="t", n=64)
        ring_sector(mb, (0, 0), 13.8, 14.3, 0.0, 360.0, -0.3, 0.14, "M_AcademyStone", faces="tio", n=64)
    aset.emitter("mist", (0.0, 0.0, 3.5 * FK), scale=1.6 * FK)
    aset.emitter("mist", (0.0, 0.0, 0.9 * FK), scale=2.4 * FK)
    # droplets thrown up where the water lands: both sheets and every jet
    aset.emitter("spray", (0.0, 0.0, 0.5 * FK), scale=FK, ring=r_low * FK)
    aset.emitter("spray", (0.0, 0.0, 3.12 * FK), scale=0.7 * FK, ring=r_mid * FK)
    aset.emitter("spray", (0.0, 0.0, 0.5 * FK), scale=0.8 * FK, ring=FOUNTAIN_JET_LAND * FK,
                 points=FOUNTAIN_JETS, angle0=FOUNTAIN_JET_A0)
    for k in range(FOUNTAIN_JETS):       # every jet frays into droplets on its way down
        a = FOUNTAIN_JET_A0 + 360.0 * k / FOUNTAIN_JETS
        p0, p1 = polar(7.6 * FK, a), polar(FOUNTAIN_JET_LAND * FK, a)
        FT.jet_droplets(aset, (p0[0], p0[1], 0.56 * FK), (p1[0], p1[1], 0.5 * FK), 1.9 * FK, scale=FK)
    aset.audio("A_Waterfall", (0.0, 0.0, 1.5), radius=25.0 * FK)
    for k in range(4):
        p = polar(6.0 * FK, 45 + 90 * k)
        aset.light((p[0], p[1], 0.45 * FK), (0.6, 0.85, 1.0), 2500, 9, night_only=True)
    aset.light((0.0, 0.0, 10.0 * FK), (1.0, 0.85, 0.55), 5000, 12, night_only=True)


def _paving(mb):
    """Stone processional bands on both axes with marble borders (2 cm inlays over the terrain paving)."""
    r0 = math.sqrt(FR * FR - 7.0 * 7.0) - 0.6
    for sgn in (-1, 1):
        ya, yb = sorted((sgn * r0, sgn * 54.5))
        mb.box_mm((-7.0, ya, -0.1), (7.0, yb, 0.02), "M_AcademyStone", skip=("-z",))
        xa, xb = sorted((sgn * r0, sgn * 97.0))
        mb.box_mm((xa, -7.0, -0.1), (xb, 7.0, 0.02), "M_AcademyStone", skip=("-z",))
        for e in (-1, 1):
            mb.box_mm((e * 7.0 - 0.35, ya, -0.1), (e * 7.0 + 0.35, yb, 0.03), "M_Marble", skip=("-z",))
            mb.box_mm((xa, e * 7.0 - 0.35, -0.1), (xb, e * 7.0 + 0.35, 0.03), "M_Marble", skip=("-z",))
        # cross strips every 6 m
        for k in range(int((54.5 - r0) // 6.0)):
            y = sgn * (r0 + 3.0 + 6.0 * k)
            mb.box_mm((-6.65, y - 0.15, -0.1), (6.65, y + 0.15, 0.025), "M_Marble", skip=("-z",))
        for k in range(int((97.0 - r0) // 6.0)):
            x = sgn * (r0 + 3.0 + 6.0 * k)
            mb.box_mm((x - 0.15, -6.65, -0.1), (x + 0.15, 6.65, 0.025), "M_Marble", skip=("-z",))


def _bed(mb, aset, sx, sy):
    # quadrant garden bed, inner corner chamfered toward the fountain
    base = [(30.0, 14.0), (72.0, 14.0), (72.0, 46.0), (24.0, 46.0), (24.0, 20.0)]
    pts = [(x * sx, y * sy) for x, y in base]
    if sx * sy < 0:
        pts.reverse()
    n = len(pts)
    for i in range(n):
        mb.wall(pts[i], pts[(i + 1) % n], -0.3, 0.85, 0.45, "M_AcademyStone", cap_mat="M_Marble")
    fill = inset_poly(pts, 0.44)
    mb.prism(fill, -0.3, 0.38, "M_Soil", top_mat="M_PlazaLawn", cap_bottom=False)
    # clipped hedge border
    mb.slab_ring(inset_poly(pts, 0.5), inset_poly(pts, 1.3), 0.38, 1.05, "M_Hedge")
    # central flower island with a rosette of flower rings
    c = (sx * 49.0, sy * 30.0)
    pal = {(1, 1): ("M_FlowerBlue", "M_FlowerWhite"), (-1, 1): ("M_FlowerRed", "M_FlowerYellow"),
           (1, -1): ("M_FlowerYellow", "M_FlowerWhite"), (-1, -1): ("M_FlowerRed", "M_FlowerWhite")}[(sx, sy)]
    ring_sector(mb, c, 3.6, 4.0, 0.0, 360.0, 0.38, 0.75, "M_Marble", faces="tio", n=24)
    mb.cylinder((*c, 0.38), 3.6, 0.3, "M_Soil", seg=24, cap_bottom=False)
    for k in range(12):
        a0 = k * 30.0
        ring_sector(mb, c, 6.0, 9.0, a0 + 1.5, a0 + 28.5, 0.38, 0.6, pal[k % 2], faces="tioab", n=4)
    ring_sector(mb, c, 9.6, 10.4, 0.0, 360.0, 0.38, 0.62, "M_FlowerYellow" if sx > 0 else "M_FlowerRed",
                faces="tio", n=48)
    aset.prop("SM_BroadTree_C", (c[0], c[1], 0.68), 0.0)
    # topiaries
    for dx, dy in ((14.5, 0.0), (-14.5, 0.0), (0.0, 12.5), (0.0, -12.5)):
        tx, ty = c[0] + dx, c[1] + dy
        mb.cylinder((tx, ty, 0.38), 0.7, 0.5, "M_AcademyStone", seg=8, smooth=False, cap_bottom=False)
        mb.cone((tx, ty, 0.88), 1.0, 3.0, "M_Hedge", seg=10, smooth=False)
        mb.sphere((tx, ty, 4.1), 0.35, "M_Gold", seg=8, rings=6)
    # palms in the outer corners, flower bushes along the inner edge
    aset.prop("SM_PalmTree_A", (sx * 67.5, sy * 41.5, 0.38), sx * 20.0)
    aset.prop("SM_PalmTree_B", (sx * 67.5, sy * 18.5, 0.38), -sx * 35.0)
    aset.prop("SM_PalmTree_B", (sx * 29.0, sy * 41.5, 0.38), sx * 60.0)
    for k, x in enumerate((34.0, 42.0, 56.0, 64.0)):
        aset.prop(("SM_FlowerBush_Red", "SM_FlowerBush_Yellow", "SM_FlowerBush_Blue", "SM_FlowerBush_White")[k],
                  (sx * x, sy * 17.2, 0.38), 0.0)


def build_plaza():
    aset = AssetSet("plaza")
    mb = aset.mesh("Plaza_Main")
    nocol = aset.mesh("Plaza_NoCol")
    _fountain(mb, nocol, aset)
    _paving(mb)
    for sx in (-1, 1):
        for sy in (-1, 1):
            _bed(mb, aset, sx, sy)
    # ---- south entrance gate (road arrives at (0, -55))
    gy = -55.0
    for s in (-1, 1):
        px = s * 9.0
        mb.box_mm((px - 1.6, gy - 1.6, -1.0), (px + 1.6, gy + 1.6, 0.8), "M_AcademyStone")
        mb.box_mm((px - 1.4, gy - 1.4, 0.8), (px + 1.4, gy + 1.4, 11.2), "M_AcademyWall")
        rect_band(mb, px - 1.4, gy - 1.4, px + 1.4, gy + 1.4, 6.6, 7.6, 0.12, "M_AcademyBlue")
        rect_band(mb, px - 1.4, gy - 1.4, px + 1.4, gy + 1.4, 7.6, 7.75, 0.18, "M_Gold")
        rect_band(mb, px - 1.4, gy - 1.4, px + 1.4, gy + 1.4, 10.8, 11.2, 0.2, "M_Gold")
        mb.pyramid((px, gy, 11.2), 3.2, 3.2, 2.6, "M_Gold")
        for yy, yw in ((gy - 1.4, 0.0), (gy + 1.4, 180.0)):
            roundel(mb, (px, yy, 4.4), yw, 0.8, "M_AcademyRed" if s < 0 else "M_AcademyYellow")
        aset.light((px, gy - 1.5, 6.0), (1.0, 0.82, 0.55), 6000, 16, night_only=True)
        aset.light((px, gy + 1.5, 6.0), (1.0, 0.82, 0.55), 4000, 14, night_only=True)
        # low planter walls along the south edge
        xa, xb = sorted((s * 10.6, s * 44.0))
        mb.box_mm((xa, gy - 0.5, -0.3), (xb, gy + 0.5, 0.85), "M_AcademyStone")
        mb.box_mm((xa, gy - 0.6, 0.85), (xb, gy + 0.6, 0.97), "M_Marble")
        mb.box_mm((xa + 0.2, gy - 0.35, 0.97), (xb - 0.2, gy + 0.35, 1.55), "M_Hedge")
        ex = s * 44.0
        mb.box_mm((ex - 0.8, gy - 0.8, -0.3), (ex + 0.8, gy + 0.8, 1.4), "M_AcademyWall")
        mb.box_mm((ex - 0.9, gy - 0.9, 1.4), (ex + 0.9, gy + 0.9, 1.55), "M_Gold")
        aset.prop("SM_StoneLantern", (ex, gy, 1.55), 0.0)
    mb.box_mm((-10.6, gy - 1.0, 8.6), (10.6, gy + 1.0, 10.6), "M_AcademyBlue")
    mb.box_mm((-10.7, gy - 1.1, 8.45), (10.7, gy + 1.1, 8.6), "M_Gold")
    mb.box_mm((-10.7, gy - 1.1, 10.6), (10.7, gy + 1.1, 10.8), "M_Gold")
    mb.box_mm((-1.0, gy - 0.3, 10.8), (1.0, gy + 0.3, 11.4), "M_Gold")
    emblem(mb, (0.0, gy, 13.25), 1.95, yaw=0.0, depth=0.2)
    emblem(mb, (0.0, gy, 13.25), 1.95, yaw=180.0, depth=0.2)
    aset.text("DUEL ACADEMY", (0.0, gy - 1.03, 9.6), 0.0, size=1.2, color=(1.0, 0.85, 0.35), emissive=True)
    aset.text("WELCOME BACK", (0.0, gy + 1.03, 9.6), 180.0, size=0.9, color=(1.0, 0.85, 0.35), emissive=True)
    # ---- flagpoles on octagonal bases (north edge, facing the academy steps)
    for x, y, f in ((-8.0, 48.0, "SM_Flagpole_Red"), (0.0, 49.0, "SM_Flagpole_Blue"),
                    (8.0, 48.0, "SM_Flagpole_Yellow")):
        mb.cylinder((x, y, -0.3), 1.2, 0.75, "M_Marble", seg=8, cap_bottom=False, smooth=False)
        mb.cylinder((x, y, 0.32), 1.25, 0.1, "M_Gold", seg=8, cap_bottom=False, smooth=False)
        aset.prop(f, (x, y, 0.45), 0.0)
        aset.light((x, y - 2.0, 1.0), (1.0, 0.9, 0.7), 2500, 10, night_only=True)
    # ---- direction board (west of the main axis, facing the arriving road)
    bo, byaw = (-15.0, -41.0, 0.0), 20.0
    with mb.at(bo, rot=byaw):
        for sx in (-1, 1):
            mb.box((sx * 3.4, 0.0, 0.3), (0.9, 0.9, 1.2), "M_AcademyStone")
            mb.box((sx * 3.4, 0.0, 2.6), (0.4, 0.4, 4.2), "M_AcademyWall")
        mb.box((0.0, 0.0, 3.05), (6.4, 0.22, 3.1), "M_AcademyBlue")
        mb.box((0.0, 0.0, 4.65), (6.9, 0.3, 0.14), "M_Gold")
        mb.box((0.0, 0.0, 1.45), (6.9, 0.3, 0.14), "M_Gold")
        mb.gable_roof((0.0, 0.0, 4.95), 7.4, 0.8, 0.55, "M_AcademyRoof", overhang=0.3, thick=0.15,
                      gable_mat="M_AcademyBlue")
        mb.box((0.0, 0.0, 4.85), (7.2, 0.6, 0.2), "M_AcademyBlue")
    lines = [
        ("ACADEMY ISLAND - DIRECTIONS", 0.3, (1.0, 0.85, 0.35)),
        ("^   DUEL ACADEMY  /  GRAND DUEL ARENA", 0.19, (1, 1, 1)),
        ("^   GIRLS' DORM  &  ACADEMY LAKE  (N)", 0.19, (1, 1, 1)),
        ("^>  VOLCANO  /  HOT SPRINGS  (NE)", 0.19, (1, 1, 1)),
        (">   FOREST  /  ABANDONED DORM - OFF LIMITS!  (E)", 0.19, (1.0, 0.6, 0.55)),
        ("<^  OBELISK BLUE DORM  (NW)", 0.19, (0.6, 0.75, 1.0)),
        ("<   SLIFER RED DORM  /  WEST CLIFFS  (W)", 0.19, (1.0, 0.55, 0.5)),
        ("<v  RA YELLOW DORM  (SW)", 0.19, (1.0, 0.9, 0.45)),
        ("v   HARBOR  /  LIGHTHOUSE  /  HELIPORT  (S)", 0.19, (1, 1, 1)),
        ("v>  BEACH  &  DUEL GYM  (SE)", 0.19, (1, 1, 1)),
    ]
    z = 4.25
    for i, (t, sz, col) in enumerate(lines):
        aset.text(t, local_to_world(bo, byaw, (0.0, -0.14, z)), byaw, size=sz, color=col)
        z -= 0.42 if i == 0 else 0.28
    aset.text("HAVE A GREAT DUEL!", local_to_world(bo, byaw, (0.0, 0.14, 3.2)), byaw + 180.0, size=0.32,
              color=(1.0, 0.85, 0.35))
    aset.interact("sign", local_to_world(bo, byaw, (0.0, -1.6, 1.0)), byaw, title="Academy Island Directions",
                  text="N: Duel Academy, Girls' Dorm & Lake  |  NE: Volcano, Hot Springs  |  "
                       "E: Forest, Abandoned Dorm (off limits!)  |  NW: Obelisk Blue Dorm  |  "
                       "W: Slifer Red Dorm, West Cliffs  |  SW: Ra Yellow Dorm  |  "
                       "S: Harbor, Lighthouse, Heliport  |  SE: Beach & Duel Gym")
    aset.light(local_to_world(bo, byaw, (0.0, -0.6, 5.5)), (1.0, 0.9, 0.75), 3000, 9, night_only=True)
    # ---- street furniture
    for s in (-1, 1):
        for y in (-44.0, -26.0, 24.0, 40.0):
            aset.prop("SM_LampPost", (s * 9.5, y, 0.0), 0.0)
        for x in (28.0, 56.0, 84.0):
            aset.prop("SM_LampPost", (s * x, 52.0, 0.0), 0.0)
            aset.prop("SM_LampPost", (s * x, -51.0, 0.0), 0.0)
        for y in (-30.0, 0.0, 30.0):
            aset.prop("SM_LampPost", (s * 96.0, y, 0.0), 0.0)
        for y in (-16.0, 16.0):
            aset.prop("SM_LampPost", (s * 20.0, y, 0.0), 0.0)
        aset.prop("SM_Bench", (s * 12.5, -34.0, 0.0), -90.0 * s)
        aset.prop("SM_Bench", (s * 12.5, 32.0, 0.0), -90.0 * s)
        aset.prop("SM_Bench", (s * 48.0, 11.0, 0.0), 0.0)
        aset.prop("SM_Bench", (s * 48.0, -11.0, 0.0), 180.0)
        aset.prop("SM_TrashBin", (s * 12.5, -31.0, 0.0), -90.0 * s)
        aset.prop("SM_Planter", (s * 22.0, -10.0, 0.0), 0.0)
        aset.prop("SM_Planter", (s * 22.0, 10.0, 0.0), 0.0)
        aset.prop("SM_Planter", (s * 76.0, -10.0, 0.0), 0.0)
        aset.prop("SM_Planter", (s * 76.0, 10.0, 0.0), 0.0)
    for k in range(8):
        a = 22.5 + 45.0 * k
        p = polar(FR + 2.2, a)
        aset.prop("SM_Bench", (p[0], p[1], 0.0), a - 90.0)
    aset.prop("SM_VendingMachine", (-97.0, -42.0, 0.0), 90.0)
    aset.prop("SM_Signpost", (-93.0, -16.0, 0.0), 90.0)
    aset.prop("SM_Signpost", (92.0, 18.0, 0.0), -90.0)
    # ---- students
    dorms = ("slifer", "ra", "obelisk")
    spots = [(5.0, -18.0, 180.0), (-11.0, -12.0, 60.0), (16.0, 6.0, 120.0), (-4.0, 18.0, 0.0),
             (-16.0, -36.0, 200.0), (3.0, -48.0, 0.0), (-40.0, 8.0, 90.0), (44.0, -6.0, -90.0),
             (0.0, 40.0, 0.0), (-80.0, -20.0, 60.0), (85.0, 30.0, -120.0), (25.0, -30.0, 30.0)]
    for i, (x, y, yaw) in enumerate(spots):
        aset.npc((x, y, 0.0), yaw, dorm=dorms[i % 3], wander=8.0)
    return aset


def _shop_zone(build):
    """The card shop's zone box: measured round its fast-travel point (inside the glass front) it would reach through
    the glass over half the main hall, and arrivals there were announced as the shop."""
    def wrapped():
        aset = build()
        for s in aset.sockets:
            if s["type"] == "travel" and s["props"]["id"] == "academy_shop":
                s["props"]["box"] = [18.2, -59.5, FLOOR, LX - LWALL, -30.5, FLOOR + 3.6]
        return aset
    wrapped.__name__ = build.__name__
    return wrapped


PLACEMENTS = {"academy": _shop_zone(with_travel(build_academy, [
    ("lobby_floor", "academy_hall", "Academy Main Hall", "The marble entrance hall: reception, the Duel Disk service desk and the way into the arena."),
    ("arena_portal", "academy_arena", "Grand Duel Arena", "Floor-level entrance to the arena where every big duel of the year is fought."),
    (None, "academy_shop", "Card Shop", "Booster packs fresh from the mainland, the trading table and Miss Dorothy's counter.",
     dict(spot=(19.9, -45.0, FLOOR), yaw=0.0, face_open=False)),     # inside the glass front, facing the counter
    ("wingW_corridor", "academy_lectures", "Lecture Halls", "The west wing: tiered lecture halls, the duelist room and the exam hall upstairs."),
    ("wingW_3f_library", "academy_library", "Academy Library", "Third floor of the west wing - rule books, card archives and quiet study tables."),
    ("annex_faculty_hall", "academy_faculty", "Faculty Annex", "Behind the arena: the chancellor's office, the teachers' rooms and the staff lounge."),
])), "plaza": build_plaza}
