"""Read the reference pose and the takes of one skeleton group back from the exported FBX files and write them for
playback.cpp (UE component space: X the character's left, Y forward, Z up, cm). Only numpy is needed: Blender's importer
gives the same poses (blender.py; test_animation_playback.py compares the two) but takes twenty seconds for a group, and
the machines that check every push have no Blender.

    python takes.py <group> <mesh> <out.bin>          e.g. VroidC SK_Anime_StudentM1 takes.bin

The file is a text head - the number of bones, a line "name parent" for each, a line "take fps frames" for each take and
an empty line - and then little-endian float32: x y z w of the rotation and x y z of the place of every bone relative to
its parent, first in the reference pose, then frame by frame of the takes.
"""
import struct
import sys
import zlib
from pathlib import Path

import numpy as np

ANIME = Path(__file__).resolve().parents[3] / "DuelAcademyIsland" / "SourceAssets" / "Meshes" / "Characters" / "Anime"
STATES = ("Idle", "Walk", "Run", "Sprint", "Jump", "Fall", "Land", "Swim", "Tread", "Talk", "Duel", "Wave", "Yes", "No", "Clap", "Interact",
          "Fidget1", "Fidget2", "Sit", "Ride")
SECOND = 46186158000                                      # FBX counts time in these
FRAMERATES = {2: 100, 3: 60, 4: 50, 5: 48, 6: 30, 10: 25, 11: 24, 14: None}      # TimeMode; None: see CustomFrameRate
SCALAR = {ord(t): struct.Struct("<" + f) for t, f in (("Y", "h"), ("C", "b"), ("I", "i"), ("F", "f"), ("D", "d"), ("L", "q"))}
ARRAY = {ord("f"): "<f4", ord("d"): "<f8", ord("l"): "<i8", ord("i"): "<i4"}
# what a transform may also consist of in FBX; the pipeline's exporter writes none of it, and guessing would hide it
UNSUPPORTED = (b"RotationOffset", b"RotationPivot", b"ScalingOffset", b"ScalingPivot", b"PreRotation", b"PostRotation",
               b"RotationActive", b"RotationOrder", b"GeometricTranslation", b"GeometricRotation", b"GeometricScaling")


class Fbx:
    """A binary FBX file whose nodes are only unpacked where they are asked for: most of a character is its geometry."""

    def __init__(self, path):
        self.data = data = path.read_bytes()
        if data[:20] != b"Kaydara FBX Binary  " or struct.unpack_from("<I", data, 23)[0] >= 7500:
            raise ValueError("%s: not a binary FBX file of version 7.4" % path)
        self.path = path
        self.top = {name: node for name, *node in self.nodes(27, len(data))}

    def nodes(self, at, end, head=struct.Struct("<IIIB").unpack_from):
        """(name, offset of its properties, how many, offset of its children, end) of the nodes in a range."""
        data = self.data
        while at + 13 <= end:
            stop, count, size, length = head(data, at)
            if not stop:
                return
            start = at + 13 + length
            yield data[at + 13:start], start, count, start + size, stop
            at = stop

    def children(self, node):
        return self.nodes(node[2], node[3])

    def values(self, node):
        """The properties of a node."""
        data, at, out = self.data, node[0], []
        for _ in range(node[1]):
            kind = data[at]
            at += 1
            if kind in SCALAR:
                out.append(SCALAR[kind].unpack_from(data, at)[0])
                at += SCALAR[kind].size
            elif kind == 83 or kind == 82:                                        # S, R
                size = int.from_bytes(data[at:at + 4], "little")
                out.append(data[at + 4:at + 4 + size])
                at += 4 + size
            else:
                count, packed, size = struct.unpack_from("<III", data, at)
                at += 12
                raw = zlib.decompress(data[at:at + size]) if packed else data[at:at + size]
                out.append(np.frombuffer(raw, ARRAY[kind], count))
                at += size
        return out

    def child(self, node, name):
        """The first property of the named child, or None."""
        return next((self.values(k)[0] for n, *k in self.children(node) if n == name), None)

    def properties(self, node):
        """{name: its values} of a node's Properties70."""
        table = next((k for n, *k in self.children(node) if n == b"Properties70"), None)
        rows = (self.values(k) for _, *k in self.children(table)) if table else ()
        return {row[0]: row[4:] for row in rows}


def turns(degrees):
    """Rotation matrices of XYZ Euler angles (X is applied first)."""
    a = np.radians(degrees)
    (cx, cy, cz), (sx, sy, sz) = np.moveaxis(np.cos(a), -1, 0), np.moveaxis(np.sin(a), -1, 0)
    return np.stack([cy * cz, sx * sy * cz - cx * sz, cx * sy * cz + sx * sz,
                     cy * sz, sx * sy * sz + cx * cz, cx * sy * sz - sx * cz,
                     -sy, sx * cy, cx * cy], -1).reshape(*a.shape[:-1], 3, 3)


def quaternions(m):
    """x y z w (w not negative) of rotation matrices whose axes may still have a length."""
    m = m / np.linalg.norm(m, axis=-2, keepdims=True)
    d = m[..., 0, 0], m[..., 1, 1], m[..., 2, 2]
    # all four ways to take it apart; the one with the largest divisor loses nothing
    own = np.stack([1 + d[0] - d[1] - d[2], 1 - d[0] + d[1] - d[2], 1 - d[0] - d[1] + d[2], 1 + d[0] + d[1] + d[2]], -1)
    yx, zx, zy = m[..., 1, 0], m[..., 2, 0], m[..., 2, 1]
    xy, xz, yz = m[..., 0, 1], m[..., 0, 2], m[..., 1, 2]
    rows = np.stack([own[..., 0], yx + xy, xz + zx, zy - yz, yx + xy, own[..., 1], zy + yz, xz - zx,
                     xz + zx, zy + yz, own[..., 2], yx - xy, zy - yz, xz - zx, yx - xy, own[..., 3]], -1).reshape(*own.shape, 4)
    q = np.take_along_axis(rows, own.argmax(-1)[..., None, None], -2)[..., 0, :]
    q = q / np.linalg.norm(q, axis=-1, keepdims=True)
    return np.where(q[..., 3:] < 0, -q, q)


def rotations(q):
    """The matrices of unit quaternions."""
    x, y, z, w = np.moveaxis(q, -1, 0)
    return np.stack([1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w),
                     2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w),
                     2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)], -1).reshape(*x.shape, 3, 3)


def placed(rotation, place):
    m = np.zeros((*rotation.shape[:-2], 4, 4))
    m[..., :3, :3], m[..., :3, 3], m[..., 3, 3] = rotation, place, 1
    return m


class Skeleton:
    """The bones of a file in the order of its hierarchy, parents first, and what else the file says about them."""

    def __init__(self, path):
        self.fbx = fbx = Fbx(path)
        self.objects, self.kinds = {}, {}
        for kind, *node in fbx.children(fbx.top[b"Objects"]):
            uid = SCALAR[76].unpack_from(fbx.data, node[0] + 1)[0]              # (the first property, an int64)
            self.objects[uid] = node
            self.kinds.setdefault(kind, []).append(uid)
        self.links = {}                                                            # parent -> [(child, property)]
        for _, *node in fbx.children(fbx.top[b"Connections"]):
            _, child, parent, *prop = fbx.values(node)
            self.links.setdefault(parent, []).append((child, prop[0] if prop else None))
        settings = fbx.properties(fbx.top[b"GlobalSettings"])
        axes = [settings[k + s][0] for k in (b"UpAxis", b"FrontAxis", b"CoordAxis") for s in (b"", b"Sign")]
        if axes != [1, 1, 2, 1, 0, 1] or settings[b"UnitScaleFactor"][0] != 100:
            raise ValueError("%s: not Y up, Z forward and in metres" % path)
        rate = FRAMERATES[settings[b"TimeMode"][0]]
        self.fps = settings[b"CustomFrameRate"][0] if rate is None else rate
        models = set(self.kinds[b"Model"])
        kind = {uid: fbx.values(self.objects[uid])[1:3] for uid in models}
        self.names, self.uids, self.parents = [], [], []

        def walk(uid, parent):
            if kind[uid][1] != b"LimbNode":
                return
            self.names.append(kind[uid][0].split(b"\0")[0].decode("utf-8"))
            self.uids.append(uid)
            self.parents.append(parent)
            me = len(self.uids) - 1
            for child, _ in self.links.get(uid, ()):
                if child in models:
                    walk(child, me)
        roots = [uid for uid, _ in self.links[0] if uid in models and kind[uid][1] == b"Null"]
        if len(roots) != 1:
            raise ValueError("%s: %d armatures" % (path, len(roots)))
        for child, _ in self.links[roots[0]]:
            if child in models:
                walk(child, -1)
        # the armature stands in the world after the turn from Y up to Z up
        place, turn, size = self.transform(roots[0])
        self.root = np.array([[1.0, 0, 0, 0], [0, 0, -1, 0], [0, 1, 0, 0], [0, 0, 0, 1]]) @ placed(turns(turn) * size, place)

    def transform(self, uid):
        """Lcl Translation, Lcl Rotation, Lcl Scaling."""
        found = self.fbx.properties(self.objects[uid])
        if any(name in found for name in UNSUPPORTED):
            raise ValueError("%s: a transform with pivots or offsets" % self.fbx.path)
        return [np.array(found.get(b"Lcl " + name, [default] * 3), float)
                for name, default in ((b"Translation", 0), (b"Rotation", 0), (b"Scaling", 1))]

    def bind_pose(self):
        """The world matrix of every bone where the skin is bound to it (without its scale)."""
        fbx, bind = self.fbx, {}
        for uid in self.kinds.get(b"Pose", ()):
            for name, *node in fbx.children(self.objects[uid]):
                if name == b"PoseNode":
                    bind[fbx.child(node, b"Node")] = fbx.child(node, b"Matrix")
        deformers = set(self.kinds.get(b"Deformer", ()))
        for bone in self.uids:
            for uid, _ in self.links.get(bone, ()):
                if uid in deformers and (link := fbx.child(self.objects[uid], b"TransformLink")) is not None:
                    bind[bone] = link
        world = np.array([bind[uid] for uid in self.uids]).reshape(-1, 4, 4).transpose(0, 2, 1)
        return np.array([[1.0, 0, 0, 0], [0, 0, -1, 0], [0, 1, 0, 0], [0, 0, 0, 1]]) @ world

    def play(self):
        """The world matrices of every bone, (bones, frames, 4, 4), at the frames from the first key to the last."""
        fbx = self.fbx
        curves = set(self.kinds[b"AnimationCurve"])
        nodes = set(self.kinds[b"AnimationCurveNode"])
        axis = {b"d|X": 0, b"d|Y": 1, b"d|Z": 2}
        slot = {b"Lcl Translation": 0, b"Lcl Rotation": 1, b"Lcl Scaling": 2}
        known, keys = {}, []
        for uid in self.uids:
            mine = {}
            for node, prop in self.links.get(uid, ()):
                if node in nodes and prop in slot:
                    for curve, channel in self.links.get(node, ()):
                        if curve in curves:
                            times = values = None
                            for name, *part in fbx.children(self.objects[curve]):
                                if name == b"KeyTime":
                                    times = fbx.values(part)[0]
                                elif name == b"KeyValueFloat":
                                    values = fbx.values(part)[0]
                            times = known.setdefault(times.tobytes(), times)      # (most share a handful of key times)
                            mine.setdefault((slot[prop], axis[channel]), (times, values))
            keys.append(mine)
        ends = [(times[0], times[-1]) for times in known.values()]
        per_frame = SECOND / self.fps
        first, last = (round(edge / per_frame) for edge in (min(a for a, _ in ends), max(b for _, b in ends)))
        frames = np.arange(first, last + 1) * per_frame
        world = np.empty((len(self.uids), len(frames), 4, 4))
        groups = {}                                                               # bones keyed at the same times
        for bone, mine in enumerate(keys):
            when = {id(times): times for times, _ in mine.values()}
            times = next(iter(when.values()), frames[:1]) if len(when) < 2 else np.unique(np.concatenate(list(when.values())))
            times = known.setdefault(times.tobytes(), times)
            groups.setdefault(id(times), (times, []))[1].append(bone)
        local = np.empty_like(world)
        for times, bones in groups.values():
            pose = np.empty((3, len(bones), len(times), 3))
            for i, bone in enumerate(bones):
                pose[:, i] = np.array(self.transform(self.uids[bone]))[:, None]
                for (what, channel), (at, values) in keys[bone].items():
                    if at is not times:
                        values = np.interp(times, at, values, left=pose[what, i, 0, channel])
                    pose[what, i, :, channel] = values
            place, turn, size = pose
            turn = turns(turn)
            if len(times) != len(frames) or np.abs(times - frames).max() > 1:
                # Between its keys a bone moves the way the importers let it: place, quaternion and scale each in a
                # straight line, the quaternion on the nearer side of the one before.
                turn = quaternions(turn)
                flips = np.cumsum((turn[:, 1:] * turn[:, :-1]).sum(-1) < 0, axis=1) % 2 == 1
                turn[:, 1:][flips] *= -1
                after = np.clip(np.searchsorted(times, frames - 1), 1, len(times) - 1) if len(times) > 1 else np.zeros(len(frames), int)
                before = np.maximum(after - 1, 0)
                share = np.clip((frames - times[before]) / np.maximum(times[after] - times[before], 1), 0, 1)[:, None]
                place, turn, size = (v[:, before] + (v[:, after] - v[:, before]) * share for v in (place, turn, size))
                turn = rotations(turn / np.linalg.norm(turn, axis=-1, keepdims=True))
            local[bones] = placed(turn * size[..., None, :], place)
        for bone, parent in enumerate(self.parents):
            np.matmul(world[parent] if parent >= 0 else self.root, local[bone], out=world[bone])
        return world


def locals_of(world, parents):
    """float32 x y z w, x y z of every bone relative to its parent (the first axis: bones), without any scale."""
    q, t = quaternions(world[..., :3, :3]), world[..., :3, 3]
    child = np.flatnonzero(np.array(parents) >= 0)
    up = np.array(parents)[child]
    own, place = q.copy(), t.copy()
    (x, y, z), w, (a, b, c), d = np.moveaxis(-q[up, ..., :3], -1, 0), q[up, ..., 3], np.moveaxis(q[child, ..., :3], -1, 0), q[child, ..., 3]
    turn = np.stack([w * a + x * d + y * c - z * b, w * b - x * c + y * d + z * a, w * c + x * b - y * a + z * d,
                     w * d - x * a - y * b - z * c], -1)
    own[child] = np.where(turn[..., 3:] < 0, -turn, turn)
    place[child] = ((t[child] - t[up])[..., None, :] @ rotations(q[up]))[..., 0, :]
    # mirrored from Blender's right-handed space (Y back) into UE's
    return np.concatenate([own * (-1, 1, -1, 1), place * (100, -100, 100)], -1).astype("<f4")


def main(group, mesh, out, states=STATES):
    body = Skeleton(ANIME / (mesh + ".fbx"))
    rest = body.bind_pose()
    head = ["%d" % len(body.names)] + ["%s %d" % bone for bone in zip(body.names, body.parents)]
    poses = [locals_of(rest, body.parents)]
    for state in states:
        take = Skeleton(ANIME / ("A_Anime_%s_%s.fbx" % (group, state)))
        played = take.play()
        head.append("%s %g %d" % (state, take.fps, played.shape[1]))
        index = {name: i for i, name in enumerate(take.names)}
        missing = [name for name in body.names if name not in index]
        if missing:                                         # (a bone the take does not have keeps its reference pose)
            world = np.empty((len(body.names), *played.shape[1:]))
            for i, (name, parent) in enumerate(zip(body.names, body.parents)):
                own = np.linalg.inv(rest[parent]) @ rest[i] if parent >= 0 else rest[i]
                world[i] = played[index[name]] if name in index else world[parent] @ own if parent >= 0 else own
            played = world
        elif body.names != take.names:
            played = played[[index[name] for name in body.names]]
        poses.append(locals_of(played, body.parents).swapaxes(0, 1))
    with open(out, "wb") as f:
        f.write(("\n".join(head) + "\n\n").encode("utf-8"))
        for pose in poses:
            f.write(pose.tobytes())


if __name__ == "__main__":
    main(*sys.argv[-3:])
