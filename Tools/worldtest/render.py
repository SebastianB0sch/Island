"""Pictures of the island without Unreal: what is where, its materials' colours and textures, sun and shadow.

    python Tools/worldtest/render.py plaza harbor_quay --out out/        # views by name (views.py lists them)
    python Tools/worldtest/render.py --at 4000 104000 400 --yaw -90      # from any place
    python Tools/worldtest/render.py plaza --show faults                 # holes, flickering surfaces, missing materials

Geometry, placement and textures are exact; light is only a sun, a sky and a lamp-like fill indoors. Water is its flat
sheet over the bed. It answers "is it there, whole, the right way round and the right size", not "is it beautiful".
"""

from __future__ import annotations

import argparse
import functools
import math
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import engine  # noqa: E402
import island  # noqa: E402
import kernel  # noqa: E402

SUN = np.array(engine.axes((-35.0, -40.0, 0.0))[0]) * -1.0      # towards the sun of level.py's environment()
WORLD_CM = 307200.0
_TEX = 256                                                      # textures are reduced to this before they are looked up


def camera(yaw, pitch=0.0):
    """Forward, right and up of a camera."""
    return np.array(engine.axes((pitch, yaw, 0.0)))


def look_at(eye, target):
    d = np.asarray(target, float) - np.asarray(eye, float)
    return camera(math.degrees(math.atan2(d[1], d[0])), math.degrees(math.atan2(d[2], math.hypot(d[0], d[1]))))


@functools.lru_cache(maxsize=None)
def _texture(name):
    """A texture of SourceAssets as linear RGB (n, n, 3), or None."""
    from PIL import Image
    path = island.SOURCE / "Textures" / f"{name}.png"
    if not path.is_file():
        path = path.with_suffix(".jpg")
        if not path.is_file():
            return None
    with Image.open(path) as im:
        im.draft("RGB", (_TEX, _TEX))
        a = np.asarray(im.convert("RGB").resize((_TEX, _TEX), Image.BOX), np.float32) / 255.0
    return a ** 2.2


def _look_up(tex, uv):
    n = tex.shape[0]
    i = np.floor(np.nan_to_num(uv) * n).astype(np.int64) % n
    return tex[i[:, 1], i[:, 0]]


@functools.lru_cache(maxsize=1)
def _ground():
    """The painted colour of the whole terrain."""
    from PIL import Image
    path = island.SOURCE / "Textures" / "T_TerrainColor.png"
    with Image.open(path) as im:
        im = im.convert("RGB")
        im = im.resize((min(2048, im.width),) * 2, Image.BOX)
        return (np.asarray(im, np.float32) / 255.0) ** 2.2


def albedo(world, px, where):
    """Linear base colour of every hit pixel. where: (N, 3) world positions."""
    out = np.full((len(px), 3), (0.8, 0.0, 0.8), np.float32)                      # no material: magenta
    for m in np.unique(px["mat"]):
        if m < 0:
            continue
        spec, sel = world.materials[world.material_names[m]], px["mat"] == m
        colour = np.asarray(spec["color_linear"][:3], np.float32)
        if spec["kind"] == "terrain" or spec["kind"] == "road" and not spec.get("paving"):
            g = _ground()
            uv = (where[sel, :2] / WORLD_CM + 0.5) * g.shape[0]
            i = np.clip(uv.astype(int), 0, g.shape[0] - 1)
            out[sel] = g[i[:, 1], i[:, 0]]
            continue
        out[sel] = colour
        if spec.get("base"):
            tex = _texture(spec["base"])
            if tex is not None:                                                   # (V runs up in the FBX)
                uv = px["uv"][sel] * (1.0, -1.0)
                out[sel] = colour * _look_up(tex, uv)
        elif spec.get("detail"):
            tex = _texture(f"T_{spec['detail']}_D")
            if tex is not None:
                n = np.abs(px["normal"][sel])
                axis = n.argmax(1)
                p = where[sel] / 100.0 * float(spec.get("tiling", 1.0))
                uv = np.where((axis == 2)[:, None], p[:, :2], np.where((axis == 0)[:, None], p[:, 1:], p[:, [0, 2]]))
                t = _look_up(tex, uv * (1.0, -1.0))
                out[sel] = colour * t / np.maximum(tex.mean((0, 1)), 0.02)
    return out


def shade(world, px, eye, axes, fov):
    """A picture (H, W, 3) uint8 of the records of Scene.picture()."""
    h, w = px.shape
    tan = math.tan(math.radians(fov) / 2)
    x = (2 * (np.arange(w) + 0.5) / w - 1) * tan
    y = (1 - 2 * (np.arange(h) + 0.5) / h) * tan * h / w
    d = axes[0] + x[None, :, None] * axes[1] + y[:, None, None] * axes[2]
    d /= np.linalg.norm(d, axis=2, keepdims=True)
    up = np.clip(d[..., 2:3], 0, 1)
    sky = (1 - up) * np.array([0.55, 0.68, 0.80]) + up * np.array([0.16, 0.33, 0.62])
    out = sky.astype(np.float32)
    hit = px["depth"] > 0
    q = px[hit]
    if len(q):
        where = np.asarray(eye) + d[hit] * q["depth"][:, None]
        n = q["normal"]
        lit = np.clip(n @ SUN, 0, 1) * ((q["flags"] & kernel.SHADOW) == 0)
        fill = 0.30 + 0.12 * n[:, 2] - 0.10 * (n * d[hit]).sum(1)                 # the sky, and a little from the camera
        c = albedo(world, q, where) * (fill[:, None] * (0.95, 1.0, 1.1) + lit[:, None] * (1.15, 1.08, 0.98))
        for m in np.unique(q["mat"]):
            if m >= 0 and world.materials[world.material_names[m]]["kind"] in ("emissive", "lava"):
                sel = q["mat"] == m
                c[sel] = np.asarray(world.materials[world.material_names[m]]["color_linear"][:3])
        haze = (1 - np.exp(-q["depth"] / 250000.0))[:, None]
        out[hit] = c * (1 - haze) + np.array([0.55, 0.68, 0.80]) * haze
    glass = px["glass"][..., None]
    out = out * (0.4 + 0.6 * glass) + np.array([0.10, 0.30, 0.38]) * 0.6 * (1 - glass)
    return (np.clip(out, 0, 1) ** (1 / 2.2) * 255 + 0.5).astype(np.uint8)


def faults(px):
    """A picture of what is wrong: red: a one-sided surface from behind (a hole in the game), yellow: two surfaces in one
    plane that flicker, magenta: no material; the rest grey by its normal."""
    g = np.clip(90 + 70 * px["normal"][..., 2] + 30 * px["normal"][..., 0], 0, 255) * (px["depth"] > 0)
    out = np.repeat(g[..., None], 3, 2).astype(np.uint8)
    out[(px["flags"] & kernel.FIGHTS) != 0] = (255, 220, 0)
    out[(px["depth"] > 0) & (px["mat"] < 0)] = (255, 0, 255)
    out[(px["flags"] & kernel.BEHIND) != 0] = (255, 30, 30)
    return out


def take(world, eye, axes, fov=75.0, size=(640, 360), sun=True, fight=0.05):
    return world.scene.picture(eye, axes, fov, size, mask=island.SEEN, sun=SUN if sun else None, fight=fight)


def main(argv=None):
    from PIL import Image
    import views
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("names", nargs="*", help="views (part of a name is enough)")
    ap.add_argument("--at", nargs=3, type=float, metavar=("X", "Y", "Z"), help="Unreal cm")
    ap.add_argument("--yaw", type=float, default=0.0)
    ap.add_argument("--pitch", type=float, default=0.0)
    ap.add_argument("--fov", type=float, default=75.0)
    ap.add_argument("--size", type=int, default=960, help="width; the height is 9/16 of it")
    ap.add_argument("--show", choices=("picture", "faults"), default="picture")
    ap.add_argument("--out", type=Path, default=Path("."))
    a = ap.parse_args(argv)
    world = island.load()
    chosen = [v for v in views.every(world) if any(n in v.name for n in a.names)]
    if a.at:
        chosen.append(views.View("at", np.array(a.at), camera(a.yaw, a.pitch), a.fov))
    a.out.mkdir(parents=True, exist_ok=True)
    for v in chosen:
        px = take(world, v.eye, v.axes, v.fov, (a.size, a.size * 9 // 16))
        path = a.out / f"{v.name}{'' if a.show == 'picture' else '_faults'}.png"
        Image.fromarray(shade(world, px, v.eye, v.axes, v.fov) if a.show == "picture" else faults(px)).save(path)
        print(path)
    return 0 if chosen else 1


if __name__ == "__main__":
    raise SystemExit(main())
