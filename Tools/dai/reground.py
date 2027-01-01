"""After a change of the ground in a few places: the rest of the island stays as it is.

The layout stage draws the whole vegetation anew, however small the change. This does without it:

    git worktree add ../before HEAD                          # the island as it was
    python Tools/build_island.py terrain meshes              # the new ground
    cd Tools && python -m dai.reground ../../before

* What the two stages wrote that differs by no more than rounding gets its old file (or its old pixels) back.
* Plants, rocks and logs on ground that moved are seated on it again (groundfit.seat, as in Layout.scatter); what no longer
  fits there is taken away.
* water meshes that are new or gone: layout.json and assets.json; wet_stones.json; the minimap where the ground moved.

Not for ground that carries roads, buildings, people or rivers, nor for dressing.json (Tools/dress_island.py).
"""

import base64
import json
import os
import shutil
import sys

import numpy as np

from . import atomic, groundfit, jsonio, layout, terrain
from . import config as C

MOVED = 0.05           # m: less is rounding
RIVERS = ("SM_River_", "SM_RapidSpray")      # the meshes stage cuts them without the boulders in them (Layout.shape_rivers)


def heights(root):
    from PIL import Image
    with Image.open(os.path.join(root, os.path.relpath(C.OUT_HEIGHTMAP, C.REPO_DIR), "T_IslandHeight16.png")) as im:
        return np.asarray(im).astype(np.float64) / 65535.0 * (C.HEIGHT_MAX - C.HEIGHT_MIN) + C.HEIGHT_MIN


def same_mesh(a, b):
    sys.path.append(os.path.join(C.REPO_DIR, "Tools", "worldtest"))
    import fbx
    a, b = fbx.read(a), fbx.read(b)
    a, b = (a, b) if isinstance(a, (list, tuple)) else ([a], [b])
    return len(a) == len(b) and all(p.verts.shape == q.verts.shape and np.abs(p.verts - q.verts).max() < 100.0 * MOVED
                                    and p.tris.shape == q.tris.shape for p, q in zip(a, b))


def keep_meshes(before, log):
    kept, new = 0, []
    for folder in ("Terrain", "Water"):
        now = os.path.join(C.OUT_MESHES, folder)
        old = os.path.join(before, os.path.relpath(now, C.REPO_DIR))
        for name in sorted(os.listdir(now)):
            a, b = os.path.join(old, name), os.path.join(now, name)
            if os.path.exists(a) and (name.startswith(RIVERS) or same_mesh(a, b)):
                shutil.copyfile(a, b)
                kept += 1
            else:
                new.append(name[:-4])
    log(f"  meshes: {kept} as before, new: {', '.join(new)}")


def keep_pixels(before, log):
    from PIL import Image
    Image.MAX_IMAGE_PIXELS = None
    for folder, names in ((C.OUT_HEIGHTMAP, ("T_IslandHeight16",)),
                          (C.OUT_TEXTURES, ("T_TerrainColor", "T_TerrainSplatA", "T_TerrainSplatB", "T_WaterShore", "T_WaveMask"))):
        for name in names:
            path = os.path.join(folder, name + ".png")
            old = os.path.join(before, os.path.relpath(path, C.REPO_DIR))
            with Image.open(old) as im:
                a = np.asarray(im)
            with Image.open(path) as im:
                b = np.asarray(im)
            far = np.abs(a.astype(np.int32) - b.astype(np.int32)) > 1
            if not far.any():
                shutil.copyfile(old, path)
                continue
            far = far.any(-1) if far.ndim == 3 else far
            atomic.save_image(Image.fromarray(np.where(far[..., None] if a.ndim == 3 else far, b, a).astype(a.dtype)), path,
                              optimize=True)
            log(f"  {name}: {100 * far.mean():.3f} % of its pixels are new")
    same_mask()


def same_mask():
    """water.json holds the bytes of the wave mask as well, for the engine: those of the texture as it is now."""
    from PIL import Image
    path = os.path.join(C.OUT_DATA, "water.json")
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    with Image.open(os.path.join(C.OUT_TEXTURES, data["wave_mask"]["texture"] + ".png")) as im:
        red = np.asarray(im)
    data["wave_mask"]["data"] = base64.b64encode((red[..., 0] if red.ndim == 3 else red).tobytes()).decode("ascii")
    jsonio.write_json(path, data, separators=(",", ":"))


def seat_again(L, items, name, moved, log):
    """The items of one prop, those on moved ground seated anew."""
    if not items:
        return items
    a = np.array([it[:5] for it in items], float)
    x, y, size = a[:, 0] / 100.0, -a[:, 1] / 100.0, a[:, 4]
    k = np.flatnonzero(moved(x, y) > 0.0)
    if not len(k):
        return items
    fp = L.footprint(name)
    tilt, most = L.LEAN.get(name, (0.0, 0.0))
    yaw = np.array([-it[3] if len(it) < 7 else np.degrees(np.arctan2(*groundfit.blender_matrix(it[3], it[5], it[6])[[1, 0], 0]))
                    for it in (items[i] for i in k)])
    sink = {"SM_CliffRock_A": 0.5, "SM_Rock_A": 0.12, "SM_Rock_C": 0.12, "SM_Rock_D": 0.12}.get(name, 0.05)      # as scatter()
    z, buried, step, M, out = groundfit.seat(L.hf, x[k], y[k], yaw, size[k], fp, sink=sink if tilt else 0.0, tilt=tilt, max_tilt=most)
    boulder = name in L.BOULDERS
    fits = out >= 0.2 if boulder else (step <= 0.9 * np.maximum(size[k], 0.5)) & (buried <= (1.0 if tilt else 0.35))
    fits &= z > -6.0 if boulder else L.hf(x[k], y[k]) > 0.6
    if name == "SM_CliffRock_A":                                    # the surf's own: at the waterline only
        fits &= L.hf(x[k], y[k]) < 6.0
    result = dict(enumerate(items))
    for j, i in enumerate(k):
        if not fits[j]:
            del result[i]
            continue
        L.instances = {}
        L.add_instance(name, x[i], y[i], z[j], yaw[j], size[i], M[j] if tilt else None)
        result[i] = L.instances[name][0]
    log(f"  {name}: {int(fits.sum())} seated again, {int((~fits).sum())} taken away")
    return [result[i] for i in sorted(result)]


def patch_map(L, before, moved, log):
    from PIL import Image
    path = os.path.join(C.OUT_TEXTURES, "T_IslandMap.png")
    with Image.open(os.path.join(before, os.path.relpath(path, C.REPO_DIR))) as im:
        old = np.asarray(im.convert("RGB"))
    L.footprints = []
    L.minimap(len(old))
    with Image.open(path) as im:
        new = np.asarray(im.convert("RGB"))
    at = -C.HALF + np.arange(len(old)) * C.WORLD_SIZE / len(old)
    part = moved(*np.meshgrid(at, -at)) > 0.0
    atomic.save_image(Image.fromarray(np.where(part[..., None], new, old)), path, optimize=True)
    log(f"  minimap: {100 * part.mean():.2f} % drawn anew")


def main(before, log=print):
    from scipy import ndimage
    moved = np.abs(heights(C.REPO_DIR) - heights(before)) > MOVED
    log(f"  ground moved on {moved.sum() * (C.WORLD_SIZE / (C.FIELD_RES - 1)) ** 2 / 1e4:.1f} ha")
    moved = terrain.Field(ndimage.binary_dilation(moved, iterations=3).astype(np.float32))
    keep_meshes(before, log)
    keep_pixels(before, log)

    L = layout.Layout(log)
    path = os.path.join(C.OUT_DATA, "layout.json")
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    raw = L.inst_raw, L.inst_all
    for name, group in data["instances"].items():
        group["items"] = seat_again(L, group["items"], name, moved, log)
    L.inst_raw, L.inst_all = raw
    first = next(i for i, s in enumerate(data["static"]) if s.get("group") == "water")
    L.static = []
    L.place_water()
    rest = [s for s in data["static"] if s.get("group") != "water"]
    data["static"] = rest[:first] + L.static + rest[first:]
    jsonio.write_json(path, data, separators=(",", ":"))
    path = os.path.join(C.OUT_DATA, "assets.json")
    with open(path, encoding="utf-8") as f:
        manifest = json.load(f)
    layout.water_manifest(manifest)
    jsonio.write_json(path, manifest, indent=1)
    L.wet_stones(data["instances"])
    patch_map(L, before, moved, log)
    props = os.path.join(C.OUT_TEXTURES, "ThirdParty")                     # measuring a prop writes its textures again
    shutil.copytree(os.path.join(before, os.path.relpath(props, C.REPO_DIR)), props, dirs_exist_ok=True)


if __name__ == "__main__":
    main(os.path.abspath(sys.argv[1]))
