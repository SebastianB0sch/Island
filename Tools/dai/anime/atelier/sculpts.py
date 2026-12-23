"""
The sculpted heads of hair, lock by lock (shards.py: how a shard is written).

Every sculpt starts from the outline it should have against the sky and is then filled inwards: an under layer in the
shade tone that closes the head, the big outline shards, and last the fringe with its long points. Points are
(azimuth, elevation, r, width); az +: the character's left; el 90 crown, 0 above the brows, -17 the eyes, -55 the chin.
"""

from . import shards as X


def _both(hr, pts, jitter=0.0, **kw):
    """A shard and its mirror image. jitter: how much shorter (< 0) or longer the right one is."""
    X.add(hr, pts, **kw)
    out = []
    for p in pts:
        if p[0] == "drop":
            out.append(("drop", -p[1], p[2], p[3] * (1.0 + jitter), p[4]))
        else:
            out.append((-p[0], p[1], 1.0 + (p[2] - 1.0) * (1.0 + jitter), p[3]))
    if "sector" in kw:
        kw = dict(kw, sector=-kw["sector"])
    if "twist" in kw:
        kw = dict(kw, twist=-kw["twist"])
    X.add(hr, out, **kw)


def shell(hr, volume=1.12, to=-28.0, front=40.0, n=13, width=0.062, start=52.0):
    """The under layer: broad dark shards combed close from the crown round the sides and the back, so no gap between
    the outline shards ever shows scalp."""
    for i in range(n):
        az = start + (360.0 - 2.0 * start) * i / (n - 1)
        a = az if az <= 180.0 else az - 360.0
        low = to if abs(a) > 88 else 2.0 + (to - 2.0) * max(0.0, abs(a) - 66.0) / 22.0      # clear of the cheeks and ears
        X.add(hr, [(a * 0.7, 80, volume, 0.030), (a, 45, volume + 0.03, width), (a, 0.75 * low + 12, volume + 0.02, width), (a, low, volume - 0.04, width * 0.55),
                   (a, low - 14, volume - 0.06, 0.0)], under=True, thick=0.22)
    for a in (-36.0, -12.0, 12.0, 36.0):
        X.add(hr, [(a * 0.8, 82, volume, 0.030), (a, 62, volume + 0.03, width), (a, front, volume, width * 0.7), (a, front - 14, volume - 0.03, 0.0)],
              under=True, thick=0.22)


def tie(hr, az, el, r, radius, towards=(0.0, 1.0, 0.0)):
    """A hair tie at a point (needs the look's `tie` colour)."""
    c, rad = X.frame(hr.head)
    d = X.direction(az, el)
    hr.ties.append((c + d * rad(d[None])[0] * r, towards, radius * hr.k))


# --------------------------------------------------------------------------- building blocks
def bangs(hr, kind="points", s=1.0, long=0.0, w=1.0, lift=1.32, **kw):
    """The fringe. points: a long one between the eyes, shorter ones over the lids, longer ones beside them; swept: broad
    blades crossing the forehead towards side s; part: parted in the middle, falling to both temples; peak: off the
    forehead. long: degrees the points reach further down."""
    k = dict(dict(thick=0.42), **kw)
    if kind == "points":
        X.add(hr, [(180, 74, lift - 0.10, 0.030), (3 * s, 78, lift + 0.02, 0.046 * w), (3 * s, 54, lift + 0.02, 0.056 * w), (1 * s, 22, lift - 0.01, 0.050 * w), (-2 * s, -14 - long, 1.24, 0.0)], **k)
        _both(hr, [(180 - 15, 74, lift - 0.10, 0.030), (15, 78, lift + 0.02, 0.046 * w), (19, 54, lift + 0.01, 0.058 * w), (23, 24, lift, 0.052 * w), (29, -1 - 0.4 * long, 1.27, 0.0)], jitter=0.08 * s, forks=1, **k)
        _both(hr, [(180 - 30, 74, lift - 0.10, 0.030), (30, 78, lift + 0.02, 0.046 * w), (37, 50, lift + 0.03, 0.060 * w), (45, 16, lift + 0.04, 0.054 * w), (52, -20 - long, 1.38, 0.0)], jitter=-0.05 * s, **k)
        X.add(hr, [(180, 74, lift - 0.10, 0.020), (-8 * s, 78, lift + 0.02, 0.046 * w), (-11 * s, 52, lift + 0.03, 0.030), (-13 * s, 26, lift + 0.03, 0.026), (-19 * s, -3, 1.30, 0.0)], **k)
    elif kind == "swept":
        for a0, a1, el, r, wd in ((-30, -50, -12, 1.34, 0.060), (-22, -28, 2, 1.32, 0.070), (-14, 0, -11, 1.30, 0.078), (-4, 24, 1, 1.33, 0.080),
                                  (8, 50, -16, 1.42, 0.078)):
            X.add(hr, [(180 - a0 * s, 74, lift - 0.10, 0.034), (a0 * 0.8 * s, 80, lift + 0.03, 0.050 * w), (a0 * s, 56, lift + 0.05, wd * w), ((a0 * 0.45 + a1 * 0.55) * s, 26, lift + 0.05, wd * 0.88 * w),
                       (a1 * s, el - long, r, 0.0)], forks=1, fan=0.28, **k)
    elif kind == "part":
        _both(hr, [(180 - 4, 74, lift - 0.10, 0.030), (4, 78, lift + 0.02, 0.046 * w), (13, 58, lift + 0.06, 0.066 * w), (30, 24, lift + 0.05, 0.062 * w), (46, -15 - long, 1.36, 0.0)], jitter=0.05 * s, forks=1, **k)
        _both(hr, [(180 - 20, 74, lift - 0.10, 0.030), (20, 78, lift + 0.02, 0.046 * w), (34, 54, lift + 0.08, 0.062 * w), (52, 16, lift + 0.12, 0.060 * w), (62, -34 - long, 1.46, 0.0)], jitter=-0.05 * s, forks=1, **k)
        X.add(hr, [(180, 74, lift - 0.10, 0.022), (3 * s, 78, lift + 0.02, 0.046 * w), (5 * s, 54, lift + 0.07, 0.034), (9 * s, 28, lift + 0.05, 0.030), (13 * s, -2, 1.30, 0.0)], **k)
    elif kind == "peak":
        # swept back: rooted at the hairline, up and over
        for az, r0, r1, wd in ((0, 1.10, 1.50, 0.064), (-22, 1.10, 1.46, 0.062), (22, 1.10, 1.46, 0.062), (-46, 1.10, 1.40, 0.060), (46, 1.10, 1.40, 0.060)):
            X.add(hr, [(az, 26 + 0.12 * abs(az), r0, 0.022), (az, 46, r1 - 0.16, wd * w), (az * 1.2, 72, r1, wd * w), (180 - az * 1.6, 60, r1 + 0.12, 0.0)],
                  forks=1, **k)


def frame_locks(hr, el=-45, r=1.42, w=0.052, jitter=0.0, inward=0.0, drops=(), n=2, **kw):
    """Long points in front of the ears."""
    tip = [(64 - inward, el, r, 0.0)] if not drops else [(64 - inward, el, r, w * 0.9)] + [("drop",) + tuple(d) for d in drops]
    _both(hr, [(44, 80, 1.24, 0.030), (56, 50, 1.36, w), (64, 8, 1.36, w)] + tip, jitter=jitter, thick=0.42, sector=64, **kw)
    if n > 1:
        _both(hr, [(58, 80, 1.24, 0.030), (72, 48, 1.36, w), (80, 6, 1.36, w), (80, el + 9, r + 0.06, 0.0)], jitter=-jitter, thick=0.42, forks=1, **kw)


def crown_mass(hr, r=1.30, el=16.0, w=0.074, n=9, start=58.0, tip=1.36, forks=1, **kw):
    """The top layer over the sides and the back: broad locks from the crown, ending in points at elevation el."""
    for i in range(n):
        az = start + (360.0 - 2 * start) * i / (n - 1)
        a = az if az <= 180.0 else az - 360.0
        e = el + (5.0 if i % 2 else -5.0)
        X.add(hr, [(a * 0.8, 83, r - 0.06, 0.032), (a, 58, r + 0.04, w), (a, 34, r + 0.05, w * 0.92), (a, e, tip, 0.0)], forks=forks, thick=0.42, **kw)


def flicks(hr, rows, thick=0.46, jitter=0.0, forks=1, back=True):
    """Points that leave the head sideways: rows of (azimuth, elevation where the lock leaves the head, elevation of the
    tip, r of the tip, width)."""
    for az, eb, el, r, w in rows:
        r = 1.36 + 1.55 * (r - 1.36)
        if az > 112 and el < -10:                                # behind the head the tips point down, or one looks at them end-on
            el -= 15.0
        pts = [(az * 0.85, 80, 1.24, 0.030), (az, 46, 1.38, w), (az, eb + 14, 1.40, w), (az, 0.62 * eb + 0.38 * el, 1.40 + 0.30 * (r - 1.36), w * 0.84), (az, el, r, 0.0)]
        if az >= 179:
            X.add(hr, pts, thick=thick, forks=forks, fork_from=0.55)
        else:
            # beside the face a flick turns its flat side to the viewer, or it would show as a thin needle
            _both(hr, pts, thick=thick, jitter=jitter, forks=forks, fork_from=0.5, front=0.6 if 75 <= az <= 112 and el > -36 else 0.0)


def curtain(hr, length=0.40, start=84.0, n=9, w=0.070, flare=0.0, r=1.24, taper=0.06, blunt=0.0, spring=True, swing=0.0):
    """Long hair down the back and behind the shoulders: `length` metres below the nape."""
    import math
    for layer in range(2):
        m = n - layer
        for i in range(m):
            az = start + layer * 7 + (360.0 - 2 * (start + layer * 7)) * i / (m - 1)
            a = az if az <= 180.0 else az - 360.0
            u = abs(180.0 - az) / (180.0 - start)                   # 0 middle of the back .. 1 beside the neck
            ln = length * (1.0 + taper * (1.0 - u)) * (1.0 - 0.14 * layer) * (1.0 + 0.05 * math.sin(i * 2.4))
            sx, sy = math.sin(math.radians(a)), -math.cos(math.radians(a))
            fx, fy = flare * sx + 0.02 * swing, 0.35 * flare * sy
            wave = 0.030 * ln / 0.40 * math.sin(i * 2.1 + 1.3 * layer)          # each lock sways its own way, no comb of parallel sheets
            X.add(hr, [(a * 0.8, 82, 1.22, 0.034), (a, 48, r + 0.10 - 0.05 * layer, w), (a, 6, r + 0.08 - 0.05 * layer, w), (a, -30, r + 0.04 - 0.05 * layer, w),
                       ("drop", 0.10 * fx + wave, 0.10 * fy, -0.30 * ln, w), ("drop", 0.30 * fx - 1.7 * wave, 0.30 * fy, -0.36 * ln, w * (0.80 + 0.1 * blunt)),
                       ("drop", 0.55 * fx + 1.2 * wave, 0.55 * fy, -0.34 * ln, 0.0)], spring=spring, under=layer == 1, forks=3 if layer == 0 else 2, fan=0.30,
                  fork_from=0.40, thick=0.28, sector=az, angular=0.25, lay="back")


def tail(hr, az=180, el=18, length=0.42, w=0.060, n=6, out=0.09, side=0.0, spread=0.022, flick=0.05, ring=0.017):
    """A tail of heavy pointed locks from a tie."""
    import math
    tie(hr, az, el, 1.24, ring, (side, 1.0, 0.1))
    for i in range(n):
        t = 2 * math.pi * i / n
        ox, oz = math.cos(t) * spread, math.sin(t) * spread
        ln = length * (1.0 - 0.12 * (i % 3))
        X.add(hr, [(az, el, 1.08, w * 0.4), (az, el + 2, 1.27, w * 0.55),
                   ("drop", ox + side * out, out * 0.8, 0.012 + oz, w), ("drop", ox * 1.2 + side * out, out * 0.35, -0.30 * ln, w * 1.1),
                   ("drop", ox * 0.8, 0.0, -0.40 * ln, w * 0.9), ("drop", ox * 1.6 + side * flick, flick * 0.5, -0.24 * ln, 0.0)],
              spring=True, forks=1, thick=0.42, sector=az, angular=0.25, wrap=0.0, normal=(ox * 3 + 0.001, 0.4, oz * 3 + 0.8))


def pulled(hr, az=180.0, el=18.0, start=54.0, n=11, r=1.17, w=0.060):
    """Hair combed from the hairline to a tie."""
    for i in range(n):
        a0 = start + (360.0 - 2 * start) * i / (n - 1)
        a = a0 if a0 <= 180.0 else a0 - 360.0
        e0 = 20.0 - 58.0 * min(1.0, (abs(a) - start) / 60.0)
        X.add(hr, [(a, e0, r - 0.09, w * 0.5), (a * 0.7 + (180 if a > 0 else -180) * 0.3, 0.45 * e0 + 0.55 * el + 14, r + 0.05, w), (az if a >= 0 or az != 180 else -180, el, r + 0.03, w * 0.4)], thick=0.26)


# --------------------------------------------------------------------------- the named heads
def jelly(hr):
    """Syrus: a puffy triangle - a narrow crown from which everything fans out in straight slopes to wide points at jaw
    height."""
    shell(hr, volume=1.14, to=-24.0)
    # behind the face: the inside of the triangle, in the shade tone
    for az, el, r in ((98, -33, 2.35), (118, -36, 2.30), (140, -38, 2.15), (162, -40, 2.0), (180, -41, 1.95)):
        pts = [(az, 50, 1.16, 0.07), (az, 5, 1.38, 0.095), (az, -16, 1.68, 0.085), (az, el, r, 0.0)]
        (X.add if az == 180 else _both)(hr, pts, under=True, thick=0.3)
    # the base of the triangle: the widest points, level with the jaw
    for az, el, r, w in ((68, -28, 2.50, 0.080), (92, -26, 2.95, 0.088), (118, -28, 2.75, 0.088), (148, -31, 2.45, 0.088)):
        _both(hr, [(az * 0.8, 85, 1.30, 0.030), (az, 56, 1.25, w * 0.85), (az, 20, 1.44, w), (az, -3, 1.76, w * 0.86), (az, el, r, 0.0)],
              jitter=-0.05, forks=2, fan=0.50, thick=0.46)
    X.add(hr, [(180, 82, 1.28, 0.03), (180, 52, 1.28, 0.08), (180, 8, 1.55, 0.09), (180, -34, 2.35, 0.0)], forks=2, fan=0.5, thick=0.46)
    # the slopes: shorter points breaking the edge
    for az, el, r, w in ((80, -8, 2.40, 0.072), (106, -8, 2.40, 0.076), (134, -10, 2.25, 0.076), (163, -12, 2.1, 0.076)):
        _both(hr, [(az * 0.8, 86, 1.34, 0.028), (az, 62, 1.32, w * 0.9), (az, 30, 1.50, w), (az, 8, 1.84, w * 0.7), (az, el, r, 0.0)], jitter=0.05, forks=1, thick=0.46)
    for az, el, r, w in ((84, 16, 1.98, 0.058), (124, 14, 1.92, 0.062)):
        _both(hr, [(az * 0.8, 86, 1.38, 0.026), (az, 68, 1.38, w), (az, 42, 1.52, w * 0.9), (az, el, r, 0.0)], jitter=-0.10, thick=0.46)
    # in front of the ears: long points that frame the face
    _both(hr, [(34, 83, 1.32, 0.030), (48, 54, 1.32, 0.074), (60, 12, 1.48, 0.074), (67, -36, 2.05, 0.0)], forks=1, fan=0.4, thick=0.45)
    # fringe: a long middle point and shorter ones to either side
    X.add(hr, [(2, 85, 1.33, 0.028), (2, 54, 1.32, 0.056), (1, 20, 1.31, 0.048), (-1, -13, 1.24, 0.0)], thick=0.42)
    _both(hr, [(14, 85, 1.32, 0.030), (18, 54, 1.32, 0.060), (23, 22, 1.33, 0.052), (30, -3, 1.29, 0.0)], jitter=0.10, thick=0.42)
    _both(hr, [(28, 84, 1.32, 0.030), (36, 50, 1.34, 0.062), (43, 16, 1.39, 0.054), (50, -20, 1.44, 0.0)], jitter=-0.05, thick=0.42)
    # the sprout
    X.add(hr, [(0, 86, 1.28, 0.020), (40, 84, 1.52, 0.024), (80, 68, 1.80, 0.0)], thick=0.5)
    X.add(hr, [(0, 86, 1.28, 0.018), (-60, 84, 1.46, 0.020), (-90, 70, 1.66, 0.0)], thick=0.5)


def kuri(hr):
    """Jaden: a rounded chestnut cap of a second colour over a thick mane that hugs the cheeks and kicks out at the back."""
    shell(hr, volume=1.14, to=-34.0)
    flicks(hr, [(84, -26, -33, 2.08, 0.088), (98, -16, -16, 2.22, 0.090), (128, -26, -34, 1.96, 0.088), (150, -16, -18, 2.02, 0.088), (164, -34, -44, 1.76, 0.080),
                (180, -26, -32, 1.92, 0.092)], jitter=-0.10)
    flicks(hr, [(100, 0, -2, 2.02, 0.076), (140, 8, 2, 1.86, 0.078)], jitter=0.12)
    # the cheeks: broad blades that stand off the jaw
    _both(hr, [(44, 80, 1.24, 0.034), (54, 50, 1.42, 0.074), (62, 6, 1.50, 0.076), (66, -52, 1.78, 0.0)], jitter=0.06, thick=0.44, sector=64, forks=1, fan=0.42)
    frame_locks(hr, el=-58, r=1.44, w=0.060, jitter=0.05, inward=4)
    crown_mass(hr, r=1.32, el=14, tip=1.46, w=0.080)
    bangs(hr, "points", w=1.08, lift=1.34, long=1.0)
    X.add(hr, [(0, 86, 1.22, 0.020), (30, 86, 1.44, 0.024), (70, 74, 1.62, 0.0)], thick=0.5)


def crow(hr):
    """Chazz: everything thrown to one side - a bent blade hanging over his right temple, huge spikes standing off the back
    of the other."""
    shell(hr, volume=1.12, to=-36.0)
    # the fan of spikes, up and back on his left
    for az, el0, el, r, w in ((84, 58, 62, 2.75, 0.082), (92, 38, 38, 3.10, 0.088), (98, 18, 17, 3.00, 0.086), (102, 0, -3, 2.65, 0.080), (108, -18, -22, 2.30, 0.074)):
        X.add(hr, [(az * 0.8, el0 + 16, 1.08, 0.052), (az, el0 + 3, 1.40, w), (az + 1, 0.6 * el0 + 0.4 * el, 1.85, w * 0.86), (az + 3, el, r, 0.0)], thick=0.42, forks=1, fan=0.40,
              fork_from=0.5, angular=0.7, front=0.45)
    for az, el0, el, r, w in ((132, 48, 52, 2.55, 0.084), (142, 16, 14, 2.60, 0.086), (144, -12, -16, 2.30, 0.082), (172, 34, 36, 2.40, 0.088), (176, -2, -6, 2.35, 0.088), (178, -30, -38, 1.95, 0.080),
                              (208, 14, 12, 2.25, 0.086), (212, -20, -28, 2.05, 0.080), (200, 58, 66, 2.25, 0.080)):
        a = az if az <= 180 else az - 360
        X.add(hr, [(a, el0 + 20, 1.10, 0.052), (a, el0 + 3, 1.36, w), (a, 0.6 * el0 + 0.4 * el, 1.66, w * 0.86), (a, el, r, 0.0)], thick=0.42, forks=1, fan=0.4, fork_from=0.5, angular=0.65)
    # his right side: two broad blades with a hard bend, longer than the jaw
    X.add(hr, [(-20, 78, 1.24, 0.040), (-46, 56, 1.50, 0.090), (-66, 26, 1.70, 0.092), (-70, -10, 1.72, 0.076), (-64, -46, 1.78, 0.0)], thick=0.42, forks=1, fork_from=0.62, angular=0.75)
    X.add(hr, [(-40, 76, 1.24, 0.040), (-70, 48, 1.52, 0.088), (-88, 14, 1.66, 0.086), (-92, -14, 1.64, 0.068), (-90, -44, 1.66, 0.0)], thick=0.42, forks=1, angular=0.7)
    X.add(hr, [(-70, 74, 1.22, 0.040), (-104, 44, 1.46, 0.084), (-118, 6, 1.54, 0.080), (-118, -36, 1.66, 0.0)], thick=0.42, forks=1, angular=0.6)
    # the fringe crosses from the left parting
    X.add(hr, [(24, 74, 1.22, 0.036), (6, 56, 1.44, 0.086), (-14, 28, 1.44, 0.080), (-28, 4, 1.35, 0.040), (-34, -7, 1.32, 0.0)], thick=0.42, angular=0.7)
    X.add(hr, [(32, 72, 1.20, 0.036), (22, 52, 1.40, 0.076), (8, 24, 1.38, 0.066), (-3, -17, 1.26, 0.0)], thick=0.42, angular=0.6)
    X.add(hr, [(40, 72, 1.18, 0.036), (40, 48, 1.34, 0.062), (34, 24, 1.32, 0.052), (28, -1, 1.27, 0.0)], thick=0.42, angular=0.6)
    X.add(hr, [(8, 78, 1.24, 0.036), (-22, 58, 1.50, 0.086), (-44, 26, 1.54, 0.080), (-48, -22, 1.50, 0.0)], thick=0.42, forks=1, angular=0.7)
    X.add(hr, [(52, 72, 1.16, 0.036), (62, 44, 1.28, 0.060), (72, 10, 1.24, 0.050), (74, -26, 1.24, 0.0)], thick=0.36)
    X.add(hr, [(20, 80, 1.20, 0.040), (70, 66, 1.42, 0.080), (100, 48, 1.62, 0.066), (112, 40, 2.0, 0.0)], thick=0.42, angular=0.6)


def kaiser(hr):
    """Zane: long, severe and symmetrical - folded over at the temples, an M over the brow, blades to the collar bones."""
    shell(hr, volume=1.14, to=-40.0)
    curtain(hr, length=0.17, start=92, n=8, w=0.078, flare=0.10, taper=0.2)
    flicks(hr, [(102, -30, -40, 1.74, 0.074), (126, -34, -44, 1.76, 0.078)], jitter=-0.05)
    # the folds: out from the parting, a hard corner at the temple, then straight down
    _both(hr, [(10, 82, 1.30, 0.040), (42, 58, 1.38, 0.074), (64, 32, 1.45, 0.078), (68, 0, 1.38, 0.068), (62, -48, 1.52, 0.050), ("drop", 0.004, 0.0, -0.085, 0.0)],
          thick=0.42, angular=0.8, jitter=0.03, sector=68)
    _both(hr, [(24, 82, 1.28, 0.040), (72, 56, 1.35, 0.076), (90, 24, 1.42, 0.078), (92, -12, 1.38, 0.068), (84, -48, 1.56, 0.0)], thick=0.42, angular=0.75, forks=1)
    crown_mass(hr, r=1.32, el=6, start=106, n=6, tip=1.52, w=0.088)
    # the M: two bent locks from the middle, short points between them
    _both(hr, [(4, 80, 1.32, 0.034), (12, 58, 1.44, 0.058), (25, 32, 1.42, 0.060), (36, -4, 1.32, 0.0)], thick=0.42, forks=1, angular=0.7)
    _both(hr, [(12, 80, 1.32, 0.034), (30, 56, 1.50, 0.062), (46, 26, 1.50, 0.062), (50, -28, 1.42, 0.0)], thick=0.42, angular=0.75)
    _both(hr, [(3, 78, 1.28, 0.020), (5, 54, 1.38, 0.030), (7, 34, 1.36, 0.026), (12, 9, 1.29, 0.0)], thick=0.42)


def queen(hr):
    """Alexis: long and straight with a cut-out wing at each cheek and one broad fold across the forehead."""
    shell(hr, volume=1.14, to=-36.0)
    curtain(hr, length=0.44, start=88, n=9, w=0.080, flare=0.08, taper=0.10, blunt=0.6)
    for x in (1, -1):
        X.add(hr, [(150 * x, 40, 1.20, 0.06), (134 * x, -10, 1.36, 0.075), (126 * x, -34, 1.48, 0.07), ("drop", 0.012 * x, 0.02, -0.17, 0.066), ("drop", 0.030 * x, 0.03, -0.12, 0.054),
                   ("drop", 0.070 * x, 0.045, -0.055, 0.0)], spring=True, lay="back", thick=0.36, sector=126 * x, angular=0.4)
    # the wings: broad blades that leave the head at the temple and are cut off level with the jaw
    _both(hr, [(26, 82, 1.28, 0.036), (54, 58, 1.44, 0.080), (72, 24, 1.54, 0.094), (75, -8, 1.62, 0.088), (72, -46, 1.92, 0.0)], thick=0.40, forks=2, fan=0.42, angular=0.7, jitter=-0.04)
    _both(hr, [(40, 82, 1.28, 0.036), (72, 56, 1.44, 0.080), (88, 20, 1.50, 0.092), (92, -12, 1.54, 0.084), (90, -50, 1.82, 0.0)], thick=0.40, forks=1, angular=0.65)
    # long locks in front of the shoulders
    _both(hr, [(48, 78, 1.22, 0.030), (62, 44, 1.34, 0.056), (69, 0, 1.34, 0.054), (66, -44, 1.40, 0.050), ("drop", 0.004, -0.006, -0.07, 0.044), ("drop", 0.010, 0.0, -0.07, 0.0)],
          spring=True, thick=0.36, sector=66, angular=0.35, jitter=0.06)
    crown_mass(hr, r=1.31, el=10, start=104, n=6, tip=1.45, w=0.090)
    X.add(hr, [(-12, 82, 1.30, 0.036), (-16, 56, 1.44, 0.080), (0, 28, 1.43, 0.080), (10, 4, 1.32, 0.038), (15, -9, 1.28, 0.0)], thick=0.42, angular=0.7)
    X.add(hr, [(-2, 82, 1.30, 0.036), (14, 58, 1.46, 0.076), (34, 30, 1.48, 0.074), (49, -20, 1.44, 0.0)], thick=0.42, angular=0.65, forks=1)
    X.add(hr, [(-22, 82, 1.28, 0.036), (-34, 56, 1.44, 0.074), (-44, 24, 1.46, 0.070), (-50, -22, 1.44, 0.0)], thick=0.42, angular=0.6, forks=1)
    X.add(hr, [(-14, 82, 1.28, 0.030), (-26, 54, 1.40, 0.054), (-29, 28, 1.38, 0.048), (-28, 0, 1.30, 0.0)], thick=0.42, angular=0.6)


def raptor(hr):
    """Bastion: swept straight back from a widow's peak into one smooth, high wedge that runs out into points behind the head;
    clean stacked rows over the ears, each with its own point, and angular sideburns."""
    shell(hr, volume=1.10, to=-34.0, front=40.0)
    # the wedge: broad blades that share one surface (they grow out of the hairline and overlap by half) and part only
    # behind the crown; the outer ones close down over the temples, so nothing stands off the sides from the front
    for az, e0, r1, back, el, tr in ((0, 25, 1.40, 180, 44, 2.10), (-17, 39, 1.38, -164, 34, 2.00), (17, 39, 1.38, 164, 34, 2.00),
                                     (-36, 36, 1.31, -148, 22, 1.92), (36, 36, 1.31, 148, 22, 1.92)):
        s_ = -1.0 if az < 0 else 1.0
        mid = 180 if az == 0 else s_ * 118
        X.add(hr, [(az, e0 - 8, 1.00, 0.004), (az, e0 + 4, 1.10, 0.054), (az, e0 + 19, r1 - 0.09, 0.098), (az * 1.3, 74, r1, 0.106),
                   (mid, 70 if az == 0 else 60, r1 + 0.05, 0.100), (back, el + 8, r1 + 0.22, 0.070), (back, el, tr, 0.0)],
              thick=0.30, forks=0, angular=0.35, roots=False, plain=True)
    # the sides: three rows laid like roof tiles, the upper over the lower, every point clear of the next one
    for az, el0, el1, r0, r, w in ((86, -6, -20, 1.12, 1.62, 0.078), (74, 10, -4, 1.16, 1.78, 0.086), (60, 26, 12, 1.20, 1.90, 0.090)):
        _both(hr, [(az - 14, el0 + 4, 1.03, 0.030), (az + 12, el0 + 8, r0, w), (az + 44, el1 + 10, r0 + 0.08, w * 1.05), (az + 74, el1 + 3, r0 + 0.24, w * 0.62), (az + 84, el1, r, 0.0)],
              thick=0.24, forks=0, angular=0.40, roots=False, plain=True)
    # the nape: short points close to the neck
    for az, el, r, w in ((180, -40, 1.34, 0.080), (150, -36, 1.32, 0.074), (-150, -36, 1.32, 0.074)):
        X.add(hr, [(az, 26, 1.22, 0.050), (az, 2, 1.27, w), (az, el + 14, 1.22, w * 0.8), (az, el, r, 0.0)], thick=0.22, forks=1, angular=0.4, roots=False, plain=True)
    # the peak and the sideburns
    X.add(hr, [(0, 58, 1.30, 0.080), (0, 38, 1.18, 0.060), (0, 14, 1.05, 0.0)], thick=0.22, angular=0.7, roots=False, plain=True)
    _both(hr, [(24, 58, 1.29, 0.076), (28, 44, 1.19, 0.066), (33, 24, 1.05, 0.0)], thick=0.22, angular=0.7, roots=False, plain=True)
    _both(hr, [(74, 30, 1.12, 0.050), (77, 0, 1.12, 0.036), (72, -34, 1.12, 0.0)], thick=0.24, angular=0.8, plain=True)


def professor(hr):
    """Crowler: a sleek page-boy cut with turned-out corners and a long tail."""
    shell(hr, volume=1.12, to=-34.0)
    _both(hr, [(12, 82, 1.26, 0.036), (40, 60, 1.40, 0.078), (62, 28, 1.44, 0.084), (70, -14, 1.42, 0.078), (74, -40, 1.62, 0.052), (80, -40, 1.96, 0.0)], thick=0.38, angular=0.55, forks=1)
    _both(hr, [(30, 82, 1.24, 0.036), (72, 58, 1.38, 0.080), (92, 20, 1.42, 0.084), (96, -20, 1.42, 0.076), (100, -42, 1.60, 0.050), (106, -42, 1.90, 0.0)], thick=0.38, angular=0.5, forks=1)
    crown_mass(hr, r=1.30, el=-20, start=112, n=6, tip=1.38, w=0.090)
    bangs(hr, "part", w=1.05, lift=1.32, long=-4)
    tail(hr, el=-16, length=0.52, w=0.052, n=5, out=0.05, flick=0.03, ring=0.016)


def koala(hr):
    """Chumley: thick and round, a heavy tuft standing off over each ear."""
    shell(hr, volume=1.16, to=-34.0)
    for az, el0, el, r, w in ((80, 26, 36, 2.45, 0.092), (92, 10, 14, 2.60, 0.094), (86, -8, -12, 2.40, 0.084), (110, 26, 32, 2.25, 0.084)):
        _both(hr, [(az * 0.75, 66, 1.22, 0.040), (az, el0 + 12, 1.42, w), (az, 0.5 * (el0 + el), 1.76, w * 0.9), (az, el, r, 0.0)], thick=0.5, forks=2, fork_from=0.5, fan=0.5, jitter=-0.05)
    flicks(hr, [(120, -18, -26, 1.62, 0.080), (150, -22, -32, 1.56, 0.080), (180, -24, -34, 1.56, 0.080)])
    crown_mass(hr, r=1.32, el=20, tip=1.42, start=70, w=0.084)
    bangs(hr, "swept", s=-1.0, long=-6, w=1.05, lift=1.33)


def starlet(hr):
    """Jasmine: a layered shoulder cut that turns out twice, with a high tail."""
    shell(hr, volume=1.12, to=-34.0)
    flicks(hr, [(84, -34, -42, 1.98, 0.070), (104, -30, -38, 2.00, 0.076), (130, -34, -44, 1.90, 0.080), (156, -36, -48, 1.80, 0.080), (180, -36, -48, 1.80, 0.080)], jitter=-0.05)
    flicks(hr, [(94, -8, -12, 1.80, 0.066), (120, -10, -15, 1.76, 0.070)], jitter=0.08)
    frame_locks(hr, el=-56, r=1.42, w=0.052, n=1, forks=1)
    crown_mass(hr, r=1.30, el=16, tip=1.42, start=70, w=0.080)
    bangs(hr, "swept", s=1.0, lift=1.33)
    tail(hr, el=48, length=0.30, w=0.054, n=6, out=0.10, flick=0.08)


def lotus(hr):
    """Mindy: long black hair cut in hard steps - level fringe points, cheek blades, a straight curtain."""
    shell(hr, volume=1.13, to=-38.0)
    curtain(hr, length=0.50, start=84, n=10, w=0.080, flare=0.03, taper=0.05, blunt=1.0)
    _both(hr, [(40, 80, 1.26, 0.036), (56, 50, 1.38, 0.064), (64, 8, 1.40, 0.066), (62, -40, 1.42, 0.060), (60, -54, 1.44, 0.0)], thick=0.40, angular=0.7, forks=1, fork_from=0.7)
    _both(hr, [(56, 80, 1.26, 0.036), (76, 48, 1.40, 0.072), (84, 4, 1.42, 0.072), (84, -34, 1.52, 0.054), (86, -46, 1.62, 0.0)], thick=0.40, angular=0.6, forks=1)
    crown_mass(hr, r=1.31, el=4, start=100, n=6, tip=1.44, w=0.088)
    for i, a in enumerate((-46, -31, -16, -1, 14, 29, 44)):
        X.add(hr, [(a * 0.8, 82, 1.27, 0.032), (a, 54, 1.36, 0.058), (a, 20, 1.36, 0.056), (a + (2 if i % 2 else -2), (0, 4, 0, -7, 2, 3, -2)[i], 1.31, 0.0)], thick=0.40, angular=0.6)


def imp(hr):
    """Blair: a short wild bob with two high tufts."""
    shell(hr, volume=1.14, to=-34.0)
    flicks(hr, [(84, -26, -34, 1.76, 0.070), (108, -26, -34, 1.80, 0.076), (136, -28, -38, 1.74, 0.078), (164, -28, -40, 1.66, 0.078)])
    for x in (1, -1):
        tie(hr, 74 * x, 52, 1.28, 0.014, (x * 0.7, 0.2, 0.7))
        for el, r, dz in ((66, 2.10, 6), (46, 2.35, 0), (26, 2.15, -8)):
            X.add(hr, [(74 * x, 52, 1.12, 0.026), (74 * x, 0.6 * 52 + 0.4 * el, 1.62, 0.060), (80 * x, el, r, 0.0)], thick=0.5, forks=1)
    frame_locks(hr, el=-50, r=1.42, w=0.052, n=1, forks=1)
    crown_mass(hr, r=1.30, el=10, tip=1.42, start=70, w=0.080)
    bangs(hr, "points", lift=1.32)


def comet(hr):
    """The hero: wind-blown and one-sided, the crown lifted, a copper under layer, a tail at the nape."""
    shell(hr, volume=1.13, to=-36.0)
    flicks(hr, [(94, -24, -34, 1.86, 0.080), (122, -26, -36, 1.78, 0.080), (150, -28, -40, 1.70, 0.080), (180, -28, -40, 1.74, 0.084)], jitter=0.14)
    # the wind stands on his right: a crest that rises from the parting and runs out to the back of his left side
    for az, el0, el, r, w in ((78, 44, 40, 2.30, 0.092), (88, 24, 19, 2.45, 0.092), (94, 4, -1, 2.30, 0.086)):
        X.add(hr, [(az * 0.5, 80, 1.22, 0.044), (az * 0.85, el0 + 20, 1.44, w), (az, 0.7 * el0 + 0.3 * el + 5, 1.66, w * 0.9), (az + 4, el, r, 0.0)], thick=0.42, forks=1,
              fan=0.42, fork_from=0.5, angular=0.6, front=0.6)
    for az, el0, el, r, w in ((130, 46, 46, 2.05, 0.090), (166, 42, 40, 2.05, 0.092), (-158, 38, 34, 1.95, 0.090), (146, 16, 11, 2.10, 0.090), (-172, 12, 6, 2.00, 0.090)):
        X.add(hr, [(az * 0.8, 74, 1.22, 0.044), (az, el0 + 14, 1.42, w), (az, 0.5 * (el0 + el) + 2, 1.62, w * 0.9), (az, el, r, 0.0)], thick=0.42, forks=1, angular=0.6)
    # his right side is blown flat against the head and ends in two long points
    X.add(hr, [(-40, 80, 1.24, 0.036), (-70, 50, 1.42, 0.084), (-86, 10, 1.44, 0.084), (-88, -40, 1.62, 0.0)], thick=0.42, forks=1, angular=0.6)
    X.add(hr, [(-70, 80, 1.24, 0.036), (-104, 48, 1.42, 0.084), (-114, 8, 1.44, 0.084), (-116, -44, 1.60, 0.0)], thick=0.42, forks=1, angular=0.6)
    for az in (92, 116, 140):
        _both(hr, [(az, 20, 1.14, 0.060), (az, -14, 1.24, 0.066), (az, -44, 1.50, 0.0)], accent=True, thick=0.3, forks=1)
    frame_locks(hr, el=-52, r=1.42, w=0.056, jitter=0.12, n=1, forks=1)
    crown_mass(hr, r=1.33, el=18, tip=1.48, start=66, w=0.082)
    bangs(hr, "swept", s=1.0, lift=1.36, w=1.05)
    X.add(hr, [(-10, 78, 1.26, 0.034), (-4, 56, 1.44, 0.054), (-6, 24, 1.42, 0.050), (-5, -22, 1.28, 0.0)], thick=0.42, angular=0.6)
    tail(hr, el=-34, length=0.24, w=0.040, n=4, out=0.035, flick=0.02, spread=0.012, ring=0.012)


def nova(hr):
    """The heroine: the same hair grown long - swept fringe, wings at the jaw, copper inside, a half-up tail."""
    shell(hr, volume=1.13, to=-36.0)
    curtain(hr, length=0.40, start=86, n=9, w=0.078, flare=0.16, taper=0.14)
    for az in (92, 112, 132):
        _both(hr, [(az, 16, 1.14, 0.060), (az, -30, 1.24, 0.066), ("drop", 0.010, 0.0, -0.10, 0.060), ("drop", 0.030, 0.01, -0.09, 0.0)], accent=True, thick=0.3, spring=True, sector=az)
    flicks(hr, [(82, -20, -28, 1.84, 0.070), (104, -22, -30, 1.86, 0.074)], jitter=0.08)
    _both(hr, [(46, 78, 1.22, 0.030), (60, 44, 1.36, 0.056), (66, 0, 1.36, 0.056), (63, -46, 1.42, 0.048), ("drop", 0.006, -0.004, -0.06, 0.040), ("drop", 0.014, 0.0, -0.06, 0.0)],
          spring=True, thick=0.38, sector=64, jitter=0.10)
    crown_mass(hr, r=1.32, el=12, tip=1.46, start=72, w=0.084)
    bangs(hr, "swept", s=-1.0, lift=1.35, w=1.04)
    tail(hr, el=40, length=0.30, w=0.048, n=5, out=0.08, flick=0.06)


# --------------------------------------------------------------------------- everybody else
def cut(hr, fringe="points", side=1.0, long=0.0, volume=1.31, rows=(), frame=None, crown=14.0, crown_tip=1.42, crown_start=66.0, up=(), to=-34.0, sprout=0.0,
        hang=None, tails=(), comb_back=None):
    """A head put together from the blocks: fringe kind and side; rows: flicks(); up: rising spikes [(azimuth, elevation,
    r, width)]; frame: frame_locks(); hang: curtain(); tails: [tail()]; comb_back: pulled()."""
    shell(hr, volume=1.12, to=to)
    if hang:
        curtain(hr, **hang)
    if rows:
        flicks(hr, rows, jitter=0.08 * side)
    for az, el, r, w in up:
        pts = [(az * 0.8, min(84, el + 34), 1.20, 0.040), (az, el + 12, 1.38, w), (az, el + 4, 1.38 + 0.45 * (r - 1.38), w * 0.88), (az, el, r, 0.0)]
        (X.add if az in (0, 180) else _both)(hr, pts, thick=0.46, forks=1, angular=0.55, front=0.5 if 75 <= az <= 112 else 0.0)
    if frame:
        frame_locks(hr, **frame)
    if comb_back:
        pulled(hr, **comb_back)
    elif crown is not None:
        crown_mass(hr, r=volume, el=crown, tip=crown_tip, start=crown_start, w=0.080)
    if fringe:
        bangs(hr, fringe, s=side, long=long, lift=volume + 0.02)
    for t in tails:
        tail(hr, **t)
    if sprout:
        X.add(hr, [(0, 86, 1.22, 0.018), (40 * side, 84, 1.30 + 0.5 * sprout, 0.022), (80 * side, 70, 1.40 + sprout, 0.0)], thick=0.5)


SCULPTS = dict(jelly=jelly, kuri=kuri, crow=crow, kaiser=kaiser, queen=queen, raptor=raptor, professor=professor, koala=koala, starlet=starlet, lotus=lotus,
               imp=imp, comet=comet, nova=nova, cut=cut)

# recipes of cut(), by name: the background students and the portrait-only speakers
_SHORT = ((100, -12, -15, 1.90, 0.074), (118, -26, -34, 1.70, 0.076), (148, -28, -38, 1.58, 0.078), (180, -28, -38, 1.58, 0.078))
CUTS = {
    "tousled": dict(fringe="points", rows=_SHORT + ((104, 2, -4, 1.68, 0.066), (140, 4, -2, 1.66, 0.070)), sprout=0.35),
    "spiker": dict(fringe="points", long=-3.0, rows=_SHORT, up=((84, 14, 2.20, 0.084), (90, 34, 2.30, 0.088), (100, 54, 2.25, 0.088), (134, 34, 2.25, 0.086), (160, 52, 2.20, 0.086), (30, 68, 1.90, 0.070))),
    "sharp": dict(fringe="swept", side=-1.0, long=-3.0, rows=_SHORT, up=((90, 10, 2.10, 0.080), (96, 30, 2.10, 0.084), (134, 40, 2.10, 0.084), (166, 34, 2.10, 0.084))),
    "slick": dict(fringe="peak", rows=((120, -20, -26, 1.50, 0.066), (148, -24, -32, 1.50, 0.070), (180, -24, -32, 1.50, 0.070)), crown=20.0, crown_start=80.0, volume=1.24, crown_tip=1.48),
    "crop": dict(fringe="points", long=-12.0, volume=1.20, rows=((120, -22, -28, 1.40, 0.062), (150, -24, -30, 1.36, 0.064), (180, -24, -30, 1.36, 0.066)), crown_tip=1.30),
    "swept": dict(fringe="swept", rows=_SHORT, frame=dict(el=-42, r=1.40, n=1)),
    "cascade": dict(fringe="part", frame=dict(el=-54, r=1.44), hang=dict(length=0.22, flare=0.12, w=0.078), rows=((104, -26, -36, 1.76, 0.072), (134, -28, -38, 1.72, 0.076))),
    "bound": dict(fringe="part", frame=dict(el=-50, r=1.40, n=1), rows=((108, -26, -32, 1.44, 0.066),), tails=(dict(el=-22, length=0.34, w=0.044, n=5, out=0.05),)),
    "bob": dict(fringe="swept", frame=dict(el=-50, r=1.40), rows=((88, -28, -58, 1.56, 0.078), (110, -30, -60, 1.56, 0.082), (138, -36, -48, 1.58, 0.082), (166, -36, -48, 1.56, 0.082))),
    "twin": dict(fringe="points", frame=dict(el=-50, r=1.40, n=1, forks=1), rows=((120, -28, -36, 1.40, 0.070), (150, -28, -36, 1.40, 0.070)),
                 tails=(dict(az=116, el=-14, length=0.34, w=0.046, n=5, side=0.7, out=0.05), dict(az=-116, el=-14, length=0.34, w=0.046, n=5, side=-0.7, out=0.05))),
    "matron": dict(fringe="swept", frame=dict(el=-46, r=1.38, n=1), rows=((120, -26, -32, 1.36, 0.066), (156, -26, -32, 1.36, 0.066)),
                   tails=(dict(el=30, length=0.16, w=0.060, n=7, out=0.05, flick=0.04),)),
    "river": dict(fringe="swept", side=-1.0, frame=dict(el=-56, r=1.46), hang=dict(length=0.36, flare=0.10, w=0.078)),
}


def comb(hr, name, **kw):
    if name in CUTS:
        cut(hr, **dict(CUTS[name], **kw))
    else:
        SCULPTS[name](hr, **kw)
