"""
Model sheet of one cast member: the face from the front, three-quarter and side, the head from behind and the whole
figure from the front, three-quarter and back - what one judges a character model by, from a single build.

    python Tools/cast_turnaround.py syrus --out Docs/previews/syrus.png
    python Tools/cast_turnaround.py jaden syrus chazz --out-dir /tmp/sheets --face-only
"""

import argparse
import math
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

BACKDROP = (126, 136, 148)
FACE_VIEWS = (0.0, 35.0, 90.0, 180.0)
FACE_DISTANCE, FACE_HEIGHT = 1.0, 0.105     # m from the head, m above the jaw joint
BODY_VIEWS = (0.0, 35.0, 180.0)


def sheet(cid, out, size=640, samples=12, state="Idle", face_only=False, body_views=BODY_VIEWS, log=print, keep=None):
    import bpy
    from PIL import Image
    from dai import blend
    from dai.anime import build, cast, portrait_cast
    tmp = tempfile.mkdtemp()
    entries = {**portrait_cast.all_entries(), **cast.all_entries()}        # the speakers without a body in the game as well
    first = os.path.join(tmp, "f0.png")
    build.render_lineup(first, [cid], state, 12, (size, size), samples, 0.0, log, portrait=True, transparent=True,
                        distance=FACE_DISTANCE, target_z=FACE_HEIGHT, entries=entries)
    scene = bpy.context.scene
    arm = next(o for o in scene.objects if o.type == "ARMATURE")
    head = arm.matrix_world @ arm.pose.bones["head"].head
    tz = head.z + FACE_HEIGHT * arm.scale.z
    shots = [first]
    for i, view in enumerate(FACE_VIEWS[1:], 1):
        a = math.radians(view)
        tgt = (head.x, head.y, tz)
        cam = blend.camera(f"f{i}", (tgt[0] + math.sin(a) * FACE_DISTANCE, tgt[1] - math.cos(a) * FACE_DISTANCE, tz), tgt, lens=50.0)
        p = os.path.join(tmp, f"f{i}.png")
        blend.render(cam, p)
        shots.append(p)
    bodies = []
    if not face_only:
        top = head.z + 0.36
        dist = top * 1.62
        scene.render.resolution_x, scene.render.resolution_y = size, size * 2
        for i, view in enumerate(body_views):
            a = math.radians(view)
            cam = blend.camera(f"b{i}", (math.sin(a) * dist, -math.cos(a) * dist, top * 0.5), (0, 0, top * 0.5), lens=50.0)
            p = os.path.join(tmp, f"b{i}.png")
            blend.render(cam, p)
            bodies.append(p)
    rows = 2
    page = Image.new("RGB", (size * (2 + len(bodies)), size * rows), BACKDROP)
    for i, p in enumerate(shots):
        im = Image.open(p).convert("RGBA")
        page.paste(im, (i % 2 * size, i // 2 * size), im)
        if keep:
            os.makedirs(keep, exist_ok=True)
            im.save(os.path.join(keep, f"{cid}_{int(FACE_VIEWS[i])}.png"))
    for i, p in enumerate(bodies):
        im = Image.open(p).convert("RGBA")
        page.paste(im, ((2 + i) * size, 0), im)
        if keep:
            im.save(os.path.join(keep, f"{cid}_body{int(body_views[i])}.png"))
    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    page.save(out)
    log(f"  sheet -> {out}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("ids", nargs="+")
    ap.add_argument("--out", default=None)
    ap.add_argument("--out-dir", default=None)
    ap.add_argument("--size", type=int, default=640)
    ap.add_argument("--samples", type=int, default=12)
    ap.add_argument("--state", default="Idle")
    ap.add_argument("--face-only", action="store_true")
    ap.add_argument("--keep", default=None, help="folder for the single shots with alpha")
    a = ap.parse_args()
    from dai import config as C
    folder = a.out_dir or os.path.join(C.DOCS_DIR, "previews")
    for cid in a.ids:
        out = a.out if a.out and len(a.ids) == 1 else os.path.join(folder, f"{cid}.png")
        sheet(cid, out, a.size, a.samples, a.state, a.face_only, keep=a.keep)


if __name__ == "__main__":
    from dai.determinism import pin_hash_seed
    pin_hash_seed()   # reproducible cloth fit (see dai/determinism.py)
    main()
