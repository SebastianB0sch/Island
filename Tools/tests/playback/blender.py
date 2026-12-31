"""What takes.py writes, read by Blender's own FBX importer: the reference that keeps its reader honest. Needs bpy.

    python blender.py <group> <mesh> <out.bin> <take>...
"""
import sys
from pathlib import Path

import bpy
import numpy as np
from mathutils import Matrix

ANIME = Path(__file__).resolve().parents[3] / "DuelAcademyIsland" / "SourceAssets" / "Meshes" / "Characters" / "Anime"
FLIP = Matrix.Diagonal((1, -1, 1, 1))


def load(name):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.import_scene.fbx(filepath=str(ANIME / (name + ".fbx")))
    return next(o for o in bpy.data.objects if o.type == "ARMATURE")


def packed(m):
    m = FLIP @ m @ FLIP
    q, t = m.to_quaternion(), m.translation * 100
    return (q.x, q.y, q.z, q.w, *t)


def rigid(m):
    return Matrix.LocRotScale(m.translation, m.to_quaternion(), None)


def main(group, mesh, out, *states):
    arm = load(mesh)
    bones = []

    def walk(b):
        bones.append(b.name)
        for c in b.children:
            walk(c)
    for b in arm.data.bones:
        if not b.parent:
            walk(b)
    rest = {n: rigid(arm.matrix_world @ arm.data.bones[n].matrix_local) for n in bones}
    parent = {n: arm.data.bones[n].parent.name if arm.data.bones[n].parent else None for n in bones}

    def local(world, n):
        return world[parent[n]].inverted() @ world[n] if parent[n] else world[n]
    head = ["%d" % len(bones)] + ["%s %d" % (n, bones.index(parent[n]) if parent[n] else -1) for n in bones]
    poses = [packed(local(rest, n)) for n in bones]
    for state in states:
        arm = load("A_Anime_%s_%s" % (group, state))
        first, last = (int(round(v)) for v in arm.animation_data.action.frame_range)
        head.append("%s %g %d" % (state, bpy.context.scene.render.fps, last - first + 1))
        for frame in range(first, last + 1):
            bpy.context.scene.frame_set(frame)
            world = {}
            for n in bones:            # (a bone the take does not have keeps its reference pose)
                pb = arm.pose.bones.get(n)
                world[n] = rigid(arm.matrix_world @ pb.matrix) if pb else world[parent[n]] @ local(rest, n) if parent[n] else rest[n]
            poses += [packed(local(world, n)) for n in bones]
    with open(out, "wb") as f:
        f.write(("\n".join(head) + "\n\n").encode("utf-8") + np.array(poses, "<f4").tobytes())


if __name__ == "__main__":
    main(*(sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]))
