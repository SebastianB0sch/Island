"""How the pictures lie on the meshes: texels per cm, how unevenly they are pulled, and whether they are mirrored."""

from __future__ import annotations

from types import SimpleNamespace

import numpy as np

import island
import sight


def corners(world, mesh):
    """(corners (T, 3, 3), slots (T,), uvs (T, 3, 2) or None) of a mesh, out of its memory block (Header in kernel_mesh.h)."""
    block = world.meshes.block(mesh)
    tris = int(np.frombuffer(block[8:12], np.int32)[0])
    at = np.frombuffer(block[24:88], np.int64)                 # corners, nodes, ids, slots, normals, uvs, colours, size

    def read(offset, kind, *shape):
        n = np.dtype(kind).itemsize * int(np.prod(shape))
        return np.frombuffer(block[offset:offset + n], kind).reshape(shape)
    return (read(at[0], np.float32, tris, 3, 3), read(at[3], np.uint16, tris),
            read(at[5], np.float32, tris, 3, 2) if at[5] else None)


def laid(points, uv, size):
    """How a texture of size (w, h) texels lies on triangles: area (cm2), dense (texels per cm: the middle one by area),
    pulled (share of the area where one direction has over 4 times the texels of the other), mirrored (share of the area)."""
    p, t = points.astype(float), uv.astype(float)
    e1, e2 = p[:, 1] - p[:, 0], p[:, 2] - p[:, 0]
    area = np.linalg.norm(np.cross(e1, e2), axis=1) / 2
    ok = area > 1e-3
    e1, e2, t, area = e1[ok], e2[ok], t[ok], area[ok]
    if not len(area):
        return None
    # the triangle in its own plane; seen from the front, y to the left of x
    long = np.linalg.norm(e1, axis=1)
    x = e1 / long[:, None]
    ax = (e2 * x).sum(1)
    ay = 2 * area / long
    d1, d2 = (t[:, 1] - t[:, 0]), (t[:, 2] - t[:, 0])
    handed = d1[:, 0] * d2[:, 1] - d1[:, 1] * d2[:, 0]
    d1, d2 = d1 * size, d2 * size
    jx = d1 / long[:, None]
    jy = (d2 - jx * ax[:, None]) / ay[:, None]
    # with the texels per cm a >= b along the two main directions: product = a b, squares = a2 + b2, and a = 4 b gives 4.25
    product = np.abs(jx[:, 0] * jy[:, 1] - jx[:, 1] * jy[:, 0])
    squares = (jx ** 2 + jy ** 2).sum(1)
    dense = np.sqrt(product)
    order = np.argsort(dense)
    mid = order[np.searchsorted(np.cumsum(area[order]), area.sum() / 2)]
    return SimpleNamespace(area=area.sum(), dense=dense[mid], pulled=area[squares > 4.25 * product].sum() / area.sum(),
                           mirrored=area[handed > 0].sum() / area.sum())


def textured(world):
    """(mesh, material, laid(), largest scale it is placed with) of every mesh slot whose colour comes from a picture."""
    from PIL import Image
    table, scale = sight.material_table(world), np.linalg.norm(world.matrix[:, 1], axis=1)
    sizes = {}
    for number, (mesh, hulls) in enumerate(world.mesh_names):
        mats = [m for m in set(table[number].tolist()) if m >= 0 and isinstance(world.materials[world.material_names[m]].get("base"), str)]
        if hulls or not mats:
            continue
        points, slots, uv = corners(world, mesh)
        largest = float(scale[world.mesh_of == number].max(initial=0))
        for m in sorted(mats):
            base = world.materials[world.material_names[m]]["base"]
            if base not in sizes:
                found = [p for p in ((island.SOURCE / "Textures" / f"{base}{e}") for e in (".png", ".jpg")) if p.is_file()]
                if not found:
                    raise FileNotFoundError(f"material {world.material_names[m]} of {mesh}: there is no picture SourceAssets/Textures/{base}.png or .jpg")
                with Image.open(found[0]) as im:
                    sizes[base] = im.size
            mine = np.isin(slots, np.flatnonzero(table[number] == m))
            if mine.any():
                yield mesh, world.material_names[m], laid(points[mine], uv[mine], sizes[base]) if uv is not None else None, largest
