"""What a pixel of the island costs to shade: the textures its material reads and the sums it does, counted over the views
of the camera tour and the scenes.

    python Tools/worldtest/pixels.py                 # every master material that is seen, and the average of a pixel
    python Tools/worldtest/pixels.py M_DA_Terrain    # which of its textures are read how often

A texture sample of a material graph is read on every pixel. One inside a branch (materials.Graph.reads) is only read
where it is needed, so those materials are worked out with the island's real splat, shore and wave maps, at the places the
views show, and what was really read is counted. Time is not: how long a read takes depends on the card and on its cache.
"""

from __future__ import annotations

import contextlib
import functools
import sys
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import budget  # noqa: E402
import island  # noqa: E402
import masters  # noqa: E402
import views  # noqa: E402

SIZE = (48, 27)
PLACES = 400                                     # pixels of a material that are worked out
OUTPUTS = ("MP_BASE_COLOR", "MP_NORMAL", "MP_ROUGHNESS", "MP_SPECULAR", "MP_METALLIC", "MP_EMISSIVE_COLOR", "MP_OPACITY",
           "MP_OPACITY_MASK", "MP_AMBIENT_OCCLUSION", "MP_SUBSURFACE_COLOR")
# what costs nothing: values that are there, and picking some of their parts
FREE = {"Constant", "Constant3Vector", "ScalarParameter", "VectorParameter", "ComponentMask", "AppendVector", "TextureCoordinate",
        "WorldPosition", "Time", "CollectionParameter", "TextureObject", "TextureObjectParameter", "VertexInterpolator"}
ISLAND = (-153600.0, 307200.0)                   # where the island's maps begin, and how wide they are (cm)
# what decides which textures are needed: maps of the island, and one that repeats
MAPS, REPEATS = ("T_TerrainSplatA", "T_TerrainSplatB", "T_WaterShore", "T_WaveMask"), ("T_WaterPatches",)


def kind(node):
    return type(node).__name__[len("MaterialExpression"):]


def nodes(material):
    """The nodes that are worked out per pixel (not those of the vertices)."""
    seen = set()
    todo = [n for prop, (n, _) in material.outputs.items() if "WORLD_POSITION_OFFSET" not in str(prop)]
    todo += [e for e in material.expressions if kind(e).endswith("Output")]
    while todo:
        n = todo.pop()
        if n not in seen:
            seen.add(n)
            todo += [] if kind(n) == "VertexInterpolator" else [m for m, _ in n.inputs.values()]
    return seen


def graph_cost(material):
    """(texture samples on every pixel, textures read in branches, sums) of the graph as it is drawn."""
    found = nodes(material)
    kinds = [kind(n) for n in found]
    return (sum(k.startswith("TextureSample") for k in kinds), sum(len(n.INPUTS) - 4 for n in found if kind(n) == "Custom"),
            sum(k not in FREE and not k.startswith("TextureSample") for k in kinds))


@functools.lru_cache(maxsize=None)
def shipped(name):
    from PIL import Image
    Image.MAX_IMAGE_PIXELS = None
    with Image.open(masters.texture_files()[name]) as img:
        return np.asarray(img.convert("RGBA"))


def _counted(read):
    """The textures as evaluate() wants them; every read is noted in `read` as (texture, u, v)."""
    def sampler(name):
        def sample(u, v):
            read.add((name, round(u, 6), round(v, 6)))
            if name in REPEATS:
                u, v = u % 1.0, v % 1.0
            elif name not in MAPS:
                return (0.5, 0.5, 0.5, 0.5)
            img = shipped(name)
            h, w = img.shape[:2]
            return tuple((img[min(h - 1, max(0, int(v * h))), min(w - 1, max(0, int(u * w)))] / 255.0).tolist())
        return sample

    class Textures(dict):
        def __bool__(self):                      # (evaluate() takes an empty one for none)
            return True

        def __missing__(self, name):
            self[name] = sampler(name)
            return self[name]
    return Textures()


def seen(world=None):
    """[(material, its pixels: world position, normal, depth, direction to the eye, UV)] over all views, and the number of pixels.
    The surface of water counts as one more layer over what is seen through it: both are shaded."""
    world = world or island.load()
    scene, shots = world.scene, views.tour(world) + views.anchors(world)
    found, total, names = defaultdict(list), 0, {name: i for i, name in enumerate(world.material_names)}
    for view in shots:
        solid = scene.picture(view.eye, view.axes, view.fov, SIZE, mask=island.SEEN, fight=0.0)
        h, w = solid.shape
        tan = np.tan(np.radians(view.fov) / 2)
        d = view.axes[0] + ((2 * (np.arange(w) + 0.5) / w - 1) * tan)[None, :, None] * view.axes[1] \
            + ((1 - 2 * (np.arange(h) + 0.5) / h) * tan * h / w)[:, None, None] * view.axes[2]
        d /= np.linalg.norm(d, axis=2, keepdims=True)
        total += w * h
        solid = {k: solid[k].reshape(len(solid) * w, -1) for k in ("depth", "normal", "mat")}
        d = d.reshape(-1, 3)
        r = scene.rays(np.broadcast_to(view.eye, d.shape), d, mask=island.WATER, opaque=False)
        water = {"depth": np.where(r.hit, r.distance, 1e9)[:, None], "normal": r.normal, "mat": np.full((len(d), 1), -1)}
        for i in np.flatnonzero(r.hit):
            name = island.palette_key(world.slot_name(r.item[i], r.slot[i]), world.materials)
            water["mat"][i] = names.setdefault(name, len(names))
        over = (solid["mat"] < 0) | (water["depth"] < solid["depth"])
        for px, mask in ((solid, solid["mat"] >= 0), (water, (water["mat"] >= 0) & over)):
            mask, px["mat"] = mask[:, 0], px["mat"][:, 0]
            at = view.eye + d * px["depth"]
            for mat in np.unique(px["mat"][mask]):
                here = mask & (px["mat"] == mat)
                found[list(names)[mat]].append(np.column_stack(
                    [at[here], px["normal"][here], px["depth"][here], -d[here]]))
    return {name: np.concatenate(parts) for name, parts in found.items()}, total


@contextlib.contextmanager
def without_vertices(u, material):
    """What the vertices hand to the pixels is 0 meanwhile, so that what they read is not counted."""
    zero = u.MaterialExpressionConstant(material)
    handed = [(n, n.inputs["VS"]) for n in material.expressions if kind(n) == "VertexInterpolator"]
    try:
        for n, _ in handed:
            n.inputs["VS"] = (zero, "")
        yield
    finally:
        for n, source in handed:
            n.inputs["VS"] = source


def worked_out(u, instance, places):
    """Per place: Counter of the textures that are read there."""
    out = []
    for p in places:
        read = set()
        textures, uv = _counted(read), ((p[0] - ISLAND[0]) / ISLAND[1], (p[1] - ISLAND[0]) / ISLAND[1])
        for prop in OUTPUTS:
            prop = getattr(u.MaterialProperty, prop, None)
            if prop in instance.parent.outputs:
                u.evaluate(instance, prop, world_position=tuple(p[:3]), vertex_normal=tuple(p[3:6]), pixel_depth=float(p[6]),
                           camera_vector=tuple(p[7:10]), uvs={0: uv, 1: uv, 2: uv}, textures=textures, time=12.3,
                           vertex_color=(1.0, 1.0, 1.0, 1.0))
        out.append(Counter(name for name, _, _ in read))
    return out


@functools.lru_cache(maxsize=1)
def measure():
    """{master: {"share": layers of it per pixel, "reads": textures read per pixel of it, "samples", "branched", "sums",
    "textures": {texture: reads per pixel}}}."""
    u, instances = masters.graphs()
    found, total = seen()
    by_master = defaultdict(list)
    for name, places in found.items():
        if name in instances:
            by_master[instances[name].parent.name].append((instances[name], places))
    out = {}
    for master, uses in by_master.items():
        material = uses[0][0].parent
        samples, branched, sums = graph_cost(material)
        count, textures = sum(len(places) for _, places in uses), Counter()
        reads = float(samples)
        if branched:
            rng, reads, worked = np.random.default_rng(1), 0.0, 0
            for instance, places in uses:
                some = places[rng.permutation(len(places))[:max(1, round(PLACES * len(places) / count))]]
                with without_vertices(u, material):
                    for read in worked_out(u, instance, some):
                        textures += read
                        worked += 1
            textures = {k: v / worked for k, v in textures.most_common()}
            reads = sum(textures.values())
        out[master] = {"share": count / total, "reads": reads, "samples": samples, "branched": branched, "sums": sums,
                       "textures": dict(textures)}
    return out


def main(names):
    made = measure()
    for name in names:
        for texture, reads in made[name]["textures"].items():
            print(f"{texture:28}{reads:6.2f}")
    print(f"{'master':22}{'seen':>7}{'reads':>8}{'of':>5}{'sums':>6}{'reads per pixel of the screen':>32}")
    for name, m in sorted(made.items(), key=lambda kv: -kv[1]["share"] * kv[1]["reads"]):
        print(f"{name:22}{100 * m['share']:6.1f}%{m['reads']:8.1f}{m['samples'] + m['branched']:5}{m['sums']:6}{m['share'] * m['reads']:32.2f}")
    print(f"a pixel of the screen: {sum(m['share'] * m['reads'] for m in made.values()):.1f} texture reads, "
          f"{sum(m['share'] * m['sums'] for m in made.values()):.0f} sums")


if __name__ == "__main__":
    main(sys.argv[1:])
