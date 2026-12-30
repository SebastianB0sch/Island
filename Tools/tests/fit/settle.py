"""Run under bpy by test_cast_fit.py: what the fit check takes for skin, ink and cloth, and settle_skin on a leg of two bones
whose sleeve follows the lower bone and whose skin follows the upper one. Prints one JSON line."""
import json
import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(ROOT / "Tools"), str(ROOT / "Tools" / ".blender_site")]

import bpy                                       # noqa: E402
import numpy as np                               # noqa: E402

from dai.anime import fitcheck as F              # noqa: E402

RINGS, SIDES = 21, 24


def tube(name, material, radius, arm, share, rings=RINGS):
    """A tube round the z axis from 0 to 1, its radius a number or a function of z; share(z): how much of a ring
    follows the lower bone."""
    wide = radius if callable(radius) else lambda z: radius
    v = [(wide(r / (rings - 1)) * math.cos(2 * math.pi * s / SIDES), wide(r / (rings - 1)) * math.sin(2 * math.pi * s / SIDES),
          r / (rings - 1)) for r in range(rings) for s in range(SIDES)]
    f = [(r * SIDES + s, r * SIDES + (s + 1) % SIDES, (r + 1) * SIDES + (s + 1) % SIDES, (r + 1) * SIDES + s)
         for r in range(rings - 1) for s in range(SIDES)]
    me = bpy.data.meshes.new(name)
    me.from_pydata(v, [], f)
    me.materials.append(bpy.data.materials.new(material))
    ob = bpy.data.objects.new(name, me)
    bpy.context.scene.collection.objects.link(ob)
    lower, upper = ob.vertex_groups.new(name="lower"), ob.vertex_groups.new(name="upper")
    for i, p in enumerate(v):
        k = share(p[2])
        lower.add([i], k, "REPLACE")
        upper.add([i], 1.0 - k, "REPLACE")
    ob.parent = arm
    ob.modifiers.new("Armature", "ARMATURE").object = arm
    return ob


class Body:
    """The part of wardrobe.VBody that _mark_lining asks for."""

    def __init__(self, ob):
        from mathutils.bvhtree import BVHTree
        self.co = np.array([v.co[:] for v in ob.data.vertices])
        self.tris = np.array(F._tris([tuple(p.vertices) for p in ob.data.polygons]))
        self.bvh = BVHTree.FromPolygons(self.co.tolist(), self.tris.tolist())

    def nearest(self, P):
        return None, None, np.array([self.bvh.find_nearest(p)[2] for p in P])


def lining(skin, radius, arm, flip):
    """How many faces of a tube are marked as lining, its faces turned to the skin or away from it."""
    from dai.anime import wardrobe
    ob = tube("wall", "M_wall_Cloth", radius, arm, lambda z: 0.0)
    if flip:
        ob.data.flip_normals()
    wardrobe._mark_lining(ob, Body(skin), len(ob.data.polygons))
    return int(F._lining(ob.data).sum())


def main():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    data = bpy.data.armatures.new("arm")
    arm = bpy.data.objects.new("arm", data)
    bpy.context.scene.collection.objects.link(arm)
    bpy.context.view_layer.objects.active = arm
    bpy.ops.object.mode_set(mode="EDIT")
    for name, a, b in (("lower", 0.0, 0.5), ("upper", 0.5, 1.0)):
        e = data.edit_bones.new(name)
        e.head, e.tail = (0, 0, a), (0, 0, b)
    bpy.ops.object.mode_set(mode="OBJECT")

    smooth = lambda x: min(max(x, 0.0), 1.0)
    skin = tube("body", "M_VRoid_Skin", 0.050, arm, lambda z: smooth((0.45 - z) / 0.1 + 0.5))
    cloth = tube("wardrobe", "M_test_Cloth", 0.054, arm, lambda z: smooth((0.60 - z) / 0.1 + 0.5))
    # the takes: the upper bone turns up to 50 degrees about its foot
    frames = []
    for deg in np.linspace(0.0, 50.0, 6):
        a, turn = math.radians(deg), np.eye(4)
        turn[1:3, 1:3] = [[math.cos(a), -math.sin(a)], [math.sin(a), math.cos(a)]]
        there, back = np.eye(4), np.eye(4)
        there[2, 3], back[2, 3] = 0.5, -0.5
        frames.append([np.eye(4), there @ turn @ back])
    F._pose_matrices = lambda arm, bones, step=0: np.array(frames)[:, [["lower", "upper"].index(b) for b in bones]]

    before = np.array([v.co[:] for v in skin.data.vertices])
    drop, dropped = F.drop_hidden, []
    F.drop_hidden = lambda *a, **k: dropped.append(0)            # first what is bound, on its own; then what is removed
    first, left = F.settle_skin(skin, cloth, arm, lambda *a: None)
    after = np.array([v.co[:] for v in skin.data.vertices])
    W = F._bone_weights(skin, ["lower", "upper"])
    again = F.settle_skin(skin, cloth, arm, lambda *a: None)
    F.drop_hidden = drop
    faces = len(skin.data.polygons)
    gone = drop(skin, cloth, arm, F._pose_matrices(arm, ["lower", "upper"]), lambda *a: None)
    # a wide sleeve hides as much, but one can look into it
    wide = [tube("bare", "M_VRoid_Skin", 0.050, arm, lambda z: 0.0), tube("wide", "M_wide_Cloth", 0.075, arm, lambda z: 0.0)]
    kept = drop(*wide, arm, F._pose_matrices(arm, ["lower", "upper"]), lambda *a: None)
    # a wall that only lines the garment covers nothing
    from dai.anime.wardrobe import LINING
    flag = cloth.data.attributes.new(LINING, "BOOLEAN", "FACE")
    flag.data.foreach_set("value", np.ones(len(cloth.data.polygons), bool))
    lined = len(F._cloth_surface(cloth, arm)[2])
    # at rest already through it: the ink of skin that lies close under its sleeve, and a coarse skin's faces at a waist
    still = lambda z: 0.0
    F.drop_hidden = lambda *a, **k: 0
    close = F.settle_skin(tube("near", "M_VRoid_Skin", 0.0535, arm, still), tube("sleeve", "M_close_Cloth", 0.054, arm, still),
                          arm, lambda *a: None)
    coarse = tube("coarse", "M_VRoid_Skin", 0.050, arm, still, rings=3)
    coarse_faces = len(coarse.data.polygons)
    waist = tube("waist", "M_waist_Cloth", lambda z: 0.054 - 0.012 * max(0.0, 1.0 - abs(z - 0.25) / 0.15), arm, still)
    arm.pose.bones["upper"].rotation_mode = "QUATERNION"
    arm.pose.bones["upper"].rotation_quaternion = (0.9, 0.4, 0.0, 0.0)
    between = F.settle_skin(coarse, waist, arm, lambda *a: None)
    left_faces = len(coarse.data.polygons)
    turned = max(abs(a - b) for row, one in zip(arm.pose.bones["upper"].matrix_basis, np.eye(4)) for a, b in zip(row, one))
    F.drop_hidden = drop
    coarse = tube("coarse2", "M_VRoid_Skin", 0.050, arm, still, rings=3)
    for o in bpy.context.scene.objects:
        o.select_set(o in (coarse, waist))
    bpy.context.view_layer.objects.active = coarse
    bpy.ops.object.join()
    report = F.audit(coarse, arm, [])[0]["Rest"]
    body = tube("skin3", "M_VRoid_Skin", 0.050, arm, still)
    walls = [lining(body, 0.054, arm, False), lining(body, 0.053, arm, True), lining(body, 0.049, arm, False)]
    far = np.abs(before[:, 2] - 0.5) > 0.35
    print("FIT " + json.dumps(dict(
        close=close, between=between, cut=coarse_faces - left_faces, left_faces=left_faces, turned=float(turned), report=report, walls=walls, faces=faces, gone=gone, kept=kept, lined=lined, first=first, left=left, again=again[0], weights=[float(W.sum(1).min()), float(W.sum(1).max())],
        moved=float(np.linalg.norm(after - before, axis=1).max()), moved_far=float(np.linalg.norm((after - before)[far], axis=1).max()),
        layers={m: F._layer_of(m) for m in ("M_test_Cloth", "M_test_JacketTint", "M_Anime_OutlineSkin", "M_Anime_Outline")},
        above=[F.LAYER["Cloth"] > F.LAYER[b] for b in F.BARE],
        unmeasured=F.over_budget(dict(layers=False, poses={})))))


main()
