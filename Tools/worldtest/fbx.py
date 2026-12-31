"""Everything of an exported mesh that can be seen or walked into: positions, normals, texture coordinates, vertex colours,
material slots and collision hulls, read straight from the binary FBX (standard library + numpy).

Tools/world/fbx_lite.py reads the bare triangles for the reachability audit. This reader keeps what the importer keeps and
leaves the data in the space Unreal has it in after the import: centimetres, x east, y south, z up. The exporter
(dai.blend.export_fbx) stores metres with y north, so y is negated; that mirrors the mesh, and the corners of every triangle
are reversed to keep `cross(b - a, c - a)` pointing out of the surface.
"""

from __future__ import annotations

import struct
import zlib
from dataclasses import dataclass, field

import numpy as np

MAGIC = b"Kaydara FBX Binary  \x00"
_SCALAR = {"Y": "<h", "C": "<b", "I": "<i", "F": "<f", "D": "<d", "L": "<q"}
_ARRAY = {"f": "<f4", "d": "<f8", "l": "<i8", "i": "<i4", "b": "i1"}


class FbxError(ValueError):
    pass


@dataclass
class Part:
    """One mesh object of a file. Corner data (normals, uvs, colours) is per triangle corner: corner 3 * t + k is tris[t, k]."""
    name: str
    verts: np.ndarray                       # (V, 3) float32, Unreal cm
    tris: np.ndarray                        # (T, 3) int32
    normals: np.ndarray                     # (T, 3, 3) float32, or (0, 3, 3)
    uvs: np.ndarray                         # (T, 3, 2) float32 of the first UV set, or (0, 3, 2)
    colours: np.ndarray                     # (T, 3, 4) float32, or (0, 3, 4)
    slot: np.ndarray                        # (T,) int32 into slots
    slots: list = field(default_factory=list)   # material names in slot order
    uv_sets: int = 0

    @property
    def hull(self):
        return self.name.startswith("UCX_")


class _File:
    """Walks the node tree by its offsets, so that nothing is unpacked before it is asked for."""

    def __init__(self, data):
        if data[:len(MAGIC)] != MAGIC:
            raise FbxError("not a binary FBX file")
        self.data = data
        self.head = struct.Struct("<QQQ" if struct.unpack_from("<I", data, 23)[0] >= 7500 else "<III")

    def node(self, off):
        """(name, properties offset, number of properties, children offset, end), or None at the end of a list."""
        end, count, length = self.head.unpack_from(self.data, off)
        if end == 0:
            return None
        if end > len(self.data) or end <= off:
            raise FbxError("the file ends in the middle of a node")
        off += self.head.size
        n = self.data[off]
        return self.data[off + 1:off + 1 + n], off + 1 + n, count, off + 1 + n + length, end

    def children(self, off, end):
        while off < end:
            node = self.node(off)
            if node is None:
                return
            yield node
            off = node[4]

    def props(self, node):
        data, p, out = self.data, node[1], []
        for _ in range(node[2]):
            t = chr(data[p])
            p += 1
            if t in _SCALAR:
                out.append(struct.unpack_from(_SCALAR[t], data, p)[0])
                p += struct.calcsize(_SCALAR[t])
            elif t in _ARRAY:
                count, packed, size = struct.unpack_from("<III", data, p)
                p += 12
                raw = zlib.decompress(data[p:p + size]) if packed else data[p:p + size]
                p += size
                out.append(np.frombuffer(raw, _ARRAY[t], count))
            elif t in "SR":
                n = struct.unpack_from("<I", data, p)[0]
                out.append(data[p + 4:p + 4 + n])
                p += 4 + n
            else:
                raise FbxError(f"unknown FBX property type {t!r}")
        return out


def _text(raw):
    return raw.split(b"\x00")[0].decode("utf-8", "replace")


def _corners(index):
    """(polygon of each triangle, corner numbers (T, 3)) of the fan triangulation of a PolygonVertexIndex."""
    ends = np.flatnonzero(index < 0)
    starts = np.concatenate(([0], ends[:-1] + 1)) if len(ends) else ends
    fans = np.maximum(ends - starts - 1, 0)
    poly = np.repeat(np.arange(len(ends)), fans)
    k = np.arange(len(poly)) - np.repeat(np.cumsum(fans) - fans, fans) + 1
    first = starts[poly]
    return poly, np.stack([first, first + k, first + k + 1], 1)


def _layer(f, node, values, indices, width, corners, poly, index):
    """A layer element as (T, 3, width) float32, whatever way it is mapped."""
    mapping = ref = data = at = None
    for kid in f.children(node[3], node[4]):
        if kid[0] == b"MappingInformationType":
            mapping = f.props(kid)[0]
        elif kid[0] == b"ReferenceInformationType":
            ref = f.props(kid)[0]
        elif kid[0] == values:
            data = f.props(kid)[0]
        elif kid[0] == indices:
            at = f.props(kid)[0]
    if data is None:
        return None
    data = data.reshape(-1, width)
    if mapping == b"ByPolygonVertex":
        pick = corners
    elif mapping in (b"ByVertice", b"ByVertex"):
        pick = index[corners]
    elif mapping == b"ByPolygon":
        pick = np.repeat(poly[:, None], 3, 1)
    elif mapping == b"AllSame":
        pick = np.zeros_like(corners)
    else:
        raise FbxError(f"unknown mapping {mapping!r}")
    if ref in (b"IndexToDirect", b"Index") and at is not None:
        pick = at[pick]
    return data[pick].astype(np.float32)


def read(path):
    """The mesh objects of an FBX file, UCX_ hulls included, in file order."""
    with open(path, "rb") as fp:
        data = fp.read()
    try:
        return _read(_File(data), path)
    except (struct.error, zlib.error, IndexError, ValueError) as e:
        raise e if isinstance(e, FbxError) and str(path) in str(e) else FbxError(f"{path}: damaged file ({e})") from e


def _read(f, path):
    geometries, models, materials, links = [], {}, {}, None
    for top in f.children(27, len(f.data) - f.head.size):
        if top[0] == b"Objects":
            for node in f.children(top[3], top[4]):
                if node[0] == b"Geometry":
                    geometries.append(node)
                elif node[0] == b"Model":
                    models[f.props(node)[0]] = node
                elif node[0] == b"Material":
                    uid, name = f.props(node)[:2]
                    materials[uid] = _text(name)
        elif top[0] == b"Connections":
            links = [f.props(c)[1:3] for c in f.children(top[3], top[4]) if c[0] == b"C"]
    if links is None:
        raise FbxError("the list of connections is missing")
    slots = {}
    owner = {}
    for child, parent in links:
        if parent in models:
            if child in materials:
                slots.setdefault(parent, []).append(materials[child])
            else:
                owner[child] = parent
    for uid, node in models.items():
        for block in f.children(node[3], node[4]):
            for p in f.children(block[3], block[4]) if block[0] == b"Properties70" else ():
                v = f.props(p)
                if v[0] in (b"Lcl Translation", b"Lcl Scaling") and any(
                        abs(x - (v[0] == b"Lcl Scaling")) > 1e-6 for x in v[4:7]):
                    raise FbxError(f"{path}: {_text(f.props(node)[1])} has {_text(v[0])} {v[4:7]}; expected identity")
    parts = []
    for g in geometries:
        uid = f.props(g)[0]
        kids = list(f.children(g[3], g[4]))
        find = {k[0]: k for k in reversed(kids)}                # (the first of each kind: layer 0)
        if b"Vertices" not in find or b"PolygonVertexIndex" not in find:
            continue
        verts = f.props(find[b"Vertices"])[0].reshape(-1, 3)
        index = f.props(find[b"PolygonVertexIndex"])[0]
        poly, corners = _corners(index)
        corners = corners[:, ::-1]                              # y is mirrored: reversed corners face out again
        index = np.where(index < 0, ~index, index)
        empty = np.zeros((0, 3, 1), np.float32)

        def layer(kind, values, indices, width):
            if kind not in find:
                return np.zeros((0, 3, width), np.float32)
            got = _layer(f, find[kind], values, indices, width, corners, poly, index)
            return empty.reshape(0, 3, 1).repeat(width, 2) if got is None else got
        normals = layer(b"LayerElementNormal", b"Normals", b"NormalsIndex", 3)
        normals[..., 1] *= -1.0
        slot = np.zeros(len(poly), np.int32)
        if b"LayerElementMaterial" in find:
            for kid in f.children(find[b"LayerElementMaterial"][3], find[b"LayerElementMaterial"][4]):
                if kid[0] == b"Materials":
                    m = f.props(kid)[0]
                    slot = (m[poly] if len(m) > 1 else np.repeat(m[:1], len(poly))).astype(np.int32)
        model = owner.get(uid)
        parts.append(Part(
            name=_text(f.props(models[model])[1]) if model in models else _text(f.props(g)[1]),
            verts=(verts * (100.0, -100.0, 100.0)).astype(np.float32),
            tris=index[corners].astype(np.int32).reshape(-1, 3),
            normals=normals, uvs=layer(b"LayerElementUV", b"UV", b"UVIndex", 2),
            colours=layer(b"LayerElementColor", b"Colors", b"ColorIndex", 4),
            slot=slot, slots=slots.get(model, []), uv_sets=sum(k[0] == b"LayerElementUV" for k in kids)))
    return parts
