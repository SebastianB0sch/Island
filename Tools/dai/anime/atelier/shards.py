"""
Sculpted shard hair: the big, angular, pointed masses duelists wear.

atelier/hair.py combs many thin locks over a scalp, so every head ends up as a variation of the skull's own outline.
Here a head of hair is a few dozen large solid wedges placed by hand (sculpts.py), and the outline is designed first:
a triangle, a jellyfish, a swept crest. A shard is

  path      control points (azimuth, elevation, r, width). The direction is measured from the skull's centre (azimuth 0
            front, + the character's left; elevation 90 crown, 0 a little above the brows, about -17 the eyes) and r is
            in skull radii along that direction: 1 is the scalp, 1.2 a full head of hair, 2 a spike as far out as the
            head is deep. width in metres on the design head. Between the points the path is a spline pulled towards
            straight lines (`angular`), which gives the drawn kink where a lock bends. A point ("drop", dx, dy, dz, width)
            goes on from the last one in metres (long hanging hair)
  section   two flat facets meeting in a ridge and a hollow underside, with real thickness: each facet takes one cel
            tone, the way the locks are inked in two flat colours
  forks     smaller points that leave the shard's flank on the way to its tip
  strands   slender locks combed over the shard: some lie raised on its face, some slip off its edge and end on their own,
            so that a mass reads as layered hair up close and still as one shape from afar
"""

import numpy as np

from . import mesh as M

ANGULAR = 0.45                  # 0 a smooth spline through the control points .. 1 a polyline
UNDER_LANE = 3                  # the hair sheet's lane painted in the shade tone (inner layers)
SPIKE = 1.55                    # blades that reach further out than this (skull radii) are split into several points
STEP = 0.0085                   # m between rings


def _unit(v):
    return v / np.maximum(np.linalg.norm(v, axis=-1, keepdims=True), 1e-12)


def direction(az, el):
    a, e = np.radians(az), np.radians(el)
    return np.stack([np.sin(a) * np.cos(e), -np.cos(a) * np.cos(e), np.sin(e)], axis=-1)


def frame(head):
    """(centre of the skull, radius function of directions) of a fitted or an atelier head."""
    if hasattr(head, "radius"):
        return np.asarray(head.origin, np.float64), head.radius
    c = np.array([0.0, 0.012, 0.035]) + _atelier_centre(head)
    radii = np.array([0.080, 0.096, 0.094])
    return c, lambda d: 1.0 / np.linalg.norm(np.asarray(d) / radii, axis=-1)


def _atelier_centre(head):
    from . import head as H
    return np.asarray(getattr(head, "centre", H.C), np.float64) - np.array([0.0, 0.0, 0.02])


def _interp(t, y, q, angular):
    from scipy.interpolate import PchipInterpolator
    lin = np.stack([np.interp(q, t, y[:, c]) for c in range(y.shape[1])], axis=1)
    return lin if len(t) < 3 else lin * angular + PchipInterpolator(t, y, axis=0)(q) * (1.0 - angular)


def path_of(head, k, pts, angular=ANGULAR):
    """(positions, widths) of a control polygon, densely sampled."""
    c, radius = frame(head)
    ball = np.array([p for p in pts if p[0] != "drop"], np.float64)
    drops = [p[1:] for p in pts if p[0] == "drop"]
    q = np.linspace(0.0, 1.0, 24 * max(len(ball) - 1, 1) + 1)
    knots = c + direction(ball[:, 0], ball[:, 1]) * (radius(direction(ball[:, 0], ball[:, 1])) * ball[:, 2])[:, None]
    t = np.concatenate([[0.0], np.cumsum(np.maximum(np.linalg.norm(np.diff(knots, axis=0), axis=1), 1e-4))])
    t /= t[-1]
    # the direction is blended as a vector, so nothing spins near the crown where the azimuth is undefined
    D = _unit(_interp(t, direction(ball[:, 0], ball[:, 1]), q, angular))
    rw = _interp(t, ball[:, 2:4], q, angular)
    P, W = c + D * (radius(D) * rw[:, 0])[:, None], rw[:, 1] * k
    if drops:
        way, w = [P[-1]], [W[-1]]
        for dx, dy, dz, wd in drops:
            way.append(way[-1] + np.array([dx, dy, dz]) * k)
            w.append(wd * k)
        way, w = np.array(way), np.array(w)
        n = 14 * (len(way) - 1)
        s = np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(way, axis=0), axis=1))])
        qq = np.linspace(0.0, s[-1], n + 1)[1:]
        more = _interp(s, np.concatenate([way, w[:, None]], axis=1), qq, angular)
        P, W = np.concatenate([P, more[:, :3]]), np.concatenate([W, more[:, 3]])
    for _ in range(2):                                           # round the kinks just enough for clean shading
        P[1:-1] = 0.25 * P[:-2] + 0.5 * P[1:-1] + 0.25 * P[2:]
    return P, W


def transport(P, n0):
    """Outward normals along a path: n0 carried along without twisting."""
    T = _unit(np.gradient(P, axis=0))
    N = np.empty_like(P)
    n = np.asarray(n0, np.float64)
    for i, t in enumerate(T):
        n = n - t * float(n @ t)
        n = n / max(np.linalg.norm(n), 1e-9)
        N[i] = n
    return N


def resample(P, *more, step=STEP, least=10):
    arc = np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(P, axis=0), axis=1))])
    n = max(least, int(arc[-1] / step))
    a = np.linspace(0.0, arc[-1], n + 1)
    out = [np.stack([np.interp(a, arc, P[:, c]) for c in range(3)], axis=1)]
    for y in more:
        out.append(np.interp(a, arc, y) if y.ndim == 1 else
                   np.stack([np.interp(a, arc, y[:, c]) for c in range(y.shape[1])], axis=1))
    return a, out


CLEAR = 1.42                          # skull radii from which a blade's point stands clear of the head


def add(hr, pts, thick=0.42, ridge=0.12, twist=0.0, forks=0, fork_from=0.42, fork_w=0.50, fan=0.35, spring=False, under=False,
        accent=False, angular=ANGULAR, normal=None, lay=None, sector=None, seed=0, wrap=1.0, front=0.0, roots=True, plain=False):
    """Place one shard on a hair.Hair. thick: thickness / width; ridge: where the facets meet (-1..1 across);
    twist: degrees the blade turns towards its tip; forks: number of side points; front: 0..1 how far the blade's face
    turns to the viewer; lay: "front" / "back" which side of the shoulders it falls on; spring: hanging hair on a spring chain
    (blades standing clear of the head get a short stiff one by themselves); plain: one smooth combed face - no locks laid over it,
    no splitting."""
    from .hair import Lock
    k = hr.k
    P, W = path_of(hr.head, k, pts, angular)
    c, _ = frame(hr.head)
    if hr.body is not None:
        low = P[:, 2] < hr.head.chin_z if hasattr(hr.head, "chin_z") else np.zeros(len(P), bool)
        if low.any():
            P = _drape(hr.body, P, low, 0.018 * k, in_front=(P[int(np.argmax(low))][1] < c[1] + 0.012 * k) if lay is None else lay == "front")
    n0 = _unit(P[min(2, len(P) - 1)] - c) if normal is None else _unit(np.asarray(normal, np.float64))
    N = transport(P, n0)
    if front:
        s = np.linspace(0.0, 1.0, len(P))[:, None]
        T = _unit(np.gradient(P, axis=0))
        N = N * (1.0 - front * M.smooth(s * 1.6)) + np.array([0.0, -1.0, 0.15]) * front * M.smooth(s * 1.6)
        N = _unit(N - T * (N * T).sum(1, keepdims=True))
    a, (P, W, N) = resample(P, W, N, step=STEP / (1.25 if hr.res > 1 else 1.0))
    N = _unit(N)
    crown = c + np.array([0.0, 0.0, 1.0]) * frame(hr.head)[1](np.array([[0.0, 0.0, 1.0]]))[0]
    # the sheet runs from the crown down: a lock rooted behind it (a fringe) starts with a negative distance
    top = int(np.argmin(np.linalg.norm(P - crown, axis=1)))
    d0 = float(np.linalg.norm(P[top] - crown) - a[top]) / k
    th = float(np.arctan2(P[len(P) // 2][0], -(P[len(P) // 2][1] - c[1]))) if sector is None else np.radians(sector)
    rel = np.linalg.norm(P - c, axis=1) / frame(hr.head)[1](_unit(P - c))
    free = int(np.clip(np.argmax(P[:, 2] < c[2] - 0.05 * k) if (P[:, 2] < c[2] - 0.05 * k).any() else len(P) - 2, 2, len(P) - 2))
    # a blade whose point stands clear of the head bounces on a short stiff chain from where it leaves the head;
    # what lies on the skull or hangs over the face stays put
    clear = not spring and not under and rel[-1] > CLEAR and P[-1][1] > c[1] - 0.075 * k
    if clear and not plain and rel[-1] > SPIKE and W.max() > 0.052 * k:
        # a spike is a lock of hair, not a cone: it bends on its way out, thins where it leaves the head, and splits into
        # several finer points of different lengths
        rng = np.random.default_rng(311 + seed + 7 * len(hr.locks))
        out = M.smooth((rel - 1.25) / max(rel[-1] - 1.25, 0.2))
        T = _unit(np.gradient(P, axis=0))
        across = _unit(np.cross(T, N))
        ln = float(a[-1]) * float(np.clip((rel[-1] - 1.0) / rel[-1], 0.0, 1.0))
        P = P + across * (rng.choice([-1.0, 1.0]) * rng.uniform(0.10, 0.17) * ln * out ** 2 * 1.1)[:, None] - N * (0.13 * ln * out ** 2)[:, None]
        N = _unit(N - _unit(np.gradient(P, axis=0)) * (N * _unit(np.gradient(P, axis=0))).sum(1, keepdims=True))
        W = W * (1.0 - 0.34 * out ** 0.7)
        thick = min(thick, 0.33)
        forks, fork_from, fork_w, fan = max(forks, 4), min(fork_from, 0.36), 0.40, max(fan, 0.62)
    if clear:
        free = int(np.clip(np.nonzero(rel < 1.0 + 0.55 * (rel[-1] - 1.0))[0].max(initial=2), 2, len(P) - 4))
    lk = Lock(P, N, float(W.max()), thick, free, d0=d0, sector=th,
              kind=("long" if a[-1] - a[free] > 0.2 * k else "short") if spring else "blade" if clear else "fringe")
    lk.tier = int(np.clip(np.floor((P[-1][2] - P[free][2]) / max(a[-1] - a[free], 1e-6) / 0.5 + 0.5), -1, 1)) if clear else 0
    lk.accent = bool(accent)
    lk.shard = dict(w=W, thick=thick, ridge=ridge, twist=twist, under=under, rel=rel, wrap=wrap, plain=plain,
                    forks=_forks(forks, fork_from, fork_w, fan, seed + len(hr.locks)))
    hr.locks.append(lk)
    if roots and clear and len(pts) >= 4 and pts[-1][0] != "drop":
        _roots(hr, pts, k, thick, th, accent)
    return lk


def _place(hr, pts, thick, th, accent):
    return add(hr, pts, thick=thick, accent=accent, sector=float(np.degrees(th)), roots=False)


def _roots(hr, pts, k, thick, th, accent):
    """A blade that starts on the side or the back of the head grows out of locks combed up to it from the hairline and the
    crown; without them it looks plugged into the skull."""
    (a0, e0, _, _), (a1, e1, r1, w1), mid, tip = pts[0], pts[1], pts[2], pts[-1]
    if np.degrees(np.arccos(np.clip(direction(a0, e0) @ direction(a1, e1), -1, 1))) > 32.0:
        return                                                  # it is combed from the crown already
    d1, dt = direction(a1, e1), direction(tip[0], tip[1])
    up = _unit(np.array([0.0, -0.35, 1.0]) - d1 * float(np.array([0.0, -0.35, 1.0]) @ d1))
    across = np.cross(up, d1)
    for s, (lift, turn) in enumerate(((0.95, 0.15), (0.45, 0.80), (0.45, -0.80))):
        off = up * lift + across * turn
        way = [(_unit(d1 + 0.62 * off), 1.10, 0.35), (_unit(d1 + 0.34 * off), 1.26, 0.62), (_unit(d1 + 0.12 * off), 0.5 * (r1 + 1.30), 0.60),
               (_unit(d1 * 0.5 + dt * 0.5 + 0.10 * off), 0.55 * mid[2] + 0.45 * r1, 0.42), (_unit(d1 * 0.25 + dt * 0.75 + 0.05 * off), 0.45 * mid[2] + 0.55 * (0.5 * (mid[2] + tip[2])), 0.0)]
        ctrl = [(float(np.degrees(np.arctan2(d[0], -d[1]))), float(np.degrees(np.arcsin(np.clip(d[2], -1, 1)))), r, w1 * w) for d, r, w in way]
        for i in range(1, len(ctrl)):                            # the azimuth runs on through the back of the head
            a = ctrl[i][0]
            a += 360.0 * round((ctrl[i - 1][0] - a) / 360.0)
            ctrl[i] = (a,) + ctrl[i][1:]
        lk = _place(hr, ctrl, thick * 0.8, th, accent)
        lk.root_of = True


def _drape(body, P, low, margin, in_front):
    """Lay a hanging lock on the chest or on the back - decided once per lock, or it would snake over the shoulder. Below
    the point that stands furthest out it hangs straight down, as hair does; it never follows the body back in."""
    P = P.copy()
    if not hasattr(body, "cy"):
        P[low] = body.push_out(P[low], margin)
        return P
    for it in range(24):
        q = P[low]
        z = q[:, 2]
        a, d = np.interp(z, body.z, body.a) + margin, np.interp(z, body.z, body.d) + margin
        cy = np.interp(z, body.z, body.cy)
        edge = d * np.sqrt(np.clip(1.0 - (q[:, 0] / a) ** 2, 0.0, 1.0))
        inside = (z < body.top) & (z > body.z[0]) & (np.abs(q[:, 0]) < a)
        want = cy - edge if in_front else cy + edge
        q[:, 1] = np.where(inside, np.minimum(q[:, 1], want) if in_front else np.maximum(q[:, 1], want), q[:, 1])
        run = np.minimum.accumulate if in_front else np.maximum.accumulate
        q[:, 1] = run(q[:, 1])
        P[low] = q
        if it < 23:
            i0 = max(int(np.argmax(low)) - 6, 1)
            P[i0:-1] = 0.25 * P[i0 - 1:-2] + 0.5 * P[i0:-1] + 0.25 * P[i0 + 1:]
    return P


def _forks(n, start, width, fan, seed):
    rng = np.random.default_rng(4242 + seed)
    out, side = [], rng.choice([-1.0, 1.0])
    for i in range(int(n)):
        out.append(dict(side=side, start=min(0.8, start + (0.13 if n < 4 else 0.085) * i + rng.uniform(-0.03, 0.03)), reach=rng.uniform(0.74, 0.92) - 0.035 * (i // 2),
                        width=width * rng.uniform(0.85, 1.1), fan=fan * rng.uniform(0.8, 1.25)))
        side = -side
    return out


STRAND_MIN = 0.040                    # m: blades narrower than this stay whole


def _overlays(hr, lk):
    """The slender locks combed over a broad shard: [(P, N, W, arc)]."""
    sp, S = lk.shard, hr.k
    wmax = float(sp["w"].max()) / S
    if sp["under"] or sp.get("plain") or wmax < STRAND_MIN or len(lk.p) < 12:
        return []
    rng = np.random.default_rng(977 + int(lk.arc[-1] * 1e5) + int(abs(lk.sector) * 1000))
    n = len(lk.p)
    T = _unit(np.gradient(lk.p, axis=0))
    side = _unit(np.cross(T, lk.n))
    out = []
    # (where across the blade, 0..1 along it: from, to, width, how far it wanders outwards)
    lanes = [(-0.62, 0.10, 0.97, 0.21, -0.16), (0.50, 0.16, 0.90, 0.24, 0.20), (-0.12, 0.05, 0.80, 0.17, 0.10)]
    for x0, t0, t1, wd, out_ in lanes[:3 if wmax > 0.058 else 2]:
        x0, t0, t1 = x0 + rng.uniform(-0.10, 0.10), t0 + rng.uniform(0.0, 0.10), t1 - rng.uniform(0.0, 0.10)
        i = np.unique(np.linspace(t0 * (n - 1), t1 * (n - 1), max(9, int(n * 0.6))).astype(int))
        if len(i) < 7:
            continue
        P, N, W = lk.p[i], lk.n[i], sp["w"][i]
        t = np.linspace(0.0, 1.0, len(i))
        x = np.clip(x0 + out_ * t ** 1.3 + 0.05 * np.sin(5.0 * t + rng.uniform(0, 6)), -0.98, 0.98)
        wmid = np.maximum(W, 0.25 * W.max())                     # past the blade's own point the strand keeps its course
        h = 0.5 * wmid
        # the blade's own surface at x: two facets, wrapped round the head near it (_solid)
        th = np.minimum(W * sp["thick"] * 0.62, 0.030 * S)
        rx = sp["ridge"]
        z = np.where(x < rx, np.interp(x, [-1.0, -0.72, -0.36, rx], [0.0, 0.30, 0.66, 1.0]), np.interp(x, [rx, 0.5 * (rx + 1.0), 0.80, 1.0], [1.0, 0.56, 0.22, 0.0]))
        near = np.interp(sp["rel"][i], [1.25, 1.55], [1.0, 0.0]) * sp["wrap"]
        half = x * h
        lift = th * z - half ** 2 / (0.21 * S) * near
        rise = 0.0012 * S * M.smooth(t / 0.12) - 0.0040 * S * (1.0 - M.smooth(t / 0.10))      # sunk in at the root
        Q = P + side[i] * half[:, None] + N * (lift + rise)[:, None]
        Q[1:-1] = 0.25 * Q[:-2] + 0.5 * Q[1:-1] + 0.25 * Q[2:]
        w = wd * W.max() * (0.30 + 0.70 * M.smooth(t / 0.25)) * np.clip((1.0 - t) / 0.55, 0.0, 1.0) ** 0.8
        tilt = _unit(N + side[i] * (0.45 * x)[:, None])          # it lies on a flank, not on the ridge
        TT = _unit(np.gradient(Q, axis=0))
        out.append((Q, _unit(tilt - TT * (tilt * TT).sum(1, keepdims=True)), w, lk.arc[i]))
    return out


def parts(hr, lk, mat):
    out = [_solid(hr, lk, mat, lk.p, lk.n, lk.shard["w"], lk.arc)]
    for j, (P, N, W, a) in enumerate(_overlays(hr, lk)):
        out.append(_solid(hr, lk, mat, P, N, W, a, shift=j + 1))
    for f in lk.shard["forks"]:
        n = len(lk.p)
        i0, i1 = int(f["start"] * (n - 1)), max(int(f["reach"] * (n - 1)), int(f["start"] * (n - 1)) + 4)
        i1 = min(i1, n - 1)
        if i1 - i0 < 4 or lk.arc[i1] - lk.arc[i0] < 1.1 * lk.shard["w"][i0]:       # no room for a slender point
            continue
        P, N, W, a = lk.p[i0:i1 + 1].copy(), lk.n[i0:i1 + 1], lk.shard["w"][i0:i1 + 1], lk.arc[i0:i1 + 1]
        side = _unit(np.cross(_unit(np.gradient(P, axis=0)), N))
        t = np.linspace(0.0, 1.0, len(P))
        W0 = W[0]
        P = P + side * (f["side"] * (0.16 * W0 * M.smooth(t * 3.0) + f["fan"] * W0 * t ** 1.4))[:, None] + N * (0.05 * W0 * np.sin(np.pi * t))[:, None]
        w = W0 * f["width"] * np.minimum(1.0, 0.45 + 2.2 * t) * np.clip((1.0 - t) / 0.72, 0.0, 1.0) ** 0.85
        P2, N2 = P, _unit(N - _unit(np.gradient(P, axis=0)) * (N * _unit(np.gradient(P, axis=0))).sum(1, keepdims=True))
        out.append(_solid(hr, lk, mat, P2, N2, w, a))
    return out


def _solid(hr, lk, mat, P, N, W, arc, shift=0):
    from .hair import UV_LENGTH, _lane_u, TOP_U
    S, sp = hr.k, lk.shard
    K = len(P)
    t = np.linspace(0.0, 1.0, K)
    T = _unit(np.gradient(P, axis=0))
    side = _unit(np.cross(T, N))
    if sp["twist"]:
        a = np.radians(sp["twist"]) * M.smooth(t)[:, None]
        side, N = side * np.cos(a) + N * np.sin(a), N * np.cos(a) - side * np.sin(a)
    h = np.maximum(W * 0.5, 0.0002 * S)
    th = np.minimum(h * 2.0 * sp["thick"] * 0.62, 0.030 * S)
    rx = float(sp["ridge"])
    # facets: slightly hollow between ridge and edge, so the ridge line and the rim both read
    lx = np.array([-1.0, -0.72, -0.36, rx])
    lz = np.array([0.0, 0.30, 0.66, 1.0])
    qx = np.array([rx, 0.5 * (rx + 1.0), 0.80, 1.0])
    qz = np.array([1.0, 0.56, 0.22, 0.0])
    ux = np.array([1.0, 0.45, -0.45, -1.0])
    uz = np.array([0.0, -0.34, -0.34, 0.0])
    near = np.interp(sp["rel"], [1.25, 1.55], [1.0, 0.0])
    near = np.interp(arc, lk.arc, near) * sp["wrap"]
    lane = UNDER_LANE if sp["under"] else int(abs(lk.sector) * 97 + lk.arc[-1] * 5000) % UNDER_LANE
    if shift and not sp["under"]:                                # neighbours in another tone: the strands separate
        lane = (lane + shift) % UNDER_LANE
    v = 1.0 - np.clip(np.abs(lk.d0 + arc / S) / UV_LENGTH, 0.0, 0.999)
    vs, fs, uvs, nrm, off = [], [], [], [], 0
    for xs, zs, kind in ((lx, lz, "top"), (qx, qz, "top"), (ux, uz, "under")):
        half = xs[None] * h[:, None]
        depth = half ** 2 / (2.0 * 0.105 * S) * near[:, None]
        g = P[:, None] + side[:, None] * half[..., None] + N[:, None] * (zs[None] * th[:, None] - depth)[..., None]
        C = len(xs)
        f = [(r * C + c, r * C + c + 1, (r + 1) * C + c + 1, (r + 1) * C + c) for r in range(K - 1) for c in range(C - 1)]
        q = g.reshape(-1, 3)
        n = M.vertex_normals(q, f)
        want = np.repeat(N, C, axis=0) * (1.0 if kind == "top" else -1.0)
        if float((n * want).sum()) < 0:
            f, n = [tuple(reversed(x)) for x in f], -n
        u = _lane_u((xs + 1.0) * 0.5, lane) if kind == "top" else np.linspace(0.97, TOP_U + 0.03, C)
        vs.append(q)
        nrm.append(n)
        uvs.append(np.stack([np.tile(u, K), np.repeat(v, C)], axis=1))
        fs += [tuple(i + off for i in x) for x in f]
        off += len(q)
    V, NN = np.concatenate(vs), np.concatenate(nrm)
    p = M.Part("shard", mat, V, fs, np.concatenate(uvs))
    soft = M.vertex_normals(V, fs)                               # a little of the rounded form keeps the facets from flickering
    p.normal = _unit(NN * 0.78 + soft * 0.22)
    wide = np.concatenate([np.repeat(h, 4)] * 3)
    p.outline = np.clip(wide / (0.012 * S), 0.12, 1.0) * np.concatenate([np.repeat(0.4 + 0.6 * M.smooth(t / 0.2), 4)] * 3)
    p._tau = np.concatenate([np.repeat(arc, 4)] * 3)
    return p
