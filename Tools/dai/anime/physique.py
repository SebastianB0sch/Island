"""
Body proportions of the VRoid bases: longer, tapered legs, narrow ankles and wrists, a drawn-in waist, smaller
hands and feet - the build of a current action-RPG cast instead of the sample avatars' doll-like tubes.

Every skeleton bone gets a scale along its own axis and one across it that may change along the bone; the mesh
follows through its own skin weights (so joints stay smooth) and the bones move with it. It runs right after
the import (models.build_model), before anything is measured: garments, retargeting and hem chains all read the
finished body. The head only changes size (HEAD), its morph targets with it.

PHYSIQUE[base] = {bone (without _l / _r): (along, across at the head, across at the tail)}; torso bones take
(height, width, depth).
"""

import bpy
import numpy as np

TORSO = ("pelvis", "spine_01", "spine_02", "spine_03", "neck_01")

_GIRL = {
    "pelvis": (1.0, 0.97, 0.98), "spine_01": (1.02, 0.94, 0.95), "spine_02": (1.0, 0.95, 0.97),
    "spine_03": (0.99, 0.96, 0.98), "neck_01": (1.03, 0.94, 0.94),
    "clavicle": (0.96, 1.0, 1.0),
    "thigh": (1.08, 0.98, 0.93), "calf": (1.11, 0.92, 0.84), "foot": (0.97, 0.88, 0.90), "ball": (0.97, 0.90, 0.90),
    "upperarm": (1.0, 0.95, 0.92), "lowerarm": (1.02, 0.92, 0.88), "hand": (0.93, 0.90, 0.90),
}
_BOY = {
    "pelvis": (1.0, 0.95, 0.96), "spine_01": (1.0, 0.89, 0.92), "spine_02": (1.0, 0.95, 0.96),
    "spine_03": (1.0, 1.06, 1.00), "neck_01": (1.02, 0.98, 0.98),
    "clavicle": (1.13, 1.0, 1.0),
    "thigh": (1.07, 0.95, 0.89), "calf": (1.08, 0.88, 0.82), "foot": (0.95, 0.86, 0.88), "ball": (0.94, 0.88, 0.88),
    "upperarm": (1.0, 0.95, 0.92), "lowerarm": (1.02, 0.92, 0.88), "hand": (0.92, 0.90, 0.90),
}
# Size of the head about the jaw joint: duelists are drawn some 6.5 heads tall, the sample avatars stand 7.5.
HEAD = {"vroid_a": 1.09, "vroid_b": 1.09, "vroid_c": 1.12}
PHYSIQUE = {"vroid_a": _GIRL, "vroid_b": _GIRL, "vroid_c": _BOY}


# chunky trainer soles: (thickness of the base's sole, what is left of it) in metres
SOLES = {"vroid_b": (0.045, 0.022), "vroid_c": (0.050, 0.030)}


def _strip(name):
    return name[:-2] if name.endswith(("_l", "_r")) else name


class _Bone:
    """One bone's map from the old rest shape to the new one."""

    def __init__(self, head, tail, spec, torso):
        self.h = np.array(head, np.float64)
        d = np.array(tail, np.float64) - self.h
        self.len = max(float(np.linalg.norm(d)), 1e-6)
        self.d = d / self.len
        self.spec, self.torso = spec, torso
        self.h2 = self.h.copy()

    def __call__(self, p):
        q = np.asarray(p, np.float64).reshape(-1, 3) - self.h
        if self.spec is None:
            return self.h2 + q
        if self.torso:
            hgt, wid, dep = self.spec
            return self.h2 + q * np.array([wid, dep, hgt])
        along, a0, a1 = self.spec
        s = q @ self.d
        t = np.clip(s / self.len, 0.0, 1.0)
        t = t * t * (3.0 - 2.0 * t)
        ax = s[:, None] * self.d
        return self.h2 + ax * along + (q - ax) * (a0 + (a1 - a0) * t)[:, None]


def reshape(arm, meshes, base, log=print):
    """Re-proportion a loaded base model (armature rest pose and meshes) in place. Returns the rise of the head."""
    table = PHYSIQUE.get(base)
    if not table:
        return 0.0
    bones = arm.data.bones
    order = []

    def walk(b):
        order.append(b)
        for c in b.children:
            walk(c)
    for b in bones:
        if b.parent is None:
            walk(b)
    maps, spec_of = {}, {}
    for b in order:
        name = _strip(b.name)
        par = b.parent.name if b.parent else None
        if name in table:
            spec = (table[name], name in TORSO)
        elif name == "head":
            spec = ((HEAD.get(base, 1.0),) * 3, True)          # (True: eye and hair bones scale with it)
        elif par is None:
            spec = (None, False)
        elif name.split("_")[0] in ("thumb", "index", "middle", "ring", "pinky"):
            k = table["hand"]
            spec = (k, False)
        else:
            spec = spec_of[par] if spec_of[par][1] or spec_of[par][0] is None else (None, False)
        # the end of a chain has no child to point at: the bone's own tail
        kids = [c for c in b.children if _strip(c.name) in table]
        tail = kids[0].head_local if len(kids) == 1 else b.tail_local
        m = _Bone(b.head_local, tail, spec[0], spec[1])
        if par is not None:
            m.h2 = maps[par](m.h)[0]
        maps[b.name], spec_of[b.name] = m, spec
    from .models import MORPH_ATTR
    for o in meshes:                                            # the facial rig grows with the face
        for at in [x for x in o.data.attributes if x.name.startswith(MORPH_ATTR)]:
            dv = np.empty(len(o.data.vertices) * 3, np.float32)
            at.data.foreach_get("vector", dv)
            at.data.foreach_set("vector", dv * HEAD.get(base, 1.0))
    old_floor = min(float(np.min(_coords(o)[:, 2])) for o in meshes)
    moved, floor = {}, np.inf
    for o in meshes:
        co = _coords(o)
        out, tot = np.zeros_like(co), np.zeros(len(co))
        names = [g.name for g in o.vertex_groups]
        by = {}
        for v in o.data.vertices:
            for e in v.groups:
                if e.weight > 0.0 and names[e.group] in maps:
                    by.setdefault(names[e.group], ([], []))
                    by[names[e.group]][0].append(v.index)
                    by[names[e.group]][1].append(e.weight)
        for name, (idx, w) in by.items():
            idx, w = np.array(idx), np.array(w)
            out[idx] += maps[name](co[idx]) * w[:, None]
            tot[idx] += w
        loose = tot < 1e-6
        out[~loose] /= tot[~loose][:, None]
        out[loose] = maps["head"](co[loose]) if loose.any() else out[loose]
        moved[o.name] = out
        floor = min(floor, float(out[:, 2].min()))
    if base in SOLES:
        # thinner soles: everything above them comes down by the difference
        thick, left = SOLES[base]
        for out in moved.values():
            z = out[:, 2] - floor
            out[:, 2] = floor + np.where(z < thick, z * left / thick, z - (thick - left))
        for m in maps.values():
            m.h2 = m.h2 - np.array([0.0, 0.0, thick - left])
    lift = np.array([0.0, 0.0, old_floor - floor])
    for o in meshes:
        o.data.vertices.foreach_set("co", (moved[o.name] + lift).ravel())
        o.data.update()
    ends = {b.name: (maps[b.name].h2 + lift, maps[b.name](np.array(b.tail_local))[0] + lift) for b in order}
    rise = float(ends["head"][0][2] - maps["head"].h[2])
    for x in bpy.context.scene.objects:
        x.select_set(False)
    arm.select_set(True)
    bpy.context.view_layer.objects.active = arm
    bpy.ops.object.mode_set(mode="EDIT")
    eb = arm.data.edit_bones
    linked = {b.name: b.use_connect for b in eb}
    for b in eb:
        b.use_connect = False
    for b in eb:
        roll = b.roll
        b.head, b.tail = [tuple(p) for p in ends[b.name]]
        b.roll = roll
    for b in eb:
        if linked[b.name] and (b.head - b.parent.tail).length < 1e-5:
            b.use_connect = True
    bpy.ops.object.mode_set(mode="OBJECT")
    log(f"  physique: {base}: head {rise * 100:+.1f} cm")
    return rise


def _coords(obj):
    co = np.empty(len(obj.data.vertices) * 3)
    obj.data.vertices.foreach_get("co", co)
    return co.reshape(-1, 3).astype(np.float64)
