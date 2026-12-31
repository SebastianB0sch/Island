"""
Terrain / water surface meshes built from the heightfield.

Terrain chunks are exported with world-space vertices (pivot at the world
origin) so they line up automatically in Unreal. Normals come from the full
heightfield gradient (custom split normals) so there are no lighting seams at
chunk borders. UV0 maps the whole island to 0..1 (Blender V up = north), which
the terrain material uses to sample the splat maps.
"""

import math
import os

import bpy
import numpy as np

from . import blend
from . import config as C


def _mesh_from_arrays(name, verts, faces, uvs=None, normals=None, mat="M_Terrain", smooth=True):
    mesh = bpy.data.meshes.new(name)
    nv = len(verts)
    nf = len(faces)
    mesh.vertices.add(nv)
    mesh.vertices.foreach_set("co", verts.astype(np.float32).ravel())
    corners = faces.shape[1]
    mesh.loops.add(nf * corners)
    mesh.loops.foreach_set("vertex_index", faces.astype(np.int32).ravel())
    mesh.polygons.add(nf)
    mesh.polygons.foreach_set("loop_start", (np.arange(nf, dtype=np.int32) * corners))
    mesh.polygons.foreach_set("loop_total", np.full(nf, corners, dtype=np.int32))
    mesh.update(calc_edges=True)
    mesh.validate(clean_customdata=False)
    mesh.materials.append(blend.material(mat))
    mesh.polygons.foreach_set("use_smooth", np.full(nf, smooth, dtype=bool))
    if uvs is not None:
        uvl = mesh.uv_layers.new(name="UVMap")
        loop_uv = uvs[faces.ravel()]
        uvl.data.foreach_set("uv", loop_uv.astype(np.float32).ravel())
    if normals is not None:
        mesh.normals_split_custom_set_from_vertices([tuple(n) for n in normals])
    mesh.update()
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.scene.collection.objects.link(obj)
    return obj


def grid_mesh(name, xs, ys, zs, normals=None, uv_fn=None, mat="M_Terrain"):
    """xs: (ncols,), ys: (nrows,), zs: (nrows, ncols). Rows run north->south."""
    nr, nc = zs.shape
    X, Y = np.meshgrid(xs, ys)
    verts = np.stack([X.ravel(), Y.ravel(), zs.ravel()], axis=1)
    r, c = np.meshgrid(np.arange(nr - 1), np.arange(nc - 1), indexing="ij")
    a = (r * nc + c).ravel()
    b = a + 1
    d = a + nc
    e = d + 1
    # CCW seen from above: (a: NW) -> (d: SW) -> (e: SE) -> (b: NE)
    faces = np.stack([a, d, e, b], axis=1)
    uvs = uv_fn(verts) if uv_fn else None
    nrm = normals.reshape(-1, 3) if normals is not None else None
    return _mesh_from_arrays(name, verts, faces, uvs, nrm, mat)


def terrain_uv(verts):
    u = (verts[:, 0] + C.HALF) / C.WORLD_SIZE
    v = (verts[:, 1] + C.HALF) / C.WORLD_SIZE
    return np.stack([u, v], axis=1)


def tri_grid_mesh(name, xs, ys, zs, normals, diag, uv_fn, mat="M_Terrain"):
    """Terrain chunk as explicit triangles: diag[r, c] True splits quad (r, c) north-west -> south-east,
    False north-east -> south-west (terrain.mesh_diagonals). Exporting quads would leave the split to the
    importer - and then nothing could be placed exactly on the surface."""
    nr, nc = zs.shape
    X, Y = np.meshgrid(xs, ys)
    verts = np.stack([X.ravel(), Y.ravel(), zs.ravel()], axis=1)
    r, c = np.meshgrid(np.arange(nr - 1), np.arange(nc - 1), indexing="ij")
    nw = (r * nc + c).ravel()
    ne, sw = nw + 1, nw + nc
    se = sw + 1
    d = np.asarray(diag, bool).ravel()
    # CCW seen from above
    t1 = np.where(d[:, None], np.stack([nw, sw, se], 1), np.stack([nw, sw, ne], 1))
    t2 = np.where(d[:, None], np.stack([nw, se, ne], 1), np.stack([sw, se, ne], 1))
    faces = np.stack([t1, t2], 1).reshape(-1, 3)
    return _mesh_from_arrays(name, verts, faces, uv_fn(verts), normals.reshape(-1, 3), mat)


def build_chunks(h, export=True, log=print, keep=False):
    from .terrain import mesh_diagonals
    n = C.MESH_QUADS
    step = (C.FIELD_RES - 1) // n
    hs = h[::step, ::step].astype(np.float64)
    sp = C.WORLD_SIZE / n
    gy, gx = np.gradient(hs, sp)            # gy = dh/drow = -dh/dy
    nrm = np.stack([-gx, gy, np.ones_like(gx)], axis=-1)
    nrm /= np.linalg.norm(nrm, axis=-1, keepdims=True)
    diag = mesh_diagonals(hs)
    q = n // C.CHUNKS
    xs_all = -C.HALF + np.arange(n + 1) * sp
    ys_all = C.HALF - np.arange(n + 1) * sp
    objs = []
    for cj in range(C.CHUNKS):          # rows (north -> south)
        for ci in range(C.CHUNKS):      # cols (west -> east)
            r0, c0 = cj * q, ci * q
            zs = hs[r0:r0 + q + 1, c0:c0 + q + 1]
            name = f"SM_Terrain_{ci:02d}_{cj:02d}"
            o = tri_grid_mesh(name, xs_all[c0:c0 + q + 1], ys_all[r0:r0 + q + 1], zs,
                              nrm[r0:r0 + q + 1, c0:c0 + q + 1], diag[r0:r0 + q, c0:c0 + q], terrain_uv)
            if export:
                blend.export_fbx([o], os.path.join(C.OUT_MESHES, "Terrain", name + ".fbx"))
            if keep:
                objs.append(o)
            else:
                blend.delete([o])
    log(f"  terrain: {C.CHUNKS * C.CHUNKS} chunks of {q}x{q} quads ({sp:.2f} m)")
    return objs


def build_preview_terrain(h, quads=504):
    """Single lower resolution terrain object for Blender preview renders."""
    step = (C.FIELD_RES - 1) // quads
    hs = h[::step, ::step].astype(np.float64)
    sp = C.WORLD_SIZE / quads
    gy, gx = np.gradient(hs, sp)
    nrm = np.stack([-gx, gy, np.ones_like(gx)], axis=-1)
    nrm /= np.linalg.norm(nrm, axis=-1, keepdims=True)
    xs = -C.HALF + np.arange(quads + 1) * sp
    ys = C.HALF - np.arange(quads + 1) * sp
    return grid_mesh("PreviewTerrain", xs, ys, hs, nrm, terrain_uv)


def flat_square(name, half, z, cells, mat):
    xs = np.linspace(-half, half, cells + 1)
    ys = np.linspace(half, -half, cells + 1)
    zs = np.full((cells + 1, cells + 1), z)
    nrm = np.zeros((cells + 1, cells + 1, 3))
    nrm[..., 2] = 1.0
    uv = lambda v: np.stack([v[:, 0] / 100.0, v[:, 1] / 100.0], axis=1)
    return grid_mesh(name, xs, ys, zs, nrm, uv, mat)


def tri_mesh(name, verts, tris, uvs, mat, uvs2=None, normals=None):
    """Triangle soup with shared vertices, one or two UV sets (water surfaces). normals: per vertex, or Blender's own."""
    verts = np.asarray(verts, np.float64)
    tris = np.asarray(tris, np.int64).reshape(-1, 3)
    obj = _mesh_from_arrays(name, verts, tris, np.asarray(uvs, np.float64), normals, mat)
    mesh = obj.data
    if uvs2 is not None:
        uvl = mesh.uv_layers.new(name="UVData")
        uvl.data.foreach_set("uv", np.asarray(uvs2, np.float32)[tris.ravel()].ravel())
    mesh.update()
    return obj


def _compact(verts, tris, *attrs):
    """Drop unused vertices; returns (verts, tris, *attrs) re-indexed."""
    tris = np.asarray(tris, np.int64).reshape(-1, 3)
    used = np.unique(tris)
    remap = np.full(len(verts), -1, dtype=np.int64)
    remap[used] = np.arange(len(used))
    return (verts[used], remap[tris]) + tuple(a[used] for a in attrs)


# Water is cut into squares this wide (m), so that what is behind the camera or a hill is not drawn. The far sea, beyond the
# terrain, stays one mesh: it is a few thousand triangles.
WATER_TILE_M = {"SM_Ocean": 384.0, "SM_SurfSpray": 192.0, "SM_River": 96.0, "SM_LakeSurface": 192.0}


def vertex_normals(verts, tris):
    """Smooth normals of a triangle mesh, weighted by area: taken before it is cut, so that no seam shows in the light."""
    a, b, c = (verts[tris[:, k]] for k in range(3))
    face = np.cross(b - a, c - a)
    out = np.zeros((len(verts), 3))
    for k in range(3):
        np.add.at(out, tris[:, k], face)
    return out / np.maximum(np.linalg.norm(out, axis=1, keepdims=True), 1e-12)


def water_tiles(name, verts, tris, *attrs):
    """[(mesh name, vertices, triangles, *attributes)] of a sheet of water. Every triangle goes whole into the square its
    middle lies in; vertices on a cut are in both pieces at the same place, so no wave can open it."""
    size = next((w for key, w in WATER_TILE_M.items() if name.startswith(key)), None)
    if size is None:
        return [(name, verts, tris) + attrs]
    middle = verts[tris][:, :, :2].mean(1)
    at = np.floor((middle + C.HALF) / size).astype(int)
    far = (np.abs(middle) > C.HALF).any(1) if name == "SM_Ocean" else np.zeros(len(tris), bool)
    out = []
    if far.any():
        out.append((name,) + _compact(verts, tris[far], *attrs))
    for i, j in np.unique(at[~far], axis=0):
        mine = ~far & (at[:, 0] == i) & (at[:, 1] == j)
        out.append((f"{name}_{i:02d}_{j:02d}",) + _compact(verts, tris[mine], *attrs))
    return out


def water_objects(name, verts, tris, uvs, mat, uvs2=None):
    """{mesh name: object} of a sheet of water in tiles."""
    verts, tris, uvs = np.asarray(verts, np.float64), np.asarray(tris, np.int64).reshape(-1, 3), np.asarray(uvs, np.float64)
    attrs = [vertex_normals(verts, tris), uvs] + ([] if uvs2 is None else [np.asarray(uvs2, np.float64)])
    return {n: tri_mesh(n, v, t, uv, mat, uvs2=more[0] if more else None, normals=nrm)
            for n, v, t, nrm, uv, *more in water_tiles(name, verts, tris, *attrs)}


def export_water(objs):
    """Writes the water meshes and removes tiles of the same sheets that are no longer among them."""
    folder = os.path.join(C.OUT_MESHES, "Water")
    sheets = [key for key in WATER_TILE_M if any(n.startswith(key) for n in objs)]
    for old in water_mesh_names(folder):
        if old not in objs and any(old.startswith(key) for key in sheets):
            os.remove(os.path.join(folder, old + ".fbx"))
    for name, o in objs.items():
        path = os.path.join(folder, name + ".fbx")
        blend.export_fbx([o], path, force=not os.path.exists(path))


def water_mesh_names(folder=None):
    """The water meshes there are, as files (without the plants of the banks, which the layout places)."""
    folder = folder or os.path.join(C.OUT_MESHES, "Water")
    first = ("SM_Ocean", "SM_SeaFloor", "SM_LakeSurface", "SM_SurfSpray", "SM_RapidSpray", "SM_River_")
    names = [n[:-4] for n in os.listdir(folder) if n.endswith(".fbx") and n.startswith(first)] if os.path.isdir(folder) else []
    return sorted(names, key=lambda n: (next(k for k, f in enumerate(first) if n.startswith(f)), n))


def _grid_tris(keep, nc):
    """Two triangles (CCW from above) for every kept cell of a row-major vertex grid with nc columns;
    keep[r, c] is the cell whose north-west vertex is (r, c). Rows run north -> south."""
    r, c = np.nonzero(keep)
    a = r * nc + c
    b, d = a + 1, a + nc
    e = d + 1
    return np.concatenate([np.stack([a, d, e], 1), np.stack([a, e, b], 1)])


def _cells_in(zone, n, cell, half):
    """Which of the n x n ocean cells touch the bool grid `zone` (heightfield layout)."""
    r, c = np.nonzero(zone)
    sp = C.HALF * 2.0 / (zone.shape[0] - 1)
    i = np.clip(((-C.HALF + c * sp + half) / cell).astype(int), 0, n - 1)
    j = np.clip(((half - (C.HALF - r * sp)) / cell).astype(int), 0, n - 1)
    hit = np.zeros((n, n), bool)
    hit[j, i] = True
    return hit


def _split_cells(fine, keep, xs, ys, k, base):
    """The cells of `fine` cut k x k. A kept neighbour on their edge becomes a fan that uses the same new vertices, so
    the finer edge cannot open when the waves move it. -> (new vertices numbered from base, triangles, cells done)."""
    n = fine.shape[1]
    new, index, tris = [], {}, []

    def vid(r, c):                                     # a vertex by its place on the k times finer grid
        if r % k == 0 and c % k == 0:
            return (r // k) * (n + 1) + c // k
        if (r, c) not in index:
            index[(r, c)] = base + len(new)
            x0, y0 = xs[c // k], ys[r // k]
            new.append((x0 + (c % k) * (xs[1] - xs[0]) / k, y0 + (r % k) * (ys[1] - ys[0]) / k))
        return index[(r, c)]
    for r, c in zip(*np.nonzero(fine)):
        ids = [[vid(r * k + a, c * k + b) for b in range(k + 1)] for a in range(k + 1)]
        for a in range(k):
            for b in range(k):
                nw, ne, sw, se = ids[a][b], ids[a][b + 1], ids[a + 1][b], ids[a + 1][b + 1]
                tris += [(nw, sw, se), (nw, se, ne)]
    p = np.pad(fine, 1)
    rim = keep & ~fine & (p[:-2, 1:-1] | p[2:, 1:-1] | p[1:-1, :-2] | p[1:-1, 2:])
    for r, c in zip(*np.nonzero(rim)):
        ring = []                                      # round the cell counter-clockwise, seen from above
        for near, line in ((p[r + 1, c], [(b, 0) for b in range(k)]), (p[r + 2, c + 1], [(k, b) for b in range(k)]),
                           (p[r + 1, c + 2], [(k - b, k) for b in range(k)]), (p[r, c + 1], [(0, k - b) for b in range(k)])):
            ring += [vid(r * k + a, c * k + b) for a, b in (line if near else line[:1])]
        hub = base + len(new)
        new.append(((xs[c] + xs[c + 1]) / 2.0, (ys[r] + ys[r + 1]) / 2.0))
        tris += [(hub, ring[i], ring[(i + 1) % len(ring)]) for i in range(len(ring))]
    return (np.asarray(new, np.float64).reshape(-1, 2), np.asarray(tris, np.int64).reshape(-1, 3), fine | rim)


def ocean_surface(h, joins=()):
    """Ocean mesh for a displaced sea: a 5 m grid over the terrain domain wherever there is sea (or land low
    enough for a wave to wash over), then rings of doubling cell size out to 20 km. The rings are stitched
    2:1 (no T-junctions). Along open beaches the grid is SURF_SPLIT times finer, for the breakers. The wave mask is zero from the domain edge outwards, so they stay flat."""
    from . import water as W
    from .terrain import Field
    cell = W.OCEAN_CELL
    half = math.ceil(C.HALF / cell / 2.0) * 2.0 * cell           # 1540 m: an even number of 5 m cells
    n = int(round(2 * half / cell))
    xs = -half + np.arange(n + 1) * cell
    ys = half - np.arange(n + 1) * cell
    X, Y = np.meshgrid(xs, ys)
    low = Field(h)(X, Y) < 1.2                                    # vertices a crest can reach
    keep = low[:-1, :-1] | low[1:, :-1] | low[:-1, 1:] | low[1:, 1:]
    keep[[0, -1], :] = True                                       # the rim the first ring is stitched to
    keep[:, [0, -1]] = True
    base = (n + 1) * (n + 1)
    fine = _cells_in(W.surf_zone(h, C.HALF * 2.0 / (h.shape[0] - 1), joins), n, cell, half) & keep
    fine[[0, -1], :] = fine[:, [0, -1]] = False
    more_v, more_t, done = _split_cells(fine, keep, xs, ys, W.SURF_SPLIT, base)
    verts = [np.stack([X.ravel(), Y.ravel()], 1), more_v]
    tris = [_grid_tris(keep & ~done, n + 1), more_t]
    base += len(more_v)
    # ---- rings: cell size doubles; the ring's inner row of cells fans onto the finer boundary's midpoints
    index = {}
    for i, (x, y) in enumerate(verts[0]):
        if abs(abs(x) - half) < 1e-6 or abs(abs(y) - half) < 1e-6:
            index[(round(x * 4), round(y * 4))] = i
    ring_v = []

    def vid(x, y):
        k = (round(x * 4), round(y * 4))
        if k not in index:
            index[k] = base + len(ring_v)
            ring_v.append((x, y))
        return index[k]

    ring_t = []
    r_in, c = half, cell
    while r_in < C.OCEAN_RADIUS * 1.2:
        c2 = c * 2.0
        width = 2 if int(round(r_in / c2)) % 2 == 0 else 3        # keeps the next boundary on the next grid
        if r_in + width * c2 > C.OCEAN_RADIUS * 1.3:
            width = 1
        r_out = r_in + width * c2
        m = int(round(2 * r_out / c2))
        for j in range(m):
            for i in range(m):
                x0, y1 = -r_out + i * c2, r_out - j * c2          # cell: west edge x0, north edge y1
                x1, y0 = x0 + c2, y1 - c2
                if x0 >= -r_in - 1e-6 and x1 <= r_in + 1e-6 and y0 >= -r_in - 1e-6 and y1 <= r_in + 1e-6:
                    continue                                       # inside the previous level
                nw, ne, sw, se = vid(x0, y1), vid(x1, y1), vid(x0, y0), vid(x1, y0)
                # an edge lying on the inner boundary has a finer vertex at its middle
                mid = None
                if abs(y0 - r_in) < 1e-6 and -r_in - 1e-6 <= x0 and x1 <= r_in + 1e-6:
                    mid = ("s", vid(x0 + c, y0))
                elif abs(y1 + r_in) < 1e-6 and -r_in - 1e-6 <= x0 and x1 <= r_in + 1e-6:
                    mid = ("n", vid(x0 + c, y1))
                elif abs(x1 + r_in) < 1e-6 and -r_in - 1e-6 <= y0 and y1 <= r_in + 1e-6:
                    mid = ("e", vid(x1, y0 + c))
                elif abs(x0 - r_in) < 1e-6 and -r_in - 1e-6 <= y0 and y1 <= r_in + 1e-6:
                    mid = ("w", vid(x0, y0 + c))
                if mid is None:
                    ring_t += [(nw, sw, se), (nw, se, ne)]
                elif mid[0] == "s":
                    ring_t += [(nw, sw, mid[1]), (nw, mid[1], ne), (ne, mid[1], se)]
                elif mid[0] == "n":
                    ring_t += [(sw, se, mid[1]), (sw, mid[1], nw), (mid[1], se, ne)]
                elif mid[0] == "e":
                    ring_t += [(nw, sw, mid[1]), (nw, mid[1], ne), (sw, se, mid[1])]
                else:
                    ring_t += [(sw, se, mid[1]), (mid[1], se, ne), (mid[1], ne, nw)]
        r_in, c = r_out, c2
    v2 = np.vstack(verts + ([np.asarray(ring_v, np.float64)] if ring_v else []))
    t = np.vstack(tris + ([np.asarray(ring_t, np.int64)] if ring_t else []))
    v3 = np.concatenate([v2, np.zeros((len(v2), 1))], 1)
    v3, t = _compact(v3, t)
    uvs = np.stack([v3[:, 0] / 100.0, v3[:, 1] / 100.0], 1)
    return v3, t, uvs


SPRAY_CELL_M = 1.4            # one card of spray in a square this wide
SPRAY_CARD_M = 0.04


def surf_spray(h, joins=()):
    """SM_SurfSpray: 4 cm squares scattered over the strip where breakers stand up, 3 cm above the sea. Its material opens
    them into cards when a crest passes (materials.py build_surf_spray). -> (vertices, triangles, corner uvs, two
    random numbers per card as uvs)."""
    from . import water as W
    from .terrain import Field
    from scipy import ndimage
    sp = C.HALF * 2.0 / (h.shape[0] - 1)
    rng = np.random.default_rng(C.SEED + 77)
    n = int(C.HALF * 2.0 / SPRAY_CELL_M)
    i, j = np.meshgrid(np.arange(n), np.arange(n))
    p = (np.stack([i.ravel(), j.ravel()], 1) + rng.uniform(0.0, 1.0, (n * n, 2))) * SPRAY_CELL_M - C.HALF
    off = Field((ndimage.distance_transform_edt(h < 0.0) * sp).astype(np.float32))(p[:, 0], p[:, 1])
    p = p[(off > 4.0) & (off < W.SURF_REACH_M * 0.85) & (Field(W.surf_map(h, sp, joins))(p[:, 0], p[:, 1]) > 0.3)]
    corner = np.array([(0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0)])
    v = np.concatenate([(p[:, None] + (corner - 0.5) * SPRAY_CARD_M).reshape(-1, 2), np.full((len(p) * 4, 1), 0.03)], 1)
    base = np.arange(len(p))[:, None, None] * 4
    t = (base + np.array([[0, 1, 2], [0, 2, 3]])).reshape(-1, 3)
    luck = np.repeat(rng.uniform(0.0, 1.0, (len(p), 2)), 4, axis=0)
    return v, t, np.tile(corner, (len(p), 1)), luck


RAPID_SPRAY_SHARE = 0.075      # of the vertices (25 cm apart) in the whitest water: how many throw spray


def rapid_spray(surfaces):
    """SM_RapidSpray: the same small squares on the white water of the rivers, most of them where it is whitest: crests,
    boulders, piers (M_DA_RapidSpray). surfaces = [(river points, vertices, uv1)] of river_surface.
    -> (vertices, triangles, corner uvs, (way the current runs there in Unreal's axes, 0..1 of a turn; a random number))."""
    rng = np.random.default_rng(C.SEED + 78)
    at, way = [np.zeros((0, 3))], [np.zeros(0)]
    for points, v, uv1 in surfaces:
        p = np.asarray(points, np.float64)
        odds = np.clip((uv1[:, 0] - 0.55) / 0.45, 0.0, 1.0) * np.clip((0.75 - uv1[:, 1]) * 4.0, 0.0, 1.0)
        v = v[rng.uniform(0.0, 1.0, len(v)) < odds * RAPID_SPRAY_SHARE]
        k = np.array([int(np.hypot(p[:, 0] - x, p[:, 1] - y).argmin()) for x, y, _z in v], int).reshape(-1)
        k = np.minimum(k, len(p) - 2)
        at.append(v)
        way.append(np.arctan2(p[k, 1] - p[k + 1, 1], p[k + 1, 0] - p[k, 0]) / (2.0 * np.pi) % 1.0)
    at, way = np.concatenate(at), np.concatenate(way)
    corner = np.array([(0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0)])
    flat = np.concatenate([(corner - 0.5) * SPRAY_CARD_M, np.full((4, 1), 0.02)], 1)
    t = (np.arange(len(at))[:, None, None] * 4 + np.array([[0, 1, 2], [0, 2, 3]])).reshape(-1, 3)
    luck = np.repeat(np.stack([way, rng.uniform(0.0, 1.0, len(at))], 1), 4, axis=0)
    return (at[:, None] + flat).reshape(-1, 3), t, np.tile(corner, (len(at), 1)), luck


def lake_surface(level):
    """Lake mesh: a 1.5 m grid (fine enough for the lake's wavelets) over every lake cell of the water raster."""
    from scipy import ndimage
    from . import water as W
    from .terrain import Field
    lake = np.isfinite(level) & (np.abs(level - C.LAKE_LEVEL) < 1e-3)
    lake = ndimage.binary_dilation(lake, iterations=2).astype(np.float32)
    lcx, lcy = C.LAKE_CENTER
    ext = max(C.LAKE_RADII) * 1.2
    for rec in C.lake_inlets():                     # the lake's arms reach beyond the ellipse
        for (x, y), hw in zip(rec["pts"], rec["half"]):
            ext = max(ext, abs(x - lcx) + hw + 6.0, abs(y - lcy) + hw + 6.0)
    cell = W.LAKE_CELL
    n = int(2 * ext / cell)
    xs = lcx - ext + np.arange(n + 1) * cell
    ys = lcy + ext - np.arange(n + 1) * cell
    X, Y = np.meshgrid(xs, ys)
    inside = Field(lake)(X, Y) > 0.25
    keep = inside[:-1, :-1] | inside[1:, :-1] | inside[:-1, 1:] | inside[1:, 1:]
    verts = np.stack([X.ravel(), Y.ravel(), np.full(X.size, C.LAKE_LEVEL)], 1)
    verts, tris = _compact(verts, _grid_tris(keep, n + 1))
    uvs = np.stack([verts[:, 0] / 50.0, verts[:, 1] / 50.0], 1)
    return verts, tris, uvs


RAPID_SPLIT = 6                     # rapids and the water round a pier: cells of 25 cm
RAPID_FOAM = 0.20                   # from this much white water on a river has standing waves
RAPID_WAVE_M = 0.21                 # height of the highest from trough to crest, per root of a metre of depth


def _nearest_on(p, arc, x, y):
    """Distance from points to the centre line p (n x 2), arc length there and the side (+1 = left bank)."""
    a, ab = p[:-1], np.diff(p, axis=0)
    l2 = np.maximum((ab ** 2).sum(1), 1e-9)
    dist, s, side = np.empty(len(x)), np.empty(len(x)), np.empty(len(x))
    for i in range(0, len(x), 4096):
        q = np.stack([x[i:i + 4096], y[i:i + 4096]], 1)[:, None, :] - a[None]
        t = np.clip((q * ab[None]).sum(2) / l2, 0.0, 1.0)
        d = np.hypot(*np.moveaxis(q - t[..., None] * ab[None], 2, 0))
        k = d.argmin(1)
        r = np.arange(len(k))
        dist[i:i + 4096], s[i:i + 4096] = d[r, k], arc[k] + t[r, k] * np.sqrt(l2[k])
        side[i:i + 4096] = np.sign(ab[k, 0] * q[r, k, 1] - ab[k, 1] * q[r, k, 0])
    return dist, s, side


def _wander(x, y, size, seed):
    """A smooth, never repeating -1 .. 1 of the place: a few waves of about `size` metres in all directions."""
    rng = np.random.default_rng(seed)
    a, k, ph = rng.uniform(0, 2 * np.pi, 7), 2 * np.pi / (size * rng.uniform(0.7, 1.6, 7)), rng.uniform(0, 2 * np.pi, 7)
    return np.sin((x[..., None] * np.cos(a) + y[..., None] * np.sin(a)) * k + ph).sum(-1) / 3.2


def rapid_waves(x, y, s, across, foam, depth):
    """Standing waves of white water: they stay where the bed makes them while the water runs through.
    s = metres downstream, across = -1 .. 1 from bank to bank. -> (height in metres, 0 in calm water and at the banks,
    crest 0 .. 1). Sharp crests and long troughs, bent into a tongue that points downstream, broken up from place to
    place and crossed by the waves both banks throw back."""
    edge = np.clip(1.0 - np.abs(across) ** 4, 0.0, 1.0)
    calm = np.clip((foam - RAPID_FOAM) / 0.4, 0.0, 1.0)
    size = RAPID_WAVE_M * np.sqrt(depth) * calm * calm * (3.0 - 2.0 * calm) * edge
    length = 2.15                                                  # 2 pi v^2 / g of water at 1.8 m/s
    # (never one even row behind the other, that is corrugated iron: the bed moves them about and each breaks where it likes)
    run = s - 1.3 * across ** 2 + 0.7 * _wander(x, y, 5.0, 5) + 1.5 * _wander(x, y, 15.0, 7)
    main = (0.5 + 0.5 * np.cos(2.0 * np.pi * run / length)) ** 1.8
    side = sum(0.5 + 0.5 * np.cos(2.0 * np.pi * (0.62 * s + k * 0.78 * across * 5.0) / 1.25 + 1.7 * k) for k in (-1.0, 1.0)) / 2.0
    broken = np.clip(0.42 + 0.95 * _wander(x, y, 3.8, 9), 0.05, 1.3) * (1.0 - 0.35 * across ** 2)
    crest = np.clip(main * broken + 0.38 * (side - 0.5), 0.0, 1.0)
    return size * (crest - 0.34), crest


STEP_SLOPE = (0.13, 0.22)           # from this fall on a brook runs in steps and pools instead of down a ramp
STEP_M = 3.1                        # from lip to lip
STEP_RISE_M = 0.30                  # a lip stands at most this far over the even slope, its pool as far under it


def brook_steps(x, y, s, across, slope):
    """A steep brook lies in pools and drops over a lip from each into the next. -> (height over the even slope in
    metres, white water 0 .. 1, share: 0 where the brook is not steep enough .. 1). The lip is bent and broken, and
    no pool is as long as the one before it."""
    share = np.clip((slope - STEP_SLOPE[0]) / (STEP_SLOPE[1] - STEP_SLOPE[0]), 0.0, 1.0)
    share = share * share * (3.0 - 2.0 * share)
    fall = 0.24                                                    # share of a step that is the drop
    turn = ((s - 0.9 * across ** 2 + 1.1 * _wander(x, y, 4.0, 11) + 1.6 * _wander(x, y, 11.0, 12)) / STEP_M) % 1.0
    pool = np.clip(turn / (1.0 - fall), 0.0, 1.0)
    drop = np.clip((turn - 1.0 + fall) / fall, 0.0, 1.0)
    drop = drop * drop * (3.0 - 2.0 * drop)
    rise = np.minimum(0.5 * (1.0 - fall) * STEP_M * slope, STEP_RISE_M) * np.clip(0.75 + 0.8 * _wander(x, y, 2.3, 13), 0.4, 1.2)
    up = rise * (2.0 * pool - 1.0 - 2.0 * drop) * np.clip(1.0 - np.abs(across) ** 4, 0.0, 1.0)
    # the drop is white, the water it falls into churns, and the end of the pool is clear
    white = np.maximum(np.where(turn > 1.0 - fall, 0.35 + 0.6 * drop, 0.0), np.where(turn <= 1.0 - fall, 1.0 * np.exp(-pool / 0.26), 0.0))
    return up * share, np.clip(white, 0.12, 1.0), share


def pier_wave(x, y, piers, reach, flow, rise=0.13):
    """Water round bridge piers: it piles up against the cutwater, dips along the sides, and trails a V of waves with
    broken water between. flow = unit vectors downstream at each point. -> (height in metres, foam 0 .. 1)."""
    up, foam = np.zeros(len(x)), np.zeros(len(x))
    for px, py, half in piers:
        size = min(1.0, 0.35 + half)                              # a small stone makes a small wave
        along = (x - px) * flow[:, 0] + (y - py) * flow[:, 1]
        off = np.abs(-(x - px) * flow[:, 1] + (y - py) * flow[:, 0])
        head = np.exp(-((along + reach + 0.15) / 0.6) ** 2 - (off / (half + 0.35)) ** 2)
        beside = np.exp(-((off - half - 0.3) / 0.45) ** 2) * (np.abs(along) < reach) * np.clip((reach - np.abs(along)) / 1.0, 0.0, 1.0)
        behind = np.clip(along + reach, 0.0, None)
        arm = half + 0.25 + 0.34 * behind
        fade = np.exp(-behind / 6.0) * (along > -reach - 0.5)
        vee = np.exp(-((off - arm) / 0.38) ** 2) * fade
        wake = np.exp(-(off / (half + 0.5)) ** 2) * np.clip((along - reach + 0.3) / 0.6, 0.0, 1.0) * np.exp(-np.clip(along - reach, 0.0, None) / 4.5)
        up += size * rise * (head + 0.42 * vee - 0.4 * beside) + size * 0.05 * wake * np.cos(2 * np.pi * along / 0.9)
        # broken water all round a boulder (what stands in the stream is never met by a clean line)
        collar = 0.0 if len(piers) > 1 else 0.9 * np.clip((reach + 0.55 - np.hypot(along, off)) / 0.4, 0.0, 1.0)
        foam = np.maximum(foam, size * np.clip(np.maximum(0.95 * head + 0.55 * vee + 0.85 * wake + 0.35 * beside, collar), 0.0, 1.0))
    return up, foam


RIVER_END_M = 10.0                  # so far a river runs on into the lake it comes from (terrain.river_records)
BANK_REACH_M = 3.5                  # so far outside the water's nominal edge a bank may stand that holds it
RUN_OUT_M = 1.2                     # where none does, the water runs out over the ground within this distance
UNDER_BANK_M = 0.15                 # water that has no business outside the bank lies this far under the ground


def bank_lines(x, y, d, s, arc, p, ground):
    """How far from the centre line p the water at each point is held: where the ground, going outwards through the point, first
    rises above it; inf where it does not within BANK_REACH_M, nan in the lake and the sea, which have banks of their own.
    d, s = distance of the points from the centre line and metres along it (arc)."""
    level, half = np.interp(s, arc, p[:, 2]), np.interp(s, arc, p[:, 3])
    held = np.full(len(x), np.nan)
    in_lake = (s <= RIVER_END_M) & (np.abs(level - C.LAKE_LEVEL) < 0.1)
    todo = np.flatnonzero((d > half) & (d < half + BANK_REACH_M + 2.0) & ~in_lake & (level > 0.5))
    level, half, far = level[todo], half[todo], d[todo]
    cx, cy = np.interp(s[todo], arc, p[:, 0]), np.interp(s[todo], arc, p[:, 1])
    ux, uy = (x[todo] - cx) / far, (y[todo] - cy) / far
    line = np.full(len(todo), np.inf)
    for out in np.arange(-1.0, BANK_REACH_M + 0.01, 0.125):
        at = half + out
        line = np.where(np.isinf(line) & (ground(cx + ux * at, cy + uy * at) > level + 0.02), at, line)
    held[todo] = line
    return held


def within_banks(x, y, z, d, half, held, ground):
    """Heights of a river's vertices once the water keeps to its side of the bank (held: bank_lines). The grid runs on past the
    water's edge, so that the edge is under the ground; where the ground falls away behind a low bank it came out again on the
    outside. What lies past the bank there goes under the ground; where no bank holds it the water runs out."""
    todo = np.flatnonzero(d > np.fmin(held, half))
    low = ground(x[todo], y[todo])
    todo, low = todo[low < z[todo] + 0.02], low[low < z[todo] + 0.02]
    out = np.where(np.isinf(held[todo]), np.clip((d[todo] - half[todo]) / RUN_OUT_M, 0.0, 1.0), d[todo] > held[todo])
    z = z.copy()
    z[todo] += np.where(np.isnan(held[todo]), 0.0, out) * np.minimum(low - UNDER_BANK_M - z[todo], 0.0)
    return z


def river_surface(points, cell=1.5, piers=(), ground=None):
    """Water surface of one river (terrain_info.json record points [x, y, level, half, depth], every 2 m).

    A grid, not a ribbon: a ribbon folds over itself in tight bends and round ponds. Every vertex takes its
    height, its flow coordinate and its distance from the centre line from the nearest centre-line point.
    UV0 = (metres from the left bank, metres downstream); UV1 = (foam: rapids and the pool below them,
    bank: 0 mid-stream .. 1 at the water's edge). ground(x, y) = height of the terrain as drawn: the water then stays
    within_banks. Where the water is white, and round the piers of a bridge, the cells are
    split RAPID_SPLIT ways and carry standing waves. piers: [([(x, y, half width)], half length along the stream)]."""
    from scipy import ndimage
    from .terrain import polyline_distance, smoothstep
    p = np.asarray(points, np.float64)
    arc = np.concatenate([[0.0], np.cumsum(np.hypot(np.diff(p[:, 0]), np.diff(p[:, 1])))])
    level = p[:, 2].copy()
    half = p[:, 3]
    # under the sea surface at the mouth (the ocean plane takes over); the lake end is 3 cm under the lake
    level = np.where(level < 0.3, level - 0.14 * (1.0 - np.clip(level / 0.3, 0.0, 1.0)), level)
    slope = np.clip(-np.gradient(level, arc), 0.0, None)
    foam = smoothstep(0.015, 0.11, slope)
    tail = np.zeros_like(foam)                       # churned water drifts ~14 m on below a drop
    acc = 0.0
    for i in range(len(foam)):
        acc = max(float(foam[i]), acc * 0.87)
        tail[i] = acc
    foam = np.clip(np.maximum(foam, tail * 0.8), 0.0, 1.0)
    reach = float(half.max()) + 3.0 + 2 * cell
    x0, x1 = p[:, 0].min() - reach, p[:, 0].max() + reach
    y0, y1 = p[:, 1].min() - reach, p[:, 1].max() + reach
    nx, ny = int((x1 - x0) / cell) + 2, int((y1 - y0) / cell) + 2
    X, Y = np.meshgrid(x0 + np.arange(nx) * cell, y1 - np.arange(ny) * cell)
    dist, sarc = polyline_distance(X.astype(np.float32), Y.astype(np.float32), [tuple(q) for q in p[:, :2]], reach)
    ok = np.isfinite(dist)
    hw = np.interp(sarc, arc, half)
    inside = ok & (dist <= hw + 1.0)
    if ground is not None:                           # a bank a little farther out: the water reaches it
        held = np.full(X.shape, np.nan)
        held[ok] = bank_lines(X[ok], Y[ok], dist[ok], sarc[ok], arc, p, ground)
        inside |= ok & np.isfinite(held) & (dist <= held)
    keep = inside[:-1, :-1] | inside[1:, :-1] | inside[:-1, 1:] | inside[1:, 1:]
    # side of the centre line (left bank = +1 looking downstream), from the nearest segment's direction
    idx = np.clip(np.searchsorted(arc, sarc) - 1, 0, len(arc) - 2)
    tx = (p[idx + 1, 0] - p[idx, 0])
    ty = (p[idx + 1, 1] - p[idx, 1])
    side = np.sign(tx * (Y - p[idx, 1]) - ty * (X - p[idx, 0]))
    d = np.where(ok, dist, reach)
    z = np.interp(sarc, arc, level)
    white = np.where(ok, np.interp(sarc, arc, foam), 0.0)
    near = np.zeros(X.shape, bool)
    for at, reach_p in piers:
        for px, py, _half in at:
            near |= np.hypot(X - px, Y - py) < reach_p + (8.0 if len(at) > 1 else 3.5)
    rough = ndimage.binary_dilation(inside & ((white > RAPID_FOAM) | near))
    fine = keep & (rough[:-1, :-1] | rough[1:, :-1] | rough[:-1, 1:] | rough[1:, 1:])
    new, split, done = _split_cells(fine, keep, X[0], Y[:, 0], RAPID_SPLIT, X.size)
    x, y = np.concatenate([X.ravel(), new[:, 0]]), np.concatenate([Y.ravel(), new[:, 1]])
    dn, sn, side_n = _nearest_on(p[:, :2], arc, new[:, 0], new[:, 1])
    d, s = np.concatenate([d.ravel(), dn]), np.concatenate([sarc.ravel(), sn])
    side = np.concatenate([side.ravel(), side_n])
    hw, z, white = np.interp(s, arc, half), np.interp(s, arc, level), np.interp(s, arc, foam)
    bank = np.clip(d / np.maximum(hw, 0.5), 0.0, 1.0)
    # only inside the split part, and nothing where the river meets the sea or a lake still as glass
    smooth = np.zeros(len(x), bool)
    smooth[X.size:] = True
    ids = np.arange(X.size).reshape(X.shape)
    for r, c in ((0, 0), (1, 0), (0, 1), (1, 1)):
        smooth[ids[r:ids.shape[0] - 1 + r, c:ids.shape[1] - 1 + c][fine]] = True
    wave, crest = rapid_waves(x, y, s, side * bank, white, np.interp(s, arc, p[:, 4]))
    step, churn, steep = brook_steps(x, y, s, side * bank, np.interp(s, arc, slope))
    away = np.clip((z - 0.5) / 0.5, 0.0, 1.0) * smooth
    z = z + (wave * (1.0 - 0.6 * steep) + step) * away
    # white sits on the crests, dark water shows in the troughs
    white = white * np.where(smooth, 0.46 + 0.8 * crest, 1.0)
    white = white + (churn - white) * steep * smooth
    k = np.clip(np.searchsorted(arc, s) - 1, 0, len(arc) - 2)
    flow = np.stack([p[k + 1, 0] - p[k, 0], p[k + 1, 1] - p[k, 1]], 1)
    flow /= np.maximum(np.hypot(flow[:, 0], flow[:, 1]), 1e-9)[:, None]
    for at, reach_p in piers:
        up, churned = pier_wave(x, y, at, reach_p, flow)
        z, white = z + up * smooth * (1.0 - bank ** 4), np.maximum(white, churned * smooth)
    if ground is not None:
        z = within_banks(x, y, z, d, hw, bank_lines(x, y, d, s, arc, p, ground), ground)
    verts = np.stack([x, y, z], 1)
    uv0 = np.stack([hw - side * d, s], 1)
    uv1 = np.stack([np.clip(white, 0.0, 1.0), bank ** 2], 1)
    verts, tris, uv0, uv1 = _compact(verts, np.concatenate([_grid_tris(keep & ~done, nx), split]), uv0, uv1)
    return verts, tris, uv0, uv1


def river_piers(info, river_id):
    """What stands in this river: the piers of its stone bridges."""
    from .assets import bridges as BR
    found = [BR.stone_piers(b) for b in info.get("bridges", []) if b["river"] == river_id]
    return [f for f in found if f[0]]


SUNK_STONE_M = 0.4


def river_stones(points, instances, outline):
    """The boulders of the layout (instances of layout.json, UE cm) that a river has to go round or heaves over, as
    river_surface's piers: those that break its surface or come within SUNK_STONE_M of it. (The ones a Fab pack brings are
    taller and all of these stand out.) outline(name) = the vertices of that prop in metres."""
    p = np.asarray(points, np.float64)
    out = []
    for name, group in sorted(instances.items()):
        if "Rock" not in name or name.startswith("SM_Int_"):
            continue
        at = np.asarray([it[:5] for it in group["items"]], np.float64).reshape(-1, 5)
        x, y, base, size = at[:, 0] / 100.0, -at[:, 1] / 100.0, at[:, 2] / 100.0, at[:, 4]
        for i in range(len(x)):
            d = np.hypot(p[:, 0] - x[i], p[:, 1] - y[i])
            k = int(d.argmin())
            if d[k] > p[k, 3]:
                continue
            v = outline(name) * size[i]
            top, line = float(v[:, 2].max()), float(p[k, 2] - base[i])
            wet = np.abs(v[:, 2] - min(line, top)) < 0.25 * np.ptp(v[:, 2])
            if top < line - SUNK_STONE_M or not wet.any():
                continue                                               # deep down
            r = float(np.quantile(np.hypot(v[wet, 0], v[wet, 1]), 0.7))
            out.append(([(float(x[i]), float(y[i]), 0.75 * r)], 0.85 * r))
    return out


def wet_solids(info, instances, outline, level):
    """Every boulder of the layout with its foot in water, and the piers of the stone bridges: two lists of
    [x, y, z of the water, half width] in metres. Whether a boulder breaks the surface is for the level to say: it may
    draw a taller one from a Fab pack. level: the water's height per heightfield cell, NaN where dry."""
    n = level.shape[0]
    sp = C.WORLD_SIZE / (n - 1)
    stones, piers = [], []

    def surface(x, y, r):
        """The water nearest to (x, y), at most r away, or None. (The highest within r is the water upstream, and on a
        steep brook that stands above most of its stones.)"""
        c, row = (x + C.HALF) / sp, (C.HALF - y) / sp
        k = max(r / sp, 1.0)
        rows, cols = (np.arange(max(int(q - k), 0), min(int(q + k) + 2, n)) for q in (row, c))
        near = level[rows[0]:rows[-1] + 1, cols[0]:cols[-1] + 1] if len(rows) and len(cols) else np.empty((0, 0))
        away = np.where(np.isfinite(near), np.hypot(rows[:, None] - row, cols[None] - c), np.inf)
        return float(near.flat[away.argmin()]) if near.size and away.min() <= k else None
    for name, group in sorted(instances.items()):
        if "Rock" not in name or name.startswith("SM_Int_") or not group["items"]:       # (a rocking chair)
            continue
        v = outline(name)
        lo = float(v[:, 2].min())
        for it in group["items"]:
            x, y, base, size = it[0] / 100.0, -it[1] / 100.0, it[2] / 100.0, it[4]
            r = float(np.hypot(v[:, 0], v[:, 1]).max()) * size
            z = surface(x, y, r)
            if z is not None and base + lo * size < z - 0.05:
                stones.append((x, y, z, r))
    for rec in info.get("rivers", []):
        p = np.asarray(rec["points"], np.float64)
        for places, half in river_piers(info, rec["id"]):
            for x, y, r in places:
                k = int(np.hypot(p[:, 0] - x, p[:, 1] - y).argmin())
                piers.append((float(x), float(y), float(p[k, 2]), float(max(r, half))))
    return tuple([[round(q, 3) for q in o] for o in out] for out in (stones, piers))


def export_rivers(info, ground, instances=None, outline=None, export=True):
    """Every river surface -> Meshes/Water, within the banks of the ground as drawn (terrain.MeshField); with the layout's
    instances also round the boulders. -> (objects, triangles)."""
    objs, n, surfaces = {}, 0, []
    for rec in info.get("rivers", []):
        solid = river_piers(info, rec["id"])
        if instances is not None:
            solid += river_stones(rec["points"], instances, outline)
        v, t, uv0, uv1 = river_surface(rec["points"], piers=solid, ground=ground)
        name = river_mesh_name(rec["id"])
        objs.update(water_objects(name, v, t, uv0, "M_River", uvs2=uv1))
        n += len(t)
        surfaces.append((rec["points"], v, uv1))
    v, t, uv0, uv1 = rapid_spray(surfaces)
    objs["SM_RapidSpray"] = tri_mesh("SM_RapidSpray", v, t, uv0, "M_RapidSpray", uvs2=uv1)
    n += len(t)
    if export:
        export_water(objs)
    return objs, n


def build_water(h, export=True, log=print):
    """Ocean (graded grid), sea floor plane, lake and river surfaces -> Meshes/Water."""
    from . import jsonio, terrain
    objs = {}
    from . import water as W
    info = jsonio.read_json(os.path.join(C.CACHE_DIR, "terrain_info.json"))
    joins = W.river_joins(info.get("rivers", []))
    v, t, uv = ocean_surface(h, joins)
    objs.update(water_objects("SM_Ocean", v, t, uv, "M_Ocean"))
    n_ocean = len(t)
    v, t, uv0, uv1 = surf_spray(h, joins)
    objs.update(water_objects("SM_SurfSpray", v, t, uv0, "M_SurfSpray", uvs2=uv1))
    n_spray = len(t) // 2
    objs["SM_SeaFloor"] = flat_square("SM_SeaFloor", 20000.0, C.SEA_FLOOR - 0.4, 8, "M_Sand")
    level = terrain.load_water()
    v, t, uv = lake_surface(level)
    objs.update(water_objects("SM_LakeSurface", v, t, uv, "M_LakeWater"))
    n_lake = len(t)
    rivers, n_river = export_rivers(info, terrain.MeshField(h), export=False)      # (the layout stage: again, round its boulders)
    objs.update(rivers)
    if export:
        export_water(objs)
    log(f"  water: ocean {n_ocean} tris, {n_spray} cards of spray, lake {n_lake}, rivers {n_river} ({len(info.get('rivers', []))})")
    return objs


def river_mesh_name(river_id):
    from . import waterways
    return waterways.mesh_name(river_id)
