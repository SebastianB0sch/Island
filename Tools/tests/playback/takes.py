"""Write the reference pose and the takes of one skeleton group, read back from the exported FBX files, as text for
playback.cpp (UE component space: X the character's left, Y forward, Z up, cm). Needs bpy.

    python takes.py <group> <mesh> <out.txt>          e.g. VroidC SK_Anime_StudentM1 takes.txt
"""
import sys
from pathlib import Path

import bpy
from mathutils import Matrix

ANIME = Path(__file__).resolve().parents[3] / "DuelAcademyIsland" / "SourceAssets" / "Meshes" / "Characters" / "Anime"
STATES = ("Idle", "Walk", "Run", "Sprint", "Jump", "Fall", "Land", "Swim", "Tread", "Talk", "Duel", "Wave", "Yes", "No", "Clap", "Interact",
          "Fidget1", "Fidget2", "Sit", "Ride")
FLIP = Matrix.Diagonal((1, -1, 1, 1))


def load(path, fps):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.context.scene.render.fps = fps
    bpy.ops.import_scene.fbx(filepath=str(path))
    return next(o for o in bpy.data.objects if o.type == "ARMATURE")


def text(m):
    m = FLIP @ m @ FLIP
    q, t = m.to_quaternion(), m.translation * 100
    return "%.6f %.6f %.6f %.6f %.4f %.4f %.4f" % (q.x, q.y, q.z, q.w, *t)


def rigid(m):
    return Matrix.LocRotScale(m.translation, m.to_quaternion(), None)


def main(group, mesh, out):
    arm = load(ANIME / (mesh + ".fbx"), 30)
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
    with open(out, "w", encoding="utf-8") as f:
        f.write("%d\n" % len(bones))
        for n in bones:
            f.write("%s %d %s\n" % (n, bones.index(parent[n]) if parent[n] else -1, text(local(rest, n))))
        for state in STATES:
            fps = 60 if state in ("Walk", "Run", "Sprint") else 30
            arm = load(ANIME / ("A_Anime_%s_%s.fbx" % (group, state)), fps)
            first, last = (int(round(v)) for v in arm.animation_data.action.frame_range)
            f.write("%s %d %d\n" % (state, fps, last - first + 1))
            for frame in range(first, last + 1):
                bpy.context.scene.frame_set(frame)
                world = dict(rest)
                for n in bones:            # (a bone the take does not have keeps its reference pose)
                    pb = arm.pose.bones.get(n)
                    world[n] = rigid(arm.matrix_world @ pb.matrix) if pb else world[parent[n]] @ local(rest, n)
                for n in bones:
                    f.write(text(local(world, n)) + "\n")


if __name__ == "__main__":
    main(*sys.argv[-3:])
