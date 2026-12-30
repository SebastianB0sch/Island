"""What every view of views.py showed when somebody last looked: a coarse grid of depths and materials and the meshes in it,
small enough to keep in the repository (golden/<group>.json, one line per view) with a sheet of thumbnails (golden/<group>.jpg).

    python Tools/worldtest/golden.py                    # which views changed, and what appeared or disappeared
    python Tools/worldtest/golden.py --accept [words]   # after looking: take over the pictures of today (of these views)

It compares what is seen, not colours or light: a view has changed when a mesh with some size came or went, or when a part of
the picture shows another material or another distance. Every value has a tolerance far above what another compiler's
rounding moves. Pictures of the change go to Tools/.cache/tests/pictures.
"""

from __future__ import annotations

import base64
import json
import os
import sys
from collections import Counter
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import island  # noqa: E402
import kernel  # noqa: E402
import render  # noqa: E402
import sight  # noqa: E402
import views  # noqa: E402

HERE = Path(__file__).resolve().parent
STORE = HERE / "golden"
GROUPS = {"tour": views.tour, "scenes": views.anchors, "around": views.around,
          "arrivals": lambda world: views.arrivals(world, False), "arrivals_rooms": lambda world: views.arrivals(world, True)}

SIZE, CELL = (96, 54), 6                                       # a picture, and the pixels of a cell's side
COLUMNS = 12                                                   # thumbnails per row
SOME = 14                                                      # pixels of a mesh that cannot come or go unnoticed (0.3 %)
SHARE = 0.04                                                   # of the picture: how much a mesh may grow or shrink
DEPTH = 1.12                                                   # a cell's distance may change by this factor
CELLS = 4                                                      # so many cells of 144 may differ (edges that moved a little)
FAR = 1e9                                                      # the sky
_STEPS = 16.0                                                  # depth codes per doubling


def _cells(a):
    h, w = a.shape
    return a.reshape(h // CELL, CELL, w // CELL, CELL).swapaxes(1, 2).reshape(h // CELL, w // CELL, -1)


def _materials(world, px):
    """The materials of the pixels; of two in one plane always the same one, whichever the rounding put in front."""
    rank = np.empty(len(world.material_names) + 1, np.int64)
    rank[np.append(np.argsort(world.material_names), -1)] = np.arange(len(rank))
    other = (px["flags"] & kernel.FIGHTS != 0) & (rank[px["second_mat"]] < rank[px["mat"]])
    return np.where(other, px["second_mat"], px["mat"]).astype(np.int64)


def _meshes(world, px):
    """Pixels per mesh, without those that two meshes fight for."""
    items = px["item"][(px["depth"] > 0) & (px["flags"] & kernel.FIGHTS == 0)]
    out = Counter()
    for i, n in zip(*np.unique(world.mesh_of[items], return_counts=True)):
        out[world.mesh_names[i][0]] += int(n)
    return out


def signature(world, px):
    """The record of a picture: depth and material per cell, pixels per mesh."""
    names = ["sky"] + world.material_names
    depth, mat = _cells(px["depth"]), _cells(_materials(world, px)) + 1
    mat[(depth > 0) & (mat == 0)] = -1                         # no material
    middle = np.sort(np.where(depth > 0, depth, FAR), axis=2)[:, :, CELL * CELL // 2]
    code = np.where(middle < FAR, np.clip(np.round(np.log2(np.maximum(middle, 1.0)) * _STEPS), 1, 65535), 0).astype("<u2")
    main, share = [], []
    for row in mat.reshape(-1, CELL * CELL):
        m, n = Counter(row.tolist()).most_common(1)[0]
        main.append(names[m] if m >= 0 else "none")
        share.append(int(round(9.0 * n / row.size)))
    meshes = _meshes(world, px)
    used = sorted(set(main))
    return {"depth": base64.b64encode(code.tobytes()).decode(), "materials": used,
            "cells": base64.b64encode(np.array([used.index(m) for m in main], np.uint8).tobytes()).decode(),
            "clear": "".join(map(str, share)), "meshes": {k: n for k, n in sorted(meshes.items()) if n >= 3}}


def compare(old, new_px, world):
    """What changed since the record `old`, in words; empty: nothing a person would notice."""
    said, now = [], _meshes(world, new_px)
    for mesh in sorted(set(old["meshes"]) | set(now)):
        was, is_ = old["meshes"].get(mesh, 0), now.get(mesh, 0)
        if was >= SOME and is_ == 0:
            said.append(f"{mesh} disappeared ({was} pixels)")
        elif is_ >= SOME and was == 0:
            said.append(f"{mesh} appeared ({is_} pixels)")
        elif abs(is_ - was) > SHARE * SIZE[0] * SIZE[1]:
            said.append(f"{mesh} fills {is_} pixels, before {was}")
    # where: cells whose old middle distance lies outside of what the cell shows now, or whose main material has gone
    code = np.frombuffer(base64.b64decode(old["depth"]), "<u2").reshape(SIZE[1] // CELL, SIZE[0] // CELL)
    depth = np.sort(np.where(_cells(new_px["depth"]) > 0, _cells(new_px["depth"]), FAR), axis=2)
    was = np.where(code > 0, 2.0 ** (code / _STEPS), FAR)
    k = CELL * CELL // 6
    other = (was < depth[:, :, k] / DEPTH) | (was > depth[:, :, -k - 1] * DEPTH)
    number = {n: i + 1 for i, n in enumerate(world.material_names)} | {"sky": 0, "none": -1}
    main = np.array([number.get(old["materials"][i], -2) for i in base64.b64decode(old["cells"])]).reshape(code.shape)
    clear = np.array([int(c) for c in old["clear"]]).reshape(code.shape)
    mat = _cells(_materials(world, new_px)) + 1
    mat[(_cells(new_px["depth"]) > 0) & (mat == 0)] = -1
    left = (mat == main[:, :, None]).mean(2)
    other |= (clear >= 6) & (left < 0.25)
    if other.sum() > CELLS:
        y, x = np.argwhere(other).mean(0)
        side = ("left", "middle", "right")[int(3 * (x + 0.5) / code.shape[1])]
        level = ("top", "middle", "bottom")[int(3 * (y + 0.5) / code.shape[0])]
        gone = Counter(old["materials"][i] for i, o in zip(base64.b64decode(old["cells"]), other.ravel()) if o).most_common(2)
        new = signature(world, new_px)
        fresh = base64.b64decode(new["cells"])
        come = Counter(new["materials"][i] for i, o in zip(fresh, other.ravel()) if o).most_common(2)
        said.append(f"{int(other.sum())} of {code.size} cells differ, mostly {level} {side}: "
                    f"{', '.join(n for n, _ in gone)} before, {', '.join(n for n, _ in come)} now")
    return said


def take(world, view, size=SIZE, sun=True):
    """(sun: only for pictures to look at; a third of the time.)"""
    return render.take(world, view.eye, view.axes, view.fov, size, sun=sun)


def read(group):
    path = STORE / f"{group}.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


def write(world, group, pictures, words=()):
    """Take over the pictures {view: px} of a group: all of them, or those with one of the words in their names."""
    from PIL import Image
    old, sheet = read(group), STORE / f"{group}.jpg"
    kept = _thumbnails(group, old)
    new, thumbs = {}, []
    for v, px in pictures.items():
        fresh = v.name not in old or not words or any(w in v.name for w in words)
        new[v.name] = signature(world, px) if fresh else old[v.name]
        thumbs.append(render.shade(world, px, v.eye, v.axes, v.fov) if fresh or v.name not in kept else kept[v.name])
    STORE.mkdir(exist_ok=True)
    text = ",\n".join(f"{json.dumps(n)}: {json.dumps(r, separators=(',', ':'))}" for n, r in new.items())
    (STORE / f"{group}.json").write_text("{\n" + text + "\n}\n", encoding="utf-8", newline="\n")
    while len(thumbs) % COLUMNS:
        thumbs.append(np.zeros_like(thumbs[0]))
    Image.fromarray(np.vstack([np.hstack(thumbs[i:i + COLUMNS]) for i in range(0, len(thumbs), COLUMNS)])).save(sheet, quality=85)


def _thumbnails(group, record):
    from PIL import Image
    path = STORE / f"{group}.jpg"
    if not path.exists():
        return {}
    a, (w, h) = np.asarray(Image.open(path).convert("RGB")), SIZE
    return {n: a[i // COLUMNS * h:][:h, i % COLUMNS * w:][:, :w] for i, n in enumerate(record)}


def show(world, view, group, folder=None):
    """Write before, after and faults side by side; returns the file's path."""
    from PIL import Image
    folder = folder or kernel.cxx.cache_dir("pictures")
    if folder is None:
        import tempfile
        folder = Path(tempfile.gettempdir())
    size = (480, 270)
    px = take(world, view, size)
    before = _thumbnails(group, read(group)).get(view.name) if group else None
    before = np.zeros((*size[::-1], 3), np.uint8) if before is None else np.asarray(Image.fromarray(before).resize(size, Image.BILINEAR))
    path = Path(folder) / f"{view.name}.png"
    Image.fromarray(np.hstack([before, render.shade(world, px, view.eye, view.axes, view.fov), render.faults(px)])).save(path)
    return path


def changes(world, group, pictures, record=None):
    """{view name: [what changed]}."""
    record = read(group) if record is None else record
    out = {v.name: compare(record[v.name], px, world) if v.name in record else ["is new"] for v, px in pictures.items()}
    out.update({n: ["is gone"] for n in record if n not in out})
    return {n: said for n, said in out.items() if said}


def main(argv):
    accept = "--accept" in argv
    words = [a for a in argv if not a.startswith("-")]
    if any(a.startswith("-") and a != "--accept" for a in argv):
        print(__doc__)
        return 2
    world, bad = island.load(), 0
    for group, find in GROUPS.items():
        places = find(world)
        pictures = {v: take(world, v) for v, near in zip(places, sight.touching(world, places).hit) if not near}
        changed = changes(world, group, pictures)
        for name, said in changed.items():
            bad += 1
            print(f"{group}: {name}: {'; '.join(said)}")
        if accept and changed:                                 # (a sheet that is only saved again loses quality)
            write(world, group, pictures, words)
    print(f"{bad} view(s) changed" + (", taken over" if accept else ""))
    return 0 if accept or not bad else 1


if __name__ == "__main__":
    os.chdir(HERE.parents[1])
    raise SystemExit(main(sys.argv[1:]))
