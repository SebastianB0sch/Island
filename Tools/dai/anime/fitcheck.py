"""
Cloth fit audit for the anime cast (Blender).

Tailored clothes are only as good as they look in motion: skinning moves every layer with its own bone
weights, so a shirt that clears the jacket in the rest pose can still poke through it at the elbow of a run,
or a thigh can push out of a skirt in a stride. This audit skins the finished mesh into real frames of the
cast's takes and measures, per character and per pose:

  poke     vertices of an inner layer (skin < trousers / gloves < shirt / skirt / boots < jacket / collar <
           capelet) that end up *outside* a layer above them: the nearest point of the outer garment is
           within 3 cm and the inner vertex sits above that surface (along its normal, not past its edge)
  depth    how far the worst one sticks out (mm)
  open     open edges that are not part of a garment's intended hem / cuff / neckline / opening loop
           (holes in the cloth)

    python Tools/fit_check.py [ids...] [--poses Idle,Walk,Run,Duel,Sit,Talk,...] [--json out.json]

fit_report() returns the numbers; the CLI prints a table and exits 1 when a character is over budget.
"""

import re

import bpy
import numpy as np
from mathutils import Matrix
from mathutils.bvhtree import BVHTree

# inner -> outer layer of every garment material (M_Anime_<Key>_<Garment>[_JacketTint])
# (the wardrobe's outfits share one slot, Cloth, tinted jackets included: skin through them is measured, one of their own
# layers through another is not)
LAYER = {"skin": 0, "ink": 0, "Cloth": 1, "Pants": 1, "Gloves": 1, "Shirt": 2, "Skirt": 2, "Boots": 2, "Jacket": 3, "Collar": 3,
         "Capelet": 4}
GARMENTS = ("Cloth", "Pants", "Gloves", "Shirt", "Skirt", "Boots", "Jacket", "Collar", "Capelet")
BARE = ("skin", "ink")          # no garments: the skin, and the ink line drawn round it (a copy of it, inflated)
STIFF = ("Capelet", "Collar")   # stiff pieces: fit relaxation tucks what is under them instead of pushing them
STIFF_GIVE = 0.004               # ...and moves a stiff piece itself at most this far
REACH = 0.03         # an outer surface further away than this does not cover the vertex
INK_REACH = 0.005    # the ink line lies at most this far from the skin it is drawn round
EPS = 0.0015         # tolerance above the outer surface (shading / outline thickness)
COS_ABOVE = 0.55     # the offset must point along the outer surface's normal (not past its edge)

# frames (fraction of the take) that load a garment the most
POSES = {
    "Idle": (0.0, 0.5),
    "Walk": (0.0, 0.25, 0.5, 0.75),
    "Run": (0.0, 0.2, 0.4, 0.6, 0.8),
    "Sprint": (0.0, 0.2, 0.4, 0.6, 0.8),
    "Duel": (0.0, 0.5),
    "Sit": (0.5,),
    "Talk": (0.10, 0.37, 0.62, 0.80),
    "Wave": (0.35,),
    "Clap": (0.31,),
    "Fidget1": (0.5,),
}

FOLD_DOT = -0.3      # a triangle whose normal points against its neighbours' (cloth folded through itself)
TEAR_RATIO = 2.5     # an edge stretched beyond this many times its rest length (cloth torn open) ...
TEAR_MIN = 0.01      # ... and by more than this (m): sub-millimetre cut edges stretch without anything showing
MIN_AREA = 4e-6      # triangles smaller than ~2 x 2 mm are ignored by the fold check

# budgets: poking vertices allowed per pose (a few at grazing seams are invisible) and depth in mm
BUDGET_COUNT = 12
BUDGET_DEPTH = 4.0


def _layer_of(mat_name):
    from .cel import classify
    if mat_name.startswith("M_Anime_Outline"):
        return "ink" if mat_name.endswith("Skin") else None
    base = re.sub(r"_JacketTint$", "", mat_name)
    for g in GARMENTS:
        if base.endswith("_" + g):
            return g
    if base != mat_name:
        return "Cloth"
    if classify(mat_name) in ("skin", "face"):
        return "skin"
    return None


def _groups(obj):
    """{layer name: face indices} of the final cast mesh (outline hull and hair excluded)."""
    out = {}
    me = obj.data
    names = [m.name if m else "" for m in me.materials]
    for p in me.polygons:
        g = _layer_of(names[p.material_index]) if p.material_index < len(names) else None
        if g:
            out.setdefault(g, []).append(p.index)
    return out


def _evaluated(obj):
    dg = bpy.context.evaluated_depsgraph_get()
    ev = obj.evaluated_get(dg)
    me = ev.to_mesh()
    co = np.empty(len(me.vertices) * 3)
    me.vertices.foreach_get("co", co)
    nrm = np.empty(len(me.vertices) * 3)
    me.vertices.foreach_get("normal", nrm)
    ev.to_mesh_clear()
    mw = np.array(obj.matrix_world)
    co = co.reshape(-1, 3) @ mw[:3, :3].T + mw[:3, 3]
    return co, nrm.reshape(-1, 3) @ mw[:3, :3].T


def _tris(faces):
    out = []
    for f in faces:
        for k in range(1, len(f) - 1):
            out.append((f[0], f[k], f[k + 1]))
    return np.array(out, np.int64)


def _bvh(co, faces):
    tris = _tris(faces)
    return BVHTree.FromPolygons([tuple(c) for c in co], [tuple(t) for t in tris], all_triangles=True), tris


def _intended_open(obj, groups, covered=None):
    """Count open edges per garment that are not on one of its long boundary loops (hem, cuff, neckline,
    opening): short isolated open runs are holes - unless an outer garment lies over them at rest (the edge of
    a hidden-surface cut-out under a jacket is not visible). Welded by position (UV seams split the vertices)."""
    me = obj.data
    co = np.array([v.co[:] for v in me.vertices])
    key = np.round(co / 1e-5).astype(np.int64)
    _, inv = np.unique(key, axis=0, return_inverse=True)
    inv = inv.ravel()
    hidden = set()
    for vs in (covered or {}).values():
        hidden.update(int(inv[v]) for v in vs)
    holes = {}
    for g, faces in groups.items():
        if g == "Cloth":                     # one slot for every part, down to buttons: all of them have edges
            continue
        if g in BARE + ("Gloves",):          # fingerless gloves have their thumb openings
            continue
        count = {}
        for fi in faces:
            vs = [inv[v] for v in me.polygons[fi].vertices]
            for a, b in zip(vs, vs[1:] + vs[:1]):
                if a != b:
                    e = (min(a, b), max(a, b))
                    count[e] = count.get(e, 0) + 1
        open_e = [e for e, c in count.items() if c == 1]
        # connected runs of open edges
        adj = {}
        for a, b in open_e:
            adj.setdefault(a, []).append(b)
            adj.setdefault(b, []).append(a)
        seen, small = set(), 0
        for start in adj:
            if start in seen:
                continue
            stack, run = [start], []
            seen.add(start)
            while stack:
                v = stack.pop()
                run.append(v)
                for w in adj[v]:
                    if w not in seen:
                        seen.add(w)
                        stack.append(w)
            if len(run) < 12 and sum(1 for v in run if v in hidden) < 0.8 * len(run):
                small += len(run)            # a real hem / cuff / neckline loop has many vertices
        holes[g] = small
    return holes


DENSE_STEP = 2          # dense audit: every other frame of every take


def pose_frames(arm, take_names=None, log=print, dense=False):
    """[(pose, frame)] after baking the audited takes onto arm (actions kept on arm.animation_data)."""
    from . import build as B
    from . import takes as RT
    out = []
    for pose, fracs in POSES.items():
        if take_names and pose not in take_names:
            continue
        act = RT.pose_action(arm, f"fit_{pose}", B.AUTHORED[pose][0](arm))
        f0, f1 = (int(round(v)) for v in act.frame_range)
        if dense:
            frames = list(range(f0, f1 + 1, DENSE_STEP))       # the whole take, every DENSE_STEP-th frame
        else:
            frames = [int(round(f0 + (f1 - f0) * t)) for t in fracs]
        out.append((pose, act, frames))
    return out


def _lining(me):
    """Per face: does it only line the garment (wardrobe._mark_lining)?"""
    from .wardrobe import LINING
    out = np.zeros(len(me.polygons), bool)
    at = me.attributes.get(LINING)
    if at is not None:
        at.data.foreach_get("value", out)
    return out


def _between(tris):
    """Points inside the faces: ((n x 3) vertices, (n x 3) shares) of every edge's middle and every triangle's centre.
    A face can cut through the cloth while its corners are all under it."""
    e = np.unique(np.sort(np.concatenate([tris[:, [0, 1]], tris[:, [1, 2]], tris[:, [2, 0]]]), axis=1), axis=0)
    idx = np.concatenate([np.column_stack([e, e[:, 0]]), tris])
    return idx, np.concatenate([np.tile([0.5, 0.5, 0.0], (len(e), 1)), np.full((len(tris), 3), 1.0 / 3.0)])


def _at(co, idx, share):
    return np.einsum("ikj,ik->ij", co[idx], share)


def _anchor(tree, tris, co, pts, reach=REACH, held=None):
    """Rest-pose covering triangle of each point: (point index, triangle, barycentric) for the points that lie
    under an outer surface (within reach, below it along its normal, not past its edge). held: points that count as
    covered wherever they are now (they were before they were moved)."""
    near = [tree.find_nearest(q, reach) for q in pts]
    keep = np.array([i for i, hit in enumerate(near) if hit[0] is not None], np.int64)
    if not len(keep):
        return keep, np.zeros((0, 3), np.int64), np.zeros((0, 3))
    loc, nrm = (np.array([near[i][k] for i in keep], float) for k in (0, 1))
    hit = np.array([near[i][2] for i in keep], np.int64)
    d = pts[keep] - loc
    ln, h = np.linalg.norm(d, axis=1), np.einsum("ij,ij->i", d, nrm)
    away = (ln >= EPS) & ((h > EPS) | (np.abs(h) < COS_ABOVE * ln))
    if held is not None:
        away &= ~np.asarray(held, bool)[keep]
    keep, loc, tri_of = keep[~away], loc[~away], np.asarray(tris, np.int64)[hit[~away]].reshape(-1, 3)
    a, b, c = (co[tri_of[:, k]] for k in range(3))
    # least squares, as a sliver of a triangle has no unique answer
    uv = (np.linalg.pinv(np.stack([b - a, c - a], axis=2), rcond=3 * np.finfo(float).eps) @ (loc - a)[:, :, None])[:, :, 0]
    return keep, tri_of, np.column_stack([1 - uv[:, 0] - uv[:, 1], uv])


def _edge_tris(obj, faces, tris):
    """Per triangle: True when one of its edges is an open edge (hem, cuff, vent) of the garment (welded)."""
    me = obj.data
    co = np.array([v.co[:] for v in me.vertices])
    inv = np.unique(np.round(co / 1e-5).astype(np.int64), axis=0, return_inverse=True)[1].ravel()
    count = {}
    for f in faces:
        vs = [inv[v] for v in f]
        for a, b in zip(vs, vs[1:] + vs[:1]):
            if a != b:
                e = (min(a, b), max(a, b))
                count[e] = count.get(e, 0) + 1
    open_e = {e for e, c in count.items() if c == 1}
    out = np.zeros(len(tris), bool)
    for i, (a, b, c) in enumerate(tris):
        for x, y in ((a, b), (b, c), (c, a)):
            e = (min(inv[x], inv[y]), max(inv[x], inv[y]))
            if e in open_e:
                out[i] = True
                break
    return out


def _heights(co, pts_idx, tri_of, bary, slack=0.15):
    """Height of each anchored point above its (posed) covering triangle. A point that no longer projects onto
    that triangle (a vent or a hem swung away and uncovered it) is not poking through anything: -inf."""
    a, b, c = co[tri_of[:, 0]], co[tri_of[:, 1]], co[tri_of[:, 2]]
    p = a * bary[:, :1] + b * bary[:, 1:2] + c * bary[:, 2:3]
    n = np.cross(b - a, c - a)
    n /= np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-12)
    q = co[pts_idx]
    h = np.einsum("ij,ij->i", q - p, n)
    # barycentric coordinates of the projection onto the posed triangle
    proj = q - n * h[:, None]
    v0, v1, v2 = b - a, c - a, proj - a
    d00 = np.einsum("ij,ij->i", v0, v0)
    d01 = np.einsum("ij,ij->i", v0, v1)
    d11 = np.einsum("ij,ij->i", v1, v1)
    d20 = np.einsum("ij,ij->i", v2, v0)
    d21 = np.einsum("ij,ij->i", v2, v1)
    den = np.maximum(d00 * d11 - d01 * d01, 1e-18)
    wv = (d11 * d20 - d01 * d21) / den
    ww = (d00 * d21 - d01 * d20) / den
    wu = 1 - wv - ww
    slack = np.broadcast_to(np.asarray(slack, float), wu.shape)
    inside = (wu > -slack) & (wv > -slack) & (ww > -slack)
    return np.where(inside, h, -np.inf)


def audit(obj, arm, poses, log=print):
    """Fit numbers of one built cast mesh: {pose: {"poke": {pair: n}, "depth": mm, "float": n}}, holes.

    Coverage comes from the rest pose: every inner vertex that an outer garment lies over is anchored to the
    covering triangle (barycentric point). In each posed frame its height above that same triangle is
    measured: positive means it broke through the garment covering it. (Measuring against whatever outer
    surface happens to be nearest would count an arm resting on the torso as the shirt poking out.)"""
    from . import correctives
    from . import takes as RT
    me = obj.data
    groups = _groups(obj)
    faces_all = [tuple(p.vertices) for p in me.polygons]
    verts_of = {g: np.array(sorted({v for fi in f for v in me.polygons[fi].vertices})) for g, f in groups.items()}
    scene = bpy.context.scene
    outers = [g for g in groups if g not in BARE]
    RT._assign(arm, None)
    arm.data.pose_position = "REST"
    if me.shape_keys:
        for kb in me.shape_keys.key_blocks[1:]:
            kb.value = 0.0
    # skin and ink are measured between their vertices as well
    n_v, inside, share = len(me.vertices), np.zeros((0, 3), np.int64), np.zeros((0, 3))
    for g in BARE:
        if g in groups:
            i_, s_ = _between(_tris([faces_all[fi] for fi in groups[g]]))
            verts_of[g] = np.concatenate([verts_of[g], n_v + len(inside) + np.arange(len(i_))])
            inside, share = np.concatenate([inside, i_]), np.concatenate([share, s_])
    whole = lambda c: np.concatenate([c, _at(c, inside, share)])
    co = whole(_evaluated(obj)[0])
    arm.data.pose_position = "POSE"
    anchors = {}
    lining = _lining(me)
    for outer in outers:
        ofaces = [faces_all[fi] for fi in groups[outer] if not lining[fi]]
        if not ofaces:
            continue
        tree, tris = _bvh(co, ofaces)
        edge = _edge_tris(obj, ofaces, tris)
        tri_key = {tuple(t): e for t, e in zip(tris.tolist(), edge)}
        under = np.zeros(n_v, bool)                       # skin vertices this garment covers, and the ink drawn round them
        bare = verts_of.get("skin", np.zeros(0, np.int64))
        bare = bare[bare < n_v]
        if len(bare) and LAYER[outer] > LAYER["skin"]:
            under[bare[_anchor(tree, tris, co, co[bare])[0]]] = True
            if "ink" in verts_of:
                from scipy.spatial import cKDTree
                ink = verts_of["ink"][verts_of["ink"] < n_v]
                near, at = cKDTree(co[bare]).query(co[ink], distance_upper_bound=INK_REACH)
                hit = np.isfinite(near)
                under[ink[hit]] = under[bare[at[hit]]]
        under = np.concatenate([under, under[inside].all(axis=1)])
        for inner, iv in verts_of.items():
            if LAYER[outer] <= LAYER[inner] or not len(iv):
                continue
            # (what stands out of the cloth already at rest, between covered corners or as their ink, counts as covered)
            keep, tri_of, bary = _anchor(tree, tris, co, co[iv], held=under[iv] if inner in BARE else None)
            if len(keep):
                # at an open edge (vent, hem) a point that leaves the triangle is uncovered, not poking:
                # exact projection there, a little slack between neighbouring triangles elsewhere
                slack = np.array([0.0 if tri_key.get(tuple(t), False) else 0.15 for t in tri_of.tolist()])
                anchors[(inner, outer)] = (iv[keep], tri_of, bary, slack)
    side = _leg_side(obj)
    surfaces = {g: _Surface([faces_all[fi] for fi in groups[g]], co, side) for g in outers}
    rest_fold = {g: srf.check(co)[0] for g, srf in surfaces.items()}
    pairs, worst = {}, 0.0
    for (inner, outer), (idx, tri_of, bary, slack) in anchors.items():
        h = _heights(co, idx, tri_of, bary, slack)
        if (h > EPS).any():
            pairs[f"{inner}>{outer}"], worst = int((h > EPS).sum()), max(worst, float(h.max()) * 1000.0)
    result = {"Rest": dict(poke=pairs, depth=round(worst, 1), fold=sum(rest_fold.values()), tear=0)}
    for pose, act, frames in poses:
        RT._assign(arm, act)
        worst = 0.0
        pairs = {}
        fold = tear = 0
        for fr in frames:
            scene.frame_set(fr)
            correctives.apply(obj, arm)          # the thigh-driven corrective morphs, as Unreal drives them
            co = whole(_evaluated(obj)[0])
            for g, srf in surfaces.items():
                f_, t_ = srf.check(co)
                fold, tear = max(fold, f_ - rest_fold[g] if f_ > rest_fold[g] else 0), max(tear, t_)
            for (inner, outer), (idx, tri_of, bary, slack) in anchors.items():
                h = _heights(co, idx, tri_of, bary, slack)
                bad = h > EPS
                if bad.any():
                    k = f"{inner}>{outer}"
                    pairs[k] = max(pairs.get(k, 0), int(bad.sum()))
                    worst = max(worst, float(h[bad].max()) * 1000.0)
        result[pose] = dict(poke=pairs, depth=round(worst, 1), fold=fold, tear=tear)
    RT._assign(arm, None)
    covered = {}
    for (inner, _), (idx, _, _, _) in anchors.items():
        covered.setdefault(inner, set()).update(int(i) for i in idx if i < n_v)
    return result, _intended_open(obj, groups, covered)


def _leg_side(obj):
    """Per vertex: +1 / -1 when its strongest bone is a left / right leg bone, 0 otherwise."""
    names = {vg.index: vg.name for vg in obj.vertex_groups}
    out = np.zeros(len(obj.data.vertices), np.int8)
    for v in obj.data.vertices:
        if not v.groups:
            continue
        g = max(v.groups, key=lambda x: x.weight)
        n = names.get(g.group, "")
        if n.split("_")[0] in ("thigh", "calf", "foot", "ball") and n[-2:] in ("_l", "_r"):
            out[v.index] = 1 if n.endswith("_l") else -1
    return out


class _Surface:
    """Triangles and edge adjacency of one garment, for the fold / tear checks."""

    def __init__(self, faces, rest, side=None):
        self.tris = _tris(faces)
        self.side = side
        edge_tris = {}
        for ti, (a, b, c) in enumerate(self.tris):
            for x, y in ((a, b), (b, c), (c, a)):
                edge_tris.setdefault((min(x, y), max(x, y)), []).append(ti)
        a, b, c = rest[self.tris[:, 0]], rest[self.tris[:, 1]], rest[self.tris[:, 2]]
        area = 0.5 * np.linalg.norm(np.cross(b - a, c - a), axis=1)
        real = area > MIN_AREA                        # sliver triangles left by plane cuts flip on nothing
        pairs = [t for t in edge_tris.values() if len(t) == 2 and real[t[0]] and real[t[1]]]
        self.pairs = np.array(pairs, np.int64).reshape(-1, 2)
        self.edges = np.array(list(edge_tris), np.int64).reshape(-1, 2)
        self.rest_len = np.linalg.norm(rest[self.edges[:, 0]] - rest[self.edges[:, 1]], axis=1)

    def check(self, co):
        """(folded triangle pairs, torn edges) in the given vertex positions."""
        a, b, c = co[self.tris[:, 0]], co[self.tris[:, 1]], co[self.tris[:, 2]]
        n = np.cross(b - a, c - a)
        n /= np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-12)
        fold = 0
        if len(self.pairs):
            fold = int((np.einsum("ij,ij->i", n[self.pairs[:, 0]], n[self.pairs[:, 1]]) < FOLD_DOT).sum())
        ln = np.linalg.norm(co[self.edges[:, 0]] - co[self.edges[:, 1]], axis=1)
        stretched = (ln > TEAR_RATIO * np.maximum(self.rest_len, 1e-4)) & (ln - self.rest_len > TEAR_MIN)
        if self.side is not None:
            # a tear is cloth bound across the two legs (left vs right leg bones at its two ends): that is what rips
            # open in a stride. Shoulders and elbows stretch with the body under them.
            sa, sb = self.side[self.edges[:, 0]], self.side[self.edges[:, 1]]
            stretched &= (sa != 0) & (sb != 0) & (sa != sb)
        return fold, int(stretched.sum())


def _relax_anchors(rest, groups, faces_all, verts_of, outers):
    """[(inner vertex ids, covering triangles, barycentrics, mode)] - mode: push the outer garment out, tuck
    the inner layer in (under stiff pieces), or both (trousers / shirt under a coat)."""
    anchors = []
    for outer in outers:
        tree, tris = _bvh(rest, [faces_all[fi] for fi in groups[outer]])
        for inner, iv in verts_of.items():
            if LAYER[outer] <= LAYER[inner] or not len(iv):
                continue
            keep, tri_of, bary = _anchor(tree, tris, rest, rest[iv])
            if len(keep):
                if outer in STIFF:
                    mode = "tuck"
                elif outer == "Jacket" and inner in ("Pants", "Shirt"):
                    mode = "both"
                else:
                    mode = "push"
                anchors.append((iv[keep], tri_of, bary, mode))
    return anchors


def relax(obj, arm, log=print, iterations=12, margin=0.002, max_push=0.03, max_tuck=0.015, shape_fn=None):
    """Fit relaxation (build time, before the outline hull): pose the mesh through the audited takes, find every
    covered inner vertex that breaks through its covering triangle, and push that triangle's vertices out at
    rest (along their normals, smoothed over their neighbours) by the worst overshoot plus margin. Repeats until
    the poses are clear or `iterations` is used up. Stiff pieces (capelet, collar) are not pushed: the hidden
    inner vertex under them is tucked in instead. Returns the remaining poking vertex count."""
    from . import takes as RT
    me = obj.data
    poses = pose_frames(arm, None, log, dense=True)     # fit every other frame of every take
    groups = _groups(obj)
    faces_all = [tuple(p.vertices) for p in me.polygons]
    verts_of = {g: np.array(sorted({v for fi in f for v in me.polygons[fi].vertices})) for g, f in groups.items()}
    outers = [g for g in groups if g not in BARE]
    nbr = [[] for _ in me.vertices]
    for e in me.edges:
        a, b = e.vertices
        nbr[a].append(b)
        nbr[b].append(a)
    left = 0
    anchors = None
    best_left, best_co = None, None
    for it in range(iterations):
        RT._assign(arm, None)
        arm.data.pose_position = "REST"
        rest, rest_n = _evaluated(obj)
        arm.data.pose_position = "POSE"
        # coverage only ever grows: pairs found on an earlier pass stay anchored to their triangle (stable), the
        # relaxed shape can add new ones (the audit sees the final shape, so relaxation must too)
        fresh = _relax_anchors(rest, groups, faces_all, verts_of, outers)
        if anchors is None:
            anchors = fresh
        else:
            known = {}
            for k, (idx, _, _, _) in enumerate(anchors):
                known.setdefault(k, set(int(i) for i in idx))
            merged = []
            for (idx, tri_of, bary, mode), (fidx, ftri, fbary, fmode) in zip(anchors, fresh) \
                    if len(anchors) == len(fresh) else []:
                have = set(int(i) for i in idx)
                add = np.array([j for j, i in enumerate(fidx) if int(i) not in have], np.int64)
                if len(add):
                    idx = np.concatenate([idx, fidx[add]])
                    tri_of = np.concatenate([tri_of, ftri[add]])
                    bary = np.concatenate([bary, fbary[add]])
                merged.append((idx, tri_of, bary, mode))
            anchors = merged if merged else anchors + fresh
        worst = [np.full(len(a[0]), -1.0) for a in anchors]
        scene = bpy.context.scene
        base = np.array([v.co[:] for v in me.vertices]) if shape_fn else None
        for pose, act, frames in poses:
            RT._assign(arm, act)
            for fr in frames:
                scene.frame_set(fr)
                extra = shape_fn(arm) if shape_fn else None
                if extra is not None:
                    me.vertices.foreach_set("co", (base + extra).ravel())
                    me.update()
                co, _ = _evaluated(obj)
                if extra is not None:
                    me.vertices.foreach_set("co", base.ravel())
                    me.update()
                for k, (idx, tri_of, bary, _) in enumerate(anchors):
                    worst[k] = np.maximum(worst[k], _heights(co, idx, tri_of, bary))
        RT._assign(arm, None)
        # displacements along the covering triangle's rest normal: the coat moves out, the layer under it in
        nv = len(me.vertices)
        disp = np.zeros((nv, 3))
        mag = np.zeros(nv)
        left = 0

        def add(vi, vec):
            m = float(np.linalg.norm(vec))
            if m > mag[vi]:
                mag[vi] = m
                disp[vi] = vec
        for (idx, tri_of, bary, mode), w in zip(anchors, worst):
            bad = w > EPS
            left += int(bad.sum())
            if not bad.any():
                continue
            a_, b_, c_ = rest[tri_of[bad, 0]], rest[tri_of[bad, 1]], rest[tri_of[bad, 2]]
            n_ = np.cross(b_ - a_, c_ - a_)
            n_ /= np.maximum(np.linalg.norm(n_, axis=1, keepdims=True), 1e-12)
            need = w[bad] + margin
            if mode == "tuck":
                # under a stiff piece: tuck the hidden layer in, and let the stiff piece give a few mm at most
                out_amt, in_amt = np.minimum(need * 0.3, STIFF_GIVE), np.minimum(need, max_tuck)
            elif mode == "both":
                # trousers / shirt under a coat (covered nearly always): they may tuck in as far as the coat
                # loosens
                out_amt, in_amt = np.minimum(need * 0.5, max_push), np.minimum(need * 0.5, max_tuck)
            else:
                out_amt, in_amt = np.minimum(need, max_push), np.zeros_like(need)
            for k, (vi, tri, bw) in enumerate(zip(idx[bad], tri_of[bad], bary[bad])):
                if in_amt[k] > 0:
                    add(vi, -n_[k] * in_amt[k])
                if out_amt[k] > 0:
                    for tv, x in zip(tri, bw):
                        add(tv, n_[k] * out_amt[k] * (0.5 + 0.5 * x))
        if best_left is None or left < best_left:       # keep the best state (a pass can overshoot)
            best_left = left
            best_co = np.array([v.co[:] for v in me.vertices])
        if not left:
            break
        # spread over the neighbourhood (no dents / spikes) and keep seam copies together
        for _ in range(2):
            nxt, nmag = disp.copy(), mag.copy()
            for vi in np.nonzero(mag > 0)[0]:
                for u in nbr[vi]:
                    if mag[vi] * 0.6 > nmag[u]:
                        nmag[u] = mag[vi] * 0.6
                        nxt[u] = disp[vi] * 0.6
            disp, mag = nxt, nmag
        co0 = np.array([v.co[:] for v in me.vertices])
        key = np.round(co0 / 1e-5).astype(np.int64)
        _, inv = np.unique(key, axis=0, return_inverse=True)
        inv = inv.ravel()
        best = np.full(inv.max() + 1, -1.0)
        pick = np.zeros((inv.max() + 1, 3))
        for vi in np.nonzero(mag > 0)[0]:
            g_ = inv[vi]
            if mag[vi] > best[g_]:
                best[g_] = mag[vi]
                pick[g_] = disp[vi]
        disp = np.where(best[inv][:, None] > 0, pick[inv], 0.0)
        me.vertices.foreach_set("co", (co0 + disp).ravel())
        me.update()
        moved = np.linalg.norm(disp, axis=1)
        log(f"  anime: {obj.name}: fit relax pass {it + 1}: {left} poking vertices, "
            f"{int((moved > 0).sum())} cloth vertices moved (max {moved.max() * 1000:.1f} mm)")
    if best_co is not None and best_left is not None and best_left < left:
        me.vertices.foreach_set("co", best_co.ravel())
        me.update()
        left = best_left
        log(f"  anime: {obj.name}: fit relax kept the best pass ({left} poking vertices)")
    for pose, act, _ in poses:
        bpy.data.actions.remove(act)
    return left


def _bone_weights(obj, bones):
    """(vertices x bones) skin weights of a mesh, as the armature modifier normalises them."""
    col = {b: i for i, b in enumerate(bones)}
    group = {g.index: col.get(g.name) for g in obj.vertex_groups}
    W = np.zeros((len(obj.data.vertices), len(bones)))
    for v in obj.data.vertices:
        for g in v.groups:
            if group.get(g.group) is not None:
                W[v.index, group[g.group]] += g.weight
    return W / np.maximum(W.sum(1, keepdims=True), 1e-9)


def _pose_matrices(arm, bones, step=DENSE_STEP):
    """(frames x bones x 4 x 4) world matrices from the rest pose to every step-th frame of every authored take."""
    from . import build as B
    from . import takes as RT
    scene = bpy.context.scene
    world = np.array(arm.matrix_world)
    back = np.linalg.inv(world)
    rest = {b: np.linalg.inv(np.array(arm.data.bones[b].matrix_local)) for b in bones}
    out = []
    for state, (keys, _loop, _speed) in B.AUTHORED.items():
        act = RT.pose_action(arm, f"fit_{state}", keys(arm))
        f0, f1 = (int(round(v)) for v in act.frame_range)
        for fr in range(f0, f1 + 1, step):
            scene.frame_set(fr)
            out.append([world @ np.array(arm.pose.bones[b].matrix) @ rest[b] @ back for b in bones])
        RT._assign(arm, None)
        bpy.data.actions.remove(act)
    return np.array(out)


def _joined_normals(co, tris, same):
    """Vertex normals with the corners' angles as weights (Blender's own way), one for all copies of a position."""
    out = np.zeros((same.max() + 1, 3))
    a, b, c = co[tris[:, 0]], co[tris[:, 1]], co[tris[:, 2]]
    n = np.cross(b - a, c - a)
    n /= np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-12)
    for k, (p, q, r) in enumerate(((a, b, c), (b, c, a), (c, a, b))):
        u, v = q - p, r - p
        cos = (u * v).sum(1) / np.maximum(np.linalg.norm(u, axis=1) * np.linalg.norm(v, axis=1), 1e-12)
        np.add.at(out, same[tris[:, k]], n * np.arccos(np.clip(cos, -1.0, 1.0))[:, None])
    return (out / np.maximum(np.linalg.norm(out, axis=1, keepdims=True), 1e-12))[same]


def _cloth_surface(cloth, arm):
    """(rest positions, tree, triangles) of the garment without its ink."""
    from .models import role_of
    co, _ = _evaluated(cloth)
    names = [s.material.name if s.material else "" for s in cloth.material_slots]
    ink = [role_of(n) == "outline" or "Outline" in n for n in names]
    lining = _lining(cloth.data)
    return (co, *_bvh(co, [tuple(p.vertices) for p in cloth.data.polygons if not ink[p.material_index] and not lining[p.index]]))


def _skin_tris(body):
    from .models import role_of
    slots = {i for i, s in enumerate(body.material_slots) if s.material and role_of(s.material.name) == "skin"}
    faces = [tuple(p.vertices) for p in body.data.polygons if p.material_index in slots]
    return np.array(_tris(faces), np.int64).reshape(-1, 3)


def _posed(co, W, m):
    return np.einsum("vb,bij,vj->vi", W, m[:, :3], np.concatenate([co, np.ones((len(co), 1))], axis=1), optimize=True)


def drop_hidden(body, cloth, arm, M, log=print, tight=0.012, margin=0.010):
    """Delete the skin that lies close under cloth that stays put on it in every frame (gloves, stockings) and further
    from anything uncovered than `margin` and twice the gap: nobody can see it, and what is gone cannot come through.
    Under a loose sleeve or a skirt it stays. Returns the number of faces deleted."""
    import heapq
    tri_s = _skin_tris(body)
    if not len(tri_s):
        return 0
    bones = [b.name for b in arm.data.bones]
    co, _ = _evaluated(body)
    over, tree, tris = _cloth_surface(cloth, arm)
    skin = np.unique(tri_s)
    keep, tri, bary = _anchor(tree, tris, over, co[skin])
    gap = np.full(len(co), np.inf)
    if len(keep):
        at = skin[keep]
        used, tri_in = np.unique(tri, return_inverse=True)
        tri_in = tri_in.reshape(tri.shape) + len(at)
        P = np.concatenate([co[at], over[used]])
        W = np.concatenate([_bone_weights(body, bones)[at], _bone_weights(cloth, bones)[used]])
        far = np.zeros(len(at))
        for m in M:
            far = np.maximum(far, np.abs(_heights(_posed(P, W, m), np.arange(len(at)), tri_in, bary, slack=1.0)))
        gap[at] = np.where(far < tight, far, np.inf)
    same = np.unique(np.round(co / 1e-5).astype(np.int64), axis=0, return_inverse=True)[1].ravel()
    nbr = {}
    for t in tri_s:
        for a, b in ((t[0], t[1]), (t[1], t[2]), (t[2], t[0])):
            d = float(np.linalg.norm(co[a] - co[b]))
            nbr.setdefault(int(same[a]), {})[int(same[b])] = d
            nbr.setdefault(int(same[b]), {})[int(same[a])] = d
    way = {int(s): 0.0 for s in same[skin[~np.isfinite(gap[skin])]]}               # along the skin, from what shows
    heap = [(0.0, s) for s in way]
    while heap:
        d, s = heapq.heappop(heap)
        if d > way[s]:
            continue
        for u, l in nbr.get(s, {}).items():
            if d + l < way.get(u, np.inf):
                way[u] = d + l
                heapq.heappush(heap, (d + l, u))
    hid = np.zeros(len(co), bool)
    hid[skin] = [np.isfinite(gap[v]) and way.get(int(same[v]), np.inf) > margin + 2.0 * gap[v] for v in skin]
    pick = {p.index for p in body.data.polygons if all(hid[v] for v in p.vertices)}
    if pick:
        from .wardrobe import _delete_faces
        _delete_faces(body.data, lambda f: f.index in pick)
    log(f"  anime: {cloth.name}: {len(pick)} skin faces under close-fitting cloth removed")
    return len(pick)


def settle_skin(body, cloth, arm, log=print, line=0.0022, rounds=8, tuck=0.003, ring=0.5, influences=8):
    """Build time, for the wardrobe's outfits: skin the clothes cover, close to where it comes into view, is still there
    (wardrobe.strip_skin takes the rest) and has bones of its own - in a stride the ankle turned out of the shoe and
    the armpit out of the sleeve. What sits deep in close-fitting cloth goes (drop_hidden). The corners of every face that
    then breaks through its covering cloth in some frame of any take, at a corner or in between, get the bone weights of
    the cloth over them and go `tuck` under it; covered neighbours follow `ring` of the way, skin in view never moves.
    The ink line that models.add_outline draws `line` above the skin afterwards is held under the cloth as well.
    A face that still cuts through while all its corners lie under the cloth in every frame goes (inside a boot shaft).
    body and cloth are still two meshes. Returns the numbers of points breaking through (before, after)."""
    from . import takes as RT
    bones = [b.name for b in arm.data.bones]
    M = _pose_matrices(arm, bones)
    M = np.concatenate([np.broadcast_to(np.eye(4), (1, len(bones), 4, 4)), M])       # the rest pose counts too
    RT._assign(arm, None)
    arm.data.pose_position = "REST"
    try:
        drop_hidden(body, cloth, arm, M, log)
        co, _ = _evaluated(body)
        over, tree, tris = _cloth_surface(cloth, arm)
    finally:
        arm.data.pose_position = "POSE"
        for pb in arm.pose.bones:                                                  # (the takes left their last frame on it)
            pb.matrix_basis = Matrix.Identity(4)
        bpy.context.view_layer.update()
    tri_s = _skin_tris(body)
    if not len(tri_s):
        return 0, 0
    skin = np.unique(tri_s)
    W, Wo = _bone_weights(body, bones), _bone_weights(cloth, bones)
    # the copies of a position (UV seams split vertices) move together, or the seam opens
    same = np.unique(np.round(co / 1e-5).astype(np.int64), axis=0, return_inverse=True)[1].ravel()
    copies, nbr = {}, {}
    for v, s in enumerate(same):
        copies.setdefault(int(s), []).append(v)
    for e in body.data.edges:
        a, b = (int(same[v]) for v in e.vertices)
        nbr.setdefault(a, set()).add(b)
        nbr.setdefault(b, set()).add(a)
    faces = np.array(_tris([tuple(p.vertices) for p in body.data.polygons]), np.int64)
    # the points measured: vertices first, then between them; the skin's, then the same of its ink line
    idx, share = _between(tri_s)
    idx = np.concatenate([np.repeat(skin[:, None], 3, axis=1), idx])
    share = np.concatenate([np.tile([1.0, 0.0, 0.0], (len(skin), 1)), share])
    n = len(idx)
    held, own, bound, first, best = None, set(), {}, None, None
    for _ in range(rounds + 1):
        ink = co + _joined_normals(co, faces, same) * line                         # (of the skin as it lies now: it moves)
        pts = np.concatenate([_at(co, idx, share), _at(ink, idx, share)])
        keep, tri, bary = _anchor(tree, tris, over, pts, held=held)
        if held is None:
            held = np.zeros(2 * n, bool)
            held[keep] = True                                                      # what the cloth covered stays its business
            under = np.zeros(len(co), bool)
            under[skin] = held[:len(skin)]
            own = {int(same[v]) for v in np.nonzero(under)[0]}
            # so is what stands out of it already at rest between covered corners, or as the ink line of covered skin
            held |= np.tile(under[idx].all(axis=1), 2)
            keep, tri, bary = _anchor(tree, tris, over, pts, held=held)
        row = {int(k): i for i, k in enumerate(keep)}
        worst = np.full(len(keep), -np.inf)
        used, tri_in = np.unique(tri, return_inverse=True)
        tri_in = tri_in.reshape(tri.shape) + len(keep)
        for m in M:
            p = np.concatenate([_at(_posed(co, W, m), idx, share), _at(_posed(ink, W, m), idx, share)])[keep]
            worst = np.maximum(worst, _heights(np.concatenate([p, _posed(over[used], Wo[used], m)]), np.arange(len(keep)), tri_in, bary))
        bad = np.nonzero(worst > EPS)[0]
        first = len(bad) if first is None else first
        if best is None or len(bad) < best[0]:
            best = (len(bad), co.copy(), W.copy(), keep, worst)
        if not len(bad):
            break
        place = {int(v): i for i, v in enumerate(skin)}
        targets = {}
        for k in bad:
            q = int(keep[k]) % n
            for v in {int(v) for v, w in zip(idx[q], share[q]) if w > 0.0}:
                s = int(same[v])
                if s in own and s not in targets and place[v] in row:
                    targets[s] = (v, row[place[v]])
        for s, (v0, r) in targets.items():
            t, b = tri[r], bary[r]
            w = b @ Wo[t]
            nn = np.cross(over[t[1]] - over[t[0]], over[t[2]] - over[t[0]])
            nn /= max(np.linalg.norm(nn), 1e-12)
            if bound.get(s, 0) >= 3:                                               # deeper, it comes out on the other side of a thumb
                continue
            # under the triangle by `tuck`, however far above or below it lay; a second time deeper
            down = nn * (max(0.0, float((co[v0] - over[t[0]]) @ nn) + tuck) if s not in bound else tuck)
            for v in copies[s]:
                W[v] = w
                co[v] = co[v] - down
            bound[s] = bound.get(s, 0) + 1
        for s in targets:
            for u in nbr.get(s, ()):
                if u in own and u not in bound:
                    for v in copies[u]:
                        W[v] = W[v] * (1.0 - ring) + W[copies[s][0]] * ring
    left, co, W, keep, worst = best
    deep = np.zeros(len(co), bool)
    corner = keep < len(skin)
    deep[skin[keep[corner]]] = worst[corner] < -EPS
    through = [frozenset(int(v) for v, s in zip(idx[q], share[q]) if s > 0.0) for q in keep[worst > EPS] % n]
    slots = {i for i, s in enumerate(body.material_slots) if s.material and _layer_of(s.material.name) == "skin"}
    inside, stay = set(), set()
    for f in body.data.polygons:
        if f.material_index in slots:
            hit = {q for q in through if q <= frozenset(f.vertices)}
            if hit and all(deep[v] for v in f.vertices):
                inside.add(f.index)
            else:
                stay |= hit
    left = sum(q in stay for q in through)
    if first == left:
        log(f"  anime: {cloth.name}: skin or its line through cloth at {first} points, nothing to gain")
        return first, left
    W0 = _bone_weights(body, bones)
    changed = np.nonzero((np.abs(W - W0).max(1) > 1e-4))[0]
    groups = {g.name: g for g in body.vertex_groups}
    for v in changed:
        v, w = int(v), W[v].copy()
        w[np.argsort(-w)[influences:]] = 0.0
        w /= max(w.sum(), 1e-9)
        for g in [g.group for g in body.data.vertices[v].groups]:
            body.vertex_groups[g].remove([v])
        for i in np.nonzero(w > 1e-5)[0]:
            g = groups.get(bones[i])
            if g is None:
                g = groups[bones[i]] = body.vertex_groups.new(name=bones[i])
            g.add([v], float(w[i]), "REPLACE")
    inv = np.linalg.inv(np.array(body.matrix_world))
    local = co @ inv[:3, :3].T + inv[:3, 3]
    body.data.vertices.foreach_set("co", local.astype(np.float32).ravel())
    body.data.update()
    if inside:
        from .wardrobe import _delete_faces
        _delete_faces(body.data, lambda f: f.index in inside)
    log(f"  anime: {cloth.name}: skin or its line through cloth at {first} points, {left} after binding {len(bound)} vertices to "
        f"the clothes and removing {len(inside)} faces inside")
    return first, left


def fit_report(ids=None, takes=None, log=print, dense=False):
    """Build every cast member and audit it. Returns {cid: {"poses": ..., "holes": ...}}. Building a member
    paints its textures: they go to a temporary directory, so an audit never touches SourceAssets."""
    import os
    import shutil
    import tempfile
    from .. import config as C
    saved = C.OUT_TEXTURES
    tmp = tempfile.mkdtemp(prefix="da_fit_")
    try:
        C.OUT_TEXTURES = tmp
        os.makedirs(os.path.join(tmp, "Characters"), exist_ok=True)
        return _fit_report(ids, takes, log, dense)
    finally:
        C.OUT_TEXTURES = saved
        shutil.rmtree(tmp, ignore_errors=True)


def _fit_report(ids=None, takes=None, log=print, dense=False):
    from .. import blend
    from . import build as B
    from . import cast as CAST
    from . import models as M
    entries = CAST.all_entries()
    ids = ids or [c for c in entries]
    out = {}
    for cid in ids:
        e = entries[cid]
        if not M.model_available(e):
            continue
        blend.reset_scene()
        bpy.context.scene.render.fps = 30
        arm, obj = M.build_model(cid, e, B.key_name, log=lambda *a: None)
        poses = pose_frames(arm, takes, log, dense=dense)
        res, holes = audit(obj, arm, poses, log)
        out[cid] = dict(poses=res, holes=holes, layers=sorted(g for g in _groups(obj) if g not in BARE))
        log(summary_line(cid, out[cid]))
    return out


def over_budget(rep):
    """The poses over budget. A character none of whose materials is a known garment was not measured at all: that is
    no pass."""
    bad = [] if rep.get("layers", True) else ["no garment recognised, nothing measured"]
    for pose, r in rep["poses"].items():
        n = max(r["poke"].values()) if r["poke"] else 0
        # folds are reported (elbow / knee creases are what skinned cloth does); tears across the legs fail
        if n > BUDGET_COUNT or r["depth"] > BUDGET_DEPTH or r.get("tear", 0):
            bad.append(pose)
    return bad


def summary_line(cid, rep):
    parts = []
    for pose, r in rep["poses"].items():
        n = sum(r["poke"].values())
        extra = "".join(f" {k} {r[k]}" for k in ("fold", "tear") if r.get(k))
        parts.append(f"{pose} {n}/{r['depth']}mm{extra}" if pose != "Rest" or n else f"Rest{extra or ' ok'}")
    holes = sum(rep["holes"].values())
    bad = over_budget(rep)
    tag = "OK  " if not bad and not holes else "FAIL"
    return f"  fit {tag} {cid:11s} " + " | ".join(parts) + f" | holes {holes}" + (f"  over: {','.join(bad)}" if bad else "")


def snap_residuals(obj, arm, log=print, shape_fn=None, rounds=6, ring=0.5, tuck=0.003):
    """Last step of the fit (build time): a covered inner vertex that still breaks through its covering
    triangle in some posed frame takes that triangle's interpolated bone weights and corrective displacement
    (it can then only move with the cloth over it), tucked `tuck` under it; its 1-ring blends `ring` of the
    way so no kink shows. Repeats `rounds` times. Returns the vertices still poking."""
    from . import takes as RT
    from .models import MORPH_ATTR
    me = obj.data
    groups = _groups(obj)
    faces_all = [tuple(p.vertices) for p in me.polygons]
    verts_of = {g: np.array(sorted({v for fi in f for v in me.polygons[fi].vertices})) for g, f in groups.items()}
    outers = [g for g in groups if g not in BARE]
    poses = pose_frames(arm, None, log, dense=True)     # fit every other frame of every take
    nbr = [[] for _ in me.vertices]
    for e in me.edges:
        a, b = e.vertices
        nbr[a].append(b)
        nbr[b].append(a)
    attrs = [a.name for a in me.attributes if a.name.startswith(MORPH_ATTR)]
    # on the final (joined) mesh the correctives are real shape keys: drive them per frame and edit them
    keys = [kb for kb in (me.shape_keys.key_blocks[1:] if me.shape_keys else []) if kb.name.startswith("Fit_")]
    from . import correctives
    left = 0
    for rnd in range(rounds):
        RT._assign(arm, None)
        arm.data.pose_position = "REST"
        for kb in keys:
            kb.value = 0.0
        rest, _ = _evaluated(obj)
        arm.data.pose_position = "POSE"
        anchors = _relax_anchors(rest, groups, faces_all, verts_of, outers)
        worst = [np.full(len(a[0]), -np.inf) for a in anchors]
        base = np.array([v.co[:] for v in me.vertices])
        scene = bpy.context.scene
        for pose, act, frames in poses:
            RT._assign(arm, act)
            for fr in frames:
                scene.frame_set(fr)
                if keys:
                    correctives.apply(obj, arm)
                extra = shape_fn(arm) if shape_fn else None
                if extra is not None:
                    me.vertices.foreach_set("co", (base + extra).ravel())
                    me.update()
                co, _ = _evaluated(obj)
                if extra is not None:
                    me.vertices.foreach_set("co", base.ravel())
                    me.update()
                for k, (idx, tri_of, bary, _) in enumerate(anchors):
                    worst[k] = np.maximum(worst[k], _heights(co, idx, tri_of, bary))
        RT._assign(arm, None)
        for kb in keys:
            kb.value = 0.0
        targets = {}
        for (idx, tri_of, bary, _), w in zip(anchors, worst):
            for vi, tri, b in zip(idx[w > EPS], tri_of[w > EPS], bary[w > EPS]):
                targets.setdefault(int(vi), (tri, b))
        left = len(targets)
        # every copy of a position (UV seams split vertices) is bound and moved together, or the seam opens
        cur = np.array([v.co[:] for v in me.vertices])
        keyp = np.round(cur / 1e-5).astype(np.int64)
        _, winv = np.unique(keyp, axis=0, return_inverse=True)
        winv = winv.ravel()
        copies = {}
        for vi, g in enumerate(winv):
            copies.setdefault(int(g), []).append(vi)
        for vi in list(targets):
            for twin in copies[int(winv[vi])]:
                targets.setdefault(twin, targets[vi])
        if not left:
            break
        vg = obj.vertex_groups
        co0 = np.array([v.co[:] for v in me.vertices])
        disp = {}
        for n in attrs:
            d = np.empty(len(me.vertices) * 3, np.float32)
            me.attributes[n].data.foreach_get("vector", d)
            disp[n] = d.reshape(-1, 3)
        for kb in keys:
            d = np.empty(len(me.vertices) * 3, np.float32)
            kb.data.foreach_get("co", d)
            disp[kb.name] = d.reshape(-1, 3) - co0
        for vi, (tri, b) in targets.items():
            w = {}
            for tv, x in zip(tri, b):
                for g in me.vertices[int(tv)].groups:
                    w[g.group] = w.get(g.group, 0.0) + g.weight * x
            a_, b_, c_ = co0[tri]
            n_ = np.cross(b_ - a_, c_ - a_)
            n_ /= max(np.linalg.norm(n_), 1e-12)
            under = co0[vi] - n_ * tuck              # stays where it is (bound), just a little deeper
            for u, k in [(vi, 1.0)] + [(j, ring) for j in nbr[vi]]:
                own = {g.group: g.weight for g in me.vertices[u].groups}
                mix = {g: own.get(g, 0.0) * (1 - k) + w.get(g, 0.0) * k for g in set(own) | set(w)}
                tot = sum(mix.values()) or 1.0
                for g in list(own):
                    if g not in mix or mix[g] <= 1e-5:
                        vg[g].remove([u])
                for g, x in mix.items():
                    if x > 1e-5:
                        vg[g].add([u], x / tot, "REPLACE")
                for n in attrs:
                    t = disp[n][tri[0]] * b[0] + disp[n][tri[1]] * b[1] + disp[n][tri[2]] * b[2]
                    disp[n][u] = disp[n][u] * (1 - k) + t * k
            me.vertices[vi].co = under
            co0[vi] = under
        for n in attrs:
            me.attributes[n].data.foreach_set("vector", disp[n].ravel())
        if keys:
            basis = me.shape_keys.key_blocks[0]
            basis.data.foreach_set("co", co0.astype(np.float32).ravel())
            for kb in keys:
                kb.data.foreach_set("co", (co0 + disp[kb.name]).astype(np.float32).ravel())
        me.update()
        log(f"  anime: {obj.name}: fit snap round {rnd + 1}: {left} covered vertices bound to the cloth over them")
    for pose, act, _ in poses:
        bpy.data.actions.remove(act)
    return left
