"""Bring the water's look up to date in SourceAssets without running the pipeline's terrain and layout stages.

    python Tools/refresh_water.py --look        the palette's water entries -> Data/materials.json
    blender --background --factory-startup --python-exit-code 1 --python Tools/refresh_water.py        all of it

materials.json is otherwise written by the layout stage, which places the whole island again, and water.json and
T_WaveMask by the terrain stage, which rebuilds the terrain. This changes only
  * the entries of Data/materials.json whose kind is in KINDS, from the palette (also entries asset modules add);
  * the wave sets of Data/water.json (OCEAN_WAVES / LAKE_WAVES) with the references for their whitecaps;
  * T_WaveMask.png: R stays the wave mask of water.json; G, the run-up on the beach, and B, the height of the
    breakers, are worked out from Heightmap/T_IslandHeight16.png, the terrain as it was exported (1 cm steps);
  * the water textures (dai/water.py build_textures) and T_WaterNormal.
The result is what those stages would write. Files that would not change are left alone, so that nothing looks newer
than its import (Tools/build_freshness.py). After it: Content/Python/rebuild_water_cli.py in the editor.
"""

import argparse
import ast
import base64
import glob
import json
import os
import sys
import tempfile

TOOLS = os.path.dirname(os.path.abspath(__file__))
try:
    import bpy  # noqa: F401
    sys.path.insert(0, os.path.join(TOOLS, ".blender_site"))      # scipy and numpy for Blender's Python, no other
    IN_BLENDER = True
except ImportError:
    IN_BLENDER = False
sys.path.insert(0, TOOLS)

from dai import config as C  # noqa: E402
from dai import jsonio, palette  # noqa: E402
from dai import water as W  # noqa: E402

KINDS = ("water", "pool", "river", "waterfall", "flow", "terrain", "road", "surfspray")


def palette_entries():
    """name -> palette entry of every water material. The asset modules register theirs when Blender imports them;
    here their dict literals are read instead."""
    found = {}
    for path in sorted(glob.glob(os.path.join(TOOLS, "dai", "assets", "*.py"))):
        with open(path, encoding="utf-8") as fp:
            tree = ast.parse(fp.read(), path)
        for node in ast.walk(tree):
            if not isinstance(node, ast.Dict):
                continue
            for key, value in zip(node.keys, node.values):
                if isinstance(key, ast.Constant) and str(key.value).startswith("M_") and isinstance(value, ast.Call) \
                        and getattr(value.func, "id", "") == "dict":
                    kind = next((k.value for k in value.keywords if k.arg == "kind"), None)
                    if isinstance(kind, ast.Constant) and kind.value in KINDS:
                        found[key.value] = {k.arg: ast.literal_eval(k.value) for k in value.keywords}
    found.update({name: m for name, m in palette.MATERIALS.items() if m["kind"] in KINDS})      # the palette wins
    return found


def same_file(path, data):
    try:
        with open(path, "rb") as fp:
            return fp.read().replace(b"\r\n", b"\n") == data.replace(b"\r\n", b"\n")
    except OSError:
        return False


def write_json(path, value, **style):
    """jsonio.write_json if the file would change. Returns whether it did."""
    with tempfile.TemporaryDirectory() as tmp:
        trial = os.path.join(tmp, "trial.json")
        jsonio.write_json(trial, value, **style)
        with open(trial, "rb") as fp:
            data = fp.read()
    if same_file(path, data):
        return False
    jsonio.write_json(path, value, **style)
    return True


def refresh_look():
    path = os.path.join(C.OUT_DATA, "materials.json")
    table = jsonio.read_json(path)
    entries = palette_entries()
    missing = sorted(set(entries) - set(table))
    if missing:
        raise SystemExit(f"materials.json does not know {', '.join(missing)}: new materials need the layout stage")
    changed = []
    for name, m in entries.items():
        new = json.loads(json.dumps(palette.entry_json(m)))
        if new != table[name]:
            table[name] = new
            changed.append(name)
    write_json(path, table, indent=1)
    print(f"materials.json: {', '.join(changed) if changed else 'up to date'}")


def refresh_waves():
    path = os.path.join(C.OUT_DATA, "water.json")
    data = jsonio.read_json(path)
    data["ocean"] = W.body_json(W.OCEAN_WAVES)
    data["lake"] = dict(level=C.LAKE_LEVEL * 100.0, **W.body_json(W.LAKE_WAVES))
    print("water.json:", "wave sets renewed" if write_json(path, data, separators=(",", ":")) else "up to date")
    return data


def move_new(tmp):
    """Moves the pictures in tmp that differ, pixel by pixel, from those in Textures."""
    import numpy as np
    from PIL import Image
    changed = []
    for name in sorted(os.listdir(tmp)):
        src, dst = os.path.join(tmp, name), os.path.join(C.OUT_TEXTURES, name)
        if os.path.exists(dst):
            with Image.open(src) as a, Image.open(dst) as b:
                if a.size == b.size and a.mode == b.mode and np.array_equal(np.asarray(a), np.asarray(b)):
                    continue
        with open(src, "rb") as fp:
            data = fp.read()
        with open(dst + ".tmp", "wb") as fp:
            fp.write(data)
        os.replace(dst + ".tmp", dst)
        changed.append(name)
    print("textures:", ", ".join(changed) if changed else "up to date")


def sea_joins(water):
    """Where the rivers of water.json run into the lake or the sea, as the terrain stage saw it (Blender axes, m)."""
    return W.river_joins([{"points": [(x / 100.0, -y / 100.0, z / 100.0) for x, y, z, *_ in r["points"]]} for r in water["rivers"]])


def refresh_pictures(water):
    import numpy as np
    from PIL import Image
    from dai import textures as TX
    from dai import thirdparty
    with tempfile.TemporaryDirectory() as tmp:
        W.build_textures(tmp)
        TX.save_rgb(TX.photo_water_normal(thirdparty.registry()["textures"]["WaterNormal"]),
                    os.path.join(tmp, "T_WaterNormal.png"))
        with Image.open(os.path.join(C.OUT_HEIGHTMAP, "T_IslandHeight16.png")) as img:
            h = np.asarray(img).astype(np.float32) / 65535.0 * (C.HEIGHT_MAX - C.HEIGHT_MIN) + C.HEIGHT_MIN
        size = water["wave_mask"]["size"]
        mask = np.frombuffer(base64.b64decode(water["wave_mask"]["data"]), np.uint8).reshape(size, size)
        sp = C.WORLD_SIZE / (h.shape[0] - 1)
        W.save_wave_mask(mask, W.swash_map(h, sp), W.surf_map(h, sp, sea_joins(water)), tmp)
        move_new(tmp)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--look", action="store_true", help="only materials.json")
    args = sys.argv[1:] if not IN_BLENDER else sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    a = ap.parse_args(args)
    if not (a.look or IN_BLENDER):
        raise SystemExit("the maps and textures need Blender (see --help); --look renews the palette alone")
    refresh_look()
    if not a.look:
        refresh_pictures(refresh_waves())


if __name__ == "__main__":
    main()
