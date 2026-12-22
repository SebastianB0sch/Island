"""
Shoes for the VRoid bodies, built on the measured foot instead of recolouring the base model's own pair.

A shoe is one surface (`Last`): loops round the foot that start on the ground contour and close on the ankle opening,
with a rounded toe box and an instep that climbs to the ankle. u runs round the foot (0 outer side, 0.25 toe, 0.75
heel), v from the sole (0) to the opening (1) by arc length. Everything sewn onto a shoe is traced on that surface:
`grid` cuts a panel out of it, `cross` the line over the foot at one distance from the toe (straps, toe caps, laces).
Soles and heels are the same contour, extruded.

Kinds: loafer (saddle strap, apron seam, stacked heel), sneaker (high-top: cup sole, toe cap, laces, ankle padding),
boot (lug sole, toe cap, laced vamp; its shaft is the "boots" garment), derby (laced dress shoe).
"""
import math

import numpy as np

from .atelier import mesh as M
from .atelier import paint as P

NU, NV = 96, 72                 # dense sampling of the surface the parts are traced on


def _sm(x):
    x = np.clip(x, 0.0, 1.0)
    return x * x * (3.0 - 2.0 * x)


class Foot:
    """Where the left foot of a body stands: measured on the base model's shoes and foot bones."""

    def __init__(self, body, shoe_co):
        lo, hi = shoe_co.min(0), shoe_co.max(0)
        self.cx = 0.5 * (lo[0] + hi[0])
        self.hw = 0.5 * (hi[0] - lo[0]) * 0.97
        self.toe, self.heel = lo[1] + 0.001, hi[1] - 0.002
        self.length = self.heel - self.toe
        self.ankle = float(body.h["foot_l"][2])
        self.scale = self.length / 0.21
        self.body = body


class Last:
    def __init__(self, foot, open_back, open_front, front_y, lift, box=0.036, ease=0.004, dip=0.0, width=1.0):
        """open_back / open_front: height of the opening at the heel and over the instep; front_y: where the opening
        ends over the instep, as a fraction of the foot from the toe (0: at the ankle); lift: heel height; box: height of the toe box."""
        self.f = foot
        self.lift = lift
        t = np.arange(NU) / NU                                    # u
        q = np.where(t <= 0.25, 0.25 - t, np.where(t >= 0.75, 1.25 - t, t - 0.25)) * 2.0      # 0 toe .. 1 heel
        q = np.clip(q, 0.0, 1.0)
        outer = np.where((t <= 0.25) | (t > 0.75), 1.0, -1.0)
        s = 0.5 * (1.0 - np.cos(np.pi * q))
        qs = [0.0, 0.128, 0.205, 0.295, 0.384, 0.468, 0.564, 0.667, 0.776, 0.872, 1.0]
        ws = [0.0, 0.40, 0.62, 0.85, 0.99, 0.98, 0.87, 0.77, 0.74, 0.54, 0.0]
        from scipy import ndimage
        from scipy.interpolate import PchipInterpolator
        w = PchipInterpolator(qs, ws)(q) * foot.hw * width
        x = foot.cx - 0.004 * (1.0 - _sm(s / 0.35)) + outer * w * np.where(outer > 0, 1.0, 0.94)
        y = foot.toe + s * foot.length
        self.contour = np.stack([x, y], axis=1)
        # the opening: round the ankle, drawn forward over the instep
        z = open_back
        b = foot.body
        cx, cy = float(np.interp(z, b._lz, b._lcx)), float(np.interp(z, b._lz, b._lcy))
        # every column goes to the point of the opening it looks at (evenly spread, the sides would run up diagonally
        # and fold over the instep)
        ang = 2.0 * np.pi * t
        look = np.unwrap(np.arctan2(-(y - (cy - 0.12 * foot.length)), x - foot.cx))
        look = look - 2.0 * np.pi * np.round((look - ang).mean() / (2.0 * np.pi))
        d_ang = ndimage.gaussian_filter1d(look - ang, 2.0, mode="wrap")
        ang = ang + 0.85 * d_ang
        self.ang = ang
        r = b.leg(np.full(NU, max(z, float(b._lz[0]))), ang) + ease
        ox, oy = cx + np.cos(ang) * r, cy - np.sin(ang) * r
        fr = np.maximum(np.sin(ang), 0.0) ** 2
        if front_y:
            oy = oy - fr * (oy.min() - (foot.toe + front_y * foot.length))
        # never outside the ground contour at the heel and the sides
        oy = np.minimum(oy, foot.heel - 0.004)
        lim = np.interp(oy, y[np.argsort(y)], np.abs(x - foot.cx)[np.argsort(y)]) * 0.92
        ox = foot.cx + np.clip(ox - foot.cx, -np.maximum(lim, 0.010), np.maximum(lim, 0.010))
        oz = open_back + (open_front - open_back) * _sm(0.5 + 0.5 * np.sin(ang)) - dip * np.cos(ang) ** 2
        self.opening = np.stack([ox, oy, oz], axis=1)
        base = self.floor(y)
        even = lambda a, w=3.0: ndimage.gaussian_filter1d(a, w, mode="wrap")
        L = even(np.hypot(ox - x, oy - y))
        rise = oz - base
        k = _sm((L - 0.016) / 0.045)                              # 0: a wall (sides, heel) .. 1: the long way in from the toe
        hb = even(rise * 0.80 * (1.0 - k) + np.minimum(box, rise * 0.8) * k)
        R = even(np.minimum(np.maximum(0.85 * L, 1e-4), 0.048 * foot.scale))
        p = np.linspace(0.0, 1.0, 160) ** 1.6
        d = p[None] * L[:, None]
        a = np.clip(d / R[:, None], 0.0, 1.0)
        prof = hb[:, None] * (1.0 - (1.0 - a) ** 2.1) ** (1.0 / 2.1)
        g = np.clip((d - R[:, None]) / np.maximum(L - R, 1e-4)[:, None], 0.0, 1.0)
        prof = prof + (rise - hb)[:, None] * g ** (1.0 + 0.55 * k[:, None])
        pts = np.stack([x[:, None] + (ox - x)[:, None] * p, y[:, None] + (oy - y)[:, None] * p, base[:, None] + prof], axis=2)
        grid = np.empty((NU, NV, 3))
        for i in range(NU):
            c = np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(pts[i], axis=0), axis=1))])
            for j in range(3):
                grid[i, :, j] = np.interp(np.linspace(0.0, c[-1], NV), c, pts[i, :, j])
        # neighbouring columns take slightly different ways up: even them out, the sole line and the opening stay
        soft = np.stack([ndimage.gaussian_filter(grid[..., j], (3.0, 1.5), mode=("wrap", "nearest")) for j in range(3)], axis=2)
        m = _sm(np.linspace(0.0, 1.0, NV) / 0.10) * _sm((1.0 - np.linspace(0.0, 1.0, NV)) / 0.10)
        self.P = grid + (soft - grid) * m[None, :, None]
        du = np.roll(self.P, -1, 0) - np.roll(self.P, 1, 0)
        dv = np.gradient(self.P, axis=1)
        n = np.cross(du, dv)
        n /= np.maximum(np.linalg.norm(n, axis=2, keepdims=True), 1e-12)
        out = self.P - np.array([foot.cx, 0.5 * (foot.toe + foot.heel), 0.02])
        self.N = n * np.where((n * out).sum(2).mean() < 0, -1.0, 1.0)

    def floor(self, y):
        """Height of the foot bed above the ground: flat under the ball, up to the heel, a little spring at the toe."""
        s = (np.asarray(y) - self.f.toe) / self.f.length
        return self.lift * _sm((s - 0.34) / 0.38) + 0.005 * (1.0 - _sm(s / 0.22))

    def at(self, u, v, off=0.0):
        """Surface points (and normals added by `off`) at u, v (broadcast)."""
        u, v = np.broadcast_arrays(np.asarray(u, float), np.asarray(v, float))
        a = (u % 1.0) * NU
        i = np.floor(a).astype(int) % NU
        fu = (a - np.floor(a))[..., None]
        b = np.clip(v, 0.0, 1.0) * (NV - 1)
        j = np.minimum(np.floor(b).astype(int), NV - 2)
        fv = (b - j)[..., None]

        def bil(G):
            i1 = (i + 1) % NU
            return (G[i, j] * (1 - fu) + G[i1, j] * fu) * (1 - fv) + (G[i, j + 1] * (1 - fu) + G[i1, j + 1] * fu) * fv
        n = bil(self.N)
        n /= np.maximum(np.linalg.norm(n, axis=-1, keepdims=True), 1e-12)
        return bil(self.P) + n * np.asarray(off, float)[..., None] if np.ndim(off) else bil(self.P) + n * off

    def cross(self, y, m=25, lo=0.0, hi=1.0, off=0.0):
        """The line over the foot at distance y: m points from the outer sole edge to the inner one (fractions lo..hi)."""
        pts, nrm = [], []
        order = list(range(NU - NU // 4, NU)) + list(range(0, NU - NU // 4))       # heel, outer side, toe, inner side
        for i in order:
            c = self.P[i, :, 1]
            if not (c.min() < y < c.max()) or self.P[i, 0, 1] > y:
                continue
            j = int(np.argmax(c >= y))
            if j == 0:
                continue
            t = (y - c[j - 1]) / max(c[j] - c[j - 1], 1e-9)
            pts.append(self.P[i, j - 1] * (1 - t) + self.P[i, j] * t)
            nrm.append(self.N[i, j - 1] * (1 - t) + self.N[i, j] * t)
        # down to the sole edge on either side
        ends = []
        for side in (1.0, -1.0):
            idx = [i for i in range(NU) if (self.contour[i, 0] - self.f.cx) * side > 0]
            idx.sort(key=lambda i: self.contour[i, 1])
            ys = self.contour[idx, 1]
            ends.append((np.array([np.interp(y, ys, self.P[idx, 0, k]) for k in range(3)]), np.array([side, 0.0, 0.25])))
        pts = np.array([ends[0][0]] + pts + [ends[1][0]])
        nrm = np.array([ends[0][1]] + nrm + [ends[1][1]])
        d = np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(pts, axis=0), axis=1))])
        want = np.linspace(lo, hi, m) * d[-1]
        Q = np.stack([np.interp(want, d, pts[:, k]) for k in range(3)], axis=1)
        N = np.stack([np.interp(want, d, nrm[:, k]) for k in range(3)], axis=1)
        N /= np.maximum(np.linalg.norm(N, axis=1, keepdims=True), 1e-12)
        return Q + N * off


def _panel(name, rows, mat=None, closed=False):
    """A quad sheet through rows (R, C, 3) facing away from the foot."""
    rows = np.asarray(rows)
    R, C = rows.shape[:2]
    U, V = np.meshgrid(np.linspace(0, 1, C), np.linspace(0, 1, R))
    f = [(r * C + c, r * C + c + 1, (r + 1) * C + c + 1, (r + 1) * C + c) for r in range(R - 1) for c in range(C - 1)]
    p = M.Part(name, mat, rows.reshape(-1, 3), f, np.stack([U.ravel(), V.ravel()], axis=1))
    n = M.vertex_normals(p.v, p.f)
    c = p.v.mean(0) - np.array([0.0, 0.0, 0.03])
    if ((p.v - c) * n).sum() < 0:
        p.f = [tuple(reversed(q)) for q in p.f]
    return p


def _lifted(t, r, c, edge=1):
    """Offsets of a panel that lies `t` above the shoe and bends down onto it along its rim."""
    o = np.full((r, c), float(t))
    o[:edge], o[-edge:], o[:, :edge], o[:, -edge:] = -0.0006, -0.0006, -0.0006, -0.0006
    return o


def _inset(n, lo, hi, e=0.04):
    """n samples lo..hi with the first and last step short (the rolled rim of a panel)."""
    return lo + (hi - lo) * np.concatenate([[0.0], np.linspace(e, 1.0 - e, n - 2), [1.0]])


def patch(last, name, u0, u1, v0, v1, t=0.0016, nu=20, nv=8):
    U, V = np.meshgrid(_inset(nu, u0, u1, 0.02), _inset(nv, v0, v1))
    return _panel(name, last.at(U, V, _lifted(t, nv, nu)))


def band(last, name, y0, y1, t=0.0020, lo=0.0, hi=1.0, m=27, n=5, shape=None):
    """A strap / cap over the foot between two distances from the toe. shape(c) shifts it along the foot per column."""
    c = _inset(m, lo, hi, 0.03)
    ys = _inset(n, y0, y1, 0.10)
    off = _lifted(t, n, m)
    if shape is None:
        rows = [last.cross(y, 121) for y in ys]
        rows_n = [last.cross(y, 121, off=1.0) for y in ys]
        k = np.linspace(0, 1, 121)
        rows = [np.stack([np.interp(c, k, a[:, j]) for j in range(3)], axis=1) for a in rows]
        nr = [np.stack([np.interp(c, k, b[:, j]) for j in range(3)], axis=1) - a for a, b in zip(rows, rows_n)]
    else:
        lib = np.linspace(y0 + min(0.0, shape(c).min()), y1 + max(0.0, shape(c).max()), 13)
        A = np.array([last.cross(y, 121) for y in lib])
        B = np.array([last.cross(y, 121, off=1.0) for y in lib]) - A
        rows, nr = [], []
        for y in ys:
            yy = np.interp(y + shape(c), lib, np.arange(13.0))
            i = np.minimum(yy.astype(int), 11)
            f = (yy - i)[:, None]
            cc = np.round(c * 120).astype(int)
            rows.append(A[i, cc] * (1 - f) + A[i + 1, cc] * f)
            nr.append(B[i, cc] * (1 - f) + B[i + 1, cc] * f)
    return _panel(name, np.array(rows) + np.array(nr) * off[..., None])


def _slab(name, last, grow, top, bottom, y_cut=None, y_max=None, bulge=0.0):
    """The ground contour extruded from bottom(y) to top(y); y_cut keeps only the part behind it (a heel block)."""
    c = last.contour
    mid = np.array([last.f.cx, 0.5 * (last.f.toe + last.f.heel)])
    d = np.roll(c, -1, 0) - np.roll(c, 1, 0)
    n = np.stack([d[:, 1], -d[:, 0]], axis=1)
    n /= np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-9)
    n *= np.sign((n * (c - mid)).sum(1).mean())
    rings = []
    for k, g in ((0.0, -0.0035), (0.0, 0.0), (0.12, 0.0007), (0.5, bulge), (0.88, 0.0007), (1.0, 0.0), (1.0, -0.003)):
        q = c + n * (grow + g)
        if y_cut is not None:
            q = np.stack([q[:, 0], np.maximum(q[:, 1], y_cut + 0.004 * (1 - k) - g)], axis=1)
        z = bottom(q[:, 1]) * (1 - k) + top(q[:, 1]) * k
        rings.append(np.column_stack([q, z]))
    rings = np.array(rings)[:, ::2]                              # 48 columns are plenty for a sole
    p = M.loft(name, None, rings, closed=True, cap0=True, cap1=True, vs=[0.0, 0.02, 0.14, 0.5, 0.86, 0.98, 1.0])
    return p


def _mirrored(part, side):
    if side > 0:
        return part
    part.v = part.v * np.array([-1.0, 1.0, 1.0])
    part.f = [tuple(reversed(f)) for f in part.f]
    return part


def build(kit, body, foot, kind="loafer", color=(0.35, 0.22, 0.16), sole=None, accent=None, sock=None, sock_ease=0.003, lace=None, metal=(0.90, 0.72, 0.30)):
    """Both shoes. sock: colour of the foot seen in a low shoe's opening."""
    s = foot.scale
    top_z = foot.ankle
    low = kind in ("loafer", "derby")
    if kind == "loafer":
        last = Last(foot, top_z - 0.012, top_z - 0.016, 0.37, lift=0.020, box=0.027 * s, dip=0.012, ease=0.0035)
    elif kind == "derby":
        last = Last(foot, top_z - 0.008, top_z + 0.004, 0.45, lift=0.020, box=0.027 * s, dip=0.012, ease=0.0045, width=0.96)
    elif kind == "sneaker":
        last = Last(foot, top_z + 0.030, top_z + 0.042, 0.0, lift=0.022, box=0.033 * s, ease=0.011, width=1.0)
    else:
        last = Last(foot, top_z + 0.030, top_z + 0.040, 0.0, lift=0.024, box=0.032 * s, ease=0.0055, width=1.0)
    dark = P.shade(color, v=0.66)
    seam = P.shade(color, v=0.60)
    lum = 0.3 * color[0] + 0.59 * color[1] + 0.11 * color[2]
    sole = sole if sole is not None else ((0.93, 0.93, 0.94) if kind == "sneaker" else P.shade(color, v=0.42, s=0.8))
    accent = accent if accent is not None else P.shade(color, v=0.72 if lum > 0.5 else 1.5)
    lace = lace if lace is not None else ((0.95, 0.95, 0.95) if kind == "sneaker" and lum < 0.8 else accent if kind == "sneaker" else dark)
    F = foot
    at = lambda f: F.toe + f * F.length                           # distance along the foot as a fraction
    W = float(np.linalg.norm(np.diff(last.P[:, 0], axis=0), axis=1).sum())
    H = 0.10 * s
    front = float(last.opening[:, 1].min())
    parts = []                                                    # (part, colour, style)

    def put(p, col, **st):
        parts.append((p, col, st))

    # --- the upper
    nu, nv = 48, 17
    U, V = np.meshgrid(np.linspace(0, 1, nu + 1), np.linspace(0.0, 1.0, nv))
    G = last.at(U, V)
    lip = last.at(U[-1], np.ones(nu + 1))
    c = lip.mean(0)
    # the opening turns over a rounded edge and goes back down inside
    inner = [lip + (c - lip) * [0.05, 0.05, 0.0] + [0, 0, 0.0015], lip + (c - lip) * [0.11, 0.08, 0.0] + [0, 0, -0.002],
             lip + (c - lip) * [0.12, 0.08, 0.0] + [0, 0, -0.022]]
    rows = np.concatenate([G, np.array(inner)])
    up = M.loft("shoe", None, rows[:, :-1], closed=True, vs=list(np.linspace(0.0, 0.97, nv)) + [0.98, 0.99, 1.0])
    up.outline[-2 * (nu + 1):] = 0.0
    gloss = [("v", 0.30, 0.10, 0.30), ("u", 0.25, 0.10, 0.22)] if kind != "sneaker" else [("v", 0.30, 0.10, 0.12)]
    st = dict(dims=(W, H), wrap=True, top=[(0.03, dark), (0.030, P.shade(color, v=0.86))], shade=dict(bottom=(0.16, 0.34)), gloss=gloss)
    if kind == "sneaker":
        st["seams"] = [("u", 0.75, 0.0, 1.0)]
        st["stitch"] = [("u", 0.735, 0.3, 1.0), ("u", 0.765, 0.3, 1.0)]
    put(up, color, **st)

    # --- what is sewn on, and what it stands on
    if kind == "loafer":
        y0 = front - 0.030 * s
        # the apron: a raised seam round the top of the toe, running back into the strap
        uu = np.linspace(0.055, 0.445, 41)
        v0 = float(np.interp(F.toe + 0.36 * (y0 - F.toe), last.P[NU // 4, :, 1], np.linspace(0, 1, NV)))
        vv = v0 + (0.60 - v0) * np.abs(np.linspace(-1, 1, 41)) ** 2.2
        line = last.at(uu, vv, 0.0006)
        put(M.tube("shoe_apron", None, line[line[:, 1] < y0 + 0.004], 0.0020, n=6), seam)
        put(band(last, "shoe_strap", y0, y0 + 0.020 * s, t=0.0028, shape=lambda c: 0.006 * (1 - np.sin(np.pi * c)) * s), P.shade(color, v=0.80),
            dims=(0.13, 0.02), hem=[(0.12, seam)], top=[(0.12, seam)], gloss=[("v", 0.55, 0.2, 0.40)])
        # tongue rising out of the opening behind the strap, and the slot cut in the strap
        put(band(last, "shoe_tongue", y0 + 0.014 * s, front - 0.001, t=0.0016, lo=0.30, hi=0.70, m=11), P.shade(color, v=0.95))
        q = last.cross(y0 + 0.009 * s, 41, off=0.0026)
        put(M.tube("shoe_slot", None, q[17:24], [0.0004, 0.0016, 0.0022, 0.0024, 0.0022, 0.0016, 0.0004], n=6), P.shade(color, v=0.35))
        put(patch(last, "shoe_counter", 0.60, 0.90, 0.02, 0.88, t=0.0012), P.shade(color, v=0.92), dims=(0.09, 0.05), gloss=[("v", 0.6, 0.2, 0.2)])
    elif kind == "derby":
        put(band(last, "shoe_cap", at(0.012), at(0.24), t=0.0014, n=8), P.shade(color, v=0.92), dims=(0.12, 0.05), gloss=[("v", 0.5, 0.2, 0.4)])
        put(band(last, "shoe_facing", front - 0.046 * s, front - 0.002, t=0.0020, lo=0.17, hi=0.44, m=11), color, dims=(0.04, 0.05), hem=[(0.08, dark)])
        put(band(last, "shoe_facing", front - 0.046 * s, front - 0.002, t=0.0020, lo=0.56, hi=0.83, m=11), color, dims=(0.04, 0.05), hem=[(0.08, dark)])
        _laces(put, last, front - 0.040 * s, front - 0.006, 4, 0.37, 0.63, 0.0013, lace, cross=False)
        put(patch(last, "shoe_counter", 0.60, 0.90, 0.02, 0.85, t=0.0012), P.shade(color, v=0.92))
    elif kind == "sneaker":
        put(band(last, "shoe_cap", at(0.010), at(0.21), t=0.0016, n=8), sole, dims=(0.12, 0.05), top=[(0.08, P.shade(sole, v=0.75))])
        y1 = front - 0.004
        y0 = at(0.27)
        for lo, hi in ((0.17, 0.43), (0.57, 0.83)):                # lacing panels either side of the tongue
            put(band(last, "shoe_facing", y0, y1, t=0.0022, lo=lo, hi=hi, m=11, n=12), P.shade(color, v=0.90), dims=(0.04, 0.09),
                hem=[(0.05, seam)], stitch=[("u", 0.10, 0.03, 0.97), ("u", 0.90, 0.03, 0.97)])
        _laces(put, last, y0 + 0.006, y1 - 0.004, 5, 0.38, 0.62, 0.0021, lace)
        put(patch(last, "shoe_counter", 0.62, 0.88, 0.02, 0.62, t=0.0018), accent, dims=(0.09, 0.07), top=[(0.06, P.shade(accent, v=0.7))])
        # a slanted stripe on the outer side and the padded collar
        for a, b in ((0.02, 0.075), (0.425, 0.48)):
            put(patch(last, "shoe_stripe", a, b, 0.06, 0.66, t=0.0016, nu=5, nv=10), accent)
        ring = last.at(np.linspace(0, 1, 49), np.full(49, 0.965), 0.0010)
        put(M.tube("shoe_collar", None, ring, 0.0042, n=8, cap0=False, cap1=False), P.shade(color, v=0.86))
    else:
        put(band(last, "shoe_cap", at(0.010), at(0.25), t=0.0018, n=8), P.shade(color, v=0.84), dims=(0.12, 0.05),
            top=[(0.05, metal), (0.06, dark)], gloss=[("v", 0.45, 0.2, 0.45)])
        y1 = front - 0.004
        y0 = at(0.31)
        for lo, hi in ((0.16, 0.43), (0.57, 0.84)):
            put(band(last, "shoe_facing", y0, y1, t=0.0020, lo=lo, hi=hi, m=11, n=12), P.shade(color, v=1.10), dims=(0.04, 0.09),
                hem=[(0.05, dark)], stitch=[("u", 0.10, 0.03, 0.97), ("u", 0.90, 0.03, 0.97)])
        _laces(put, last, y0 + 0.006, y1 - 0.004, 5, 0.38, 0.62, 0.0018, lace)
        put(patch(last, "shoe_counter", 0.60, 0.90, 0.02, 0.70, t=0.0018), P.shade(color, v=0.84), dims=(0.09, 0.07),
            top=[(0.05, metal)], gloss=[("v", 0.5, 0.2, 0.3)])
    # soles
    fl = last.floor
    if kind == "sneaker":
        put(_slab("shoe_sole", last, 0.0032, lambda y: fl(y) + 0.010, lambda y: 0.55 * fl(y) * (y < at(0.3)), bulge=0.0018), sole,
            dims=(W, 0.03), hem=[(0.20, P.shade(sole, v=0.72))], lines=[(0.0, 0.62, 1.0, 0.62)])
    else:
        th = 0.0055 if low else 0.010
        welt = 0.0022 if low else 0.0040
        put(_slab("shoe_sole", last, welt, lambda y: fl(y) + 0.0020, lambda y: np.maximum(fl(y) - th, 0.0)), sole, dims=(W, 0.01),
            stitch=[] if low else [("v", 0.8, 0.0, 1.0)])
        put(_slab("shoe_heel", last, welt - 0.0012, lambda y: fl(y) - th + 0.001, lambda y: 0.0 * y, y_cut=at(0.70 if low else 0.66)),
            P.shade(sole, v=0.82))
        if not low:                                               # lugs along the forefoot
            for f in np.linspace(0.10, 0.50, 6):
                for sx in (1.0, -1.0):
                    y = at(f)
                    e = last.cross(y, 3)[0 if sx > 0 else -1]
                    b = np.array([[-1, -1, 0], [1, -1, 0], [1, 1, 0], [-1, 1, 0]], float) * [0.007, 0.0045, 0]
                    rg = np.array([b + [e[0] - sx * 0.003, y, z] for z in (0.0, float(fl(y)) + 0.001)])
                    put(M.loft("shoe_lug", None, rg, closed=True, cap0=True), P.shade(sole, v=0.82))
    if low and sock is not None:
        # the stocking foot in the opening, from under the edge up into the leg
        op = last.opening[::3]
        mid = op.mean(0)
        z1 = top_z + 0.030
        ang = last.ang[::3]
        cx, cy = float(np.interp(z1, body._lz, body._lcx)), float(np.interp(z1, body._lz, body._lcy))
        r = body.leg(np.full(len(ang), z1), ang) + sock_ease
        leg = np.stack([cx + np.cos(ang) * r, cy - np.sin(ang) * r, np.full(len(ang), z1)], axis=1)
        start = mid + (op - mid) * [0.80, 0.86, 1.0] - [0, 0, 0.014]
        rr = []
        for k in np.linspace(0.0, 1.0, 9):
            a = start * (1 - k) + leg * k
            a[:, :2] = leg[:, :2] + (start - leg)[:, :2] * (1 - k) ** 1.7        # the instep curves up into the shin
            rr.append(a)
        so = M.loft("stockfoot", None, np.array(rr), closed=True)
        so.outline *= 0.8
        # (the light down the shin runs on from the stocking above it)
        put(so, sock, gloss=[("u", 0.20, 0.070, 0.34), ("u", 0.90, 0.045, 0.18)])
    tree = _weights_of(body)
    import copy
    for side, sg in (("l", 1.0), ("r", -1.0)):
        for p, col, stl in parts:
            q = copy.deepcopy(p)
            if p.name.startswith("shoe"):            # (the stocking is skinned like the leg it covers: wardrobe._skin_part)
                q.w = tree(q.v, side)
            q.name = f"{p.name}_{side}"
            q = _mirrored(q, sg)
            q.model_space = True
            kit.add(q, col, "cloth", **dict(stl))
    kit.shoe_open = float(last.opening[:, 2].min())
    return last


def _laces(put, last, y0, y1, n, lo, hi, r, color, cross=True):
    ys = np.linspace(y0, y1, n)
    for i, y in enumerate(ys):
        a = last.cross(y, 9, lo, hi, off=r * 1.6)
        put(M.tube("shoe_lace", None, a, r, n=6), color)
        if cross and i + 1 < n:
            b = last.cross(ys[i + 1], 9, lo, hi, off=r * 1.6)
            t = np.linspace(0, 1, 9)[:, None]
            lift = np.array([0, -0.3, 1.0]) * r * 0.9
            put(M.tube("shoe_lace", None, a * (1 - t) + b * t + lift, r * 0.9, n=6), color)
            put(M.tube("shoe_lace", None, a[::-1] * (1 - t) + b[::-1] * t + lift, r * 0.9, n=6), color)


def _weights_of(body):
    """Skin weights from the base model's own shoe: it bends at the toes and the ankle the way the rig expects."""
    from scipy.spatial import cKDTree
    co, W, names = body.shoe_co, body.shoe_w, body.gnames
    tree = cKDTree(co)

    def fn(P3, side):
        d, i = tree.query(P3, k=min(8, len(co)))
        k = 1.0 / np.maximum(d, 1e-3) ** 2
        w = (W[i] * k[..., None]).sum(1) / k.sum(1, keepdims=True)
        out = {}
        for j, g in enumerate(names):
            if w[:, j].max() > 1e-3 and g.endswith("_l"):
                out[g[:-1] + side] = w[:, j]
        tot = np.maximum(sum(out.values()), 1e-9)
        return {g: a / tot for g, a in out.items()}
    return fn


def of_entry(entry, female):
    """Shoe style of a cast entry: its "footwear" dict, completed from colours and clothes."""
    wear = {}
    for k, p in entry["wear"]:
        wear.setdefault(k, p)
    col = entry.get("colors", {})
    out = dict(kind="loafer" if female else "derby", color=col.get("boots") or col.get("shoes") or (0.35, 0.22, 0.16))
    lum = float(np.dot(out["color"], (0.3, 0.59, 0.11)))
    if "boots" in wear:
        out.update(kind="boot", color=wear["boots"].get("color", out["color"]))
    elif not female and lum > 0.7:
        out["kind"] = "sneaker"
    if "legwear" in wear:
        out["sock"] = wear["legwear"].get("color")
        out["sock_ease"] = wear["legwear"].get("ease", 0.0018) - 0.0003
    else:
        out["sock"] = (0.16, 0.16, 0.20)
    out.update(entry.get("footwear") or {})
    return out
