"""The relief of every mesh from its four sides and from above, coarse enough for the repository (golden/relief.json, one line per
mesh): a house that lost a wall in an export has the same hulls, nearly the same number of triangles, and nobody need pass by it.

    python Tools/worldtest/relief.py             # which meshes look otherwise from which side
    python Tools/worldtest/relief.py --accept    # after looking: take over the shapes of today
"""

from __future__ import annotations

import base64
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import island  # noqa: E402
import kernel  # noqa: E402
import sight  # noqa: E402

STORE = Path(__file__).resolve().parent / "golden" / "relief.json"
SIDES = {"-x": (0, 1), "+x": (0, -1), "-y": (1, 1), "+y": (1, -1), "top": (2, -1)}       # axis, and which way one looks along it
CELLS, RAYS = 4, 5                                              # per side 4 x 4 cells of 5 x 5 lines of sight
DEEPER, LARGER = 0.12, 0.1                                      # of the mesh's depth, of its size: more is another shape
KINDS = ("Props", "Locations", "Doors", "Roads")


def meshes(world):
    return [(k, m) for k, (m, hulls) in enumerate(world.mesh_names) if not hulls and world.meshes.entry[m]["folder"].split("/")[0] in KINDS]


def measure(world, chosen, blocks=None):
    """{mesh: (size in cm (3,), depth (5, 4, 4) in 0 .. 1 of the way through, 1 also where nothing is)}, drawn as the engine does:
    a face seen from behind is not there. chosen: of meshes(); blocks: others than the world's, by mesh."""
    n = CELLS * RAYS
    # (each somewhere in its square: a regular grid runs along the edges of a regular mesh, where the last digit decides what it meets)
    k = np.arange(n * n)
    a, b = (k // n + 0.1 + 0.8 * (k * 0.7548776662 % 1)) / n, (k % n + 0.1 + 0.8 * (k * 0.5698402910 % 1)) / n
    table, flags = sight.material_table(world), [island.material_flags(world.materials[m]) for m in world.material_names]
    out = {}
    for number, mesh in chosen:                                 # (a scene each: side by side the last ones lie where a float knows no centimetres)
        block = blocks[mesh] if mesh in (blocks or {}) else world.meshes.block(mesh)
        scene = kernel.Scene([block], np.zeros(1, int), np.ones(1, np.uint32), np.r_[np.zeros((1, 3)), np.eye(3)][None], [table[number]], flags)
        low, high = scene.bounds[0].astype(float)
        size = np.maximum(high - low, 1.0)
        start, d = np.zeros((len(SIDES), n * n, 3)), np.zeros((len(SIDES), n * n, 3))
        for side, (axis, way) in enumerate(SIDES.values()):
            u, v = (q for q in range(3) if q != axis)
            start[side, :, u], start[side, :, v] = low[u] + size[u] * a, low[v] + size[v] * b
            start[side, :, axis], d[side, :, axis] = (low if way > 0 else high)[axis] - way, way
        deep = np.repeat([size[axis] for axis, _ in SIDES.values()], n * n)
        r = scene.rays(start.reshape(-1, 3), d.reshape(-1, 3), far=deep + 2, leave="backs")
        out[mesh] = size, np.where(r.hit, (r.distance - 1) / deep, 1.0).clip(0, 1).reshape(-1, CELLS, RAYS, CELLS, RAYS).mean((2, 4))
    return out


def differences(now, then):
    """What is another shape than it was: one line each."""
    out = []
    for m, (size, deep) in now.items():
        if m not in then:
            out.append(f"{m}: new, not in the table")
            continue
        old_size, old = then[m]
        if (np.abs(size - old_size) > np.maximum(LARGER * old_size, 3.0)).any():
            out.append(f"{m}: was {' x '.join(f'{s:.0f}' for s in old_size)} cm, is {' x '.join(f'{s:.0f}' for s in size)} cm")
            continue
        off = deep - old
        # (what a flat thing has behind its face is less than one sees)
        off *= np.array([size[axis] for axis, _ in SIDES.values()])[:, None, None] > 5
        side, *_ = np.unravel_index(np.abs(off).argmax(), off.shape)
        worst = off[side].flat[np.abs(off[side]).argmax()]
        if abs(worst) > DEEPER:
            many, name = int((np.abs(off[side]) > DEEPER).sum()), list(SIDES)[side]
            cm = abs(worst) * size[SIDES[name][0]]
            out.append(f"{m}: seen {'from above' if name == 'top' else f'from {name}'}, {many} of {CELLS ** 2} parts changed, the most by {cm:.0f} cm "
                       + ("(something is missing there, or its faces are turned in)" if worst > 0 else "(something stands out there)"))
    return out + [f"{m}: gone" for m in then if m not in now]


def load():
    return {m: (np.array(size, float), np.frombuffer(base64.b64decode(deep), np.uint8).reshape(len(SIDES), CELLS, CELLS) / 255)
            for m, (size, deep) in json.loads(STORE.read_text(encoding="utf-8")).items()}


def store(now):
    lines = [f' "{m}": {json.dumps([[round(float(s), 1) for s in size], base64.b64encode(np.round(deep * 255).astype(np.uint8)).decode()])}'
             for m, (size, deep) in sorted(now.items())]
    STORE.write_text("{\n" + ",\n".join(lines) + "\n}\n", encoding="utf-8")


def main(argv):
    world = island.load()
    now = measure(world, meshes(world))
    if "--accept" in argv:
        store(now)
        print(f"{len(now)} shapes in {STORE.name}")
        return 0
    changed = differences(now, load())
    print("\n".join(changed) or "no mesh has another shape")
    return bool(changed)


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
