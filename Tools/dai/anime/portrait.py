"""UI portraits rendered from the project's own cel-shaded cast.

The dialogue / duel UI loads 512 x 512 PNGs from Content/Data/Portraits.  The
existing local-only renders came from Duel Links; the missing speakers are
rendered here from the cast models, so every named character and
NPC has art in the same style as the people who actually stand on the island.

The background is flattened onto the exact panel colour used by the UI
(#263541), matching the existing portraits.

Run through Blender (the cast pipeline needs bpy), see Tools/render_portraits.py.
"""

import os

from PIL import Image

from . import build as BUILD
from . import cast as CAST

# Content/Data/Portraits' flat panel background (sRGB 38, 53, 65).
PANEL = (38, 53, 65)
SIZE = 512
RENDER = 1024                       # rendered at twice the size: smooth ink lines, and the face crop stays sharp
BUST = dict(distance=1.22, target_z=-0.045)          # tall hair needs head room
CLOSE = dict(distance=0.98, target_z=0.030)
FACE_BOX = (0.05, 0.56)             # top and side of the head crop, shares of the bust's picture


def _ensure_scale(entry):
    entry = dict(entry)
    if "scale" not in entry:
        entry["scale"] = CAST.scale_of(entry)
    return entry


def render_rgba(path, cid, entry, res=RENDER, samples=16, view=0.0, distance=BUST["distance"], target_z=BUST["target_z"], log=print):
    """Render one transparent bust (RGBA) to `path`."""
    entry = _ensure_scale(entry)
    BUILD.render_lineup(
        path,
        [cid],
        state="Idle",
        frame=12,
        res=(res, res),
        samples=samples,
        view=view,
        portrait=True,
        transparent=True,
        distance=distance,
        target_z=target_z,
        entries={cid: entry},
        log=log,
    )
    return path


def _flatten(image):
    panel = Image.new("RGBA", image.size, (*PANEL, 255))
    panel.alpha_composite(image.convert("RGBA"))
    return panel.convert("RGB")


def _face_crop(image, box=FACE_BOX):
    """Square head crop. The camera is aimed at the head, so the same square fits every character: from above the
    hair to just below the collar. Spikes and flicks may leave it at the sides, never at the top."""
    n = image.width
    left, top = int((0.5 - box[1] / 2) * n), int(box[0] * n)
    side = int(box[1] * n)
    head = image.convert("RGBA").getchannel("A").crop((left, 0, left + side, n)).getbbox()
    if head:
        top = min(top, max(0, head[1] - side // 40))
    return _flatten(image.convert("RGBA").crop((left, top, left + side, top + side))).resize((SIZE, SIZE), Image.LANCZOS)


def render_expression(out_dir, cid, entry, expression, weights, samples=16, view=0.0, distance=CLOSE["distance"],
                      target_z=CLOSE["target_z"], log=print):
    """Render one expression frame (head-and-shoulders) for a generated character."""
    os.makedirs(out_dir, exist_ok=True)
    path = os.path.join(out_dir, cid + "_" + expression + ".png")
    rgba_path = os.path.join(out_dir, "." + cid + "_" + expression + ".rgba.png")
    expression_entry = dict(entry)
    expression_entry["expression"] = weights
    try:
        render_rgba(rgba_path, cid, expression_entry, samples=samples, view=view, distance=distance,
                    target_z=target_z, log=log)
        with Image.open(rgba_path) as source:
            _flatten(source.convert("RGBA")).resize((SIZE, SIZE), Image.LANCZOS).save(path, optimize=True)
    finally:
        if os.path.exists(rgba_path):
            os.remove(rgba_path)
    return path


def render_pair(out_dir, cid, entry, samples=16, view=0.0, distance=BUST["distance"], target_z=BUST["target_z"],
                log=print):
    """Write <out_dir>/<cid>.png (bust) and <cid>_face.png (head crop)."""
    os.makedirs(out_dir, exist_ok=True)
    bust = os.path.join(out_dir, cid + ".png")
    face = os.path.join(out_dir, cid + "_face.png")
    rgba_path = os.path.join(out_dir, "." + cid + ".rgba.png")
    try:
        render_rgba(rgba_path, cid, entry, samples=samples, view=view, distance=distance,
                    target_z=target_z, log=log)
        with Image.open(rgba_path) as source:
            image = source.convert("RGBA")
            _flatten(image).resize((SIZE, SIZE), Image.LANCZOS).save(bust, optimize=True)
            _face_crop(image).save(face, optimize=True)
    finally:
        if os.path.exists(rgba_path):
            os.remove(rgba_path)
    return bust, face
