"""
Clump hair for the atelier characters.

Anime hair is a few dozen thick, pointed locks rather than strands. Every lock here is a lens-shaped ribbon
lofted along a path that starts at the crown, is combed over the scalp (head.Head.scalp, with a loft that
lets the hair stand off the skull) and then leaves the head: fringe locks end over the forehead, side and
back locks hang, flick or spike, tails hang from a tie. A cap under the locks closes the scalp.

A style is a dict of sections (see STYLES):

  fringe  {kind: centre|swept|m|straight|curtain, to: ring it ends at, n, width (deg), sweep, loft, part}
  sides   {to, free, n, curl, flare, asym: length of the right side relative to the left}
  back    {to, free, n, curl, flare, layers, taper}
  spikes  {lift, n, free, rings, curl, wave}   short spiky / curly hair leaving the scalp early
  tails   [{at: (theta deg, ring), n, free, dir, spread, wave, curl}]
  braids  [{at, free, direction, width, tuft}]  plaits (one beaded lock each)
  buns    [{at, r, flat}]                       wound buns on the scalp
  ahoge   free length of the antenna lock (or {free, az})

Every section also takes accent=True (or a list of lock / layer indices): those locks are painted in the
style's second "accent" colour (streaks, inner layers, dyed tails) when the hair is built with split UVs
(Hair.split: the texture's left half is the hair colour, its right half the accent).

UVs: u across a lock, v = distance from the crown in metres (paint.hair puts the highlight band at a fixed
distance, so it forms a ring round the head). Long locks are skinned to spring-bone chains
(HairJoint_<Key>_Long<nn>_<j> / _Short<nn>_<j>, the names the runtime's spring solver looks for).
"""

import numpy as np

from . import head as H
from . import mesh as M

UV_LENGTH = 1.0                       # metres of hair the texture's v axis covers
LONG = 0.20                           # free length (m) from which a lock gets a "Long" chain
BAND_END = 0.156                      # distance from the crown where paint.hair's highlight band ends
TOP_U = 0.80                          # the sheet's u < TOP_U is the lit face of a lock, the rest its underside
LANES = 4                             # differently painted strand patterns side by side in the lit part of the sheet


def _unit(v):
    return v / np.maximum(np.linalg.norm(v, axis=-1, keepdims=True), 1e-12)


def _lane_u(t, lane):
    """Sheet u of a point `t` (0..1 across a lock) in one of the painted strand lanes."""
    return (np.clip(t, 0.0, 1.0) * 0.96 + 0.02 + lane % LANES) * TOP_U / LANES


# lowest ring a fringe tip may reach, by azimuth of the tip (degrees from the front)
EYE_AZ = (0.0, 7.0, 13.0, 36.0, 46.0, 60.0)
EYE_RING = (0.450, 0.440, 0.405, 0.405, 0.460, 0.62)


class Lock:
    """One lock: centre line (K, 3), outward normals (K, 3), widths, where it leaves the head."""

    def __init__(self, path, normal, width, thick, free_from, d0=0.0, blunt=0.0, sector=0.0, kind="short"):
        self.p, self.n = path, normal
        self.width, self.thick = width, thick
        self.free_from = free_from          # index of the first free (off-scalp) point
        self.d0 = d0
        self.blunt = blunt
        self.sector = sector                # azimuth (rad) used to group locks into spring chains
        self.kind = kind
        self.accent = False                 # painted in the accent colour (Hair.split)
        self.braid = 0.0                    # > 0: a plait, bead length in metres
        self.splits = 0                     # side strands that peel off the lock towards its tip
        self.lane = 0                       # painted strand pattern (LANES)
        seg = np.linalg.norm(np.diff(path, axis=0), axis=1)
        self.arc = np.concatenate([[0.0], np.cumsum(seg)])

    @property
    def free_len(self):
        return float(self.arc[-1] - self.arc[self.free_from])


class Hair:
    def __init__(self, head, body=None, seed=1):
        self.head = head
        self.body = body
        # A fitted head (clumphair.FittedHead: a VRoid base's skull) brings its own centre and size; every
        # length of a style recipe is in atelier design metres and is scaled by `k` on such a head.
        self.C = np.asarray(getattr(head, "centre", H.C), np.float64)
        self.k = float(getattr(head, "size", 1.0))
        self.radii = np.asarray(getattr(head, "radii", (0.086, 0.100, 0.100)), np.float64)
        self.rng = np.random.default_rng(seed)
        self.locks = []
        self.extra = []                     # parts that are not locks (buns)
        self.ties = []                      # (position, direction, radius) of tail / braid / bun ties
        self.split = False                  # two-colour texture: u < 0.5 hair colour, u > 0.5 accent
        self.splits = True                  # locks end in several strands instead of one point
        self.res = 1                        # geometric resolution (2: twice the path samples and columns - hero.py)

    @staticmethod
    def _is_accent(accent, i):
        return bool(accent) if isinstance(accent, (bool, int, float)) else i in tuple(accent)

    # ------------------------------------------------------------------ lock paths
    def lock(self, az, s0, s1, free=0.0, sweep=0.0, loft=(0.004, 0.012), width=0.030, thick=0.25,
             gravity=0.30, flare=0.0, curl=0.0, wave=0.0, lift=0.0, direction=None, blunt=0.0, kind=None,
             n_scalp=9, sector=None, forward=0.0, up=0.0, hook=0.0):
        """Comb one lock from ring s0 to s1 at azimuth az (rad, 0 = front), then let `free` metres hang.
        sweep: azimuth change along the scalp part; flare: push away from the body axis; curl: tip turn
        (> 0 outwards / upwards); lift: initial upward kick of the free part; direction: explicit start
        direction of the free part; forward: push of the free part towards the chest; up: buoyancy against
        gravity (> 1: the lock keeps rising - upswept spikes); hook: extra azimuth the last third of the scalp part
        bends by, so the point curves instead of running straight down."""
        hd = self.head
        K = self.k
        long_ = free >= LONG
        free, width, loft = free * K, width * K, (loft[0] * K, loft[1] * K)
        n_scalp = (n_scalp - 1) * self.res + 1
        t = np.linspace(0.0, 1.0, n_scalp)
        s = s0 + (s1 - s0) * t
        th = az + sweep * t ** 1.6 + hook * M.smooth((t - 0.55) / 0.45)
        lo = loft[0] + (loft[1] - loft[0]) * M.smooth(t * 1.15)
        p, n = hd.scalp(th, s, lo)
        path, nrm = [q for q in p], [q for q in n]
        free_from = len(path)
        if free > 1e-4:
            steps = max(3 * self.res, int(free / (0.022 * K / self.res)))
            ds = free / steps
            d = _unit(path[-1] - path[-2]) if direction is None else _unit(np.asarray(direction, np.float64))
            d = _unit(d + np.array([0.0, 0.0, lift]))
            pos = path[-1].copy()
            for i in range(steps):
                k = (i + 1) / steps
                rad = np.array([pos[0], pos[1] - self.C[1], 0.0])
                rad = rad / max(np.linalg.norm(rad), 1e-6)
                tgt = _unit(np.array([0.0, -forward, -1.0 + up]) + rad * flare)
                d = _unit(d * (1.0 - gravity) + tgt * gravity)
                if curl:
                    side = _unit(np.cross(d, rad))
                    ang = curl * k * k * (2.2 / steps)
                    d = _unit(d * np.cos(ang) + np.cross(side, d) * np.sin(ang))
                if wave:
                    side = _unit(np.cross(d, rad))
                    pos = pos + side * wave * np.sin(k * 9.0) * ds
                pos = pos + d * ds
                if self.body is not None:
                    pos = self.body.push_out(pos[None], (0.014 + 0.010 * (1 - k)) * K)[0]
                # keep the lock outside the head too
                if hasattr(hd, "keep_out"):
                    pos = hd.keep_out(pos, 0.010 * K)
                else:
                    rel = pos - self.C
                    q = np.linalg.norm(rel / self.radii)
                    if q < 1.0 and rel[2] > -0.07 * K:
                        pos = self.C + rel / q
                path.append(pos.copy())
                nn = rad - d * float(rad @ d)
                nrm.append(_unit(nn) if np.linalg.norm(nn) > 1e-6 else nrm[-1])
        path, nrm = np.array(path), np.array(nrm)
        if self.body is not None and len(path) - free_from > 3 and getattr(self.body, "relax", False):
            # the collision pushes leave kinks where a lock meets the shoulders: relax them into a drape
            f = free_from
            for _ in range(6):
                path[f:-1] = 0.25 * path[f - 1:-2] + 0.5 * path[f:-1] + 0.25 * path[f + 1:]
                path[f:] = self.body.push_out(path[f:], 0.014 * K)
            tan = _unit(np.gradient(path[f - 1:], axis=0))[1:]
            rad = np.stack([path[f:, 0], path[f:, 1] - self.C[1], np.zeros(len(path) - f)], axis=1)
            nn = rad - tan * (rad * tan).sum(1, keepdims=True)
            ok = np.linalg.norm(nn, axis=1) > 1e-6
            nrm[f:][ok] = _unit(nn[ok])
        d0 = float(np.linalg.norm(path[0] - self.head.scalp(0.0, 0.0, 0.0)[0])) / K
        lk = Lock(path, nrm, width, thick, free_from, d0=d0, blunt=blunt, sector=az if sector is None else sector,
                  kind=kind or ("long" if long_ else "short"))
        self.locks.append(lk)
        return lk

    # ------------------------------------------------------------------ sections
    def _jit(self, amount):
        return 1.0 + self.rng.uniform(-amount, amount)

    def fringe(self, kind="centre", to=0.43, n=6, width=58.0, sweep=0.25, loft=(0.014, 0.021), spread=2.0,
               tip=0.016, long_mid=0.0, part=0.0, curl=0.0, s0=0.05, accent=False, rhythm=1.0):
        """Fringe over the forehead, from the crown to ring `to` (0.42 brows .. 0.50 eyes .. 0.58 cheeks).
        rhythm: how far the locks differ - broad ones beside slim ones, long beside short, points that bend towards
        their neighbour and loose wisps across the gaps; 0 is an even row of equal points."""
        w = np.radians(width)
        if kind == "straight":                                   # cut to one length: many slim locks, small uneven points
            n, spread, rhythm = int(round(n * 1.7)), spread * 1.12, 0.75 * rhythm
        beat = np.random.default_rng(1000 * n + int(round(to * 1000)) + int(round(part)))
        big = np.array([1.0 if (i + n // 2) % 2 == 0 else -1.0 for i in range(n)]) * beat.uniform(0.65, 1.0, n) * rhythm
        share = 1.0 + 0.30 * big
        at = np.concatenate([[0.0], np.cumsum(0.5 * (share[1:] + share[:-1]))])
        az = (2.0 * at / at[-1] - 1.0) * w + np.radians(part)
        for i, a in enumerate(az):
            u = (a - np.radians(part)) / w                       # -1 .. 1 across the fringe
            end, sw = to, 0.0
            if kind == "centre":
                sw = sweep * np.sign(u) * (0.35 + 0.65 * abs(u))
                end = to + 0.05 * abs(u) - long_mid * 0.0
            elif kind == "swept":
                sw = sweep * (0.6 + 0.4 * (u + 1) / 2)
                end = to + 0.06 * (u + 1) / 2
            elif kind == "m":
                sw = sweep * np.sign(u) * abs(u) * 0.8
                end = to + 0.07 * (1.0 - min(1.0, abs(u) * 2.2)) + 0.05 * max(0.0, abs(u) - 0.55)
            elif kind == "curtain":
                sw = sweep * np.sign(u if u else 1.0) * (1.0 - 0.5 * abs(u))
                end = to + 0.10 * abs(u)
            elif kind == "straight":
                end = to
            end = end * self._jit(0.025 if kind != "straight" else 0.004)
            hook = 0.0
            if kind == "straight":
                end *= 1.0 + 0.030 * big[i]
                hook = rhythm * beat.uniform(-0.07, 0.07)
            else:
                end *= 1.0 + (0.035 if big[i] > 0 else 0.075) * big[i]
                # slim locks lean towards the broad one next to them, broad ones follow the fringe
                hook = rhythm * (0.10 * np.sign(sw if sw else 1.0) if big[i] > 0 else beat.choice([-0.13, 0.13]))
                # a tip may touch the lashes, not cross the iris
                tip_az = abs(np.degrees(a + sw + hook))
                if big[i] > 0 and tip_az > 36.0:                 # beside the eye a broad lock still reaches over it
                    tip_az = max(36.0, tip_az - 14.0)
                end = min(end, float(np.interp(tip_az, EYE_AZ, EYE_RING)))
            arc = 0.090 * (2 * w / max(n - 1, 1)) * (1.0 + 0.36 * big[i])
            lk = self.lock(a, s0, end, free=tip, sweep=sw, loft=(loft[0], loft[1] + (0.0030 if big[i] > 0 else 0.0)), hook=hook,
                           width=arc * spread, thick=0.24, gravity=0.55, curl=curl, forward=0.25,
                           blunt=(0.80 if big[i] > 0 else 0.45) if kind == "straight" else 0.0, kind="fringe")
            lk.accent = self._is_accent(accent, i)
            if rhythm > 0.5 and kind != "straight" and big[i] > 0 and i + 1 < n:      # a wisp crossing the gap to the next lock
                b, s = 0.5 * (a + az[i + 1]), beat.choice([-1.0, 1.0])
                e = min(end * beat.uniform(0.97, 1.03), float(np.interp(abs(np.degrees(b + sw + 0.20 * s)), EYE_AZ, EYE_RING)))
                wisp = self.lock(b, s0 + 0.10, e, free=tip * 1.2, sweep=sw, hook=0.20 * s, loft=(loft[0], loft[1] + 0.006),
                                 width=0.017, thick=0.30, gravity=0.50, forward=0.25, kind="strand")
                wisp.accent = lk.accent

    def sides(self, to=0.66, free=0.10, n=2, at=74.0, width=0.038, curl=0.0, flare=0.02, loft=(0.014, 0.018),
              forward=0.10, wave=0.0, sweep=0.0, asym=1.0, accent=False):
        for sx in (1.0, -1.0):
            for i in range(n):
                a = np.radians(at + i * 13.0) * sx
                ln = free * (1.0 - 0.12 * i) * self._jit(0.04) * (asym if sx < 0 else 1.0)
                lk = self.lock(a, 0.05, to + 0.03 * i, free=ln,
                               sweep=sweep * sx, loft=(loft[0], loft[1] + 0.003 * i), width=width, thick=0.26,
                               gravity=0.42, flare=flare, curl=curl, forward=forward,
                               wave=wave, sector=a)
                lk.accent = self._is_accent(accent, i)

    def back(self, to=0.72, free=0.30, n=11, start=96.0, curl=0.0, flare=0.02, layers=2, width=1.55,
             loft=(0.016, 0.022), taper=0.0, wave=0.0, blunt=0.0, lift=0.0, gravity=0.32, accent=False):
        """Hair round the back of the head from +-start degrees, hanging `free` metres below ring `to`.
        taper: the middle of the back hangs longer (> 0) or shorter (< 0)."""
        a0 = np.radians(start)
        for layer in range(layers):
            m = n - layer
            az = np.linspace(a0, 2 * np.pi - a0, m) + (np.pi / m if layer else 0.0) * 0.0
            if layer:
                az = az + (az[1] - az[0]) * 0.5
                az = az[:-1]
            for a in az:
                u = abs((a - np.pi) / (np.pi - a0))               # 0 centre back .. 1 sides
                loose = 0.0 if blunt > 0.5 else 1.0
                ln = free * (1.0 + taper * (1.0 - u)) * (1.0 - 0.16 * layer) * self._jit(0.05 + 0.10 * loose)
                arc = 0.095 * (2 * (np.pi - a0) / max(m - 1, 1))
                lk = self.lock(a, 0.05, to - 0.05 * layer, free=ln, loft=(loft[0], loft[1] + 0.006 * layer),
                               width=arc * width * self._jit(0.14 * loose), thick=0.24, gravity=gravity,
                               flare=flare * (1.0 + 0.5 * layer) * self._jit(0.35 * loose),
                               sweep=self.rng.uniform(-0.13, 0.13) * loose, curl=curl * self._jit(0.3 * loose),
                               wave=wave * self._jit(0.3), blunt=blunt, lift=lift, sector=a)
                lk.accent = self._is_accent(accent, layer)

    def spikes(self, n=16, lift=0.55, free=0.07, rings=(0.20, 0.34, 0.50), start=48.0, flare=0.9, gravity=0.10,
               width=0.040, droop=0.0, curl=0.0, wave=0.0, up=0.0, lift_decay=0.35, accent=False, side_tame=0.0,
               symmetric=False):
        """Spiky cut: locks leave the scalp early, row by row, and point outwards. side_tame: how much the
        spikes over the ears lose of their lift / flare (they stick out sideways like horns otherwise).
        symmetric: stagger the rows by half a spacing inside the fan instead of turning each row's fan by
        0.21 rad - turned, the lowest row reaches round to -32 deg on one side only and hangs over that eye."""
        a0 = np.radians(start)
        rise = up > 1.0                                          # upswept: rooted inside the hair, see below
        for row, s1 in enumerate(rings):
            m = max(5, int(n * (0.55 + 0.25 * row)))
            if symmetric:
                half = 0.5 * (2 * np.pi - 2 * a0) / (m - 1) * (row % 2)
                az = np.linspace(a0 + half, 2 * np.pi - a0 - half, m - (row % 2), endpoint=True)
            else:
                az = np.linspace(a0, 2 * np.pi - a0, m, endpoint=True) + row * 0.21
            for a in az:
                rel = abs(((a + np.pi) % (2 * np.pi)) - np.pi)            # 0 front .. pi back
                sd = side_tame * float(np.exp(-((rel - 0.5 * np.pi) / 0.62) ** 2))
                if rise:
                    # a lock combed over the scalp and then bent upright stands on it like a battlement: these
                    # start below the hair's surface and leave it along a slant between outwards, back and up
                    s = s1 * self._jit(0.10)
                    _, nr = self.head.scalp(a, s, 0.0)
                    d = np.asarray(nr) * flare + np.array([0.0, 0.45 * (1.0 - rel / np.pi), 0.0]) + np.array([0.0, 0.0, lift])
                    lk = self.lock(a, max(0.01, s - 0.03), s, free=free * self._jit(0.30) * (1.0 + 0.10 * row), n_scalp=3,
                                   loft=(-0.016, -0.012), width=width * self._jit(0.20), thick=0.42, gravity=gravity,
                                   flare=0.0, direction=d, curl=curl * self._jit(0.5), up=up, kind="short", sector=a)
                    lk.accent = self._is_accent(accent, row)
                    continue
                lk = self.lock(a, 0.03, s1 * self._jit(0.07), free=free * self._jit(0.28) * (1.0 + 0.25 * row),
                               sweep=self.rng.uniform(-0.16, 0.16), loft=(0.012, 0.021 - 0.003 * min(row, 2)),
                               width=width * self._jit(0.16), thick=0.30,
                               gravity=gravity + droop * row + 0.30 * sd, flare=flare * (1.0 - 0.75 * sd),
                               lift=lift * (1.0 - lift_decay * row) * (1.0 - sd),
                               curl=curl, wave=wave, up=up * (1.0 - 0.12 * row) * (1.0 - sd), kind="short", sector=a)
                lk.accent = self._is_accent(accent, row)

    def tail(self, at=(180.0, 0.36), n=6, free=0.45, direction=(0.0, 0.7, 0.35), spread=0.020, wave=0.0,
             curl=0.0, width=0.040, gravity=0.26, flare=0.0, accent=False, tie=True):
        """Tail from a tie on the head (ponytail, twin tail, side tail)."""
        th, s = np.radians(at[0]), at[1]
        base, nrm = self.head.scalp(th, s, 0.010 * self.k)
        d = _unit(np.asarray(direction, np.float64))
        side = _unit(np.cross(d, nrm))
        up = _unit(np.cross(side, d))
        made = []
        for i in range(n):
            a = 2 * np.pi * i / n
            off = (side * np.cos(a) + up * np.sin(a)) * spread * self.k
            dd = _unit(d + off * 6.0 / self.k)
            lk = self.lock(th, s - 0.02, s, free=free * self._jit(0.07) * (1.0 - 0.12 * (i % 2)),
                           loft=(0.008, 0.012), width=width, thick=0.34, gravity=gravity, wave=wave,
                           curl=curl, direction=dd, flare=flare, kind="long", n_scalp=2, sector=th + 0.001 * i)
            lk.p[: lk.free_from] += off[None] * 0.5
            lk.d0 = 0.16
            lk.accent = self._is_accent(accent, i)
            made.append(lk)
        if tie:
            self.ties.append((base + d * 0.022 * self.k, d, (spread * 0.55 + 0.008) * self.k))
        return base, made

    def braid(self, at=(180.0, 0.62), free=0.40, direction=(0.0, 0.4, -0.8), width=0.036, bead=0.030, gravity=0.34,
              flare=0.0, forward=0.0, tuft=0.05, accent=False):
        """Plait hanging from a tie on the head: one round lock modelled as a string of beads, ending in a
        loose tuft (the last `tuft` metres, below a second tie)."""
        th, s = np.radians(at[0]), at[1]
        base, nrm = self.head.scalp(th, s, 0.010 * self.k)
        d = _unit(np.asarray(direction, np.float64))
        lk = self.lock(th, s - 0.02, s, free=free + tuft, loft=(0.008, 0.012), width=width, thick=0.5, gravity=gravity,
                       direction=d, flare=flare, forward=forward, kind="long", n_scalp=2, sector=th)
        lk.d0 = 0.16
        lk.braid = bead * self.k
        lk.accent = self._is_accent(accent, 0)
        lk.tuft = tuft * self.k
        if tuft:
            L = lk.arc[-1] - tuft * self.k
            end = np.array([np.interp(L, lk.arc, lk.p[:, c]) for c in range(3)])
            self.ties.append((end, _unit(lk.p[-1] - lk.p[-2]), width * 0.40 * self.k))
        self.ties.append((base + d * 0.010 * self.k, d, width * 0.52 * self.k))
        return base, lk

    def bun(self, mat, at=(180.0, 0.24), r=0.040, flat=0.78, turns=1.4, accent=False):
        """Wound bun sitting on the scalp."""
        th, s = np.radians(at[0]), at[1]
        k = self.k
        base, n = self.head.scalp(th, s, 0.004 * k)
        n = _unit(n)
        a = _unit(np.cross(n, (0.0, 0.0, 1.0)) if abs(n[2]) < 0.95 else np.cross(n, (1.0, 0.0, 0.0)))
        b = np.cross(n, a)
        cen = base + n * r * k * flat * 0.62
        lat = np.linspace(-0.5 * np.pi, 0.5 * np.pi, 13)[1:-1]
        cols = 28
        rings = []
        for la in lat:
            ph = np.linspace(0.0, 2 * np.pi, cols, endpoint=False) + turns * la
            rr = r * k * np.cos(la)
            rings.append(cen[None] + rr * (np.cos(ph)[:, None] * a + np.sin(ph)[:, None] * b)
                         + (n * r * k * flat * np.sin(la))[None])
        p = M.loft("bun", mat, np.array(rings), closed=True, cap0=True, cap1=True, outline=0.55)
        C = cols + 1
        u = np.abs(((np.arange(C) / cols * 5.0) % 1.0) - 0.5) * 2.0          # five strands wound round
        nv = len(p.v)
        p.uv[: len(lat) * C, 0] = np.tile(_lane_u(u, 1), len(lat))
        p.uv[len(lat) * C:, 0] = _lane_u(0.5, 1)
        d = np.linalg.norm(p.v - self.head.scalp(0.0, 0.0, 0.0)[0], axis=1) / k
        p.uv[:, 1] = 1.0 - np.clip(0.17 + (d - d.min()) * 0.8, 0.0, 0.999)
        p._accent = bool(accent)
        p.rigid("head").rounded(cen, 0.55)
        self.extra.append(p)
        self.ties.append((base + n * 0.004 * k, n, r * k * 0.80))
        assert nv == len(p.v)
        return cen

    def ahoge(self, free=0.07, az=0.15, accent=False):
        """The stray wisp at the crown: one long hair-thin arc and a shorter one falling the other way."""
        sg = 1.0 if az >= 0 else -1.0
        for k, w, dx, dy, dz in ((1.35, 0.0095, 0.55, -0.30, 0.95), (0.80, 0.0075, -0.60, 0.10, 0.75)):
            lk = self.lock(az * (1.0 if dx > 0 else -2.0), 0.02, 0.06, free=free * k, loft=(0.004, 0.009), width=w, thick=0.40,
                           gravity=0.42, direction=(sg * dx, dy, dz), curl=0.25, kind="short")
            lk.accent = bool(accent)
            lk.splits = 0


    # ------------------------------------------------------------------ geometry
    def cap(self, mat, line=(0.27, 0.50, 0.74), loft=0.009):
        """Scalp shell under the locks: down to ring line[0] at the front, line[1] at the sides, line[2] at
        the back."""
        th = np.linspace(0.0, 2 * np.pi, 48, endpoint=False)
        front = 0.5 + 0.5 * np.cos(th)
        side = np.sin(th) ** 2
        edge = line[2] + (line[0] - line[2]) * M.smooth(front * 1.05) ** 1.4
        edge = edge + (line[1] - 0.5 * (line[0] + line[2])) * side * 0.6
        rows = np.linspace(0.0, 1.0, 14)
        s = 0.012 + (edge[None] - 0.012) * rows[:, None]
        pts, _ = self.head.scalp(np.broadcast_to(th, s.shape), s, loft * self.k)
        p = M.loft("hair_cap", mat, pts, closed=True, cap0=True, outline=0.0)
        d = np.linalg.norm(p.v - self.head.scalp(0.0, 0.0, 0.0)[0], axis=1) / self.k
        p.uv[:, 1] = 1.0 - np.clip(d * 1.25 / UV_LENGTH, 0.0, 0.999)
        # strands on the scalp as well: the lanes repeated round the head
        ph = np.arange(len(p.v)) % 49 / 48.0 * 12.0
        p.uv[:, 0] = _lane_u(np.abs((ph % 2.0) - 1.0), 0)
        return p.rigid("head").rounded(self.C + (0, 0.012 * self.k, 0), 0.8)

    def _braid_part(self, lk, mat):
        """A plait: round tube whose radius pulses bead by bead while it weaves from side to side."""
        S = self.k
        step = 0.005 * S
        f0 = lk.arc[lk.free_from - 1]
        n = max(8, int((lk.arc[-1] - f0) / step))
        arc = f0 + np.linspace(0.0, 1.0, n + 1) * (lk.arc[-1] - f0)
        path = np.stack([np.interp(arc, lk.arc, lk.p[:, c]) for c in range(3)], axis=1)
        nrm = _unit(np.stack([np.interp(arc, lk.arc, lk.n[:, c]) for c in range(3)], axis=1))
        tan = _unit(np.gradient(path, axis=0))
        side = _unit(np.cross(tan, nrm))
        nrm = _unit(np.cross(side, tan))
        d = arc - f0
        L = d[-1]
        body = max(L - lk.tuft, 1e-4)
        ph = np.pi * d / lk.braid
        plait = d < body
        r = lk.width * 0.5 * np.where(plait, 0.70 + 0.30 * np.abs(np.sin(ph)), 1.0)
        r *= np.minimum(1.0, 0.55 + d / (0.03 * S))                               # slim at the tie
        t = np.clip((d - body) / max(lk.tuft, 1e-4), 0.0, 1.0)                    # the tuft: flares, then a point
        r = np.where(plait, r * (1.0 - 0.22 * M.smooth(d / body)),
                     lk.width * 0.5 * 0.78 * (0.62 + 1.1 * t) * np.clip((1.0 - t) / 0.55, 0.0, 1.0) ** 0.7)
        r = np.maximum(r, lk.width * 0.02)
        path = path + side * (np.where(plait, np.sin(ph), 0.0) * lk.width * 0.13)[:, None]
        cols = 10
        a = np.linspace(0.0, 2 * np.pi, cols, endpoint=False)
        rings = path[:, None] + r[:, None, None] * (np.cos(a)[None, :, None] * side[:, None]
                                                    + np.sin(a)[None, :, None] * nrm[:, None] * 0.82)
        cu = _lane_u(np.abs(np.linspace(0.0, 2.0, cols + 1) % 2.0 - 1.0), 2)     # two strands round the plait
        p = M.loft("braid", mat, rings, closed=True, cap1=True, us=cu, vs=np.zeros(n + 1))
        C = cols + 1
        v = 1.0 - np.clip((lk.d0 + d / S) / UV_LENGTH, 0.0, 0.999)
        p.uv[: (n + 1) * C, 1] = np.repeat(v, C)
        p.uv[(n + 1) * C:, 1] = v[-1]
        ol = np.repeat(np.where(r > lk.width * 0.1, 0.55, 0.25), C)
        p.outline = np.concatenate([ol, np.full(len(p.v) - len(ol), 0.3)])
        p.rounded(path.mean(axis=0), 0.0)
        p._tau = np.concatenate([np.repeat(arc, C), np.full(len(p.v) - (n + 1) * C, arc[-1])])
        return p

    def _tie_part(self, mat, pos, d, r):
        """Hair tie: a small torus round a tail / plait / bun base."""
        d = _unit(np.asarray(d, np.float64))
        a = _unit(np.cross(d, (0.0, 0.0, 1.0)) if abs(d[2]) < 0.95 else np.cross(d, (1.0, 0.0, 0.0)))
        b = np.cross(d, a)
        tr = max(0.0045 * self.k, r * 0.34)
        big = np.linspace(0.0, 2 * np.pi, 15)
        small = np.linspace(0.0, 2 * np.pi, 7, endpoint=False)
        rings = []
        for t in big:
            out = a * np.cos(t) + b * np.sin(t)
            rings.append(pos[None] + out[None] * (r + tr * np.cos(small)[:, None]) + d[None] * tr * np.sin(small)[:, None])
        p = M.loft("hair_tie", mat, np.array(rings), closed=True, outline=0.5)
        p.uv[:] = (0.5, 0.5)
        return p.rounded(pos, 0.0)

    def _lock_parts(self, lk, mat):
        """A lock as geometry: its main blade and the strands that peel off it towards the tip."""
        if getattr(lk, "shard", None):
            from . import shards
            return shards.parts(self, lk, mat)
        if lk.braid:
            return [self._braid_part(lk, mat)]
        rng = np.random.default_rng(int(abs(lk.sector) * 1e4) + int(lk.arc[-1] * 1e5) % 9973)
        lk.lane = int(rng.integers(0, LANES))
        out = [self._blade(lk, mat, lk.lane)]
        n = lk.splits if lk.splits else 1 if lk.kind == "fringe" else (2 if lk.width > 0.036 * self.k and lk.kind != "strand" else 0)
        if not self.splits or lk.blunt > 0.5:
            n = 0
        side0 = rng.choice([-1.0, 1.0])
        for i in range(n):
            sd = side0 if i % 2 == 0 else -side0
            out.append(self._blade(lk, mat, int(rng.integers(0, LANES)), strand=dict(
                side=sd, start=rng.uniform(0.24, 0.42), reach=rng.uniform(0.80, 0.93) if i % 2 else rng.uniform(0.90, 1.0),
                width=rng.uniform(0.40, 0.55), off=rng.uniform(0.24, 0.32), fan=rng.uniform(0.10, 0.30),
                lift=rng.uniform(0.10, 0.32))))
        return out

    def _blade(self, lk, mat, lane, strand=None):
        """One blade-shaped ribbon along a lock's path: slim at the root, widest in the middle, a long taper to a
        sharp point; its cross-section is a shallow lens that wraps round the head. strand: a thinner blade that
        leaves the main one at `start` on one side and fans outwards from it."""
        S = self.k
        L = max(lk.arc[-1], 1e-6)
        # even resampling along a slightly relaxed path (the comb's scalp / free parts meet in a kink)
        # samples: close over the skull, where the outline would show corners, wider down the hanging length
        step = (0.011 if self.res > 1 else 0.014) * S
        near = min(L, 0.17 * S)
        n = max(12, int(round(near / step + (L - near) / (3.4 * step))))
        t0, t1 = (0.0, 1.0) if strand is None else (strand["start"], strand["reach"])
        q = np.linspace(0.0, 1.0, 65)
        cost = np.where(q * L < near, 1.0, 1.0 / 3.4)
        cost = np.concatenate([[0.0], np.cumsum(cost[1:])])
        even = np.interp(np.linspace(0.0, cost[-1], 257), cost, q)           # equal cost per sample
        t = np.interp(np.linspace(np.interp(t0, q, cost), np.interp(t1, q, cost), n if strand is None else max(8, int(n * (t1 - t0)))),
                      np.linspace(0.0, cost[-1], 257), even)
        P, N = lk.p.copy(), lk.n.copy()
        for _ in range(3):
            P[1:-1] = 0.25 * P[:-2] + 0.5 * P[1:-1] + 0.25 * P[2:]
            N[1:-1] = 0.25 * N[:-2] + 0.5 * N[1:-1] + 0.25 * N[2:]
        arc = np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(P, axis=0), axis=1))])
        arc *= L / max(arc[-1], 1e-9)
        a = t * L
        from scipy.interpolate import CubicSpline
        ok = np.concatenate([[True], np.diff(arc) > 1e-7])
        path = CubicSpline(arc[ok], P[ok])(a)
        nrm = _unit(np.stack([np.interp(a, arc, N[:, c]) for c in range(3)], axis=1))
        tan = _unit(np.gradient(path, axis=0))
        side = _unit(np.cross(tan, nrm))
        nrm = _unit(np.cross(side, tan))
        K = len(path)
        tau = (t - t0) / (t1 - t0)
        W = lk.width * (1.0 if strand is None else strand["width"])
        if strand is None:
            taper = np.clip((1.0 - tau) / (0.62 * (1.0 - 0.72 * lk.blunt)), 0.0, 1.0)
            root = 0.60 + 0.40 * M.smooth(tau / 0.30)
            w = W * root * (1.0 - (1.0 - taper) ** 1.7)
        else:
            w = W * np.sin(np.pi * np.clip(tau, 0.0, 1.0) ** 0.80) ** 0.85
            w = np.maximum(w, W * 0.02)
            off = lk.width * strand["off"] * (0.55 + 0.45 * tau) * strand["side"]
            fan = strand["fan"] * lk.width * strand["side"] * tau ** 2 * 1.6
            path = path + side * (off + fan)[:, None] + nrm * (lk.width * 0.11 * strand["lift"] * np.sin(np.pi * np.minimum(tau * 1.2, 1.0)))[:, None]
        w[-1] = W * 0.012
        w = np.maximum(w, W * 0.012)
        th = np.minimum(w * lk.thick * 0.85, 0.0085 * S) * (0.45 + 0.55 * M.smooth(tau / 0.25))
        m, mu = (7, 3) if self.res > 1 and strand is None else (5, 2)
        x = np.linspace(-1.0, 1.0, m)
        xu = np.linspace(0.96, -0.96, mu)                             # the underside is flat: a few columns do
        us = np.concatenate([x, xu])
        # a soft ridge a little off centre instead of a round lens: the light breaks along the lock
        top = (1.0 - np.abs(x) ** 2.2) * (1.0 + 0.10 * np.cos(3.0 * np.pi * (x - 0.12)))
        bulge = np.concatenate([top, -0.30 * (1.0 - xu * xu)])
        cu = np.concatenate([_lane_u((x + 1.0) * 0.5, lane), np.linspace(0.99, 0.83, mu), [0.83]])
        half = us[None, :] * w[:, None] * 0.5
        # wrap round the head: the edges follow the curvature (radius ~ the skull's) while the lock lies on it
        depth = half ** 2 / (2.0 * 0.095 * S)
        rings = path[:, None] + side[:, None] * half[..., None] + nrm[:, None] * (bulge[None, :] * th[:, None] - depth)[..., None]
        dist = lk.d0 + a / S
        f = lk.free_from
        if lk.kind == "short" and 0 < f < len(lk.arc):
            d_free = lk.d0 + lk.arc[f - 1] / S
            if d_free < BAND_END:
                # a spike leaving the scalp above the painted highlight band: the band belongs to the head's
                # silhouette, not to the middle of a free spike - its free part starts below the band
                dist = np.where(a >= lk.arc[f], dist + BAND_END - d_free, dist)
        v = 1.0 - np.clip(dist / UV_LENGTH, 0.0, 0.999)
        p = M.loft("lock", mat, rings, closed=True, cap1=True, us=cu, vs=np.zeros(K))
        C = rings.shape[1] + 1
        p.uv[: K * C, 1] = np.repeat(v, C)
        p.uv[K * C:, 1] = v[-1]
        thin = np.clip(w / (0.030 * S), 0.0, 1.0)
        ol = np.repeat((0.22 + 0.55 * thin) * (0.35 + 0.65 * M.smooth(tau / 0.25)), C)
        p.outline = np.concatenate([ol, np.full(len(p.v) - len(ol), 0.10)])
        below = np.clip((self.C[2] - 0.10 * S - p.v[:, 2]) / (0.25 * S), 0.0, 1.0)
        p.rounded(self.C + (0, 0.012 * S, 0), 0.62 * (1.0 - below) + 0.12 * below)
        p._tau = np.concatenate([np.repeat(a, C), np.full(len(p.v) - K * C, a[-1])])
        return p

    def _weights_like(self, part, pos, donors):
        """Skin an accessory like the nearest vertex of the lock parts it sits on."""
        best, src = None, None
        for q in donors:
            dist = np.linalg.norm(q.v - pos, axis=1)
            i = int(np.argmin(dist))
            if best is None or dist[i] < best:
                best, src = dist[i], (q, i)
        if src is None or best > 0.03 * self.k:
            return part.rigid("head")
        q, i = src
        part.w = {b: np.full(len(part.v), float(a[i])) for b, a in q.w.items() if a[i] > 1e-4}
        return part

    def build(self, mat, key, cap=True, cap_line=(0.27, 0.50, 0.74), min_chain=0.085, tie_mat=None):
        """-> (parts, bones): hair mesh parts and the spring bones [(name, parent, head, tail)].
        tie_mat: material of the hair ties at tail / plait / bun bases (None: no ties)."""
        parts = [self.cap(mat, cap_line)] if cap else []
        parts += self.extra
        chains = self._chains(key, min_chain)
        bones = [b for ch in chains for b in ch["bones"]]
        lock_parts = []
        for lk, p in [(lk, p) for lk in self.locks for p in self._lock_parts(lk, mat)]:
            p._accent = lk.accent
            lock_parts.append(p)
            p.rigid("head")
            ch = self._chain_for(lk, chains)
            if ch is not None:
                f0 = lk.arc[lk.free_from - 1]
                x = np.clip((p._tau - f0) / max(lk.free_len, 1e-6), 0.0, 1.0)      # 0 at the head .. 1 at the tip
                nb = len(ch["bones"])
                pos = x * nb * ch["reach"]
                rigid = 1.0 - M.smooth(x / 0.12)
                p.w = {"head": rigid}
                for j, (name, _, _, _) in enumerate(ch["bones"]):
                    k = np.clip(1.0 - np.abs(pos - (j + 0.5)), 0.0, 1.0)
                    if j == nb - 1:
                        k = np.maximum(k, (pos > j + 0.5).astype(float))
                    if j == 0:
                        k = np.maximum(k, (pos < 0.5).astype(float))
                    p.w[name] = k * (1.0 - rigid)
                tot = sum(p.w.values())
                p.w = {b: a / np.maximum(tot, 1e-9) for b, a in p.w.items()}
            parts.append(p)
        if self.split:
            for p in parts:
                p.uv[:, 0] = np.clip(p.uv[:, 0], 0.0, 1.0) * 0.484 + (0.508 if getattr(p, "_accent", False) else 0.008)
        if tie_mat:
            for pos, d, r in self.ties:
                parts.append(self._weights_like(self._tie_part(tie_mat, np.asarray(pos), d, r), np.asarray(pos),
                                                lock_parts))
        return parts, bones

    def _chains(self, key, min_chain):
        """Group the free locks into azimuth sectors; one bone chain per sector along the mean path."""
        groups = {}
        for lk in self.locks:
            if lk.free_len < (0.045 if lk.kind == "blade" else min_chain) * self.k or lk.kind == "fringe":
                continue
            blade = lk.kind == "blade"          # points up, out or down (tier): never one chain for a spike and a flick
            long_ = lk.free_len >= LONG * self.k and not blade
            width = 0.55 if long_ else 1.05 if blade else 0.70
            sec = int(np.floor(((lk.sector % (2 * np.pi)) + width / 2) / width))
            groups.setdefault((long_, sec, getattr(lk, "tier", 0) + (10 if blade else 0)), []).append(lk)
        chains = []
        for (long_, _, _), locks in sorted(groups.items(), key=lambda kv: (not kv[0][0],) + kv[0][1:]):
            joints = 5 if long_ else 3
            ln = float(np.mean([lk.free_len for lk in locks]))
            samples = []
            for lk in locks:
                f0 = lk.arc[lk.free_from - 1]
                d = f0 + np.linspace(0.0, 1.0, joints + 1) * min(lk.free_len, ln)
                samples.append(np.stack([np.interp(d, lk.arc, lk.p[:, c]) for c in range(3)], axis=1))
            J = np.mean(samples, axis=0)
            kind = "Long" if long_ else "Short"
            nn = sum(1 for c in chains if c["kind"] == kind)
            bones, parent = [], "head"
            for j in range(joints):
                name = f"HairJoint_{key}_{kind}{nn:02d}_{j}"
                bones.append((name, parent, tuple(J[j]), tuple(J[j + 1])))
                parent = name
            chains.append(dict(kind=kind, locks=locks, bones=bones, reach=1.0))
        return chains

    @staticmethod
    def _chain_for(lk, chains):
        for ch in chains:
            if any(l is lk for l in ch["locks"]):
                return ch
        return None


# --------------------------------------------------------------------------- styles
def style(hair, spec, mat=None):
    """Comb a style spec (dict of sections, see the module docstring) into `hair`. mat: the hair material
    (needed for buns, which are built as parts straight away)."""
    if spec.get("sculpt"):
        from . import sculpts
        sculpts.comb(hair, spec["sculpt"], **(spec.get("sculpt_args") or {}))
    if spec.get("fringe"):
        hair.fringe(**spec["fringe"])
    if spec.get("sides"):
        hair.sides(**spec["sides"])
    if spec.get("spikes"):
        hair.spikes(**spec["spikes"])
    if spec.get("back"):
        hair.back(**spec["back"])
    ties = []
    for t in spec.get("tails", ()):
        ties.append(hair.tail(**t)[0])
    for t in spec.get("braids", ()):
        ties.append(hair.braid(**t)[0])
    for t in spec.get("buns", ()):
        ties.append(hair.bun(mat, **t))
    ah = spec.get("ahoge")
    if ah:
        hair.ahoge(**(ah if isinstance(ah, dict) else dict(free=ah)))
    return ties
