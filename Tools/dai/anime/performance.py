"""
Acting for the cast: every take that is not a gait (gait.py), performed on the character's own skeleton.

  standing   Wave, Yes, No, Clap, Interact, Talk, Fidget1 (checks the wrist), Fidget2 (loosens the neck), Duel
  seated     Sit, Ride (the base the runtime's rider IK sits on a vehicle)
  airborne   Jump, Fall, Land
  water      Swim (front crawl), Tread

Nothing is retargeted from another body. The feet stay where they stand, the palms really meet in a clap, and the
gestures are timed like people time them:

  * hands travel along keyed paths with smooth, bell-shaped speed; holds keep breathing and never freeze;
  * the parts of the arm follow each other: the elbow leads, the wrist trails by a few hundredths of a second and
    the fingers by a little more;
  * the body takes part: the weight shifts before the arm moves, the chest gives, the head tilts with a greeting;
  * repeated beats (waving, clapping, nodding) are uneven and die away like damped ones.
"""

import math

from mathutils import Vector

from . import gait as G
from . import hands as H

FPS = G.FPS


# --------------------------------------------------------------------------- timing
def _tangents(times, values, wrap):
    """Monotone (Fritsch-Carlson) tangents: smooth through the way-points, flat at holds and turning points."""
    n = len(times)
    out = []
    for i in range(n):
        if not wrap and i in (0, n - 1):
            out.append(0.0)
            continue
        t0, v0 = (times[i - 1], values[i - 1]) if i else (times[-2] - wrap, values[-2])
        t2, v2 = (times[i + 1], values[i + 1]) if i < n - 1 else (times[1] + wrap, values[1])
        a, b = (values[i] - v0) / (times[i] - t0), (v2 - values[i]) / (t2 - times[i])
        out.append(0.0 if a * b <= 0.0 else 2.0 * a * b / (a + b))
    return out


class Track:
    """A value (float or tuple) keyed over time. loop=seconds makes it periodic. `soft` seconds of smoothing round off
    the acceleration, so a move starts and stops like a limb with mass."""

    def __init__(self, keys, loop=0.0, soft=0.05):
        self.loop, self.soft = loop, soft
        self.scalar = not isinstance(keys[0][1], (tuple, list))
        keys = [(float(t), (v,) if self.scalar else tuple(v)) for t, v in keys]
        if loop and keys[-1][0] - keys[0][0] < loop - 1e-6:
            keys.append((keys[0][0] + loop, keys[0][1]))
        self.times = [t for t, _ in keys]
        self.columns = [[v[i] for _, v in keys] for i in range(len(keys[0][1]))]
        self.slopes = [_tangents(self.times, c, loop) if len(keys) > 1 else [0.0] for c in self.columns]

    def _at(self, t):
        ts = self.times
        if self.loop:
            t = ts[0] + (t - ts[0]) % self.loop
        if len(ts) == 1 or t <= ts[0]:
            return [c[0] for c in self.columns]
        if t >= ts[-1]:
            return [c[-1] for c in self.columns]
        i = next(k for k in range(len(ts) - 1) if t <= ts[k + 1])
        h = ts[i + 1] - ts[i]
        u = (t - ts[i]) / h
        return [G._hermite(c[i], c[i + 1], m[i] * h, m[i + 1] * h, u) for c, m in zip(self.columns, self.slopes)]

    def __call__(self, t):
        if self.soft <= 0.0:
            v = self._at(t)
        else:
            v = [0.0] * len(self.columns)
            for k, w in ((-1.0, 0.1), (-0.5, 0.24), (0.0, 0.32), (0.5, 0.24), (1.0, 0.1)):
                for i, x in enumerate(self._at(t + k * self.soft)):
                    v[i] += w * x
        return v[0] if self.scalar else tuple(v)


def _bump(t, centre, width):
    """Smooth bump: 1 at `centre`, 0 beyond +-width."""
    d = abs(t - centre)
    return 0.0 if d >= width else 0.5 + 0.5 * math.cos(math.pi * d / width)


def _periodic_bump(t, centre, width):
    d = abs(((t - centre + 0.5) % 1.0) - 0.5)
    return 0.0 if d >= width else 0.5 + 0.5 * math.cos(math.pi * d / width)


def _rig(rig):
    return rig if isinstance(rig, G.Rig) else G.Rig(rig)


def _frames(seconds, fn):
    n = int(round(seconds * FPS))
    return [(f, fn(f / FPS)) for f in range(n + 1)]


# --------------------------------------------------------------------------- arms
def _hang_pose(rig, side, hang=None):
    """The hanging arm as a keyable pose."""
    spec = hang or G.hang(side)
    forward, out, elbow, carry = spec["swing"]
    up, fore, bend = H.swing(side, forward, out + 10.0 * rig.flare, elbow, carry - 0.30 * rig.flare)
    s = 1.0 if side == "l" else -1.0
    wrist = (up * rig.upperarm + fore * rig.lowerarm) / rig.arm_len
    return dict(wrist=(s * wrist.x, wrist.y, wrist.z), bend=(s * bend.x, bend.y, bend.z), pron=spec["pron"],
                flex=spec["flex"], dev=spec["dev"], fingers=spec["fingers"])


class Arm:
    """One arm's part in a take: [(time, pose)].

    A pose is "hang" or dict(wrist, bend, pron, flex, dev, fingers, hand). Sideways components count outwards, so
    the same pose works on both sides; the wrist is measured from the shoulder in arm lengths, in the frame of the
    chest's heading. hand=(finger direction, palm normal) places the hand instead of pron / flex / dev."""

    def __init__(self, rig, side, keys, loop=0.0, soft=0.05, lag=0.035):
        self.rig, self.side, self.lag = rig, side, lag
        self.s = 1.0 if side == "l" else -1.0
        poses = []
        for t, p in keys:
            if p == "hang":
                p = _hang_pose(rig, side)
            base = dict(pron=20.0, flex=5.0, dev=0.0, fingers="relaxed", bend=(0.35, 0.3, -1.0), hand=None)
            base.update(p)
            poses.append((t, base))
        # A pose without a placed hand borrows the direction of its neighbour at zero weight: only the weight blends.
        hands = [p["hand"] for _, p in poses]
        known = [i for i, h in enumerate(hands) if h]
        self.placed = bool(known)

        def near(i):
            return hands[min(known, key=lambda k: abs(k - i))]

        def track(fn, soft_=soft):
            return Track([(t, fn(i, p)) for i, (t, p) in enumerate(poses)], loop, soft_)
        self.wrist = track(lambda i, p: p["wrist"])
        self.bend = track(lambda i, p: tuple(Vector(p["bend"]).normalized()))
        self.turn = track(lambda i, p: (p["pron"], p["flex"], p["dev"]))
        names = list(H.POSES["relaxed"])
        self.names = names
        self.fingers = track(lambda i, p: tuple(v for n in names for v in H.mix(p["fingers"], p["fingers"], 0.0)[n]))
        if self.placed:
            self.hand = track(lambda i, p: tuple(v for d in near(i) for v in Vector(d).normalized()))
            self.weight = track(lambda i, p: 1.0 if p["hand"] else 0.0)

    def __call__(self, t, add=(0.0, 0.0, 0.0), pron=0.0, flex=0.0, dev=0.0, share=0.5):
        s, k = self.s, self.rig.arm_len
        w = Vector(self.wrist(t)) + Vector(add)
        b = self.bend(t)
        p, f, d = self.turn(t - self.lag)
        fin = self.fingers(t - 1.8 * self.lag)
        spec = dict(wrist=(s * w.x * k, w.y * k, w.z * k), bend=(s * b[0], b[1], b[2]), pron=p + pron, flex=f + flex,
                    dev=d + dev, fingers={n: tuple(fin[4 * i:4 * i + 4]) for i, n in enumerate(self.names)}, share=share)
        if self.placed:
            h = self.hand(t - self.lag)
            spec["hand"] = ((s * h[0], h[1], h[2]), (s * h[3], h[4], h[5]))
            spec["hand_weight"] = max(0.0, min(1.0, self.weight(t - self.lag)))
        return spec


def _breath(t, period=4.0, phase=0.0):
    return G._breath(2.0 * math.pi * (t / period + phase))


# --------------------------------------------------------------------------- standing gestures
WAVE_SECONDS = 2.7


def wave_keys(rig):
    """A friendly wave: the hand comes up beside the head, three and a half waves from the elbow with the wrist
    trailing, the last ones smaller, and the arm falls back. The weight goes onto the far leg, the head tilts."""
    rig = _rig(rig)
    up = dict(wrist=(0.36, -0.36, 0.20), bend=(0.55, 0.30, -1.0), pron=60.0, fingers="open",
              hand=((0.06, -0.14, 1.0), (0.0, -1.0, -0.12)))
    ready = dict(wrist=(0.30, -0.48, -0.10), bend=(0.55, 0.35, -1.0), pron=40.0, fingers="relaxed", flex=12.0)
    arm = Arm(rig, "r", [(0.0, "hang"), (0.10, "hang"), (0.36, ready), (0.62, up), (1.92, up), (2.16, ready),
                         (2.62, "hang")])
    free = Arm(rig, "l", [(0.0, "hang")])
    env = Track([(0.0, 0.0), (0.45, 0.0), (0.66, 1.0), (1.25, 0.92), (1.85, 0.5), (2.02, 0.0)])
    weight = Track([(0.0, 0.55), (0.45, 1.0), (1.9, 0.95), (2.7, 0.55)])
    look = Track([(0.0, (0.0, 0.0, 0.0)), (0.10, (0.0, 1.5, 0.0)), (0.50, (-3.0, -3.5, -5.0)), (1.1, (-2.0, -1.0, -5.5)),
                  (1.8, (-1.0, -2.0, -4.0)), (2.6, (0.0, 0.0, 0.0))])
    lift = Track([(0.0, 0.0), (0.55, 1.0), (1.9, 0.9), (2.6, 0.0)])

    def frame(t):
        w = 2.0 * math.pi * 2.15 * (t - 0.58)
        e = env(t)
        swing = math.sin(w) * e
        spec = arm(t, add=(0.115 * swing, 0.0, -0.030 * swing * swing))
        # the hand trails the forearm: it leans back into each stroke
        tilt = math.radians(20.0) * swing - math.radians(15.0) * math.cos(w) * e
        d, palm = spec["hand"]
        spec["hand"] = ((d[0] - math.sin(tilt), d[1], d[2]), palm)
        k = lift(t)
        return G.stand(rig, weight=weight(t), breath=_breath(t), lean=1.2 - 1.0 * k, side=1.8 * k,
                       twist=-1.5 * k + 0.7 * swing, look=look(t), shrug=(0.0, 2.0 * k), arms={"r": spec, "l": free(t)})[0]
    return _frames(WAVE_SECONDS, frame)


YES_SECONDS = 1.6


def yes_keys(rig):
    """A nod: a hair up first, then two and a half nods, each smaller than the last, from the neck and the upper back."""
    rig = _rig(rig)
    nod = Track([(0.0, 0.0), (0.14, -2.0), (0.34, 12.0), (0.54, 0.5), (0.72, 8.0), (0.90, 0.5), (1.06, 3.5), (1.42, 0.0)],
                soft=0.06)

    def frame(t):
        p = nod(t)
        return G.stand(rig, weight=0.7, breath=_breath(t), lean=1.2 + 0.10 * nod(t - 0.05), bow=0.16 * nod(t - 0.04),
                       look=(0.8 * math.sin(3.0 * t) * _bump(t, 0.7, 0.7), p, 1.2 * _bump(t, 0.7, 0.7)))[0]
    return _frames(YES_SECONDS, frame)


NO_SECONDS = 2.0


def no_keys(rig):
    """A shake of the head: to one side, across, back and out, the shoulders following a little and late."""
    rig = _rig(rig)
    turn = Track([(0.0, 0.0), (0.24, 17.0), (0.60, -15.0), (0.94, 11.0), (1.26, -5.5), (1.72, 0.0)], soft=0.06)
    down = Track([(0.0, 0.0), (0.35, 4.0), (1.2, 3.0), (1.8, 0.0)])

    def frame(t):
        y = turn(t)
        return G.stand(rig, weight=0.7, breath=_breath(t), twist=0.16 * turn(t - 0.08), look=(y, down(t), -0.12 * y),
                       shrug=(1.5 * down(t) / 4.0, 1.5 * down(t) / 4.0))[0]
    return _frames(NO_SECONDS, frame)


CLAP_SECONDS = 3.0


def clap_keys(rig):
    """Applause: the hands come up in front of the chest, the right one beats into the palm of the left about three
    times a second, quickest in the middle, and both fall back. The palms meet at a real point in space."""
    rig = _rig(rig)
    hs = rig.height_scale
    chest = rig.joint["upperarm_l"].z
    ready = dict(wrist=(-0.02, -0.52, -0.40), bend=(0.75, 0.30, -1.0), pron=10.0, fingers="flat", flex=0.0,
                 hand=((-0.35, -0.80, 0.50), (-1.0, 0.1, 0.0)))
    arms = {side: Arm(rig, side, [(0.0, "hang"), (0.06, "hang"), (0.50, ready), (2.30, ready), (2.86, "hang")])
            for side in ("l", "r")}
    there = Track([(0.10, 0.0), (0.48, 1.0), (2.34, 1.0), (2.72, 0.0)])
    size = Track([(0.40, 1.25), (0.60, 1.0), (1.4, 1.0), (2.0, 0.75), (2.35, 0.9)])
    # contacts every 0.32 s, slightly uneven
    beats = [0.60, 0.92, 1.23, 1.54, 1.86, 2.19]

    def apart(t):
        """0 at each contact .. 1 half way between."""
        if t <= beats[0]:
            return min(1.0, math.sin(0.5 * math.pi * min(1.0, (beats[0] - t) / 0.16)))
        for a, b in zip(beats, beats[1:]):
            if t <= b:
                return math.sin(math.pi * (t - a) / (b - a)) ** 0.8
        return min(1.0, math.sin(0.5 * math.pi * min(1.0, (t - beats[-1]) / 0.16)))

    # the palms meet diagonally: the left hand a little palm-up below, the right coming down onto it
    axis = Vector((0.88, 0.0, -0.47)).normalized()             # from the right palm to the left one
    fingers = {"l": Vector((-0.42, -0.78, 0.42)), "r": Vector((0.34, -0.72, 0.62))}
    for side in fingers:
        d = fingers[side]
        fingers[side] = (d - axis * d.dot(axis)).normalized()
    palm_at = 0.42 * _hand_length(rig)

    def frame(t):
        k = there(t)
        gap = apart(t) * size(t)
        point = Vector((0.0, -0.285 * hs, chest - 0.215 * hs + 0.006 * hs * math.sin(9.0 * t)))
        out = {}
        for side, sgn, share in (("l", 1.0, 0.35), ("r", -1.0, 1.0)):
            normal = axis * -sgn                                # out of the palm, towards the other hand
            spec = arms[side](t)
            spec["at"] = tuple(point - normal * (0.016 * hs + 0.105 * hs * gap * share) - fingers[side] * palm_at)
            spec["at_weight"] = k
            spec["hand"] = (tuple(fingers[side]), tuple(normal))
            spec["hand_weight"] = k
            out[side] = spec
        hit = 1.0 - apart(t) if 0.5 < t < 2.3 else 0.0
        return G.stand(rig, weight=0.45, breath=_breath(t), lean=1.2 + 0.8 * k, bow=1.0 * k + 0.35 * hit * k,
                       look=(1.5 * math.sin(2.1 * t) * k, 1.0 * k + 1.0 * hit * k, 2.5 * k), arms=out)[0]
    return _frames(CLAP_SECONDS, frame)


def _hand_length(rig):
    """Wrist to the tip of the middle finger."""
    tip = rig.joint.get("middle_03_l")
    return (tip - rig.joint["hand_l"]).length * 1.18 if tip is not None else 0.17 * rig.height_scale


INTERACT_SECONDS = 1.6


def interact_keys(rig):
    """Reaching for something at waist to chest height: a glance down first, the hand opening on its way and slowing
    before contact, a push, and back. The right shoulder and a half step's weight go with it."""
    rig = _rig(rig)
    lead = dict(wrist=(0.10, -0.50, -0.58), bend=(0.40, 0.55, -1.0), pron=45.0, flex=2.0, fingers="reach")
    near = dict(wrist=(-0.06, -0.80, -0.30), bend=(0.55, 0.30, -1.0), pron=62.0, flex=-14.0, fingers="reach")
    press = dict(wrist=(-0.08, -0.88, -0.29), bend=(0.55, 0.25, -1.0), pron=66.0, flex=-20.0, fingers="open")
    arm = Arm(rig, "r", [(0.0, "hang"), (0.10, "hang"), (0.32, lead), (0.62, near), (0.74, press), (0.88, press),
                         (1.18, lead), (1.56, "hang")])
    free = Arm(rig, "l", [(0.0, "hang"), (0.55, dict(_hang_pose(rig, "l", G.hang("l", forward=-7.0, elbow=20.0)))),
                          (0.95, dict(_hang_pose(rig, "l", G.hang("l", forward=-6.0, elbow=20.0)))), (1.55, "hang")])
    go = Track([(0.0, 0.0), (0.06, 0.0), (0.66, 1.0), (0.90, 0.95), (1.50, 0.0)])
    look = Track([(0.0, 0.0), (0.22, 1.0), (0.92, 0.9), (1.30, 0.0)])

    def frame(t):
        k, e = go(t), look(t)
        return G.stand(rig, weight=0.5 + 0.3 * k, breath=_breath(t), lean=1.2 + 5.5 * k, bow=1.5 * k, twist=11.0 * k,
                       yaw=2.5 * k, look=(-3.0 * e, 13.0 * e, -1.5 * e), sink=0.006 * k * rig.height_scale,
                       shift=(0.0, -0.018 * k * rig.height_scale), arms={"r": arm(t), "l": free(t)})[0]
    return _frames(INTERACT_SECONDS, frame)


TALK_SECONDS = 9.6


def talk_keys(rig):
    """Explaining something: a loop of four different gestures, not one repeated - an offered palm with two beats, both
    hands showing the size of it, the left hand weighing a point, the right hand to the chest - with rests between, the
    weight changing legs once and the head nodding with the stresses. Played while a character speaks."""
    rig = _rig(rig)
    T = TALK_SECONDS
    offer = dict(wrist=(0.10, -0.60, -0.34), bend=(0.38, 0.45, -1.0), pron=-42.0, flex=-6.0, fingers="palm")
    beat = dict(wrist=(0.14, -0.66, -0.41), bend=(0.38, 0.45, -1.0), pron=-50.0, flex=-12.0, fingers="open")
    half = dict(wrist=(0.10, -0.44, -0.62), bend=(0.32, 0.5, -1.0), pron=6.0, flex=6.0, fingers="relaxed")
    wide = dict(wrist=(0.24, -0.56, -0.36), bend=(0.50, 0.45, -1.0), pron=-6.0, flex=-4.0, fingers="splay")
    wider = dict(wrist=(0.34, -0.54, -0.38), bend=(0.50, 0.45, -1.0), pron=-16.0, flex=-8.0, fingers="open")
    weigh = dict(wrist=(0.12, -0.58, -0.40), bend=(0.38, 0.45, -1.0), pron=-55.0, flex=2.0, fingers="palm")
    weighed = dict(wrist=(0.18, -0.64, -0.45), bend=(0.38, 0.45, -1.0), pron=-62.0, flex=-8.0, fingers="open")
    self_ = dict(wrist=(-0.20, -0.42, -0.29), bend=(0.75, 0.05, -1.0), pron=20.0, flex=10.0, fingers="palm",
                 hand=((-0.86, 0.02, 0.42), (-0.15, 1.0, 0.05)))
    right = Arm(rig, "r", [(0.0, "hang"), (0.12, "hang"), (0.62, offer), (0.92, beat), (1.24, offer), (1.52, beat),
                           (1.95, offer), (2.75, half), (3.25, wide), (3.60, wider), (4.10, wide), (4.90, "hang"),
                           (6.70, "hang"), (7.35, self_), (8.05, self_), (8.75, half), (9.45, "hang")], loop=T)
    left = Arm(rig, "l", [(0.0, "hang"), (2.45, "hang"), (3.20, wide), (3.58, wider), (4.05, wide), (4.75, half),
                          (5.25, weigh), (5.55, weighed), (5.90, weigh), (6.20, weighed), (6.60, weigh), (7.40, "hang"),
                          (9.6, "hang")], loop=T)
    weight = Track([(0.0, 0.8), (2.6, 0.8), (3.6, 0.1), (4.8, -0.75), (7.8, -0.7), (9.2, 0.8)], loop=T, soft=0.15)
    nod = Track([(0.0, 0.0), (0.45, -1.5), (0.92, 4.5), (1.24, 0.5), (1.52, 4.0), (2.1, -1.0), (3.1, -2.5), (3.6, 2.5),
                 (4.4, 0.0), (5.2, -1.0), (5.55, 3.5), (5.90, 0.0), (6.2, 4.0), (6.9, 0.0), (7.5, 5.0), (8.1, 0.5),
                 (8.9, -0.5)], loop=T, soft=0.07)
    turn = Track([(0.0, 0.0), (0.7, -3.5), (2.0, -2.0), (3.3, 2.5), (4.4, 6.0), (5.3, 5.0), (6.5, 2.0), (7.4, -2.0),
                  (8.6, -5.0), (9.3, 0.0)], loop=T, soft=0.1)
    tilt = Track([(0.0, 0.0), (1.0, -2.5), (2.4, 0.0), (3.6, 3.0), (4.8, 0.5), (5.9, 3.5), (7.0, 0.0), (7.8, -3.5),
                  (9.0, 0.0)], loop=T, soft=0.1)
    open_ = Track([(0.0, 0.0), (2.5, 0.0), (3.5, 1.0), (4.3, 0.6), (5.0, 0.0)], loop=T)

    def frame(t):
        o = open_(t)
        a = 2.0 * math.pi * t / T
        return G.stand(rig, weight=weight(t), breath=_breath(t, T / 3.0), lean=1.4 + 0.18 * nod(t - 0.05) - 0.8 * o,
                       bow=0.12 * nod(t - 0.06), twist=0.35 * turn(t - 0.12), side=-0.25 * tilt(t),
                       look=(turn(t), nod(t), tilt(t)), shrug=(2.0 * o, 2.0 * o),
                       shift=(0.0014 * math.sin(3 * a + 1.0), 0.002 * math.sin(4 * a)),
                       arms={"r": right(t), "l": left(t)})[0]
    return _frames(T, frame)


FIDGET1_SECONDS = 4.2


def fidget1_keys(rig):
    """Bored: brings the left forearm up, looks the duel disk (or the watch) over while the right hand steadies it from
    below, and lets both arms drop."""
    rig = _rig(rig)
    raised = dict(wrist=(-0.24, -0.50, -0.34), bend=(0.95, -0.05, -0.75), pron=70.0, flex=4.0, fingers="relaxed")
    turned = dict(wrist=(-0.26, -0.49, -0.32), bend=(0.95, -0.05, -0.70), pron=82.0, flex=6.0, fingers="loose_fist")
    lead = dict(wrist=(0.0, -0.40, -0.68), bend=(0.45, 0.5, -1.0), pron=0.0, fingers="relaxed")
    touch = dict(wrist=(-0.17, -0.50, -0.46), bend=(0.60, 0.4, -1.0), pron=-55.0, flex=6.0, fingers="reach")
    adjust = dict(wrist=(-0.19, -0.51, -0.42), bend=(0.62, 0.4, -1.0), pron=-48.0, flex=14.0, fingers="cards")
    left = Arm(rig, "l", [(0.0, "hang"), (0.15, "hang"), (0.85, raised), (1.6, raised), (2.0, turned), (2.7, turned),
                          (3.0, raised), (3.75, "hang")])
    right = Arm(rig, "r", [(0.0, "hang"), (0.65, "hang"), (1.05, lead), (1.45, touch), (1.8, adjust), (2.1, touch),
                           (2.4, adjust), (2.8, touch), (3.15, lead), (3.85, "hang")])
    look = Track([(0.0, 0.0), (0.40, 0.75), (0.85, 1.0), (2.75, 1.0), (3.3, 0.0)], soft=0.08)
    k = Track([(0.0, 0.0), (0.85, 1.0), (2.9, 1.0), (3.9, 0.0)])

    def frame(t):
        e, b = look(t), k(t)
        return G.stand(rig, weight=0.8 - 0.5 * b, breath=_breath(t), lean=1.2 + 0.8 * b, bow=4.0 * e, twist=2.0 * b,
                       look=(6.0 * e, 25.0 * e, 3.0 * e + 1.5 * math.sin(2.2 * t) * e), arms={"l": left(t), "r": right(t)})[0]
    return _frames(FIDGET1_SECONDS, frame)


FIDGET2_SECONDS = 4.6


def fidget2_keys(rig):
    """Loosening up: a deep breath with the shoulders drawn up and back, the head rolled from one side to the other
    and the shoulders dropped."""
    rig = _rig(rig)
    T = FIDGET2_SECONDS
    lift = Track([(0.0, 0.0), (0.25, 0.0), (0.95, 1.0), (1.25, 1.0), (1.75, -0.25), (2.4, 0.0)], soft=0.08)
    head = Track([(0.0, (0.0, 0.0, 0.0)), (0.3, (0.0, 0.0, 0.0)), (1.05, (2.0, -7.0, -2.0)), (1.75, (4.0, 7.0, -13.0)),
                  (2.35, (0.0, 17.0, -2.0)), (2.95, (-4.0, 6.0, 13.0)), (3.55, (-1.0, -2.0, 4.0)), (4.3, (0.0, 0.0, 0.0))],
                 soft=0.12)
    weight = Track([(0.0, 0.8), (0.9, 0.0), (1.6, 0.0), (3.2, 0.75), (T, 0.8)], soft=0.1)

    def frame(t):
        k = lift(t)
        arms = {}
        for side, s in (("l", 1.0), ("r", -1.0)):
            u = max(0.0, k)
            arms[side] = G.hang(side, forward=2.5 - 9.0 * u, out=7.0 + 4.0 * u, elbow=15.0 + 9.0 * u, pron=34.0 - 22.0 * u,
                                fingers=H.mix("relaxed", "loose_fist", 0.6 * u + 0.1))
        return G.stand(rig, weight=weight(t), breath=1.6 * k - 0.4 * (1.0 - k) * _bump(t, 2.0, 1.2), sigh=0.6 * max(0.0, k),
                       lean=1.2 - 1.8 * k, bow=0.10 * head(t)[1], look=head(t), side=0.12 * head(t)[2],
                       shrug=(9.0 * k, 9.0 * k), arms=arms)[0]
    return _frames(T, frame)


DUEL_SECONDS = 8.0


def duel_keys(rig):
    """Duel stance: side on to the opponent with the disk arm forward, knees soft, the hand of cards held by the chest.
    The duelist sways between the feet, glances down at the cards, thinks, and looks up again."""
    rig = _rig(rig)
    hs, T = rig.height_scale, DUEL_SECONDS
    feet = G.stand_feet(rig, left=(0.075 * hs, -0.130 * hs), right=(0.085 * hs, 0.125 * hs))
    # the disk is strapped to the back of the forearm: the forearm turns palm-down so the zones face up
    disk = dict(wrist=(-0.17, -0.66, -0.27), bend=(1.0, -0.12, -0.42), pron=72.0, flex=4.0, fingers="loose_fist")
    disk2 = dict(disk, wrist=(-0.15, -0.67, -0.24), pron=69.0)
    cards = dict(wrist=(0.10, -0.47, -0.12), bend=(0.62, 0.30, -1.0), pron=12.0, flex=14.0, dev=6.0, fingers="cards")
    read = dict(cards, wrist=(0.0, -0.50, -0.05), pron=2.0, flex=20.0)
    left = Arm(rig, "l", [(0.0, disk), (2.6, disk2), (5.0, disk)], loop=T, soft=0.2)
    right = Arm(rig, "r", [(0.0, cards), (2.7, cards), (3.3, read), (4.9, read), (5.6, cards)], loop=T, soft=0.12)
    shift = Track([(0.0, -0.12), (1.9, 0.38), (3.6, 0.30), (5.4, -0.35), (7.0, -0.28)], loop=T, soft=0.2)
    glance = Track([(0.0, 0.0), (2.75, 0.0), (3.15, 1.0), (4.75, 0.92), (5.15, 0.0)], loop=T, soft=0.09)
    tilt = Track([(0.0, 0.0), (3.4, 0.0), (4.1, 1.0), (4.8, 0.8), (5.6, 0.0)], loop=T, soft=0.12)

    def frame(t):
        a = 2.0 * math.pi * t / T
        w, g, k = shift(t), glance(t), tilt(t)
        br = _breath(t, T / 2.0)
        yaw = -15.0 + 1.2 * w                          # turned to bring the disk side to the front
        pull = 0.5 + 0.5 * br
        key, _ = G.stand(rig, weight=w, breath=br, lean=5.0 + 0.5 * w, bow=2.0 + 1.0 * g, twist=-2.0, facing=yaw,
                         look=(15.0 - 9.0 * g, 1.0 + 15.0 * g + 0.6 * math.sin(3 * a), -1.0 - 5.0 * k + 1.0 * w),
                         roll=-1.6 * w, sink=(0.032 + 0.004 * math.sin(2 * a + 1.0)) * hs, shrug=(3.0, 1.0),
                         shift=(0.012 * w * hs, 0.004 * math.sin(a + 0.6) * hs), feet=feet,
                         arms={"l": left(t, add=(0.0, 0.0, 0.006 * pull), share=0.85),
                               "r": right(t, add=(0.0, 0.0, 0.006 * pull), flex=1.5 * math.sin(5 * a))})
        return key
    return _frames(T, frame)


# --------------------------------------------------------------------------- seated
def _seated(rig, t, seconds, arms, lean, look, back=0.255, height=0.62, knee_gap=0.035, shift=0.0):
    """Sitting on a seat of chair height, the feet flat a little ahead of the knees."""
    hs = rig.height_scale
    a = 2.0 * math.pi * t / seconds
    br = G._breath(3.0 * a)
    feet = G.stand_feet(rig, left=(knee_gap * hs, -0.075 * hs), right=(knee_gap * hs, -0.035 * hs))
    lift = 0.8 + 0.6 * br
    pelvis = (-7.0 + 0.4 * lean, 1.2 * shift, 0.0)
    top = lean + 5.0 - 0.8 * br
    upper = {
        "pelvis": pelvis,
        "spine_01": (0.0 + 0.6 * lean, 0.5 * shift, 0.0),
        "spine_02": (3.0 + 0.8 * lean - 0.4 * br, -0.6 * shift, 0.3 * look[0] * 0.2),
        "spine_03": (top, -1.0 * shift, 0.2 * look[0]),
        "neck_01": (0.45 * top + 0.45 * look[1], 0.45 * look[2], 0.5 * look[0]),
        "head": (look[1], look[2], look[0]),
        "clavicle_l": (0.0, -lift, 0.0), "clavicle_r": (0.0, lift, 0.0),
    }
    return G._assemble(rig, G.IDLE, (0.012 * shift * hs, back * hs, height * hs), upper, feet, arms)


SIT_SECONDS = 8.0


def sit_keys(rig):
    """Sitting at ease: hands resting on the thighs, breathing, a slow look about and a small shift on the seat."""
    rig = _rig(rig)
    T, hs = SIT_SECONDS, rig.height_scale
    look = Track([(0.0, (0.0, 3.0, 0.0)), (1.2, (0.0, 3.0, 0.0)), (2.0, (13.0, 2.0, 2.0)), (3.6, (11.0, 3.0, 1.5)),
                  (4.6, (-2.0, 7.0, -1.0)), (6.0, (-6.0, 5.0, -2.0)), (7.2, (0.0, 3.0, 0.0))], loop=T, soft=0.12)
    shift = Track([(0.0, 0.4), (3.4, 0.4), (4.6, -0.6), (6.6, -0.6)], loop=T, soft=0.2)

    def frame(t):
        w = shift(t)
        arms = {}
        for side, s in (("l", 1.0), ("r", -1.0)):
            # the wrist lies on the thigh, two thirds of the way to the knee
            hip = Vector((rig.joint[f"thigh_{side}"].x, 0.262 * hs, 0.60 * hs))
            at = hip + Vector((s * 0.020 * hs, -rig.thigh * (0.60 if s > 0 else 0.68), 0.080 * hs + 0.02 * hs * 0.5))
            arms[side] = dict(at=tuple(at), bend=(s * 0.55, 0.75, -0.6), fingers=H.mix("relaxed", "flat", 0.45),
                              hand=((-s * 0.32, -0.94, -0.10), (0.06 * s, -0.12, -1.0)))
        return _seated(rig, t, T, arms, 2.0 + 0.8 * w, look(t), shift=w)[0]
    return _frames(T, frame)


RIDE_SECONDS = 4.0


def ride_keys(rig):
    """Base of the riding pose: seated, the hands wrapped round the grips, the trunk breathing. The runtime's rider IK
    carries the pelvis, hands and feet to the vehicle's own seat, bars and pegs."""
    rig = _rig(rig)
    T = RIDE_SECONDS

    def frame(t):
        a = 2.0 * math.pi * t / T
        arms = {}
        for side, s in (("l", 1.0), ("r", -1.0)):
            arms[side] = dict(wrist=(s * 0.06 * rig.arm_len, -0.80 * rig.arm_len, -0.36 * rig.arm_len),
                              bend=(s * 0.75, 0.25, -0.75), pron=70.0, flex=-8.0, fingers="grip")
        return _seated(rig, t, T, arms, 6.0, (0.6 * math.sin(a), 1.0 + 0.5 * math.sin(2 * a), 0.0))[0]
    return _frames(T, frame)


# --------------------------------------------------------------------------- in the air
def _on_ball(rig, foot, pitch):
    """A planted foot raised onto its ball by `pitch` degrees, the ball staying where it is."""
    ankle, _, _, planted = foot
    ball = rig.ball_offset
    return ankle + ball - G._rx(pitch, ball), pitch, 0.0, planted


def _air(rig, lean, look, legs, arms, bow=0.0, dz=0.0, yaw=0.0, roll=0.0):
    """An airborne frame. legs: {side: (thigh forward, knee flexion, thigh out, foot pointed)} in degrees."""
    upper = {
        "pelvis": (0.45 * lean, 0.4 * roll, -0.6 * yaw),
        "spine_01": (0.65 * lean + 0.2 * bow, 0.5 * roll, -0.2 * yaw),
        "spine_02": (0.85 * lean + 0.6 * bow, 0.8 * roll, 0.4 * yaw),
        "spine_03": (lean + bow, roll, yaw),
        "neck_01": (0.45 * (lean + bow) + 0.45 * look[1], 0.35 * roll, 0.4 * yaw),
        "head": (look[1], look[2], look[0]),
    }
    key, _ = G._assemble(rig, G.IDLE, (0.0, 0.0, rig.joint["pelvis"].z + dz * rig.height_scale), upper, None, arms)
    for side, s in (("l", 1.0), ("r", -1.0)):
        thigh, knee, out, point = legs[side]
        key[f"thigh_{side}"] = (-thigh, -s * out, 0.0)
        key[f"calf_{side}"] = (knee - thigh, -s * out * 0.5, 0.0)
        pitch = knee - thigh + point
        key[f"foot_{side}"] = (pitch, 0.0, s * 8.0)
        key[f"ball_{side}"] = (pitch - 0.25 * max(0.0, point), 0.0, s * 8.0)
    return key


JUMP_SECONDS = 0.5


def jump_keys(rig):
    """The rising half of a jump, from the instant the feet leave the ground to the apex: the body still stretched from
    the push with the toes pointed and the arms swung up ahead, then the knees drawn up, one before the other, and the
    arms opening for balance. The runtime times the clip to the real rise (v0 / g)."""
    rig = _rig(rig)
    T = JUMP_SECONDS
    left = Track([(0.0, (4.0, 8.0, 2.0, 38.0)), (0.12, (16.0, 24.0, 3.0, 34.0)), (0.36, (44.0, 72.0, 5.0, 16.0)),
                  (T, (46.0, 76.0, 6.0, 12.0))])
    right = Track([(0.0, (-7.0, 10.0, 2.0, 42.0)), (0.14, (-2.0, 26.0, 3.0, 40.0)), (0.40, (20.0, 66.0, 6.0, 24.0)),
                   (T, (23.0, 70.0, 7.0, 20.0))])
    arm = Track([(0.0, (62.0, 14.0, 62.0)), (0.16, (70.0, 22.0, 58.0)), (0.40, (42.0, 40.0, 56.0)), (T, (34.0, 45.0, 54.0))])
    body = Track([(0.0, (-1.0, -5.0, 0.030)), (0.16, (2.0, -3.0, 0.010)), (0.42, (10.0, 1.0, -0.020)), (T, (11.0, 2.0, -0.020))])

    def frame(t):
        lean, nod, dz = body(t)
        arms = {}
        for side, k in (("l", 0.82), ("r", 1.0)):
            f, o, e = arm(t - (0.02 if side == "l" else 0.0))
            arms[side] = dict(swing=(f * k, o, e, 0.15), pron=40.0, flex=2.0, fingers=H.mix("loose_fist", "open", min(1.0, t / 0.3)))
        return _air(rig, lean, (0.0, nod, 0.0), {"l": left(t), "r": right(t)}, arms, bow=0.25 * lean, dz=dz, yaw=3.0)
    return _frames(T, frame)


FALL_SECONDS = 1.6


def fall_keys(rig):
    """Falling: the legs reach for the ground with soft knees, one ahead of the other, the arms are out and circle
    slowly to keep the balance, the eyes are on the landing. Loops for a long drop."""
    rig = _rig(rig)
    T = FALL_SECONDS

    def frame(t):
        a = 2.0 * math.pi * t / T
        c, d = math.sin(a), math.cos(a)
        legs = {"l": (24.0 + 6.0 * c, 36.0 + 8.0 * d, 6.0, 10.0 + 4.0 * d),
                "r": (6.0 - 6.0 * c, 30.0 - 7.0 * d, 7.0, 18.0 - 4.0 * d)}
        arms = {}
        for side, s, p in (("l", 1.0, 0.0), ("r", -1.0, 2.2)):
            arms[side] = dict(swing=(20.0 + 11.0 * math.sin(a + p), 56.0 + 7.0 * math.cos(a + p), 48.0 + 7.0 * math.sin(a + p + 1.0), -0.1),
                              pron=58.0 + 8.0 * math.cos(a + p + 0.6), flex=-6.0 + 6.0 * math.sin(a + p + 0.8), flare=0.3, fingers="splay")
        return _air(rig, 9.0 + 1.5 * d, (1.5 * c, 9.0 + 1.0 * d, -1.0 * c), legs, arms, bow=3.0, dz=-0.02, yaw=3.0 * c, roll=2.0 * d)
    return _frames(T, frame)


LAND_SECONDS = 0.9


def land_keys(rig):
    """Landing: the balls of the feet touch first and the heels follow, ankles, knees and hips fold together to take
    the fall, the trunk comes forward over the feet and the arms drive down and catch the balance, then the legs
    push the body back up into its relaxed stance. The runtime scales the depth with the impact."""
    rig = _rig(rig)
    T, hs = LAND_SECONDS, rig.height_scale
    feet = G.stand_feet(rig, left=(0.030 * hs, -0.020 * hs), right=(0.030 * hs, 0.020 * hs))
    drop = Track([(0.0, 0.035), (0.05, 0.075), (0.18, 0.225), (0.27, 0.215), (0.62, 0.025), (T, 0.0)], soft=0.035)
    lean = Track([(0.0, 5.0), (0.20, 27.0), (0.32, 25.0), (0.66, 3.0), (T, 1.2)], soft=0.045)
    heel = Track([(0.0, 20.0), (0.065, 0.0)], soft=0.0)
    arm = Track([(0.0, (22.0, 50.0, 48.0)), (0.10, (26.0, 42.0, 50.0)), (0.24, (12.0, 30.0, 34.0)), (0.36, (24.0, 26.0, 42.0)),
                 (0.68, (6.0, 10.0, 22.0)), (T, (2.0, 7.0, 15.0))], soft=0.045)
    look = Track([(0.0, 9.0), (0.18, 12.0), (0.36, 4.0), (0.7, 0.0)], soft=0.05)

    def frame(t):
        k = max(0.0, heel(t))
        ln = lean(t)
        back = 0.0105 * (ln - 1.2) * hs * 0.55                # the hips go back as the trunk comes forward
        settle = t / T
        arms = {}
        for side, p in (("l", 0.0), ("r", 0.015)):
            f, o, e = arm(t - p)
            arms[side] = dict(swing=(f, o, e, 0.05 + 0.19 * settle), pron=50.0 - 16.0 * settle, flex=3.0 + 4.0 * settle,
                              flare=0.3 + 0.7 * settle, fingers=H.mix("splay", "relaxed", min(1.0, t / 0.6)))
        planted = {side: _on_ball(rig, foot, k) for side, foot in feet.items()}
        rot = (0.55 * ln, 0.0, 0.0)
        height = G.stand_height(rig, feet, (0.0, back), rot, slack=0.004) - drop(t) * hs
        upper = {
            "pelvis": rot,
            "spine_01": (0.75 * ln, 0.0, 0.0), "spine_02": (0.95 * ln, 0.0, 0.0), "spine_03": (1.1 * ln, 0.0, 0.0),
            "neck_01": (0.45 * ln + 0.45 * look(t), 0.0, 0.0), "head": (look(t), 0.0, 0.0),
            "clavicle_l": (0.0, -0.9 + 3.0 * drop(t), 0.0), "clavicle_r": (0.0, 0.9 - 3.0 * drop(t), 0.0),
        }
        return G._assemble(rig, G.IDLE, (0.0, back, height), upper, planted, arms)[0]
    return _frames(T, frame)


# --------------------------------------------------------------------------- water
SWIM_SECONDS = 1.6     # one full stroke cycle (both arms) at the clip's 1.25 m/s reference speed


def swim_keys(rig):
    """Front crawl, authored upright (the avatar component pitches the body forward in the water).

    Authoring frame: +Z is the swimming direction (overhead), -Y is down into the water (in front of the chest), +Y is up
    out of it (behind the back). Per arm: entry in front of the shoulder, a short glide, a high-elbow catch with the
    palm turned to the feet, the pull under the chest, the push past the hip, and a high-elbow recovery with a
    loose hand. The body rolls ~40 deg towards the pulling arm, the head turns with the roll to breathe every
    second stroke, and the legs do a six-beat flutter kick from the hips with soft knees and pointed toes."""
    rig = _rig(rig)
    T = SWIM_SECONDS
    # (phase, wrist, finger direction, palm normal, elbow direction, finger pose); sideways counts outwards
    stroke = [
        (0.00, (0.10, -0.16, 0.95), (0.0, -0.32, 0.95), (0.10, -0.95, -0.30), (0.75, 0.60, 0.0), "paddle"),
        (0.14, (0.12, -0.28, 0.90), (0.0, -0.30, 0.95), (0.0, -0.92, -0.38), (0.85, 0.50, 0.1), "paddle"),
        (0.28, (0.14, -0.66, 0.50), (-0.08, -0.92, 0.32), (0.0, -0.30, -0.95), (0.90, 0.40, 0.25), "paddle"),
        (0.42, (-0.04, -0.62, 0.02), (-0.30, -0.95, -0.05), (0.0, 0.10, -1.0), (0.95, 0.25, 0.10), "paddle"),
        (0.55, (0.12, -0.36, -0.62), (0.0, -0.62, -0.78), (0.0, 0.60, -0.80), (0.70, 0.75, 0.0), "paddle"),
        (0.64, (0.22, -0.06, -0.82), (0.0, -0.10, -1.0), (-0.70, 0.60, -0.10), (0.45, 0.90, 0.1), "relaxed"),
        # recovery: the elbow leads out to the side of the chest (the body's roll is what lifts it above the water),
        # the forearm hangs from it and swings through to the entry
        (0.71, (0.44, 0.03, -0.52), (0.10, -0.50, -0.80), (-0.60, 0.40, -0.45), (0.36, 0.90, 0.22), "relaxed"),
        (0.80, (0.56, -0.26, 0.10), (0.05, -0.95, -0.05), (-0.35, 0.05, -0.90), (0.46, 0.89, -0.10), "relaxed"),
        (0.90, (0.36, -0.18, 0.66), (0.0, -0.62, 0.75), (0.0, -0.75, -0.62), (0.58, 0.80, -0.10), "relaxed"),
    ]
    names = list(H.POSES["relaxed"])
    tracks = [Track([(p, k[i]) for p, *k in stroke], loop=1.0, soft=0.025) for i in range(4)]
    fingers = Track([(p, tuple(v for n in names for v in H.POSES[f][n])) for p, *_, f in stroke], loop=1.0, soft=0.03)
    reach = rig.arm_len * 0.985

    def frame(t):
        ph = t / T
        roll = -40.0 * math.sin(2.0 * math.pi * (ph - 0.18))
        breath = -38.0 * _periodic_bump(ph, 0.36, 0.17)          # every second stroke, to the right
        arms = {}
        for side, s, off in (("l", 1.0, 0.0), ("r", -1.0, 0.5)):
            wrist, d, palm, bend = (Vector(tr(ph + off)) for tr in tracks)
            fin = fingers(ph + off)
            # the shoulder reaches as the arm enters: the blade does more than the arm's angle alone asks for
            arms[side] = dict(wrist=(s * wrist.x * reach, wrist.y * reach, wrist.z * reach), bend=(s * bend.x, bend.y, bend.z),
                              hand=((s * d.x, d.y, d.z), (s * palm.x, palm.y, palm.z)), yaw=roll,
                              fingers={n: tuple(fin[4 * i:4 * i + 4]) for i, n in enumerate(names)})
        wave = 2.0 * math.pi * 3.0 * ph
        upper = {
            "pelvis": (1.0 * math.sin(2 * wave), 0.0, roll * 0.55),
            "spine_01": (0.0, 0.0, roll * 0.72), "spine_02": (0.0, 0.0, roll * 0.88), "spine_03": (0.0, 0.0, roll),
            "neck_01": (-6.0, 0.0, roll * 0.55 + breath * 0.45),
            # between breaths the head stays with the water, not with the shoulders
            "head": (-10.0 + 6.0 * _periodic_bump(ph, 0.36, 0.17), 0.0, roll * 0.15 + breath * 1.25),
        }
        key, _ = G._assemble(rig, G.IDLE, (0.0, 0.0, rig.joint["pelvis"].z), upper, None, arms)
        # six-beat flutter kick: driven from the hip, the knee and the loose ankle whipping after it
        for side, s, off in (("l", 1.0, 0.0), ("r", -1.0, math.pi)):
            th = 12.0 * math.sin(wave + off)                       # +X: towards +Y (up)
            flex = 13.0 + 10.0 * math.sin(wave + off - 0.95)
            foot = th + flex + 66.0 + 9.0 * math.sin(wave + off - 1.9)
            yaw = roll * 0.45
            key[f"thigh_{side}"] = (th, 0.0, yaw)
            key[f"calf_{side}"] = (th + max(3.0, flex), 0.0, yaw)
            key[f"foot_{side}"] = (foot, 0.0, yaw - s * 6.0)
            key[f"ball_{side}"] = (foot + 6.0, 0.0, yaw - s * 6.0)
        return key
    return _frames(T, frame)


TREAD_SECONDS = 2.4


def tread_keys(rig):
    """Treading water upright: the forearms scull in and out at chest depth with the palms tilted into each stroke, the
    legs do an alternating eggbeater kick, and the body bobs with them."""
    rig = _rig(rig)
    T, hs = TREAD_SECONDS, rig.height_scale

    def frame(t):
        a = 2.0 * math.pi * t / T
        arms = {}
        for side, s, p in (("l", 1.0, 0.0), ("r", -1.0, 0.35)):
            x, v = math.sin(2.0 * a + p), math.cos(2.0 * a + p)
            # sweeping out the palm faces down and out, sweeping in down and in: it always pushes water down
            arms[side] = dict(wrist=(s * (0.36 + 0.23 * x) * rig.arm_len, (-0.60 + 0.05 * x) * rig.arm_len, (-0.47 - 0.025 * v) * rig.arm_len),
                              bend=(s * 1.0, 0.35, -0.65), hand=((s * (0.12 + 0.35 * x), -0.95, 0.02), (s * 0.55 * v, -0.12, -0.9)),
                              fingers="paddle")
        upper = {
            "pelvis": (9.0, 1.5 * math.sin(a), 2.0 * math.sin(a + 0.5)), "spine_01": (5.0, 0.5 * math.sin(a), 1.0 * math.sin(a + 0.5)),
            "spine_02": (3.0, -0.5 * math.sin(a), 0.0), "spine_03": (2.0, -1.0 * math.sin(a), -1.5 * math.sin(a + 0.5)),
            "neck_01": (-4.0, 0.0, 1.5 * math.sin(a + 1.0)), "head": (-9.0 + 0.8 * math.sin(2 * a), 1.0 * math.sin(a), 5.0 * math.sin(a + 1.0)),
        }
        bob = 0.014 * math.sin(2.0 * a - 0.6) * hs
        key, _ = G._assemble(rig, G.IDLE, (0.004 * math.sin(a) * hs, 0.0, rig.joint["pelvis"].z + bob), upper, None, arms)
        for side, s, off in (("l", 1.0, 0.0), ("r", -1.0, math.pi)):
            k = a + off
            hip = -46.0 - 13.0 * math.sin(k)                       # thighs forward (seated)
            knee = 78.0 + 27.0 * math.sin(k + 1.2)
            # knees wide, the shins circling: out and round as they come forward, in as they push down
            out = -s * (19.0 + 5.0 * math.cos(k))
            shin = out + s * 21.0 * math.cos(k + 0.5)
            foot = hip + knee + 14.0 * math.sin(k - 0.4) + 8.0
            key[f"thigh_{side}"] = (hip, out, 0.0)
            key[f"calf_{side}"] = (hip + knee, shin, 0.0)
            key[f"foot_{side}"] = (foot, shin * 0.8, s * 16.0)
            key[f"ball_{side}"] = (foot + 5.0, shin * 0.8, s * 16.0)
        return key
    return _frames(T, frame)
