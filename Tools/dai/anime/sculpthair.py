"""
Sculpted hero hair: the highest tier of hair in the cast, for hand-authored protagonists.

The clump-hair recipes (atelier/hair.py) comb identical ribbons and paint them all from one sheet. A sculpted
head of hair is modelled clump by clump instead, the way stylised gacha-game characters are:

  geometry   every clump follows its own curve (combed over the scalp, then through hand-placed points), has a
             ridged cross-section, swells below the root, tapers to a point and splits off secondary tips
  texture    every clump owns a tile of one atlas and is painted from the 3D position of each texel, so the
             highlight ring, the root-to-tip colour and the tip glow run unbroken across clumps; strand lines
             follow each clump; the shadow of clumps lying over each other is ray cast and painted in
  face       the fringe's shadow is ray cast onto the face skin (a face texture of the character's own)
  motion     clumps are locks of atelier.hair.Hair, so they get its spring-bone chains and body collision

A style is a dict: clumps [dict(...)] (see Sculpt.clump), mirror-able, and the colours it paints with
(PAINT below). Coordinates: az in degrees round the head (0 = front, + = the character's left), r the distance
in metres from the head's vertical axis, z the height in metres on the base model.
"""

import os

import numpy as np

from .. import config as C
from .. import palette
from .atelier import hair as HR
from .atelier import mesh as M

TEX_REL = "Characters"
ATLAS = 2048
AXIS_Y = 0.008                     # the head's vertical axis, metres behind the model's origin
RING_UNIT = 0.12                   # alpha 0.5 = the ring's centre line, 0.5 +- RING_UNIT = its jagged edges


def _sm(a, b, x):
    t = np.clip((x - a) / (b - a), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def _unit(v):
    return v / np.maximum(np.linalg.norm(v, axis=-1, keepdims=True), 1e-12)


def cyl(az, r, z):
    a = np.radians(az)
    return np.array([r * np.sin(a), AXIS_Y - r * np.cos(a), z])


def _catmull(points, n):
    """n samples, evenly spaced by length, of the Catmull-Rom curve through `points`."""
    P = np.asarray(points, np.float64)
    P = np.concatenate([[2 * P[0] - P[1]], P, [2 * P[-1] - P[-2]]])
    out = []
    for i in range(1, len(P) - 2):
        p0, p1, p2, p3 = P[i - 1:i + 3]
        t = np.linspace(0.0, 1.0, 24, endpoint=False)[:, None]
        out.append(0.5 * (2 * p1 + (p2 - p0) * t + (2 * p0 - 5 * p1 + 4 * p2 - p3) * t * t
                          + (3 * p1 - p0 - 3 * p2 + p3) * t ** 3))
    out.append(P[-2:-1])
    Q = np.concatenate(out)
    arc = np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(Q, axis=0), axis=1))])
    s = np.linspace(0.0, arc[-1], n)
    return np.stack([np.interp(s, arc, Q[:, c]) for c in range(3)], axis=1)


def _ring_picks(path, tau, taper, count, keep):
    """`count` ring indices along a clump, dense where it bends and where it narrows to the point, sparse on
    straight runs; the ends and `keep` are always among them."""
    step = np.linalg.norm(np.diff(path, axis=0), axis=1)
    tan = _unit(np.diff(path, axis=0))
    bend = np.arccos(np.clip((tan[1:] * tan[:-1]).sum(1), -1.0, 1.0))
    bend = 0.5 * (np.concatenate([[0.0], bend]) + np.concatenate([bend, [0.0]]))
    weight = step / max(step.sum(), 1e-9) * (1.0 + 1.0 * (tau[1:] > 1.0 - taper)) + bend / max(bend.sum(), 1e-9)
    total = np.concatenate([[0.0], np.cumsum(weight)])
    idx = np.searchsorted(total, np.linspace(0.0, total[-1], count))
    return np.unique(np.clip(np.concatenate([idx, [0, keep, len(path) - 1]]), 0, len(path) - 1))


class Sculpt(HR.Hair):
    """atelier.hair.Hair whose locks are sculpted clumps."""

    def clump(self, az, s=0.30, pts=(), w=0.040, t=0.011, root=0.02, loft=(0.008, 0.016), tips=(), inner=False,
              kind="long", twist=0.0, taper=0.42, sector=None, collide=True, line=1.0, face=None):
        """One clump: rooted at azimuth `az` on ring `root`, combed over the scalp to ring `s`, then through
        `pts` [(az, r, z)]. w / t: widest width and thickness (m); taper: the share of the length that narrows
        to the point; tips: secondary points [(start 0..1, sideways m, drop m, width share)]; twist: how far
        (rad) the cross-section turns towards the tip; inner: painted as the inner layer; face: a fixed direction the
        outer side looks in (a lock standing straight up has no "outwards" of its own)."""
        head = self.head
        lead = pts[0][0] if pts else az
        k = np.linspace(0.0, 1.0, 5)
        ss = root + (s - root) * k
        th = np.radians(az + ((lead - az + 180) % 360 - 180) * 0.35 * k ** 2)
        scalp, _ = head.scalp(th, ss, loft[0] + (loft[1] - loft[0]) * _sm(0, 1, k))
        ctrl = list(scalp) + [cyl(*p) for p in pts]
        n = 60
        path = _catmull(ctrl, n)
        arc = np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(path, axis=0), axis=1))])
        scalp_len = float(np.sum(np.linalg.norm(np.diff(scalp, axis=0), axis=1)))
        free_from = max(2, min(n - 3, int(np.searchsorted(arc, scalp_len))))
        f = free_from
        if collide and self.body is not None:
            path[f:] = self.body.push_out(path[f:], 0.016)
            for _ in range(5):
                path[f:-1] = 0.25 * path[f - 1:-2] + 0.5 * path[f:-1] + 0.25 * path[f + 1:]
            path[f:] = self.body.push_out(path[f:], 0.014)
            for _ in range(12):                      # the collision must not leave a kink behind
                path[f:-1] = 0.25 * path[f - 1:-2] + 0.5 * path[f:-1] + 0.25 * path[f + 1:]
        for i in range(f, n):
            path[i] = head.keep_out(path[i], 0.008)
        nrm = path - np.array([0.0, AXIS_Y, 0.0])
        nrm[:, 2] = np.where(path[:, 2] > self.C[2], path[:, 2] - self.C[2], 0.0)       # domed over the crown
        nrm = _unit(nrm)
        if face is not None:
            nrm = np.broadcast_to(_unit(np.asarray(face, np.float64)), path.shape)
        tan = _unit(np.gradient(path, axis=0))
        nrm = _unit(nrm - tan * (nrm * tan).sum(1, keepdims=True))
        if twist:
            a = twist * np.linspace(0.0, 1.0, n) ** 2
            side = _unit(np.cross(tan, nrm))
            nrm = _unit(nrm * np.cos(a)[:, None] + side * np.sin(a)[:, None])
        lk = HR.Lock(path, nrm, w, t, free_from, sector=np.radians(az if sector is None else sector), kind=kind)
        lk.sculpt = dict(taper=taper, inner=inner, line=line, sub=False, seed=len(self.locks))
        self.locks.append(lk)
        # secondary tips: narrow points that part from the clump and end on their own
        for start, out, drop, share in tips:
            out = float(np.clip(out, -0.28 * w, 0.28 * w))       # further out it reads as a loose shard
            drop = float(np.clip(drop, -0.004, 0.008))
            i0 = int(start * (n - 1))
            m = 24
            d = arc[i0] + np.linspace(0.0, 1.0, m) * (arc[-1] - arc[i0])
            sub = np.stack([np.interp(d, arc, path[:, c]) for c in range(3)], axis=1)
            sn = _unit(np.stack([np.interp(d, arc, nrm[:, c]) for c in range(3)], axis=1))
            st = _unit(np.gradient(sub, axis=0))
            side = _unit(np.cross(st, sn))
            q = np.linspace(0.0, 1.0, m)[:, None]
            sub = sub + side * out * q ** 1.6 - sn * 0.0025 * np.sin(np.pi * q) + np.array([0.0, 0.0, -drop]) * q ** 2.2
            child = HR.Lock(sub, sn, w * share, t * 0.75, max(1, min(m - 2, int(np.searchsorted(d, arc[f])) )),
                            sector=lk.sector, kind=kind)
            child.sculpt = dict(taper=0.75, inner=inner, line=line, sub=True, seed=len(self.locks))
            self.locks.append(child)
        return lk

    # the geometry of one clump (Hair.build calls this for every lock and skins the result to its chain)
    def _lock_part(self, lk, mat):
        info = lk.sculpt
        K = len(lk.p)
        L = max(lk.arc[-1], 1e-6)
        tau = lk.arc / L
        tl = info["taper"]
        tip = np.clip((1.0 - tau) / tl, 0.0, 1.0) ** 0.78
        # a split tip grows out of the inside of its clump, so it shows only where it has parted from it
        swell = _sm(0.0, 0.55, tau) if info["sub"] else 0.55 + 0.45 * _sm(0.0, 0.30, tau)
        w = np.maximum(lk.width * swell * tip, 0.0006)
        th = lk.thick * (0.35 + 0.65 * _sm(0.0, 0.22, tau)) * (0.12 + 0.88 * tip)
        tan = _unit(np.gradient(lk.p, axis=0))
        side = _unit(np.cross(tan, lk.n))
        nrm = _unit(np.cross(side, tan))
        x = np.array([-1.0, -0.74, -0.42, -0.22, 0.04, 0.34, 0.48, 0.66, 0.86, 1.0])
        # outer face: a broad rounded back with one crisp ridge and a groove beside it
        bulge = (1.0 - x * x) ** 0.6
        bulge = bulge + 0.16 * np.exp(-((x + 0.22) / 0.13) ** 2) - 0.30 * np.exp(-((x - 0.34) / 0.10) ** 2)
        under_x = np.array([0.55, 0.0, -0.55])
        us = np.concatenate([x, under_x])
        off = np.concatenate([bulge, -0.30 * (1.0 - under_x ** 2)])
        rings = lk.p[:, None] + side[:, None] * (us[None, :, None] * w[:, None, None] * 0.5) + \
            nrm[:, None] * (off[None, :, None] * th[:, None, None])
        N = len(us)
        pick = _ring_picks(lk.p, tau, tl, 12 if info["sub"] else 26, lk.free_from - 1)
        rings, tau, tip, arc = rings[pick], tau[pick], tip[pick], lk.arc[pick]
        K = len(pick)
        p = M.loft("lock", mat, rings, closed=True, cap1=True, us=np.concatenate([(us[:len(x)] + 1) * 0.4,
                   0.80 + 0.19 * (1 - (under_x + 1) * 0.5), [0.99]]), vs=1.0 - tau)
        C = N + 1
        p.outline = np.concatenate([np.repeat((0.18 + 0.50 * tip) * info["line"] * _sm(0.02, 0.20, tau), C),
                                    np.full(len(p.v) - K * C, 0.2)])
        p._tau = np.concatenate([np.repeat(arc, C), np.full(len(p.v) - K * C, arc[-1])])
        p._grid = (K, C)
        p._lock = lk
        return p

    def cap(self, mat, line=(0.27, 0.52, 0.72), loft=0.010):
        p = super().cap(mat, line, loft)
        rows, cols = 14, 49
        p._grid = (rows, cols)
        p._lock = None
        u = np.tile(np.linspace(0.0, 1.0, cols), rows)
        v = np.repeat(np.linspace(1.0, 0.0, rows), cols)
        n = rows * cols
        p.uv[:n, 0], p.uv[:n, 1] = u, v
        p.uv[n:] = (0.5, 0.99)
        return p


# --------------------------------------------------------------------------- ornaments
def _frame(n):
    """(right, up) spanning the plane facing n."""
    r = _unit(np.cross((0.0, 0.0, 1.0), n))
    return r, np.cross(n, r)


def bow(head, mat, at, lift, size):
    """A ribbon bow tied over the hair: two loops and two forked tails, flat bands skinned to the head."""
    base, n = head.scalp(np.radians(at[0]), at[1], lift)
    n = _unit(n)
    right, up = _frame(n)
    base = base + n * 0.006

    def band(pts, widths):
        path = _catmull([base + right * x * size + up * y * size + n * z * size for x, y, z in pts], 20)
        w = np.interp(np.linspace(0, 1, 20), np.linspace(0, 1, len(widths)), widths) * size
        tan = _unit(np.gradient(path, axis=0))
        side = _unit(np.cross(tan, n))
        nn = _unit(np.cross(side, tan))
        rings = np.stack([path + side * w[:, None] * a + nn * b
                          for a, b in ((-0.5, 0.0), (0.0, 0.0032), (0.5, 0.0), (0.0, -0.0022))], axis=1)
        p = M.loft("bow", mat, rings, closed=True, cap0=True, cap1=True, outline=0.45)
        p.uv[:] = 0.5
        return p.rigid("head")

    parts = []
    for sx in (-1.0, 1.0):
        # a flat loop: pinched at the knot, wide at its outer end; below it a long tail cut to a point
        parts.append(band([(0.06 * sx, 0.02, 0.08), (0.62 * sx, 0.34, 0.20), (1.30 * sx, 0.44, 0.10),
                           (1.42 * sx, 0.06, 0.08), (0.80 * sx, -0.14, 0.18), (0.06 * sx, -0.03, 0.08)],
                          (0.12, 0.34, 0.46, 0.46, 0.30, 0.10)))
        parts.append(band([(0.06 * sx, -0.06, 0.06), (0.42 * sx, -0.60, 0.62), (0.50 * sx, -1.45, 0.96),
                           (0.86 * sx, -2.25, 1.02)], (0.16, 0.30, 0.40, 0.02)))
    knot = [base + right * x * size + n * 0.10 * size for x in (-0.17, -0.09, 0.0, 0.09, 0.17)]
    k = M.tube("bow_knot", mat, np.array(knot), [0.07 * size, 0.17 * size, 0.19 * size, 0.17 * size, 0.07 * size],
               n=10, up=tuple(up), outline=0.45)
    k.uv[:] = 0.5
    parts.append(k.rigid("head"))
    return parts


def clip(head, mat, az, s, lift, size):
    """A faceted diamond (the academy's card suit) pinned to the hair, standing just off its surface."""
    base, n = head.scalp(np.radians(az), s, lift)
    n = _unit(n)
    right, up = _frame(n)
    rim = [base + up * size, base + right * size * 0.62, base - up * size, base - right * size * 0.62]
    verts = np.array(rim + [base + n * size * 0.42, base - n * size * 0.2])
    faces = [(i, (i + 1) % 4, 4) for i in range(4)] + [((i + 1) % 4, i, 5) for i in range(4)]
    p = M.Part("clip", mat, verts, faces, np.full((6, 2), 0.5), 0.6)
    if np.cross(verts[1] - verts[0], verts[4] - verts[0]) @ n < 0:
        p.flipped()
    p.normal = None
    return p.rigid("head")


# --------------------------------------------------------------------------- occlusion
def _bvh(parts):
    from mathutils.bvhtree import BVHTree
    verts, faces, off = [], [], 0
    for p in parts:
        verts += [tuple(v) for v in p.v]
        faces += [tuple(i + off for i in f) for f in p.f]
        off += len(p.v)
    return BVHTree.FromPolygons(verts, faces)


def _rays(n):
    """n directions on the +z hemisphere (golden spiral)."""
    i = np.arange(n) + 0.5
    z = 1.0 - i / n * 0.85
    a = i * 2.399963
    r = np.sqrt(1.0 - z * z)
    return np.stack([r * np.cos(a), r * np.sin(a), z], axis=1)


def occlusion(parts, reach=0.045, n=20):
    """Per part, per grid vertex: the share of rays leaving the surface outwards that run into other hair."""
    from mathutils import Vector
    bvh = _bvh(parts)
    local = _rays(n)
    out = []
    for p in parts:
        R, Cn = p._grid
        P = p.v[:R * Cn]
        nrm = M.vertex_normals(p.v, p.f)[:R * Cn]
        # orient away from the head's axis where the surface looks outwards at all
        a = _unit(np.cross(nrm, np.where(np.abs(nrm[:, 2:3]) < 0.9, (0.0, 0.0, 1.0), (1.0, 0.0, 0.0))))
        b = np.cross(nrm, a)
        occ = np.zeros(len(P))
        for i, (q, nn) in enumerate(zip(P, nrm)):
            hit = 0
            origin = Vector(q + nn * 0.0022)
            for d in local:
                dirn = a[i] * d[0] + b[i] * d[1] + nn * d[2]
                hit += bvh.ray_cast(origin, Vector(dirn), reach)[0] is not None
            occ[i] = hit / n
        out.append(occ.reshape(R, Cn))
    return out


# --------------------------------------------------------------------------- texture
def _mix(a, b, t):
    return a + (np.asarray(b, np.float32) - a) * np.clip(t, 0.0, 1.0)[..., None]


def _noise_az(az, seed, n):
    """Jagged periodic 0..1 profile round the head: pointed teeth of uneven width and length."""
    rng = np.random.default_rng(seed)
    out = np.zeros_like(az)
    for i in range(n):
        c = (i + rng.uniform(-0.4, 0.4)) / n * 360.0 - 180.0
        half = rng.uniform(0.45, 1.1) * 360.0 / n
        d = np.abs((az - c + 180.0) % 360.0 - 180.0)
        out = np.maximum(out, rng.uniform(0.2, 1.0) * np.clip(1.0 - d / half, 0.0, 1.0) ** 1.3)
    return out


def paint_tile(P, occ, U, tau, lk, paint):
    """RGBA (H, W, 4; alpha: the highlight band, see RING_UNIT) of one clump's tile. P: texel positions (H, W, 3); occ: occlusion (H, W); U: the sheet
    coordinate across the clump (< 0.8 its outer face); tau: 0 root .. 1 tip."""
    H, W = occ.shape
    z = P[..., 2].astype(np.float32)
    az = np.degrees(np.arctan2(P[..., 0], -(P[..., 1] - AXIS_Y))).astype(np.float32)
    info = lk.sculpt if lk is not None else dict(inner=True, sub=False, seed=0)
    rng = np.random.default_rng(100 + info["seed"])
    top, mid, low = paint["root"], paint["mid"], paint["tip"]
    img = np.empty((H, W, 3), np.float32)
    img[:] = np.asarray(top, np.float32)
    o = occ.astype(np.float32)
    img = _mix(img, mid, _sm(paint["z_mid"] + 0.06, paint["z_mid"] - 0.06, z))
    img = _mix(img, low, _sm(paint["z_tip"] + 0.09, paint["z_tip"] - 0.09, z))
    outer = U < 0.80
    T = np.clip(U / 0.80, 0.0, 1.0)
    if info["inner"]:
        img = _mix(img, paint["inner"], _sm(paint["z_inner"] + 0.05, paint["z_inner"] - 0.06, z) * 0.95)
    # strands: long fine lines, dark and light, each with its own run
    if lk is not None:
        for i in range(3 if info["sub"] else 7):
            t0 = rng.uniform(0.08, 0.92)
            start = rng.uniform(0.05, 0.55)
            end = start + rng.uniform(0.20, 0.55)
            fade = _sm(start, start + 0.12, tau) * _sm(end, end - 0.15, tau)
            line = np.exp(-((T - t0 - 0.025 * np.sin(tau * 9.0 + i)) / rng.uniform(0.010, 0.022)) ** 2) * fade * outer
            if i % 3 == 2:
                img = _mix(img, paint["strand_light"], line * 0.45)
            else:
                img = _mix(img, paint["shadow"], line * 0.55)
        # the groove beside the ridge
        img = _mix(img, paint["shadow"], np.exp(-((T - 0.67) / 0.030) ** 2) * outer * _sm(0.04, 0.18, tau) * 0.55)
        img = _mix(img, paint["strand_light"], np.exp(-((T - 0.40) / 0.022) ** 2) * outer * _sm(0.2, 0.5, tau) * 0.20)
        # the tips catch the light
        img = _mix(img, paint["glow"], _sm(0.72, 1.0, tau) * (0.18 + 0.40 * _sm(1.36, 1.22, z)))
    # painted shade: where other clumps lie over this one (two crisp steps, as cel shading wants them)
    img = _mix(img, paint["shadow"], _sm(0.34, 0.42, o) * 0.55)
    img = _mix(img, paint["shadow"], _sm(0.62, 0.72, o) * 0.45)
    # root shade under the parting
    img = _mix(img, paint["shadow"], _sm(0.10, 0.0, tau) * 0.6)
    # the angel ring: not paint but a field in alpha. One jagged band round the head in the head's own space, so
    # it crosses every clump in one line; the shader lights it where the camera sees it (ring_view)
    centre = paint["ring_z"] + 0.006 * np.cos(np.radians(az)) + 0.0035 * np.sin(np.radians(az) * 5.0)
    shade = (1.0 - 0.75 * _sm(0.35, 0.65, o)) * (1.0 - 0.85 * _sm(0.80, 0.95, _noise_az(az, 21, 17)))
    up = (0.004 + 0.005 * _noise_az(az, 5, 44)) * shade + 0.0004
    down = (0.005 + 0.011 * _noise_az(az, 9, 38)) * shade + 0.0004
    dz = z - centre
    band = np.clip(0.5 + RING_UNIT * dz / np.where(dz > 0, up, down), 0.0, 1.0)
    # a second, thinner reflection below it
    dz2 = z - (centre - 0.046)
    thin = np.exp(-(dz2 / (0.0022 + 0.0040 * _noise_az(az, 13, 60))) ** 2) * outer * (1.0 - _sm(0.3, 0.6, o))
    img = _mix(img, paint["ring"], thin * 0.30)
    # the underside of a clump is in its own shade
    img = _mix(img, paint["shadow"], (~outer) * 0.55)
    return np.dstack([img, band.astype(np.float32)])


def bake(parts, paint, path, log=print):
    """Pack every part's grid into its own tile of one atlas, paint the tiles, and move the UVs there."""
    from PIL import Image
    occ = occlusion(parts)
    n = len(parts)
    cols = max(8, int(np.ceil(np.sqrt(n * 6.0))))
    rows = int(np.ceil(n / cols))
    tw, th = ATLAS // cols, ATLAS // rows
    pad = 3
    atlas = np.zeros((ATLAS, ATLAS, 4), np.float32)
    atlas[..., :3] = np.asarray(paint["root"], np.float32)
    for i, (p, oc) in enumerate(zip(parts, occ)):
        R, Cn = p._grid
        P = p.v[:R * Cn].reshape(R, Cn, 3)
        uv = p.uv[:R * Cn].reshape(R, Cn, 2)
        u_cols = uv[0, :, 0]                      # sheet u of every column
        v_rows = 1.0 - uv[:, 0, 1]                # 0 root .. 1 tip
        w, h = tw - 2 * pad, th - 2 * pad
        us = np.clip((np.arange(tw) - pad + 0.5) / w, 0.0, 1.0)
        vs = np.clip((np.arange(th) - pad + 0.5) / h, 0.0, 1.0)
        cx = np.interp(us, u_cols, np.arange(Cn))
        ry = np.interp(vs, v_rows, np.arange(R))
        c0 = np.minimum(cx.astype(int), Cn - 2)
        r0 = np.minimum(ry.astype(int), R - 2)
        fc = (cx - c0)[None, :, None]
        fr = (ry - r0)[:, None, None]

        def sample(g):
            g = g if g.ndim == 3 else g[..., None]
            a = g[r0][:, c0] * (1 - fc) + g[r0][:, c0 + 1] * fc
            b = g[r0 + 1][:, c0] * (1 - fc) + g[r0 + 1][:, c0 + 1] * fc
            return a * (1 - fr) + b * fr

        U, tau = np.meshgrid(us, vs)
        tile = paint_tile(sample(P), sample(oc)[..., 0], U, tau, p._lock, paint)
        ox, oy = (i % cols) * tw, (i // cols) * th
        atlas[oy:oy + th, ox:ox + tw] = tile
        p.uv[:, 0] = (ox + pad + np.clip(p.uv[:, 0], 0, 1) * w) / ATLAS
        p.uv[:, 1] = 1.0 - (oy + pad + np.clip(1.0 - p.uv[:, 1], 0, 1) * h) / ATLAS
    out = (np.clip(atlas, 0, 1) * 255 + 0.5).astype(np.uint8)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    from .. import atomic
    atomic.save_image(Image.fromarray(out, "RGBA"), path, optimize=True)
    log(f"  sculpt hair: {n} tiles ({cols} x {rows}) baked")


# --------------------------------------------------------------------------- the fringe's shadow on the face
def face_shadow(face, hair_parts, key, brow_z, log=print, light=(0.0, -0.22, 1.0)):
    """Ray cast from every texel of the face skin towards a high front light: what the hair hides is painted
    with the skin's shadow tone into a face texture of this character's own."""
    from mathutils import Vector
    from PIL import Image, ImageFilter
    from .build import preview_material
    me = face.data
    uvl = me.uv_layers.active
    slot = next((i for i, s in enumerate(face.material_slots) if s.material
                 and "face" in s.material.name.lower() and "skin" in s.material.name.lower()
                 and "outline" not in s.material.name.lower()), None)
    if slot is None or uvl is None:
        return
    spec = palette.MATERIALS[face.material_slots[slot].material.name]
    with Image.open(os.path.join(C.OUT_TEXTURES, spec["base"] + ".png")) as im:
        tex = np.asarray(im.convert("RGBA")).astype(np.float32) / 255.0
    H, W = tex.shape[:2]
    mask = np.zeros((H, W), np.float32)
    bvh = _bvh(hair_parts)
    d = Vector(light).normalized()
    me.calc_loop_triangles()
    for tri in me.loop_triangles:
        if tri.material_index != slot:
            continue
        P = np.array([me.vertices[v].co for v in tri.vertices])
        if P[:, 1].mean() > 0.0:
            continue                                # the front of the face only
        uv = np.array([uvl.data[i].uv for i in tri.loops])
        q = np.stack([uv[:, 0] % 1.0 * W, (1.0 - uv[:, 1] % 1.0) * H], axis=1)
        lo, hi = np.floor(q.min(0)).astype(int), np.ceil(q.max(0)).astype(int)
        xs, ys = np.meshgrid(np.arange(lo[0], hi[0] + 1), np.arange(lo[1], hi[1] + 1))
        T = np.array([q[1] - q[0], q[2] - q[0]]).T
        if abs(np.linalg.det(T)) < 1e-9:
            continue
        b = np.linalg.solve(T, np.stack([xs.ravel() + 0.5 - q[0, 0], ys.ravel() + 0.5 - q[0, 1]]))
        inside = (b[0] >= -0.02) & (b[1] >= -0.02) & (b.sum(0) <= 1.02)
        for x, y, b1, b2 in zip(xs.ravel()[inside], ys.ravel()[inside], b[0][inside], b[1][inside]):
            if 0 <= x < W and 0 <= y < H:
                pos = P[0] * (1 - b1 - b2) + P[1] * b1 + P[2] * b2
                if pos[2] > brow_z and bvh.ray_cast(Vector(pos) + d * 0.002, d, 0.060)[0] is not None:
                    mask[y, x] = 1.0
    img = Image.fromarray((mask * 255).astype(np.uint8), "L")
    img = img.filter(ImageFilter.MaxFilter(3)).filter(ImageFilter.GaussianBlur(2.2))
    m = np.asarray(img).astype(np.float32) / 255.0
    m = _sm(0.35, 0.65, m)[..., None]
    tex[..., :3] *= 1.0 + (np.array([0.93, 0.76, 0.74], np.float32) - 1.0) * m
    name = f"M_Anime_{key}_Face_SKIN"
    rel = f"{TEX_REL}/{key}/T_{key}_Face_SKIN"
    from .. import atomic
    atomic.save_image(Image.fromarray((np.clip(tex, 0, 1) * 255 + 0.5).astype(np.uint8), "RGBA"),
                      os.path.join(C.OUT_TEXTURES, rel + ".png"), optimize=True)
    palette.register({name: dict(spec, base=rel)})
    face.material_slots[slot].material = preview_material(name)
    log(f"  sculpt hair: fringe shadow on the face -> {name}")


# --------------------------------------------------------------------------- build
def build(arm, meshes, entry, key, style, head, torso, log=print):
    """Comb a sculpted style onto a loaded model. Returns (hair object, material names, hair parts)."""
    from .atelier import build as AB
    from .atelier import paint as P
    from .build import preview_material
    mat = f"M_Anime_{key}_Hair"
    tie_mat = f"M_Anime_{key}_Tie"
    line_mat = f"M_Anime_{key}_HairLine"
    rel = f"{TEX_REL}/{key}/T_Anime_{key}_Hair"
    paint = style["paint"]
    palette.register({
        mat: dict(kind="toon", color=(1.0, 1.0, 1.0), rough=0.85, fill=0.45, ring=0.0, base=rel,
                  ring_view=dict(color=list(paint["ring"]), core=list(paint["ring_core"]), shift=5.0, unit=RING_UNIT,
                                 color_linear=list(palette.srgb_to_linear(paint["ring"])),
                                 core_linear=list(palette.srgb_to_linear(paint["ring_core"])))),
        tie_mat: dict(kind="toon", color=tuple(style["tie"]), rough=0.7, fill=0.45, cel="cloth"),
        line_mat: dict(kind="outline", color=P.shade(paint["shadow"], v=0.55, s=1.1)),
    })
    hr = Sculpt(head, torso, seed=entry.get("seed", 1))
    for spec in style["clumps"]:
        spec = dict(spec)
        mirror = spec.pop("mirror", False)
        hr.clump(**spec)
        if mirror:
            m = dict(spec, az=-spec["az"], pts=[(-a, r, z) for a, r, z in spec.get("pts", ())],
                     tips=[(a, -o, d, s) for a, o, d, s in spec.get("tips", ())], twist=-spec.get("twist", 0.0))
            if m.get("sector") is not None:
                m["sector"] = -m["sector"]
            hr.clump(**m)
    for az, s, d, r in style.get("ties", ()):
        base, _ = head.scalp(np.radians(az), s, 0.020)
        hr.ties.append((base, np.asarray(d, np.float64), r))
    parts, bones = hr.build(mat, key, tie_mat=tie_mat, min_chain=0.05)
    hair_parts = [p for p in parts if hasattr(p, "_grid")]
    extra = set()
    if style.get("bow"):
        parts += bow(head, tie_mat, **style["bow"])
    if style.get("clips"):
        gold = f"M_Anime_{key}_HairClip"
        palette.register({gold: dict(kind="toon", color=tuple(style["gold"]), rough=0.4, fill=0.55, cel="cloth")})
        parts += [clip(head, gold, *c) for c in style["clips"]]
        extra.add(gold)
    bake(hair_parts, paint, os.path.join(C.OUT_TEXTURES, rel + ".png"), log)
    AB.ensure_bones(arm, bones)
    obj = AB.M.assemble("ClumpHair", parts, arm, preview_material, outline=style.get("outline", 0.0016), log=None,
                        outline_mat=line_mat)
    meshes.append(obj)
    log(f"  sculpt hair: {key}: {len(hr.locks)} clumps, {len(bones)} spring bones, "
        f"{sum(p.tris() for p in parts)} tris")
    return obj, {mat, tie_mat, line_mat, M.OUTLINE_MAT} | extra, hair_parts
