"""
Keys authored takes onto a character's skeleton (whatever its proportions): gait.py and performance.py solve every
frame in armature space, pose_action turns those world-space offsets into bone keys.
"""

import math

import bpy
from mathutils import Euler, Matrix, Quaternion, Vector

from . import hands as H
from . import skeleton as S


def _rot(m):
    return m.to_3x3().normalized().to_quaternion()


def _assign(arm, action):
    ad = arm.animation_data or arm.animation_data_create()
    ad.action = action
    if action is not None and hasattr(ad, "action_slot") and ad.action_slot is None and len(action.slots):
        ad.action_slot = action.slots[0]


def hierarchy(arm):
    """Bone names parent-first."""
    out = []

    def walk(b):
        out.append(b.name)
        for c in b.children:
            walk(c)
    for b in arm.data.bones:
        if b.parent is None:
            walk(b)
    return out


def _driven(arm):
    """Bones a take keys: the UE-Mannequin-named body bones and the finger joints present on this skeleton (hair
    and other helper bones keep their rest pose)."""
    names = set(arm.data.bones.keys())
    return (set(S.NAMES) & names) | H.finger_bones(names)


def pose_action(dst_arm, name, keys):
    """Hand-authored take: keys = [(frame, {bone: offset})], solved parent-first. An offset is either
    an XYZ Euler rotation in degrees (world space, applied on top of the rest pose), {"aim": direction,
    "roll": degrees} which points the bone's local Y axis along a world direction, or
    {"seg": direction, "rest": reference} which applies the world rotation that takes a rest-space segment
    direction to a target direction (works on rigs whose bone tails do not follow the limb joints, such as
    imported cast skeletons), or {"q": quaternion} (w, x, y, z), a world rotation on top of the rest pose (arms,
    hands and fingers, see hands.py). A bone without an offset follows its parent. The optional "_pelvis_offset"
    entry moves the pelvis (metres)."""
    out = bpy.data.actions.new(name)
    _assign(dst_arm, out)
    rest = {b.name: b.matrix_local.copy() for b in dst_arm.data.bones}
    rest_q = {k: _rot(m) for k, m in rest.items()}
    order = hierarchy(dst_arm)
    driven = _driven(dst_arm)
    for bname in driven:
        dst_arm.pose.bones[bname].rotation_mode = "QUATERNION"
    prev = {}
    for frame, offsets in keys:
        world = {}
        for bname in order:
            b = dst_arm.data.bones[bname]
            p = b.parent.name if b.parent else None
            if bname not in driven:
                offsets_b = None
            else:
                offsets_b = offsets.get(bname)
            if isinstance(offsets_b, dict) and "q" in offsets_b:
                q = Quaternion(offsets_b["q"]) @ rest_q[bname]
            elif isinstance(offsets_b, dict) and "seg" in offsets_b:
                o = offsets_b
                target = Vector(o["seg"]).normalized()
                ref = Vector(o.get("rest", (0, 1, 0))).normalized()
                q = ref.rotation_difference(target) @ rest_q[bname]
                if o.get("roll"):
                    q = Quaternion(target, math.radians(o["roll"])) @ q
            elif isinstance(offsets_b, dict):
                o = offsets_b
                axis = rest_q[bname] @ Vector((0, 1, 0))
                aim = Vector(o["aim"]).normalized()
                q = axis.rotation_difference(aim) @ rest_q[bname]
                if o.get("roll"):
                    q = Quaternion(aim, math.radians(o["roll"])) @ q
            elif offsets_b is not None:
                e = offsets_b
                q = Euler(tuple(math.radians(v) for v in e), "XYZ").to_quaternion() @ rest_q[bname]
            elif p is not None:
                q = _rot(world[p]) @ rest_q[p].inverted() @ rest_q[bname]
            else:
                q = rest_q[bname]
            pos = rest[bname].translation if p is None else (world[p] @ rest[p].inverted() @ rest[bname]).translation
            if bname == "pelvis" and "_pelvis_offset" in offsets:
                pos = pos + Vector(offsets["_pelvis_offset"])
            world[bname] = Matrix.Translation(pos) @ q.to_matrix().to_4x4()
            if bname not in driven:
                continue
            parent_frame = rest[bname] if p is None else world[p] @ rest[p].inverted() @ rest[bname]
            basis = parent_frame.inverted() @ world[bname]
            pb = dst_arm.pose.bones[bname]
            bq = basis.to_quaternion()
            if bname in prev:
                bq.make_compatible(prev[bname])
            prev[bname] = bq
            pb.rotation_quaternion = bq
            pb.keyframe_insert("rotation_quaternion", frame=frame, group=bname)
            if bname == "pelvis":
                pb.location = basis.translation
                pb.keyframe_insert("location", frame=frame, group=bname)
    out.use_fake_user = True
    return out
