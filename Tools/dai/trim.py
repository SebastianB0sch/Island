"""Leaf cards cut to the shape of their leaves.

A tree's leaves are photographs of a twig on rectangles. Four fifths of such a rectangle are empty, and the graphics card has
to look up the texture for every pixel of it to find that out: in the picture, and again in every shadow. Here each rectangle
is replaced by an outline that lies close round its twig. What is seen stays the same to the texel; the cards only stop
covering what they do not show.

    python -m dai.trim SM_BroadTree_A ...        # (in Tools/, needs Blender's bpy) trims the exported meshes, once

thirdparty.py trims what it imports itself."""

from __future__ import annotations

import numpy as np

CUT = 1.0 / 3.0                 # leaves.CUT
GRID = 128                      # cells across the texture in which the outline is looked for
# How far the outline stays off the leaves, as a share of the card: the smaller copies of the texture, read from afar, are
# blurred by as much (4 texels of the one 128 across)
MARGIN = 1.0 / 32.0
# Mesh -> corners of its outline. Six leave 55 % of a broad tree's card and 68 % of a pine's; twelve, for two and a half times
# the triangles, 48 % and 60 %.
CORNERS = {"SM_BroadTree_A": 6, "SM_BroadTree_B": 6, "SM_PineTree_A": 6, "SM_Bush_B": 6}


def covered(alpha):
    """(GRID, GRID) cells that hold a leaf, or are within MARGIN of one; v up, as texture coordinates run."""
    from scipy.ndimage import distance_transform_edt
    h, w = alpha.shape
    leaf = (alpha >= CUT)[:h // GRID * GRID, :w // GRID * GRID].reshape(GRID, h // GRID, GRID, w // GRID).any((1, 3))
    return (distance_transform_edt(~leaf) <= MARGIN * GRID)[::-1]


def outline(cells):
    """The outer border of the largest connected part of cells, anticlockwise, as (N, 2) corners in 0..1, and that part."""
    from scipy.ndimage import binary_fill_holes, label
    marks, n = label(cells)
    if n == 0:
        raise ValueError("an empty texture")
    part = binary_fill_holes(marks == 1 + np.argmax(np.bincount(marks.ravel())[1:]))
    size = part.shape[0]
    full = np.pad(part, 1)
    step = {}                                                    # corner -> next corner, with the inside on the left
    for y, x in np.argwhere(part):
        for there, a, b in ((full[y, x + 1], (x, y), (x + 1, y)), (full[y + 1, x + 2], (x + 1, y), (x + 1, y + 1)),
                            (full[y + 2, x + 1], (x + 1, y + 1), (x, y + 1)), (full[y + 1, x], (x, y + 1), (x, y))):
            if not there:
                step.setdefault(a, []).append(b)
    at = first = min(step)
    came, path = (1, 0), []
    while True:
        path.append(at)
        # (where two cells touch at a corner only: turn right, so that the border does not cross itself)
        nxt = min(step[at], key=lambda q: came[0] * (q[1] - at[1]) - came[1] * (q[0] - at[0]))
        step[at].remove(nxt)
        came, at = (nxt[0] - at[0], nxt[1] - at[1]), nxt
        if at == first:
            break
    p = np.array(path, float)
    keep = [i for i in range(len(p)) if _cross(p[i - 1], p[i], p[(i + 1) % len(p)]) != 0]
    return p[keep] / size, part


def _cross(a, b, c):
    return (b[0] - a[0]) * (c[1] - b[1]) - (b[1] - a[1]) * (c[0] - b[0])


def area(p):
    x, y = p[:, 0], p[:, 1]
    return float(np.dot(x, np.roll(y, -1)) - np.dot(y, np.roll(x, -1))) / 2


def _crosses(a, b, p, leave):
    """Whether segment a-b cuts an edge of polygon p; leave: numbers of edges that may touch it."""
    i = np.array([k for k in range(len(p)) if k not in leave])
    if not len(i):
        return False
    c, d = p[i], p[(i + 1) % len(p)]

    def side(o, q, r):
        return (q[..., 0] - o[..., 0]) * (r[..., 1] - o[..., 1]) - (q[..., 1] - o[..., 1]) * (r[..., 0] - o[..., 0])
    return bool(((side(a, b, c) * side(a, b, d) <= 0) & (side(c, d, a) * side(c, d, b) <= 0)).any())


def simplified(p, corners):
    """A polygon with that many corners around polygon p, adding as little as it can at each step; stays within 0..1."""
    p = p.copy()
    while len(p) > corners:
        n, best = len(p), None
        for i in range(n):
            a, b, c, d = p[i - 1], p[i], p[(i + 1) % n], p[(i + 2) % n]
            turn = _cross(a, b, c)
            if turn <= 1e-12:                                    # a dent: leave its corner out
                cost, new = -turn / 2, np.delete(p, i, 0)
                edge, leave = (a, c), {(i - 2) % n, (i - 1) % n, i, (i + 1) % n}
                if best is None or cost < best[0]:
                    if not _crosses(*edge, p, leave):
                        best = cost, new
            if turn > 0 and _cross(b, c, d) > 0:                 # an edge between two bulges: lengthen its neighbours
                u, v = b - a, c - d
                det = u[0] * v[1] - u[1] * v[0]
                if abs(det) < 1e-12:
                    continue
                s = ((c - b)[0] * v[1] - (c - b)[1] * v[0]) / det
                t = ((c - b)[0] * u[1] - (c - b)[1] * u[0]) / det
                q = b + s * u
                cost = abs(_cross(b, q, c)) / 2
                if s < 0 or t < 0 or (q < 0).any() or (q > 1).any() or (best is not None and cost >= best[0]):
                    continue
                leave = {(i - 1) % n, i, (i + 1) % n, (i - 2) % n, (i + 2) % n}
                if _crosses(b, q, p, leave) or _crosses(q, c, p, leave):
                    continue
                new = p.copy()
                new[i] = q
                best = cost, np.delete(new, (i + 1) % n, 0)
        if best is None:
            break
        p = best[1]
    return p


def triangles(p):
    """Polygon p, anticlockwise, in triangles (corner numbers)."""
    left, out = list(range(len(p))), []
    while len(left) > 3:
        n, best = len(left), None
        for k in range(n):
            a, b, c = left[k - 1], left[k], left[(k + 1) % n]
            if _cross(p[a], p[b], p[c]) <= 0:
                continue
            others = [q for q in left if q not in (a, b, c)]
            if any(_cross(p[a], p[b], p[q]) >= 0 and _cross(p[b], p[c], p[q]) >= 0 and _cross(p[c], p[a], p[q]) >= 0 for q in others):
                continue
            sides = [np.linalg.norm(p[a] - p[b]), np.linalg.norm(p[b] - p[c]), np.linalg.norm(p[c] - p[a])]
            good = _cross(p[a], p[b], p[c]) / max(sides) ** 2    # the plumpest ear first: no slivers
            if best is None or good > best[0]:
                best = good, k, (a, b, c)
        if best is None:
            raise ValueError("the outline crosses itself")
        out.append(best[2])
        del left[best[1]]
    return np.array([*out, tuple(left)])


def cards(tris, uvs, verts):
    """Which triangles make up whole rectangles that show the whole texture: [(t0, t1)], and per rectangle the places of
    the texture's corners (0, 0), (1, 0), (0, 1). Raises ValueError if there is anything else."""
    if len(tris) % 2:
        raise ValueError("an odd triangle")
    pairs = np.arange(len(tris)).reshape(-1, 2)
    where = np.full((len(pairs), 2, 2, 3), np.nan)
    for k, pair in enumerate(pairs):
        for t in pair:
            for v, uv in zip(tris[t], uvs[t]):
                u = np.round(uv).astype(int)
                if np.abs(uv - u).max() > 1e-3 or u.min() < 0 or u.max() > 1:
                    raise ValueError("a card that shows a part of its texture (trimmed already?)")
                where[k, u[0], u[1]] = verts[v]
    if np.isnan(where).any():
        raise ValueError("two triangles that are no rectangle")
    skew = np.abs(where[:, 1, 1] - (where[:, 1, 0] + where[:, 0, 1] - where[:, 0, 0])).max(1)
    size = np.linalg.norm(where[:, 1, 1] - where[:, 0, 0], axis=1)
    if (skew > 0.01 * size).any():
        raise ValueError("a bent card")
    return pairs, where[:, 0, 0], where[:, 1, 0], where[:, 0, 1]


def trimmed(tris, uvs, normals, verts, shape):
    """The same cards in the outline `shape`: (tris, uvs, normals, verts), all per corner but verts."""
    pairs, o, u, v = cards(tris, uvs, verts)
    ears, n = triangles(shape), len(shape)
    new = o[:, None] + shape[None, :, :1] * (u - o)[:, None] + shape[None, :, 1:] * (v - o)[:, None]
    t = (ears[None] + np.arange(len(pairs))[:, None, None] * n).reshape(-1, 3)
    # (a card faces as it did)
    first = pairs[:, 0]
    a, b, c = (verts[tris[first, k]] for k in range(3))
    i, j, k = (new[:, ears[0][q]] for q in range(3))
    if not (np.einsum("ij,ij->i", np.cross(b - a, c - a), np.cross(j - i, k - i)) > 0).all():
        t = t[:, ::-1]
        ears = ears[:, ::-1]
    return (t, np.broadcast_to(shape[ears], (len(pairs), *ears.shape, 2)).reshape(-1, 3, 2),
            np.repeat(normals[first][:, :1], len(ears), 0).repeat(3, 1), new.reshape(-1, 3))


def trim_object(obj, slot, texture, corners):
    """Trims the cards of a Blender object's material slot. All its faces have to be triangles."""
    import bpy
    from PIL import Image
    me = obj.data
    n, loops = len(me.polygons), len(me.loops)
    if loops != 3 * n:
        raise ValueError(f"{obj.name} is not in triangles")

    def read(of, name, count, width, kind=np.float32):
        a = np.empty(count * width, kind)
        of.foreach_get(name, a)
        return a.reshape(count, width)
    verts = read(me.vertices, "co", len(me.vertices), 3)
    tris = read(me.loops, "vertex_index", loops, 1, np.int32).reshape(-1, 3)
    normals = read(me.corner_normals, "vector", loops, 3).reshape(-1, 3, 3)
    layer = me.uv_layers.active
    uvs = read(layer.data, "uv", loops, 2).reshape(-1, 3, 2)
    slots = read(me.polygons, "material_index", n, 1, np.int32).ravel()
    if me.color_attributes:
        raise ValueError(f"{obj.name} has vertex colours, which are not carried over")
    with Image.open(texture) as im:
        alpha = np.asarray(im.convert("RGBA").getchannel("A"), np.float32) / 255.0
    shape = simplified(outline(covered(alpha))[0], corners)
    leaf = slots == slot
    t, uv, nrm, new = trimmed(tris[leaf], uvs[leaf], normals[leaf], verts, shape)
    used, rest = np.unique(tris[~leaf], return_inverse=True)
    all_tris = np.concatenate([rest.reshape(-1, 3), t + len(used)])
    made = bpy.data.meshes.new(me.name)
    made.from_pydata(np.concatenate([verts[used], new]).tolist(), [], all_tris.tolist())
    for m in me.materials:
        made.materials.append(m)
    made.polygons.foreach_set("material_index", np.concatenate([slots[~leaf], np.full(len(t), slot, np.int32)]))
    made.polygons.foreach_set("use_smooth", np.ones(len(all_tris), bool))
    made.uv_layers.new(name=layer.name).data.foreach_set("uv", np.concatenate([uvs[~leaf], uv]).astype(np.float32).ravel())
    made.update()
    made.normals_split_custom_set(np.concatenate([normals[~leaf], nrm]).reshape(-1, 3).tolist())
    name = me.name
    obj.data = made
    bpy.data.meshes.remove(me)
    made.name = name
    return area(shape)


def trim_prop(obj, name, textures):
    """Trims an imported plant if CORNERS names it. textures: the folder of its textures."""
    import os
    for slot, m in enumerate(obj.data.materials):
        texture = os.path.join(textures, f"T_{m.name.removeprefix('MT_')}_BC.png")
        if name in CORNERS and os.path.exists(texture):
            share = trim_object(obj, slot, texture, CORNERS[name])
            print(f"{name}: leaf cards trimmed to {share:.0%}")


def main(names):
    import os

    import bpy

    from . import blend, config
    for name in names:
        bpy.ops.wm.read_factory_settings(use_empty=True)
        path = os.path.join(config.OUT_MESHES, "Props", f"{name}.fbx")
        bpy.ops.import_scene.fbx(filepath=path)
        objs = [o for o in bpy.context.scene.objects if o.type == "MESH"]
        trim_prop(next(o for o in objs if o.name == name), name, os.path.join(config.OUT_TEXTURES, "ThirdParty", name[3:]))
        blend.export_fbx(objs, path, force=True)


if __name__ == "__main__":
    import sys
    main(sys.argv[1:] or list(CORNERS))
