"""Python side of kernel.cpp: builds the library, keeps mesh blocks on disk, and turns arrays into calls.

    scene = Scene(blocks, items, ...)            # scene.py makes one from the built level
    hit = scene.rays(origins, directions)        # hit.distance, hit.item, hit.normal ...
"""

from __future__ import annotations

import ctypes
import functools
import sys
from pathlib import Path
from types import SimpleNamespace

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "tests"))
import cxx  # noqa: E402

TWO_SIDED, TRANSLUCENT, FRONT_ONLY = 1, 2, 4                    # material flags (FRONT_ONLY: pictures pass through its back)
BEHIND, SHADOW, FIGHTS = 1, 2, 4                               # pixel flags
PIXEL = np.dtype([("depth", "f4"), ("normal", "f4", 3), ("uv", "f4", 2), ("colour", "f4", 4), ("item", "i4"), ("mat", "i4"),
                  ("tri", "i4"), ("second", "f4"), ("second_mat", "i4"), ("glass", "f4"), ("flags", "u4")])

# kinds of argument
_HANDLE = ctypes.c_void_p


def _array(kind):
    return np.ctypeslib.ndpointer(kind, flags="C_CONTIGUOUS")


@functools.lru_cache(maxsize=None)
def library():
    """The compiled kernel. Raises RuntimeError without a compiler."""
    lib = ctypes.CDLL(str(cxx.build_library(HERE / "kernel.cpp")))
    f8, f4, i4, u4, u1 = _array("f8"), _array("f4"), _array("i4"), _array("u4"), _array("u1")
    num, big, flt = ctypes.c_int32, ctypes.c_int64, ctypes.c_float
    lib.wk_mesh_build.argtypes = [f4, num, _array("u2"), num, _HANDLE, _HANDLE, _HANDLE, _HANDLE]
    lib.wk_mesh_build.restype = big
    lib.wk_scene_new.argtypes = [_HANDLE, num, i4, u4, f8, i4, num, i4, num, u4, num]
    lib.wk_scene_new.restype = _HANDLE
    lib.wk_scene_free.argtypes = [_HANDLE]
    lib.wk_scene_free.restype = None
    lib.wk_scene_bounds.argtypes = [_HANDLE, f4]
    lib.wk_scene_bounds.restype = None
    lib.wk_rays.argtypes = [_HANDLE, big, f8, f8, f8, _HANDLE, ctypes.c_uint32, ctypes.c_uint32, num, f8, i4, i4, f4, i4, u1]
    lib.wk_rays.restype = None
    lib.wk_closest.argtypes = [_HANDLE, big, f8, f8, f4, ctypes.c_uint32, num, f8, i4, i4, f8, f8]
    lib.wk_closest.restype = None
    lib.wk_picture.argtypes = [_HANDLE, f8, f8, ctypes.c_double, num, num, ctypes.c_uint32, _HANDLE, flt, num, _HANDLE]
    lib.wk_picture.restype = None
    lib.wk_scene_holes.argtypes = [_HANDLE, num, num, num, u1]
    lib.wk_scene_holes.restype = None
    lib.wk_layers.argtypes = [_HANDLE, f8, f8, ctypes.c_double, num, num, ctypes.c_uint32, num, num, i4]
    lib.wk_layers.restype = None
    return lib


def _pointer(a):
    return None if a is None else a.ctypes.data


def mesh_block(corners, slots, count, normals=None, uvs=None, colours=None):
    """The memory block of a mesh: corners (T, 3, 3), slots (T,), the number of slots, corner data (T, 3, n) or None."""
    corners = np.ascontiguousarray(corners, np.float32)
    slots = np.ascontiguousarray(slots, np.uint16)
    if normals is not None:
        normals = np.ascontiguousarray(np.clip(np.round(normals * 127.0), -127, 127), np.int8)
    if uvs is not None:
        uvs = np.ascontiguousarray(uvs, np.float32)
    if colours is not None:
        colours = np.ascontiguousarray(np.clip(np.round(colours * 255.0), 0, 255), np.uint8)
    build = functools.partial(library().wk_mesh_build, corners, len(slots), slots, count, _pointer(normals), _pointer(uvs),
                              _pointer(colours))
    out = np.zeros(build(None), np.uint8)
    build(out.ctypes.data)
    return out


class Scene:
    """Placed meshes. All arrays go by item number.

    blocks: mesh blocks (or maps of them). mesh, mask: per item. transform: (N, 4, 3) position and the three scaled axes.
    slot_material: per mesh its slots' materials; materials: flags per material."""

    def __init__(self, blocks, mesh, mask, transform, slot_material, materials):
        self.blocks = blocks                                   # (kept alive)
        starts = np.cumsum([0] + [len(s) for s in slot_material])[:-1].astype(np.int32)
        mesh = np.ascontiguousarray(mesh, np.int32)
        flat = np.array([m for s in slot_material for m in s], np.int32)
        pointers = (ctypes.c_void_p * max(1, len(blocks)))(*[b.ctypes.data for b in blocks])
        mats = np.ascontiguousarray(materials, np.uint32)
        self.count = len(mesh)
        self.mask = np.ascontiguousarray(mask, np.uint32)
        self._handle = None
        self._handle = library().wk_scene_new(
            pointers, len(blocks), mesh, self.mask, np.ascontiguousarray(transform, np.float64),
            starts[mesh] if len(mesh) else mesh, len(mesh), flat, len(flat), mats, len(mats))

    def __del__(self):
        if getattr(self, "_handle", None):
            library().wk_scene_free(self._handle)
            self._handle = None

    @functools.cached_property
    def bounds(self):
        """(N, 2, 3) world box of every item."""
        out = np.zeros((self.count, 2, 3), np.float32)
        library().wk_scene_bounds(self._handle, out)
        return out

    def rays(self, origin, direction, far=np.inf, mask=1, opaque=False, any_hit=False, skip=None, threads=0, leave=None):
        """Nearest hits. direction: one for all, or one per ray; distances are in lengths of it (use unit vectors for cm).
        opaque: see through glass and water. leave: "backs": one-sided surfaces are not there from behind, as the engine draws
        them; "fronts": they are only there from behind. skip: the item each ray ignores (-1: none)."""
        origin = np.ascontiguousarray(np.atleast_2d(origin), np.float64)
        n = len(origin)
        direction = np.ascontiguousarray(np.broadcast_to(np.asarray(direction, np.float64), (n, 3)))
        far = np.ascontiguousarray(np.broadcast_to(np.asarray(far, np.float64), (n,)))
        if skip is not None:
            skip = np.ascontiguousarray(np.broadcast_to(np.asarray(skip, np.int32), (n,)))
        r = SimpleNamespace(distance=np.empty(n), item=np.empty(n, np.int32), tri=np.empty(n, np.int32),
                            normal=np.empty((n, 3), np.float32), slot=np.empty(n, np.int32), back=np.empty(n, np.uint8))
        how = opaque | any_hit << 1 | {None: 0, "backs": 4, "fronts": 8}[leave]
        library().wk_rays(self._handle, n, origin, direction, far, _pointer(skip), mask, how, threads,
                          r.distance, r.item, r.tri, r.normal, r.slot, r.back)
        r.hit = r.item >= 0
        r.point = origin + direction * np.where(r.hit, r.distance, np.nan)[:, None]
        r.back = r.back.astype(bool)
        return r

    def closest(self, a, b=None, reach=100.0, mask=1, threads=0):
        """The surface nearest to points a, or to segments a-b, within reach cm."""
        a = np.ascontiguousarray(np.atleast_2d(a), np.float64)
        b = a if b is None else np.ascontiguousarray(np.atleast_2d(b), np.float64)
        n = len(a)
        reach = np.ascontiguousarray(np.broadcast_to(np.asarray(reach, np.float32), (n,)))
        r = SimpleNamespace(distance=np.empty(n), item=np.empty(n, np.int32), tri=np.empty(n, np.int32),
                            on_segment=np.empty((n, 3)), point=np.empty((n, 3)))
        library().wk_closest(self._handle, n, a, b, reach, mask, threads, r.distance, r.item, r.tri, r.on_segment, r.point)
        r.hit = r.item >= 0
        return r

    def holes(self, material, leaf):
        """From now on rays pass through a cut-out material (number) where leaf (H, W) is False."""
        leaf = np.ascontiguousarray(leaf, np.uint8)
        library().wk_scene_holes(self._handle, material, leaf.shape[1], leaf.shape[0], leaf)

    def layers(self, eye, axes, fov, size, mask=1, most=200, threads=0):
        """(H, W) cut-out surfaces that are asked for their texture in each pixel, up to the first that is there (holes())."""
        w, h = size
        out = np.empty((h, w), np.int32)
        library().wk_layers(self._handle, np.ascontiguousarray(eye, np.float64), np.ascontiguousarray(axes, np.float64),
                            float(np.tan(np.radians(fov) / 2)), w, h, mask, most, threads, out)
        return out

    def picture(self, eye, axes, fov, size, mask=1, sun=None, fight=0.05, threads=0):
        """(H, W) PIXEL records seen from eye. axes: forward, right, up; fov: horizontal degrees; size: (W, H)."""
        w, h = size
        out = np.empty((h, w), PIXEL)
        sun = None if sun is None else np.ascontiguousarray(sun, np.float64)
        library().wk_picture(self._handle, np.ascontiguousarray(eye, np.float64), np.ascontiguousarray(axes, np.float64),
                             float(np.tan(np.radians(fov) / 2)), w, h, mask, _pointer(sun), fight, threads, out.ctypes.data)
        return out
