"""Hands for every take: fingers that rest, hold or make a fist instead of the base model's flat rest pose.

The takes only drive the body (retarget._driven); key_hands() adds the finger bones of the base's own rig to a finished
action. A pose is per hand: `curl` - degrees each finger bends at its three joints, index .. pinky, more towards the little
finger as in a real hand at rest -, `close` - how far the fingers are drawn together - and the thumb's
(in: towards the index finger, across: over the palm, bend: its two outer joints).
Bends are given in the rest pose (arms out, palms down) and applied in each bone's own frame, so they hold in any arm pose."""
import math

from mathutils import Quaternion, Vector

FINGERS = ("index", "middle", "ring", "pinky")


def _pose(index, middle, ring, pinky, thumb=(20.0, 22.0, 14.0), close=1.0):
    return dict(curl=dict(index=index, middle=middle, ring=ring, pinky=pinky), thumb=thumb, close=close)


HANDS = {
    "relaxed": _pose((14, 22, 12), (20, 28, 16), (26, 34, 18), (30, 36, 20)),
    "fist": _pose((66, 82, 48), (72, 86, 50), (76, 86, 50), (78, 84, 48), thumb=(26.0, 48.0, 34.0)),
    "runner": _pose((40, 56, 30), (46, 60, 32), (50, 62, 34), (52, 60, 34), thumb=(26.0, 36.0, 24.0)),
    "hip": _pose((6, 26, 16), (10, 30, 18), (14, 32, 20), (18, 34, 20), thumb=(-6.0, 6.0, 8.0)),
    "clasp": _pose((22, 42, 24), (24, 44, 26), (26, 44, 26), (28, 42, 24), thumb=(16.0, 26.0, 14.0)),
    "grip": _pose((26, 40, 22), (30, 44, 24), (32, 44, 24), (34, 42, 24), thumb=(10.0, 24.0, 16.0)),
    "hold": _pose((56, 74, 40), (60, 78, 42), (62, 78, 42), (64, 74, 40), thumb=(20.0, 40.0, 28.0)),
    "pocket": _pose((24, 36, 20), (30, 42, 22), (34, 44, 24), (36, 44, 24), thumb=(4.0, 10.0, 10.0)),
    "open": _pose((4, 10, 6), (7, 13, 8), (12, 18, 10), (16, 22, 12), thumb=(4.0, 8.0, 8.0), close=0.4),
    "flat": _pose((3, 6, 4), (3, 6, 4), (4, 7, 4), (5, 8, 4), thumb=(24.0, 8.0, 6.0)),
}
# the hands of the shared takes: (left, right); every other take has relaxed hands
TAKE_HANDS = {"Run": ("runner", "runner"), "Swim": ("flat", "flat"), "Clap": ("flat", "flat"), "Wave": ("relaxed", "open"),
              "Talk": ("relaxed", "open"), "Jump": ("runner", "runner"), "Fall": ("open", "open"),
              "Duel": ("relaxed", "relaxed")}


def _chain(arm, finger, side):
    """The finger's bones from the knuckle out, by the hierarchy: the bases' thumbs carry a duplicate name (…_02_l.001)."""
    hand = arm.data.bones.get(f"hand_{side}")
    bone = next((b for b in hand.children if b.name.startswith(finger + "_")), None) if hand else None
    out = []
    while bone is not None:
        out.append(bone)
        bone = next((b for b in bone.children if b.name.startswith(finger + "_")), None)
    return out


def _turn(axis, degrees):
    return Quaternion(Vector(axis), math.radians(degrees))


def _rotations(arm, pose, side, amount=1.0):
    """{bone name: rotation in the bone's own frame}"""
    s = 1.0 if side == "l" else -1.0              # the right hand mirrors the left: y and z turns change sign
    out = {}

    def put(bone, q):
        rest = bone.matrix_local.to_quaternion()
        out[bone.name] = rest.inverted() @ q @ rest

    for finger in FINGERS:
        for k, bone in enumerate(_chain(arm, finger, side)[:3]):
            q = _turn((0.0, 1.0, 0.0), s * pose["curl"][finger][k] * amount)
            if k == 0:                            # the bases' index finger stands off a few degrees
                first, last = bone.head_local, _chain(arm, finger, side)[-1].head_local
                off = math.degrees(math.atan2(last.y - first.y, abs(last.x - first.x)))
                q = q @ _turn((0.0, 0.0, 1.0), -s * off * pose["close"])
            put(bone, q)
    into, across, bend = pose["thumb"]
    for k, bone in enumerate(_chain(arm, "thumb", side)[:3]):
        if k == 0:
            put(bone, _turn((1.0, 0.0, 0.0), 0.5 * across * amount) @ _turn((0.0, 1.0, 0.0), s * 0.8 * across * amount)
                @ _turn((0.0, 0.0, 1.0), s * into))
        else:
            put(bone, _turn((0.0, 0.0, 1.0), s * bend * amount) @ _turn((0.0, 1.0, 0.0), s * 0.5 * bend * amount))
    return out


def key_hands(arm, action, pose=("relaxed", "relaxed"), alive=False):
    """Key both hands over the whole action; alive: the fingers open and close a little, once per loop."""
    data = arm.animation_data or arm.animation_data_create()
    if data.action is not action:
        from . import retarget as RT
        RT._assign(arm, action)
    f0, f1 = (int(round(v)) for v in action.frame_range)
    frames = [f0] if not alive else [f0 + (f1 - f0) * i // 12 for i in range(13)]
    for side, name in zip(("l", "r"), pose):
        prev = {}
        for f in frames:
            phase = 2.0 * math.pi * (f - f0) / max(1, f1 - f0)
            amount = 1.0 + (0.10 * math.sin(phase + (0.5 if side == "l" else 2.2)) if alive else 0.0)
            for bname, q in _rotations(arm, HANDS[name], side, amount).items():
                pb = arm.pose.bones[bname]
                pb.rotation_mode = "QUATERNION"
                if bname in prev:
                    q.make_compatible(prev[bname])
                prev[bname] = q
                pb.rotation_quaternion = q
                pb.keyframe_insert("rotation_quaternion", frame=f, group=bname)
    return action
