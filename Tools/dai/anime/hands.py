"""
Hands and arms of the cast's takes: hinge-true arm frames, wrist pronation and finger poses.

A T-posed character has its palms down, its elbows hinging forward and its fingers straight. Aiming the arm
bones along a direction with the shortest rotation keeps all of that: forearms flex with the palms still facing
the ground and every finger stays stretched, which is what makes a take read as a posed doll. Here

  * every arm bone is placed by a direction *and* its elbow hinge, so a bent arm carries the thumb up and the palm
    inwards like a real forearm, and pronation / supination is an explicit angle shared between the forearm
    and the wrist (the skin does not wring at the cuff);
  * the hand gets wrist flexion and deviation, or a world-space orientation (clapping, pushing a door);
  * the shoulder blade follows the arm (about a third of the elevation past ~35 deg, and it protracts for a reach);
  * the fingers are posed joint by joint from a small library (relaxed, loose fist, open palm, card grip ...),
    each finger curling a little more than its neighbour towards the little finger, as relaxed hands do.

Everything is expressed as a rotation applied on top of the rest (T) pose in armature space, the convention of
takes.pose_action's {"q": ...} offsets. Armature space: the character faces -Y, its left is +X.
"""

import math

from mathutils import Matrix, Quaternion, Vector

X, Y, Z = Vector((1.0, 0.0, 0.0)), Vector((0.0, 1.0, 0.0)), Vector((0.0, 0.0, 1.0))
FORWARD, DOWN = -Y, -Z
SIDES = (("l", 1.0), ("r", -1.0))

FINGERS = ("index", "middle", "ring", "pinky")
# Bone names of the three thumb joints. The VRM 0.x thumbs arrive as thumb_02 / thumb_02.001 / thumb_03 (models.py).
THUMB_CHAINS = (("thumb_02_{s}", "thumb_02_{s}.001", "thumb_03_{s}"), ("thumb_01_{s}", "thumb_02_{s}", "thumb_03_{s}"))

# finger -> (knuckle, middle joint, end joint flexion, spread towards the thumb), degrees;
# thumb -> (opposition under the palm, base flexion, middle flexion, end flexion)
POSES = {
    # a hand hanging or resting with no muscle working: a loose cascade of curl, the thumb beside the index finger
    "relaxed": dict(index=(16, 24, 12, 2), middle=(22, 30, 15, 0), ring=(27, 34, 17, -1), pinky=(29, 34, 17, -3),
                    thumb=(24, 12, 10, 12)),
    # jogging: fingers folded on themselves, the thumb resting on the index finger, nothing clenched
    "loose_fist": dict(index=(46, 72, 34, 0), middle=(52, 78, 38, 0), ring=(56, 80, 40, 0), pinky=(58, 78, 38, -1),
                       thumb=(42, 18, 26, 30)),
    "open": dict(index=(5, 9, 5, 5), middle=(6, 10, 6, 0), ring=(9, 13, 8, -5), pinky=(10, 14, 8, -11),
                 thumb=(8, 2, 6, 6)),
    # conversation: an open, giving hand - never flat
    "palm": dict(index=(8, 16, 9, 4), middle=(14, 22, 12, 0), ring=(20, 27, 14, -3), pinky=(22, 27, 14, -8),
                 thumb=(10, 4, 8, 10)),
    "splay": dict(index=(2, 10, 6, 9), middle=(3, 12, 7, 1), ring=(5, 14, 8, -7), pinky=(6, 14, 8, -15),
                  thumb=(4, -6, 4, 6)),
    # swimming: the fingers nearly together, the palm a shallow paddle
    "paddle": dict(index=(7, 8, 5, -1), middle=(8, 9, 5, 0), ring=(9, 9, 5, 1), pinky=(9, 9, 5, 2),
                   thumb=(18, 14, 8, 8)),
    "flat": dict(index=(5, 7, 4, 0), middle=(5, 8, 4, 0), ring=(6, 8, 4, 0), pinky=(7, 8, 4, 0), thumb=(14, 10, 8, 8)),
    # handlebar grip: wrapped round a 3 cm bar, the thumb underneath
    "grip": dict(index=(52, 62, 30, 0), middle=(56, 66, 32, 0), ring=(58, 66, 32, 0), pinky=(58, 64, 30, 0),
                 thumb=(58, 10, 24, 24)),
    # a hand of cards: held between the thumb and the first two fingers, the others folded behind them
    "cards": dict(index=(34, 34, 12, 2), middle=(42, 40, 16, 0), ring=(52, 56, 26, 0), pinky=(56, 60, 28, -1),
                  thumb=(48, 14, 14, 10)),
    # reaching for a handle: shaped for it before the hand arrives
    "reach": dict(index=(16, 18, 10, 4), middle=(20, 22, 12, 0), ring=(25, 26, 14, -2), pinky=(28, 28, 14, -5),
                  thumb=(30, -2, 8, 10)),
    # personal stances (gait.STANCES): resting on the hip, folded over the other hand, lying on the other arm
    "hip": dict(index=(6, 26, 16, 0), middle=(10, 30, 18, 0), ring=(14, 32, 20, 0), pinky=(18, 34, 20, -1),
                thumb=(4, -4, 4, 6)),
    "clasp": dict(index=(20, 36, 20, 0), middle=(24, 40, 22, 0), ring=(26, 42, 24, 0), pinky=(28, 40, 22, 0),
                  thumb=(26, 10, 10, 12)),
    "fold": dict(index=(18, 30, 16, 0), middle=(22, 34, 18, 0), ring=(26, 36, 20, 0), pinky=(28, 36, 20, -1),
                 thumb=(16, 6, 8, 10)),
    "point": dict(index=(8, 6, 4, 0), middle=(52, 66, 32, 0), ring=(58, 72, 34, 0), pinky=(60, 72, 34, 0),
                  thumb=(44, 16, 24, 26)),
}


def mix(a, b, t):
    """Blend two finger poses (names or dicts)."""
    a = POSES[a] if isinstance(a, str) else a
    b = POSES[b] if isinstance(b, str) else b
    return {k: tuple(u + (v - u) * t for u, v in zip(a[k], b[k])) for k in a}


def frame(rest_dir, rest_hinge, direction, hinge):
    """Rotation carrying (rest_dir, rest_hinge) onto (direction, hinge); hinges are squared up to the directions."""
    def basis(d, h):
        d = Vector(d).normalized()
        h = Vector(h)
        h = h - d * h.dot(d)
        if h.length < 1e-6:
            h = d.orthogonal()
        h.normalize()
        return Matrix((d, h, d.cross(h))).transposed()
    return (basis(direction, hinge) @ basis(rest_dir, rest_hinge).transposed()).to_quaternion()


def _twist(q, axis):
    """Signed angle (radians) of the part of `q` that turns about `axis`."""
    a = 2.0 * math.atan2(Vector((q.x, q.y, q.z)).dot(axis), q.w)
    return (a + math.pi) % (2.0 * math.pi) - math.pi


def arm_frames(rig, side, upper, fore, bend, pron=20.0, flex=0.0, dev=0.0, hand=None, weight=1.0, share=0.5):
    """Rotations (armature space, on top of the rest pose) of the upper arm, the forearm and the hand.

    upper / fore: segment directions, bend: where the elbow points. pron: pronation in degrees (0 = the thumb
    leads the bend, + turns the palm down / back), flex: wrist flexion towards the palm, dev: deviation
    towards the thumb. hand = (finger direction, palm normal) places the hand in the world instead (`weight` blends
    towards it). The forearm shows `share` of the twist between elbow and hand, the wrist the rest."""
    s = 1.0 if side == "l" else -1.0
    rest_u, rest_f = rig.seg[f"upperarm_{side}"], rig.seg[f"lowerarm_{side}"]
    upper, fore = Vector(upper).normalized(), Vector(fore).normalized()
    # The side the elbow is on is told from the line between shoulder and wrist: measured against the upper arm it
    # changes sign once the elbow swings past `bend` (the recovery of a crawl), and the arm would turn inside out.
    hinge = Vector(bend).cross(upper + fore)
    cross = upper.cross(fore)
    if cross.length > 0.12:                 # a bent arm defines its own hinge; a straight one uses the elbow direction
        hinge = cross if hinge.length < 1e-6 or cross.dot(hinge) >= 0.0 else -cross
    q_u = frame(rest_u, rest_u.cross(FORWARD), upper, hinge)
    q_f = frame(rest_f, rest_f.cross(FORWARD), fore, hinge)
    p = math.radians(pron)
    wrist = Quaternion(X, p) @ Quaternion(Y * s, math.radians(flex)) @ Quaternion(Z * s, -math.radians(dev))
    q_h, twist, axis = q_f @ wrist, p, X
    if hand is not None and weight > 0.0:
        placed = frame(X * s, DOWN, Vector(hand[0]), Vector(hand[1]))
        q_h = q_h.slerp(placed, weight)
        # near the twist the elbow asks for, so the forearm never spins the long way round
        turn = _twist(q_f.inverted() @ q_h, X)
        twist = turn if abs(turn) < math.radians(150.0) else math.copysign(math.radians(150.0), p)
    return q_u, q_f @ Quaternion(axis, share * twist), q_h


def blade(side, upper):
    """Scapulohumeral rhythm: (0, roll, yaw) degrees the clavicle adds for an upper arm pointing along `upper`."""
    s = 1.0 if side == "l" else -1.0
    u = Vector(upper).normalized()
    elevation = math.degrees(math.acos(max(-1.0, min(1.0, -u.z))))
    over = max(0.0, elevation - 35.0)
    raise_ = 24.0 * (1.0 - math.exp(-over * 0.30 / 24.0))
    reach = max(-0.6, min(1.0, -u.y))             # forward + / backward -
    return 0.0, -s * raise_, -s * 9.0 * reach


def finger_keys(rig, side, q_hand, pose, scale=1.0):
    """{finger bone: {"q": rotation}} for the finger bones this skeleton has."""
    pose = POSES[pose] if isinstance(pose, str) else pose
    s = 1.0 if side == "l" else -1.0
    out = {}
    for f in FINGERS:
        k, m, e, spread = pose[f]
        q = q_hand @ Quaternion(Z * s, -math.radians(spread))
        for i, a in enumerate((k, m, e)):
            q = q @ Quaternion(Y * s, math.radians(a * scale))
            name = f"{f}_0{i + 1}_{side}"
            if name in rig.rest:
                out[name] = {"q": tuple(q)}
    chain = next((c for c in (tuple(n.format(s=side) for n in names) for names in THUMB_CHAINS)
                  if all(n in rig.rest for n in c)), None)
    if chain:
        opp, base, mid, end = pose["thumb"]
        t = (rig.joint[chain[1]] - rig.joint[chain[0]]).normalized()
        # flexing folds the thumb across the palm: towards the fingers and a little under them
        toward = Vector((s * 0.85, 0.35, -0.55))
        axis = t.cross(toward).normalized()
        q = q_hand @ Quaternion(X, math.radians(opp)) @ Quaternion(axis, math.radians(base))
        out[chain[0]] = {"q": tuple(q)}
        q = q @ Quaternion(axis, math.radians(mid))
        out[chain[1]] = {"q": tuple(q)}
        q = q @ Quaternion(axis, math.radians(end))
        out[chain[2]] = {"q": tuple(q)}
    return out


def finger_bones(names):
    """The finger bones among `names` (keyed by the takes when the skeleton has them)."""
    out = set()
    for side in ("l", "r"):
        out |= {f"{f}_0{i}_{side}" for f in FINGERS for i in (1, 2, 3)}
        for c in THUMB_CHAINS:
            out |= {n.format(s=side) for n in c}
    return out & set(names)


def swing(side, forward, out, elbow, carry=0.18):
    """Directions of a hanging arm: forward swing, abduction and elbow flexion in degrees.
    Returns (upper direction, forearm direction, elbow direction)."""
    s = 1.0 if side == "l" else -1.0
    f, a = math.radians(forward), math.radians(out)
    upper = Vector((s * math.sin(a), -math.sin(f) * math.cos(a), -math.cos(f) * math.cos(a)))
    back = Vector((s * carry, 1.0, 0.0))                    # the elbow points back and slightly out
    bend = (back - upper * back.dot(upper)).normalized()
    hinge = bend.cross(upper).normalized()
    return upper, Quaternion(hinge, math.radians(elbow)) @ upper, bend
